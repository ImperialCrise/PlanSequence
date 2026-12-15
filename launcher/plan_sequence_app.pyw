"""Plan-Séquence desktop app.

Shows a small loading window, starts ComfyUI in the background (no console), then opens the studio
in a native window (WebView2, no browser chrome). An icon in the notification area keeps the studio
reachable, sends a notification when a story is written or a film is ready, and shuts everything down.

Closing the window while a film is being written or shot hides it: the work goes on and a
notification says when it is done. Closing it when nothing is running shuts everything down.

Lives in <ComfyUI portable>\\PlanSequence and runs with <ComfyUI portable>\\python_embeded\\pythonw.exe.
"""
import ctypes
import json
import os
import subprocess
import sys
import threading
import time
import urllib.request

import pystray
import webview
from PIL import Image

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
PYTHON = os.path.join(ROOT, "python_embeded", "python.exe")
BASE = "http://127.0.0.1:8188"
APP_URL = BASE + "/extensions/plan_sequence/story.html#/"
ICO = os.path.join(HERE, "plan-sequence.ico")
PNG = os.path.join(HERE, "plan-sequence.png")
OUT_DIR = os.path.join(ROOT, "ComfyUI", "output")
LOG = os.path.join(HERE, "comfyui.log")
TITLE = "Plan-Séquence"
NO_WINDOW = 0x08000000

k32 = ctypes.windll.kernel32
u32 = ctypes.windll.user32


# ------------------------------------------------------------------ single instance
SHOW_EVENT = k32.CreateEventW(None, False, False, "Local\\PlanSequenceShow")
_mutex = k32.CreateMutexW(None, False, "Local\\PlanSequenceApp")
if k32.GetLastError() == 183:                     # ERROR_ALREADY_EXISTS: wake the running app instead
    k32.SetEvent(SHOW_EVENT)
    sys.exit(0)
try:
    ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("PlanSequence.Studio")
except Exception:
    pass


# ------------------------------------------------------------------ server helpers
def http(path, body=None, timeout=3):
    req = urllib.request.Request(BASE + path, data=None if body is None else json.dumps(body).encode(),
                                 headers={"Content-Type": "application/json"}, method="GET" if body is None else "POST")
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read() or b"{}")


def server_up():
    try:
        http("/story/ping", {}, timeout=2)
        return True
    except Exception:
        return False


def busy():
    try:
        return bool(http("/story/status").get("busy"))
    except Exception:
        return False


server = None      # ComfyUI process, when this app started it


def start_server():
    global server
    if server_up():
        return
    log = open(LOG, "w", encoding="utf-8", errors="replace")
    server = subprocess.Popen([PYTHON, "-s", os.path.join("ComfyUI", "main.py"), "--windows-standalone-build",
                               "--listen", "127.0.0.1", "--port", "8188", "--disable-auto-launch"],
                              cwd=ROOT, stdout=log, stderr=subprocess.STDOUT, creationflags=NO_WINDOW)


