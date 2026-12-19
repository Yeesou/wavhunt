"""Versions d'un son dans l'API de la bibliothèque (une ligne par version dans la liste), sur des données jetables.

    python tests/test_library_versions.py

Monte une petite bibliothèque dans un dossier temporaire (données de l'app et dossier de sons, de vrais petits WAV),
puis appelle les vraies routes (api.api_library, et la tonalité, la grille et « Principale », qui renvoient ou changent
un son). Les compteurs que la liste fait sur ces entrées sont vérifiés par node tests/test_list_rows.js. WAVHUNT_DATA
pointe vers ce dossier avant d'importer Wavhunt, et le script s'arrête s'il voit les vraies données. Sort avec un code
non nul si un test échoue.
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

from wavhunt import api, keys, rekordbox  # noqa: E402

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
    check("un son sans fichier : aucune version (une seule ligne, sans fichier)", by[5]["versions"], [])
    check("fichier principal disparu : son autre version garde sa ligne et son nom, avec son fichier, jusqu'à la synchro",
          [(Path(v["path"]).name, v["main"], v["name"], round(v.get("duration") or 0, 1), (v.get("file") or {}).get("ext"))
           for v in by[6]["versions"]], [("KUKO - SPEED (Extended Mix).wav", False, "SPEED (Extended Mix)", 4.0, "wav")])
    # les compteurs (barre latérale, puces de statut, total) sont faits par la liste sur ces entrées :
    # test_list_rows.js vérifie qu'ils comptent les sons et pas les lignes ; ici, ce que l'API leur donne
    check("une entrée par son (6), qui porte ses versions (8) : plus de lignes que de sons",
          (len(lib["tracks"]), sum(len(x["versions"]) for x in lib["tracks"])), (6, 8))
    check("statut de chaque son : celui de son fichier principal, jamais d'une autre version (SPEED : disparu)",
          {x["id"]: x["status"] for x in lib["tracks"]}, {1: "local", 2: "local", 3: "local", 4: "local", 5: "buy", 6: "none"})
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

    # ── un son renvoyé par une route (tonalité, grille) : tel que la bibliothèque le montre ───────────────────────
    # l'interface le recopie sur ses lignes : une version supprimée ne doit pas revenir avec un bouton de lecture
    fate = son(8, "Sefa", "Fate", wav("Sefa - Fate.wav", 3), wav("Sefa - Fate (Extended Mix).wav", 4),
               wav("Sefa - Fate (Radio Edit).wav", 2))
    lost = son(9, "Sefa", "Ghost", wav("Sefa - Ghost.wav", 3), wav("Sefa - Ghost (Extended Mix).wav", 4))
    lib = core.load_lib()
    lib["tracks"] += [fate, lost]
    core.save_lib(lib)
    os.remove(fate["alt_paths"][0])  # supprimés hors de Wavhunt
    os.remove(lost["local_path"])
    shown = lambda x: (x["local_path"], x["alt_paths"], x["status"], [v["name"] for v in x.get("versions") or []])  # noqa: E731
    want = (fate["local_path"], fate["alt_paths"][1:], "local", ["Fate", "Fate (Radio Edit)"])
    check("bibliothèque : la version supprimée n'a plus de ligne",
          shown(next(x for x in api.api_library()["tracks"] if x["id"] == 8)), want)
    check("tonalité corrigée : le son renvoyé n'a pas la version supprimée", shown(api.api_track({"id": 8, "key": "6A"})["track"]), want)
    check("grille calée : le son renvoyé n'a pas la version supprimée",
          shown(api.api_grid({"id": 8, "bpm": 150, "inizio": 0.1, "battito": 1})["track"]), want)
    check("library.json garde sa référence (la synchro l'oublie, pas l'affichage)",
          next(x for x in core.load_lib()["tracks"] if x["id"] == 8)["alt_paths"], fate["alt_paths"])
    r = api.api_track({"id": 9, "key": "6A"})["track"]
    check("tonalité corrigée, fichier principal supprimé : le son renvoyé n'est plus en local, son autre version reste",
          (r["local_path"], r.get("missing_file"), r["status"], [v["name"] for v in r["versions"]]),
          (None, lost["local_path"], "none", ["Ghost (Extended Mix)"]))

    # ── son sans fichier principal (pris par un autre son) qui garde une autre version : « Principale » la promeut ──
    cfg["detect_keys"] = False  # pas d'analyse en tâche de fond lancée par la liaison
    core.write_json(core.CONFIG_PATH, cfg)
    orphan = son(10, "Sefa", "Rise", None, wav("Sefa - Rise (Extended Mix).wav", 4), wav("Sefa - Rise (VIP).wav", 3),
                 wav("Sefa - Rise (Radio Edit).wav", 2))
    lib = core.load_lib()
    lib["tracks"].append(orphan)
    core.save_lib(lib)
    check("sans fichier principal : ses autres versions ont leur ligne",
          [v["name"] for v in next(x for x in api.api_library()["tracks"] if x["id"] == 10)["versions"]],
          ["Rise (Extended Mix)", "Rise (VIP)", "Rise (Radio Edit)"])
    api.api_not_version({"id": 10, "path": orphan["alt_paths"][2], "preview": False})
    x = next(x for x in core.load_lib()["tracks"] if x["id"] == 10)
    check("« Ce n'est pas une version… » sur une de ces versions : les autres restent",
          (x["local_path"], x["alt_paths"], x["alt_rejected"]), (None, orphan["alt_paths"][:2], orphan["alt_paths"][2:]))
    api.api_link({"id": 10, "make_main": orphan["alt_paths"][1]})
    x = next(x for x in core.load_lib()["tracks"] if x["id"] == 10)
    check("« Principale » sur une autre : elle devient le fichier principal, comme à la synchro",
          (x["local_path"], x["alt_paths"]), (orphan["alt_paths"][1], orphan["alt_paths"][:1]))
    api.api_link({"id": 10, "path": None})
    x = next(x for x in core.load_lib()["tracks"] if x["id"] == 10)
    check("« Délier » : plus de fichier principal ni d'autre version, comme avant", (x["local_path"], x["alt_paths"]),
          (None, []))
finally:
    rekordbox.flush_export()  # un export demandé par une route, avant d'effacer le dossier jetable
    shutil.rmtree(TMP, ignore_errors=True)

print(f"\n{RESULTS['PASS']} PASS, {RESULTS['FAIL']} FAIL")
sys.exit(1 if RESULTS["FAIL"] else 0)
