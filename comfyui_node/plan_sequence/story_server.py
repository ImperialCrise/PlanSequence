"""Backend for the Story Studio page (web/story.html).

Routes (all under /story/):
  GET  llm/status          is the Qwen text server up, and did we start it
  POST llm/start           free ComfyUI's VRAM, start llama-server, wait until it answers
  POST llm/stop            stop the llama-server we started
  POST llm/chat            proxy (streaming) to llama-server's /v1/chat/completions
  GET  projects            list saved projects
  GET  project/{id}        load one
  POST project/{id}        save one
  POST lastframe           extract the last frame of an output video into input/
  POST assemble            join scene clips (video + audio) into one film
"""
import asyncio
import atexit
import json
import os
import re
import subprocess
import time
from fractions import Fraction

import aiohttp
from aiohttp import web

import folder_paths
import comfy.model_management as mm
from server import PromptServer

from . import settings as S

LLAMA_URL = "http://127.0.0.1:8080"
LLAMA_LOG = os.path.join(os.path.dirname(folder_paths.base_path), "story_llm.log")

PROJECTS_DIR = os.path.join(folder_paths.get_user_directory(), "story_studio")
os.makedirs(PROJECTS_DIR, exist_ok=True)

_proc = None  # llama-server started by us


def _ours_running():
    return _proc is not None and _proc.poll() is None


async def _llm_up(timeout=1.5):
    try:
        async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=timeout)) as s:
            async with s.get(LLAMA_URL + "/health") as r:
                return r.status == 200
    except Exception:
        return False


def _kill_ours():
    global _proc
    if _ours_running():
        _proc.terminate()
        try:
            _proc.wait(15)
        except subprocess.TimeoutExpired:
            _proc.kill()
    _proc = None


atexit.register(_kill_ours)

routes = PromptServer.instance.routes


@routes.get("/story/llm/status")
async def llm_status(request):
    return web.json_response({"up": await _llm_up(), "ours": _ours_running()})


async def start_llm():
    """Frees ComfyUI's VRAM and starts llama-server. Returns an error message, or None when it answers."""
    global _proc
    if await _llm_up():
        return None
    model, exe = S.get("llama_model"), S.get("llama_server")
    if not model or not os.path.exists(model):
        return "Modèle de texte introuvable : indique son chemin dans Réglages."
    # the graphics card cannot hold the video models and the text model together
    mm.unload_all_models()
    mm.soft_empty_cache(True)
    if not _ours_running():
        log = open(LLAMA_LOG, "w", encoding="utf-8", errors="replace")
        from . import story_vision
        mmproj = story_vision.find_mmproj()          # vision file: lets the model read pictures
        _proc = subprocess.Popen(
            [exe, "-m", model] + (["--mmproj", mmproj] if mmproj else []) + [
             "--host", "127.0.0.1", "--port", "8080", "-c", str(S.get("context")), "--fit", "on", "-fa", "on",
             "--jinja", "--temp", "0.8", "--top-k", "20", "--top-p", "0.95", "--min-p", "0"]
            + (["--reasoning-budget", "0"] if S.get("reasoning") == "off" else ["--reasoning-effort", S.get("reasoning")]),
            stdout=log, stderr=subprocess.STDOUT, cwd=os.path.dirname(exe) or None,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    t0 = time.time()
    while time.time() - t0 < 300:
        if _proc.poll() is not None:
            return "Le modèle de texte s'est arrêté au démarrage (voir story_llm.log)."
        if await _llm_up():
            return None
        await asyncio.sleep(1)
    return "Le modèle de texte ne répond pas."


@routes.post("/story/llm/start")
async def llm_start(request):
    r = _refuse_if_busy()
    if r and not await _llm_up():
        return r
    err = await start_llm()
    if err:
        return web.json_response({"error": err}, status=500)
    return web.json_response({"up": True, "ours": _ours_running()})


@routes.post("/story/llm/stop")
async def llm_stop(request):
    r = _refuse_if_busy()
    if r:
        return r
    was = _ours_running()
    await asyncio.to_thread(_kill_ours)
    up = await _llm_up()
    return web.json_response({"stopped": was, "up": up,
                              "external": up and not was})


@routes.post("/story/llm/chat")
async def llm_chat(request):
    body = await request.read()
    resp = web.StreamResponse(headers={"Content-Type": "text/event-stream", "Cache-Control": "no-cache"})
    await resp.prepare(request)
    try:
        async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=None, sock_read=600)) as s:
            async with s.post(LLAMA_URL + "/v1/chat/completions", data=body,
                              headers={"Content-Type": "application/json"}) as r:
                async for chunk in r.content.iter_any():
                    await resp.write(chunk)
    except (ConnectionResetError, asyncio.CancelledError):
        pass
    except Exception as e:
        await resp.write(("data: " + json.dumps({"error": str(e)}) + "\n\n").encode())
    return resp


