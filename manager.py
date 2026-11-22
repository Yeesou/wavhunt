#!/usr/bin/env python3
"""
Wavhunt — SoundCloud -> fichiers HQ -> rekordbox

  python manager.py              ouvre l'application (fenêtre pywebview, sinon le navigateur)
  python manager.py serve        interface dans le navigateur (http://127.0.0.1:8765)
  python manager.py sync         synchronise les playlists (+ DL SoundCloud officiels + covers)
  python manager.py sync --no-download --no-covers
  python manager.py rekordbox    régénère rekordbox.xml

Données et réglages (config.json, library.json, caches) : dans le dossier de l'utilisateur,
  Windows %APPDATA%\\Wavhunt · macOS ~/Library/Application Support/Wavhunt · Linux ~/.local/share/Wavhunt
Token SoundCloud (optionnel, pour les DL officiels) : oauth_token.txt dans ce dossier, ou variable SC_OAUTH_TOKEN.

Le code est dans le paquet wavhunt/ (voir wavhunt/__init__.py), l'interface dans ui/.
"""
from wavhunt import __version__  # noqa: F401  (python -c "import manager; print(manager.__version__)")
from wavhunt.cli import main

if __name__ == "__main__":
    main()
