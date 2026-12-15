"""Pictures read by the text model (llama-server with its vision file, "mmproj").

  POST /story/project/{pid}/start          raw image bytes: the opening image of a film (the film starts on it)
  POST /story/project/{pid}/start/clear    forget that opening image
  GET/POST /story/vision/fetch             state of / start the download of the text model's vision file
  POST /story/vision/suggest               {filename, subfolder, prompt?, ask?}: the model looks at an image of the
                                           library and proposes edits to take it further
"""
import asyncio
import base64
import glob
import hashlib
import io
import json
import os
import re
import shutil
import time

import aiohttp
from aiohttp import web

CFG = {}       # filled by setup(): see setup_comfy() for the keys


# ---------------------------------------------------------------- vision file and llama-server
def find_mmproj():
    """The vision file: the one set in Réglages, else an mmproj*.gguf next to the text model."""
    p = (CFG["mmproj_setting"]() or "").strip().strip('"')
    if p and os.path.isfile(p):
        return p
    model = CFG["model_setting"]() or ""
    if model:
        hits = sorted(glob.glob(os.path.join(os.path.dirname(model), "*mmproj*.gguf")))
        if hits:
            return hits[0]
    return ""


async def has_vision():
    try:
        async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=3)) as s:
            async with s.get(CFG["llama_url"] + "/props") as r:
                j = await r.json(content_type=None)
                return bool((j.get("modalities") or {}).get("vision"))
    except Exception:
        return False


NO_VISION = ("Le modèle de texte ne sait pas encore lire les images : il lui faut son fichier de vision (mmproj…gguf). "
             "Mets-le à côté du modèle ou indique son chemin dans Réglages.")


async def ensure_vision():
    """Starts (or restarts) llama-server with its vision file. Returns an error message, or None."""
    if await CFG["llm_up"]():
        if await has_vision():
            return None
        if not CFG["ours_running"]():
            return "Le serveur de texte lancé à part ne lit pas les images (lance-le avec --mmproj)."
        await CFG["kill_ours"]()
    if not find_mmproj():
        return NO_VISION
    err = await CFG["start_llm"]()
    if err:
        return err
    return None if await has_vision() else NO_VISION


# ---------------------------------------------------------------- download of the vision file
# text model (file name, lower case) -> Hugging Face repository, vision file, approximate size
KNOWN = [
    (r"qwen4-35b-a3b", "AtomicChat/Qwen4-35B-A3B-Uncensored-GGUF", "mmproj-Qwen4-35B-A3B-F16.gguf", 899_000_000),
]
DL = {"state": "idle", "done": 0, "total": 0, "error": ""}


def known_vision():
    name = os.path.basename(CFG["model_setting"]() or "").lower()
    for rx, repo, fname, size in KNOWN:
        if name and re.search(rx, name):
            return {"repo": repo, "file": fname, "size": size}
    return None


async def _download(repo, fname, dest):
    hf = CFG.get("hf_url") or "https://huggingface.co"
    part = dest + ".part"
    try:
        async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=None, sock_connect=30, sock_read=120)) as s:
            async with s.get(f"{hf}/api/models/{repo}/tree/main") as r:
                if r.status != 200:
                    raise RuntimeError(f"Hugging Face ne répond pas ({r.status}).")
                tree = await r.json(content_type=None)
            meta = next((x for x in tree if x.get("path") == fname), None)
            if not meta:
                raise RuntimeError("Le fichier de vision n'est plus sur Hugging Face.")
            lfs = meta.get("lfs") or {}
            sha, DL["total"] = lfs.get("oid") or "", int(lfs.get("size") or meta.get("size") or 0)
            if shutil.disk_usage(os.path.dirname(dest)).free < DL["total"] + 200_000_000:
                raise RuntimeError("Pas assez de place sur le disque du modèle.")
            h = hashlib.sha256()
            async with s.get(f"{hf}/{repo}/resolve/main/{fname}") as r:
                if r.status != 200:
                    raise RuntimeError(f"Téléchargement refusé ({r.status}).")
                with open(part, "wb") as f:
                    async for chunk in r.content.iter_chunked(1 << 20):
                        await asyncio.to_thread(f.write, chunk)
                        h.update(chunk)
                        DL["done"] += len(chunk)
        if sha and h.hexdigest() != sha:
            raise RuntimeError("Le fichier est arrivé abîmé (empreinte différente). Réessaie.")
        os.replace(part, dest)
        DL["state"] = "done"
    except Exception as e:
        try:
            os.remove(part)
        except OSError:
            pass
        DL.update(state="error", error=str(e) or e.__class__.__name__)