def _safe_id(pid):
    if not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", pid or ""):
        raise web.HTTPBadRequest(text="bad id")
    return pid


@routes.get("/story/projects")
async def projects(request):
    """Films. A film made in private mode (p["private"] = playlist id) is listed only for the page in that mode."""
    priv = request.query.get("private", "")
    out = []
    for f in os.listdir(PROJECTS_DIR):
        if f.endswith(".json") and not f.startswith("_"):
            try:
                with open(os.path.join(PROJECTS_DIR, f), encoding="utf-8") as fh:
                    p = json.load(fh)
                if (p.get("private") or "") != priv:      # private mode: its films only; open mode: the open ones
                    continue
                poster = None
                if p.get("key"):
                    poster = {"name": p["key"], "type": "output"}
                else:
                    first = next((x for x in p.get("scenes", []) if x.get("last")), None)
                    if first:
                        poster = {"name": first["last"], "type": "input"}
                out.append({"id": p.get("id"), "title": p.get("title"), "updated": p.get("updated", 0),
                            "genre": p.get("genre", ""), "synopsis": p.get("synopsis", ""), "poster": poster,
                            "stats": p.get("stats"), "quality": p.get("quality"),
                            "scenes": len(p.get("scenes", [])),
                            "done": sum(1 for s in p.get("scenes", []) if s.get("clip")),
                            "film": bool(p.get("film")), "private": bool(p.get("private"))})
            except Exception:
                pass
    out.sort(key=lambda x: x["updated"], reverse=True)
    return web.json_response(out)


@routes.get("/story/project/{pid}")
async def project_get(request):
    path = os.path.join(PROJECTS_DIR, _safe_id(request.match_info["pid"]) + ".json")
    if not os.path.exists(path):
        raise web.HTTPNotFound()
    with open(path, encoding="utf-8") as fh:
        return web.json_response(json.load(fh))


@routes.post("/story/project/{pid}")
async def project_save(request):
    pid = _safe_id(request.match_info["pid"])
    from . import story_jobs
    if pid in story_jobs.busy_pids():
        return web.json_response({"error": "busy"}, status=409)
    data = await request.json()
    old = os.path.join(PROJECTS_DIR, pid + ".json")
    if os.path.exists(old):
        with open(old, encoding="utf-8") as fh:
            prev = json.load(fh)
        for k in ("stats", "film", "key", "start_image", "private"):          # owned by the server, never overwritten by the page
            if k in prev and k not in data:
                data[k] = prev[k]
        if "stats" in prev:
            data["stats"] = prev["stats"]
    data["updated"] = time.time()
    tmp = os.path.join(PROJECTS_DIR, pid + ".tmp")
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(data, fh, ensure_ascii=False, indent=1)
    os.replace(tmp, os.path.join(PROJECTS_DIR, pid + ".json"))
    return web.json_response({"ok": True})


@routes.delete("/story/project/{pid}")
async def project_delete(request):
    path = os.path.join(PROJECTS_DIR, _safe_id(request.match_info["pid"]) + ".json")
    if os.path.exists(path):
        os.remove(path)
    return web.json_response({"ok": True})


def _output_path(f):
    sub = (f.get("subfolder") or "").replace("\\", "/")
    name = f["filename"]
    base = os.path.realpath(folder_paths.get_output_directory())
    p = os.path.realpath(os.path.join(base, sub, name))
    if not p.startswith(base + os.sep):
        raise web.HTTPBadRequest(text="bad path")
    return p


def _last_frame(src, dst):
    import av
    with av.open(src) as c:
        last = None
        for frame in c.decode(video=0):
            last = frame
        last.to_image().save(dst)


@routes.post("/story/lastframe")
async def lastframe(request):
    f = await request.json()
    src = _output_path(f)
    name = "story_" + re.sub(r"[^A-Za-z0-9_.-]", "_", os.path.splitext(f["filename"])[0]) + "_last.png"
    dst = os.path.join(folder_paths.get_input_directory(), name)
    await asyncio.to_thread(_last_frame, src, dst)
    return web.json_response({"image": name})


