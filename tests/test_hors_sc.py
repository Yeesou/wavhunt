"""Sons hors SoundCloud créés depuis un fichier ou sans fichier : pré-remplissage, création, synchro, rekordbox.xml et
protections, sur des données jetables.

    python tests/test_hors_sc.py

Monte une petite bibliothèque dans un dossier temporaire (données de l'app, dossier de sons, Inbox, dossier des
covers, de vrais petits WAV avec ou sans tags), puis appelle les vraies actions de l'API, la vraie synchro avec un faux
client SoundCloud (toute requête réseau fait échouer le test) et le vrai export rekordbox.xml. WAVHUNT_DATA pointe
vers ce dossier avant d'importer Wavhunt, et le script s'arrête s'il voit les vraies données. Sort avec un code non nul
si un test échoue.
"""
from __future__ import annotations

import ctypes
import hashlib
import json
import os
import shutil
import struct
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.parse as up
import urllib.request
import wave
import xml.etree.ElementTree as ET
import zipfile
import zlib
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TMP = Path(tempfile.mkdtemp(prefix="wavhunt-horssc-"))
os.environ["WAVHUNT_DATA"] = str(TMP / "data")
sys.path.insert(0, str(ROOT))

import numpy  # noqa: E402
from mutagen.id3 import APIC, TCON, TDRC, TIT2, TPE1, TPUB  # noqa: E402
from mutagen.wave import WAVE  # noqa: E402

from wavhunt import core  # noqa: E402

if Path(core.DATA).resolve() != (TMP / "data").resolve():
    sys.exit(f"Arrêt : les données de l'app ne sont pas dans le dossier jetable ({core.DATA})")

from wavhunt import api, hors_sc, inbox, keys, links, rekordbox, server, sync, tags  # noqa: E402

RESULTS = {"PASS": 0, "FAIL": 0}
SONS, INBOX, COVERS, AILLEURS = TMP / "sons", TMP / "inbox", TMP / "covers", TMP / "ailleurs"


def check(name: str, got, want) -> None:
    ok = got == want
    RESULTS["PASS" if ok else "FAIL"] += 1
    print(f"{'PASS' if ok else 'FAIL'}  {name}" + ("" if ok else f"\n        obtenu  : {got!r}\n        attendu : {want!r}"))


def refused(fn, *a) -> str | None:
    """Message de refus (ApiError) d'une action, None si elle passe."""
    try:
        fn(*a)
    except core.ApiError as e:
        return str(e)
    return None


SEED = iter(range(1, 1000))


def audio(path: Path, seconds: float) -> Path:
    """Un vrai petit WAV (16 bits, 44,1 kHz, stéréo) de bruit : chaque fichier a son propre son (empreinte)."""
    path.parent.mkdir(parents=True, exist_ok=True)
    rng = numpy.random.default_rng(next(SEED))
    data = (rng.standard_normal((int(44100 * seconds), 2)) * 3000).astype("<i2")
    with wave.open(str(path), "wb") as w:
        w.setnchannels(2)
        w.setsampwidth(2)
        w.setframerate(44100)
        w.writeframes(data.tobytes())
    return path


def png(color: int) -> bytes:
    """Une vraie image PNG de 1 × 1 pixel."""
    def chunk(kind, data):
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data) & 0xFFFFFFFF)
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", 1, 1, 8, 2, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(b"\x00" + bytes([color, color, color]))) + chunk(b"IEND", b""))


def tagged(path: Path, seconds: float, cover: bytes | None = None, **tags) -> Path:
    """Un WAV avec un tag ID3 : artist, title, genre, label, year, et une cover intégrée."""
    audio(path, seconds)
    w = WAVE(str(path))
    w.add_tags()
    for cls, k in ((TPE1, "artist"), (TIT2, "title"), (TCON, "genre"), (TPUB, "label"), (TDRC, "year")):
        if tags.get(k):
            w.tags.add(cls(encoding=3, text=[tags[k]]))
    if cover:
        w.tags.add(APIC(encoding=0, mime="image/png", type=3, desc="", data=cover))
    w.save()
    return path


def tag_text(path: Path, fid: str) -> str | None:
    """Valeur texte d'un tag ID3 d'un WAV (TIT2, TPE1, TALB.)."""
    f = WAVE(str(path))
    frames = f.tags.getall(fid) if f.tags else []
    return " ".join(str(x) for fr in frames for x in getattr(fr, "text", [])) or None


class FakeSoundCloud:
    """Faux client SoundCloud : une playlist préparée à l'avance ; toute autre requête fait échouer le test."""
    RAWS: list = []

    def __init__(self, token=None):
        self.token, self.s = token, None

    def playlist(self, url):
        return {"id": 10, "title": "Hardstyle", "permalink": "hardstyle", "permalink_url": url}, list(self.RAWS)

    def likes(self, url):
        return []

    def get(self, path, **params):
        raise AssertionError(f"appel réseau inattendu : {path} {params}")

    def download_url(self, tid):
        return None, "pas de téléchargement dans le banc"


def raw(tid: int, name: str, seconds: float) -> dict:
    return {"id": tid, "title": name, "duration": int(seconds * 1000), "user": {"username": name.split(" - ")[0]},
            "permalink_url": f"https://soundcloud.com/x/{tid}"}


def digest(p) -> str:
    return hashlib.md5(Path(p).read_bytes()).hexdigest()


def lib_bytes() -> bytes:
    return core.LIB_PATH.read_bytes()


def lib_content() -> dict:
    """library.json sans l'heure d'écriture : un retour arrière réécrit le fichier (et son updated_at) à l'identique."""
    return {k: v for k, v in json.loads(lib_bytes()).items() if k != "updated_at"}


def by_id(tid: int) -> dict:
    return next(t for t in core.load_lib()["tracks"] if t["id"] == tid)


