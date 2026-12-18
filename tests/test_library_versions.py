"""Versions d'un son dans l'API de la bibliothèque (une ligne par version dans la liste), sur des données jetables.

    python tests/test_library_versions.py

Monte une petite bibliothèque dans un dossier temporaire (données de l'app et dossier de sons, de vrais petits WAV),
puis appelle la vraie route de la bibliothèque (api.api_library). WAVHUNT_DATA pointe vers ce dossier avant d'importer
Wavhunt, et le script s'arrête s'il voit les vraies données. Sort avec un code non nul si un test échoue.
"""
from __future__ import annotations

import os
import shutil
import sys
import tempfile
import wave
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TMP = Path(tempfile.mkdtemp(prefix="wavhunt-libversions-"))
os.environ["WAVHUNT_DATA"] = str(TMP / "data")
sys.path.insert(0, str(ROOT))

import numpy  # noqa: E402
import soundfile  # noqa: E402

from wavhunt import core  # noqa: E402

if Path(core.DATA).resolve() != (TMP / "data").resolve():
    sys.exit(f"Arrêt : les données de l'app ne sont pas dans le dossier jetable ({core.DATA})")

from wavhunt import api, keys  # noqa: E402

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


def son(tid: int, artist: str, title: str, main: str | None, *alts: str, duration: float = 0, **kw) -> dict:
    return {"id": tid, "name": f"{artist} - {title}", "artist": artist, "title": title, "local_path": main,
            "alt_paths": list(alts), "playlists": ["p1"], "duration": duration, "acquire": "none",
            "first_seen": "2026-12-01T00:00:00", **kw}


def lib_bytes() -> bytes:
    return core.LIB_PATH.read_bytes()


