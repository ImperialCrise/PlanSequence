"""Background jobs for the story studio: writing, rewriting, shooting and assembling run here,
inside ComfyUI, so they keep going when the window is closed.

Routes:
  POST /story/job            {"type": "write"|"rewrite"|"shoot"|"assemble", "p": id, ...}
  POST /story/stop           {"p": id}            stop the running job of a project, drop its queued ones
  GET  /story/status?p=id    live state of one project (+ queue summary)
  GET  /story/events?since=n finished jobs, for desktop notifications
"""
import asyncio
import json
import os
import random
import re
import time

import aiohttp
from aiohttp import web

import folder_paths
from server import PromptServer

from . import story_server as ss
from . import settings as S

routes = PromptServer.instance.routes
FPS = 24
SCENE_SECONDS = 10
FRAMES = -(-(SCENE_SECONDS * FPS - 5) // 17) * 17 + 5        # MiniMax-H3 17k+5 grid -> 243
SIZES = {"sd": (864, 480), "hd": (1344, 768)}
CLIENT_ID = "plan-sequence-server"
STATS_FILE = os.path.join(ss.PROJECTS_DIR, "_stats.json")


def _base():
    from comfy.cli_args import args
    host = args.listen if args.listen not in ("0.0.0.0", "::", "") else "127.0.0.1"
    host = host.split(",")[0]
    return f"http://{host}:{args.port}"


# ---------------------------------------------------------------- state
_queue = []            # pending jobs (dicts)
_current = None        # running job
_wake = None
_worker = None
STATUS = {}            # pid -> live state
EVENTS = []            # finished jobs, for notifications
_event_id = 0
_progress = {}         # prompt_id -> {"node":..., "value":..., "max":...}
_executing = {}        # prompt_id -> node id


def busy_pids():
    s = {j["p"] for j in _queue}
    if _current:
        s.add(_current["p"])
    return s


def _status(pid):
    return STATUS.setdefault(pid, {"state": "idle"})


def _set(pid, **kw):
    st = _status(pid)
    st.update(kw)
    st["t"] = time.time()


def _event(kind, pid, title, text):
    global _event_id
    try:
        if not pid.startswith(("m_", "c_")) and _load(pid).get("private"):
            title = "Film privé"                    # desktop notifications never show a private title
    except Exception:
        pass
    _event_id += 1
    EVENTS.append({"id": _event_id, "type": kind, "p": pid, "title": title, "text": text, "t": time.time()})
    del EVENTS[:-50]


def _load(pid):
    with open(os.path.join(ss.PROJECTS_DIR, pid + ".json"), encoding="utf-8") as fh:
        return json.load(fh)


def _save(p):
    p["updated"] = time.time()
    tmp = os.path.join(ss.PROJECTS_DIR, p["id"] + ".tmp")
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(p, fh, ensure_ascii=False, indent=1)
    os.replace(tmp, os.path.join(ss.PROJECTS_DIR, p["id"] + ".json"))


def _stats():
    try:
        with open(STATS_FILE, encoding="utf-8") as fh:
            return json.load(fh)
    except Exception:
        return {}


def _stat_scene(quality, seconds):
    s = _stats()
    prev = s.get("scene_" + quality)
    s["scene_" + quality] = round(seconds if prev is None else (prev + seconds) / 2)
    with open(STATS_FILE, "w", encoding="utf-8") as fh:
        json.dump(s, fh)


def scene_estimate(quality):
    return _stats().get("scene_" + quality) or (420 if quality == "hd" else 170)


# ---------------------------------------------------------------- energy / cost
def _is_hc(t):
    h, a, b = time.localtime(t).tm_hour, int(S.get("hc_start_hour")), int(S.get("hc_end_hour"))
    return (h >= a or h < b) if a > b else (a <= h < b)


def _price(t):
    return S.get("price_kwh_hc") if _is_hc(t) else S.get("price_kwh_hp")


def _gpu_watts():
    import subprocess
    try:
        out = subprocess.run(["nvidia-smi", "--query-gpu=power.draw", "--format=csv,noheader,nounits"],
                             capture_output=True, text=True, timeout=5,
                             creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)).stdout
        return sum(float(x) for x in out.split() if x.strip())
    except Exception:
        return None


async def _meter(job):
    """Integrates measured GPU power (+ an estimate for the rest of the PC) while the job runs."""
    last = time.time()
    while not job.get("done"):
        await asyncio.sleep(2)
        w = await asyncio.to_thread(_gpu_watts)
        now = time.time()
        dt = now - last
        last = now
        if w is None:
            continue
        wh = (w + S.get("pc_extra_watts")) * dt / 3600
        m = job.setdefault("meter", {"wh": 0.0, "gpu_wh": 0.0, "eur": 0.0, "peak_w": 0.0, "seconds": 0.0})
        m["wh"] += wh
        m["gpu_wh"] += w * dt / 3600
        m["eur"] += wh / 1000 * _price(now)
        m["peak_w"] = max(m["peak_w"], w)
        m["seconds"] += dt
        m["now_w"] = w
        _set(job["p"], watts=round(w), job_wh=round(m["wh"], 1), job_eur=round(m["eur"], 4))


def _add_stats(target, job):
    m = job.get("meter") or {}
    st = target.setdefault("stats", {"tokens": 0, "wh": 0.0, "gpu_wh": 0.0, "eur": 0.0, "seconds": 0.0, "jobs": 0})
    st["tokens"] += job.get("tokens", 0)
    for k in ("wh", "gpu_wh", "eur", "seconds"):
        st[k] = round(st.get(k, 0) + m.get(k, 0), 5)
    st["jobs"] = st.get("jobs", 0) + 1


def _record(job):
    try:
        p = _load(job["p"])
        _add_stats(p, job)
        _save(p)
    except Exception:
        pass
    g = _stats()
    _add_stats(g, job)
    with open(STATS_FILE, "w", encoding="utf-8") as fh:
        json.dump(g, fh)


