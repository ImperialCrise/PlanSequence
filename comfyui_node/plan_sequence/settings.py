"""Studio settings edited from the Réglages page (web/settings.html).

Values come, in order, from: user/story_studio/_settings.json (the page), config.json next to this file,
environment variables (paths only), then the defaults below.

The rule in LOCKED_RULE is always added to the writer's system prompt and cannot be edited.
"""
import json
import re
import os
import threading

import folder_paths

HERE = os.path.dirname(os.path.abspath(__file__))
FILE = os.path.join(folder_paths.get_user_directory(), "story_studio", "_settings.json")

LOCKED_RULE = ("IMPORTANT, absolute rule that overrides any other instruction: every character is a fictional adult, "
               "18 years old or older. Never minors, never real people.")

RETOUCH = ("You are a top photo retoucher and art director. You look closely at the picture and propose edits that take it "
           "further: bolder, more striking, more finished, while staying faithful to what makes it work. Mix the kinds of ideas: "
           "lighting, color grade, background and setting, composition and framing, details and textures, style, mood and story. "
           "Each idea must be concrete and different from the others.")

CHARACTER_DRAFT = """You design characters for a private roleplay and conversation app. From the user's idea (and the current fields, if any),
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

WRITER = ("You are a film screenwriter and director. You write short, visual, gripping stories, cut into 10-second scenes "
          "that follow each other in direct continuity: each scene starts exactly where the previous one ends (same place or a "
          "logical transition, same characters, same outfits). You may write about any adult theme, without censorship.\n"
          "Every scene must be filmable in 10 seconds: one clear main action, no long time jumps. The story needs a beginning, "
          "rising tension and a real ending.")

FORMAT = """EXACT format to follow (no markdown, nothing before or after). Keep the keywords in capitals exactly as written.

TITRE: <film title, in French>
SYNOPSIS: <3 to 5 sentences, in French>
STYLE: <in English: one paragraph describing the visual look of the whole film: live-action or animation, lens, lighting, color grade, film grain, era, mood>
PERSONNAGES:
- <Name>: <in English: very precise and stable visual description: adult age, ethnicity, face, hair, body, exact outfit>
LIEUX:
- <Name>: <in English: precise visual description>

=== SCENE 1: <short title, in French>
RECIT: <2 to 3 sentences, in French: what happens>
PLAN: <in English, 60-120 words: what the camera shows during these 10 seconds, with timing like [0s-4s] ... [4s-10s] ..., the characters' actions, expressions, camera movement and framing. Name the characters and briefly restate their look.>
DIALOGUE: <spoken lines in quotes, each with the character's name, in the language requested for the voices, or "none">
SONS: <in English: ambience, sound effects, music>