async def fetch_state(request):
    k = known_vision()
    return web.json_response(dict(DL, have=bool(find_mmproj()), known=k))


async def fetch_start(request):
    if DL["state"] == "running":
        return web.json_response(dict(DL))
    if find_mmproj():
        DL.update(state="done", error="")
        return web.json_response(dict(DL))
    model = CFG["model_setting"]() or ""
    if not model or not os.path.isfile(model):
        return web.json_response({"error": "Modèle de texte introuvable : indique son chemin dans Réglages."}, status=400)
    k = known_vision()
    if not k:
        return web.json_response({"error": "Je ne connais pas le fichier de vision de ce modèle : télécharge le mmproj qui va avec "
                                           "et indique son chemin dans Réglages."}, status=400)
    DL.update(state="running", done=0, total=k["size"], error="")
    asyncio.get_running_loop().create_task(_download(k["repo"], k["file"], os.path.join(os.path.dirname(model), k["file"])))
    return web.json_response(dict(DL))


def data_uri(path, max_side=1024):
    from PIL import Image
    with Image.open(path) as im:
        im = im.convert("RGB")
        im.thumbnail((max_side, max_side))
        buf = io.BytesIO()
        im.save(buf, "JPEG", quality=90)
    return "data:image/jpeg;base64," + base64.b64encode(buf.getvalue()).decode()


def key_path(p):
    """File of a project's opening image (p["key"] is 'subfolder/name [output]')."""
    k = (p.get("key") or "").replace(" [output]", "")
    return os.path.join(CFG["output_dir"], *k.split("/")) if k else ""


async def writer_content(p, text):
    """The writer's user message: with the opening image when the film starts on a picture the user gave."""
    if not (p.get("start_image") and p.get("key")):
        return text
    path = key_path(p)
    if not os.path.isfile(path) or await ensure_vision():
        return text + "\nThe film opens on a picture chosen by the user; make scene 1 start calmly so it can begin from any still."
    return [{"type": "text", "text": text + "\nThe attached picture is the exact first frame of the film: scene 1 starts from it. "
                                            "Match it: same characters (looks, clothes), same place, same light and look. "
                                            "Write STYLE and CHARACTERS so they describe what is in this picture."},
            {"type": "image_url", "image_url": {"url": data_uri(path)}}]


# ---------------------------------------------------------------- opening image of a film
async def start_set(request):
    pid = CFG["safe_id"](request.match_info["pid"])
    if CFG["busy"](pid):
        return web.json_response({"error": "Ce film est en cours de travail."}, status=409)
    data = await request.read()
    from PIL import Image
    try:
        im = Image.open(io.BytesIO(data))
        im.load()
        im = im.convert("RGB")
    except Exception:
        return web.json_response({"error": "Ce fichier n'est pas une image lisible."}, status=400)
    p = CFG["load_project"](pid)
    old = key_path(p) if p.get("start_image") else ""
    sub = "story_studio"
    os.makedirs(os.path.join(CFG["output_dir"], sub), exist_ok=True)
    name = f"{pid}_start_{time.strftime('%Y%m%d-%H%M%S')}.png"
    im.save(os.path.join(CFG["output_dir"], sub, name))
    p = CFG["load_project"](pid)
    p.update(key=f"{sub}/{name} [output]", keyframe=True, start_image=True)
    CFG["save_project"](p)
    if old and os.path.isfile(old):
        os.remove(old)
    return web.json_response({"ok": True, "key": p["key"], "w": im.width, "h": im.height})


async def start_clear(request):
    pid = CFG["safe_id"](request.match_info["pid"])
    if CFG["busy"](pid):
        return web.json_response({"error": "Ce film est en cours de travail."}, status=409)
    p = CFG["load_project"](pid)
    if p.get("start_image"):
        path = key_path(p)
        p.pop("key", None)
        p.pop("start_image", None)
        CFG["save_project"](p)
        if path and os.path.isfile(path):
            os.remove(path)
    return web.json_response({"ok": True})


# ---------------------------------------------------------------- edit ideas for a picture
# the role is editable in Réglages (settings key retouch_prompt); this answer format is fixed, the page reads it
SUGGEST_FORMAT = ("Reply ONLY with JSON, no other text, in this exact shape:\n"
           '{"about": "<one sentence in French: what you see>", "ideas": [{"titre": "<French, at most 6 words>", '
           '"detail": "<one French sentence: what it changes and why it is better>", '
           '"prompt": "<the edit instruction in English for an image-editing model: imperative, precise, says what changes '
           'and what must stay the same>"}]}\nGive exactly {n} ideas.')


