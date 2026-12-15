# Plan-Séquence: serves the pages at http://127.0.0.1:8188/extensions/plan_sequence/
# (story.html, video.html, index.html, text.html, settings.html) and the /story/* routes used by the story studio.
from . import story_server  # noqa: F401
from . import story_jobs  # noqa: F401
from . import story_chat  # noqa: F401

NODE_CLASS_MAPPINGS = {}
NODE_DISPLAY_NAME_MAPPINGS = {}
WEB_DIRECTORY = "./web"