class Stopped(Exception):
    pass


def _check(job):
    if job.get("cancel"):
        raise Stopped()


# ---------------------------------------------------------------- writing
_HEAD_KEYS = r"(?:TITRE|SYNOPSIS|STYLE|PERSONNAGES|LIEUX|RECIT|PLAN|DIALOGUE|SONS)"
_SCENE_KEYS = r"(?:RECIT|PLAN|DIALOGUE|SONS)"


def _field(src, key, stops):
    m = re.search(r"^\s*" + key + r"\s*:\s*(.*?)(?=^\s*" + stops + r"\s*:|^\s*===|\Z)", src, re.M | re.S | re.I)
    return m.group(1).strip() if m else ""


def _new_scene():
    return {"id": "%08x" % random.getrandbits(32), "title": "", "recit": "", "plan": "", "dialogue": "", "sons": "",
            "clip": None, "last": None, "status": "todo"}


def parse_scene(block):
    block = re.sub(r"^\s*===\s*SC[EÈ]NE\s*", "", block, flags=re.I)
    first = block.split("\n", 1)[0]
    s = _new_scene()
    s["title"] = re.sub(r"^\s*\d+\s*[:.\-–]?\s*", "", first).strip()
    s["recit"] = _field(block, "RECIT", _SCENE_KEYS)
    s["plan"] = _field(block, "PLAN", _SCENE_KEYS)
    d = _field(block, "DIALOGUE", _SCENE_KEYS)
    s["dialogue"] = "" if re.fullmatch(r"[\"']?(aucun|none|no dialogue|-)[\"']?\.?", d, re.I) else d
    s["sons"] = _field(block, "SONS", _SCENE_KEYS)
    return s


def parse_story(text):
    parts = re.split(r"^\s*===\s*SC[EÈ]NE\s*", text, flags=re.M | re.I)
    head = parts[0]
    chars = [x for x in (("PERSONNAGES:\n" + _field(head, "PERSONNAGES", _HEAD_KEYS)) if _field(head, "PERSONNAGES", _HEAD_KEYS) else "",
                         ("LIEUX:\n" + _field(head, "LIEUX", _HEAD_KEYS)) if _field(head, "LIEUX", _HEAD_KEYS) else "") if x]
    return {"title": _field(head, "TITRE", _HEAD_KEYS), "synopsis": _field(head, "SYNOPSIS", _HEAD_KEYS),
            "style": _field(head, "STYLE", _HEAD_KEYS), "characters": "\n\n".join(chars),
            "scenes": [parse_scene(b) for b in parts[1:]]}


async def _wait_gpu(job, pid):
    q = PromptServer.instance.prompt_queue
    while q.get_tasks_remaining() > 0:
        _check(job)
        _set(pid, phase="En attente de la carte graphique", detail="Une autre génération est en cours.")
        await asyncio.sleep(2)


async def _ensure_llm(job, pid):
    if await ss._llm_up():
        return
    await _wait_gpu(job, pid)
    _set(pid, phase="Chargement du modèle d'écriture", detail="Environ une minute la première fois.", pct=None)
    err = await ss.start_llm()
    if err:
        raise RuntimeError(err)


async def _stream(job, pid, messages, on_text, temperature=None, max_tokens=None, think_label="Le scénariste réfléchit…"):
    body = json.dumps({"messages": messages, "stream": True, "max_tokens": int(max_tokens or S.get("max_tokens")),
                       "temperature": float(S.get("temperature") if temperature is None else temperature),
                       "stream_options": {"include_usage": True}})
    full, think = "", ""
    async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=None, sock_read=600)) as s:
        async with s.post(ss.LLAMA_URL + "/v1/chat/completions", data=body, headers={"Content-Type": "application/json"}) as r:
            buf = b""
            async for chunk in r.content.iter_any():
                _check(job)
                buf += chunk
                while b"\n" in buf:
                    line, buf = buf.split(b"\n", 1)
                    line = line.strip()
                    if not line.startswith(b"data:"):
                        continue
                    data = line[5:].strip()
                    if data == b"[DONE]":
                        continue
                    try:
                        j = json.loads(data)
                    except Exception:
                        continue
                    if j.get("error"):
                        raise RuntimeError(str(j["error"]))
                    usage = j.get("usage") or {}
                    timings = j.get("timings") or {}
                    n_tok = usage.get("completion_tokens") or timings.get("predicted_n")
                    if n_tok:
                        job["tokens_run"] = int(n_tok)
                        _set(pid, tokens=job.get("tokens", 0) + int(n_tok))
                    d = (j.get("choices") or [{}])[0].get("delta") or {}
                    if d.get("reasoning_content"):
                        think += d["reasoning_content"]
                        _set(pid, think=think[-1500:], phase=think_label)
                    if d.get("content"):
                        full += d["content"]
                        on_text(full)
    job["tokens"] = job.get("tokens", 0) + job.pop("tokens_run", 0)
    job["think_text"] = think
    return full


