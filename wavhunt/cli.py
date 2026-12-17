"""Ligne de commande : app (par défaut), serve, sync, rekordbox."""
from __future__ import annotations

import argparse
import sys

from .core import load_config, migrate_legacy
from .sync import sync
from .api import api_rekordbox
from .rekordbox import flush_export
from .server import serve
from .desktop import run_app


def main():
    ap = argparse.ArgumentParser(description="Wavhunt (SoundCloud → fichiers HQ → rekordbox)")
    sub = ap.add_subparsers(dest="cmd")
    s = sub.add_parser("sync", help="synchroniser les playlists SoundCloud")
    s.add_argument("--no-download", action="store_true", help="ne pas télécharger les DL SoundCloud")
    s.add_argument("--no-covers", action="store_true", help="ne pas télécharger les covers")
    p = sub.add_parser("app", help="ouvrir l'application (fenêtre) — commande par défaut")
    p.add_argument("--port", type=int)
    p.add_argument("--smoke-test", action="store_true", help="ouvre, vérifie que tout charge, puis ferme")
    v = sub.add_parser("serve", help="interface dans le navigateur")
    v.add_argument("--port", type=int)
    v.add_argument("--no-browser", action="store_true")
    sub.add_parser("rekordbox", help="régénérer rekordbox.xml")
    a = ap.parse_args()
    migrate_legacy()
    cfg = load_config()
    if a.cmd == "sync":
        sync(download=not a.no_download, covers=not a.no_covers)
        flush_export()  # rekordbox.xml demandé par la synchro : écrit avant de rendre la main
    elif a.cmd == "rekordbox":
        print(api_rekordbox()["path"])
    elif a.cmd == "serve":
        serve(a.port or cfg["port"], open_browser=not a.no_browser)
    else:
        sys.exit(run_app(getattr(a, "port", None) or cfg["port"], getattr(a, "smoke_test", False)))
