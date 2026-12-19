"""Fichier principal disparu : la synchro garde le lien quelques synchros, puis une autre version prend sa place,
sur des données jetables.

    python tests/test_missing_main.py

Monte une petite bibliothèque dans un dossier temporaire (données de l'app et dossier de sons, de vrais petits WAV),
puis appelle la vraie synchro avec un faux client SoundCloud (aucun appel réseau). WAVHUNT_DATA pointe vers ce dossier
avant d'importer Wavhunt, et le script s'arrête s'il voit les vraies données. Sort avec un code non nul si un test
échoue.
"""
from __future__ import annotations

import os
import shutil
import sys
import tempfile
import wave
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TMP = Path(tempfile.mkdtemp(prefix="wavhunt-missing-"))
os.environ["WAVHUNT_DATA"] = str(TMP / "data")
sys.path.insert(0, str(ROOT))

from wavhunt import core  # noqa: E402

if Path(core.DATA).resolve() != (TMP / "data").resolve():
    sys.exit(f"Arrêt : les données de l'app ne sont pas dans le dossier jetable ({core.DATA})")

from wavhunt import rekordbox, sync  # noqa: E402

RESULTS = {"PASS": 0, "FAIL": 0}
SONS = TMP / "sons"


def check(name: str, got, want) -> None:
    ok = got == want
    RESULTS["PASS" if ok else "FAIL"] += 1
    print(f"{'PASS' if ok else 'FAIL'}  {name}" + ("" if ok else f"\n        obtenu  : {got!r}\n        attendu : {want!r}"))


def wav(name: str, seconds: float) -> str:
    p = SONS / name
    p.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(p), "wb") as w:
        w.setnchannels(2)
        w.setsampwidth(2)
        w.setframerate(44100)
        w.writeframes(b"\x00" * int(44100 * seconds) * 4)
    return str(p)


class FakeSoundCloud:
    """Faux client SoundCloud : une playlist avec un son, aucun appel réseau."""
    def __init__(self, token=None):
        self.token, self.s = token, None

    def playlist(self, url):
        return ({"id": 10, "title": "Hardstyle", "permalink": "hardstyle", "permalink_url": url},
                [{"id": 1, "title": "KUKO - SPEED", "duration": 6000, "user": {"username": "KUKO"},
                  "permalink_url": "https://soundcloud.com/x/1"}])

    def likes(self, url):
        return []

    def get(self, path, **params):
        raise AssertionError(f"appel réseau inattendu : {path}")

    def download_url(self, tid):
        return None, "pas de téléchargement dans le banc"


def state() -> tuple:
    t = next(x for x in core.load_lib()["tracks"] if x["id"] == 1)
    return Path(t["local_path"]).name if t.get("local_path") else None, t["status"], (t.get("missing") or {}).get("syncs")


try:
    core.write_json(core.CONFIG_PATH, {**core.DEFAULT_CONFIG, "tracks_dir": str(SONS), "covers_dir": str(TMP / "covers"),
                                       "inbox_dirs": [str(TMP / "inbox")], "rekordbox_xml": str(TMP / "rekordbox.xml"),
                                       "playlists": ["https://soundcloud.com/moi/sets/hardstyle"], "detect_keys": False,
                                       "aiff_enabled": False, "write_tags": False})
    main, ext = wav("KUKO - SPEED.wav", 6), wav("KUKO - SPEED (Extended Mix).wav", 9)
    core.save_lib({"tracks": [{"id": 1, "name": "KUKO - SPEED", "artist": "KUKO", "title": "SPEED", "local_path": main,
                               "alt_paths": [ext], "playlists": ["hardstyle"], "duration": 6, "acquire": "none",
                               "first_seen": "2026-12-01T00:00:00"}], "playlists": [], "likes": None, "ignored_files": []})
    sync.SoundCloud = FakeSoundCloud
    Path(main).unlink()
    seen = []
    for _ in range(sync.MISSING_SYNCS - 1):
        sync.sync(download=False, covers=False)
        seen.append(state())
    check("fichier principal disparu (son dossier existe) : lien gardé, pas « en local », compté à chaque synchro",
          seen, [("KUKO - SPEED.wav", "none", n) for n in range(1, sync.MISSING_SYNCS)])
    sync.sync(download=False, covers=False)
    check(f"après {sync.MISSING_SYNCS} synchros sans lui : le lien part, l'autre version devient la principale",
          state(), ("KUKO - SPEED (Extended Mix).wav", "local", None))
finally:
    rekordbox.flush_export()
    shutil.rmtree(TMP, ignore_errors=True)

print(f"\n{RESULTS['PASS']} PASS, {RESULTS['FAIL']} FAIL")
sys.exit(1 if RESULTS["FAIL"] else 0)
