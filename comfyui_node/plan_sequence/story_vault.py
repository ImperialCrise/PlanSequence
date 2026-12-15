"""Private playlists: encrypted media behind a password.

Everything is encrypted in the page (Web Crypto, AES-256-GCM, key from PBKDF2-SHA256 of the password);
the server only ever stores ciphertext and never sees the password or the key. Putting a picture, a video or a
film in a playlist encrypts it here, then wipes the original files (overwritten, then deleted: not the Recycle Bin).

Routes (all but the list and salt need the header X-Vault-Auth, a token derived from the password):
  GET  /story/vault                         playlists: id, name, count, created
  POST /story/vault/create                  {name, salt, iter, auth}
  GET  /story/vault/{v}/salt                {salt, iter}
  POST /story/vault/{v}/open                items (encrypted metadata)
  POST /story/vault/{v}/up/{u}?i=n          upload part n of an encrypted (or, to restore, decrypted) file
  POST /story/vault/{v}/commit              {up, kind, size, chunk, iv, meta, src}  store an item, wipe its source
  GET  /story/vault/{v}/item/{i}            encrypted bytes of an item
  POST /story/vault/{v}/item/{i}/delete
  POST /story/vault/{v}/item/{i}/restore    {up, filename, kind, info}  back to the open library
  POST /story/vault/{v}/rename              {name}
  POST /story/vault/{v}/delete              the playlist and all its items
"""
import asyncio
import hashlib
import hmac
import json
import os
import re
import secrets
import shutil
import threading
import time

from aiohttp import web

MAX_PART = 64 * 1024 * 1024
_lock = threading.Lock()
_ups = {}                   # upload id -> next part index
CFG = {}                    # filled by setup(): dir, output_dir, media_take, media_add, film_files, film_busy, film_forget


def _dir():
    d = CFG["dir"]
    os.makedirs(d, exist_ok=True)
    return d


def _index_path():
    return os.path.join(_dir(), "playlists.json")


def _load():
    try:
        with open(_index_path(), encoding="utf-8") as fh:
            return json.load(fh)
    except Exception:
        return []


def _save(lists):
    tmp = _index_path() + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(lists, fh, ensure_ascii=False)
    os.replace(tmp, _index_path())


def _id(x):
    if not re.fullmatch(r"[A-Za-z0-9_-]{6,64}", x or ""):
        raise web.HTTPBadRequest(text="bad id")
    return x


def _hash(token):
    return hashlib.sha256(bytes.fromhex(token)).hexdigest()


def wipe(path):
    """Overwrites a file with zeros, then deletes it (best effort: SSDs may keep old blocks until TRIM)."""
    try:
        if not os.path.isfile(path):
            return False
        n = os.path.getsize(path)
        with open(path, "r+b", buffering=0) as fh:
            block = b"\0" * (1 << 20)
            while n > 0:
                k = min(n, len(block))
                fh.write(block[:k])
                n -= k
            os.fsync(fh.fileno())
        os.remove(path)
        return True
    except Exception:
        try:
            os.remove(path)
            return True
        except Exception:
            return False


def _vault(request, auth=True):
    """The playlist of the request (checks the password token)."""
    vid = _id(request.match_info["v"])
    for v in _load():
        if v["id"] == vid:
            if auth:
                tok = request.headers.get("X-Vault-Auth", "")
                try:
                    ok = hmac.compare_digest(_hash(tok), v["auth"])
                except ValueError:
                    ok = False
                if not ok:
                    raise web.HTTPForbidden(text="Mot de passe incorrect.")
            return v
    raise web.HTTPNotFound()


def _vdir(vid):
    d = os.path.join(_dir(), vid)
    os.makedirs(d, exist_ok=True)
    return d


def _update(vid, fn):
    with _lock:
        lists = _load()
        for v in lists:
            if v["id"] == vid:
                r = fn(v)
                _save(lists)
                return r
    raise web.HTTPNotFound()


def _public(v):
    # nothing about the content without the password: not even how many items or how big
    return {"id": v["id"], "name": v["name"], "created": v.get("created")}


