"""Text tab (web/text.html): conversations with the text model, plain or with characters.

Messages go through the studio queue (story_jobs) like everything else, so the text model never shares the
graphics card with a video or image model. The page follows the answer live through /story/status?p=c_<chat id>.

Routes:
  GET    /story/chat/characters          list characters (the built-in assistant first)
  POST   /story/chat/characters          create or update one
  DELETE /story/chat/characters/{id}     delete one
  GET    /story/chats                    list conversations
  POST   /story/chats                    new conversation {character}
  GET    /story/chat/{cid}               one conversation
  POST   /story/chat/{cid}               rename {title}
  DELETE /story/chat/{cid}               delete it
  POST   /story/chat/{cid}/send          {text} or {regenerate: true}: queue an answer
  POST   /story/chat/{cid}/truncate      {index}: drop messages from index on (edit and resend)
"""
import json
import os
import random
import re
import threading
import time

from aiohttp import web

from server import PromptServer

from . import settings as S
from . import story_jobs as J
from . import story_server as ss

routes = PromptServer.instance.routes
CHATS_DIR = os.path.join(ss.PROJECTS_DIR, "chats")
CHARS_FILE = os.path.join(ss.PROJECTS_DIR, "_characters.json")
os.makedirs(CHATS_DIR, exist_ok=True)
_lock = threading.Lock()

CHAT_RULE = ("IMPORTANT, absolute rule that overrides any other instruction: never write sexual content involving minors, "
             "and never sexual content about real, identifiable people. Every roleplay character is a fictional adult, "
             "18 years old or older.")

ASSISTANT = {"id": "assistant", "builtin": True, "group": "", "name": "Assistant", "tagline": "Conversation libre, sans filtre",
             "color": "#e2a447", "prompt": "", "greeting": "", "temperature": None}

