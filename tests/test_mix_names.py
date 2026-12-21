"""Nom du mix de chaque version (table version_data de library.json), sur des données jetables : l'action qui le
retient, ce qu'il devient quand les fichiers bougent (synchro, Principale, Doublons, nettoyage…), et où il apparaît
(liste, rekordbox.xml, tags).

    python tests/test_mix_names.py

Monte une petite bibliothèque dans un dossier temporaire (données de l'app et dossier de sons, de vrais petits WAV),
puis appelle les vraies actions de l'API et la vraie synchro, avec un faux client SoundCloud (aucun appel réseau).
WAVHUNT_DATA pointe vers ce dossier avant d'importer Wavhunt, et le script s'arrête s'il voit les vraies données. Sort
avec un code non nul si un test échoue.
"""
from __future__ import annotations

import os
import shutil
import struct
import sys
import tempfile
import urllib.parse as up
import wave
import xml.etree.ElementTree as ET
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TMP = Path(tempfile.mkdtemp(prefix="wavhunt-mixnames-"))
os.environ["WAVHUNT_DATA"] = str(TMP / "data")
sys.path.insert(0, str(ROOT))

import mutagen  # noqa: E402

from wavhunt import core  # noqa: E402

if Path(core.DATA).resolve() != (TMP / "data").resolve():
    sys.exit(f"Arrêt : les données de l'app ne sont pas dans le dossier jetable ({core.DATA})")

from wavhunt import api, keys, rekordbox, sync, tags  # noqa: E402

RESULTS = {"PASS": 0, "FAIL": 0}
SONS = TMP / "sons"


def check(name: str, got, want) -> None:
    ok = got == want
    RESULTS["PASS" if ok else "FAIL"] += 1
    print(f"{'PASS' if ok else 'FAIL'}  {name}" + ("" if ok else f"\n        obtenu  : {got!r}\n        attendu : {want!r}"))


def wav(name: str, seconds: float, folder: Path = SONS) -> str:
    """Un vrai petit WAV muet (16 bits, 44,1 kHz, stéréo) de durée connue."""
    p = folder / name
    p.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(p), "wb") as w:
        w.setnchannels(2)
        w.setsampwidth(2)
        w.setframerate(44100)
        w.writeframes(b"\x00" * int(44100 * seconds) * 4)
    return str(p)


def son(tid: int, artist: str, title: str, main: str | None, *alts: str, duration: float = 0) -> dict:
    return {"id": tid, "name": f"{artist} - {title}", "artist": artist, "title": title, "local_path": main,
            "alt_paths": list(alts), "alt_rejected": [], "playlists": ["hardstyle"], "duration": duration,
            "acquire": "none", "first_seen": "2026-12-01T00:00:00"}


def lib_bytes() -> bytes:
    return core.LIB_PATH.read_bytes()


def by_id(tid: int) -> dict:
    return next(t for t in core.load_lib()["tracks"] if t["id"] == tid)


def shown(tid: int) -> list:
    """Noms affichés des versions d'un son, tels que la liste les reçoit (/api/library)."""
    return [v["name"] for v in next(t for t in api.api_library()["tracks"] if t["id"] == tid)["versions"]]


def xml_names() -> dict:
    """{nom du fichier: nom affiché} de rekordbox.xml, réécrit maintenant."""
    xml = rekordbox.export_now()
    return {up.unquote(Path(r.get("Location")).name): r.get("Name") for r in ET.parse(xml).getroot().iter("TRACK")
            if r.get("Location")}


def tag_title(path: str):
    f = mutagen.File(path)
    return str(f.tags["TIT2"]) if f is not None and f.tags is not None and "TIT2" in f.tags else None


def info_title(path: str):
    """Titre du bloc LIST/INFO d'un WAV (INAM : celui que lisent rekordbox et Windows)."""
    b = Path(path).read_bytes()
    i = b.find(b"INAM")
    if i < 0:
        return None
    n = struct.unpack("<I", b[i + 4:i + 8])[0]
    return b[i + 8:i + 8 + n].rstrip(b"\x00").decode("utf-8")


def refused(fn, *a, **kw) -> str | None:
    try:
        fn(*a, **kw)
    except core.ApiError as e:
        return str(e)
    return None