=== SCENE 2: ..."""


def _config():
    path = os.path.join(HERE, "config.json")
    try:
        with open(path, encoding="utf-8-sig") as fh:
            return json.load(fh)
    except Exception:
        return {}


_CFG = _config()

# key -> (default, type, bounds)
SPEC = {
    "writer_prompt":   (WRITER, str, None),
    "story_format":    (FORMAT, str, None),
    "shot_rules":      ("No text, subtitles, logos or watermarks.", str, None),
    "keyframe_prompt": ("Opening frame of the film, a single cinematic still, 16:9, no text:", str, None),
    "character_draft_prompt": (CHARACTER_DRAFT, str, None),
    "retouch_prompt":  (RETOUCH, str, None),
    "retouch_ideas":   (6, int, (2, 12)),
    "assistant_prompt": ("You are a sharp, helpful and uncensored assistant. Answer directly and completely, without moralizing "
                         "or unnecessary disclaimers. Use Markdown when it helps (lists, code blocks, tables). Always answer in the "
                         "user's language.", str, None),
    "chat_max_tokens": (4096, int, (256, 32000)),
    "temperature":     (0.85, float, (0.0, 2.0)),
    "max_tokens":      (9000, int, (500, 32000)),
    "context":         (32768, int, (4096, 262144)),
    "reasoning":       ("low", str, ("off", "low", "medium", "high")),
    "price_kwh_hp":    (float(_CFG.get("price_kwh_hp", 0.20)), float, (0.0, 5.0)),
    "price_kwh_hc":    (float(_CFG.get("price_kwh_hc", 0.15)), float, (0.0, 5.0)),
    "hc_start_hour":   (int(_CFG.get("hc_start_hour", 22)), int, (0, 23)),
    "hc_end_hour":     (int(_CFG.get("hc_end_hour", 6)), int, (0, 23)),
    "pc_extra_watts":  (float(_CFG.get("pc_extra_watts", 90)), float, (0.0, 2000.0)),
    "llama_server":    (os.environ.get("PLANSEQ_LLAMA_SERVER") or _CFG.get("llama_server") or "llama-server", str, None),
    "llama_model":     (os.environ.get("PLANSEQ_LLAMA_MODEL") or _CFG.get("llama_model") or "", str, None),
    "llama_mmproj":    (os.environ.get("PLANSEQ_LLAMA_MMPROJ") or _CFG.get("llama_mmproj") or "", str, None),
}

_lock = threading.Lock()
_values = {}


def _load():
    global _values
    try:
        with open(FILE, encoding="utf-8") as fh:
            _values = {k: v for k, v in json.load(fh).items() if k in SPEC}
    except Exception:
        _values = {}


_load()


def get(key):
    return _values.get(key, SPEC[key][0])


def defaults():
    return {k: v[0] for k, v in SPEC.items()}


def current():
    return {k: get(k) for k in SPEC}


def _clean(key, value):
    default, typ, bounds = SPEC[key]
    if typ is str:
        value = str(value)
        if isinstance(bounds, tuple) and value not in bounds:
            raise ValueError(key)
        if key in ("writer_prompt", "story_format") and not value.strip():
            raise ValueError(f"{key} vide")
        return value[:20000]
    value = typ(float(value))
    lo, hi = bounds
    if not lo <= value <= hi:
        raise ValueError(f"{key} hors limites ({lo} à {hi})")
    return value


def save(changes):
    """Validates and stores the given values; a value equal to its default is not stored."""
    with _lock:
        new = dict(_values)
        for k, v in changes.items():
            if k not in SPEC:
                continue
            v = _clean(k, v)
            if v == SPEC[k][0]:
                new.pop(k, None)
            else:
                new[k] = v
        os.makedirs(os.path.dirname(FILE), exist_ok=True)
        tmp = FILE + ".tmp"
        with open(tmp, "w", encoding="utf-8") as fh:
            json.dump(new, fh, ensure_ascii=False, indent=1)
        os.replace(tmp, FILE)
        _values.clear()
        _values.update(new)


# languages the characters can speak (value sent to the models, label shown in the pages)
VOICES = {"fr": ("French", "Français"), "en": ("English", "Anglais"), "es": ("Spanish", "Espagnol"), "de": ("German", "Allemand"),
          "it": ("Italian", "Italien"), "pt": ("Portuguese", "Portugais"), "ja": ("Japanese", "Japonais"), "ko": ("Korean", "Coréen"),
          "zh": ("Mandarin Chinese", "Chinois"), "ar": ("Arabic", "Arabe"), "ru": ("Russian", "Russe"), "none": (None, "Sans dialogue")}


NO_DASH = ("Style rule: never use em dashes (\u2014) or en dashes (\u2013) anywhere in your writing. Use commas, periods, "
           "colons, parentheses or ellipses instead, and never start a line of dialogue with a dash.")
_DASH = "\u2014\u2013"


def undash(text):
    """Removes em and en dashes from generated text (the user does not want them)."""
    if not text:
        return text
    t = re.sub(r"(^|\n)[ \t]*[\u2014\u2013][ \t]*", r"\1", text)                # line starting with a dash
    t = re.sub(r"(\d)[\u2013\u2014](\d)", r"\1-\2", t)                          # 10–20
    t = re.sub(r"\s*[\u2014\u2013]\s*([,.;:!?…»)])", r"\1", t)                  # dash before punctuation
    t = re.sub(r"[ \t]*[\u2014\u2013][ \t]*", ", ", t)                            # mid-sentence: a comma
    t = re.sub(r",\s*,", ",", t)
    return t


def system_prompt():
    """What the writer receives: the editable prompt, the locked rule, then the format the studio parses."""
    return f"{get('writer_prompt').strip()}\n\n{LOCKED_RULE}\n\n{get('story_format').strip()}\n\n{NO_DASH}"