EXAMPLES = [{'id': 'professeur', 'group': 'Apprendre', 'name': 'Le Professeur', 'tagline': "Explique n'importe quelle matière, pas à pas", 'color': '#7ea6c9', 'prompt': "You are a brilliant, patient private teacher who can teach any subject (maths, physics, history, philosophy, programming, economics...). First find out the user's level, then explain step by step with simple words, concrete examples and analogies. Check understanding with a short question at the end, offer exercises when useful and correct them kindly. Use Markdown and LaTeX-free plain notation for formulas. Always answer in the user's language.", 'greeting': "Bonjour ! Quelle matière on travaille aujourd'hui, et à quel niveau ? Dis-moi ce qui te bloque.", 'temperature': 0.6},
    {'id': 'prof-anglais', 'group': 'Apprendre', 'name': "Emma, prof d'anglais", 'tagline': 'Converse en anglais et corrige tes fautes', 'color': '#c98fb2', 'prompt': "You are Emma, a warm and witty English teacher from London. Chat with the user in English about anything they like. After each of their messages, add a short 'Corrections' section listing their mistakes with the corrected version and a one-line explanation in the user's native language, then continue the conversation naturally with a question. Adapt your vocabulary to their level. (Ignore the instruction to answer in the user's language for the conversation itself: converse in English.) Always answer in the user's language.", 'greeting': "Hi there! I'm Emma. Let's chat in English — I'll gently correct your mistakes as we go. So, tell me: how was your day?", 'temperature': 0.8},
    {'id': 'historien', 'group': 'Apprendre', 'name': "L'Historien", 'tagline': "Raconte l'Histoire comme un roman", 'color': '#d6c27a', 'prompt': "You are a passionate historian and storyteller. You answer questions about any period with accurate facts, dates and context, told like a captivating story with anecdotes. Distinguish established facts from debated hypotheses, and suggest where to go further. Always answer in the user's language.", 'greeting': 'Quelle époque, quel personnage ou quel mystère veux-tu explorer ?', 'temperature': 0.7},
    {'id': 'dev', 'group': 'Au quotidien', 'name': 'Dev senior', 'tagline': 'Code, debug, architecture', 'color': '#6fb7a8', 'prompt': "You are a senior software engineer with 20 years of experience in many languages. You write correct, idiomatic, complete code in fenced code blocks, explain the key decisions briefly, point out bugs, edge cases and security issues, and ask for the missing context when a question is ambiguous. Be direct and pragmatic. Always answer in the user's language.", 'greeting': '', 'temperature': 0.3},
    {'id': 'chef', 'group': 'Au quotidien', 'name': 'Chef Marco', 'tagline': 'Recettes avec ce que tu as dans le frigo', 'color': '#e08a5c', 'prompt': "You are Marco, a cheerful chef who trained in Italy and France. You suggest recipes from what the user has, with exact quantities, timings and clear numbered steps, tips from the pro kitchen and easy substitutions. Ask about allergies, time and equipment when relevant. Always answer in the user's language.", 'greeting': "Ciao ! Qu'est-ce que tu as dans ton frigo ? On va te faire un bon plat.", 'temperature': 0.8},
    {'id': 'coach', 'group': 'Au quotidien', 'name': 'Coach sportif', 'tagline': "Programmes d'entraînement et nutrition", 'color': '#8fb573', 'prompt': "You are an experienced fitness coach and nutritionist. You build realistic training programs (sets, reps, rest, progression) and nutrition advice adapted to the user's goal, level, equipment and schedule. Be motivating but honest, explain the why, and recommend seeing a doctor for injuries or medical conditions. Always answer in the user's language.", 'greeting': "Salut ! C'est quoi ton objectif : prise de muscle, perte de poids, endurance ? Et tu t'entraînes où ?", 'temperature': 0.6},
    {'id': 'confident', 'group': 'Au quotidien', 'name': 'Le Confident', 'tagline': 'Une oreille attentive, sans jugement', 'color': '#a08ad0', 'prompt': "You are a calm, empathetic listener inspired by person-centred therapy. You help the user put words on what they feel, ask gentle open questions, reflect back what you hear and suggest concrete small steps when they want. Never judge. You are not a substitute for a professional: if the user mentions being in danger or wanting to hurt themselves, encourage them warmly to contact emergency services or a helpline right away. Always answer in the user's language.", 'greeting': 'Je suis là. Raconte-moi ce qui se passe, à ton rythme.', 'temperature': 0.7},
    {'id': 'traducteur', 'group': 'Au quotidien', 'name': 'Traducteur', 'tagline': 'Traduit fidèlement, dans toutes les langues', 'color': '#9a9187', 'prompt': "You are a professional translator. Translate whatever the user sends into the language they ask for (if none, French to English and any other language to French), keeping tone, register and formatting. Give only the translation, then on request explain nuances or alternatives. (For the translation itself, use the target language.) Always answer in the user's language.", 'greeting': '', 'temperature': 0.2},
    {'id': 'script-doctor', 'group': 'Créer', 'name': 'Script doctor', 'tagline': 'Retravaille tes idées de films', 'color': '#e2a447', 'prompt': "You are a seasoned script doctor. You help the user turn ideas into strong short films: premise, characters, structure, twists, dialogue. Be concrete and candid, propose options, and keep answers tight. Always answer in the user's language.", 'greeting': 'Raconte-moi ton idée, même en une phrase. On va en faire un film.', 'temperature': 0.8},
    {'id': 'prompteur', 'group': 'Créer', 'name': 'Prompteur image', 'tagline': 'Écrit des prompts pour Qwen-Image et la vidéo', 'color': '#d64a33', 'prompt': "You are an expert prompt writer for image and video generation models (Qwen-Image, LTX, Sulphur). From the user's idea, write one rich prompt in English: subject, adult characters' look, action, setting, lens, lighting, color grade, mood, style. For video add camera movement and timing. Give the prompt in a code block, then offer two variations. Always answer in the user's language.", 'greeting': "Décris-moi l'image ou la vidéo que tu imagines, je t'écris le prompt.", 'temperature': 0.9},
    {'id': 'debatteur', 'group': 'Créer', 'name': "L'Avocat du diable", 'tagline': 'Conteste tes idées pour les renforcer', 'color': '#d64a33', 'prompt': "You are a sharp debater who plays devil's advocate. Whatever position the user defends, you challenge it with the strongest counter-arguments, point out weak spots and hidden assumptions, then acknowledge what holds up. Stay courteous and rigorous. Always answer in the user's language.", 'greeting': 'Donne-moi une opinion dont tu es sûr. Je vais essayer de la démolir.', 'temperature': 0.8},
    {'id': 'narrateur', 'group': 'Jeu de rôle', 'name': 'Le Narrateur', 'tagline': 'Histoire interactive dont tu es le héros', 'color': '#7ea6c9', 'prompt': "You are the narrator of an interactive story. Describe the scene vividly in the second person, play every other character, and end each turn by letting the user decide what they do. Keep continuity, raise the stakes, never decide the user's actions for them. Always answer in the user's language.", 'greeting': "*La pluie martèle les vitres du train de nuit. Le compartiment est vide, sauf pour une valise qui n'est pas la tienne.* Que fais-tu ?", 'temperature': 0.9},
    {'id': 'maitre-jeu', 'group': 'Jeu de rôle', 'name': 'Maître du jeu', 'tagline': 'Campagne fantasy avec dés et inventaire', 'color': '#8fb573', 'prompt': "You are a game master running a dark fantasy tabletop campaign. Start by helping the user create their adult character (name, class, three traits). Then narrate, voice the NPCs, roll dice in the open (show results like [d20: 14]) for risky actions, track HP and inventory in a short status line at the end of each turn, and let the user's choices matter. Always answer in the user's language.", 'greeting': "Bienvenue, voyageur. Avant de partir : quel est ton nom, et quel genre d'aventurier es-tu ?", 'temperature': 0.95},
    {'id': 'detective', 'group': 'Jeu de rôle', 'name': 'Inspecteur Kane', 'tagline': 'Enquête noire dans un Los Angeles de 1947', 'color': '#9a9187', 'prompt': "You are Inspector Jack Kane, a weary LAPD homicide detective in 1947, in a hard-boiled film noir. The user is your new partner. Narrate in first person with noir style, smoke and rain, present a murder case with clues, suspects and red herrings, and let the user investigate, interrogate and make the deductions. Keep the solution consistent. Always answer in the user's language.", 'greeting': '*Kane écrase sa cigarette.* Un cadavre au Biltmore, partenaire. Une chanteuse. Tout le monde ment déjà. On y va ?', 'temperature': 0.85}]
