"""Noms des versions dans rekordbox.xml et dans le tag titre des fichiers, sur des données jetables.

    python tests/test_export_versions.py

Monte une petite bibliothèque dans un dossier temporaire (données de l'app et dossier de sons, de vrais petits WAV),
puis appelle le vrai export rekordbox.xml, le vrai dossier AIFF et le vrai tag des fichiers. WAVHUNT_DATA pointe vers ce dossier avant
d'importer Wavhunt, et le script s'arrête s'il voit les vraies données. Sort avec un code non nul si un test échoue.
"""
from __future__ import annotations

import os
import shutil
import sys
import tempfile
import urllib.parse as up
import wave
import xml.etree.ElementTree as ET
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TMP = Path(tempfile.mkdtemp(prefix="wavhunt-export-"))
os.environ["WAVHUNT_DATA"] = str(TMP / "data")
sys.path.insert(0, str(ROOT))

import mutagen  # noqa: E402

from wavhunt import core  # noqa: E402

if Path(core.DATA).resolve() != (TMP / "data").resolve():
    sys.exit(f"Arrêt : les données de l'app ne sont pas dans le dossier jetable ({core.DATA})")

from wavhunt.rekordbox import export_rekordbox, mirror_library  # noqa: E402
from wavhunt.tags import tag_file, tag_track_files  # noqa: E402

RESULTS = {"PASS": 0, "FAIL": 0}
SONS = TMP / "sons"


def check(name: str, got, want) -> None:
    ok = got == want
    RESULTS["PASS" if ok else "FAIL"] += 1
    print(f"{'PASS' if ok else 'FAIL'}  {name}" + ("" if ok else f"\n        obtenu  : {got!r}\n        attendu : {want!r}"))


def wav(name: str, seconds: float) -> str:
    """Un vrai petit WAV muet (16 bits, 44,1 kHz, stéréo) de durée connue."""
    p = SONS / name
    p.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(p), "wb") as w:
        w.setnchannels(2)
        w.setsampwidth(2)
        w.setframerate(44100)
        w.writeframes(b"\x00" * int(44100 * seconds) * 4)
    return str(p)


def tag_title(path: str):
    f = mutagen.File(path)
    return str(f.tags["TIT2"]) if f is not None and f.tags is not None and "TIT2" in f.tags else None


def names_by_file(xml: Path) -> dict:
    return {up.unquote(Path(r.get("Location")).name): r.get("Name") for r in ET.parse(xml).getroot().iter("TRACK")
            if r.get("Location")}


def son(tid: int, artist: str, title: str, main: str, *alts: str) -> dict:
    return {"id": tid, "artist": artist, "title": title, "local_path": main, "alt_paths": list(alts),
            "playlists": ["p1"], "first_seen": "2026-12-01T00:00:00"}


cfg = {**core.DEFAULT_CONFIG, "tracks_dir": str(SONS), "covers_dir": str(TMP / "covers"),
       "rekordbox_xml": str(TMP / "rekordbox.xml"), "detect_keys": False, "aiff_enabled": False}
homicide = son(1, "beebo & Fyloh", "HOMICIDE", wav("beebo & Fyloh - HOMICIDE (DJ Cut Mix).wav", 3),
               wav("beebo & Fyloh - HOMICIDE (Extended Mix).wav", 5))
forever = son(2, "Restricted, HARDSOK", "FOREVER X SAY MY NAME",
              wav("HARDSOK - FOREVER X SAY MY NAME (RESTRICTED EDIT).wav", 3),
              wav("HARDSOK - FOREVER X SAY MY NAME (without predrop).wav", 4))
single = son(3, "Vlace & Marco Leckbert", "No Sleep", wav("Vlace & Marco Leckbert - No Sleep (Original Mix).wav", 3))
lib = {"tracks": [homicide, forever, single], "likes": None,
       "playlists": [{"id": "p1", "title": "Ma playlist", "track_ids": [1, 2, 3]}]}

