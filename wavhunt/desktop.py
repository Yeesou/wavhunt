"""Fenêtre de l'application (pywebview) ; sans pywebview, l'interface s'ouvre dans le navigateur."""
from __future__ import annotations

import json
import os
import sys
import time

from . import core
from .core import APP_TITLE, DATA, RES, load_config, log
from .sync import start_sync
from . import analysis
from .server import serve, start_server


def _window_size(webview) -> tuple[int, int]:
    try:
        s = webview.screens[0]
        return min(1440, s.width - 60), min(900, s.height - 90)
    except Exception:
        return 1280, 800


def run_app(port: int, smoke_test: bool = False) -> int:
    """Application de bureau : l'interface dans une vraie fenêtre (pywebview), sans navigateur ni console.
    Les liens externes (gates, stores, SoundCloud) s'ouvrent dans le navigateur habituel."""
    try:
        import webview
    except ImportError:
        log("pywebview n'est pas installé (python -m pip install pywebview) : ouverture dans le navigateur")
        serve(port)
        return 0
    for s in (sys.stdout, sys.stderr):  # sans console, pywebview met un fichier nul en cp1252 : on le passe en UTF-8
        try:
            s.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass
    if os.name == "nt":  # barre des tâches : l'icône de Wavhunt, pas celle de Python, et un groupe à part
        try:
            import ctypes
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(APP_TITLE)
        except Exception:
            pass
    httpd, url = start_server(port)
    w, h = _window_size(webview)
    win = webview.create_window(APP_TITLE, url, width=w, height=h, min_size=(900, 600),
                                background_color="#09090B", text_select=True)
    core.APP_WINDOW = win
    if httpd and not smoke_test and load_config().get("sync_on_start"):
        start_sync(download=True)
    elif httpd and not smoke_test:
        analysis.start()  # tonalités des fichiers pas encore analysés (la synchro la lance à sa fin)
    result = {"ok": not smoke_test}

    def smoke():  # test automatique : la page charge-t-elle la bibliothèque ?
        js = ("JSON.stringify({title: document.title, tracks: (typeof LIB !== 'undefined' && LIB) ? LIB.tracks.length : null,"
              " rows: document.querySelectorAll('#rows tr').length, view: S.tab,"
              " empty: document.querySelector('#noRows').hidden ? null : document.querySelector('#noRows').innerText})")
        for _ in range(60):
            time.sleep(0.5)
            try:
                state = json.loads(win.evaluate_js(js) or "{}")
            except Exception:
                continue
            if state.get("tracks") is not None:
                log(f"Smoke test OK : {state}")
                result["ok"] = True
                break
        else:
            log("Smoke test : la bibliothèque ne s'est pas chargée")
        win.destroy()

    storage = DATA / "webview"  # garde le localStorage (volume, vue, filtres) entre deux lancements
    storage.mkdir(exist_ok=True)
    log(f"Application : {url}")
    icon = RES / "branding" / "wavhunt.ico"
    webview.start(smoke if smoke_test else None, private_mode=False, storage_path=str(storage),
                  icon=str(icon) if icon.exists() and os.name == "nt" else None)  # macOS : icône du bundle .app
    if httpd:
        httpd.shutdown()
    return 0 if result["ok"] else 1