try:  # dès la préparation : le dossier jetable est effacé même si elle échoue
    cfg = {**core.DEFAULT_CONFIG, "tracks_dir": str(SONS), "covers_dir": str(TMP / "covers"),
           "rekordbox_xml": str(TMP / "rekordbox.xml"), "detect_keys": True, "aiff_enabled": False,
           "write_tags": False}
    core.write_json(core.CONFIG_PATH, cfg)
    homicide = son(1, "beebo & Fyloh", "HOMICIDE", wav("beebo & Fyloh - HOMICIDE (DJ Cut Mix).wav", 3),
                   wav("beebo & Fyloh - HOMICIDE (Extended Mix).wav", 5), duration=200)
    core.save_lib({"tracks": [homicide], "playlists": [{"id": "p1", "slug": "p1", "title": "P1", "track_ids": [1]}],
                   "likes": None, "ignored_files": []})

    lib = api.api_library()
    t = next(x for x in lib["tracks"] if x["id"] == 1)
    check("HOMICIDE : deux versions, la principale d'abord, avec leurs noms affichés",
          [(Path(v["path"]).name, v["main"], v["mix"], v["name"]) for v in t.get("versions") or []],
          [("beebo & Fyloh - HOMICIDE (DJ Cut Mix).wav", True, "DJ Cut Mix", "HOMICIDE"),
           ("beebo & Fyloh - HOMICIDE (Extended Mix).wav", False, "Extended Mix", "HOMICIDE (Extended Mix)")])
    check("HOMICIDE : chaque version a la durée de son fichier (pas celle de SoundCloud)",
          [round(v.get("duration") or 0, 1) for v in t["versions"]], [3.0, 5.0])
    check("HOMICIDE : chaque version a son format et sa qualité",
          [{k: (v.get("file") or {}).get(k) for k in ("ext", "lossless", "bits", "sample_rate", "lq")}
           for v in t["versions"]],
          [{"ext": "wav", "lossless": True, "bits": 16, "sample_rate": 44100, "lq": False}] * 2)

    # ── tonalité et BPM de chaque version ─────────────────────────────────────────────────────────────────────────
    # la principale suit sa correction à la main ; l'autre version a les siens (ici repris de rekordbox, par fichier)
    keys.rb_update(homicide["local_path"], grid=[{"bpm": 140.0, "inizio": 0.1, "battito": 1}])
    keys.rb_update(homicide["alt_paths"][0], key="8A", grid=[{"bpm": 150.0, "inizio": 0.2, "battito": 1}])
    lib = core.load_lib()
    lib["tracks"][0]["key_manual"] = "5A"
    core.save_lib(lib)
    vs = next(x for x in api.api_library()["tracks"] if x["id"] == 1)["versions"]
    check("HOMICIDE : tonalité de chaque version (principale corrigée à la main, autre reprise de rekordbox)",
          [((v.get("key") or {}).get("camelot"), (v.get("key") or {}).get("src")) for v in vs],
          [("5A", "manual"), ("8A", "rekordbox")])
    check("HOMICIDE : BPM de chaque version", [(v.get("grid") or {}).get("bpm") for v in vs], [140.0, 150.0])
    cfg["detect_keys"] = False
    core.write_json(core.CONFIG_PATH, cfg)
    vs = next(x for x in api.api_library()["tracks"] if x["id"] == 1)["versions"]
    check("détection désactivée : seule la tonalité corrigée à la main reste, comme pour la principale",
          [(v.get("key") or {}).get("camelot") for v in vs], ["5A", None])
    cfg["detect_keys"] = True
    core.write_json(core.CONFIG_PATH, cfg)

    # ── une bibliothèque plus complète : les compteurs comptent les sons, pas les versions ─────────────────────────
    forever = son(2, "Restricted, HARDSOK", "FOREVER X SAY MY NAME",
                  wav("HARDSOK - FOREVER X SAY MY NAME (RESTRICTED EDIT).wav", 3),
                  wav("HARDSOK - FOREVER X SAY MY NAME (without predrop).wav", 4),
                  str(SONS / "HARDSOK - FOREVER X SAY MY NAME (VIP).wav"))  # autre version disparue du disque
    single = son(3, "Vlace & Marco Leckbert", "No Sleep", wav("Vlace & Marco Leckbert - No Sleep.wav", 3))
    falling = son(4, "LISTER, NIK SITZ & ANAVAX", "DJ GOT US FALLING IN LOVE AGAIN",
                  wav("LISTER, NIK SITZ & ANAVAX - DJ GOT US FALLING IN LOVE AGAIN.wav", 3),
                  wav("LISTER, NIK SITZ & ANAVAX - DJ GOT US FALLING IN LOVE AGAIN (2).wav", 3))
    wanted = son(5, "KUKO", "RAVE ALARM", None, acquire="buy", acquire_url="https://kuko.bandcamp.com/track/x")
    gone = son(6, "KUKO", "SPEED", str(SONS / "KUKO - SPEED.wav"), wav("KUKO - SPEED (Extended Mix).wav", 4))
    lib = core.load_lib()
    lib["tracks"] += [forever, single, falling, wanted, gone]
    core.save_lib(lib)
    before = lib_bytes()
    lib = api.api_library()
    by = {x["id"]: x for x in lib["tracks"]}
    check("FOREVER X SAY MY NAME : deux versions (l'autre version disparue n'en est pas une), avec leurs noms",
          [v["name"] for v in by[2]["versions"]], ["FOREVER X SAY MY NAME", "FOREVER X SAY MY NAME (without predrop)"])
    check("un son à une seule version : une seule version, qui porte son titre",
          [v["name"] for v in by[3]["versions"]], ["No Sleep"])
    check("une version au mix introuvable : « à nommer », avec le nom de son fichier sans l'artiste",
          [(v["name"], v["state"]) for v in by[4]["versions"]],
          [("DJ GOT US FALLING IN LOVE AGAIN", "guessed"), ("DJ GOT US FALLING IN LOVE AGAIN (2)", "unnamed")])
    check("un son sans fichier, ou dont le fichier principal a disparu : aucune version (une seule ligne)",
          (by[5]["versions"], by[6]["versions"]), ([], []))
    counts = {}
    for x in lib["tracks"]:
        counts[x["status"]] = counts.get(x["status"], 0) + 1
    check("compteurs par statut : un par son, quel que soit son nombre de versions",
          (len(lib["tracks"]), counts), (6, {"local": 4, "buy": 1, "none": 1}))
    check("la bibliothèque n'est pas réécrite par l'affichage", lib_bytes() == before, True)

    # ── fichier principal en FLAC : son format enregistré (sans durée, comme à la liaison), sa durée mesurée ─────────
    flac = SONS / "Mr. Polska - POLSKA JUMPSTYLE VIP.flac"
    soundfile.write(str(flac), numpy.zeros((44100 * 4, 2), dtype="int16"), 44100, subtype="PCM_16")
    polska = son(7, "Mr. Polska", "POLSKA JUMPSTYLE VIP", str(flac), wav("Mr. Polska - POLSKA JUMPSTYLE VIP.wav", 3),
                 file={"ext": "flac", "size": flac.stat().st_size, "lossless": True, "lq": False})
    lib = core.load_lib()
    lib["tracks"].append(polska)
    core.save_lib(lib)
    vs = next(x for x in api.api_library()["tracks"] if x["id"] == 7)["versions"]
    check("principal en FLAC : le format enregistré pour le son, la durée mesurée dans le fichier",
          [((v["file"] or {}).get("ext"), round(v.get("duration") or 0, 1)) for v in vs], [("flac", 4.0), ("wav", 3.0)])
finally:
    shutil.rmtree(TMP, ignore_errors=True)

print(f"\n{RESULTS['PASS']} PASS, {RESULTS['FAIL']} FAIL")
sys.exit(1 if RESULTS["FAIL"] else 0)