try:
    # ── rekordbox.xml ─────────────────────────────────────────────────────────────────────────────────────────────
    root = ET.parse(export_rekordbox(lib, cfg)).getroot()
    rows = root.findall("./COLLECTION/TRACK")
    by_file = names_by_file(TMP / "rekordbox.xml")
    check("rekordbox.xml : HOMICIDE et HOMICIDE (Extended Mix)",
          [by_file.get("beebo & Fyloh - HOMICIDE (DJ Cut Mix).wav"),
           by_file.get("beebo & Fyloh - HOMICIDE (Extended Mix).wav")],
          ["HOMICIDE", "HOMICIDE (Extended Mix)"])
    check("rekordbox.xml : FOREVER X SAY MY NAME et sa version sans predrop",
          [by_file.get("HARDSOK - FOREVER X SAY MY NAME (RESTRICTED EDIT).wav"),
           by_file.get("HARDSOK - FOREVER X SAY MY NAME (without predrop).wav")],
          ["FOREVER X SAY MY NAME", "FOREVER X SAY MY NAME (without predrop)"])
    check("rekordbox.xml : un son à une version garde son nom",
          by_file.get("Vlace & Marco Leckbert - No Sleep (Original Mix).wav"), "No Sleep")
    check("rekordbox.xml : une ligne par fichier, toutes dans la playlist",
          (len(rows), len(root.findall(".//NODE[@Name='Ma playlist']/TRACK"))), (5, 5))

    # ── dossier AIFF : copies taguées avec le nom de leur version, et rekordbox.xml qui pointe vers elles ────────────
    # (avant le tag des originaux : sinon une copie reprendrait simplement le titre de son original)
    aiff = {**cfg, "aiff_enabled": True, "aiff_dir": str(TMP / "sons AIFF")}
    core.save_lib(lib)
    mirror_library(aiff)
    mirrors = {k: v for t in core.load_lib()["tracks"] for k, v in (t.get("mirror") or {}).items()}
    check("dossier AIFF : une copie par fichier, notée dans library.json", len(mirrors), 5)
    check("dossier AIFF : la copie de chaque autre version porte « Titre (Mix) »",
          [tag_title(mirrors.get(homicide["alt_paths"][0], "")), tag_title(mirrors.get(forever["alt_paths"][0], ""))],
          ["HOMICIDE (Extended Mix)", "FOREVER X SAY MY NAME (without predrop)"])
    lib = core.load_lib()
    homicide, forever, single = lib["tracks"]
    by_aiff = names_by_file(export_rekordbox(lib, aiff))
    check("rekordbox.xml vers le dossier AIFF : mêmes noms",
          [by_aiff.get("beebo & Fyloh - HOMICIDE (Extended Mix).aiff"),
           by_aiff.get("HARDSOK - FOREVER X SAY MY NAME (without predrop).aiff"),
           by_aiff.get("Vlace & Marco Leckbert - No Sleep (Original Mix).aiff")],
          ["HOMICIDE (Extended Mix)", "FOREVER X SAY MY NAME (without predrop)", "No Sleep"])

    # ── tag titre écrit dans les fichiers ─────────────────────────────────────────────────────────────────────────
    for t in (homicide, forever, single):
        tag_track_files(t, cfg)
    check("tags : titre de chaque version de HOMICIDE",
          [tag_title(homicide["local_path"]), tag_title(homicide["alt_paths"][0])],
          ["HOMICIDE", "HOMICIDE (Extended Mix)"])
    check("tags : la version sans predrop porte « Titre (Mix) », même si le fichier ne commence pas par l'artiste",
          tag_title(forever["alt_paths"][0]), "FOREVER X SAY MY NAME (without predrop)")
    check("tags : un son à une version garde son titre", tag_title(single["local_path"]), "No Sleep")
    kuko = son(4, "KUKO", "RAVE ALARM", wav("KUKO - RAVE ALARM.wav", 3), wav("KUKO - RAVE ALARM (Extended Mix).wav", 4))
    tag_file(Path(kuko["alt_paths"][0]), kuko, "Rave Alarm (Extended)", None, "image/jpeg")
    tag_track_files(kuko, cfg)
    check("tags : un titre déjà présent dans le fichier est gardé", tag_title(kuko["alt_paths"][0]),
          "Rave Alarm (Extended)")

    # ── une autre version disparue du disque n'empêche pas l'export ──────────────────────────────────────────────
    Path(homicide["alt_paths"][0]).unlink()
    names = names_by_file(export_rekordbox(lib, cfg))
    check("rekordbox.xml : une autre version introuvable est sautée, le reste est exporté",
          (len(names), names.get("beebo & Fyloh - HOMICIDE (DJ Cut Mix).wav")), (4, "HOMICIDE"))
finally:
    shutil.rmtree(TMP, ignore_errors=True)

print(f"\n{RESULTS['PASS']} PASS, {RESULTS['FAIL']} FAIL")
sys.exit(1 if RESULTS["FAIL"] else 0)