def set_mix(tid: int, path, mix) -> dict:
    return api.api_version_mix({"id": tid, "path": path, "mix": mix})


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
    cfg = {**core.DEFAULT_CONFIG, "tracks_dir": str(SONS), "covers_dir": str(TMP / "covers"),
           "inbox_dirs": [str(TMP / "inbox")], "rekordbox_xml": str(TMP / "rekordbox.xml"),
           "playlists": ["https://soundcloud.com/moi/sets/hardstyle"], "detect_keys": False, "aiff_enabled": False,
           "write_tags": False}
    core.write_json(core.CONFIG_PATH, cfg)
    FX = "HARDSOK - FOREVER X SAY MY NAME"
    forever = son(1, "Restricted, HARDSOK", "FOREVER X SAY MY NAME", wav(f"{FX} (RESTRICTED EDIT).wav", 3),
                  wav(f"{FX} (without predrop).wav", 6), duration=3)
    homicide = son(2, "beebo & Fyloh", "HOMICIDE", wav("beebo & Fyloh - HOMICIDE (DJ Cut Mix).wav", 3),
                   wav("beebo & Fyloh - HOMICIDE (Extended Mix).wav", 6), duration=3)
    core.save_lib({"tracks": [forever, homicide], "playlists": [], "likes": None, "ignored_files": []})
    predrop = forever["alt_paths"][0]

    # ── l'action : nommer le mix d'une version ────────────────────────────────────────────────────────────────────
    before = lib_bytes()
    core.SYNC_STATE["running"] = True
    try:
        during = refused(set_mix, 1, predrop, "No Predrop")
    finally:
        core.SYNC_STATE["running"] = False
    check("pendant une synchro : refusé avec un message clair, rien d'écrit",
          (during, lib_bytes() == before), ("Synchro en cours, réessaie dans un instant", True))
    check("un fichier qui n'est pas une version de ce son (celui d'un autre son, un inconnu) : refusé, rien d'écrit",
          ([refused(set_mix, 1, p, "No Predrop") for p in (homicide["alt_paths"][0], str(SONS / "inconnu.wav"))],
           lib_bytes() == before), (["Ce fichier n'est pas une version de ce son"] * 2, True))
    set_mix(1, predrop.upper(), "No Predrop")  # le même fichier écrit autrement (casse) est reconnu
    check("FOREVER : le mix saisi donne son nom à la version dans la liste", shown(1),
          ["FOREVER X SAY MY NAME", "FOREVER X SAY MY NAME (No Predrop)"])
    check("FOREVER : le mix saisi part dans rekordbox.xml", xml_names().get(Path(predrop).name),
          "FOREVER X SAY MY NAME (No Predrop)")
    check("HOMICIDE n'est pas touché", shown(2), ["HOMICIDE", "HOMICIDE (Extended Mix)"])
    before, journal = lib_bytes(), len(core.LOG)
    r = set_mix(1, predrop, "  ( No  Predrop ) ")  # le serveur nettoie : c'est le même nom
    check("le même nom une fois nettoyé par le serveur (espaces, parenthèses autour) : rien d'écrit, rien au Journal",
          (r["version"]["name"], lib_bytes() == before, core.LOG[journal:]), ("FOREVER X SAY MY NAME (No Predrop)", True, []))
    set_mix(1, predrop, "")
    check("un nom vide remet la devinette", shown(1), ["FOREVER X SAY MY NAME", "FOREVER X SAY MY NAME (without predrop)"])

    # ── le nom du mix suit le fichier renommé sur le disque (synchro, faux client SoundCloud) ──────────────────────
    FakeSoundCloud.RAWS = [raw(1, "Restricted, HARDSOK - FOREVER X SAY MY NAME", 3),
                           raw(2, "beebo & Fyloh - HOMICIDE", 3)]
    sync.SoundCloud = FakeSoundCloud
    set_mix(1, predrop, "No Predrop")
    keys.analyze(predrop)  # empreinte du son, comme l'analyse en tâche de fond : c'est elle qui retrouve un renommé
    renamed = str(SONS / f"{FX} (No Predrop) [master].wav")
    os.replace(predrop, renamed)
    sync.sync(download=False, covers=False)
    check("renommé sur le disque puis synchro : la version suit le fichier, avec son nom de mix",
          ([Path(p).name for p in by_id(1)["alt_paths"]], shown(1)),
          ([Path(renamed).name], ["FOREVER X SAY MY NAME", "FOREVER X SAY MY NAME (No Predrop)"]))
    check("renommé : rekordbox.xml garde le nom de mix sur le nouveau fichier",
          xml_names().get(Path(renamed).name), "FOREVER X SAY MY NAME (No Predrop)")

    # ── « Principale » : chaque fichier garde son nom de mix ────────────────────────────────────────────────────────
    restricted = forever["local_path"]
    set_mix(1, restricted, "Restricted Edit")  # la principale aussi : il ne se voit qu'une fois en autre version
    api.api_link({"id": 1, "make_main": renamed})
    check("Principale : l'ancienne autre version porte le titre nu, l'ancienne principale son nom de mix saisi",
          [(Path(v["path"]).name, v["name"]) for v in next(t for t in api.api_library()["tracks"] if t["id"] == 1)["versions"]],
          [(Path(renamed).name, "FOREVER X SAY MY NAME"), (Path(restricted).name, "FOREVER X SAY MY NAME (Restricted Edit)")])
    api.api_link({"id": 1, "make_main": restricted})
    check("Principale, retour : chaque fichier retrouve son nom", shown(1),
          ["FOREVER X SAY MY NAME", "FOREVER X SAY MY NAME (No Predrop)"])

    # ── « Ce n'est pas une version… » : aperçu par défaut, puis l'action recalculée ; le fichier repart dans Fichiers
    #    non liés, son nom de mix et sa correspondance AIFF avec lui (la copie reste) ─────────────────────────────────
    extended = homicide["alt_paths"][0]
    set_mix(2, homicide["local_path"], "DJ Cut")
    set_mix(2, extended, "JALO KICK EDIT")
    api.api_grid({"id": 2, "path": extended, "bpm": 128, "inizio": 0.2, "battito": 2})
    api.api_track({"id": 2, "path": extended, "key": "7B"})
    ext_copy = TMP / "sons AIFF" / "beebo & Fyloh - HOMICIDE (Extended Mix).aiff"  # sa copie du dossier AIFF
    ext_copy.parent.mkdir(parents=True, exist_ok=True)
    ext_copy.write_bytes(b"FORM")
    lib = core.load_lib()
    next(x for x in lib["tracks"] if x["id"] == 2)["mirror"] = {extended: str(ext_copy)}
    core.save_lib(lib)
    not_version = lambda path, **kw: api.api_not_version({"id": 2, "path": path, **kw})  # noqa: E731
    before = lib_bytes()
    check("« Ce n'est pas une version… » sur un fichier qui n'est pas une autre version de ce son : refusé, rien d'écrit",
          ([refused(not_version, p, **kw) for p in (homicide["local_path"], renamed) for kw in ({}, {"preview": False})],
           lib_bytes() == before), (["Ce fichier n'est pas une autre version de ce son"] * 4, True))
    pv = not_version(extended)
    check("« Ce n'est pas une version… » : aperçu par défaut, rien d'écrit ; il dit ce qui sera perdu (nom de mix, "
          "correspondance AIFF, grille et tonalité corrigées)",
          ({k: pv.get(k) for k in ("preview", "name", "title", "mix", "copy", "key")},
           (pv.get("grid") or {}).get("bpm"), (pv.get("grid") or {}).get("inizio"), (pv.get("grid") or {}).get("battito"),
           lib_bytes() == before),
          ({"preview": True, "name": "HOMICIDE (JALO KICK EDIT)", "title": "HOMICIDE", "mix": "JALO KICK EDIT",
            "copy": str(ext_copy), "key": "7B"}, 128.0, 0.2, 2, True))
    check("« Ce n'est pas une version… » : rien à perdre pour une version ni nommée, ni calée, ni corrigée, ni copiée",
          {k: api.api_not_version({"id": 1, "path": renamed}).get(k) for k in ("mix", "copy", "grid", "key")},
          {"mix": "No Predrop", "copy": None, "grid": None, "key": None})
    check("ancien appel direct (/api/link, alt_remove) : refusé, rien d'écrit (une page pas rechargée ne sort rien sans "
          "aperçu)", (bool(refused(api.api_link, {"id": 2, "alt_remove": extended})), lib_bytes() == before), (True, True))
    core.SYNC_STATE["running"] = True
    try:
        during = refused(not_version, extended, preview=False)
    finally:
        core.SYNC_STATE["running"] = False
    check("« Ce n'est pas une version… » pendant une synchro : refusé, rien d'écrit",
          (during, lib_bytes() == before), ("Synchro en cours, réessaie dans un instant", True))
    set_mix(2, extended, "")  # l'aperçu a vieilli : le nom de mix a été effacé depuis
    done = not_version(extended.lower(), preview=False)  # écrit autrement : le même fichier
    check("« Ce n'est pas une version… » confirmé : recalculé au moment d'agir (ce qui est vraiment perdu)",
          ({k: done.get(k) for k in ("ok", "mix", "copy", "key")}, (done.get("grid") or {}).get("bpm")),
          ({"ok": True, "mix": None, "copy": str(ext_copy), "key": "7B"}, 128.0))
    check("« Ce n'est pas une version… » : la correspondance AIFF part, la copie reste sur le disque",
          (by_id(2).get("mirror"), ext_copy.is_file()), ({}, True))
    check("« Ce n'est pas une version… » une deuxième fois : le fichier n'est plus une version, refusé",
          refused(not_version, extended, preview=False), "Ce fichier n'est pas une autre version de ce son")
    lib = api.api_library()
    check("« Ce n'est pas une version… » : le fichier est dans Fichiers non liés, plus dans les versions",
          (Path(extended).name in [f["name"] for f in lib["orphans"]], shown(2)), (True, ["HOMICIDE"]))
    check("« Ce n'est pas une version… » : refusé comme version de ce son (alt_rejected), fichier intact",
          ([core.norm_path(p) for p in by_id(2)["alt_rejected"]], Path(extended).is_file()),
          ([core.norm_path(extended)], True))
    check("« Ce n'est pas une version… » : son nom de mix est retiré, celui de la principale reste",
          list((by_id(2).get("version_data") or {}).values()), [{"mix": "DJ Cut"}])
    sync.sync(download=False, covers=False)
    check("synchro suivante : le fichier n'est pas rattaché de nouveau", by_id(2)["alt_paths"], [])

    # ── synchro : version disparue, disque débranché, principale disparue puis remplacée par une autre version ─────
    SP = "KUKO - SPEED"
    speed = son(3, "KUKO", "SPEED", wav(f"{SP} (Original Mix).wav", 6), wav(f"{SP} (Extended Mix).wav", 7),
                wav(f"{SP} (Radio Edit).wav", 8), wav(f"{SP} (VIP).wav", 9, folder=TMP / "externe"), duration=6)
    lib = core.load_lib()
    lib["tracks"].append(speed)
    core.save_lib(lib)
    FakeSoundCloud.RAWS.append(raw(3, "KUKO - SPEED", 6))
    for p, mix in zip([speed["local_path"], *speed["alt_paths"]], ("Original", "Ext", "Radio", "VIP Mix")):
        set_mix(3, p, mix)
    mixes = lambda: sorted(v["mix"] for v in (by_id(3).get("version_data") or {}).values())  # noqa: E731
    Path(speed["alt_paths"][1]).unlink()      # Radio Edit supprimé (son dossier existe)
    shutil.rmtree(TMP / "externe")            # VIP sur un disque débranché
    sync.sync(download=False, covers=False)
    check("synchro : le nom d'une version disparue part avec elle ; celui d'une version sur un disque débranché reste",
          mixes(), ["Ext", "Original", "VIP Mix"])
    Path(speed["local_path"]).unlink()        # la principale disparaît : lien gardé 3 synchros, puis retiré
    for _ in range(sync.MISSING_SYNCS):
        sync.sync(download=False, covers=False)
    t = by_id(3)
    check("principale disparue : l'Extended Mix devient principale et garde son nom de mix, l'ancienne principale perd le sien",
          (Path(t["local_path"]).name, mixes()), (Path(speed["alt_paths"][0]).name, ["Ext", "VIP Mix"]))
    noise = son(10, "KUKO", "NOISE", wav("KUKO - NOISE.wav", 40), duration=40)
    lib = core.load_lib()
    lib["tracks"].append(noise)
    core.save_lib(lib)
    FakeSoundCloud.RAWS.append(raw(10, "KUKO - NOISE", 40))
    set_mix(10, noise["local_path"], "Original")
    Path(noise["local_path"]).unlink()        # la principale disparaît (délai de grâce) ; un autre fichier arrive
    arrived = wav("KUKO - NOISE (master).wav", 40)
    sync.sync(download=False, covers=False)
    t = by_id(10)
    check("délai de grâce : un autre fichier remplace la principale disparue ; l'entrée de l'ancienne est purgée tout de "
          "suite", (Path(t["local_path"]).name, t.get("version_data")), (Path(arrived).name, {}))

    # ── écran Doublons : le fichier mis de côté perd son nom de mix, le fichier gardé garde le sien ─────────────────
    RA = "KUKO - RAVE ALARM"
    rave = son(4, "KUKO", "RAVE ALARM", wav(f"{RA}.wav", 10), wav(f"{RA} (2).wav", 10), wav(f"{RA} (VIP).wav", 12),
               duration=10)
    lib = core.load_lib()
    lib["tracks"].append(rave)
    core.save_lib(lib)
    FakeSoundCloud.RAWS.append(raw(4, "KUKO - RAVE ALARM", 10))
    for p, mix in zip([rave["local_path"], *rave["alt_paths"]], ("Original", "Copie", "VIP")):
        set_mix(4, p, mix)
    api.api_grid({"id": 4, "path": rave["alt_paths"][0], "bpm": 145, "inizio": 0.15, "battito": 2})
    api.api_track({"id": 4, "path": rave["alt_paths"][0], "key": "6A"})
    api.api_track({"id": 4, "key": "9A"})  # tonalité corrigée de la principale : ne suit pas le fichier mis de côté
    groups = [g for g in api.api_dedupe_versions({})["groups"] if g["track_id"] == 4]
    check("Doublons : la copie « (2) » (même durée) est proposée, seule, avec les corrections qu'elle va perdre",
          [([g["name"] for g in x["gone"]], [((f["lost"]["grid"] or {}).get("bpm"), f["lost"]["key"]) for f in x["gone"]])
           for x in groups],
          [([Path(rave["alt_paths"][0]).name], [(145.0, "6A")])])
    ded = api.api_dedupe_versions({"preview": False, "accept": [g["id"] for g in groups]})
    check("Doublons : la tonalité corrigée et les corrections de la copie mise de côté sont annoncées perdues",
          (ded.get("keys_lost"), ded.get("grids_lost")), (["KUKO - RAVE ALARM"], []))
    check("Doublons : la copie mise de côté perd son nom de mix et ses corrections ; la principale et le VIP gardent les leurs",
          (sorted(v["mix"] for v in (by_id(4).get("version_data") or {}).values()), by_id(4).get("key_manual")),
          (["Original", "VIP"], "9A"))

    # ── remixes rangés comme versions : sortis, ils perdent leur nom de mix ─────────────────────────────────────────
    TV = "Restricted, Nik Sitz - Tunnel Vision"
    tunnel = son(5, "Restricted, Nik Sitz", "Tunnel Vision", wav(f"{TV} (Extended Mix).wav", 14),
                 wav(f"{TV} (Ikkhi Remix).wav", 16), duration=14)
    lib = core.load_lib()
    lib["tracks"].append(tunnel)
    core.save_lib(lib)
    FakeSoundCloud.RAWS.append(raw(5, TV, 14))
    set_mix(5, tunnel["local_path"], "Extended")
    set_mix(5, tunnel["alt_paths"][0], "Ikkhi")
    api.api_grid({"id": 5, "path": tunnel["alt_paths"][0], "bpm": 172, "inizio": 0.05, "battito": 1})
    api.api_track({"id": 5, "path": tunnel["alt_paths"][0], "key": "11A"})
    found = api.api_unfile_remixes({})["remixes"]
    check("remix à sortir : l'aperçu dit son nom de mix, sa grille et sa tonalité perdus",
          [(r["lost"]["mix"], (r["lost"]["grid"] or {}).get("bpm"), r["lost"]["key"]) for r in found],
          [("Ikkhi", 172.0, "11A")])
    out = api.api_unfile_remixes({"preview": False, "files": [{"id": r["id"], "path": r["path"]} for r in found]})
    check("remix sorti des versions : son nom de mix, sa grille et sa tonalité partent avec lui, celui de la principale reste",
          ([(x["name"], x["mix"], (x["grid"] or {}).get("bpm"), x["key"]) for x in out["lost"]],
           list((by_id(5).get("version_data") or {}).values())),
          ([ (Path(tunnel["alt_paths"][0]).name, "Ikkhi", 172.0, "11A") ], [{"mix": "Extended"}]))

    # ── liaisons : le fichier lié à un autre son y emporte son nom de mix ; un fichier remplacé ou délié perd le sien ──
    bass = son(6, "KUKO", "BASS", wav("KUKO - BASS.wav", 18), wav("KUKO - BASS (Extended Mix).wav", 20), duration=18)
    treble = son(7, "KUKO", "TREBLE", wav("KUKO - TREBLE.wav", 22), duration=22)
    lib = core.load_lib()
    lib["tracks"] += [bass, treble]
    core.save_lib(lib)
    FakeSoundCloud.RAWS += [raw(6, "KUKO - BASS", 18), raw(7, "KUKO - TREBLE", 22)]
    names_of = lambda tid: sorted(v["mix"] for v in (by_id(tid).get("version_data") or {}).values())  # noqa: E731
    set_mix(6, bass["local_path"], "OG")
    set_mix(6, bass["alt_paths"][0], "Ext Bass")
    api.api_link({"id": 7, "path": bass["alt_paths"][0], "alt": True})  # « Lier comme version » d'un autre son
    check("fichier lié comme version d'un autre son : son nom de mix le suit", (names_of(6), names_of(7), shown(7)),
          (["OG"], ["Ext Bass"], ["TREBLE", "TREBLE (Ext Bass)"]))
    api.api_link({"id": 6, "path": wav("KUKO - BASS (Remaster).wav", 24)})  # un autre fichier principal
    check("fichier principal remplacé par un autre : l'ancien (gardé sur le disque) perd son nom de mix",
          (names_of(6), Path(bass["local_path"]).is_file()), ([], True))
    api.api_link({"id": 7, "path": None})  # Délier : le principal et ses autres versions
    check("son délié : ses noms de mix partent avec ses fichiers", names_of(7), [])

    # ── nettoyage des fichiers non liés : l'entrée morte d'un fichier supprimé est purgée, rien d'autre ──────────────
    junk = wav("KUKO - BASS (junk).wav", 26)
    set_mix(6, by_id(6)["local_path"], "Remaster")
    lib = core.load_lib()  # une entrée restée sur un fichier qui n'est plus une version (bibliothèque modifiée à la main…)
    t = next(x for x in lib["tracks"] if x["id"] == 6)
    t["version_data"][core.norm_path(junk)] = {"mix": "Junk"}
    core.save_lib(lib)
    r = api.api_clean_orphans({"preview": False, "files": [{"path": junk, "size": Path(junk).stat().st_size}]})
    check("nettoyage : le fichier non lié est supprimé, son entrée morte avec lui ; le nom du principal reste",
          (r["deleted"], Path(junk).exists(), names_of(6)), (1, False, ["Remaster"]))

    # ── son dont le fichier principal a été pris par un autre son : ses autres versions gardent leur nom ─────────────
    low = son(8, "KUKO", "LOW", wav("KUKO - LOW.wav", 28), wav("KUKO - LOW (Extended Mix).wav", 30),
              wav("KUKO - LOW (Radio Edit).wav", 32), duration=28)
    lib = core.load_lib()
    lib["tracks"].append(low)
    core.save_lib(lib)
    FakeSoundCloud.RAWS.append(raw(8, "KUKO - LOW", 28))
    set_mix(8, low["alt_paths"][0], "Long")
    set_mix(8, low["alt_paths"][1], "Court")
    api.api_link({"id": 7, "path": low["local_path"]})  # TREBLE prend le fichier principal de LOW
    check("principal pris par un autre son : les autres versions restent, avec leur nom de mix",
          (by_id(8)["local_path"], names_of(8), shown(8)), (None, ["Court", "Long"], ["LOW (Long)", "LOW (Court)"]))
    r = api.api_version_mix({"id": 8, "path": low["alt_paths"][1], "mix": "Radio"})
    check("sans fichier principal, une version restante se nomme quand même",
          (r["version"]["name"], shown(8)), ("LOW (Radio)", ["LOW (Long)", "LOW (Radio)"]))
    api.api_link({"id": 8, "make_main": low["alt_paths"][0]})
    check("Principale sur l'une d'elles : elle prend le titre nu, l'autre garde son nom de mix",
          (shown(8), names_of(8)), (["LOW", "LOW (Radio)"], ["Long", "Radio"]))

    # ── tag titre et dossier AIFF : le nom de mix saisi, comme dans la liste ────────────────────────────────────────
    api.api_write_tags()  # « Écrire les tags » : ces petits WAV n'ont encore aucun titre
    check("tag titre écrit dans le fichier : « Titre (Nom du mix saisi) »", tag_title(renamed),
          "FOREVER X SAY MY NAME (No Predrop)")
    core.write_json(core.CONFIG_PATH, {**cfg, "aiff_dir": str(TMP / "sons AIFF")})
    api.api_build_aiff()
    copy = (by_id(1).get("mirror") or {}).get(renamed)
    check("dossier AIFF : la copie porte le même nom", (bool(copy), tag_title(copy) if copy else None),
          (True, "FOREVER X SAY MY NAME (No Predrop)"))

    # ── tag titre déjà écrit : il suit le nom de mix saisi (fichier et copie AIFF) s'il vaut l'ancien nom affiché ; ──
    #    un titre que tu as mis toi-même reste ──────────────────────────────────────────────────────────────────────
    SN = "HARDSOK - SAY MY NAME"
    say = son(9, "HARDSOK", "SAY MY NAME", wav(f"{SN}.wav", 34), wav(f"{SN} (without predrop).wav", 36),
              wav(f"{SN} (Extended Mix).wav", 38), duration=34)
    lib = core.load_lib()
    lib["tracks"].append(say)
    core.save_lib(lib)
    nopre, ext9 = say["alt_paths"]
    tags.tag_file(Path(nopre), say, "SAY MY NAME (without predrop)", None, "image/jpeg")  # le nom deviné, écrit avant
    tags.tag_file(Path(ext9), say, "Mon edit du samedi", None, "image/jpeg")              # un titre à toi
    core.write_json(core.CONFIG_PATH, {**cfg, "aiff_dir": str(TMP / "sons AIFF"), "write_tags": True, "aiff_enabled": True})
    api.api_build_aiff()
    copies = by_id(9).get("mirror") or {}
    titles = lambda p: (tag_title(p), info_title(p), tag_title(copies.get(p)) if copies.get(p) else None)  # noqa: E731
    set_mix(9, nopre, "No Predrop")
    check("mix saisi : le titre déjà écrit (l'ancien nom deviné) suit, dans le fichier (ID3, bloc INFO) et sa copie AIFF",
          titles(nopre), ("SAY MY NAME (No Predrop)",) * 3)
    set_mix(9, ext9, "Extended")
    check("mix saisi : un titre que tu as mis toi-même reste, dans le fichier et sa copie AIFF", titles(ext9),
          ("Mon edit du samedi",) * 3)
    set_mix(9, nopre, "")
    check("mix remis à la devinette : le titre revient au nom deviné", titles(nopre), ("SAY MY NAME (without predrop)",) * 3)
    core.write_json(core.CONFIG_PATH, {**cfg, "aiff_dir": str(TMP / "sons AIFF"), "write_tags": False, "aiff_enabled": True})
    set_mix(9, nopre, "NP")
    check("réglage « taguer les fichiers » coupé : le fichier n'est pas touché, sa copie AIFF suit", titles(nopre),
          ("SAY MY NAME (without predrop)", "SAY MY NAME (without predrop)", "SAY MY NAME (NP)"))
finally:
    keys.flush()  # avant d'effacer le dossier jetable : le vidage différé (atexit) n'a plus où écrire
    rekordbox.flush_export()  # un export demandé par une action ou la synchro, avant d'effacer le dossier jetable
    shutil.rmtree(TMP, ignore_errors=True)

print(f"\n{RESULTS['PASS']} PASS, {RESULTS['FAIL']} FAIL")
sys.exit(1 if RESULTS["FAIL"] else 0)