try:  # dès la préparation : le dossier jetable est effacé même si elle échoue
    for d in (SONS, INBOX, COVERS, AILLEURS):
        d.mkdir(parents=True)
    cfg = {**core.DEFAULT_CONFIG, "tracks_dir": str(SONS), "covers_dir": str(COVERS), "inbox_dirs": [str(INBOX)],
           "rekordbox_xml": str(TMP / "rekordbox.xml"), "playlists": ["https://soundcloud.com/moi/sets/hardstyle"],
           "detect_keys": False, "aiff_enabled": False, "write_tags": False}
    core.write_json(core.CONFIG_PATH, cfg)
    core.save_lib({"tracks": [], "playlists": [], "likes": None, "ignored_files": []})

    # ── pré-remplissage : les tags du fichier, sans rien écrire ─────────────────────────────────────────────────────
    COVER = png(200)
    yque = tagged(SONS / "yque.wav", 4, COVER, artist="Abelardo", title="Y Que Fue", genre="Hardstyle",
                  label="Sin Fronteras", year="2021-06-04")
    before, file_before = lib_bytes(), digest(yque)
    p = hors_sc.api_prefill({"path": str(yque)})
    check("pré-remplissage : artiste, titre, genre, label et année lus dans les tags",
          {k: p.get(k) for k in ("artist", "title", "genre", "label", "year", "from")},
          {"artist": "Abelardo", "title": "Y Que Fue", "genre": "Hardstyle", "label": "Sin Fronteras", "year": "2021",
           "from": "tags"})
    check("pré-remplissage : la cover intégrée est proposée (type, taille)",
          (p["cover"] or {}).get("mime"), "image/png")
    check("pré-remplissage : rien n'est écrit (library.json, fichier)", (lib_bytes() == before, digest(yque)),
          (True, file_before))

    bare = audio(INBOX / "02 - Kami - Luz del Alba [FREE DL].wav", 3)
    p = hors_sc.api_prefill({"path": str(bare)})
    check("sans tags : artiste et titre d'après le nom « Artiste - Titre » (sans numéro ni mention de DL), pas de cover",
          {k: p.get(k) for k in ("artist", "title", "genre", "year", "cover", "from")},
          {"artist": "Kami", "title": "Luz del Alba", "genre": None, "year": None, "cover": None, "from": "name"})

    info = audio(SONS / "info.wav", 3)  # WAV de gate tagué seulement dans son bloc INFO (ce que lit rekordbox)
    tags.write_wav_info(info, {"artist": "Rêverie", "title": "Nuit Blanche", "genre": "Rawstyle"})
    check("WAV tagué seulement dans le bloc INFO : lu aussi",
          {k: hors_sc.api_prefill({"path": str(info)})[k] for k in ("artist", "title", "genre")},
          {"artist": "Rêverie", "title": "Nuit Blanche", "genre": "Rawstyle"})

    zipped = tagged(TMP / "z" / "Abelardo - Otra.wav", 3, COVER, artist="Abelardo", title="Otra", year="2019")
    with zipfile.ZipFile(INBOX / "pack.zip", "w") as z:
        z.write(zipped, "pack/Abelardo - Otra.wav")
    p = hors_sc.api_prefill({"path": str(INBOX / "pack.zip"), "member": "pack/Abelardo - Otra.wav"})
    check("fichier dans un zip de l'Inbox : ses tags et sa cover lus sans l'extraire",
          (p["artist"], p["title"], p["year"], (p["cover"] or {}).get("mime"), sorted(x.name for x in INBOX.iterdir())),
          ("Abelardo", "Otra", "2019", "image/png", sorted([bare.name, "pack.zip"])))

    outside = audio(AILLEURS / "Abelardo - Lejos.wav", 3)
    check("pré-remplissage : un fichier hors du dossier de sons et des dossiers surveillés est refusé",
          refused(hors_sc.api_prefill, {"path": str(outside)}),
          "Fichier invalide (il doit être dans ton dossier de sons ou un dossier surveillé)")
    check("pré-remplissage : un fichier qui n'est pas audio est refusé",
          refused(hors_sc.api_prefill, {"path": str(INBOX / "pack.zip")}), "Ce n'est pas un fichier audio")

    # ── création depuis Fichiers non liés : le fichier est lié sur place ────────────────────────────────────────────
    BANDCAMP = "https://abelardo.bandcamp.com/track/y-que-fue"
    FICHE = {"artist": "Abelardo", "title": "Y Que Fue", "genre": "Hardstyle", "label": "Sin Fronteras", "year": "2021",
             "source_url": BANDCAMP}
    core.LOG.clear()
    r = hors_sc.api_create({**FICHE, "cover": "file", "path": str(yque), "mode": "link"})
    t = by_id(r["id"])
    check("création : id entier négatif attribué par le serveur (le premier : -1)", r["id"], -1)
    check("création : marqueur hors_sc, ni lien ni compteurs SoundCloud, lien d'origine et année gardés",
          {k: t.get(k) for k in ("hors_sc", "url", "plays", "likes", "source_url", "release_date", "artist", "title",
                                 "genre", "label", "playlists", "manual", "duration")},
          {"hors_sc": True, "url": None, "plays": None, "likes": None, "source_url": BANDCAMP, "release_date": "2021",
           "artist": "Abelardo", "title": "Y Que Fue", "genre": "Hardstyle", "label": "Sin Fronteras", "playlists": [],
           "manual": False, "duration": None})
    check("depuis Fichiers non liés : lié sur place (le fichier ne bouge pas)",
          (t["local_path"], yque.is_file(), digest(yque)), (str(yque), True, file_before))
    view = next(x for x in api.api_library()["tracks"] if x["id"] == -1)
    check("statut « En local », fait partie de ta liste (pas un like à trier)", (view["status"], view["triage"]),
          ("local", False))
    check("la cover du fichier est copiée dans le dossier des covers",
          (Path(t["cover_path"]).parent == COVERS, Path(t["cover_path"]).name, Path(t["cover_path"]).read_bytes() == COVER),
          (True, "Abelardo - Y Que Fue.png", True))
    check("la création est notée dans le Journal",
          sum("hors SoundCloud" in line and "Abelardo - Y Que Fue" in line for line in core.LOG), 1)

    r2 = hors_sc.api_create({"artist": "Rêverie", "title": "Nuit Blanche", "cover": "none", "path": str(info),
                             "mode": "link"})
    check("id suivant : le plus petit id existant moins 1 ; sans cover choisie, pas de cover",
          (r2["id"], by_id(-2)["cover_path"], by_id(-2)["source_url"], by_id(-2)["release_date"]), (-2, None, None, None))

    # ── création depuis l'Inbox : le fichier est importé (règles actuelles), une image du disque en cover ───────────
    IMG = png(90)
    image = AILLEURS / "pochette.png"
    image.write_bytes(IMG)
    r3 = hors_sc.api_create({"artist": "Kami", "title": "Luz del Alba", "source_url": "youtube.com/watch?v=abc",
                             "cover": "image", "image": str(image), "path": str(bare), "mode": "import"})
    t = by_id(r3["id"])
    check("depuis l'Inbox : importé dans le dossier de sons, renommé « Artiste - Titre » (le fichier a quitté l'Inbox)",
          (r3["id"], t["local_path"], bare.exists(), t["match"]["method"]),
          (-3, str(SONS / "Kami - Luz del Alba.wav"), False, "import"))
    check("une image du disque : copiée dans le dossier des covers, l'originale reste",
          (Path(t["cover_path"]).name, Path(t["cover_path"]).read_bytes() == IMG, image.read_bytes() == IMG),
          ("Kami - Luz del Alba.png", True, True))
    check("lien d'origine sans « https:// » : complété", t["source_url"], "https://youtube.com/watch?v=abc")

    r4 = hors_sc.api_create({"artist": "Abelardo", "title": "Otra", "year": "2019", "cover": "file",
                             "path": str(INBOX / "pack.zip"), "member": "pack/Abelardo - Otra.wav", "mode": "import"})
    t = by_id(r4["id"])
    check("membre d'un zip de l'Inbox : extrait et renommé, le zip reste, sa cover intégrée copiée",
          (t["local_path"], (INBOX / "pack.zip").is_file(), Path(t["cover_path"]).read_bytes() == COVER),
          (str(SONS / "Abelardo - Otra.wav"), True, True))
    check("après l'import, l'Inbox ne propose plus le membre du zip",
          [f["name"] for f in inbox.api_inbox()["files"]], [])

    # ── refus : rien n'est écrit (library.json, covers, fichiers) ──────────────────────────────────────────────────
    libre = audio(SONS / "Libre - Son.wav", 3)
    dl = audio(INBOX / "Libre - Autre.wav", 3)
    lien_dur = SONS / "lien dur.wav"
    os.link(SONS / "Kami - Luz del Alba.wav", lien_dur)
    ignore = audio(SONS / "ignore.wav", 3)
    point = audio(SONS / ".zzz point.wav", 3)  # nom en « . » (fichier ._ de macOS…) : caché partout ailleurs
    cache = audio(SONS / "zzz caché.wav", 3)
    if os.name == "nt":  # attribut « caché » de Windows
        ctypes.windll.kernel32.SetFileAttributesW(str(cache), 0x2)
    lib = core.load_lib()
    lib["ignored_files"].append(f"{ignore}|")
    core.save_lib(lib)
    base = {"artist": "X", "title": "Y", "cover": "none"}
    HIDDEN = "Ce fichier est caché (nom en « . » ou attribut caché) : Wavhunt ne s'en sert pas"
    cases = [
        ("lier un fichier hors du dossier de sons (dans l'Inbox)", {**base, "path": str(dl), "mode": "link"},
         "Fichier invalide (il doit être dans ton dossier de sons)"),
        ("lier un fichier hors de tout dossier permis", {**base, "path": str(outside), "mode": "link"},
         "Fichier invalide (il doit être dans ton dossier de sons)"),
        ("importer un fichier hors des dossiers surveillés", {**base, "path": str(libre), "mode": "import"},
         "Fichier invalide (il doit être dans un dossier surveillé (Inbox))"),
        ("un fichier déjà lié à un son (aperçu vieilli)", {**base, "path": str(yque), "mode": "link"},
         "Ce fichier est déjà lié à « Abelardo - Y Que Fue » : rafraîchis la liste"),
        ("le même fichier écrit autrement (casse, chemin relatif)",
         {**base, "path": str(SONS / ".." / "SONS" / "YQUE.WAV"), "mode": "link"},
         "Ce fichier est déjà lié à « Abelardo - Y Que Fue » : rafraîchis la liste"),
        ("un lien dur vers un fichier lié", {**base, "path": str(lien_dur), "mode": "link"},
         "Ce fichier est le même qu'un fichier déjà lié à « Kami - Luz del Alba » (lien dur)"),
        ("un fichier ignoré", {**base, "path": str(ignore), "mode": "link"},
         "Ce fichier est dans « Fichiers ignorés » : remets-le dans la liste d'abord"),
        ("un membre de zip déjà importé (aperçu vieilli)", {**base, "path": str(INBOX / "pack.zip"),
                                                             "member": "pack/Abelardo - Otra.wav", "mode": "import"},
         "Ce fichier a déjà été importé dans ton dossier de sons : rafraîchis la liste"),
        ("un fichier disparu entre l'aperçu et l'action", {**base, "path": str(SONS / "parti.wav"), "mode": "link"},
         "Fichier introuvable"),
        ("un fichier caché (nom en « . »)", {**base, "path": str(point), "mode": "link"}, HIDDEN),
        *([("un fichier caché (attribut Windows)", {**base, "path": str(cache), "mode": "link"}, HIDDEN)]
          if os.name == "nt" else []),
        ("sans titre", {**base, "title": "  ", "path": str(libre), "mode": "link"},
         "Il faut l'artiste et le titre du son"),
        ("sans artiste (le fichier importé et sa cover s'appelleraient « - Titre »)",
         {**base, "artist": "", "path": str(libre), "mode": "link"}, "Il faut l'artiste et le titre du son"),
        ("année qui n'est pas AAAA", {**base, "year": "21", "path": str(libre), "mode": "link"},
         "Année : 4 chiffres, par exemple 2021"),
        ("lien d'origine qui n'est pas une page web", {**base, "source_url": "javascript:alert(1)", "path": str(libre),
                                                       "mode": "link"},
         "Lien d'origine : colle l'adresse complète de la page (https://…)"),
        ("cover « du fichier » sur un fichier sans cover", {**base, "cover": "file", "path": str(libre), "mode": "link"},
         "Ce fichier n'a pas de cover intégrée lisible : choisis une image ou aucune cover"),
        ("une « image » qui n'en est pas une", {**base, "cover": "image", "image": str(libre), "path": str(libre),
                                                "mode": "link"},
         "Image illisible : choisis un fichier JPEG, PNG ou WebP (10 Mo au plus)"),
    ]
    before, content, covers_before = lib_bytes(), lib_content(), sorted(x.name for x in COVERS.iterdir())
    for name, body, msg in cases:
        check(f"refus : {name}", refused(hors_sc.api_create, body), msg)
    for name, body, msg in cases:  # le pré-remplissage dit déjà ce qui empêchera la création (fichier pris, caché…)
        if body.get("path") and any(w in name for w in ("déjà", "même fichier", "lien dur", "ignoré", "caché")):
            check(f"pré-remplissage refusé d'emblée : {name}", refused(hors_sc.api_prefill, body), msg)
    check("après les refus : library.json et le dossier des covers n'ont pas bougé",
          (lib_bytes() == before, sorted(x.name for x in COVERS.iterdir()), libre.is_file(), dl.is_file()),
          (True, covers_before, True, True))

    # l'import échoue après la création du son : retour arrière (son retiré, cover copiée effacée)
    msg = refused(hors_sc.api_create, {**base, "cover": "image", "image": str(image), "path": str(INBOX / "pack.zip"),
                                       "member": "pack/absent.wav", "mode": "import"})
    check("l'import échoue (membre absent du zip) : refus, le son créé est retiré et sa cover effacée",
          (msg, lib_content() == content, sorted(x.name for x in COVERS.iterdir())),
          ("Fichier introuvable dans le zip", True, covers_before))
    core.write_json(core.CONFIG_PATH, {**cfg, "tracks_dir": str(TMP / "débranché")})
    msg = refused(hors_sc.api_create, {**base, "path": str(dl), "mode": "import"})
    core.write_json(core.CONFIG_PATH, cfg)
    check("dossier de sons introuvable : import refusé, rien créé, le fichier reste dans l'Inbox",
          (msg, lib_content() == content, dl.is_file()),
          (f"Dossier de sons introuvable : {TMP / 'débranché'}", True, True))

    if os.name == "nt":  # un autre programme garde le fichier ouvert : Windows refuse de le déplacer
        verrou = audio(INBOX / "Verrou - Ouvert.wav", 3)
        with open(verrou, "rb"):
            msg = refused(hors_sc.api_create, {"artist": "Verrou", "title": "Ouvert", "cover": "image",
                                               "image": str(image), "path": str(verrou), "mode": "import"})
        check("fichier ouvert ailleurs : import refusé clairement, rien de créé ni copié à moitié, le fichier reste",
              ((msg or "").startswith("Déplacement impossible de Verrou - Ouvert.wav"), lib_content() == content,
               sorted(x.name for x in COVERS.iterdir()), verrou.is_file(), (SONS / "Verrou - Ouvert.wav").exists()),
              (True, True, covers_before, True, False))
    else:
        print("(fichier verrouillé : seulement sous Windows)")
    not_dir = TMP / "covers-fichier"
    not_dir.write_bytes(b"pas un dossier")
    for covers, want in ((not_dir, "Copie de la cover impossible dans le dossier des covers"),
                         (TMP / "débranché" / "covers",
                          f"Dossier des covers introuvable : {TMP / 'débranché' / 'covers'}")):
        core.write_json(core.CONFIG_PATH, {**cfg, "covers_dir": str(covers)})
        msg = refused(hors_sc.api_create, {**base, "cover": "image", "image": str(image), "path": str(dl),
                                           "mode": "import"})
        core.write_json(core.CONFIG_PATH, cfg)
        check(f"dossier des covers {'impossible à écrire' if covers == not_dir else 'introuvable'} : refus, rien créé, "
              "le fichier reste dans l'Inbox", ((msg or "").startswith(want), lib_content() == content, dl.is_file()),
              (True, True, True))

    before = lib_bytes()
    core.SYNC_STATE["running"] = True
    try:
        check("refus pendant une synchro", refused(hors_sc.api_create, {**base, "path": str(libre), "mode": "link"}),
              "Synchro en cours, réessaie dans un instant")
    finally:
        core.SYNC_STATE["running"] = False
    check("pendant une synchro : rien écrit", lib_bytes() == before, True)

    # ── synchro (faux SoundCloud, sans réseau) : le son hors SoundCloud reste intact et suit son fichier ────────────
    keys.analyze(yque)  # empreinte du son gardée dans keys.json : c'est elle qui retrouve un fichier renommé
    fiche_avant = {k: by_id(-1)[k] for k in ("hors_sc", "url", "source_url", "release_date", "artist", "title", "genre",
                                             "label", "cover_path", "first_seen", "playlists", "liked_at")}
    renamed = SONS / "yque renommé.wav"
    os.replace(yque, renamed)
    ext_mix = audio(SONS / "Abelardo - Y Que Fue (Extended Mix).wav", 6)  # une autre version arrive
    (COVERS / "Rêverie - Nuit Blanche.jpg").write_bytes(b"\xff\xd8\xff" + b"0" * 64)  # même nom que le son -2
    FakeSoundCloud.RAWS = [raw(500, "Zeta - Horizon", 5)]
    sync.SoundCloud = FakeSoundCloud
    sync.sync(download=False, covers=True)
    t = by_id(-1)
    check("après la synchro : la fiche du son hors SoundCloud est intacte (jamais reconstruite)",
          {k: t[k] for k in fiche_avant}, fiche_avant)
    check("après la synchro : ni « retiré », ni « indisponible sur SoundCloud »",
          (t.get("removed"), t.get("sc_unavailable")), (False, False))
    check("après la synchro : il suit son fichier renommé", t["local_path"], str(renamed))
    check("rapprochement sans durée SoundCloud : l'autre version qui arrive lui est rattachée",
          t["alt_paths"], [str(ext_mix)])
    check("la synchro ne donne pas d'image du dossier des covers à un son hors SoundCloud sans cover",
          by_id(-2)["cover_path"], None)
    view = {x["id"]: x for x in api.api_library()["tracks"]}
    check("l'API donne la page de chaque son : lien d'origine, rien, ou la page SoundCloud",
          [view[i].get("page_url") for i in (-1, -2, 500)], [BANDCAMP, None, "https://soundcloud.com/x/500"])
    check("tous les sons hors SoundCloud restent « En local » et dans ta liste ; le son SoundCloud est ajouté",
          sorted((i, view[i]["status"], view[i]["triage"]) for i in (-4, -3, -2, -1, 500)),
          [(-4, "local", False), (-3, "local", False), (-2, "local", False), (-1, "local", False),
           (500, "none", False)])
    check("le résumé de la synchro les compte (en local / total), aucun « retiré »",
          {k: core.load_lib()["last_sync"][k] for k in ("local", "total", "removed_ids")},
          {"local": 4, "total": 5, "removed_ids": []})

    # ── rekordbox.xml : mêmes attributs qu'un son SoundCloud, lien d'origine en commentaire ────────────────────────
    sc_file = audio(SONS / "Zeta - Horizon.wav", 5)
    api.api_link({"id": 500, "path": str(sc_file)})
    root = ET.parse(rekordbox.export_now()).getroot()
    rows = {up.unquote(Path(r.get("Location")).name): r for r in root.iter("TRACK") if r.get("Location")}
    r = rows[renamed.name]
    check("rekordbox.xml : le son hors SoundCloud, avec sa fiche et son lien d'origine en commentaire",
          {k: r.get(k) for k in ("Name", "Artist", "Genre", "Label", "Year", "Comments")},
          {"Name": "Y Que Fue", "Artist": "Abelardo", "Genre": "Hardstyle", "Label": "Sin Fronteras", "Year": "2021",
           "Comments": BANDCAMP})
    check("rekordbox.xml : ses autres versions aussi ; un son hors SoundCloud sans lien d'origine : commentaire vide",
          (rows[ext_mix.name].get("Name"), rows[ext_mix.name].get("Comments"), rows["info.wav"].get("Comments")),
          ("Y Que Fue (Extended Mix)", BANDCAMP, ""))
    check("rekordbox.xml : un son SoundCloud garde son lien SoundCloud", rows[sc_file.name].get("Comments"),
          "https://soundcloud.com/x/500")
    check("rekordbox.xml : mêmes attributs, dans le même ordre, qu'un son SoundCloud",
          list(r.attrib), list(rows[sc_file.name].attrib))
    key = {r.get("TrackID"): name for name, r in rows.items()}
    nodes = {n.get("Name"): sorted(key[x.get("Key")] for x in n.iter("TRACK")) for n in root.iter("NODE")
             if n.get("Type") == "1"}
    check("rekordbox.xml : une playlist « hors SoundCloud » (comme « hors playlists »), le son SoundCloud dans la sienne",
          nodes, {"Hardstyle": [sc_file.name], "hors SoundCloud": sorted(
              [renamed.name, ext_mix.name, "info.wav", "Kami - Luz del Alba.wav", "Abelardo - Otra.wav"])})

    # ── ses fichiers sont protégés : Fichiers non liés, nettoyage, Doublons ───────────────────────────────────────
    HORS_SC_FILES = {renamed.name, ext_mix.name, "info.wav", "Kami - Luz del Alba.wav", "Abelardo - Otra.wav"}
    orphans = {f["name"] for f in api.api_library()["orphans"]}
    check("Fichiers non liés : aucun fichier d'un son hors SoundCloud", orphans & HORS_SC_FILES, set())
    clean = api.api_clean_orphans({})
    check("nettoyage (aperçu) : seul le fichier libre est supprimable (pas le lien dur vers un son hors SoundCloud, "
          "pas le fichier ignoré)", ([f["name"] for f in clean["files"]], clean["ignored"]), (["Libre - Son.wav"], 1))
    copie = audio(SONS / "Abelardo - Otra (copie).wav", 3)  # même mix que le fichier de « Otra » (même durée)
    api.api_link({"id": -4, "path": str(copie), "alt": True})
    groups = api.api_dedupe_versions({})["groups"]
    check("Doublons : le son hors SoundCloud garde son fichier principal, seule la copie est proposée",
          [(g["track_id"], Path(g["keep"]["path"]).name, [Path(x["path"]).name for x in g["gone"]]) for g in groups],
          [(-4, "Abelardo - Otra.wav", [copie.name])])

    # ── tags des fichiers : le lien d'origine en commentaire ──────────────────────────────────────────────────────
    t = by_id(-1)
    tags.tag_track_files(t, cfg)
    comm = [str(c) for c in WAVE(str(renamed)).tags.getall("COMM")]
    check("tags du fichier : le commentaire porte le lien d'origine (pas de lien SoundCloud)", comm, [BANDCAMP])

    # ── 08 : modifier un son hors SoundCloud (fiche, cover, tags, copies AIFF, rekordbox.xml) ────────────────────
    cfg_tags = {**cfg, "write_tags": True, "aiff_enabled": True, "aiff_dir": str(TMP / "sons AIFF")}
    core.write_json(core.CONFIG_PATH, cfg_tags)
    COVER_A, COVER_B = png(40), png(110)
    zed_path = SONS / "Zed - Old.wav"
    tagged(zed_path, 3, COVER_A, artist="Zed", title="Old", genre="Techno", label="Label A", year="2020")
    zr = hors_sc.api_create({"artist": "Zed", "title": "Old", "genre": "Techno", "label": "Label A", "year": "2020",
                             "source_url": "https://zed.bandcamp.com/old", "cover": "file", "path": str(zed_path),
                             "mode": "link"})
    zid = zr["id"]
    z = by_id(zid)
    zed_alt = SONS / "Zed - Old (Extended Mix).wav"
    audio(zed_alt, 5)
    api.api_link({"id": zid, "path": str(zed_alt), "alt": True})
    z = by_id(zid)
    check("08 préparation : son hors SoundCloud avec cover copiée, autre version, tags et copies AIFF",
          (zid, Path(z["cover_path"]).name, sorted(Path(p).name for p in z["mirror"].values()),
           [tags.read_tags(zed_path)["title"], tags.read_tags(zed_alt)["title"]]),
          (-5, "Zed - Old.png", ["Zed - Old (Extended Mix).aiff", "Zed - Old.aiff"],
           ["Old", "Old (Extended Mix)"]))

    before = lib_bytes()
    b_zed, b_alt = digest(zed_path), digest(zed_alt)
    covers_before = sorted(x.name for x in COVERS.iterdir())
    new_img = AILLEURS / "zed-new.png"
    new_img.write_bytes(COVER_B)
    check("08 : la modification est refusée pour un son SoundCloud",
          refused(hors_sc.api_update, {"id": 500, "title": "Non"}),
          "Ce son vient de SoundCloud : sa fiche ne se modifie pas ici")
    for name, body, msg in [
        ("artiste vide", {"id": zid, "artist": "  "}, "Il faut l'artiste et le titre du son"),
        ("année invalide", {"id": zid, "year": "21"}, "Année : 4 chiffres, par exemple 2021"),
        ("lien d'origine invalide", {"id": zid, "source_url": "javascript:alert(1)"},
         "Lien d'origine : colle l'adresse complète de la page (https://…)"),
        ("choix de cover inconnu", {"id": zid, "cover": "mystère"}, "Cover : celle du fichier, une image ou aucune"),
        ("image qui n'en est pas une", {"id": zid, "cover": "image", "image": str(zed_path)},
         "Image illisible : choisis un fichier JPEG, PNG ou WebP (10 Mo au plus)"),
    ]:
        check(f"08 : modification refusée ({name})", refused(hors_sc.api_update, body), msg)
    check("08 : cover « du fichier » refusée sur un fichier sans cover intégrée",
          refused(hors_sc.api_update, {"id": -2, "cover": "file"}),
          "Ce fichier n'a pas de cover intégrée lisible : choisis une image ou aucune cover")
    check("08 : après les refus, rien n'est écrit (library.json, fichiers, covers)",
          (lib_bytes() == before, digest(zed_path) == b_zed, digest(zed_alt) == b_alt,
           sorted(x.name for x in COVERS.iterdir()) == covers_before),
          (True, True, True, True))

    core.SYNC_STATE["running"] = True
    try:
        check("08 : modification refusée pendant une synchro",
              refused(hors_sc.api_update, {"id": zid, "title": "Bloqué"}),
              "Synchro en cours, réessaie dans un instant")
    finally:
        core.SYNC_STATE["running"] = False
    check("08 : pendant la synchro, rien n'est écrit", (lib_bytes() == before, digest(zed_path) == b_zed), (True, True))

    core.write_json(core.CONFIG_PATH, {**cfg_tags, "covers_dir": str(TMP / "débranché" / "covers")})
    msg = refused(hors_sc.api_update, {"id": zid, "cover": "image", "image": str(new_img)})
    core.write_json(core.CONFIG_PATH, cfg_tags)
    check("08 : dossier des covers introuvable : modification refusée, rien d'écrit",
          ((msg or "").startswith(f"Dossier des covers introuvable : {TMP / 'débranché' / 'covers'}"),
           lib_bytes() == before, digest(zed_path) == b_zed), (True, True, True))

    core.LOG.clear()
    r = hors_sc.api_update({"id": zid, "artist": "Zed & Co", "title": "New", "genre": "Hardstyle",
                            "label": "Label B", "year": "2022", "source_url": "https://zed.bandcamp.com/new"})
    z = by_id(zid)
    check("08 : modification de la fiche : nom, artiste, titre, genre, label, année et lien d'origine",
          {k: z.get(k) for k in ("artist", "title", "name", "genre", "label", "release_date", "source_url")},
          {"artist": "Zed & Co", "title": "New", "name": "Zed & Co - New", "genre": "Hardstyle", "label": "Label B",
           "release_date": "2022", "source_url": "https://zed.bandcamp.com/new"})
    check("08 : noms affichés des versions mis à jour (principale et autre version)",
          [v["name"] for v in r["track"]["versions"]], ["New", "New (Extended Mix)"])
    check("08 : la modification est notée dans le Journal",
          sum("Son hors SoundCloud modifié : Zed & Co - New" in line and "titre : « Old » → « New »" in line
              for line in core.LOG), 1)
    check("08 : tag titre, artiste et album des fichiers mis à jour (avec « taguer les fichiers »)",
          [(tags.read_tags(zed_path)["title"], tags.read_tags(zed_path)["artist"], tag_text(zed_path, "TALB")),
           (tags.read_tags(zed_alt)["title"], tags.read_tags(zed_alt)["artist"], tag_text(zed_alt, "TALB"))],
          [("New", "Zed & Co", "New"), ("New (Extended Mix)", "Zed & Co", "New (Extended Mix)")])
    z = by_id(zid)
    check("08 : tags titre et artiste des copies AIFF mis à jour",
          [(tags.read_tags(z["mirror"][str(zed_path)])["title"], tags.read_tags(z["mirror"][str(zed_path)])["artist"]),
           tags.read_tags(z["mirror"][str(zed_alt)])["title"], Path(z["mirror"][str(zed_path)]).name],
          [("New", "Zed & Co"), "New (Extended Mix)", "Zed - Old.aiff"])
    root = ET.parse(rekordbox.export_now()).getroot()
    rows = {up.unquote(Path(r.get("Location")).name): r for r in root.iter("TRACK") if r.get("Location")}
    check("08 : rekordbox.xml suit le nouveau titre, l'artiste et le lien d'origine",
          {k: rows["Zed - Old.aiff"].get(k) for k in ("Name", "Artist", "Genre", "Label", "Year", "Comments")},
          {"Name": "New", "Artist": "Zed & Co", "Genre": "Hardstyle", "Label": "Label B", "Year": "2022",
           "Comments": "https://zed.bandcamp.com/new"})
    check("08 : dans rekordbox.xml, l'autre version porte le nouveau nom",
          rows["Zed - Old (Extended Mix).aiff"].get("Name"), "New (Extended Mix)")

    old_cover = Path(z["cover_path"])
    core.LOG.clear()
    r = hors_sc.api_update({"id": zid, "cover": "image", "image": str(new_img)})
    z = by_id(zid)
    new_cover = Path(z["cover_path"])
    check("08 : cover changée par une image du disque : copiée dans les covers, l'ancienne copie reste",
          (new_cover.parent == COVERS, new_cover.name, new_cover.read_bytes() == COVER_B, old_cover.is_file(),
           old_cover.read_bytes() == COVER_A, new_img.read_bytes() == COVER_B),
          (True, f"{core.make_basename(z, cfg_tags)}.png", True, True, True, True))
    check("08 : changement de cover noté dans le Journal",
          sum("Son hors SoundCloud modifié : Zed & Co - New" in line and "cover :" in line for line in core.LOG), 1)
    hors_sc.api_update({"id": zid, "cover": "none"})
    z = by_id(zid)
    check("08 : cover retirée : plus de cover dans la fiche, la copie précédente reste sur le disque",
          (z["cover_path"], new_cover.is_file(), new_cover.read_bytes() == COVER_B), (None, True, True))
    hors_sc.api_update({"id": zid, "cover": "file"})
    z = by_id(zid)
    from_file = Path(z["cover_path"])
    check("08 : cover reprise du fichier : nouvelle copie, les anciennes restent",
          (from_file.parent == COVERS, from_file != new_cover, from_file.read_bytes() == COVER_A,
           new_cover.is_file(), old_cover.is_file()),
          (True, True, True, True, True))
    before_keep = lib_bytes()
    r = hors_sc.api_update({"id": zid, "cover": "keep"})
    check("08 : cover « Garder » : rien ne change",
          (r.get("ok"), by_id(zid)["cover_path"], lib_bytes() == before_keep),
          (True, str(from_file), True))
    core.LOG.clear()
    r = hors_sc.api_update({"id": zid, "genre": "Techno"})
    check("08 : modification d'un autre champ sans cover garde la cover actuelle",
          (by_id(zid)["genre"], by_id(zid)["cover_path"], [x.name for x in COVERS.iterdir()].count(from_file.name)),
          ("Techno", str(from_file), 1))

    # ── 08 : retirer de ma liste un son hors SoundCloud (aperçu, recalcul, aucun fichier supprimé) ──────────────────
    api.api_track({"id": zid, "notes": "note perdue"})
    api.api_grid({"id": zid, "bpm": 137, "inizio": 0.1, "battito": 2})
    api.api_track({"id": zid, "key": "7A"})
    api.api_version_mix({"id": zid, "path": str(zed_alt), "mix": "Club Mix"})
    api.api_grid({"id": zid, "path": str(zed_alt), "bpm": 142, "inizio": 0.2, "battito": 3})
    api.api_track({"id": zid, "path": str(zed_alt), "key": "8B"})
    lib = core.load_lib()
    next(x for x in lib["tracks"] if x["id"] == -2)["twin_ok"] = [zid, -4]
    core.save_lib(lib)
    keys.analyze(zed_path)
    keys.flush()
    z = by_id(zid)
    cover_now = Path(z["cover_path"])
    copies_now = [Path(p) for p in z["mirror"].values()]
    files_before = {str(p): digest(p) for p in (zed_path, zed_alt)}
    cover_bytes = cover_now.read_bytes()
    copies_before = {p: digest(p) for p in copies_now}
    before = lib_bytes()
    core.LOG.clear()
    preview = hors_sc.api_remove({"id": zid})
    l = preview.get("lost") or {}
    check("08 : aperçu du retrait : ce qui est perdu (fiche saisie, notes et réglages de version)",
          (preview.get("preview"), preview.get("name"),
           {k: l.get(k) for k in ("artist", "title", "genre", "label", "year", "source_url", "notes", "key")},
           ((l.get("grid") or {}).get("bpm"), (l.get("grid") or {}).get("inizio"), (l.get("grid") or {}).get("battito")),
           [(Path(v["path"]).name.lower(), v["name"], v["mix"], (v["grid"] or {}).get("bpm"), v["key"])
            for v in l.get("versions") or []]),
          (True, "Zed & Co - New",
           {"artist": "Zed & Co", "title": "New", "genre": "Techno", "label": "Label B", "year": "2022",
            "source_url": "https://zed.bandcamp.com/new", "notes": "note perdue", "key": "7A"},
           (137.0, 0.1, 2),
           [("zed - old (extended mix).wav", "New (Club Mix)", "Club Mix", 142.0, "8B")]))
    rem = preview["remain"]
    check("08 : aperçu du retrait : ce qui reste (fichiers, cover copiée, copies AIFF)",
          ([(f["name"], f["exists"]) for f in rem["files"]], (rem["cover"]["name"], rem["cover"]["exists"]),
           sorted((c["name"], c["exists"]) for c in rem["copies"])),
          ([("Zed - Old.wav", True), ("Zed - Old (Extended Mix).wav", True)], ("Zed & Co - New (2).png", True),
           [("Zed - Old (Extended Mix).aiff", True), ("Zed - Old.aiff", True)]))
    check("08 : aperçu du retrait : fichiers, cover et copies restants donnent leur taille réelle",
          (all(f["size"] == Path(f["path"]).stat().st_size and f["size"] > 0 for f in rem["files"]),
           rem["cover"]["size"] == cover_now.stat().st_size,
           all(c["size"] == Path(c["path"]).stat().st_size and c["size"] > 0 for c in rem["copies"])),
          (True, True, True))
    check("08 : l'aperçu du retrait n'écrit rien (library.json, fichiers, cover, copies, Journal)",
          (lib_bytes() == before, digest(zed_path) == files_before[str(zed_path)],
           digest(zed_alt) == files_before[str(zed_alt)], cover_now.is_file(), all(p.is_file() for p in copies_now),
           core.LOG == []),
          (True, True, True, True, True, True))
    check("08 : retrait refusé pour un son SoundCloud (aperçu et action)",
          (refused(hors_sc.api_remove, {"id": 500}), refused(hors_sc.api_remove, {"id": 500, "preview": False})),
          ("Ce son n'est pas un son hors SoundCloud", "Ce son n'est pas un son hors SoundCloud"))
    core.SYNC_STATE["running"] = True
    try:
        check("08 : aperçu du retrait permis pendant une synchro",
              hors_sc.api_remove({"id": zid}).get("preview"), True)
        check("08 : retrait réel refusé pendant une synchro",
              refused(hors_sc.api_remove, {"id": zid, "preview": False}),
              "Synchro en cours, réessaie dans un instant")
    finally:
        core.SYNC_STATE["running"] = False
    check("08 : pendant la synchro, aperçu et refus n'écrivent rien", lib_bytes() == before, True)

    core.LOG.clear()
    done = hors_sc.api_remove({"id": zid, "preview": False})
    check("08 : retrait réel : le son quitte library.json, les autres sons restent",
          (done.get("ok"), done.get("preview"), [x["id"] for x in core.load_lib()["tracks"] if x["id"] == zid]),
          (True, False, []))
    check("08 : retrait : le twin_ok d'un autre son ne cite plus le son retiré (le reste est gardé)",
          by_id(-2)["twin_ok"], [-4])
    check("08 : retrait : fichiers, cover copiée et copies AIFF restent sur le disque, inchangés",
          (zed_path.is_file() and digest(zed_path) == files_before[str(zed_path)],
           zed_alt.is_file() and digest(zed_alt) == files_before[str(zed_alt)],
           cover_now.is_file() and cover_now.read_bytes() == cover_bytes,
           all(p.is_file() and digest(p) == copies_before[p] for p in copies_now)),
          (True, True, True, True))
    orphans_after = {f["name"] for f in api.api_library()["orphans"]}
    check("08 : après le retrait, les fichiers repassent dans Fichiers non liés",
          [zed_path.name in orphans_after, zed_alt.name in orphans_after], [True, True])
    check("08 : le cache d'analyse du fichier (keys.json) reste : le fichier est toujours là",
          core.norm_path(zed_path) in json.loads(keys.KEYS_PATH.read_text(encoding="utf-8")), True)
    root = ET.parse(rekordbox.export_now()).getroot()
    locs = [up.unquote(Path(r.get("Location")).name) for r in root.iter("TRACK") if r.get("Location")]
    check("08 : après le retrait, ses fichiers ne sont plus dans rekordbox.xml",
          [n for n in locs if n.startswith("Zed - Old")], [])
    check("08 : le retrait est noté dans le Journal (fiche perdue, fichiers et cover conservés)",
          sum("Retiré de ta liste" in line and "Zed & Co - New" in line and "cover conservée" in line
              for line in core.LOG), 1)
    lib = core.load_lib()
    next(x for x in lib["tracks"] if x["id"] == -2)["twin_ok"] = []
    core.save_lib(lib)
    core.write_json(core.CONFIG_PATH, cfg)

    # ── routes de l'API, par un vrai serveur local sur un port libre (jamais 8765) ─────────────────────────────────
    httpd = server.Server(("127.0.0.1", 0), server.Handler)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()

    def post(route: str, body: dict) -> tuple[int, dict]:
        req = urllib.request.Request(f"http://127.0.0.1:{httpd.server_address[1]}{route}",
                                     json.dumps(body).encode(), {"X-HQ": "1", "Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=20) as r:
                return r.status, json.loads(r.read())
        except urllib.error.HTTPError as e:  # erreur de l'API (JSON), ou route inconnue (page d'erreur)
            data = e.read()
            return e.code, json.loads(data) if e.headers.get_content_type() == "application/json" else {}

    try:
        code, p = post("/api/hors-sc-prefill", {"path": str(libre)})
        check("POST /api/hors-sc-prefill : la fiche pré-remplie", (code, p["artist"], p["title"], p["can_pick"]),
              (200, "Libre", "Son", False))
        code, r = post("/api/hors-sc", {"artist": "Libre", "title": "Son", "cover": "none", "path": str(libre),
                                        "mode": "link"})
        check("POST /api/hors-sc : le son est créé (id -5) et lié sur place",
              (code, r.get("id"), by_id(-5)["local_path"]), (200, -5, str(libre)))
        code, r = post("/api/hors-sc", {"artist": "Libre", "title": "Son", "path": str(libre), "mode": "link"})
        check("POST /api/hors-sc : un refus revient en erreur 400 avec son message",
              (code, r), (400, {"error": "Ce fichier est déjà lié à « Libre - Son » : rafraîchis la liste"}))
        code, r = post("/api/pick-image", {})
        check("POST /api/pick-image : hors de la fenêtre de l'app, refus clair (coller le chemin)",
              (code, r), (400, {"error": "Le sélecteur d'image n'existe que dans l'application : colle le chemin à "
                                         "la main."}))
        code, r = post("/api/hors-sc-update", {"id": -5, "genre": "Dubstep"})
        check("POST /api/hors-sc-update : la fiche est modifiée",
              (code, r.get("ok"), r.get("track", {}).get("genre"), by_id(-5)["genre"]),
              (200, True, "Dubstep", "Dubstep"))
        code, r = post("/api/hors-sc-update", {"id": 500, "title": "Non"})
        check("POST /api/hors-sc-update : refus pour un son SoundCloud",
              (code, r), (400, {"error": "Ce son vient de SoundCloud : sa fiche ne se modifie pas ici"}))
        avant = lib_bytes()
        code, pv = post("/api/hors-sc-remove", {"id": -5})
        check("POST /api/hors-sc-remove : aperçu par défaut, library.json inchangé",
              (code, pv.get("preview"), pv.get("name"), lib_bytes() == avant), (200, True, "Libre - Son", True))
        http_son = audio(SONS / "Http - Retrait.wav", 3)
        code, cr = post("/api/hors-sc", {"artist": "Http", "title": "Retrait", "cover": "none",
                                         "path": str(http_son), "mode": "link"})
        hid = cr.get("id")
        code, rv = post("/api/hors-sc-remove", {"id": hid, "preview": False})
        check("POST /api/hors-sc-remove : l'action réelle retire le son, le fichier reste sur le disque",
              (code, rv.get("ok"), rv.get("preview"), [x["id"] for x in core.load_lib()["tracks"] if x["id"] == hid],
               http_son.is_file()),
              (200, True, False, [], True))
    finally:
        httpd.shutdown()
        httpd.server_close()

    # ── 08 bis : modifier un son dont la principale a été prise par un autre son (versions restantes) ───────────────
    core.write_json(core.CONFIG_PATH, cfg_tags)
    nb_main = audio(SONS / "Nova - Base.wav", 3)
    nb_alt = audio(SONS / "Nova - Base (Extended Mix).wav", 5)
    nbid = hors_sc.api_create({"artist": "Nova", "title": "Base", "cover": "none", "path": str(nb_main),
                               "mode": "link"})["id"]
    api.api_link({"id": nbid, "path": str(nb_alt), "alt": True})
    taker_file = audio(SONS / "Taker - Fichier.wav", 3)
    tid_take = hors_sc.api_create({"artist": "Taker", "title": "Fichier", "cover": "none",
                                   "path": str(taker_file), "mode": "link"})["id"]
    api.api_link({"id": tid_take, "path": str(nb_main)})  # l'autre son prend la principale de Nova
    before_nb = by_id(nbid)
    nb_copy = (before_nb.get("mirror") or {}).get(str(nb_alt))
    check("08 bis préparation : Nova n'a plus de principale, son autre version et sa copie AIFF restent",
          (before_nb.get("local_path"), before_nb.get("alt_paths"), bool(nb_copy) and Path(nb_copy).is_file()),
          (None, [str(nb_alt)], True))
    r = hors_sc.api_update({"id": nbid, "artist": "Nova Deux", "title": "Base Deux"})
    nb = by_id(nbid)
    check("08 bis : sans principale, un changement de titre/artiste met à jour le nom de l'autre version",
          (r.get("ok"), [v["name"] for v in r["track"]["versions"]], nb.get("local_path")),
          (True, ["Base Deux (Extended Mix)"], None))
    check("08 bis : sans principale, les tags du fichier restant et de sa copie AIFF sont mis à jour",
          [(tags.read_tags(nb_alt)["title"], tags.read_tags(nb_alt)["artist"]),
           (tags.read_tags(nb_copy)["title"], tags.read_tags(nb_copy)["artist"])],
          [("Base Deux (Extended Mix)", "Nova Deux"), ("Base Deux (Extended Mix)", "Nova Deux")])
    core.write_json(core.CONFIG_PATH, cfg)

    # ── Doublons « même morceau, deux sons » : un son SoundCloud et un son hors SoundCloud ─────────────────────────
    lib = core.load_lib()
    next(t for t in lib["tracks"] if t["id"] == 500)["match"]["method"] = "auto"  # associé par la synchro
    core.save_lib(lib)
    zeta = audio(SONS / "zeta bandcamp.wav", 5)  # même durée que le fichier du son SoundCloud
    zid = hors_sc.api_create({"artist": "Zeta", "title": "Horizon", "cover": "none", "path": str(zeta),
                              "mode": "link"})["id"]
    tw = api.api_dedupe_versions({})["twins"]
    check("Doublons : la paire dit lequel des deux sons est hors SoundCloud",
          [sorted((x[k]["track_id"], x[k]["hors_sc"]) for k in ("a", "b")) for x in tw], [[(zid, True), (500, False)]])

    # ── 09 : son hors SoundCloud sans fichier (statut du lien, Inbox, synchro) ──────────────────────────────────
    BUY_URL = "https://shop.bandcamp.com/track/boutique"
    GATE_URL = "https://hypeddit.com/acheter/free"
    cache = core.read_json(core.LINKS_PATH, {})
    cache[GATE_URL] = {"ts": time.time(), "v": links.LINK_VERSION, "kind": "gate", "alive": True,
                       "services": [{"name": "Hypeddit", "url": GATE_URL, "kind": "gate"}]}
    core.write_json(core.LINKS_PATH, cache)

    class NoNetwork:
        """Session de secours : note tout appel réseau (le cache doit suffire pour ce banc)."""
        calls = []

        def __init__(self):
            self.headers = {}

        def get(self, url, **kwargs):
            NoNetwork.calls.append(url)
            raise RuntimeError("appel réseau inattendu")

    old_session = hors_sc.requests.Session
    hors_sc.requests.Session = NoNetwork
    try:
        check("09 : un son sans fichier ne peut pas prendre la cover « du fichier »",
              refused(hors_sc.api_create, {"artist": "Cover", "title": "Fichier", "cover": "file"}),
              "Ce son n'a pas encore de fichier : choisis une image ou aucune cover")
        core.LOG.clear()
        bid = hors_sc.api_create({"artist": "Acheter", "title": "Boutique", "source_url": BUY_URL, "cover": "image",
                                  "image": str(image)})["id"]
        b = by_id(bid)
        check("09 : création sans fichier avec un lien de boutique : À acheter, aucun fichier",
              {k: b.get(k) for k in ("hors_sc", "local_path", "source_url", "acquire", "acquire_url", "link_alive",
                                     "duration")},
              {"hors_sc": True, "local_path": None, "source_url": BUY_URL, "acquire": "buy", "acquire_url": BUY_URL,
               "link_alive": None, "duration": None})
        check("09 : la cover choisie sans fichier est copiée dans le dossier des covers",
              (Path(b["cover_path"]).parent == COVERS, Path(b["cover_path"]).name,
               Path(b["cover_path"]).read_bytes() == image.read_bytes()),
              (True, "Acheter - Boutique.png", True))
        check("09 : la création sans fichier est notée dans le Journal",
              sum("Son hors SoundCloud créé : Acheter - Boutique" in line and "sans fichier" in line for line in core.LOG),
              1)
        view = {x["id"]: x for x in api.api_library()["tracks"]}
        check("09 : il apparaît dans ta liste avec le statut À acheter (pas un like à trier)",
              (view[bid]["status"], view[bid]["triage"], view[bid]["removed"]), ("buy", False, False))

        gid = hors_sc.api_create({"artist": "Gate", "title": "Libre", "source_url": GATE_URL, "cover": "none"})["id"]
        g = by_id(gid)
        check("09 : un lien de gate déjà dans le cache donne Free DL, sans réseau",
              (g["acquire"], g["acquire_url"], g["link_alive"], [(s["name"], s["kind"]) for s in g["stores"]],
               NoNetwork.calls),
              ("free_gate", GATE_URL, True, [("Hypeddit", "gate")], []))

        nid = hors_sc.api_create({"artist": "Sans", "title": "Souhait", "cover": "none"})["id"]
        n = by_id(nid)
        check("09 : sans lien d'origine : Aucun DL, ni store ni gate",
              (n["acquire"], n["acquire_url"], n["acquire_note"], n["stores"], n["link_alive"]),
              ("none", None, None, [], None))

        hors_sc.api_update({"id": nid, "source_url": BUY_URL})
        n = by_id(nid)
        check("09 : changer le lien recalcule le statut (boutique : À acheter)",
              (n["acquire"], n["acquire_url"], [(s["name"], s["kind"]) for s in n["stores"]]),
              ("buy", BUY_URL, [("Bandcamp", "store")]))
        hors_sc.api_update({"id": nid, "source_url": GATE_URL})
        n = by_id(nid)
        check("09 : changer le lien recalcule le statut (gate : Free DL)",
              (n["acquire"], n["acquire_url"], n["link_alive"]), ("free_gate", GATE_URL, True))
        hors_sc.api_update({"id": nid, "source_url": ""})
        n = by_id(nid)
        check("09 : retirer le lien remet Aucun DL et efface le store",
              (n["acquire"], n["acquire_url"], n["acquire_note"], n["stores"], n["link_alive"]),
              ("none", None, None, [], None))
        check("09 : les créations et changements de lien n'ont fait aucun appel réseau", NoNetwork.calls, [])
        links_before = core.LINKS_PATH.read_bytes()
        GATE_FICHIER = "https://hypeddit.com/fichier/jamais"
        fichier_lie = audio(SONS / "Fichier - Lien.wav", 3)
        fid_file = hors_sc.api_create({"artist": "Fichier", "title": "Lien", "source_url": GATE_FICHIER,
                                       "cover": "none", "path": str(fichier_lie), "mode": "link"})["id"]
        ff = by_id(fid_file)
        check("09 : créer un son depuis un fichier avec un lien de gate ne visite pas le réseau et n'écrit pas links.json",
              (ff.get("local_path"), ff.get("source_url"), ff.get("acquire"), ff.get("link_alive"),
               GATE_FICHIER in core.read_json(core.LINKS_PATH, {}), core.LINKS_PATH.read_bytes() == links_before,
               NoNetwork.calls),
              (str(fichier_lie), GATE_FICHIER, "none", None, False, True, []))
        hors_sc.api_update({"id": fid_file, "source_url": "https://hypeddit.com/fichier/autre"})
        ff = by_id(fid_file)
        check("09 : modifier le lien d'un son avec fichier ne visite pas le réseau et n'écrit pas links.json",
              (ff.get("source_url"), ff.get("acquire"), ff.get("link_alive"),
               "https://hypeddit.com/fichier/autre" in core.read_json(core.LINKS_PATH, {}),
               core.LINKS_PATH.read_bytes() == links_before, NoNetwork.calls),
              ("https://hypeddit.com/fichier/autre", "none", None, False, True, []))
    finally:
        hors_sc.requests.Session = old_session

    inbox_file = audio(INBOX / "Boite - Recue.wav", 4)
    iid = hors_sc.api_create({"artist": "Boite", "title": "Recue", "cover": "none"})["id"]
    items = inbox.api_inbox()["files"]
    found = next((f for f in items if f["path"] == str(inbox_file)), None)
    check("09 : l'Inbox propose un fichier qui ressemble à un son hors SoundCloud sans fichier",
          (found is not None, [s["id"] for s in (found or {}).get("suggestions", [])][:1]), (True, [iid]))
    res = api.api_import({"id": iid, "path": str(inbox_file)})
    imported = by_id(iid)
    check("09 : l'import depuis l'Inbox se passe comme pour un son SoundCloud",
          (res["dest"], imported["local_path"], imported["status"], imported["match"]["method"],
           Path(imported["local_path"]).is_file(), inbox_file.exists()),
          (str(SONS / "Boite - Recue.wav"), str(SONS / "Boite - Recue.wav"), "local", "import", True, False))
    check("09 : après l'import, l'Inbox ne propose plus ce fichier",
          [f["path"] for f in inbox.api_inbox()["files"] if f["path"] == str(inbox_file)], [])

    sync_file = audio(SONS / "Sync - Attente.wav", 5)
    sid = hors_sc.api_create({"artist": "Sync", "title": "Attente", "cover": "none"})["id"]
    cache = core.read_json(core.LINKS_PATH, {})
    cache["price:" + BUY_URL] = {"ts": time.time(), "v": links.PRICE_VERSION, "price": None}
    core.write_json(core.LINKS_PATH, cache)
    summary = sync.sync(download=False, covers=False)
    synced = by_id(sid)
    check("09 : la synchro associe automatiquement un fichier du dossier de sons au son sans fichier",
          (synced["local_path"], synced["match"]["method"], synced["status"], synced["hors_sc"]),
          (str(sync_file), "auto", "local", True))
    view = {x["id"]: x for x in api.api_library()["tracks"]}
    check("09 : les autres sons sans fichier gardent leur statut et ne sont pas « retirés »",
          ((view[bid]["status"], view[gid]["status"], view[nid]["status"], view[bid]["removed"], view[gid]["removed"]),
           view[nid]["removed"]),
          (("buy", "free_gate", "none", False, False), False))
    check("09 : la synchro ne devine pas de cover pour un son hors SoundCloud sans fichier",
          (view[gid]["cover_path"], view[nid]["cover_path"]), (None, None))
    check("09 : le résumé de la synchro compte le son associé", summary["auto_matched"] >= 1, True)

    preview = hors_sc.api_remove({"id": nid})
    check("09 : retirer un son sans fichier : l'aperçu ne perd que la fiche, aucun fichier à conserver",
          (preview["preview"], preview["lost"]["artist"], preview["lost"]["title"], preview["remain"]["files"]),
          (True, "Sans", "Souhait", []))
    done = hors_sc.api_remove({"id": nid, "preview": False})
    check("09 : le retrait réel d'un son sans fichier ne supprime rien et le sort de la liste",
          (done["ok"], [x["id"] for x in core.load_lib()["tracks"] if x["id"] == nid]), (True, []))

    # ── 10 : lier un son hors SoundCloud à SoundCloud (absent, fusion, aperçu, synchro) ──────────────

    class FakeResp:
        def __init__(self, data, status=200):
            self._data, self.status_code = data, status

        def json(self):
            return self._data

        def raise_for_status(self):
            if self.status_code >= 400:
                raise RuntimeError(f"HTTP {self.status_code}")

    class FakePage:
        def __init__(self, url, status=200, text=""):
            self.url, self.status_code, self.text = url, status, text

    class LinkSession:
        """Session du faux SoundCloud : répond aux liens à inspecter (gates) sans réseau."""
        calls = []

        def __init__(self):
            self.headers = {}

        def get(self, url, timeout=20, allow_redirects=True, **kw):
            LinkSession.calls.append(url)
            return FakePage(url, 200, "<html>gate</html>")

    class FakeSC10:
        TRACKS, RESOLVE, CALLS = {}, {}, []

        def __init__(self, token=None):
            self.token, self.s = token, LinkSession()

        def playlist(self, url):
            return ({"id": 10, "title": "Hardstyle", "permalink": "hardstyle", "permalink_url": url},
                    list(FakeSoundCloud.RAWS))

        def likes(self, url):
            return []

        def download_url(self, tid):
            return None, "pas de téléchargement dans le banc"

        def get(self, path, **params):
            FakeSC10.CALLS.append((path, dict(params)))
            if path == "/tracks":
                ids = [int(x) for x in str(params.get("ids", "")).split(",") if x]
                return FakeResp([FakeSC10.TRACKS[i] for i in ids if i in FakeSC10.TRACKS])
            if path == "/resolve":
                v = FakeSC10.RESOLVE.get(params.get("url"))
                if v is None:
                    return FakeResp({}, 404)
                return FakeResp(v) if isinstance(v, dict) else FakeResp({}, v)
            raise AssertionError(f"appel réseau inattendu : {path} {params}")

    def sc_raw(tid, title, seconds, **kw):
        return {"kind": "track", **raw(tid, title, seconds), **kw}

    GATE_NOVA = "https://hypeddit.com/nova/free"
    FakeSC10.TRACKS = {
        500: sc_raw(500, "Zeta - Horizon", 5, genre="Hardstyle", permalink_url="https://soundcloud.com/x/500"),
        601: sc_raw(601, "Nova - Liberation", 4, genre="Trance", label_name="Nouveau Label",
                    release_date="2026-01-15", artwork_url="https://i1.sndcdn.com/artworks-601-large.jpg",
                    purchase_url=GATE_NOVA, permalink_url="https://soundcloud.com/nova/liberation",
                    playback_count=1234, likes_count=56),
        602: sc_raw(602, "Vega - Horizonte", 4, genre="House",
                    permalink_url="https://soundcloud.com/vega/horizonte"),
        603: sc_raw(603, "Veteran - Fusion", 5, genre="Hardstyle",
                    permalink_url="https://soundcloud.com/veteran/fusion"),
        605: sc_raw(605, "Helios - Route", 3, genre="Techno", permalink_url="https://soundcloud.com/helios/route"),
        606: sc_raw(606, "Lune - Tardive", 3, genre="Ambient", permalink_url="https://soundcloud.com/lune/tardive"),
    }
    FakeSC10.TRACKS[607] = sc_raw(607, "Avatar - Piste", 4, genre="Hardstyle",
                                  user={"username": "Avatar", "avatar_url": "https://i1.sndcdn.com/avatars-607-large.jpg"},
                                  permalink_url="https://soundcloud.com/avatar/piste")
    FakeSC10.TRACKS[608] = sc_raw(608, "Avatar - Fusion", 4, genre="Hardstyle",
                                  user={"username": "Avatar", "avatar_url": "https://i1.sndcdn.com/avatars-608-large.jpg"},
                                  permalink_url="https://soundcloud.com/avatar/fusion")
    FakeSC10.TRACKS[609] = sc_raw(609, "Cache - Tardif", 4, genre="Hardstyle",
                                  purchase_url="https://hypeddit.com/stale/free",
                                  permalink_url="https://soundcloud.com/cache/tardif")
    FakeSC10.RESOLVE = {
        "https://soundcloud.com/vega/horizonte": FakeSC10.TRACKS[602],
        "https://soundcloud.com/x/profil": {"kind": "user", "id": 7},
    }
    old_hsc_sc, old_sync_sc = hors_sc.SoundCloud, sync.SoundCloud
    hors_sc.SoundCloud = FakeSC10
    try:
        # ── 10a : liaison vers un son SoundCloud absent de la bibliothèque ───────────────────────────
        nova_main = audio(SONS / "Nova - Liberation.wav", 4)
        nova_alt = audio(SONS / "Nova - Liberation (Extended Mix).wav", 6)
        nid_a = hors_sc.api_create({"artist": "Nova", "title": "Liberation", "genre": "Ancien Genre",
                                    "label": "Ancien Label", "year": "2019",
                                    "source_url": "https://nova.bandcamp.com/liberation", "cover": "image",
                                    "image": str(image), "path": str(nova_main), "mode": "link"})["id"]
        api.api_link({"id": nid_a, "path": str(nova_alt), "alt": True})
        api.api_track({"id": nid_a, "notes": "Note du hors-sc"})
        api.api_grid({"id": nid_a, "bpm": 140, "inizio": 0, "battito": 1})
        api.api_track({"id": nid_a, "key": "8A"})
        api.api_grid({"id": nid_a, "path": str(nova_alt), "bpm": 128, "inizio": 0.1, "battito": 3})
        api.api_track({"id": nid_a, "key": "9B", "path": str(nova_alt)})
        src_a = by_id(nid_a)
        cov_a = src_a["cover_path"]
        lib = core.load_lib()
        next(x for x in lib["tracks"] if x["id"] == nid_a)["twin_ok"] = [601, 500]
        next(x for x in lib["tracks"] if x["id"] == -2)["twin_ok"] = [nid_a]
        core.save_lib(lib)

        lib_b, links_b, log_n = lib_bytes(), core.LINKS_PATH.read_bytes(), len(core.LOG)
        files_b = {p: digest(p) for p in (nova_main, nova_alt, Path(cov_a))}
        pv = hors_sc.api_link_sc({"id": nid_a, "sc_id": 601})
        check("10 : aperçu absent par défaut (id, fiche SoundCloud, ajouté à la main, fichiers et cover à jour)",
              (pv.get("preview"), pv.get("case"), pv.get("id"), pv.get("new_id"), pv.get("to", {}).get("name"),
               pv.get("to", {}).get("manual"), pv.get("to", {}).get("playlists"),
               [f["name"] for f in pv.get("files", [])], pv.get("cover_path")),
              (True, "absent", nid_a, 601, "Nova - Liberation", True, [],
               ["Nova - Liberation.wav", "Nova - Liberation (Extended Mix).wav"], None))
        check("10 : aperçu absent : ce qui change (id, fiche, artwork, lien) et ce qui est gardé (fichiers, corrections, notes)",
              (any(str(nid_a) in x and "601" in x for x in pv["changes"]),
               any("fiche" in x and "vient de SoundCloud" in x for x in pv["changes"]),
               any("cover" in x and "artwork" in x for x in pv["changes"]),
               any(str(src_a["source_url"]) in x for x in pv["changes"]),
               any("fichiers et versions" in x and "2" in x for x in pv["kept"]),
               any("noms de mix, grilles et tonalités" in x for x in pv["kept"]),
               any("Note du hors-sc" in x for x in pv["kept"])),
              (True, True, True, True, True, True, True))
        check("10 : l'aperçu n'écrit rien (library.json, links.json malgré la gate analysée, fichiers, cover, Journal)",
              (lib_bytes() == lib_b, core.LINKS_PATH.read_bytes() == links_b,
               all(digest(p) == d for p, d in files_b.items()), len(core.LOG) == log_n,
               GATE_NOVA in LinkSession.calls, GATE_NOVA in core.read_json(core.LINKS_PATH, {})),
              (True, True, True, True, True, False))
        core.SYNC_STATE["running"] = True
        try:
            pv_sync = hors_sc.api_link_sc({"id": nid_a, "sc_id": 601})
            blocked = refused(hors_sc.api_link_sc, {"id": nid_a, "sc_id": 601, "preview": False})
        finally:
            core.SYNC_STATE["running"] = False
        check("10 : l'aperçu marche pendant une synchro ; l'action réelle est refusée, rien n'est écrit",
              (pv_sync.get("preview"), pv_sync.get("case"), blocked, lib_bytes() == lib_b),
              (True, "absent", "Synchro en cours, réessaie dans un instant", True))

        core.LOG.clear()
        r = hors_sc.api_link_sc({"id": nid_a, "sc_id": 601, "preview": False})
        t601 = by_id(601)
        check("10 : liaison réelle (absent) : id SoundCloud, fiche du faux client, ajouté à la main, plus hors SoundCloud",
              (r.get("ok"), r.get("preview"), r.get("case"), r.get("new_id"), r["track"]["id"],
               [x["id"] for x in core.load_lib()["tracks"] if x["id"] == nid_a],
               t601.get("hors_sc"), t601.get("source_url"), t601.get("manual"), bool(t601.get("manual_at")),
               t601.get("name"), t601.get("artist"), t601.get("title"), t601.get("genre"), t601.get("label"),
               t601.get("release_date"), t601.get("url"), t601.get("playlists"), t601.get("removed"),
               t601.get("plays"), t601.get("likes"), bool(t601.get("artwork_url"))),
              (True, False, "absent", 601, 601, [], None, None, True, True,
               "Nova - Liberation", "Nova", "Liberation", "Trance", "Nouveau Label", "2026-01-15",
               "https://soundcloud.com/nova/liberation", [], False, 1234, 56, True))
        check("10 : liaison absente : fichiers, versions, grilles, tonalités et notes gardés ; cover abandonnée car artwork",
              (t601.get("local_path"), t601.get("alt_paths"), t601.get("key_manual"),
               (t601.get("grid_manual") or {}).get("bpm"), (t601.get("grid_manual") or {}).get("file"),
               ((t601.get("version_data") or {}).get(core.norm_path(str(nova_alt))) or {}).get("key"),
               (((t601.get("version_data") or {}).get(core.norm_path(str(nova_alt))) or {}).get("grid") or {}).get("bpm"),
               t601.get("notes"), t601.get("cover_path"), Path(cov_a).is_file(),
               [v["name"] for v in r["track"]["versions"]]),
              (str(nova_main), [str(nova_alt)], "8A", 140, core.norm_path(str(nova_main)), "9B", 128,
               "Note du hors-sc", None, True, ["Liberation", "Liberation (Extended Mix)"]))
        check("10 : liaison absente : twin_ok ne cite plus le son lui-même, les autres citent le nouvel id",
              (t601.get("twin_ok"), by_id(-2)["twin_ok"]), ([500], [601]))
        check("10 : liaison absente : links.json reçoit la gate analysée, le Journal note la liaison",
              (GATE_NOVA in core.read_json(core.LINKS_PATH, {}),
               sum("Son hors SoundCloud lié à SoundCloud" in l and "Nova - Liberation" in l
                   and f"id {nid_a}" in l and "601" in l and "ajouté à la main" in l for l in core.LOG)),
              (True, 1))

        # liaison par lien collé (mobile, ?si) vers un son absent sans artwork : la cover copiée est gardée
        vega = audio(SONS / "Vega - Horizonte.wav", 4)
        vid = hors_sc.api_create({"artist": "Vega", "title": "Horizonte", "cover": "image", "image": str(image),
                                  "source_url": "https://vega.bandcamp.com/horizonte", "path": str(vega),
                                  "mode": "link"})["id"]
        vcov = by_id(vid)["cover_path"]
        pv = hors_sc.api_link_sc({"id": vid, "url": "https://m.soundcloud.com/vega/horizonte/?si=abc"})
        check("10 : aperçu par lien collé (mobile, ?si) : cas absent, cover copiée gardée sans artwork",
              (pv.get("preview"), pv.get("case"), pv.get("new_id"), pv.get("cover_path"), pv.get("to", {}).get("name")),
              (True, "absent", 602, vcov, "Vega - Horizonte"))
        r = hors_sc.api_link_sc({"id": vid, "url": "https://m.soundcloud.com/vega/horizonte/?si=abc", "preview": False})
        t602 = by_id(602)
        check("10 : liaison absente par lien : cover gardée quand SoundCloud n'a pas d'artwork, fiche et fichier repris",
              (r.get("ok"), r.get("case"), t602.get("local_path"), t602.get("cover_path"), Path(vcov).is_file(),
               t602.get("source_url"), t602.get("manual"), t602.get("url"), t602.get("name")),
              (True, "absent", str(vega), vcov, True, None, True, "https://soundcloud.com/vega/horizonte",
               "Vega - Horizonte"))

        # avatar de l'uploader seul (pas de artwork SoundCloud) : la cover copiée du hors-sc n'est ni abandonnée ni perdue
        av_main = audio(SONS / "Avatar - Piste.wav", 4)
        av_id = hors_sc.api_create({"artist": "Avatar", "title": "Piste", "cover": "image", "image": str(image),
                                    "source_url": "https://avatar.bandcamp.com/piste", "path": str(av_main),
                                    "mode": "link"})["id"]
        av_cov = by_id(av_id)["cover_path"]
        pv = hors_sc.api_link_sc({"id": av_id, "sc_id": 607})
        check("10 : avatar de l'uploader seul : l'aperçu ne dit pas que la cover copiée est abandonnée",
              (pv.get("case"), pv.get("cover_path"), [x for x in pv.get("changes", []) if "cover" in x]),
              ("absent", av_cov, []))
        check("10 : avatar seul : aucun changement de cover annoncé, la cover copiée reste gardée",
              any("cover" in x for x in pv.get("kept", [])), True)
        r = hors_sc.api_link_sc({"id": av_id, "sc_id": 607, "preview": False})
        t607 = by_id(607)
        check("10 : avatar seul n'est pas un artwork SoundCloud : la cover copiée est gardée",
              (r.get("ok"), t607.get("cover_path"), Path(av_cov).is_file(), bool(t607.get("artwork_url"))),
              (True, av_cov, True, True))
        lib = core.load_lib()
        lib["tracks"].append({"id": 608, "name": "Avatar - Fusion", "artist": "Avatar", "title": "Fusion",
                              "url": "https://soundcloud.com/x/608", "playlists": ["hardstyle"], "duration": 4.0,
                              "acquire": "none", "first_seen": "2026-12-01T00:00:00", "local_path": None,
                              "alt_paths": [], "alt_rejected": [], "manual": False, "removed": False, "notes": ""})
        core.save_lib(lib)
        av2_main = audio(SONS / "Avatar - Fusion.wav", 4)
        av2_id = hors_sc.api_create({"artist": "Avatar", "title": "Fusion", "cover": "image", "image": str(image),
                                     "source_url": "https://avatar.bandcamp.com/fusion", "path": str(av2_main),
                                     "mode": "link"})["id"]
        av2_cov = by_id(av2_id)["cover_path"]
        pv = hors_sc.api_link_sc({"id": av2_id, "sc_id": 608})
        check("10 : fusion avec avatar seul : l'aperçu annonce la cover copiée reprise (pas l'artwork SoundCloud)",
              (pv.get("case"), pv.get("cover_path"),
               any("reprise du son hors SoundCloud" in x for x in pv.get("changes", [])),
               any("artwork SoundCloud" in x for x in pv.get("changes", []))),
              ("merge", av2_cov, True, False))
        r = hors_sc.api_link_sc({"id": av2_id, "sc_id": 608, "preview": False})
        t608 = by_id(608)
        check("10 : fusion avec avatar seul : la cover copiée du hors-sc est reprise, le fichier aussi",
              (r.get("ok"), r.get("case"), t608.get("cover_path"), t608.get("local_path"), Path(av2_cov).is_file()),
              (True, "merge", av2_cov, str(av2_main), True))

        # ── 10b : fusion dans un son SoundCloud déjà présent, sans fichier ───────────────────────────
        FakeSoundCloud.RAWS = [raw(500, "Zeta - Horizon", 5), raw(603, "Veteran - Fusion", 5)]
        sync.SoundCloud = FakeSC10
        sync.sync(download=False, covers=False)
        t603 = by_id(603)
        check("10 préparation : le son SoundCloud 603 est dans la bibliothèque (playlist, sans fichier)",
              (t603.get("playlists"), t603.get("local_path"), t603.get("manual")), (["hardstyle"], None, False))
        api.api_track({"id": 603, "notes": "Note SoundCloud"})

        b1_main = audio(SONS / "Solaire - Fusion.wav", 4)
        b1_alt = audio(SONS / "Solaire - Fusion (Alternate).wav", 4)  # même durée : même mix
        b1id = hors_sc.api_create({"artist": "Solaire", "title": "Fusion", "genre": "House",
                                   "label": "Solaire Rec", "year": "2024",
                                   "source_url": "https://solaire.bandcamp.com/fusion", "cover": "image",
                                   "image": str(image), "path": str(b1_main), "mode": "link"})["id"]
        api.api_link({"id": b1id, "path": str(b1_alt), "alt": True})
        api.api_track({"id": b1id, "notes": "Note hors-sc"})
        api.api_version_mix({"id": b1id, "path": str(b1_alt), "mix": "Club Mix"})
        api.api_grid({"id": b1id, "bpm": 138, "inizio": 0, "battito": 2})
        api.api_track({"id": b1id, "key": "9A"})
        api.api_grid({"id": b1id, "path": str(b1_alt), "bpm": 132, "inizio": 0, "battito": 1})
        api.api_track({"id": b1id, "key": "10B", "path": str(b1_alt)})
        bcov = by_id(b1id)["cover_path"]
        lib = core.load_lib()
        sb = next(x for x in lib["tracks"] if x["id"] == b1id)
        sb["mirror"] = {core.norm_path(str(b1_main)): str(TMP / "aiff" / "Solaire - Fusion.aiff")}
        sb["alt_rejected"] = [str(AILLEURS / "Solaire - rejete.wav")]
        sb["not_dup"] = [str(AILLEURS / "Solaire - pasdoublon.wav")]
        sb["twin_ok"] = [500, 603, b1id]
        next(x for x in lib["tracks"] if x["id"] == 603)["twin_ok"] = [-3]
        next(x for x in lib["tracks"] if x["id"] == -2)["twin_ok"] = [b1id]
        core.save_lib(lib)

        lib_b, links_b, log_n = lib_bytes(), core.LINKS_PATH.read_bytes(), len(core.LOG)
        pv = hors_sc.api_link_sc({"id": b1id, "sc_id": 603})
        check("10 : aperçu fusion (cible sans fichier) : cas merge, fichiers du hors-sc repris, rien n'est écrit",
              (pv.get("preview"), pv.get("case"), pv.get("id"), pv.get("new_id"), pv.get("into", {}).get("id"),
               pv.get("to", {}).get("name"), pv.get("to", {}).get("playlists"), [f["name"] for f in pv.get("files", [])],
               pv.get("cover_path"), lib_bytes() == lib_b, core.LINKS_PATH.read_bytes() == links_b,
               len(core.LOG) == log_n, [x["id"] for x in core.load_lib()["tracks"] if x["id"] == b1id]),
              (True, "merge", b1id, 603, 603, "Veteran - Fusion", ["hardstyle"],
               ["Solaire - Fusion.wav", "Solaire - Fusion (Alternate).wav"], bcov,
               True, True, True, [b1id]))
        core.LOG.clear()
        r = hors_sc.api_link_sc({"id": b1id, "sc_id": 603, "preview": False})
        t603 = by_id(603)
        vd = t603.get("version_data") or {}
        v_alt = vd.get(core.norm_path(str(b1_alt))) or {}
        check("10 : fusion (cible sans fichier) : elle reçoit principale et autres versions du hors-sc qui disparaît",
              (r.get("ok"), r.get("case"), [x["id"] for x in core.load_lib()["tracks"] if x["id"] == b1id],
               t603.get("local_path"), t603.get("alt_paths"), [v["name"] for v in r["track"]["versions"]],
               t603.get("hors_sc"), t603.get("source_url"), t603.get("playlists"), t603.get("manual"),
               t603.get("removed")),
              (True, "merge", [], str(b1_main), [str(b1_alt)], ["Fusion", "Fusion (Club Mix)"],
               None, None, ["hardstyle"], False, False))
        check("10 : fusion sans fichier : grilles, tonalités et noms de mix suivent leurs fichiers",
              (t603.get("key_manual"), (t603.get("grid_manual") or {}).get("bpm"),
               (t603.get("grid_manual") or {}).get("file"), v_alt.get("mix"), v_alt.get("key"),
               (v_alt.get("grid") or {}).get("bpm"), core.norm_path(str(b1_main)) not in vd),
              ("9A", 138, core.norm_path(str(b1_main)), "Club Mix", "10B", 132, True))
        check("10 : fusion sans fichier : notes bout à bout, cover du hors-sc reprise, listes et miroir unis, twin_ok remappé",
              (t603.get("notes"), t603.get("cover_path"), Path(bcov).is_file(),
               t603.get("alt_rejected"), t603.get("not_dup"),
               (t603.get("mirror") or {}).get(core.norm_path(str(b1_main))), t603.get("twin_ok"),
               by_id(-2)["twin_ok"]),
              ("Note SoundCloud\n\nNote hors-sc", bcov, True,
               [str(AILLEURS / "Solaire - rejete.wav")], [str(AILLEURS / "Solaire - pasdoublon.wav")],
               str(TMP / "aiff" / "Solaire - Fusion.aiff"), [-3, 500], [603]))
        groups = [g for g in api.api_dedupe_versions({})["groups"] if g["track_id"] == 603]
        check("10 : après fusion sans fichier, le même mix dans deux fichiers est proposé par l'écran Doublons",
              [(Path(g["keep"]["path"]).name, [Path(x["path"]).name for x in g["gone"]]) for g in groups],
              [("Solaire - Fusion.wav", ["Solaire - Fusion (Alternate).wav"])])
        check("10 : la fusion sans fichier est notée dans le Journal",
              sum("fusionné dans" in l and "Solaire - Fusion" in l and "Veteran - Fusion" in l for l in core.LOG), 1)

        # ── 10c : fusion dans un son SoundCloud déjà présent, avec un fichier ────────────────────────
        c_main = audio(SONS / "Astra - Melange.wav", 7)
        c_alt = audio(SONS / "Astra - Melange (Club Mix).wav", 5)
        c_cited = audio(SONS / "Astra - Melange (Radio).wav", 8)
        cid = hors_sc.api_create({"artist": "Astra", "title": "Melange", "cover": "image", "image": str(image),
                                  "source_url": "https://astra.bandcamp.com/melange", "path": str(c_main),
                                  "mode": "link"})["id"]
        api.api_link({"id": cid, "path": str(c_alt), "alt": True})
        api.api_link({"id": cid, "path": str(c_cited), "alt": True})
        api.api_track({"id": cid, "notes": "Note Astra"})
        api.api_grid({"id": cid, "bpm": 150, "inizio": 0, "battito": 1})
        api.api_track({"id": cid, "key": "7A"})
        api.api_grid({"id": cid, "path": str(c_alt), "bpm": 125, "inizio": 0, "battito": 4})
        api.api_track({"id": cid, "key": "11B", "path": str(c_alt)})
        api.api_version_mix({"id": cid, "path": str(c_cited), "mix": "Radio Edit"})
        api.api_grid({"id": cid, "path": str(c_cited), "bpm": 126, "inizio": 0.1, "battito": 1})
        api.api_track({"id": cid, "key": "10A", "path": str(c_cited)})
        ccov = by_id(cid)["cover_path"]
        lib = core.load_lib()
        t500 = next(x for x in lib["tracks"] if x["id"] == 500)
        t500["alt_paths"] = [p for p in (t500.get("alt_paths") or []) if core.norm_path(p) != core.norm_path(str(c_cited))]
        t500["alt_paths"].append(str(c_cited))  # le son SoundCloud cite déjà ce fichier
        t500["notes"] = "Note Zeta"
        core.save_lib(lib)

        lib_b = lib_bytes()
        pv = hors_sc.api_link_sc({"id": cid, "sc_id": 500})
        check("10 : aperçu fusion avec fichier : principale du son SoundCloud gardée, fichiers du hors-sc en autres versions (sauf déjà cité)",
              (pv.get("preview"), pv.get("case"), pv.get("new_id"), pv.get("cover_path"),
               any("fichier principal du son SoundCloud gardé" in x and "Zeta - Horizon.wav" in x
                   for x in pv.get("kept", [])),
               any("autres versions ajoutées : 2" in x and "Astra - Melange.wav" in x
                   for x in pv.get("changes", [])),
               any("déjà cités" in x and "Astra - Melange (Radio).wav" in x for x in pv.get("kept", [])),
               lib_bytes() == lib_b),
              (True, "merge", 500, ccov, True, True, True, True))
        core.LOG.clear()
        r = hors_sc.api_link_sc({"id": cid, "sc_id": 500, "preview": False})
        t500 = by_id(500)
        vd = t500.get("version_data") or {}
        vc_main = vd.get(core.norm_path(str(c_main))) or {}
        vc_alt = vd.get(core.norm_path(str(c_alt))) or {}
        check("10 : fusion avec fichier : principale du son SoundCloud gardée, fichiers du hors-sc ajoutés en autres versions sauf celui déjà cité",
              (r.get("ok"), r.get("case"), t500.get("local_path"), t500.get("alt_paths"),
               [x["id"] for x in core.load_lib()["tracks"] if x["id"] == cid],
               t500.get("playlists"), t500.get("manual"), t500.get("removed"), t500.get("notes"),
               t500.get("cover_path"), t500.get("hors_sc")),
              (True, "merge", str(sc_file), [str(c_cited), str(c_main), str(c_alt)], [],
               ["hardstyle"], False, False, "Note Zeta\n\nNote Astra", ccov, None))
        check("10 : fusion avec fichier : grilles et tonalités du hors-sc rattachées à leurs fichiers",
              (vc_main.get("key"), (vc_main.get("grid") or {}).get("bpm"), (vc_main.get("grid") or {}).get("file"),
               vc_alt.get("key"), (vc_alt.get("grid") or {}).get("bpm"),
               core.norm_path(str(c_main)) in vd, core.norm_path(str(c_alt)) in vd),
              ("7A", 150, core.norm_path(str(c_main)), "11B", 125, True, True))
        v_cited = vd.get(core.norm_path(str(c_cited))) or {}
        check("10 : fusion avec fichier : la fiche de version d'un fichier déjà cité par la cible suit (nom de mix, grille, tonalité)",
              (v_cited.get("mix"), (v_cited.get("grid") or {}).get("bpm"), v_cited.get("key")),
              ("Radio Edit", 126, "10A"))
        groups = [g for g in api.api_dedupe_versions({})["groups"] if g["track_id"] == 500]
        check("10 : après fusion avec fichier, le même mix (même durée) dans un autre fichier est proposé par l'écran Doublons",
              [(Path(g["keep"]["path"]).name, [Path(x["path"]).name for x in g["gone"]]) for g in groups],
              [("Zeta - Horizon.wav", ["Astra - Melange (Club Mix).wav"])])
        check("10 : la fusion avec fichier est notée dans le Journal",
              sum("fusionné dans" in l and "Astra - Melange" in l and "Zeta - Horizon" in l for l in core.LOG), 1)

        # ── 10d : refus (rien n'est écrit) ─────────────────────────────────────────────────────────
        lib_b, links_b, log_n = lib_bytes(), core.LINKS_PATH.read_bytes(), len(core.LOG)
        cases_refus = [
            ("id invalide", {"id": "abc", "sc_id": 601}, "Son hors SoundCloud invalide"),
            ("id absent", {"sc_id": 601}, "Son hors SoundCloud invalide"),
            ("son SoundCloud (pas hors SoundCloud)", {"id": 500, "sc_id": 601},
             "Ce son n'est pas un son hors SoundCloud"),
            ("ni son SoundCloud ni lien", {"id": -2}, "Choisis un son SoundCloud, ou colle son lien"),
            ("sc_id qui n'est pas un entier", {"id": -2, "sc_id": "x"}, "Son SoundCloud invalide"),
            ("son SoundCloud inconnu", {"id": -2, "sc_id": 99999}, "Son introuvable sur SoundCloud"),
            ("lien qui n'est pas SoundCloud", {"id": -2, "url": "https://example.com/son"},
             "Ce n'est pas un lien SoundCloud"),
            ("lien de playlist", {"id": -2, "url": "https://soundcloud.com/x/sets/playlist"},
             "C'est le lien d'une playlist : colle le lien du son lui-même"),
            ("lien SoundCloud introuvable", {"id": -2, "url": "https://soundcloud.com/x/absent"},
             "Son introuvable sur SoundCloud (supprimé, privé, ou lien incomplet)"),
            ("lien vers un profil", {"id": -2, "url": "https://soundcloud.com/x/profil"},
             "Ce lien n'est pas celui d'un son (profil ou playlist ?)"),
        ]
        for name, body, msg in cases_refus:
            check(f"10 refus (aperçu) : {name}", refused(hors_sc.api_link_sc, body), msg)
            check(f"10 refus (action réelle) : {name}", refused(hors_sc.api_link_sc, {**body, "preview": False}), msg)
        check("10 : après les refus, library.json, links.json et le Journal n'ont pas bougé",
              (lib_bytes() == lib_b, core.LINKS_PATH.read_bytes() == links_b, len(core.LOG) == log_n),
              (True, True, True))

        # ── 10d-bis : cache des liens écrit seulement après succès ; analyse sous le verrou depuis le cache ────────
        fid_cache = hors_sc.api_create({"artist": "Cache", "title": "Essai", "cover": "none"})["id"]
        links_b, lib_b = core.LINKS_PATH.read_bytes(), lib_bytes()
        ECHEC_URL = "https://hypeddit.com/cache/echec"
        old_session = hors_sc.requests.Session
        hors_sc.requests.Session = LinkSession  # aucun réseau réel : la session de secours du faux SoundCloud
        try:
            LinkSession.calls.clear()
            msg = refused(hors_sc.api_update, {"id": fid_cache, "source_url": ECHEC_URL, "cover": "mystère"})
            check("10 : modification qui échoue après analyse du lien : refus, links.json et library.json inchangés, "
                  "aucune entrée au cache",
                  (msg, LinkSession.calls.count(ECHEC_URL) >= 1, ECHEC_URL in core.read_json(core.LINKS_PATH, {}),
                   core.LINKS_PATH.read_bytes() == links_b, lib_bytes() == lib_b),
                  ("Cover : celle du fichier, une image ou aucune", True, False, True, True))
            REUSSI_URL = "https://hypeddit.com/cache/reussi"
            r = hors_sc.api_update({"id": fid_cache, "source_url": REUSSI_URL})
            check("10 : modification réussie : le statut du lien est analysé puis links.json est écrit",
                  (r.get("ok"), by_id(fid_cache).get("acquire"), REUSSI_URL in core.read_json(core.LINKS_PATH, {})),
                  (True, "free_gate", True))
        finally:
            hors_sc.requests.Session = old_session
        hors_sc.api_remove({"id": fid_cache, "preview": False})

        STALE_URL = FakeSC10.TRACKS[609]["purchase_url"]
        check("10 : recalcul sous le verrou sans analyse en cache pour une gate : refus clair",
              refused(hors_sc._frozen_link_info({}, None), STALE_URL), "Le lien a changé entre-temps : rouvre la liaison")
        sid_stale = hors_sc.api_create({"artist": "Cache", "title": "Tardif", "cover": "none"})["id"]
        links_stale, lib_stale = core.LINKS_PATH.read_bytes(), lib_bytes()
        orig_inspect = hors_sc.inspect_link

        def inspect_drop(u, cache, session):
            out = orig_inspect(u, cache, session)
            cache.pop(u, None)  # simule un lien changé entre l'analyse hors verrou et l'action
            return out

        hors_sc.inspect_link = inspect_drop
        try:
            LinkSession.calls.clear()
            stale_msg = refused(hors_sc.api_link_sc, {"id": sid_stale, "sc_id": 609, "preview": False})
        finally:
            hors_sc.inspect_link = orig_inspect
        check("10 : liaison dont le lien change entre l'analyse et l'action : refus clair, links.json et library.json "
              "inchangés",
              (stale_msg, LinkSession.calls.count(STALE_URL) >= 1, core.LINKS_PATH.read_bytes() == links_stale,
               lib_bytes() == lib_stale),
              ("Le lien a changé entre-temps : rouvre la liaison", True, True, True))
        hors_sc.api_remove({"id": sid_stale, "preview": False})

        # ── 10e : la synchro suivante traite les sons liés comme des sons SoundCloud ────────────────
        FakeSC10.TRACKS[601] = {**FakeSC10.TRACKS[601], "genre": "Uplifting Trance"}
        FakeSoundCloud.RAWS = [raw(500, "Zeta - Horizon", 5), raw(603, "Veteran - Fusion", 5)]
        FakeSC10.CALLS.clear()
        sync.SoundCloud = FakeSC10
        sync.sync(download=False, covers=False)
        t601, t602, t603, t500 = by_id(601), by_id(602), by_id(603), by_id(500)
        check("10 : la synchro suivante relit le son lié absent comme un son ajouté à la main, fichiers, versions et corrections gardés",
              (t601.get("genre"), t601.get("manual"), t601.get("removed"), t601.get("sc_unavailable"),
               t601.get("local_path"), t601.get("alt_paths"), t601.get("key_manual"),
               (t601.get("grid_manual") or {}).get("bpm"), t601.get("notes"), t601.get("playlists"),
               any(c[0] == "/tracks" for c in FakeSC10.CALLS)),
              ("Uplifting Trance", True, False, False, str(nova_main), [str(nova_alt)], "8A", 140,
               "Note du hors-sc", [], True))
        check("10 : la synchro suivante garde aussi le son lié par lien et sa cover reprise",
              (t602.get("name"), t602.get("local_path"), t602.get("cover_path"), t602.get("manual"),
               t602.get("removed"), t602.get("hors_sc")),
              ("Vega - Horizonte", str(vega), vcov, True, False, None))
        check("10 : la synchro suivante garde le son fusionné dans une playlist (fichiers, corrections, notes, cover)",
              (t603.get("playlists"), t603.get("local_path"), t603.get("alt_paths"), t603.get("key_manual"),
               (t603.get("grid_manual") or {}).get("bpm"), t603.get("notes"), t603.get("cover_path"),
               t603.get("manual"), t603.get("removed")),
              (["hardstyle"], str(b1_main), [str(b1_alt)], "9A", 138, "Note SoundCloud\n\nNote hors-sc",
               bcov, False, False))
        check("10 : la synchro suivante garde la fusion avec fichier",
              (t500.get("playlists"), t500.get("local_path"), t500.get("alt_paths"), t500.get("notes"),
               core.norm_path(str(c_main)) in (t500.get("version_data") or {})),
              (["hardstyle"], str(sc_file), [str(c_cited), str(c_main), str(c_alt)],
               "Note Zeta\n\nNote Astra", True))

        # ── 10e-bis : l'action réelle recalcule tout (un aperçu peut avoir vieilli) ──────────────────
        tard = audio(SONS / "Lune - Tardive.wav", 3)
        lid = hors_sc.api_create({"artist": "Lune", "title": "Tardive", "cover": "none", "path": str(tard),
                                  "mode": "link"})["id"]
        pv = hors_sc.api_link_sc({"id": lid, "sc_id": 606})
        FakeSoundCloud.RAWS = [raw(500, "Zeta - Horizon", 5), raw(603, "Veteran - Fusion", 5),
                               raw(606, "Lune - Tardive", 3)]
        sync.SoundCloud = FakeSC10
        sync.sync(download=False, covers=False)
        r = hors_sc.api_link_sc({"id": lid, "sc_id": 606, "preview": False})
        check("10 : l'action réelle recalcule tout (aperçu « absent » vieilli : le son SoundCloud est arrivé entre-temps, fusion)",
              (pv.get("case"), r.get("case"), r.get("new_id"),
               [x["id"] for x in core.load_lib()["tracks"] if x["id"] == lid], by_id(606)["local_path"]),
              ("absent", "merge", 606, [], str(tard)))

        # ── 10f : route HTTP POST /api/hors-sc-link ───────────────────────────────────────────────
        route_file = audio(SONS / "Helios - Route.wav", 3)
        rid = hors_sc.api_create({"artist": "Helios", "title": "Route", "cover": "none", "path": str(route_file),
                                  "mode": "link"})["id"]
        httpd = server.Server(("127.0.0.1", 0), server.Handler)
        threading.Thread(target=httpd.serve_forever, daemon=True).start()
        try:
            def post10(route, body):
                req = urllib.request.Request(f"http://127.0.0.1:{httpd.server_address[1]}{route}",
                                             json.dumps(body).encode(),
                                             {"X-HQ": "1", "Content-Type": "application/json"})
                try:
                    with urllib.request.urlopen(req, timeout=20) as rr:
                        return rr.status, json.loads(rr.read())
                except urllib.error.HTTPError as e:
                    data = e.read()
                    return (e.code, json.loads(data) if e.headers.get_content_type() == "application/json" else {})

            avant = lib_bytes()
            code, pv = post10("/api/hors-sc-link", {"id": rid, "sc_id": 605})
            check("POST /api/hors-sc-link : aperçu par défaut, library.json inchangé",
                  (code, pv.get("preview"), pv.get("case"), pv.get("new_id"), lib_bytes() == avant),
                  (200, True, "absent", 605, True))
            code, rr = post10("/api/hors-sc-link", {"id": rid, "sc_id": 605, "preview": False})
            check("POST /api/hors-sc-link : l'action réelle lie le son (id 605) et retire le son hors SoundCloud",
                  (code, rr.get("ok"), rr.get("preview"), rr.get("case"), rr.get("track", {}).get("id"),
                   [x["id"] for x in core.load_lib()["tracks"] if x["id"] == rid], by_id(605)["local_path"]),
                  (200, True, False, "absent", 605, [], str(route_file)))
            code, er = post10("/api/hors-sc-link", {"id": 500, "sc_id": 605})
            check("POST /api/hors-sc-link : un refus revient en erreur 400 avec son message",
                  (code, er), (400, {"error": "Ce son n'est pas un son hors SoundCloud"}))
        finally:
            httpd.shutdown()
            httpd.server_close()

        # ── 01 : le même mix (±2 s) dans un autre fichier n'est pas rattaché comme autre version ────────
        banc_main = audio(SONS / "Banc - Meme Mix.wav", 5)
        banc_copy = audio(SONS / "Banc - Meme Mix (copie).wav", 5.5)
        FakeSoundCloud.RAWS = [raw(909, "Banc - Meme Mix", 5)]
        sync.SoundCloud = FakeSC10
        sync.sync(download=False, covers=False)
        tb = by_id(909)
        check("01 : la synchro associe le fichier du son de la playlist et ne rattache pas le même mix (±2 s)",
              (tb.get("local_path"), tb.get("alt_paths") or [],
               banc_copy.name in {o["name"] for o in api.api_library()["orphans"]}),
              (str(banc_main), [], True))
    finally:
        hors_sc.SoundCloud = old_hsc_sc
        sync.SoundCloud = old_sync_sc
        core.SYNC_STATE["running"] = False
finally:
    rekordbox.flush_export()  # un export demandé par une action ou la synchro, avant d'effacer le dossier jetable
    shutil.rmtree(TMP, ignore_errors=True)

print(f"\n{RESULTS['PASS']} PASS, {RESULTS['FAIL']} FAIL")
sys.exit(1 if RESULTS["FAIL"] else 0)