# ---------------------------------------------------------------- made in private mode, waiting to be encrypted
# A picture or a video generated in private mode never enters the open library: it waits here (not listed anywhere
# else) until a page of the private mode encrypts it into its playlist, which then wipes the clear files.
_plock = threading.Lock()


def _pending_path():
    return os.path.join(_dir(), "pending.json")


def _pending():
    try:
        with open(_pending_path(), encoding="utf-8") as fh:
            return json.load(fh)
    except Exception:
        return []


def _save_pending(items):
    tmp = _pending_path() + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(items, fh, ensure_ascii=False)
    os.replace(tmp, _pending_path())


def add_pending(vid, kind, item, wipe_inputs=()):
    """Called by the job runner: a result of the private mode, for playlist vid."""
    with _plock:
        items = _pending()
        items.append({"id": secrets.token_hex(8), "vid": str(vid), "kind": kind, "item": item,
                      "wipe": [os.path.basename(str(x)) for x in wipe_inputs if x], "t": time.time()})
        _save_pending(items)


def _take_pending(vid, pend_id):
    with _plock:
        items = _pending()
        hit = [x for x in items if x["id"] == pend_id and x["vid"] == vid]
        _save_pending([x for x in items if x not in hit])
    return [CFG["output_path"](x["item"]) for x in hit]


# pictures sent to ComfyUI's input folder in private mode (edit sources, start images): wiped when the private mode
# is locked, and at the next start if the app was closed before
def _inputs_path():
    return os.path.join(_dir(), "inputs.json")


def _inputs():
    try:
        with open(_inputs_path(), encoding="utf-8") as fh:
            return json.load(fh)
    except Exception:
        return []


async def inputs_add(request):
    name = str((await request.json()).get("name") or "").replace("\\", "/")
    if not name or ".." in name.split("/"):
        raise web.HTTPBadRequest(text="bad name")
    with _plock:
        names = _inputs()
        if name not in names:
            names.append(name)
        with open(_inputs_path(), "w", encoding="utf-8") as fh:
            json.dump(names, fh)
    return web.json_response({"ok": True})


def wipe_inputs():
    with _plock:
        names = _inputs()
        try:
            os.remove(_inputs_path())
        except OSError:
            pass
    base = os.path.realpath(CFG["input_dir"])
    n = 0
    for name in names:
        p = os.path.realpath(os.path.join(base, *name.split("/")))
        if p.startswith(base + os.sep) and wipe(p):
            n += 1
    return n


async def inputs_wipe(request):
    return web.json_response({"ok": True, "wiped": await asyncio.to_thread(wipe_inputs)})


async def vault_adopt(request):
    """A film not assembled yet goes private: hidden from the open mode, worked on in the private mode, and
    encrypted into the playlist as soon as it is assembled."""
    v = _vault(request)
    pid = _id((await request.json()).get("pid"))
    CFG["film_mark"](pid, v["id"])
    return web.json_response({"ok": True})


async def vault_pending(request):
    v = _vault(request)
    return web.json_response([{"id": x["id"], "kind": x["kind"], "item": x["item"]} for x in _pending() if x["vid"] == v["id"]])


async def vault_list(request):
    return web.json_response([_public(v) for v in _load()])


async def vault_create(request):
    j = await request.json()
    name = (j.get("name") or "").strip()[:80] or "Playlist privée"
    salt, auth, it = j.get("salt") or "", j.get("auth") or "", int(j.get("iter") or 0)
    if not re.fullmatch(r"[0-9a-f]{32,128}", salt) or not re.fullmatch(r"[0-9a-f]{64}", auth) or it < 100000:
        raise web.HTTPBadRequest(text="bad vault")
    v = {"id": secrets.token_hex(8), "name": name, "salt": salt, "iter": it, "auth": _hash(auth), "created": time.time(), "items": []}
    with _lock:
        lists = _load()
        lists.insert(0, v)
        _save(lists)
    return web.json_response(_public(v))