# ------------------------------------------------------------------ windows
SPLASH_TPL = """<!DOCTYPE html><html><head><meta charset="utf-8"><style>
html,body{margin:0;height:100%;background:#0b0a09;color:#ece6dc;font-family:Bahnschrift,'Segoe UI',sans-serif;overflow:hidden;user-select:none;cursor:default}
.wrap{height:100%;display:flex;flex-direction:column;justify-content:center;padding:0 40px;box-sizing:border-box;border:1px solid #2a2622;border-top:2px solid #e2a447}
.row{display:flex;align-items:center;gap:18px}
h1{margin:0;font:italic 400 34px/1 'Sitka Display',Georgia,serif;letter-spacing:-.01em}
.tag{margin-top:8px;font-size:10.5px;letter-spacing:.32em;text-transform:uppercase;color:#e2a447}
.st{margin-top:34px;font:12px/1.5 'Cascadia Mono',Consolas,monospace;color:#9b9285;min-height:18px}
.bar{margin-top:12px;height:2px;background:#2a2622;overflow:hidden;position:relative}
.bar i{position:absolute;top:0;bottom:0;width:30%;background:#e2a447;animation:run 1.4s ease-in-out infinite}
@keyframes run{0%{left:-30%}100%{left:100%}}
.err .bar i{animation:none;left:0;width:100%;background:#d64a33}
.err .st{color:#e7a08f}
.acts{margin-top:18px;display:none;gap:8px}.err .acts{display:flex}
button{background:#1a1815;color:#ece6dc;border:1px solid #3a352f;padding:8px 14px;font:500 11px Bahnschrift,sans-serif;letter-spacing:.14em;text-transform:uppercase;cursor:pointer}
button:hover{border-color:#e2a447}
</style></head><body><div class="wrap" id="w">
<div class="row"><svg width="54" height="54" viewBox="0 0 64 64"><rect x="2" y="2" width="60" height="60" rx="10" fill="#141210" stroke="#2a2622"/>
<g fill="none" stroke="#ece6dc" stroke-width="3" stroke-linecap="square"><path d="M14 24V14h10M40 14h10v10M50 40v10H40M24 50H14V40"/></g>
<circle cx="32" cy="32" r="8" fill="#e2a447"/></svg>
<div><h1>Plan-Séquence</h1><div class="tag">Studio de cinéma</div></div></div>
<div class="st" id="s">__STATUS__</div><div class="bar"><i></i></div>
<div class="acts"><button onclick="pywebview.api.open_log()">Voir le journal</button><button onclick="pywebview.api.quit()">Fermer</button></div>
</div><script>function setStatus(t,e){document.getElementById('s').textContent=t;if(e)document.getElementById('w').className='wrap err'}</script></body></html>"""


SPLASH = SPLASH_TPL.replace("__STATUS__", "Démarrage…")
BYE = SPLASH_TPL.replace("__STATUS__", "Fermeture…").replace("animation:run 1.4s", "animation:run 1s")


class MainApi:
    """Called by the Quitter button of the pages, so the app shows its closing window."""
    def quit(self):
        threading.Thread(target=shutdown, kwargs={"stop_server": True}, daemon=True).start()
        return True


class SplashApi:
    def open_log(self):
        os.startfile(LOG)

    def quit(self):
        shutdown(stop_server=True)


splash = None
main = None
tray = None
_quitting = False


class _RECT(ctypes.Structure):
    _fields_ = [("left", ctypes.c_long), ("top", ctypes.c_long), ("right", ctypes.c_long), ("bottom", ctypes.c_long)]


class _MONITORINFO(ctypes.Structure):
    _fields_ = [("cbSize", ctypes.c_ulong), ("rcMonitor", _RECT), ("rcWork", _RECT), ("dwFlags", ctypes.c_ulong)]


def center(hwnd):
    """Centers a window in the work area of the screen it is on (physical pixels, so any scaling works)."""
    r = _RECT()
    u32.GetWindowRect(hwnd, ctypes.byref(r))
    mon = u32.MonitorFromWindow(hwnd, 2)                     # MONITOR_DEFAULTTONEAREST
    mi = _MONITORINFO()
    mi.cbSize = ctypes.sizeof(_MONITORINFO)
    u32.GetMonitorInfoW(mon, ctypes.byref(mi))
    w, h = r.right - r.left, r.bottom - r.top
    wa = mi.rcWork
    w, h = min(w, wa.right - wa.left), min(h, wa.bottom - wa.top)
    x = wa.left + (wa.right - wa.left - w) // 2
    y = wa.top + (wa.bottom - wa.top - h) // 2
    u32.SetWindowPos(hwnd, 0, x, y, w, h, 0x0004 | 0x0010)    # SWP_NOZORDER | SWP_NOACTIVATE


def prepare(title, centered=True):
    """Gives a window the Plan-Séquence icon (title bar and taskbar) and centers it on its screen."""
    for _ in range(80):
        hwnd = u32.FindWindowW(None, title)
        if hwnd:
            big = u32.LoadImageW(None, ICO, 1, 256, 256, 0x10)
            small = u32.LoadImageW(None, ICO, 1, 32, 32, 0x10)
            u32.SendMessageW(hwnd, 0x80, 1, big)
            u32.SendMessageW(hwnd, 0x80, 0, small)
            if centered:
                center(hwnd)
            return hwnd
        time.sleep(0.05)