def _parse(text):
    text = re.sub(r"<think>.*?</think>", "", text or "", flags=re.S)
    a, b = text.find("{"), text.rfind("}")
    if a < 0 or b <= a:
        raise ValueError("no json")
    j = json.loads(text[a:b + 1])
    ideas = [{"titre": str(i.get("titre") or "")[:80], "detail": str(i.get("detail") or "")[:300], "prompt": str(i.get("prompt") or "")[:1500]}
             for i in (j.get("ideas") or []) if isinstance(i, dict) and i.get("prompt")]
    if not ideas:
        raise ValueError("no ideas")
    return {"about": CFG["undash"](str(j.get("about") or ""))[:400], "ideas": [{k: CFG["undash"](v) for k, v in i.items()} for i in ideas[:12]]}


async def suggest(request):
    j = await request.json()
    r = CFG["refuse_busy"]()
    if r is not None:
        return r
    if j.get("input"):                    # private mode: a temporary copy in the input folder
        base = os.path.realpath(CFG["input_dir"])
        path = os.path.realpath(os.path.join(base, *str(j["input"]).split("/")))
        if not path.startswith(base + os.sep):
            raise web.HTTPBadRequest(text="bad path")
    else:
        path = CFG["output_path"]({"filename": j.get("filename") or "", "subfolder": j.get("subfolder") or ""})
    if not os.path.isfile(path):
        return web.json_response({"error": "Image introuvable."}, status=404)
    err = await ensure_vision()
    if err:
        return web.json_response({"error": err, "vision_fetch": err == NO_VISION and bool(known_vision())}, status=400)
    text = "Here is the picture." + (f"\nIt was made from this prompt: {j['prompt'][:1500]}" if j.get("prompt") else "")
    if (j.get("ask") or "").strip():
        text += f"\nThe user wants to go in this direction: {j['ask'].strip()[:500]}"
    body = {"messages": [{"role": "system", "content": f"{CFG['suggest_prompt']().strip()}\n\n{SUGGEST_FORMAT.replace('{n}', str(CFG['suggest_count']()))}\n\n{CFG['rule']}\n\n{CFG['no_dash']}"},
                         {"role": "user", "content": [{"type": "text", "text": text}, {"type": "image_url", "image_url": {"url": data_uri(path)}}]}],
            "stream": False, "max_tokens": 4000, "temperature": 0.8}
    last = None
    for _ in range(2):                       # one retry if the answer is not clean JSON
        try:
            async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=600)) as s:
                async with s.post(CFG["llama_url"] + "/v1/chat/completions", json=body) as resp:
                    out = await resp.json(content_type=None)
            if out.get("error"):
                raise RuntimeError(str(out["error"].get("message") if isinstance(out["error"], dict) else out["error"]))
            return web.json_response(_parse(out["choices"][0]["message"].get("content") or ""))
        except (ValueError, KeyError, IndexError) as e:
            last = e
        except Exception as e:
            return web.json_response({"error": f"Le modèle n'a pas pu lire l'image : {e}"}, status=500)
    return web.json_response({"error": "Le modèle n'a pas rendu de suggestions lisibles. Réessaie."}, status=500)


def setup(routes, **cfg):
    CFG.update(cfg)
    routes.post("/story/project/{pid}/start")(start_set)
    routes.post("/story/project/{pid}/start/clear")(start_clear)
    routes.post("/story/vision/suggest")(suggest)
    routes.get("/story/vision/fetch")(fetch_state)
    routes.post("/story/vision/fetch")(fetch_start)


def setup_comfy():
    import asyncio
    import folder_paths
    from server import PromptServer
    from . import settings as S
    from . import story_jobs as sj
    from . import story_server as ss

    async def kill():
        await asyncio.to_thread(ss._kill_ours)
    setup(PromptServer.instance.routes, output_dir=os.path.realpath(folder_paths.get_output_directory()), llama_url=ss.LLAMA_URL,
          input_dir=os.path.realpath(folder_paths.get_input_directory()),
          mmproj_setting=lambda: S.get("llama_mmproj"), model_setting=lambda: S.get("llama_model"),
          llm_up=ss._llm_up, ours_running=ss._ours_running, kill_ours=kill, start_llm=ss.start_llm,
          safe_id=ss._safe_id, busy=lambda pid: pid in sj.busy_pids(), load_project=sj._load, save_project=sj._save,
          refuse_busy=ss._refuse_if_busy, output_path=ss._output_path,
          suggest_prompt=lambda: S.get("retouch_prompt"), suggest_count=lambda: S.get("retouch_ideas"), rule=S.LOCKED_RULE, no_dash=S.NO_DASH, undash=S.undash)