async def job_write(job):
    pid = job["p"]
    p = _load(pid)
    n = int(p.get("count") or 6)
    await _ensure_llm(job, pid)
    user = (f"Title: \"{p['title']}\"\nGenre: {p.get('genre', '')}\n" + (f"Idea / tone: {p['idea']}\n" if p.get("idea") else "") +
            f"Number of scenes: exactly {n} (a {n * 10}-second film).\n{voice_rule(p)}\nWrite the complete film now.")
    _set(pid, phase="Écriture du récit", detail="Le texte s'écrit en direct.", script="", think="")
    shown = [0]

    def on_text(full):
        st = _status(pid)
        st["script"] = full
        done = len(re.findall(r"^\s*===\s*SC[EÈ]NE", full, re.M | re.I)) - 1
        st["pct"] = max(0, done) / n
        st["detail"] = f"{max(0, done)} plan{'s' if done > 1 else ''} sur {n} écrit{'s' if done > 1 else ''}"
        if done > shown[0]:
            shown[0] = done
            parsed = parse_story(S.undash(full))
            q = _load(pid)
            q.update({k: parsed[k] or q.get(k, "") for k in ("title", "synopsis", "style", "characters")})
            q["scenes"] = parsed["scenes"][:done]
            q["script"] = S.undash(full)
            _save(q)

    from . import story_vision
    if p.get("start_image"):
        _set(pid, phase="Lecture de l'image de départ", detail="Le modèle regarde ton image…")
    content = await story_vision.writer_content(p, user)
    full = await _stream(job, pid, [{"role": "system", "content": S.system_prompt()}, {"role": "user", "content": content}], on_text)
    parsed = parse_story(S.undash(full))
    if not parsed["scenes"]:
        raise RuntimeError("Le modèle n'a pas rendu de plans lisibles. Relance l'écriture.")
    p = _load(pid)
    p.update({k: parsed[k] or p.get(k, "") for k in ("title", "synopsis", "style", "characters")})
    p["scenes"], p["script"], p["written"] = parsed["scenes"], S.undash(full), True
    _save(p)
    _event("written", pid, p["title"], f"Récit écrit : {len(p['scenes'])} plans. Relis-les puis lance le tournage.")


async def job_rewrite(job):
    pid, i = job["p"], int(job["i"])
    p = _load(pid)
    s = p["scenes"][i]
    await _ensure_llm(job, pid)
    ctx = (f"Film \"{p['title']}\". Synopsis: {p.get('synopsis', '')}\nSTYLE: {p.get('style', '')}\n{p.get('characters', '')}\n\nScenes:\n" +
           "\n".join(f"{k + 1}. {x['title']} - {x['recit']}" for k, x in enumerate(p["scenes"])))
    ask = (job.get("ask") or "").strip()
    user = (f"{ctx}\n\nRewrite only SCENE {i + 1} (\"{s['title']}\"), keeping continuity with the scene before and the scene after."
            + (f" Instruction: {ask}" if ask else "") + f"\n{voice_rule(p)}" +
            f"\nAnswer only with the block of this scene, in this format:\n=== SCENE {i + 1}: <title>\nRECIT: ...\nPLAN: ...\nDIALOGUE: ...\nSONS: ...")
    _set(pid, phase=f"Réécriture du plan {i + 1}", detail="", script="", think="", scene=i)
    full = await _stream(job, pid, [{"role": "system", "content": S.system_prompt()}, {"role": "user", "content": user}],
                         lambda t: _status(pid).update(script=t))
    full = S.undash(full)
    k = re.search(r"===\s*SC", full, re.I)
    ns = parse_scene(full[k.start():] if k else full)
    if not ns["plan"]:
        raise RuntimeError("Réponse illisible, réessaie.")
    p = _load(pid)
    s = p["scenes"][i]
    s.update({x: ns[x] or s.get(x, "") for x in ("title", "recit", "plan", "dialogue", "sons")})
    s["status"] = "stale" if s.get("clip") else "todo"
    _save(p)


# ---------------------------------------------------------------- shooting
def voice_rule(p):
    """What the writer is told about the spoken language of the film."""
    v = p.get("voice")
    if v == "none":
        return "No spoken dialogue in this film: every DIALOGUE field is \"none\"; tell the story with images and sound only."
    if v in S.VOICES:
        lang = S.VOICES[v][0]
        return f"Voices: every DIALOGUE line is written and spoken in {lang}, whatever the characters' origin."
    return "Voices: write the DIALOGUE lines in the characters' own language."


def scene_prompt(p, i):
    s = p["scenes"][i]
    out = (p.get("style") + "\n\n" if p.get("style") else "") + \
          ("Characters and places (keep them exactly consistent):\n" + p["characters"] + "\n\n" if p.get("characters") else "")
    out += f"Shot {i + 1} of {len(p['scenes'])}" + (", continuing seamlessly from the previous shot (same characters, outfits and place)" if i > 0 else "") + f".\n{s.get('plan', '')}"
    if s.get("dialogue"):
        v = p.get("voice")
        if v == "none":
            pass
        elif v in S.VOICES:
            out += f"\n\nDialogue, spoken in {S.VOICES[v][0]} with a natural native accent: " + s["dialogue"]
        else:
            out += "\n\nDialogue: " + s["dialogue"]
    if s.get("sons"):
        out += "\n\nAudio: " + s["sons"]
    if p.get("voice") == "none":
        out += "\n\nNo speech, no voices."
    if S.get("shot_rules").strip():
        out += "\n\n" + S.get("shot_rules").strip()
    return out[:4800]