def _assemble(paths, dst, fps=24):
    import av
    import numpy as np
    first = av.open(paths[0])
    vs0 = first.streams.video[0]
    w, h = vs0.codec_context.width, vs0.codec_context.height
    first.close()
    rate = 32000
    out = av.open(dst, "w")
    vs = out.add_stream("libx264", rate=fps)
    vs.width, vs.height, vs.pix_fmt = w, h, "yuv420p"
    vs.options = {"crf": "17", "preset": "medium"}
    aus = out.add_stream("aac", rate=rate)
    aus.layout = "stereo"
    vpts = 0
    apts = 0
    for p in paths:
        c = av.open(p)
        nframes = 0
        for frame in c.decode(video=0):
            img = frame.reformat(width=w, height=h, format="yuv420p")
            img.pts = vpts + nframes
            img.time_base = Fraction(1, fps)
            for pkt in vs.encode(img):
                out.mux(pkt)
            nframes += 1
        vpts += nframes
        c.close()
        # audio, trimmed / padded to the clip's video length so the film stays in sync
        target = int(round(nframes / fps * rate))
        chunks = []
        c = av.open(p)
        if c.streams.audio:
            rs = av.AudioResampler(format="fltp", layout="stereo", rate=rate)
            for af in c.decode(audio=0):
                for r in rs.resample(af):
                    chunks.append(r.to_ndarray())
            for r in rs.resample(None):
                chunks.append(r.to_ndarray())
        c.close()
        pcm = np.concatenate(chunks, axis=1) if chunks else np.zeros((2, 0), np.float32)
        if pcm.shape[1] < target:
            pcm = np.pad(pcm, ((0, 0), (0, target - pcm.shape[1])))
        pcm = np.ascontiguousarray(pcm[:, :target].astype(np.float32))
        for i in range(0, target, 1024):
            part = np.ascontiguousarray(pcm[:, i:i + 1024])
            af = av.AudioFrame.from_ndarray(part, format="fltp", layout="stereo")
            af.sample_rate = rate
            af.pts = apts
            af.time_base = Fraction(1, rate)
            apts += part.shape[1]
            for pkt in aus.encode(af):
                out.mux(pkt)
    for pkt in vs.encode(None):
        out.mux(pkt)
    for pkt in aus.encode(None):
        out.mux(pkt)
    out.close()


@routes.post("/story/assemble")
async def assemble(request):
    data = await request.json()
    paths = [_output_path(f) for f in data["clips"]]
    if not paths:
        raise web.HTTPBadRequest(text="no clips")
    sub = "story_studio"
    os.makedirs(os.path.join(folder_paths.get_output_directory(), sub), exist_ok=True)
    name = re.sub(r"[^A-Za-z0-9_-]", "_", data.get("name") or "film")[:60] + "_film_" + time.strftime("%Y%m%d-%H%M%S") + ".mp4"
    dst = os.path.join(folder_paths.get_output_directory(), sub, name)
    await asyncio.to_thread(_assemble, paths, dst)
    return web.json_response({"filename": name, "subfolder": sub, "type": "output"})


# ---------- app lifetime (desktop launcher) ----------
# The launcher sets ATELIER_AUTOQUIT=1: once no Atelier page has pinged for a while and nothing is
# generating, ComfyUI and Qwen shut down so the graphics card is not held by a hidden process.
import threading

_last_ping = None
AUTOQUIT = os.environ.get("ATELIER_AUTOQUIT") == "1"
IDLE_SECONDS = 90


def _shutdown():
    _kill_ours()
    os._exit(0)


@routes.post("/story/ping")
async def ping(request):
    global _last_ping
    _last_ping = time.time()
    return web.json_response({"ok": True, "autoquit": AUTOQUIT})


@routes.post("/story/quit")
async def quit_app(request):
    try:
        PromptServer.instance.prompt_queue.wipe_queue()
        import nodes
        nodes.interrupt_processing()
    except Exception:
        pass
    asyncio.get_running_loop().call_later(0.8, _shutdown)
    return web.json_response({"ok": True})


def _watchdog():
    while True:
        time.sleep(15)
        if not AUTOQUIT or _last_ping is None:
            continue
        busy = PromptServer.instance.prompt_queue.get_tasks_remaining() > 0
        if not busy and time.time() - _last_ping > IDLE_SECONDS:
            _shutdown()


threading.Thread(target=_watchdog, daemon=True).start()


# ---------------------------------------------------------------- engine panel (models in memory, VRAM)
def _gpu_info():
    try:
        out = subprocess.run(["nvidia-smi", "--query-gpu=name,memory.used,memory.total,temperature.gpu,power.draw,utilization.gpu",
                              "--format=csv,noheader,nounits"], capture_output=True, text=True, timeout=5,
                             creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)).stdout.strip().splitlines()[0]
        name, used, total, temp, power, util = [x.strip() for x in out.split(",")]
        return {"name": name, "used_mb": float(used), "total_mb": float(total), "temp": float(temp),
                "watts": float(power), "util": float(util)}
    except Exception:
        return None