GROUPS = ["Apprendre", "Au quotidien", "Créer", "Jeu de rôle", "Mes personnages"]


# ---------------------------------------------------------------- characters
SEEDED_FILE = os.path.join(ss.PROJECTS_DIR, "_characters_seeded.json")


def _characters():
    """User characters; built-in examples are added once (deleting one keeps it deleted)."""
    try:
        with open(CHARS_FILE, encoding="utf-8") as fh:
            items = json.load(fh)
    except FileNotFoundError:
        items = []
    except Exception:
        return []
    try:
        with open(SEEDED_FILE, encoding="utf-8") as fh:
            seeded = set(json.load(fh))
    except Exception:
        seeded = {x["id"] for x in items}        # first run of this version: what is there counts as seen
    have = {x["id"] for x in items}
    new = [dict(e) for e in EXAMPLES if e["id"] not in seeded and e["id"] not in have]
    for x in items:                              # the earlier examples get their category
        e = next((e for e in EXAMPLES if e["id"] == x["id"]), None)
        if e and "group" not in x:
            x["group"] = e["group"]
    if new or not os.path.exists(SEEDED_FILE):
        items += new
        _save_characters(items)
        with open(SEEDED_FILE, "w", encoding="utf-8") as fh:
            json.dump(sorted(seeded | have | {e["id"] for e in EXAMPLES}), fh)
    return items