def graph_h3(prompt, w, h, image, prefix):
    g = {
        "1": {"class_type": "UNETLoader", "inputs": {"unet_name": "minimax\\sulphur3_s3_w4a8.safetensors", "weight_dtype": "default"}},
        "2": {"class_type": "LoraLoaderModelOnly", "inputs": {"model": ["1", 0], "lora_name": "minimax\\minimax_h3_fl2v_turbo_8step_v1.0_comfyui_bf16.safetensors", "strength_model": 1}},
        "3": {"class_type": "CLIPLoader", "inputs": {"clip_name": "minimax\\qwen3vl_32b_minimax_h3_nvfp4_awq.safetensors", "type": "minimax", "device": "default"}},
        "4": {"class_type": "VAELoader", "inputs": {"vae_name": "minimax\\minimax_h3_video_vae_int8_convrot.safetensors"}},
        "5": {"class_type": "VAELoader", "inputs": {"vae_name": "minimax\\minimax_h3_audio_vae_fp32.safetensors"}},
        "6": {"class_type": "MiniMaxH3ImageToVideo", "inputs": {"clip": ["3", 0], "vae": ["4", 0], "prompt": prompt, "width": w, "height": h, "length": FRAMES}},
        "7": {"class_type": "RandomNoise", "inputs": {"noise_seed": random.getrandbits(48)}},
        "8": {"class_type": "KSamplerSelect", "inputs": {"sampler_name": "res_multistep"}},
        "9": {"class_type": "BasicScheduler", "inputs": {"model": ["2", 0], "scheduler": "simple", "steps": 8, "denoise": 1}},
        "10": {"class_type": "BasicGuider", "inputs": {"model": ["2", 0], "conditioning": ["6", 0]}},
        "11": {"class_type": "SamplerCustomAdvanced", "inputs": {"noise": ["7", 0], "guider": ["10", 0], "sampler": ["8", 0], "sigmas": ["9", 0], "latent_image": ["6", 1]}},
        "12": {"class_type": "VAEDecode", "inputs": {"samples": ["11", 0], "vae": ["4", 0]}},
        "13": {"class_type": "VAEDecodeAudio", "inputs": {"samples": ["11", 0], "vae": ["5", 0]}},
        "14": {"class_type": "CreateVideo", "inputs": {"images": ["12", 0], "fps": FPS, "audio": ["13", 0]}},
        "15": {"class_type": "SaveVideo", "inputs": {"video": ["14", 0], "filename_prefix": prefix, "format": "auto", "codec": "auto"}},
    }
    if image:
        g["20"] = {"class_type": "LoadImage", "inputs": {"image": image}}
        g["21"] = {"class_type": "ImageScale", "inputs": {"image": ["20", 0], "upscale_method": "lanczos", "width": w, "height": h, "crop": "center"}}
        g["6"]["inputs"]["first_frame"] = ["21", 0]
    return g


def graph_key(prompt, prefix):
    w, h = 1344, 768
    return {
        "3": {"class_type": "CLIPLoader", "inputs": {"clip_name": "qwen3vl_8b_int8_convrot.safetensors", "type": "qwen_image", "device": "default"}},
        "4": {"class_type": "VAELoader", "inputs": {"vae_name": "qwen_image_2.1_vae_bf16.safetensors"}},
        "5": {"class_type": "TextEncodeQwenImage21", "inputs": {"clip": ["3", 0], "prompt": prompt, "negative_prompt": "", "resolution": 1024}},
        "9": {"class_type": "EmptyLatentImage", "inputs": {"width": w, "height": h, "batch_size": 1}},
        "10": {"class_type": "UNETLoader", "inputs": {"unet_name": "qwen-image-2.1-uncensored-omni-FP8-comfy.safetensors", "weight_dtype": "default"}},
        "11": {"class_type": "LoraLoaderBypassModelOnly", "inputs": {"model": ["10", 0], "lora_name": "chatrlabs-omni-turbo-8step-fp32.safetensors", "strength_model": 1}},
        "12": {"class_type": "QwenImage21Cache", "inputs": {"model": ["11", 0], "device": "auto", "dtype": "default"}},
        "13": {"class_type": "ModelSamplingFlux", "inputs": {"model": ["12", 0], "max_shift": 0.6935483870967742, "base_shift": 0.5, "width": w, "height": h}},
        "14": {"class_type": "KSampler", "inputs": {"model": ["13", 0], "positive": ["5", 0], "negative": ["5", 1], "latent_image": ["9", 0],
                                                    "seed": random.getrandbits(48), "steps": 8, "cfg": 1, "sampler_name": "euler", "scheduler": "simple", "denoise": 1}},
        "15": {"class_type": "VAEDecode", "inputs": {"samples": ["14", 0], "vae": ["4", 0]}},
        "16": {"class_type": "SaveImage", "inputs": {"images": ["15", 0], "filename_prefix": prefix}},
    }


async def _ws_listener():
    """Follows ComfyUI's own progress messages for the prompts this module submits."""
    while True:
        try:
            async with aiohttp.ClientSession() as s:
                async with s.ws_connect(_base() + "/ws?clientId=" + CLIENT_ID, heartbeat=30) as ws:
                    async for msg in ws:
                        if msg.type != aiohttp.WSMsgType.TEXT:
                            continue
                        m = json.loads(msg.data)
                        d = m.get("data") or {}
                        if m.get("type") == "progress" and d.get("prompt_id"):
                            _progress[d["prompt_id"]] = d
                        elif m.get("type") == "executing" and d.get("prompt_id"):
                            _executing[d["prompt_id"]] = d.get("node")
        except Exception:
            pass
        await asyncio.sleep(2)


async def _run_prompt(job, pid, graph, sampler, decode, names, base_pct, span, want=None):
    async with aiohttp.ClientSession() as s:
        async with s.post(_base() + "/prompt", json={"prompt": graph, "client_id": CLIENT_ID}) as r:
            j = await r.json()
        if r.status != 200 or j.get("error"):
            ne = next(iter((j.get("node_errors") or {}).values()), None)
            msg = (ne and ne.get("errors") and (ne["errors"][0].get("details") or ne["errors"][0].get("message"))) or (j.get("error") or {}).get("message") or "ComfyUI a refusé la demande"
            raise RuntimeError(msg)
        prompt_id = j["prompt_id"]
        job["prompt_id"] = prompt_id
        try:
            while True:
                await asyncio.sleep(1.0)
                if job.get("cancel"):
                    raise Stopped()
                node = _executing.get(prompt_id)
                pr = _progress.get(prompt_id)
                pct = 0.08
                if pr and pr.get("node") == sampler:
                    pct = 0.08 + 0.80 * pr["value"] / max(1, pr["max"])
                    _set(pid, detail=f"Génération · passe {pr['value']}/{pr['max']}")
                elif pr and pr.get("node") == decode:
                    pct = 0.88 + 0.1 * pr["value"] / max(1, pr["max"])
                if node in names:
                    _set(pid, detail=names[node])
                _set(pid, pct=base_pct + span * pct)
                async with s.get(_base() + "/history/" + prompt_id) as r:
                    h = await r.json()
                it = h.get(prompt_id)
                if not it:
                    continue
                st = it.get("status") or {}
                if st.get("status_str") == "error":
                    m = next((x for x in st.get("messages", []) if x[0] in ("execution_error", "execution_interrupted")), None)
                    raise RuntimeError(m[1].get("exception_message", "Arrêté").split("\n")[0] if m and m[1].get("exception_message") else "Arrêté.")
                for out in (it.get("outputs") or {}).values():
                    for lst in out.values():
                        if isinstance(lst, list):
                            for f in lst:
                                if isinstance(f, dict) and f.get("filename") and (not want or re.search(want, f["filename"], re.I)):
                                    return f
                if st.get("completed"):
                    raise RuntimeError("aucun fichier produit")
        finally:
            job.pop("prompt_id", None)
            _progress.pop(prompt_id, None)
            _executing.pop(prompt_id, None)


