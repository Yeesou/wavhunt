"""Grille et tonalité par version d'un son : réglages attachés à chaque fichier, sur des données jetables.

    python tests/test_version_settings.py

Monte une petite bibliothèque dans un dossier temporaire (données de l'app et dossier de sons, de vrais petits WAV),
puis appelle les vraies actions de l'API, la vraie synchro avec un faux client SoundCloud, l'export rekordbox.xml et
le dossier AIFF. WAVHUNT_DATA pointe vers ce dossier avant d'importer Wavhunt, et le script s'arrête s'il voit les
vraies données. Sort avec un code non nul si un test échoue.
"""
from __future__ import annotations

import os
import shutil
import sys
import tempfile
import time
import urllib.parse as up
import wave
import xml.etree.ElementTree as ET
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TMP = Path(tempfile.mkdtemp(prefix="wavhunt-vsettings-"))
os.environ["WAVHUNT_DATA"] = str(TMP / "data")
sys.path.insert(0, str(ROOT))

import mutagen  # noqa: E402
import numpy  # noqa: E402

from wavhunt import core  # noqa: E402

if Path(core.DATA).resolve() != (TMP / "data").resolve():
    sys.exit(f"Arrêt : les données de l'app ne sont pas dans le dossier jetable ({core.DATA})")

from wavhunt import analysis, api, cleanup, keys, rekordbox, sync, tags, versions  # noqa: E402

RESULTS = {"PASS": 0, "FAIL": 0}
SONS, INBOX, COVERS = TMP / "sons", TMP / "inbox", TMP / "covers"
SEED = iter(range(1, 1000))


def check(name: str, got, want) -> None:
    ok = got == want
    RESULTS["PASS" if ok else "FAIL"] += 1
    print(f"{'PASS' if ok else 'FAIL'}  {name}" + ("" if ok else f"\n        obtenu  : {got!r}\n        attendu : {want!r}"))


def refused(fn, *a, **kw) -> str | None:
    try:
        fn(*a, **kw)
    except core.ApiError as e:
        return str(e)
    return None


def wav(name: str, seconds: float, folder: Path = SONS) -> str:
    """Un vrai petit WAV (16 bits, 44,1 kHz, stéréo) au bruit : chaque fichier a son empreinte."""
    p = folder / name
    p.parent.mkdir(parents=True, exist_ok=True)
    rng = numpy.random.default_rng(next(SEED))
    data = (rng.standard_normal((int(44100 * seconds), 2)) * 3000).astype("<i2")
    with wave.open(str(p), "wb") as w:
        w.setnchannels(2)
        w.setsampwidth(2)
        w.setframerate(44100)
        w.writeframes(data.tobytes())
    return str(p)


def son(tid: int, artist: str, title: str, main: str, *alts: str, duration: float = 0) -> dict:
    return {"id": tid, "name": f"{artist} - {title}", "artist": artist, "title": title, "local_path": main,
            "alt_paths": list(alts), "alt_rejected": [], "playlists": ["hardstyle"], "duration": duration,
            "acquire": "none", "first_seen": "2026-12-01T00:00:00"}


def by_id(tid: int) -> dict:
    return next(t for t in core.load_lib()["tracks"] if t["id"] == tid)


def lib_bytes() -> bytes:
    return core.LIB_PATH.read_bytes()


def id3(path: str, fid: str):
    f = mutagen.File(path)
    if f is None or f.tags is None or fid not in f.tags:
        return None
    return str(f.tags[fid])


def shown(tid: int) -> list:
    t = next(x for x in api.api_library()["tracks"] if x["id"] == tid)
    return [(Path(v["path"]).name, (v.get("grid") or {}).get("bpm"), (v.get("key") or {}).get("camelot"))
            for v in t["versions"]]


def xml_tracks() -> dict:
    """{nom du fichier: (BPM, tonalité)} de rekordbox.xml, réécrit maintenant."""
    xml = rekordbox.export_now()
    out = {}
    for r in ET.parse(xml).getroot().iter("TRACK"):
        if not r.get("Location"):
            continue
        name = up.unquote(Path(r.get("Location")).name)
        tempo = r.find("TEMPO")
        out[name] = (r.get("AverageBpm"), r.get("Tonality"), tempo.get("Bpm") if tempo is not None else None)
    return out