async def vault_salt(request):
    v = _vault(request, auth=False)
    return web.json_response({"salt": v["salt"], "iter": v["iter"], "name": v["name"]})


async def vault_open(request):
    v = _vault(request)
    return web.json_response({"id": v["id"], "name": v["name"], "items": v.get("items", [])})


async def vault_upload(request):
    v = _vault(request)
    up = _id(request.match_info["u"])
    i = int(request.query.get("i", "0"))
    data = await request.read()
    if len(data) > MAX_PART:
        raise web.HTTPRequestEntityTooLarge(max_size=MAX_PART, actual_size=len(data))
    part = os.path.join(_vdir(v["id"]), up + ".part")
    if i == 0:
        _ups[up] = 0
        if os.path.exists(part):
            wipe(part)
    if _ups.get(up) != i:
        raise web.HTTPConflict(text="part out of order")

    def write():
        with open(part, "ab") as fh:
            fh.write(data)
    await asyncio.to_thread(write)
    _ups[up] = i + 1
    return web.json_response({"ok": True})


def _take_part(vid, up):
    part = os.path.join(_vdir(vid), _id(up) + ".part")
    if not os.path.isfile(part):
        raise web.HTTPBadRequest(text="nothing uploaded")
    _ups.pop(up, None)
    return part


async def vault_commit(request):
    v = _vault(request)
    j = await request.json()
    kind = j.get("kind") if j.get("kind") in ("image", "video", "film") else "image"
    src = j.get("src") or {}
    # check the source before touching anything
    if src.get("type") == "film":
        fid = _id(src.get("pid"))
        if CFG["film_busy"](fid):
            raise web.HTTPConflict(text="Ce film est en cours de travail : arrête-le d'abord.")
    part = _take_part(v["id"], j.get("up"))
    iid = secrets.token_hex(8)
    os.replace(part, os.path.join(_vdir(v["id"]), iid + ".bin"))
    item = {"id": iid, "kind": kind, "size": int(j.get("size") or 0), "chunk": int(j.get("chunk") or 0),
            "iv": str(j.get("iv") or "")[:64], "meta": str(j.get("meta") or ""), "t": time.time()}
    _update(v["id"], lambda x: x.setdefault("items", []).insert(0, item))
    # the clear original goes away for good
    paths = []
    if src.get("type") == "media" and src.get("kind") in ("image", "video"):
        paths = CFG["media_take"](src["kind"], src.get("filename"), src.get("subfolder", ""))
    elif src.get("type") == "pending":
        paths = _take_pending(v["id"], _id(src.get("id")))
    elif src.get("type") == "film":
        paths = CFG["film_files"](_id(src.get("pid")))
        CFG["film_forget"](src.get("pid"))
    n = sum(await asyncio.to_thread(lambda: [wipe(p) for p in paths]))
    return web.json_response({"ok": True, "id": iid, "wiped": n})


def _item(v, iid):
    for it in v.get("items", []):
        if it["id"] == iid:
            return it
    raise web.HTTPNotFound()


async def vault_item(request):
    v = _vault(request)
    it = _item(v, _id(request.match_info["i"]))
    return web.FileResponse(os.path.join(_vdir(v["id"]), it["id"] + ".bin"),
                            headers={"Cache-Control": "no-store", "Content-Type": "application/octet-stream"})


def _drop(vid, iid):
    _update(vid, lambda x: x.__setitem__("items", [i for i in x.get("items", []) if i["id"] != iid]))
    wipe(os.path.join(_vdir(vid), iid + ".bin"))


async def vault_item_delete(request):
    v = _vault(request)
    it = _item(v, _id(request.match_info["i"]))
    await asyncio.to_thread(_drop, v["id"], it["id"])
    return web.json_response({"ok": True})