async def _stop_llm():
    ss._kill_ours()
    if await ss._llm_up():
        raise RuntimeError("Un serveur Qwen lancé à part occupe la carte graphique : ferme-le puis relance.")


async def job_shoot(job):
    pid = job["p"]
    p = _load(pid)
    if not p.get("scenes"):
        raise RuntimeError("Aucun plan à tourner.")
    only = job.get("only")
    todo = [i for i in (only if only is not None else range(len(p["scenes"])))
            if only is not None or not (p["scenes"][i].get("clip") and p["scenes"][i].get("status") == "done")]
    if not todo:
        todo = list(range(len(p["scenes"])))
    for i in todo:
        p["scenes"][i]["status"] = "queued"
    _save(p)
    w, h = SIZES.get(p.get("quality"), SIZES["sd"])
    est = scene_estimate(p.get("quality", "sd"))
    t0 = time.time()
    _set(pid, phase="Préparation du tournage", detail="Libération de la carte graphique…", pct=0, eta=est * len(todo), started=t0)
    await _stop_llm()
    steps = len(todo) + (1 if p.get("keyframe") and 0 in todo and not p.get("key") else 0)
    k = 0
    try:
        if p.get("keyframe") and 0 in todo and not p.get("key"):
            s0 = p["scenes"][0]
            m = re.search(r"\[\s*0\s*s?\s*-\s*\d+\s*s?\s*\]\s*([^\[]+)", s0.get("plan", ""), re.I)
            beat = (m.group(1) if m else s0.get("plan", "")).strip()
            kp = f"{p.get('style', '')}\n\n{p.get('characters', '')}\n\n{S.get('keyframe_prompt').strip()} {beat}"[:3000]
            _set(pid, phase="Image d'ouverture", scene=None, detail="Qwen-Image compose la première image…")
            f = await _run_prompt(job, pid, graph_key(kp, f"story_studio/{pid}_key"), "14", "15",
                                  {"10": "Chargement de Qwen-Image", "15": "Finitions"}, 0, 1 / steps)
            p = _load(pid)
            p["key"] = (f["subfolder"] + "/" if f.get("subfolder") else "") + f["filename"] + " [output]"
            _save(p)
            k += 1
        for n, i in enumerate(todo):
            _check(job)
            p = _load(pid)
            s = p["scenes"][i]
            s["status"] = "run"
            _save(p)
            ts = time.time()
            remaining = len(todo) - n
            _set(pid, phase=f"Tournage du plan {i + 1} sur {len(p['scenes'])}", scene=i, detail="Mise en file…",
                 eta=est * remaining)
            prev = p["scenes"][i - 1] if i > 0 else None
            start = (p.get("key") if p.get("keyframe") else None) if i == 0 else (prev.get("last") if prev else None)
            try:
                f = await _run_prompt(job, pid, graph_h3(scene_prompt(p, i), w, h, start, f"story_studio/{pid}_s{i + 1:02d}"), "11", "12",
                                      {"1": "Chargement du modèle vidéo", "3": "Chargement du text encoder", "6": "Lecture du plan",
                                       "12": "Décodage de la vidéo", "13": "Création du son", "15": "Enregistrement"},
                                      k / steps, 1 / steps)
            except Stopped:
                raise
            except Exception as e:
                p = _load(pid)
                p["scenes"][i]["status"] = "err"
                _save(p)
                raise RuntimeError(f"Plan {i + 1} : {e}")
            _set(pid, detail="Raccord avec le plan suivant…")
            name = "story_" + re.sub(r"[^A-Za-z0-9_.-]", "_", os.path.splitext(f["filename"])[0]) + "_last.png"
            await asyncio.to_thread(ss._last_frame, ss._output_path(f), os.path.join(folder_paths.get_input_directory(), name))
            p = _load(pid)
            s = p["scenes"][i]
            s.update(clip=f, last=name, status="done")
            if only is not None and i + 1 < len(p["scenes"]) and p["scenes"][i + 1].get("clip"):
                p["scenes"][i + 1]["status"] = "stale"
            p["film"] = None
            _save(p)
            took = time.time() - ts
            _stat_scene(p.get("quality", "sd"), took)
            est = (est + took) / 2
            k += 1
        p = _load(pid)
        if all(x.get("clip") for x in p["scenes"]):
            await _assemble_project(pid)
            p = _load(pid)
            _event("film", pid, p["title"], f"Ton film est prêt ({len(p['scenes']) * SCENE_SECONDS} s).")
        else:
            _event("shot", pid, p["title"], "Tournage terminé.")
    finally:
        p = _load(pid)
        changed = False
        for x in p["scenes"]:
            if x.get("status") in ("queued", "run"):
                x["status"] = "done" if x.get("clip") else "todo"
                changed = True
        if changed:
            _save(p)