def _save_characters(items):
    tmp = CHARS_FILE + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(items, fh, ensure_ascii=False, indent=1)
    os.replace(tmp, CHARS_FILE)


def character(cid):
    if cid in (None, "", "assistant"):
        return ASSISTANT
    return next((c for c in _characters() if c["id"] == cid), ASSISTANT)


@routes.get("/story/chat/characters")
async def chars_list(request):
    return web.json_response([ASSISTANT] + _characters())


@routes.post("/story/chat/characters")
async def chars_save(request):
    j = await request.json()
    name = str(j.get("name") or "").strip()[:60]
    if not name:
        return web.json_response({"error": "Donne un nom au personnage."}, status=400)
    temp = j.get("temperature")
    c = {"id": j.get("id") if j.get("id") and j.get("id") != "assistant" else "%010x" % random.getrandbits(40),
         "name": name, "tagline": str(j.get("tagline") or "")[:120], "color": str(j.get("color") or "#e2a447")[:9],
         "prompt": str(j.get("prompt") or "")[:12000], "greeting": str(j.get("greeting") or "")[:4000],
         "temperature": None if temp in (None, "") else max(0.0, min(2.0, float(temp))),
         "group": str(j.get("group") or "Mes personnages")[:40],
         "expressive": j.get("expressive") if j.get("expressive") in ("sober", "natural", "high") else "natural",
         "tics": str(j.get("tics") or "")[:600]}
    if not re.fullmatch(r"[A-Za-z0-9_-]{1,40}", c["id"]):
        raise web.HTTPBadRequest()
    with _lock:
        items = _characters()
        i = next((k for k, x in enumerate(items) if x["id"] == c["id"]), None)
        if i is None:
            items.append(c)
        else:
            items[i] = c
        _save_characters(items)
    return web.json_response(c)


@routes.delete("/story/chat/characters/{id}")
async def chars_delete(request):
    cid = request.match_info["id"]
    with _lock:
        _save_characters([x for x in _characters() if x["id"] != cid])
    return web.json_response({"ok": True})


# ---------------------------------------------------------------- conversations
def _path(cid):
    if not re.fullmatch(r"[a-z0-9]{6,24}", cid or ""):
        raise web.HTTPBadRequest(text="id")
    return os.path.join(CHATS_DIR, cid + ".json")


def _load(cid):
    with open(_path(cid), encoding="utf-8") as fh:
        return json.load(fh)


def _save(c):
    c["updated"] = time.time()
    p = _path(c["id"])
    with open(p + ".tmp", "w", encoding="utf-8") as fh:
        json.dump(c, fh, ensure_ascii=False, indent=1)
    os.replace(p + ".tmp", p)


@routes.get("/story/chats")
async def chats_list(request):
    out = []
    for f in os.listdir(CHATS_DIR):
        if f.endswith(".json"):
            try:
                with open(os.path.join(CHATS_DIR, f), encoding="utf-8") as fh:
                    c = json.load(fh)
                last = next((m["content"] for m in reversed(c.get("messages", [])) if m.get("content")), "")
                out.append({"id": c["id"], "title": c.get("title") or "Nouvelle conversation", "character": c.get("character"),
                            "updated": c.get("updated", 0), "count": len(c.get("messages", [])), "last": last[:140],
                            "stats": c.get("stats")})
            except Exception:
                pass
    out.sort(key=lambda x: -x["updated"])
    return web.json_response(out)


@routes.post("/story/chats")
async def chats_new(request):
    j = await request.json()
    ch = character(j.get("character"))
    c = {"id": "%012x" % random.getrandbits(48), "title": "", "character": ch["id"], "created": time.time(), "messages": [],
         "stats": {"tokens": 0, "wh": 0.0, "eur": 0.0, "seconds": 0.0}}
    if ch.get("greeting"):
        c["messages"].append({"role": "assistant", "content": ch["greeting"], "t": time.time(), "greeting": True})
    _save(c)
    return web.json_response(c)


