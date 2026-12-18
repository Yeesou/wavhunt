"""Remixes rangés comme versions : aperçu, sortie des versions et synchro suivante, sur des données jetables.

    python tests/test_remixes.py

Monte une petite bibliothèque dans un dossier temporaire (données de l'app, dossier de sons et dossier AIFF, de vrais
petits WAV et FLAC), puis appelle la vraie action de l'API et la vraie synchro, avec un faux client SoundCloud (aucun
appel réseau). WAVHUNT_DATA pointe vers ce dossier avant d'importer Wavhunt, et le script s'arrête s'il voit les
vraies données. Sort avec un code non nul si un test échoue.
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
TMP = Path(tempfile.mkdtemp(prefix="wavhunt-remixes-"))
os.environ["WAVHUNT_DATA"] = str(TMP / "data")
sys.path.insert(0, str(ROOT))

import numpy  # noqa: E402
import soundfile  # noqa: E402

from wavhunt import core  # noqa: E402

if Path(core.DATA).resolve() != (TMP / "data").resolve():
    sys.exit(f"Arrêt : les données de l'app ne sont pas dans le dossier jetable ({core.DATA})")

from wavhunt import api, rekordbox, sync  # noqa: E402

RESULTS = {"PASS": 0, "FAIL": 0}
SONS = TMP / "sons"


def check(name: str, got, want) -> None:
    ok = got == want
    RESULTS["PASS" if ok else "FAIL"] += 1
    print(f"{'PASS' if ok else 'FAIL'}  {name}" + ("" if ok else f"\n        obtenu  : {got!r}\n        attendu : {want!r}"))


def audio(name: str, seconds: float) -> str:
    """Un vrai petit fichier muet (WAV 16 bits ou FLAC, 44,1 kHz, stéréo) de durée connue."""
    p = SONS / name
    p.parent.mkdir(parents=True, exist_ok=True)
    if p.suffix == ".flac":
        soundfile.write(str(p), numpy.zeros((int(44100 * seconds), 2), dtype="int16"), 44100, subtype="PCM_16")
    else:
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


def xml_names() -> dict:
    """{nom du fichier: nom affiché} de rekordbox.xml, réécrit maintenant."""
    xml = rekordbox.export_now()
    return {up.unquote(Path(r.get("Location")).name): r.get("Name") for r in ET.parse(xml).getroot().iter("TRACK")
            if r.get("Location")}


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

    TV = "Restricted, Nik Sitz - Tunnel Vision"
    REMIXERS = ("Ikkhi", "Junkie Kid", "KX CHR", "PSP & PYREZ", "So Juice")
    REMIX = {r: audio(f"{TV} ({r} Remix).flac", 3 + i * 0.5) for i, r in enumerate(REMIXERS)}
    tunnel = son(1, "Restricted, Nik Sitz", "Tunnel Vision", audio(f"{TV} (Extended Mix).wav", 8), *REMIX.values(),
                 duration=8)
    homicide = son(2, "beebo & Fyloh", "HOMICIDE", audio("beebo & Fyloh - HOMICIDE (DJ Cut Mix).wav", 3),
                   audio("beebo & Fyloh - HOMICIDE (Extended Mix).wav", 5), duration=3)
    fugue = son(3, "Contrefaçon", "Fugue 451 (Von Bikräv Remix)",
                audio("Contrefaçon - Fugue 451 (Von Bikräv Remix) (2).flac", 4),
                audio("Contrefaçon - Fugue 451 (Von Bikräv Remix).flac", 4), duration=4)
    ikkhi = son(900, "Restricted, Nik Sitz", "Tunnel Vision (Ikkhi Remix)", None, duration=3)  # son SoundCloud du remix
    core.save_lib({"tracks": [tunnel, homicide, fugue, ikkhi], "playlists": [], "likes": None, "ignored_files": []})

    # ── aperçu : la liste exacte, rien d'écrit ────────────────────────────────────────────────────────────────────
    before = lib_bytes()
    preview = api.api_unfile_remixes({})
    check("aperçu par défaut : les 5 remixes de Tunnel Vision, avec leur son",
          [(r["id"], r["title"], Path(r["path"]).name, r["credit"]) for r in preview["remixes"]],
          [(1, "Tunnel Vision", Path(p).name, f"{r} Remix") for r, p in REMIX.items()])
    check("aperçu : library.json n'est pas réécrit", lib_bytes() == before, True)
    confirmed = [{"id": r["id"], "path": r["path"]} for r in preview["remixes"]]

    # ── refus pendant une synchro ─────────────────────────────────────────────────────────────────────────────────
    core.SYNC_STATE["running"] = True
    try:
        api.api_unfile_remixes({"preview": False, "files": confirmed})
        refused = None
    except core.ApiError as e:
        refused = str(e)
    finally:
        core.SYNC_STATE["running"] = False
    check("pendant une synchro : refusé avec un message clair, rien d'écrit",
          (refused, lib_bytes() == before), ("Synchro en cours, réessaie dans un instant", True))

    # ── confirmation sans la liste de l'aperçu : refusée ─────────────────────────────────────────────────────────────
    refusals = []
    for body in ({"preview": False}, {"preview": False, "files": []}, {"preview": False, "files": "tout"}):
        try:
            api.api_unfile_remixes(body)
            refusals.append(None)
        except core.ApiError as e:
            refusals.append(str(e).split(" :")[0])
    check("sans la liste confirmée (absente, vide, pas une liste) : refusé, rien d'écrit",
          (refusals, lib_bytes() == before), (["Aperçu manquant"] * 3, True))

    # ── confirmation : la liste recalculée, croisée avec ce que tu as vu ─────────────────────────────────────────
    # entre l'aperçu et la confirmation : un remix disparaît du disque, un autre est rangé (pas montré), et la
    # confirmation cite une vraie version (aperçu trafiqué ou vieilli). La copie AIFF d'Ikkhi est notée dans « mirror ».
    copy_ikkhi = TMP / "sons AIFF" / Path(REMIX["Ikkhi"]).name
    copy_ikkhi.parent.mkdir(parents=True)
    shutil.copy2(REMIX["Ikkhi"], copy_ikkhi)
    sefa = audio(f"{TV} (Sefa Remix).flac", 6)
    lib = core.load_lib()
    lib["tracks"][0]["alt_paths"].append(sefa)
    lib["tracks"][0]["mirror"] = {tunnel["local_path"]: str(TMP / "sons AIFF" / f"{TV} (Extended Mix).aiff"),
                                  REMIX["Ikkhi"]: str(copy_ikkhi)}
    core.save_lib(lib)
    Path(REMIX["So Juice"]).unlink()
    on_disk = sorted(p.name for p in SONS.iterdir())
    homicide_before = by_id(2)
    core.LOG.clear()
    # un chemin confirmé écrit dans une autre casse (Windows) est le même fichier
    confirmed = [{**c, "path": c["path"].upper()} if "KX CHR" in c["path"] else c for c in confirmed]
    r = api.api_unfile_remixes({"preview": False, "files": [*confirmed, {"id": 2, "path": homicide["alt_paths"][0]}]})
    moved = [REMIX[x] for x in REMIXERS[:4]]
    check("confirmation : 4 sortis, 1 disparu signalé, 1 qui n'est plus dans la liste, 1 nouveau pas montré",
          {k: r.get(k) for k in ("unfiled", "missing", "changed", "not_shown")},
          {"unfiled": 4, "missing": [Path(REMIX["So Juice"]).name], "changed": 1, "not_shown": 1})
    t = by_id(1)
    check("Tunnel Vision : les 4 remixes sortent de ses versions ; le disparu et le nouveau ne sont pas touchés",
          t["alt_paths"], [REMIX["So Juice"], sefa])
    check("Tunnel Vision : les 4 remixes sont refusés comme versions (alt_rejected)", sorted(t["alt_rejected"]),
          sorted(moved))
    check("Tunnel Vision : la correspondance AIFF du remix sorti est retirée, celle du principal reste",
          t["mirror"], {tunnel["local_path"]: str(TMP / "sons AIFF" / f"{TV} (Extended Mix).aiff")})
    check("la copie AIFF du remix sorti reste sur le disque", copy_ikkhi.is_file(), True)
    check("HOMICIDE, cité dans la confirmation, n'est pas touché", by_id(2), homicide_before)
    check("aucun fichier supprimé du dossier de sons", sorted(p.name for p in SONS.iterdir()), on_disk)
    check("Journal : une ligne par fichier sorti",
          [sum(Path(p).name in line for line in core.LOG) for p in moved], [1, 1, 1, 1])
    check("l'aperçu suivant ne montre plus que le remix rangé après coup",
          [x["path"] for x in api.api_unfile_remixes({"preview": True})["remixes"]], [sefa])
    names = xml_names()
    check("rekordbox.xml : les remixes sortis n'y sont plus, le principal et le remix pas montré restent",
          ([Path(p).name in names for p in moved], names.get(Path(tunnel["local_path"]).name),
           names.get(Path(sefa).name)), ([False] * 4, "Tunnel Vision", "Tunnel Vision (Sefa Remix)"))

    # ── synchro suivante (faux client SoundCloud) ───────────────────────────────────────────────────────────────────
    # arrivent dans le dossier de sons : un nouveau remix de Tunnel Vision et une vraie autre version de HOMICIDE
    tweekaz = audio(f"{TV} (Da Tweekaz Remix).wav", 12)  # autre durée que le principal (8 s) : pas le même mix
    radio = audio("beebo & Fyloh - HOMICIDE (Radio Edit).wav", 7)
    FakeSoundCloud.RAWS = [raw(1, "Restricted, Nik Sitz - Tunnel Vision", 8), raw(2, "beebo & Fyloh - HOMICIDE", 3),
                           raw(3, "Contrefaçon - Fugue 451 (Von Bikräv Remix)", 4),
                           raw(900, "Restricted, Nik Sitz - Tunnel Vision (Ikkhi Remix)", 3)]
    sync.SoundCloud = FakeSoundCloud
    sync.sync(download=False, covers=False)
    t = by_id(1)
    check("synchro : les remixes sortis ne sont pas rattachés à Tunnel Vision, ni le nouveau remix",
          [Path(p).name for p in t["alt_paths"]], [Path(sefa).name])
    check("synchro : les remixes sortis restent refusés comme versions", sorted(t["alt_rejected"]), sorted(moved))
    check("synchro : le remix d'Ikkhi est associé à son propre son SoundCloud", by_id(900)["local_path"],
          REMIX["Ikkhi"])
    check("synchro : une vraie autre version de HOMICIDE est rattachée, elle",
          [Path(p).name for p in by_id(2)["alt_paths"]],
          ["beebo & Fyloh - HOMICIDE (Extended Mix).wav", Path(radio).name])
    linked = {core.norm_path(p) for x in core.load_lib()["tracks"]
              for p in [x.get("local_path"), *(x.get("alt_paths") or [])] if p}
    check("synchro : les autres remixes restent dans Fichiers non liés",
          [core.norm_path(p) in linked for p in [*moved[1:], tweekaz]], [False] * 4)

    # ── la liste montrée par l'interface est celle de l'action ──────────────────────────────────────────────────────
    # un son dont le fichier principal a disparu (dossier présent) garde ses remixes dans la liste ; un remix rangé
    # dans un sous-dossier ou hors du dossier de sons n'y est pas : Fichiers non liés ne le montrerait pas une fois sorti
    warface = audio("KUKO - RAVE ALARM (Warface Remix).wav", 5)
    sub = audio("vieux/KUKO - RAVE ALARM (Sub Zero Project Remix).wav", 5)
    elsewhere = TMP / "ailleurs" / "KUKO - RAVE ALARM (Rejecta Remix).wav"
    elsewhere.parent.mkdir()
    shutil.copy2(warface, elsewhere)
    lib = core.load_lib()
    lib["tracks"].append(son(5, "KUKO", "RAVE ALARM", str(SONS / "KUKO - RAVE ALARM (Extended Mix).wav"), warface, sub,
                             str(elsewhere), duration=6))
    core.save_lib(lib)
    shown = [x["path"] for x in api.api_library()["remixes"]]
    check("liste de l'interface = aperçu de l'action, principal disparu compris, sans sous-dossier ni ailleurs",
          (shown, [x["path"] for x in api.api_unfile_remixes({})["remixes"]]), ([sefa, warface], [sefa, warface]))
finally:
    rekordbox.flush_export()  # un export demandé par l'action ou la synchro, avant d'effacer le dossier jetable
    shutil.rmtree(TMP, ignore_errors=True)

print(f"\n{RESULTS['PASS']} PASS, {RESULTS['FAIL']} FAIL")
sys.exit(1 if RESULTS["FAIL"] else 0)