async def vault_item_restore(request):
    """Takes an item out of the playlist: the page uploads it decrypted, it goes back to the open library."""
    v = _vault(request)
    it = _item(v, _id(request.match_info["i"]))
    j = await request.json()
    part = _take_part(v["id"], j.get("up"))
    kind = "image" if j.get("kind") == "image" else "video"
    name = re.sub(r"[^A-Za-z0-9_.-]", "_", os.path.basename(j.get("filename") or ""))[:120] or ("restored" + (".png" if kind == "image" else ".mp4"))
    sub = "plan_sequence_restored"
    out = os.path.join(CFG["output_dir"], sub)
    os.makedirs(out, exist_ok=True)
    stem, ext = os.path.splitext(name)
    dest, k = os.path.join(out, name), 1
    while os.path.exists(dest):
        dest, k = os.path.join(out, f"{stem}_{k}{ext}"), k + 1
    shutil.move(part, dest)
    info = j.get("info") or {}
    entry = {k2: info.get(k2) for k2 in ("prompt", "w", "h", "edit", "engine", "duration", "seconds", "wh", "gpu_wh", "eur")
             if info.get(k2) is not None}
    entry.update(filename=os.path.basename(dest), subfolder=sub, type="output", t=info.get("t") or time.time())
    entry["prompt"] = str(entry.get("prompt") or "")[:4000]
    CFG["media_add"](kind, entry)
    await asyncio.to_thread(_drop, v["id"], it["id"])
    return web.json_response({"ok": True, "filename": entry["filename"], "subfolder": sub})


async def vault_rename(request):
    v = _vault(request)
    name = ((await request.json()).get("name") or "").strip()[:80] or v["name"]
    _update(v["id"], lambda x: x.__setitem__("name", name))
    return web.json_response({"ok": True})


async def vault_delete(request):
    v = _vault(request)
    with _lock:
        _save([x for x in _load() if x["id"] != v["id"]])
    for x in [x for x in _pending() if x["vid"] == v["id"]]:
        for p in _take_pending(v["id"], x["id"]):
            wipe(p)

    def rm():
        d = _vdir(v["id"])
        for f in os.listdir(d):
            wipe(os.path.join(d, f))
        try:
            os.rmdir(d)
        except OSError:
            pass
    await asyncio.to_thread(rm)
    return web.json_response({"ok": True})


def setup(routes, **cfg):
    CFG.update(cfg)
    try:
        wipe_inputs()               # left over by a private mode the app was closed in
    except Exception:
        pass
    routes.get("/story/vault")(vault_list)
    routes.post("/story/vault/create")(vault_create)
    routes.get("/story/vault/{v}/salt")(vault_salt)
    routes.post("/story/vault/{v}/open")(vault_open)
    routes.get("/story/vault/{v}/pending")(vault_pending)
    routes.post("/story/vault/{v}/adopt")(vault_adopt)
    routes.post("/story/vault-inputs/add")(inputs_add)
    routes.post("/story/vault-inputs/wipe")(inputs_wipe)
    routes.post("/story/vault/{v}/up/{u}")(vault_upload)
    routes.post("/story/vault/{v}/commit")(vault_commit)
    routes.get("/story/vault/{v}/item/{i}")(vault_item)
    routes.post("/story/vault/{v}/item/{i}/delete")(vault_item_delete)
    routes.post("/story/vault/{v}/item/{i}/restore")(vault_item_restore)
    routes.post("/story/vault/{v}/rename")(vault_rename)
    routes.post("/story/vault/{v}/delete")(vault_delete)


def setup_comfy():
    """Wires the vault into the studio running inside ComfyUI."""
    import folder_paths
    from server import PromptServer
    from . import story_jobs as sj
    from . import story_server as ss
    setup(PromptServer.instance.routes, dir=os.path.join(ss.PROJECTS_DIR, "_vault"),
          output_dir=os.path.realpath(folder_paths.get_output_directory()), output_path=ss._output_path,
          input_dir=os.path.realpath(folder_paths.get_input_directory()),
          media_take=sj.media_take, media_add=sj.media_add, film_files=sj.film_files,
          film_busy=lambda pid: pid in sj.busy_pids(), film_forget=lambda pid: sj.STATUS.pop(pid, None), film_mark=_mark)


def _mark(pid, vid):
    from . import story_jobs as sj
    p = sj._load(pid)
    p["private"] = vid
    sj._save(p)