def centered_box(w, h):
    """Size and position that center a window on the screen under the mouse (work area, physical pixels)."""
    pt = _RECT()
    u32.GetCursorPos(ctypes.byref(pt))                      # only left/top are filled (a POINT)
    mon = u32.MonitorFromPoint(ctypes.c_longlong((pt.top << 32) | (pt.left & 0xFFFFFFFF)), 1)
    mi = _MONITORINFO()
    mi.cbSize = ctypes.sizeof(_MONITORINFO)
    u32.GetMonitorInfoW(mon, ctypes.byref(mi))
    wa = mi.rcWork
    w, h = min(w, wa.right - wa.left), min(h, wa.bottom - wa.top)
    return w, h, wa.left + (wa.right - wa.left - w) // 2, wa.top + (wa.bottom - wa.top - h) // 2


def show_centered(window, title):
    """Shows a hidden window, then centers it (its native window only exists once shown)."""
    window.show()
    hwnd = prepare(title, centered=True)
    if not hwnd:
        return
    # WinForms may still place the window during the first second: center again until it stays put
    last = None
    for wait in (0.1, 0.25, 0.4, 0.6, 0.8):
        time.sleep(wait)
        r = _RECT()
        u32.GetWindowRect(hwnd, ctypes.byref(r))
        pos = (r.left, r.top)
        center(hwnd)
        u32.GetWindowRect(hwnd, ctypes.byref(r))
        if pos == last == (r.left, r.top):
            break
        last = (r.left, r.top)


def splash_status(text, error=False):
    if splash:
        try:
            splash.evaluate_js(f"setStatus({json.dumps(text)}, {str(error).lower()})")
        except Exception:
            pass


def show_main():
    if main:
        main.show()
        main.restore()
        hwnd = u32.FindWindowW(None, TITLE)
        if hwnd:
            u32.SetForegroundWindow(hwnd)


def on_closing():
    """Window closed: keep working in the background if a film is in progress, otherwise shut down."""
    if _quitting:
        return True
    if busy():
        main.hide()
        notify("Le travail continue en arrière-plan. Une notification te préviendra quand ce sera prêt.", "Plan-Séquence reste ouvert")
        return False
    threading.Thread(target=shutdown, kwargs={"stop_server": True}, daemon=True).start()
    return False


def boot():
    # the loading window is created hidden, centered, then shown: it never appears in a corner first
    threading.Thread(target=show_centered, args=(splash, TITLE + " "), daemon=True).start()
    steps = [(0, "Démarrage du moteur…"), (8, "Chargement des modules…"), (25, "Presque prêt…")]
    start_server()
    t0 = time.time()
    while not server_up():
        if server is not None and server.poll() is not None:
            splash_status("Le moteur n'a pas pu démarrer. Le journal explique pourquoi.", True)
            return
        if time.time() - t0 > 300:
            splash_status("Le moteur met trop de temps à répondre.", True)
            return
        el = time.time() - t0
        splash_status(next(t for s, t in reversed(steps) if el >= s))
        time.sleep(0.5)
    splash_status("Ouverture du studio…")
    global main
    w, h, x, y = centered_box(1560, 980)
    main = webview.create_window(TITLE, APP_URL, width=w, height=h, x=x, y=y, min_size=(1000, 680), background_color="#0b0a09", hidden=True,
                                 js_api=MainApi())
    main.events.closing += on_closing
    main.events.loaded += lambda: (splash and splash.destroy())
    main.show()
    prepare(TITLE, centered=False)
    threading.Thread(target=watch_events, daemon=True).start()
    threading.Thread(target=watch_server, daemon=True).start()
    threading.Thread(target=watch_show, daemon=True).start()


# ------------------------------------------------------------------ background watchers
def notify(text, title=TITLE):
    if tray:
        try:
            tray.notify(text, title)
        except Exception:
            pass


def watch_events():
    since = 0
    try:
        since = http("/story/status").get("events", 0)
    except Exception:
        pass
    while not _quitting:
        time.sleep(3)
        try:
            for e in http(f"/story/events?since={since}"):
                since = max(since, e["id"])
                head = {"film": "Film prêt", "written": "Récit écrit", "error": "Problème", "shot": "Tournage terminé"}.get(e["type"], TITLE)
                notify(e["text"], f"{head} · {e['title']}"[:63])
        except Exception:
            pass


