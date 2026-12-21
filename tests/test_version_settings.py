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


def mp3(name: str, seconds: float) -> str:
    """Un vrai MP3 (bruit) : le fichier avec perte d'un groupe de doublons à échanger (WAV sans perte préféré)."""
    import soundfile as sf
    p = SONS / name
    rng = numpy.random.default_rng(next(SEED))
    data = (rng.standard_normal((int(44100 * seconds), 2)) * 0.08).astype("float32")
    sf.write(str(p), data, 44100, format="MP3")
    return str(p)


def kick(name: str, seconds: float, bpm: int = 120) -> str:
    """Un WAV de kicks réguliers : la grille automatique y est trouvée (même mix testable par _grid_carry)."""
    p = SONS / name
    sr = 44100
    n = int(sr * seconds)
    y = numpy.zeros(n)
    tt = numpy.arange(int(0.18 * sr)) / sr
    shape = numpy.sin(2 * numpy.pi * (55 * numpy.exp(-tt * 18) + 45) * tt) * numpy.exp(-tt * 22)
    period = 60.0 / bpm
    for k in range(int(seconds / period) + 1):
        s = int(round(k * period * sr))
        if s >= n:
            break
        seg = shape[:min(len(shape), n - s)]
        y[s:s + len(seg)] += 0.8 * seg
    y += numpy.random.default_rng(next(SEED)).standard_normal(n) * 0.01
    data = (numpy.clip(y, -1, 1) * 30000).astype("<i2")
    with wave.open(str(p), "wb") as w:
        w.setnchannels(2)
        w.setsampwidth(2)
        w.setframerate(sr)
        w.writeframes(numpy.column_stack([data, data]).tobytes())
    return str(p)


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

    # ── version hors du dossier de sons : refusée comme le fichier d'un autre son ─────────────────────────────────
    AILLEURS = TMP / "ailleurs"
    dehors = wav("Glace - Dehors.wav", 3, AILLEURS)
    g_main = wav("Vlace - Glace.wav", 3)
    lib = core.load_lib()
    lib["tracks"].append(son(10, "Vlace", "Glace", g_main, dehors, duration=3))
    core.save_lib(lib)
    before = lib_bytes()
    msgs = [refused(api.api_grid, {"id": 10, "path": dehors, "bpm": 140, "inizio": 0, "battito": 1}),
            refused(api.api_track, {"id": 10, "path": dehors, "key": "5A"}),
            refused(api.api_segment, 10, 0, 0.2, path=dehors),
            refused(api.api_key_passage, {"id": 10, "path": dehors, "start": 0, "end": 2})]
    check("version hors du dossier de sons : grille, tonalité, extrait et passage refusés, rien d'écrit",
          (msgs, lib_bytes() == before), (["Ce fichier n'est pas une version de ce son"] * 4, True))

    # ── sans fichier principal : l'autre version reste réglable, puis « Principale » la promeut ────────────────────
    cfg["aiff_enabled"] = True
    core.write_json(core.CONFIG_PATH, cfg)
    sm_main = wav("Vlace - Sans.wav", 3)
    sm_alt = wav("Vlace - Sans (Extended Mix).wav", 5)
    taker_other = wav("Vlace - Autre.wav", 4)
    lib = core.load_lib()
    lib["tracks"].append(son(11, "Vlace", "Sans", sm_main, sm_alt, duration=3))
    lib["tracks"].append(son(12, "Vlace", "Autre", taker_other, duration=4))
    core.save_lib(lib)
    api.api_grid({"id": 11, "path": sm_alt, "bpm": 128, "inizio": 0.1, "battito": 2})
    api.api_track({"id": 11, "path": sm_alt, "key": "6A"})
    lib = core.load_lib()
    rekordbox.mirror_all(lib, cfg)
    core.save_lib(lib)
    api.api_link({"id": 12, "path": sm_main})  # l'autre son prend la principale de « Sans »
    t = by_id(11)
    copy = (t.get("mirror") or {}).get(sm_alt)
    check("sans principale : l'autre version et sa copie AIFF restent, ses réglages restent les siens",
          (t.get("local_path"), t.get("alt_paths"), bool(copy) and Path(copy).is_file(),
           versions.typed_grid(t, sm_alt)["bpm"], versions.typed_key(t, sm_alt),
           t.get("grid_manual"), t.get("key_manual")),
          (None, [sm_alt], True, 128.0, "6A", None, None))
    api.api_grid({"id": 11, "path": sm_alt, "bpm": 129, "inizio": 0.2, "battito": 3})
    api.api_track({"id": 11, "path": sm_alt, "key": "7A"})
    t = by_id(11)
    check("sans principale : grille et tonalité de l'autre version s'enregistrent dans sa fiche de version",
          ((versions.typed_grid(t, sm_alt) or {}).get("bpm"), versions.typed_key(t, sm_alt),
           t.get("grid_manual"), t.get("key_manual")),
          (129.0, "7A", None, None))
    api.api_link({"id": 11, "make_main": sm_alt})
    t = by_id(11)
    copy2 = (t.get("mirror") or {}).get(sm_alt)
    check("sans principale : « Principale » sur l'autre version reprend ses réglages et garde sa copie AIFF",
          (t.get("local_path"), t.get("alt_paths"), (t.get("grid_manual") or {}).get("bpm"), t.get("key_manual"),
           t.get("version_data") or {}, (t.get("match") or {}).get("method"),
           bool(copy2) and Path(copy2).is_file() and copy2 == copy),
          (sm_alt, [], 129.0, "7A", {}, "manual", True))

    # ── « Prendre » de l'écran Doublons : jumeaux, grille/tonalité perdues, autres versions adoptées ──────────────
    twin_main, twin_src = wav("Vlace - Jumeau.wav", 4), wav("Vlace - Jumeau (autre).wav", 4)
    twin_alt, src_alt = wav("Vlace - Jumeau (Radio).wav", 5), wav("Vlace - Jumeau (Extended).wav", 6)
    lib = core.load_lib()
    auto = {"method": "auto", "at": "2026-12-01T00:00:00"}
    lib["tracks"].append({**son(16, "Vlace", "Jumeau", twin_main, twin_alt, duration=4), "match": dict(auto)})
    lib["tracks"].append({**son(17, "Vlace", "Jumeau", twin_src, src_alt, duration=4), "match": dict(auto)})
    core.save_lib(lib)
    api.api_grid({"id": 16, "bpm": 140, "inizio": 0.0, "battito": 1})
    api.api_track({"id": 16, "key": "5A"})
    api.api_grid({"id": 16, "path": twin_alt, "bpm": 145, "inizio": 0.1, "battito": 1})
    api.api_track({"id": 16, "path": twin_alt, "key": "6A"})
    api.api_version_mix({"id": 16, "path": twin_alt, "mix": "Radio"})
    api.api_grid({"id": 17, "bpm": 132, "inizio": 0.0, "battito": 2})
    api.api_track({"id": 17, "key": "7A"})
    api.api_grid({"id": 17, "path": src_alt, "bpm": 150, "inizio": 0.2, "battito": 2})
    api.api_track({"id": 17, "path": src_alt, "key": "8A"})
    api.api_version_mix({"id": 17, "path": src_alt, "mix": "Extended"})
    lib = core.load_lib()
    rekordbox.mirror_all(lib, cfg)
    core.save_lib(lib)
    pv = api.api_dedupe_versions({})
    tw17 = [x for x in pv["twins"] if {x["a"]["track_id"], x["b"]["track_id"]} == {16, 17}]
    pair = {x["a"]["track_id"]: x["a"] for x in tw17} | {x["b"]["track_id"]: x["b"] for x in tw17} if tw17 else {}
    check("Prendre : l'aperçu dit que la grille de l'ancien fichier est remplacée par celle du fichier pris, et la tonalité perdue",
          [(pair[i]["grid_take"], (pair[i]["lost_take"].get("grid") or {}).get("bpm"), pair[i]["lost_take"].get("key"))
           for i in sorted(pair)],
          [("suit", 140.0, "5A"), ("suit", 132.0, "7A")])
    x16, y17 = by_id(16), by_id(17)
    check("Prendre : une grille calée à la main qui suit le fichier n'est pas annoncée perdue ; la tonalité l'est toujours",
          (api._take_lost(x16, {"local_path": twin_src, "grid_manual": None}, "suit"),
           api._take_lost(x16, {"local_path": twin_src, "grid_manual": {"file": core.norm_path(twin_src),
                                                                       "bpm": 132}}, "suit"),
           api._take_lost(x16, {"local_path": twin_src, "grid_manual": None}, "perdue")),
          ({"grid": None, "key": "5A"},
           {"grid": x16["grid_manual"], "key": "5A"},
           {"grid": x16["grid_manual"], "key": "5A"}))
    check("Prendre : une grille qui ne peut pas être vérifiée (fichiers non analysés) est annoncée « perdue »",
          api._grid_preview(x16, twin_main, twin_src, giver={}), "perdue")
    src_copy = (y17.get("mirror") or {}).get(src_alt)
    core.LOG.clear()
    r = api.api_link({"id": 16, "path": twin_src, "take_alts": True})
    t16, t17 = by_id(16), by_id(17)
    rl = r.get("lost") or {}
    check("Prendre : le fichier pris devient la principale, la grille et la tonalité du donneur sont reprises",
          (r.get("grid"), (rl.get("grid") or {}).get("bpm"), rl.get("key"), t16.get("local_path"),
           (t16.get("grid_manual") or {}).get("bpm"), t16.get("key_manual"), (t16.get("match") or {}).get("method")),
          ("suit", 140.0, "5A", twin_src, 132.0, "7A", "manual"))
    vd16 = t16.get("version_data") or {}
    v_src_alt = vd16.get(core.norm_path(src_alt)) or {}
    v_twin_alt = vd16.get(core.norm_path(twin_alt)) or {}
    check("Prendre : les autres versions du donneur sont adoptées avec leur fiche (nom de mix, grille, tonalité)",
          (t16.get("alt_paths"), v_src_alt.get("mix"), (v_src_alt.get("grid") or {}).get("bpm"), v_src_alt.get("key"),
           v_twin_alt.get("mix"), (v_twin_alt.get("grid") or {}).get("bpm"), v_twin_alt.get("key")),
          ([twin_alt, src_alt], "Extended", 150.0, "8A", "Radio", 145.0, "6A"))
    check("Prendre : l'ancien fichier du preneur est mis de côté, ses corrections ne sont pas gardées avec lui, les copies AIFF suivent",
          (twin_main in (t16.get("replaced_files") or []), Path(twin_main).is_file(),
           (t16.get("version_data") or {}).get(core.norm_path(twin_main)),
           twin_src in (t16.get("mirror") or {}), src_alt in (t16.get("mirror") or {}),
           (t16.get("mirror") or {}).get(src_alt) == src_copy and Path(src_copy).is_file(),
           twin_main in (t16.get("mirror") or {}),
           any("grille calée à la main du fichier repris reprise" in l and "tonalité corrigée 5A oubliée" in l
               for l in core.LOG)),
          (True, True, None, True, True, True, False, True))
    check("Prendre : le donneur n'a plus de fichier ni de versions ; sa copie AIFF est passée au preneur",
          (t17.get("local_path"), t17.get("alt_paths"), t17.get("version_data") or {}, t17.get("mirror") or {},
           (t17.get("match") or {}).get("method")), (None, [], {}, {}, None))

    cfg["aiff_enabled"] = False
    core.write_json(core.CONFIG_PATH, cfg)

    # ── Doublons : échanger la principale (MP3) contre un WAV qui a déjà sa propre grille ───────────────────────────
    swap_mp3 = mp3("Vlace - Echange.mp3", 20)
    swap_wav = wav("Vlace - Echange.wav", 20)
    lib = core.load_lib()
    lib["tracks"].append(son(15, "Vlace", "Echange", swap_mp3, swap_wav, duration=20))
    core.save_lib(lib)
    api.api_grid({"id": 15, "bpm": 140, "inizio": 0.0, "battito": 1})
    api.api_track({"id": 15, "key": "5A"})
    api.api_grid({"id": 15, "path": swap_wav, "bpm": 132, "inizio": 0.1, "battito": 2})
    mp3_bytes, before = Path(swap_mp3).read_bytes(), lib_bytes()
    pv = api.api_dedupe_versions({})
    gs = [g for g in pv["groups"] if g["track_id"] == 15]
    g = gs[0] if len(gs) == 1 else {}
    check("Doublons : le WAV sans perte devient la principale ; la grille de l'ancienne (le WAV a la sienne) est perdue",
          (len(gs), g.get("swap"), g.get("grid"), Path(g.get("keep", {}).get("path", "")).name,
           [(Path(f["path"]).name, f.get("was_main"), (f.get("lost", {}).get("grid") or {}).get("bpm"),
             f.get("lost", {}).get("key")) for f in g.get("gone", [])], lib_bytes() == before),
          (1, True, "perdue", Path(swap_wav).name, [(Path(swap_mp3).name, True, 140.0, "5A")], True))
    core.LOG.clear()
    ded = api.api_dedupe_versions({"preview": False, "accept": [g["id"]]})
    t = by_id(15)
    check("Doublons : la grille et la tonalité perdues avec l'ancienne principale sont annoncées",
          (ded.get("detached"), ded.get("tracks"), ded.get("grids_lost"), ded.get("keys_lost")),
          (1, 1, ["Vlace - Echange"], ["Vlace - Echange"]))
    check("Doublons : la nouvelle principale garde sa grille, pas la tonalité de l'ancienne ; l'ancienne fiche est purgée",
          (t.get("local_path"), (t.get("grid_manual") or {}).get("bpm"),
           (t.get("grid_manual") or {}).get("file") == core.norm_path(swap_wav), t.get("key_manual"),
           t.get("version_data") or {}, t.get("alt_paths"),
           [Path(p).name for p in t.get("alt_rejected") or []],
           swap_mp3 in (t.get("replaced_files") or []), Path(swap_mp3).read_bytes() == mp3_bytes),
          (swap_wav, 132.0, True, None, {}, [], [Path(swap_mp3).name], True, True))
    check("Doublons : le Journal dit la grille recalée et la tonalité perdue avec l'ancien MP3",
          (any("grille calée à la main de « Vlace - Echange » : elle ne suit pas" in l for l in core.LOG),
           any("tonalité corrigée de Vlace - Echange.mp3" in l and "perdue avec lui" in l for l in core.LOG)),
          (True, True))

    # ── remplacer la principale : grille/tonalité de l'ancien fichier perdues, reportées (même mix), ou déliées ───
    rp_old, rp_new = wav("Vlace - Change.wav", 4), wav("Vlace - Change [master].wav", 6)
    lib = core.load_lib()
    lib["tracks"].append(son(13, "Vlace", "Change", rp_old, duration=4))
    core.save_lib(lib)
    api.api_grid({"id": 13, "bpm": 140, "inizio": 0.0, "battito": 1})
    api.api_track({"id": 13, "key": "5A"})
    core.LOG.clear()
    r = api.api_link({"id": 13, "path": rp_new})
    t = by_id(13)
    check("remplacer la principale (autre durée) : l'ancienne grille et la tonalité sont perdues et annoncées",
          (r.get("grid"), (r.get("lost", {}).get("grid") or {}).get("bpm"), r.get("lost", {}).get("key"),
           t.get("local_path"), t.get("grid_manual"), t.get("key_manual"), t.get("version_data") or {}),
          ("perdue", 140.0, "5A", rp_new, None, None, {}))
    check("remplacer la principale : le Journal dit que la grille ne suit pas et la tonalité est oubliée",
          (any("grille calée à la main ne suit pas" in l for l in core.LOG),
           any("tonalité corrigée 5A oubliée" in l for l in core.LOG)), (True, True))
    check("remplacer la principale : l'ancien fichier reste sur le disque et noté remplacé",
          (Path(rp_old).is_file(), rp_old in (t.get("replaced_files") or [])), (True, True))

    k_old, k_new = kick("Vlace - Portee.wav", 20), SONS / "Vlace - Portee [master].wav"
    shutil.copyfile(k_old, k_new)
    lib = core.load_lib()
    lib["tracks"].append(son(14, "Vlace", "Portee", k_old, duration=20))
    core.save_lib(lib)
    keys.analyze(k_old)
    keys.analyze(str(k_new))
    check("remplacer la principale (même mix analysé) : préparation, les deux analyses ont une grille",
          bool((keys.grid_raw(k_old) or {}).get("bpm") and (keys.grid_raw(str(k_new)) or {}).get("bpm")), True)
    api.api_grid({"id": 14, "bpm": 121, "inizio": 0.05, "battito": 3})
    api.api_track({"id": 14, "key": "4A"})
    core.LOG.clear()
    r = api.api_link({"id": 14, "path": str(k_new)})
    t = by_id(14)
    check("remplacer la principale (même mix analysé) : la grille calée à la main suit le nouveau fichier, la tonalité est perdue",
          (r.get("grid"), r.get("lost"), t.get("local_path"),
           (t.get("grid_manual") or {}).get("bpm"), (t.get("grid_manual") or {}).get("file") == core.norm_path(str(k_new)),
           (t.get("grid_manual") or {}).get("from_file"), t.get("key_manual"), t.get("version_data") or {}),
          ("suit", {"grid": None, "key": "4A"}, str(k_new), 121.0, True, Path(k_old).name, None, {}))
    check("remplacer la principale : le Journal dit la grille reportée et la tonalité oubliée",
          (any("grille calée à la main reportée" in l for l in core.LOG),
           any("tonalité corrigée 4A oubliée" in l for l in core.LOG)), (True, True))

    # ── délier le fichier principal : grille et tonalité corrigées annoncées perdues ────────────────────────────────
    api.api_track({"id": 14, "key": "6A"})
    r = api.api_link({"id": 14, "path": None})
    t = by_id(14)
    check("délier la principale : la grille calée à la main et la tonalité sont annoncées perdues et effacées",
          ((r.get("lost", {}).get("grid") or {}).get("bpm"), r.get("lost", {}).get("key"),
           t.get("local_path"), t.get("alt_paths"), t.get("grid_manual"), t.get("key_manual"),
           t.get("version_data") or {}),
          (121.0, "6A", None, [], None, None, {}))

    # ── Doublons à supprimer : toute correction à la main, même une tonalité seule, protège le fichier ─────────────
    lib = core.load_lib()
    kuko = next(x for x in lib["tracks"] if x["id"] == 2)
    f_cand = {"path": main2, "file": {"lossless": True}, "duration": 4.0}
    check("Doublons : une tonalité corrigée sur la principale protège un fichier qui serait un doublon",
          cleanup.duplicate_of(f_cand, lib, cfg, (1.0, kuko)), None)
    lib_t = {"tracks": [{**kuko}, {**next(x for x in lib["tracks"] if x["id"] == 1), "key_manual": None,
                                   "grid_manual": None, "version_data": {}}]}
    check("Doublons : sans cette correction, le même fichier serait proposé comme doublon",
          bool(cleanup.duplicate_of(f_cand, lib_t, cfg, (1.0, kuko))), True)
    lib_alt = {"tracks": [{**kuko}, {**next(x for x in lib["tracks"] if x["id"] == 1), "key_manual": None,
                                     "grid_manual": None, "version_data": {core.norm_path(ext2): {"key": "8A"}}}]}
    check("Doublons : une tonalité corrigée sur une autre version protège aussi le fichier",
          cleanup.duplicate_of({"path": ext2, "file": {"lossless": True}, "duration": 6.0}, lib_alt, cfg,
                               (1.0, lib_alt["tracks"][1])), None)
finally:
    rekordbox.flush_export()
    keys.flush()
    shutil.rmtree(TMP, ignore_errors=True)

print(f"\n{RESULTS['PASS']} PASS, {RESULTS['FAIL']} FAIL")
sys.exit(1 if RESULTS["FAIL"] else 0)