def _describe(patcher):
    m = patcher.model
    cls = m.__class__.__name__
    inner = getattr(m, "diffusion_model", None)
    icls = inner.__class__.__name__ if inner is not None else ""
    low = (cls + " " + icls).lower()
    if inner is not None:
        kind = "Modèle de diffusion"
        if "minimax" in low or "h3" in low:
            name = "Sulphur-3 · MiniMax-H3 (vidéo)"
        elif "qwen" in low:
            name = "Qwen-Image 2.1 (image)"
        elif "ltx" in low or "lightricks" in low:
            name = "LTX-2.5 (vidéo)"
        else:
            name = icls or cls
    elif "vae" in low or "autoencoder" in low or "decoder" in low:
        kind = "VAE"
        name = {"wanvae": "VAE de Qwen-Image"}.get(cls.lower(), "VAE MiniMax-H3" if "minimax" in low or "h3" in low else cls)
        if "audio" in low:
            name = "VAE audio MiniMax-H3"
    else:
        kind = "Encodeur de texte"
        if "qwenimage" in low:
            name = "Qwen3-VL 8B · encodeur de Qwen-Image"
        elif "minimax" in low:
            name = "Qwen3-VL 32B · encodeur de MiniMax-H3"
        elif "ltx" in low or "gemma" in low:
            name = "Encodeur de LTX-2.5"
        else:
            name = cls.rstrip("_")
    return kind, name, (icls or cls).rstrip("_")


@routes.get("/story/engine")
async def engine(request):
    gpu = await asyncio.to_thread(_gpu_info)
    models = []
    for lm in list(mm.current_loaded_models):
        p = lm.model
        if p is None:
            continue
        try:
            kind, name, tech = _describe(p)
            models.append({"id": str(id(p)), "kind": kind, "name": name, "tech": tech,
                           "size_mb": round(lm.model_memory() / 2**20), "vram_mb": round(lm.model_loaded_memory() / 2**20),
                           "dtype": str(getattr(p.model, "manual_cast_dtype", None) or getattr(p.model, "dtype", "") or "").replace("torch.", "")})
        except Exception:
            pass
    up = await _llm_up()
    llm = {"up": up, "ours": _ours_running(), "file": os.path.basename(S.get("llama_model")),
           "configured": bool(S.get("llama_model") and os.path.exists(S.get("llama_model")))}
    if up:
        try:
            async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=2)) as s:
                async with s.get(LLAMA_URL + "/props") as r:
                    props = await r.json()
            llm["ctx"] = (props.get("default_generation_settings") or {}).get("n_ctx")
            llm["name"] = os.path.basename(props.get("model_path", "")) or llm["file"]
        except Exception:
            pass
    q = PromptServer.instance.prompt_queue
    from . import story_jobs
    cur = story_jobs._current
    return web.json_response({"gpu": gpu, "models": models, "llm": llm, "ram": _ram(),
                              "busy": q.get_tasks_remaining() > 0 or cur is not None,
                              "task": story_jobs.LABELS[cur["type"]] if cur else None, "waiting": len(story_jobs._queue)})


def _ram():
    try:
        import psutil
        v = psutil.virtual_memory()
        return {"used_mb": round((v.total - v.available) / 2**20), "total_mb": round(v.total / 2**20)}
    except Exception:
        return None


def _refuse_if_busy():
    from . import story_jobs
    if story_jobs._current is not None:
        return web.json_response({"error": f"Le studio travaille ({story_jobs.LABELS[story_jobs._current['type']].lower()} en cours) : attends la fin ou arrête la tâche."}, status=409)
    if PromptServer.instance.prompt_queue.get_tasks_remaining() > 0:
        return web.json_response({"error": "Une génération est en cours : attends qu'elle finisse."}, status=409)


@routes.post("/story/engine/unload")
async def engine_unload(request):
    r = _refuse_if_busy()
    if r:
        return r
    j = await request.json()
    target = j.get("id")
    for lm in list(mm.current_loaded_models):
        p = lm.model
        if p is not None and (target == "all" or str(id(p)) == target):
            mm.unload_model_and_clones(p, all_devices=True)
    if target == "all":
        mm.unload_all_models()
    mm.soft_empty_cache(True)
    return web.json_response({"ok": True})


# ---------------------------------------------------------------- settings page
@routes.get("/story/settings")
async def settings_get(request):
    from . import story_chat
    return web.json_response({"values": S.current(), "defaults": S.defaults(), "locked_rule": S.LOCKED_RULE, "chat_rule": story_chat.CHAT_RULE,
                              "llm_running": _ours_running()})


@routes.post("/story/settings")
async def settings_post(request):
    try:
        S.save(await request.json())
    except (ValueError, TypeError) as e:
        return web.json_response({"error": f"Valeur invalide : {e}"}, status=400)
    return web.json_response({"ok": True, "values": S.current()})