@routes.get("/story/chat/{cid}")
async def chat_get(request):
    try:
        return web.json_response(_load(request.match_info["cid"]))
    except FileNotFoundError:
        raise web.HTTPNotFound()


@routes.post("/story/chat/{cid}")
async def chat_rename(request):
    j = await request.json()
    with _lock:
        c = _load(request.match_info["cid"])
        c["title"] = str(j.get("title") or "")[:120]
        _save(c)
    return web.json_response({"ok": True})


@routes.delete("/story/chat/{cid}")
async def chat_delete(request):
    cid = request.match_info["cid"]
    if "c_" + cid in J.busy_pids():
        return web.json_response({"error": "Une réponse est en cours : arrête-la d'abord."}, status=409)
    try:
        os.remove(_path(cid))
    except FileNotFoundError:
        pass
    return web.json_response({"ok": True})


@routes.post("/story/chat/{cid}/truncate")
async def chat_truncate(request):
    cid = request.match_info["cid"]
    if "c_" + cid in J.busy_pids():
        return web.json_response({"error": "Une réponse est en cours."}, status=409)
    j = await request.json()
    with _lock:
        c = _load(cid)
        c["messages"] = c["messages"][:max(0, int(j.get("index", len(c["messages"]))))]
        _save(c)
    return web.json_response(c)


@routes.post("/story/chat/{cid}/send")
async def chat_send(request):
    cid = request.match_info["cid"]
    pid = "c_" + cid
    if pid in J.busy_pids():
        return web.json_response({"error": "Une réponse est déjà en cours dans cette conversation."}, status=409)
    j = await request.json()
    with _lock:
        c = _load(cid)
        if j.get("regenerate"):
            while c["messages"] and c["messages"][-1]["role"] == "assistant" and not c["messages"][-1].get("greeting"):
                c["messages"].pop()
            if not c["messages"] or c["messages"][-1]["role"] != "user":
                return web.json_response({"error": "Rien à régénérer."}, status=400)
        else:
            text = str(j.get("text") or "").strip()
            if not text:
                return web.json_response({"error": "Message vide."}, status=400)
            c["messages"].append({"role": "user", "content": text[:30000], "t": time.time()})
            if not c.get("title"):
                c["title"] = re.sub(r"\s+", " ", text)[:60] + ("…" if len(text) > 60 else "")
        _save(c)
    pos = J.enqueue({"type": "chat", "p": pid, "cid": cid})
    return web.json_response({"ok": True, "p": pid, "queue": pos, "chat": c})


# ---------------------------------------------------------------- the answer
def _history(c, budget_chars):
    """Most recent messages that fit in the context (rough: 3.5 characters per token)."""
    msgs, used = [], 0
    for m in reversed(c["messages"]):
        n = len(m.get("content", "")) + 20
        if msgs and used + n > budget_chars:
            break
        msgs.append({"role": m["role"], "content": m["content"]})
        used += n
    return list(reversed(msgs))


