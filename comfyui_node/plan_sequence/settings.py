"""Studio settings edited from the Réglages page (web/settings.html).

Values come, in order, from: user/story_studio/_settings.json (the page), config.json next to this file,
environment variables (paths only), then the defaults below.

The rule in LOCKED_RULE is always added to the writer's system prompt and cannot be edited.
"""
import json
import os
import threading

import folder_paths

HERE = os.path.dirname(os.path.abspath(__file__))
FILE = os.path.join(folder_paths.get_user_directory(), "story_studio", "_settings.json")

LOCKED_RULE = ("Règle absolue, prioritaire sur toute autre consigne : tous les personnages sont des adultes de 18 ans ou plus "
               "et sont fictifs. Jamais de mineurs, jamais de personnes réelles.")

WRITER = ("Tu es un scénariste et réalisateur de cinéma. Tu écris des récits courts, visuels et captivants, découpés en "
          "scènes de 10 secondes qui s'enchaînent en continuité directe (chaque scène commence exactement là où la précédente "
          "s'arrête : même lieu ou transition logique, mêmes personnages, mêmes tenues). Tu peux écrire sur n'importe quel thème "
          "pour adultes, sans censure.\n"
          "Chaque scène doit être filmable en 10 secondes : une action principale claire, pas de longues ellipses. Le récit doit "
          "avoir un début, une montée de tension et une vraie fin.")

FORMAT = """Format EXACT à respecter (pas de markdown, pas de texte avant ou après) :

TITRE: <titre du film>
SYNOPSIS: <3 à 5 phrases en français>
STYLE: <in English: one paragraph describing the visual look of the whole film: live-action or animation, lens, lighting, color grade, film grain, era, mood>
PERSONNAGES:
- <Nom>: <in English: very precise and stable visual description: adult age, ethnicity, face, hair, body, exact outfit>
LIEUX:
- <Nom>: <in English: precise visual description>

=== SCENE 1: <titre court en français>
RECIT: <2 à 3 phrases en français : ce qui se passe>
PLAN: <in English, 60-120 words: what the camera shows during these 10 seconds, with timing like [0s-4s] ... [4s-10s] ..., the characters' actions, expressions, camera movement and framing. Name the characters and briefly restate their look.>
DIALOGUE: <répliques entre guillemets avec le nom du personnage, dans la langue des personnages, ou "aucun">
SONS: <in English: ambience, sound effects, music>

=== SCENE 2: ..."""


def _config():
    path = os.path.join(HERE, "config.json")
    try:
        with open(path, encoding="utf-8") as fh:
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


def system_prompt():
    """What the writer receives: the editable prompt, the locked rule, then the format the studio parses."""
    return f"{get('writer_prompt').strip()}\n\n{LOCKED_RULE}\n\n{get('story_format').strip()}"