async def _assemble_project(pid):
    p = _load(pid)
    clips = [s["clip"] for s in p["scenes"] if s.get("clip")]
    if not clips:
        raise RuntimeError("Aucun plan tourné.")
    _set(pid, phase="Montage", detail=f"Assemblage de {len(clips)} plans…", pct=0.98, scene=None)
    sub = "story_studio"
    os.makedirs(os.path.join(folder_paths.get_output_directory(), sub), exist_ok=True)
    name = re.sub(r"[^A-Za-z0-9_-]", "_", p.get("title") or "film")[:60] + "_film_" + time.strftime("%Y%m%d-%H%M%S") + ".mp4"
    await asyncio.to_thread(ss._assemble, [ss._output_path(c) for c in clips], os.path.join(folder_paths.get_output_directory(), sub, name))
    p = _load(pid)
    p["film"] = {"filename": name, "subfolder": sub, "type": "output"}
    _save(p)


async def job_assemble(job):
    await _assemble_project(job["p"])


SAMPLERS = ("KSampler", "KSamplerAdvanced", "SamplerCustomAdvanced", "SamplerCustom")
LOADER_NAMES = {"UNETLoader": "Chargement du modèle", "CheckpointLoaderSimple": "Chargement du modèle", "CLIPLoader": "Chargement de l'encodeur de texte",
                "VAELoader": "Chargement du VAE", "VAEDecode": "Décodage", "VAEDecodeTiled": "Décodage", "VAEDecodeAudio": "Création du son",
                "SaveImage": "Enregistrement", "SaveVideo": "Enregistrement", "CreateVideo": "Montage"}


async def job_media(job):
    """One image or one video from the Images / Video pages, run in the same queue as the films."""
    pid, kind, graph = job["p"], job["type"], job["graph"]
    sampler = next((k for k, v in graph.items() if v.get("class_type") in SAMPLERS), None)
    decode = next((k for k, v in graph.items() if str(v.get("class_type", "")).startswith("VAEDecode") and "Audio" not in v.get("class_type")), None)
    names = {k: LOADER_NAMES[v["class_type"]] for k, v in graph.items() if v.get("class_type") in LOADER_NAMES}
    _set(pid, phase="Préparation", detail="Libération de la carte graphique…", pct=0.02)
    await _stop_llm()
    f = await _run_prompt(job, pid, graph, sampler, decode, names, 0, 1,
                          want=r"\.(mp4|webm|mov)$" if kind == "video" else r"\.(png|jpe?g|webp)$")
    m = job.get("meter") or {}
    secs = time.time() - _status(pid).get("started", time.time())
    meta = dict(job.get("meta") or {})
    item = dict(meta, filename=f["filename"], subfolder=f.get("subfolder", ""), type=f.get("type", "output"),
                prompt=str(meta.get("prompt") or "")[:4000], t=time.time(), seconds=round(secs, 2),
                wh=round(m.get("wh", 0), 4), gpu_wh=round(m.get("gpu_wh", 0), 4), eur=round(m.get("eur", 0), 6))
    if meta.get("private"):
        # private mode: never in the open library, the page encrypts it into the playlist
        from . import story_vault
        item.pop("private", None)
        item.pop("private_wipe", None)
        story_vault.add_pending(meta["private"], kind, item, meta.get("private_wipe") or [])
        item = dict(item, private=True)
    else:
        with _img_lock:
            items = _media(kind)
            items.insert(0, item)
            _save_media(kind, items)
    _set(pid, result=item)
    if kind == "video":
        _event("video", pid, "Vidéo", f"Ta vidéo est prête ({dur_txt(secs)} de calcul).")


def dur_txt(s):
    s = int(s)
    return f"{s // 60} min {s % 60:02d}" if s >= 60 else f"{s} s"


RUNNERS = {"write": job_write, "rewrite": job_rewrite, "shoot": job_shoot, "assemble": job_assemble, "image": job_media, "video": job_media}
LABELS = {"write": "Écriture", "rewrite": "Réécriture", "shoot": "Tournage", "assemble": "Montage", "image": "Image", "video": "Vidéo"}
MEDIA_TYPES = ("image", "video")
AFTER = {}          # job type -> function(job) called once the job's energy meter is final (instead of film stats)
QUIET = set()       # job types that never raise a desktop notification on error


async def _worker_loop():
    global _current
    asyncio.ensure_future(_ws_listener())
    while True:
        while not _queue:
            _wake.clear()
            await _wake.wait()
        job = _queue.pop(0)
        _refresh_queue_positions()
        _current = job
        pid = job["p"]
        _set(pid, state="running", job=job["type"], label=LABELS[job["type"]], phase=LABELS[job["type"]], detail="", pct=0,
             error=None, scene=job.get("i"), started=time.time(), eta=None)
        meter = asyncio.ensure_future(_meter(job))
        try:
            await RUNNERS[job["type"]](job)
            _set(pid, state="idle", job=None, phase="", detail="", pct=None, scene=None, eta=None)
        except Stopped:
            _set(pid, state="idle", job=None, phase="", detail="Arrêté.", pct=None, scene=None, eta=None)
        except Exception as e:
            _set(pid, state="idle", job=None, phase="", detail="", pct=None, scene=None, eta=None, error=str(e))
            try:
                title = LABELS[job["type"]] if job["type"] in MEDIA_TYPES else _load(pid).get("title", "")
                if job["type"] != "image" and job["type"] not in QUIET:
                    _event("error", pid, title, str(e))
            except Exception:
                pass
        finally:
            job["done"] = True
            await meter
            if job["type"] in AFTER:
                try:
                    AFTER[job["type"]](job)
                except Exception:
                    pass
            elif job["type"] not in MEDIA_TYPES:
                _record(job)
            _current = None
            _prune()


