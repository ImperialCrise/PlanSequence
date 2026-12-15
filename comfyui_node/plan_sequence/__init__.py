# Plan-Séquence: serves the pages at http://127.0.0.1:8188/extensions/plan_sequence/
# (story.html, video.html, index.html, text.html, settings.html) and the /story/* routes used by the story studio.
from . import story_server  # noqa: F401
from . import story_jobs  # noqa: F401
from . import story_chat  # noqa: F401
from . import story_vault
from . import story_vision

story_vault.setup_comfy()
story_vision.setup_comfy()


async def _no_cache(request, response):
    """Pages and scripts of the studio are always re-read: an update shows up with a plain reload."""
    if request.path.startswith("/extensions/plan_sequence/"):
        response.headers["Cache-Control"] = "no-cache"


try:
    from server import PromptServer
    PromptServer.instance.app.on_response_prepare.append(_no_cache)
except Exception:
    pass

NODE_CLASS_MAPPINGS = {}
NODE_DISPLAY_NAME_MAPPINGS = {}
WEB_DIRECTORY = "./web"