def watch_server():
    misses = 0
    while not _quitting:
        time.sleep(3)
        misses = 0 if server_up() else misses + 1
        if misses >= 3:                       # stopped from the page ("Quitter") or crashed
            shutdown(stop_server=False)
            return


def watch_show():
    while not _quitting:
        if k32.WaitForSingleObject(SHOW_EVENT, 1000) == 0:
            show_main()


def kill_llama():
    ps = ("Get-CimInstance Win32_Process -Filter \"Name='llama-server.exe'\" | Where-Object { $_.CommandLine -like '*--port 8080*' "
          "-and $_.CommandLine -like '*-c 32768*' } | ForEach-Object { Stop-Process -Id $_.ProcessId -Force }")
    subprocess.run(["powershell", "-NoProfile", "-Command", ps], creationflags=NO_WINDOW, timeout=20)


def closing_window():
    """Small window that says what is being shut down (same look as the loading window)."""
    try:
        ready = threading.Event()
        w = webview.create_window(TITLE + "  ", html=BYE, width=460, height=260, frameless=True, resizable=False, on_top=True,
                                  background_color="#0b0a09", hidden=True)
        w.events.loaded += ready.set
        show_centered(w, TITLE + "  ")
        ready.wait(3)
        return w
    except Exception:
        return None


def shutdown(stop_server=True):
    global _quitting
    if _quitting:
        return
    _quitting = True
    k32.CloseHandle(_mutex)
    t0 = time.time()
    try:
        if main:
            main.hide()
    except Exception:
        pass
    bye = closing_window()

    def say(text):
        if bye:
            try:
                bye.evaluate_js(f"setStatus({json.dumps(text)}, false)")
            except Exception:
                pass

    if stop_server:
        say("Déchargement des modèles de la carte graphique…")
        try:
            http("/story/quit", {}, timeout=3)
        except Exception:
            pass
    if server is not None:
        say("Arrêt du moteur…")
        try:
            server.wait(15)
        except Exception:
            server.kill()
    say("Arrêt du modèle de texte…")
    try:
        kill_llama()
    except Exception:
        pass
    say("Mémoire libérée. À bientôt !")
    time.sleep(max(0.6, 1.6 - (time.time() - t0)))      # long enough to be read, never a wait for nothing
    if tray:
        tray.stop()
    for w in list(webview.windows):
        try:
            w.destroy()
        except Exception:
            pass
    os._exit(0)


def ask_shutdown(icon=None, item=None):
    if busy():
        msg = "Un film est en cours d'écriture ou de tournage. Tout éteindre l'arrête. Continuer ?"
        if u32.MessageBoxW(0, msg, TITLE, 0x04 | 0x30 | 0x40000) != 6:     # Yes/No, warning, topmost
            return
    threading.Thread(target=shutdown, kwargs={"stop_server": True}, daemon=True).start()


def make_tray():
    global tray
    menu = pystray.Menu(
        pystray.MenuItem("Ouvrir Plan-Séquence", lambda i, it: show_main(), default=True),
        pystray.MenuItem("Dossier des films et images", lambda i, it: os.startfile(OUT_DIR)),
        pystray.Menu.SEPARATOR,
        pystray.MenuItem("Tout éteindre", ask_shutdown))
    tray = pystray.Icon("PlanSequence", Image.open(PNG), TITLE, menu)
    threading.Thread(target=tray.run, daemon=True).start()


# ------------------------------------------------------------------ start
webview.settings["ALLOW_DOWNLOADS"] = True
webview.settings["OPEN_EXTERNAL_LINKS_IN_BROWSER"] = True
make_tray()
splash = webview.create_window(TITLE + " ", html=SPLASH, width=460, height=260, frameless=True, resizable=False,
                               on_top=True, background_color="#0b0a09", js_api=SplashApi(), hidden=True)
storage = os.path.join(os.environ.get("LOCALAPPDATA", HERE), "PlanSequence", "webview")
webview.start(boot, private_mode=False, storage_path=storage, icon=ICO)
if not _quitting:
    shutdown(stop_server=not busy())