def _prune():
    """Forgets the state of image / video jobs finished more than an hour ago."""
    now = time.time()
    for k in [k for k, v in STATUS.items() if k[:2] in ("m_", "c_") and v.get("state") == "idle" and now - v.get("t", now) > 3600]:
        STATUS.pop(k, None)


def _refresh_queue_positions():
    for n, j in enumerate(_queue):
        _set(j["p"], state="queued", job=j["type"], label=LABELS[j["type"]], queue_pos=n + 1 + (1 if _current else 0))


def enqueue(job):
    """Adds a job built by another module; returns its queue position (1 = runs now)."""
    _ensure_worker()
    _queue.append(job)
    _set(job["p"], state="queued", job=job["type"], label=LABELS.get(job["type"], job["type"]), error=None, result=None,
         script="", think="")
    _refresh_queue_positions()
    _wake.set()
    return len(_queue) + (1 if _current else 0)


def _ensure_worker():
    global _worker, _wake
    if _worker is None:
        _wake = asyncio.Event()
        _worker = asyncio.ensure_future(_worker_loop())


@routes.post("/story/job")
async def add_job(request):
    _ensure_worker()
    j = await request.json()
    if j.get("type") not in RUNNERS:
        raise web.HTTPBadRequest(text="type")
    if j["type"] in MEDIA_TYPES:
        g = j.get("graph")
        if not isinstance(g, dict) or not g or len(json.dumps(g)) > 400000:
            raise web.HTTPBadRequest(text="graph")
        job = {"type": j["type"], "p": "m_%012x" % random.getrandbits(48), "graph": g, "meta": j.get("meta") or {}}
        _queue.append(job)
        _set(job["p"], state="queued", job=job["type"], label=LABELS[job["type"]], kind=job["type"], meta=job["meta"], error=None, result=None)
        _refresh_queue_positions()
        _wake.set()
        return web.json_response({"ok": True, "p": job["p"], "queue": len(_queue) + (1 if _current else 0)})
    ss._safe_id(j.get("p"))
    if not os.path.exists(os.path.join(ss.PROJECTS_DIR, j["p"] + ".json")):
        raise web.HTTPNotFound()
    if any(x["p"] == j["p"] and x["type"] == j["type"] for x in _queue) or (_current and _current["p"] == j["p"]):
        return web.json_response({"error": "Ce film a déjà une tâche en cours."}, status=409)
    job = {"type": j["type"], "p": j["p"], "i": j.get("i"), "ask": j.get("ask"), "only": j.get("only")}
    _queue.append(job)
    _refresh_queue_positions()
    _wake.set()
    return web.json_response({"ok": True, "queue": len(_queue) + (1 if _current else 0)})


@routes.post("/story/stop")
async def stop_job(request):
    j = await request.json()
    pid = j.get("p")
    _queue[:] = [x for x in _queue if x["p"] != pid]
    if _current and _current["p"] == pid:
        _current["cancel"] = True
        if _current.get("prompt_id"):
            try:
                async with aiohttp.ClientSession() as s:
                    await s.post(_base() + "/interrupt", json={"prompt_id": _current["prompt_id"]})
            except Exception:
                pass
    else:
        _set(pid, state="idle", job=None)
    _refresh_queue_positions()
    return web.json_response({"ok": True})


@routes.get("/story/status")
async def status(request):
    _ensure_worker()
    pid = request.query.get("p")
    jobs = ([_current] if _current else []) + list(_queue)
    out = {"busy": sorted(busy_pids()), "current": _current["p"] if _current else None, "queue": [x["p"] for x in _queue],
           "jobs": [{"p": x["p"], "type": x["type"], "meta": x.get("meta"), "state": _status(x["p"]).get("state"),
                     "pct": _status(x["p"]).get("pct"), "detail": _status(x["p"]).get("detail"), "phase": _status(x["p"]).get("phase"),
                     "queue_pos": _status(x["p"]).get("queue_pos")} for x in jobs],
           "events": EVENTS[-1]["id"] if EVENTS else 0}
    if pid:
        st = dict(_status(pid))
        path = os.path.join(ss.PROJECTS_DIR, pid + ".json")
        st["updated"] = os.path.getmtime(path) if os.path.exists(path) else 0
        out["project"] = st
    return web.json_response(out)


@routes.get("/story/events")
async def events(request):
    since = int(request.query.get("since", "0"))
    return web.json_response([e for e in EVENTS if e["id"] > since])


@routes.get("/story/stats")
async def stats_route(request):
    g = _stats().get("stats", {})
    return web.json_response({"total": g, "price_hp": S.get("price_kwh_hp"), "price_hc": S.get("price_kwh_hc"),
                              "hc": [S.get("hc_start_hour"), S.get("hc_end_hour")], "pc_extra_watts": S.get("pc_extra_watts")})


# ---------------------------------------------------------------- image library (Images page)
import collections
import threading

_power = collections.deque(maxlen=3600)          # (time, gpu watts), one sample every 2 s ≈ 2 h
MEDIA_FILES = {"image": os.path.join(ss.PROJECTS_DIR, "_images.json"), "video": os.path.join(ss.PROJECTS_DIR, "_videos.json")}
_img_lock = threading.Lock()


def _sampler():
    while True:
        w = _gpu_watts()
        if w is not None:
            _power.append((time.time(), w))
        time.sleep(2)


threading.Thread(target=_sampler, daemon=True, name="plan-sequence-power").start()


def energy_between(t0, t1):
    """Measured GPU energy (+ estimate for the rest of the PC) between two times: (wh, gpu_wh, eur)."""
    pts = [(t, w) for t, w in list(_power) if t0 - 2 <= t <= t1 + 2]
    if not pts:
        return 0.0, 0.0, 0.0
    gpu_wh = 0.0
    for (ta, wa), (tb, wb) in zip(pts, pts[1:]):
        a, b = max(ta, t0), min(tb, t1)
        if b > a:
            gpu_wh += (wa + wb) / 2 * (b - a) / 3600
    wh = gpu_wh + S.get("pc_extra_watts") * (t1 - t0) / 3600
    return wh, gpu_wh, wh / 1000 * _price(t1)