class FakeSoundCloud:
    """Faux client SoundCloud : une playlist préparée à l'avance, aucun appel réseau."""
    RAWS: list = []

    def __init__(self, token=None):
        self.token, self.s = token, None

    def playlist(self, url):
        return {"id": 10, "title": "Hardstyle", "permalink": "hardstyle", "permalink_url": url}, list(self.RAWS)

    def likes(self, url):
        return []

    def get(self, path, **params):
        raise AssertionError(f"appel réseau inattendu : {path}")

    def download_url(self, tid):
        return None, "pas de téléchargement dans le banc"


def raw(tid: int, name: str, seconds: float) -> dict:
    return {"id": tid, "title": name, "duration": int(seconds * 1000), "user": {"username": name.split(" - ")[0]},
            "permalink_url": f"https://soundcloud.com/x/{tid}"}


try:  # dès la préparation : le dossier jetable est effacé même si elle échoue
    cfg = {**core.DEFAULT_CONFIG, "tracks_dir": str(SONS), "covers_dir": str(COVERS),
           "inbox_dirs": [str(INBOX)], "rekordbox_xml": str(TMP / "rekordbox.xml"),
           "aiff_dir": str(TMP / "sons AIFF"), "playlists": ["https://soundcloud.com/moi/sets/hardstyle"],
           "detect_keys": True, "write_tags": True, "aiff_enabled": False}
    core.write_json(core.CONFIG_PATH, cfg)
    main = wav("beebo & Fyloh - HOMICIDE (DJ Cut Mix).wav", 3)
    ext = wav("beebo & Fyloh - HOMICIDE (Extended Mix).wav", 6)
    other = wav("KUKO - RAVE ALARM.wav", 4)
    homicide = son(1, "beebo & Fyloh", "HOMICIDE", main, ext, duration=3)
    kuko = son(2, "KUKO", "RAVE ALARM", other, duration=4)
    core.save_lib({"tracks": [homicide, kuko], "playlists": [], "likes": None, "ignored_files": []})
    before_kuko = Path(other).read_bytes()

    # ── grille réglée sur la principale, puis sur l'Extended Mix : chaque fichier a la sienne ─────────────────────
    api.api_grid({"id": 1, "bpm": 140, "inizio": 0.1, "battito": 1})  # sans path : la principale
    t = by_id(1)
    check("grille : la principale dans grid_manual, sans rien dans version_data",
          (t["grid_manual"]["bpm"], t.get("version_data")), (140.0, None))
    api.api_grid({"id": 1, "path": ext, "bpm": 150, "inizio": 0.2, "battito": 2})  # l'Extended Mix
    t = by_id(1)
    check("grille : l'Extended Mix dans version_data, attachée à son fichier",
          (versions.typed_grid(t, ext)["bpm"], versions.typed_grid(t, ext)["file"] == core.norm_path(ext),
           t["grid_manual"]["bpm"]),
          (150.0, True, 140.0))
    check("grille : même écrit autrement (casse), l'Extended Mix est reconnu",
          keys.manual_grid(t, ext.upper())["bpm"], 150.0)
    check("grille : l'Extended Mix porte son BPM dans ses tags, la principale le sien",
          (id3(main, "TBPM"), id3(ext, "TBPM")), ("140", "150"))
    check("grille : le fichier d'un autre son n'est pas touché", Path(other).read_bytes() == before_kuko, True)

    # ── tonalité corrigée sur chaque version ─────────────────────────────────────────────────────────────────────
    api.api_track({"id": 1, "key": "5A"})  # la principale
    api.api_track({"id": 1, "path": ext, "key": "8A"})  # l'Extended Mix
    t = by_id(1)
    check("tonalité : la principale dans key_manual, l'Extended Mix dans version_data",
          (t["key_manual"], versions.typed_key(t, ext)), ("5A", "8A"))
    check("tonalité : chaque fichier porte sa tonalité dans ses tags (notation classique, TKEY)",
          (id3(main, "TKEY"), id3(ext, "TKEY")), (keys.classic("5A"), keys.classic("8A")))
    check("tonalité : le fichier d'un autre son n'est pas touché", Path(other).read_bytes() == before_kuko, True)
    check("liste : chaque version a sa grille et sa tonalité",
          shown(1), [(Path(main).name, 140.0, "5A"), (Path(ext).name, 150.0, "8A")])

    # ── rekordbox.xml : la grille et la tonalité de chaque version, pour ce fichier seulement ──────────────────────
    rows = xml_tracks()
    check("rekordbox.xml : la grille et la tonalité de l'Extended Mix sont les siennes",
          rows.get(Path(ext).name), ("150.00", keys.classic("8A"), "150.00"))
    check("rekordbox.xml : celles de la principale restent les siennes",
          rows.get(Path(main).name), ("140.00", keys.classic("5A"), "140.00"))
    check("rekordbox.xml : le son d'un autre fichier ne prend pas ces valeurs",
          rows.get(Path(other).name)[0] not in ("140.00", "150.00"), True)

    # ── dossier AIFF : chaque copie reçoit les valeurs de sa version ───────────────────────────────────────────────
    cfg["aiff_enabled"] = True
    core.write_json(core.CONFIG_PATH, cfg)
    api.api_build_aiff()
    mirror = by_id(1).get("mirror") or {}
    copy_main, copy_ext = mirror.get(main), mirror.get(ext)
    check("dossier AIFF : une copie par version", (bool(copy_main), bool(copy_ext)), (True, True))
    check("dossier AIFF : chaque copie porte le BPM et la tonalité de sa version",
          [(id3(p, "TBPM"), id3(p, "TKEY")) for p in (copy_main, copy_ext)],
          [("140", keys.classic("5A")), ("150", keys.classic("8A"))])
    rows = xml_tracks()
    check("rekordbox.xml vers le dossier AIFF : mêmes valeurs par copie",
          [rows.get(Path(p).name) for p in (copy_main, copy_ext)],
          [("140.00", keys.classic("5A"), "140.00"), ("150.00", keys.classic("8A"), "150.00")])
    cfg["aiff_enabled"] = False
    core.write_json(core.CONFIG_PATH, cfg)

    # ── l'extrait audio pour l'éditeur, la grille et la tonalité ciblent la version demandée ───────────────────────
    _wav, total_main = api.api_segment(1, 0, 0.2)
    _wav, total_ext = api.api_segment(1, 0, 0.2, path=ext)
    check("extrait audio : sans path la principale, avec path l'Extended Mix (durées distinctes)",
          (round(total_main), round(total_ext)), (3, 6))
    r = api.api_key_passage({"id": 1, "path": ext, "start": 0.0, "end": 5.5})
    check("tonalité d'un passage : l'Extended Mix répond", bool(r.get("camelot")), True)

    # ── refus : un fichier qui n'est pas une version de ce son, ou pendant une synchro ─────────────────────────────
    before = lib_bytes()
    msgs = [refused(api.api_grid, {"id": 1, "path": other, "bpm": 160, "inizio": 0, "battito": 1}),
            refused(api.api_track, {"id": 1, "path": other, "key": "7A"}),
            refused(api.api_segment, 1, 0, 0.2, path=other),
            refused(api.api_key_passage, {"id": 1, "path": other, "start": 0, "end": 2}),
            refused(api.api_grid, {"id": 1, "path": str(SONS / "inconnu.wav"), "bpm": 160, "inizio": 0, "battito": 1})]
    check("fichier qui n'est pas une version du son : grille, tonalité, extrait et passage refusés, rien d'écrit",
          (msgs, lib_bytes() == before), (["Ce fichier n'est pas une version de ce son"] * 5, True))

    core.SYNC_STATE["running"] = True
    try:
        during = [refused(api.api_grid, {"id": 1, "path": ext, "bpm": 160, "inizio": 0, "battito": 1}),
                  refused(api.api_track, {"id": 1, "path": ext, "key": "7A"})]
    finally:
        core.SYNC_STATE["running"] = False
    check("pendant une synchro : grille et tonalité refusées avec un message clair, rien d'écrit",
          (during, lib_bytes() == before), (["Synchro en cours, réessaie dans un instant"] * 2, True))

    # ── la correction suit le fichier quand il devient la principale (bouton « Principale ») ───────────────────────
    api.api_link({"id": 1, "make_main": ext})
    t = by_id(1)
    check("Principale : l'Extended Mix récupère ses réglages dans les champs de la principale",
          (t["local_path"] == ext, t["grid_manual"]["bpm"], t["key_manual"]),
          (True, 150.0, "8A"))
    check("Principale : l'ancienne principale garde les siens, dans sa fiche de version",
          (versions.typed_grid(t, main)["bpm"], versions.typed_key(t, main)), (140.0, "5A"))
    check("Principale : la liste ne change pas de valeurs",
          shown(1), [(Path(ext).name, 150.0, "8A"), (Path(main).name, 140.0, "5A")])
    rows = xml_tracks()
    check("Principale : rekordbox.xml garde les bonnes valeurs par fichier",
          [(rows.get(Path(ext).name)[0], rows.get(Path(ext).name)[1]),
           (rows.get(Path(main).name)[0], rows.get(Path(main).name)[1])],
          [("150.00", keys.classic("8A")), ("140.00", keys.classic("5A"))])

    # ── renommage sur le disque puis synchro : les corrections suivent les fichiers ───────────────────────────────
    keys.analyze(ext)
    keys.analyze(main)
    deadline = time.monotonic() + 20  # l'analyse en tâche de fond (lancée par la liaison) finit avant le renommage
    while analysis.STATE["running"] and time.monotonic() < deadline:
        time.sleep(0.05)
    ext2 = str(SONS / "beebo & Fyloh - HOMICIDE (Extended Mix) [master].wav")
    main2 = str(SONS / "beebo & Fyloh - HOMICIDE (DJ Cut Mix) [master].wav")
    os.replace(ext, ext2)
    os.replace(main, main2)
    FakeSoundCloud.RAWS = [raw(1, "beebo & Fyloh - HOMICIDE", 6), raw(2, "KUKO - RAVE ALARM", 4)]
    sync.SoundCloud = FakeSoundCloud
    sync.sync(download=False, covers=False)
    t = by_id(1)
    check("renommé puis synchro : les deux fichiers sont retrouvés sous leur nouveau nom",
          (t["local_path"] == ext2, [p for p in t["alt_paths"] if p == main2]),
          (True, [main2]))
    check("renommé puis synchro : grille et tonalité restent attachées à chaque fichier",
          (t["grid_manual"]["bpm"], t["grid_manual"]["file"] == core.norm_path(ext2), t["key_manual"],
           versions.typed_grid(t, main2)["bpm"], versions.typed_grid(t, main2)["file"] == core.norm_path(main2),
           versions.typed_key(t, main2)),
          (150.0, True, "8A", 140.0, True, "5A"))
    rows = xml_tracks()
    check("renommé puis synchro : rekordbox.xml porte les bonnes valeurs sur les nouveaux noms",
          [(rows.get(Path(ext2).name)[0], rows.get(Path(ext2).name)[1]),
           (rows.get(Path(main2).name)[0], rows.get(Path(main2).name)[1])],
          [("150.00", keys.classic("8A")), ("140.00", keys.classic("5A"))])

    # retour : l'ancienne principale (renommée) redevient principale, sa grille revient des version_data
    api.api_link({"id": 1, "make_main": main2})
    t = by_id(1)
    check("retour Principale après renommage : grille et tonalité de ce fichier reviennent sur la principale",
          (t["local_path"] == main2, t["grid_manual"]["bpm"], t["grid_manual"]["file"] == core.norm_path(main2),
           t["key_manual"], versions.typed_grid(t, ext2)["bpm"], versions.typed_key(t, ext2)),
          (True, 140.0, True, "5A", 150.0, "8A"))
    rows = xml_tracks()
    check("retour Principale : mêmes valeurs dans rekordbox.xml",
          [rows.get(Path(p).name)[:2] for p in (main2, ext2)],
          [("140.00", keys.classic("5A")), ("150.00", keys.classic("8A"))])

    # ── protection : un fichier qui porte une correction de version n'est pas un doublon à supprimer ───────────────
    lib = core.load_lib()
    fake_f = {"path": ext2, "file": {"lossless": True}, "duration": 6.0}
    check("Doublons : une grille ou une tonalité de version protège le fichier (pas proposé comme doublon)",
          cleanup.duplicate_of(fake_f, lib, cfg, (1.0, by_id(1))), None)

    # ── import d'un nouveau fichier sur un son : il n'hérite pas des corrections de l'ancien ───────────────────────
    t3_main = wav("Vlace - No Sleep.wav", 3)
    t3 = son(3, "Vlace", "No Sleep", t3_main, duration=3)
    lib = core.load_lib()
    lib["tracks"].append(t3)
    core.save_lib(lib)
    api.api_track({"id": 3, "key": "9A"})
    api.api_grid({"id": 3, "bpm": 130, "inizio": 0.1, "battito": 1})
    incoming = wav("02 - Vlace - No Sleep [FREE DL].wav", 3, INBOX)
    api.api_import({"id": 3, "path": incoming})
    t = by_id(3)
    check("import : le nouveau fichier principal n'hérite ni de la grille ni de la tonalité de l'ancien",
          (t.get("key_manual"), t.get("grid_manual"), t["match"]["method"]), (None, None, "import"))
finally:
    rekordbox.flush_export()
    keys.flush()
    shutil.rmtree(TMP, ignore_errors=True)

print(f"\n{RESULTS['PASS']} PASS, {RESULTS['FAIL']} FAIL")
sys.exit(1 if RESULTS["FAIL"] else 0)