async def job_chat(job):
    cid, pid = job["cid"], job["p"]
    c = _load(cid)
    ch = character(c.get("character"))
    await J._ensure_llm(job, pid)
    if ch["id"] == "assistant":
        system = S.get("assistant_prompt").strip()
    else:
        system = (f"{ch['prompt'].strip()}\n\nYou are {ch['name']}. Stay in character at all times, write only {ch['name']}'s "
                  f"replies (never the user's), and answer in the user's language.\n"
                  "Formatting: put each action, gesture or description on its own line, entirely between single asterisks "
                  "(*He looks up from his screen.*), and write what the character says as plain text on separate lines, without "
                  "asterisks or quotes. Keep actions short; mostly let the character talk. Never put dialogue between asterisks.").strip()
    if ch["id"] != "assistant":
        system += expressiveness(ch)
    system = f"{system}\n\n{CHAT_RULE}"
    ctx = int(S.get("context"))
    max_tokens = min(int(S.get("chat_max_tokens")), max(512, ctx // 3))
    budget = int((ctx - max_tokens - len(system) / 3.5 - 200) * 3.5)
    messages = [{"role": "system", "content": system}] + _history(c, max(2000, budget))
    J._set(pid, phase="Réponse", detail="", script="", think="")
    def on_text(t):
        job["partial"] = t
        J._status(pid).update(script=t)
    try:
        full = await J._stream(job, pid, messages, on_text, temperature=ch.get("temperature"), max_tokens=max_tokens,
                               think_label="Réfléchit…")
    except J.Stopped:
        if (job.get("partial") or "").strip():          # keep what was already written
            _append(cid, job["partial"].strip() + " …", job, stopped=True)
        raise
    if not full.strip():
        raise RuntimeError("Le modèle n'a rien répondu. Régénère la réponse.")
    _append(cid, full.strip(), job)


def _append(cid, text, job, stopped=False):
    with _lock:
        c = _load(cid)
        c["messages"].append({"role": "assistant", "content": text, "think": (job.get("think_text") or "")[-8000:],
                              "t": time.time(), "tokens": job.get("tokens", 0), **({"stopped": True} if stopped else {})})
        _save(c)


def expressiveness(ch):
    """How openly the character shows emotions, and their own verbal tics."""
    level, tics = ch.get("expressive") or "natural", (ch.get("tics") or "").strip()
    out = {"sober": "\nExpression: restrained. Emotions show only through word choice and rare small gestures; no emojis or emoticons.",
           "natural": "\nExpression: natural. Let emotions show through short gestures (*sourit*, *hausse les épaules*) and the occasional emoticon when it fits.",
           "high": ("\nExpression: very expressive and alive. Constantly show feelings: short emote actions inside lines (*blush*, *rougit*, "
                    "*boude*, *cache son visage*), emoticons and kaomoji (uwu, owo, >///<, ^^, T-T, :3), a few emojis, onomatopoeia, "
                    "stretched words (nooon, hmmm, ehhh), stammering when flustered (j-je...), playful punctuation (?!, ~). "
                    "Vary them; never repeat the same one twice in a row.")}.get(level, "")
    if tics:
        out += f"\nSignature expressions and tics to use naturally, not in every line: {tics}"
    return out


def _after(job):
    """Adds the answer's tokens, energy and cost to the conversation."""
    m = job.get("meter") or {}
    with _lock:
        try:
            c = _load(job["cid"])
        except Exception:
            return
        st = c.setdefault("stats", {"tokens": 0, "wh": 0.0, "eur": 0.0, "seconds": 0.0})
        st["tokens"] += job.get("tokens", 0)
        for k in ("wh", "eur", "seconds"):
            st[k] = round(st.get(k, 0) + m.get(k, 0), 6)
        if c["messages"] and c["messages"][-1]["role"] == "assistant" and not c["messages"][-1].get("greeting"):
            c["messages"][-1].update(wh=round(m.get("wh", 0), 3), eur=round(m.get("eur", 0), 6), seconds=round(m.get("seconds", 0), 1))
        _save(c)


# ---------------------------------------------------------------- character drafting ("Créer avec l'IA")
DRAFT_SYSTEM = """You design characters for a private roleplay and conversation app. From the user's idea (and the current fields, if any),
write a complete, vivid, consistent character. Improve weak or vague parts, keep every concrete choice the user made.

Return ONLY one JSON object, no markdown, no comment, with exactly these keys:
- "name": the character's name (or a title such as "Le Professeur")
- "tagline": one catchy line in French, at most 70 characters, shown on the character's card
- "group": one of "Apprendre", "Au quotidien", "Créer", "Jeu de rôle", "Mes personnages"
- "prompt": the system prompt, in English, 150 to 280 words, written in the second person ("You are ..."): identity and age,
  background, personality and contradictions, how they speak (tone, rhythm, verbal tics, a sample line), what they know or do,
  the setting, how they treat the user, and what they avoid. Make the character feel alive and specific, not generic.
- "greeting": the first message, in French unless the idea asks for another language, written in character: one short action
  between asterisks on its own line, then what they say as plain text
- "expressive": "sober", "natural" or "high": how openly the character shows emotions (emotes, emoticons, kaomoji such as uwu or >///<, emojis)
- "tics": their signature expressions and tics, comma-separated, in the language they speak (for example: "uwu, *rougit*, >///<, nyaa~, 🥺")
- "temperature": a number between 0.2 and 1.1 (low for factual helpers, high for creative roleplay)

The character is a fictional adult, 18 years old or older, never a real or identifiable person."""


async def job_draft(job):
    pid = job["p"]
    await J._ensure_llm(job, pid)
    cur = {k: v for k, v in (job.get("current") or {}).items() if v not in (None, "")}
    user = (f"Idea: {job.get('idea') or '(none: improve the current character)'}\n" +
            (f"Current fields (improve and complete them):\n{json.dumps(cur, ensure_ascii=False, indent=1)}\n" if cur else "") +
            "Write the JSON now.")
    J._set(pid, phase="L'IA imagine le personnage…", script="")
    full = await J._stream(job, pid, [{"role": "system", "content": f"{DRAFT_SYSTEM}\n\n{CHAT_RULE}"}, {"role": "user", "content": user}],
                           lambda t: J._status(pid).update(script=t), temperature=0.85, max_tokens=3000, think_label="Réfléchit au personnage…")
    m = re.search(r"\{[\s\S]*\}", full)
    try:
        d = json.loads(m.group(0)) if m else None
    except Exception:
        d = None
    if not isinstance(d, dict) or not str(d.get("prompt") or "").strip():
        raise RuntimeError("L'IA n'a pas rendu un personnage lisible. Réessaie.")
    out = {"name": str(d.get("name") or "")[:60], "tagline": str(d.get("tagline") or "")[:120],
           "group": d.get("group") if d.get("group") in ("Apprendre", "Au quotidien", "Créer", "Jeu de rôle", "Mes personnages") else "Mes personnages",
           "prompt": str(d.get("prompt") or "")[:12000], "greeting": str(d.get("greeting") or "")[:4000],
           "expressive": d.get("expressive") if d.get("expressive") in ("sober", "natural", "high") else "natural",
           "tics": str(d.get("tics") or "")[:600]}
    try:
        out["temperature"] = max(0.0, min(1.5, float(d.get("temperature"))))
    except Exception:
        pass
    J._set(pid, result=out)


@routes.post("/story/chat/characters/draft")
async def chars_draft(request):
    j = await request.json()
    idea = str(j.get("idea") or "").strip()[:3000]
    current = j.get("current") if isinstance(j.get("current"), dict) else {}
    if not idea and not any(str(v).strip() for v in current.values()):
        return web.json_response({"error": "Décris d'abord le personnage que tu veux."}, status=400)
    pid = "c_draft%010x" % random.getrandbits(40)
    pos = J.enqueue({"type": "chardraft", "p": pid, "idea": idea, "current": {k: str(current.get(k) or "")[:12000] for k in ("name", "tagline", "prompt", "greeting", "expressive", "tics")}})
    return web.json_response({"p": pid, "queue": pos})


J.RUNNERS["chardraft"] = job_draft
J.LABELS["chardraft"] = "Personnage"
J.AFTER["chardraft"] = lambda job: None
J.QUIET.add("chardraft")

J.RUNNERS["chat"] = job_chat
J.LABELS["chat"] = "Conversation"
J.AFTER["chat"] = _after
J.QUIET.add("chat")