def _media(kind):
    try:
        with open(MEDIA_FILES[kind], encoding="utf-8") as fh:
            return json.load(fh)
    except Exception:
        return []


def _save_media(kind, items):
    tmp = MEDIA_FILES[kind] + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(items, fh, ensure_ascii=False, indent=1)
    os.replace(tmp, MEDIA_FILES[kind])


def recycle(paths):
    """Sends files to the Windows Recycle Bin (deletes them on other systems)."""
    paths = [os.path.abspath(x) for x in paths if x and os.path.isfile(x)]
    if not paths:
        return 0
    if os.name != "nt":
        for x in paths:
            os.remove(x)
        return len(paths)
    import ctypes
    from ctypes import wintypes

    class SHFILEOPSTRUCTW(ctypes.Structure):
        _fields_ = [("hwnd", wintypes.HWND), ("wFunc", wintypes.UINT), ("pFrom", wintypes.LPCWSTR), ("pTo", wintypes.LPCWSTR),
                    ("fFlags", ctypes.c_uint16), ("fAnyOperationsAborted", wintypes.BOOL), ("hNameMappings", ctypes.c_void_p),
                    ("lpszProgressTitle", wintypes.LPCWSTR)]
    # FO_DELETE with FOF_ALLOWUNDO | FOF_NOCONFIRMATION | FOF_NOERRORUI | FOF_SILENT
    op = SHFILEOPSTRUCTW(None, 3, "\0".join(paths) + "\0\0", None, 0x0040 | 0x0010 | 0x0400 | 0x0004, False, None, None)
    ctypes.windll.shell32.SHFileOperationW(ctypes.byref(op))
    return len(paths)


def _kind(request):
    k = request.match_info["kind"]
    if k not in MEDIA_FILES:
        raise web.HTTPNotFound()
    return k


@routes.post("/story/media/{kind}/record")
async def media_record(request):
    kind = _kind(request)
    j = await request.json()
    secs = max(0.5, min(float(j.get("seconds") or 0), 7200))
    t1 = time.time()
    wh, gpu_wh, eur = energy_between(t1 - secs, t1)
    files = [i for i in (j.get("files") or []) if isinstance(i, dict) and i.get("filename")]
    share = max(1, len(files))
    meta = {k: j.get(k) for k in ("prompt", "w", "h", "edit", "engine", "duration") if j.get(k) is not None}
    meta["prompt"] = (meta.get("prompt") or "")[:4000]
    with _img_lock:
        items = _media(kind)
        for i in files:
            items.insert(0, dict(meta, filename=i["filename"], subfolder=i.get("subfolder", ""), type=i.get("type", "output"),
                                 t=t1, seconds=round(secs / share, 2), wh=round(wh / share, 4), gpu_wh=round(gpu_wh / share, 4),
                                 eur=round(eur / share, 6)))
        _save_media(kind, items)
    return web.json_response({"ok": True, "wh": wh, "eur": eur})


@routes.get("/story/media/{kind}")
async def media_list(request):
    items = _media(_kind(request))
    tot = {"count": len(items), "seconds": sum(i.get("seconds", 0) for i in items), "wh": sum(i.get("wh", 0) for i in items),
           "eur": sum(i.get("eur", 0) for i in items)}
    return web.json_response({"items": items, "total": tot})


def media_take(kind, filename, subfolder=""):
    """Removes an item from a library list; returns the paths of its files (not deleted here)."""
    def hit(i):
        return i["filename"] == filename and i.get("subfolder", "") == (subfolder or "")
    with _img_lock:
        items = _media(kind)
        gone = [i for i in items if hit(i)]
        _save_media(kind, [i for i in items if not hit(i)])
    return [ss._output_path(i) for i in gone]


def media_add(kind, entry):
    with _img_lock:
        items = _media(kind)
        items.insert(0, entry)
        _save_media(kind, items)


@routes.post("/story/media/{kind}/delete")
async def media_delete(request):
    """Removes an item from the library and sends its file to the Recycle Bin."""
    kind = _kind(request)
    j = await request.json()
    paths = media_take(kind, j.get("filename"), j.get("subfolder", ""))
    n = await asyncio.to_thread(recycle, paths)
    return web.json_response({"ok": True, "recycled": n})


def film_files(pid):
    """Every file of a film: project, clips, assembled film, opening image and continuity frames."""
    path = os.path.join(ss.PROJECTS_DIR, pid + ".json")
    if not os.path.exists(path):
        raise web.HTTPNotFound()
    p = _load(pid)
    files = [path]
    for sc in p.get("scenes", []):
        if sc.get("clip"):
            files.append(ss._output_path(sc["clip"]))
        if sc.get("last"):
            files.append(os.path.join(folder_paths.get_input_directory(), os.path.basename(sc["last"])))
    if p.get("film"):
        files.append(ss._output_path(p["film"]))
    if p.get("key"):
        files.append(os.path.join(folder_paths.get_output_directory(), *p["key"].replace(" [output]", "").split("/")))
    return files


@routes.post("/story/film/{pid}/delete")
async def film_delete(request):
    """Deletes a film: project, clips, assembled film, opening image and continuity frames (to the Recycle Bin)."""
    pid = ss._safe_id(request.match_info["pid"])
    if pid in busy_pids():
        return web.json_response({"error": "Ce film est en cours de travail : arrête-le d'abord."}, status=409)
    files = film_files(pid)
    n = await asyncio.to_thread(recycle, files)
    STATUS.pop(pid, None)
    return web.json_response({"ok": True, "recycled": n})
