"""Sons hors SoundCloud : des sons qui n'ont pas de page SoundCloud (Bandcamp, YouTube, un ami…), décrits à la main
depuis un fichier (bouton « Sans SoundCloud… » de Fichiers non liés et de l'Inbox).

Un son hors SoundCloud a un id entier négatif (le plus petit id moins 1, ids cités par « Pas un doublon » compris),
le marqueur `hors_sc`, ni lien (`url`), ni compteurs, ni durée SoundCloud ; il garde son lien d'origine (`source_url`)
et son année (`release_date`, AAAA). Il fait toujours partie de ta liste (library.in_scope). La synchro ne le demande
jamais à SoundCloud, ne le reconstruit pas et ne le marque jamais « retiré » ; elle suit ses fichiers déplacés ou
renommés, et ne lui donne jamais une cover devinée. rekordbox.xml et les tags reçoivent son lien d'origine
(library.page_url) ; rekordbox.xml le range aussi dans la playlist « hors SoundCloud ». Ses fichiers sont protégés
comme ceux de n'importe quel son (Fichiers non liés, nettoyage, Doublons : tout passe par library.json).

  - api_prefill : la fiche pré-remplie depuis les tags du fichier, sinon son nom. Lecture seule. Refuse d'emblée un
    fichier que la création refuserait (pris par un son, ignoré, déjà importé, caché).
  - api_create : crée le son ; le fichier est lié sur place (dossier de sons) ou importé (Inbox, membre de zip
    compris) avec les règles et les contrôles `within` d'api_link / api_import ; la cover choisie (celle du fichier,
    une image du disque, ou aucune) est copiée dans le dossier des covers. Refusé sans rien écrire : pendant une
    synchro ; fiche invalide (artiste et titre obligatoires : ils nomment le fichier importé et la cover) ; fichier
    hors du dossier permis, caché (nom en « . », attribut caché), déjà lié à un son (même écrit autrement ou par un
    lien dur), ignoré ou déjà importé (cleanup.taken) ; dossier des covers introuvable ou impossible à écrire. Si
    l'import échoue (fichier ouvert dans un autre programme…), le son est retiré et sa cover effacée ; api_import ne
    laisse pas de copie à moitié faite. Noté dans le Journal.

L'image choisie comme cover (`image`, chemin donné par toi ou par le sélecteur natif) est la seule exception à
within() : elle peut être n'importe où sur le disque, parce que c'est toi qui la désignes. Elle n'est que lue (jamais
déplacée ni modifiée), et acceptée seulement si ses octets sont ceux d'un JPEG, d'un PNG ou d'un WebP (10 Mo au plus) ;
c'est une copie qui va dans le dossier des covers."""
from __future__ import annotations

import base64
import re
import urllib.parse as up
from pathlib import Path

from . import cleanup, core
from .core import (
    AUDIO_EXT, IMG_EXT, LOCK, ApiError, load_config, load_lib, log, make_basename, now_iso, require_idle, save_lib,
    unique_path, within
)
from .matching import split_artist_title
from .tags import COVER_MAX, read_tags
from .api import api_import, api_link

_TRACK_NO = re.compile(r"^\s*\d{1,3}\s*(?:[-._)]+|\.\s)\s*")  # « 23 - Artiste - Titre » (zips) : comme le Matcher
_EXT_BY_MIME = {"image/jpeg": ".jpg", "image/png": ".png", "image/webp": ".webp"}


def image_mime(data: bytes) -> str | None:
    """Type d'une image d'après ses octets (pas d'après son nom) : JPEG, PNG ou WebP ; None sinon."""
    if data[:3] == b"\xff\xd8\xff":
        return "image/jpeg"
    if data[:8] == b"\x89PNG\r\n\x1a\n":
        return "image/png"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "image/webp"
    return None


def _source(body: dict, roots, where: str) -> tuple[Path, str | None]:
    """Le fichier d'une demande ({path, member?}) s'il est un fichier audio (ou un membre audio d'un zip) dans un des
    dossiers `roots` ; sinon une erreur claire (`where` : les dossiers permis, pour le message)."""
    raw = str(body.get("path") or "")
    member = str(body.get("member") or "") or None
    p = Path(raw)
    if not raw or not p.is_file():
        raise ApiError("Fichier introuvable")
    ext = Path(member or p.name).suffix.lower()
    if ext not in AUDIO_EXT or (member and p.suffix.lower() != ".zip"):
        raise ApiError("Ce n'est pas un fichier audio")
    if not within(p, roots):
        raise ApiError(f"Fichier invalide (il doit être dans {where})")
    if cleanup.is_hidden(p) or (member and (Path(member).name.startswith(".") or "__MACOSX" in Path(member).parts)):
        raise ApiError("Ce fichier est caché (nom en « . » ou attribut caché) : Wavhunt ne s'en sert pas")
    return p, member


def name_guess(name: str) -> tuple[str, str]:
    """(artiste, titre) d'après un nom de fichier « Artiste - Titre » (sans numéro de piste ni mention de DL)."""
    stem = _TRACK_NO.sub("", Path(name).stem).replace("_", " ")
    return split_artist_title(stem, {})


def api_prefill(body: dict) -> dict:
    """{path, member?} : la fiche d'un son hors SoundCloud pré-remplie depuis les tags du fichier (artiste, titre,
    genre, label, année, cover intégrée), sinon depuis son nom (« Artiste - Titre »). Lecture seule : rien n'est
    écrit, ni dans le fichier ni dans la bibliothèque. Le fichier doit être dans le dossier de sons ou un dossier
    surveillé (Inbox), et libre : un fichier que la création refuserait (pris, ignoré, déjà importé, caché) est refusé
    tout de suite, avant que tu remplisses la fiche."""
    cfg = load_config()
    p, member = _source(body, [cfg["tracks_dir"], *cfg["inbox_dirs"]], "ton dossier de sons ou un dossier surveillé")
    with LOCK:
        _refuse_taken(load_lib(), p, member)
    tags = read_tags(p, member)
    artist, title = name_guess(Path(member or p.name).name)
    cover = None
    if tags["cover"] and (mime := image_mime(tags["cover"][0])):
        data = tags["cover"][0]
        cover = {"mime": mime, "size": len(data), "data": f"data:{mime};base64,{base64.b64encode(data).decode()}"}
    return {"artist": tags["artist"] or artist, "title": tags["title"] or title, "genre": tags["genre"],
            "label": tags["label"], "year": tags["year"], "from": "tags" if tags["artist"] or tags["title"] else "name",
            "cover": cover, "can_pick": core.APP_WINDOW is not None}


# ── création ────────────────────────────────────────────────────────────────────────────────────────────────────
def _fiche(body: dict) -> dict:
    """Champs de la fiche saisie, vérifiés : artiste et titre (obligatoires : ils nomment le fichier importé et la
    cover, « Artiste - Titre »), genre, label, année (AAAA), lien d'origine (http ou https ; « bandcamp.com/… » reçoit
    https://)."""
    clip = lambda k, n: re.sub(r"\s+", " ", str(body.get(k) or "")).strip()[:n]  # noqa: E731
    f = {"artist": clip("artist", 200), "title": clip("title", 200), "genre": clip("genre", 100) or None,
         "label": clip("label", 200) or None, "year": clip("year", 20) or None}
    if not f["artist"] or not f["title"]:
        raise ApiError("Il faut l'artiste et le titre du son")
    if f["year"] and not re.fullmatch(r"\d{4}", f["year"]):
        raise ApiError("Année : 4 chiffres, par exemple 2021")
    url = str(body.get("source_url") or "").strip()
    if url and not re.match(r"[a-z][a-z0-9+.-]*:(?!\d)", url, re.I):  # pas de schéma (« site.com:8080 » non plus)
        url = "https://" + url
    u = up.urlparse(url)
    if url and (u.scheme.lower() not in ("http", "https") or not u.netloc or re.search(r"\s", url) or len(url) > 2000):
        raise ApiError("Lien d'origine : colle l'adresse complète de la page (https://…)")
    f["source_url"] = url or None
    return f


def _cover(body: dict, src: Path | None, member: str | None) -> tuple[bytes, str] | None:
    """La cover choisie, (octets, extension), lue avant que le fichier ne bouge : « file » (celle intégrée au
    fichier), « image » (un fichier image du disque, `image` : lu où qu'il soit, voir le docstring du module),
    « none » ou rien (aucune). Le format est vérifié sur les octets : JPEG, PNG ou WebP."""
    kind = body.get("cover") or "none"
    if kind == "none":
        return None
    if kind == "file":
        c = read_tags(src, member)["cover"] if src else None
        if not c or not image_mime(c[0]):
            raise ApiError("Ce fichier n'a pas de cover intégrée lisible : choisis une image ou aucune cover")
        return c[0], _EXT_BY_MIME[image_mime(c[0])]
    if kind == "image":
        p = Path(str(body.get("image") or ""))
        try:
            ok = p.is_file() and p.suffix.lower() in IMG_EXT and p.stat().st_size <= COVER_MAX
            data = p.read_bytes() if ok else b""
        except OSError:
            data = b""
        if not image_mime(data):
            raise ApiError("Image illisible : choisis un fichier JPEG, PNG ou WebP (10 Mo au plus)")
        return data, _EXT_BY_MIME[image_mime(data)]
    raise ApiError("Cover : celle du fichier, une image ou aucune")


def label(artist: str | None, title: str | None) -> str:
    """« Artiste - Titre » (le nom d'un son hors SoundCloud, celui du Journal et des messages)."""
    return f"{artist} - {title}" if artist else title or ""


def _refuse_taken(lib: dict, src: Path, member: str | None) -> None:
    """Le fichier doit être libre (cleanup.taken) : sinon refus clair. Un aperçu vieilli ne prend jamais le fichier
    d'un autre son et n'importe jamais deux fois."""
    why = cleanup.taken(lib, src, member)
    if not why:
        return
    reason, t = why
    if reason == "linked":
        raise ApiError(f"Ce fichier est déjà lié à « {label(t.get('artist'), t.get('title'))} » : rafraîchis la liste")
    if reason == "hardlink":
        raise ApiError(f"Ce fichier est le même qu'un fichier déjà lié à « {label(t.get('artist'), t.get('title'))} » "
                       "(lien dur)")
    if reason == "ignored":
        raise ApiError("Ce fichier est dans « Fichiers ignorés » : remets-le dans la liste d'abord")
    raise ApiError("Ce fichier a déjà été importé dans ton dossier de sons : rafraîchis la liste")


def _write_cover(cfg: dict, t: dict, cover: tuple[bytes, str]) -> Path:
    """Copie la cover choisie dans le dossier des covers, sous « Artiste - Titre.ext ». Le dossier est créé s'il
    manque (comme le fait la synchro), mais pas son parent : un disque débranché donne un refus clair. Une copie
    ratée est effacée."""
    d = Path(cfg["covers_dir"])
    if not d.is_dir() and not d.parent.is_dir():
        raise ApiError(f"Dossier des covers introuvable : {d}")
    dest = None
    try:
        d.mkdir(exist_ok=True)
        dest = unique_path(d / (make_basename(t, cfg) + cover[1]))
        dest.write_bytes(cover[0])
        return dest
    except OSError as e:
        if dest:
            try:
                dest.unlink(missing_ok=True)
            except OSError:
                pass
        raise ApiError(f"Copie de la cover impossible dans le dossier des covers ({d}) : {e.strerror or e}")


def next_id(lib: dict) -> int:
    """Id d'un nouveau son hors SoundCloud : le plus petit id existant moins 1, toujours négatif (les ids SoundCloud
    sont positifs). Les ids cités par « Pas un doublon » (twin_ok) comptent : un id encore cité n'est pas redonné."""
    ids = [t.get("id") for t in lib["tracks"]] + [x for t in lib["tracks"] for x in t.get("twin_ok") or []]
    return min([0, *(i for i in ids if isinstance(i, int))]) - 1


def new_entry(tid: int, f: dict) -> dict:
    """Fiche d'un son hors SoundCloud : mêmes champs qu'un son construit depuis SoundCloud (library.build_entry),
    sans lien, compteurs ni durée SoundCloud ; statut « Aucun DL » tant qu'il n'a pas de fichier."""
    now = now_iso()
    return {
        "id": tid, "hors_sc": True, "url": None, "source_url": f["source_url"],
        "name": label(f["artist"], f["title"]), "artist": f["artist"],
        "title": f["title"], "uploader": None, "uploader_url": None, "playlists": [], "duration": None,
        "genre": f["genre"], "tags": "", "label": f["label"], "release_date": f["year"], "created_at": None,
        "plays": None, "likes": None, "policy": None, "artwork_url": None,
        "acquire": "none", "acquire_url": None, "acquire_note": None, "stores": [], "link_alive": None,
        "purchase_url": None, "purchase_title": None,
        "local_path": None, "match": None, "file": None, "cover_path": None,
        "notes": "", "ignored": False, "wanted": False, "alt_paths": [], "alt_rejected": [], "liked_at": None,
        "first_seen": now, "manual": False, "manual_at": None, "key_manual": None, "grid_manual": None,
        "version_data": {}, "replaced_files": [], "not_dup": [], "twin_ok": [], "removed": False, "sc_unavailable": False,
    }


def api_create(body: dict) -> dict:
    """{artist, title, genre, label, year, source_url, cover: "file" | "image" | "none", image?, path, member?,
    mode: "link" | "import"} : crée un son hors SoundCloud depuis un fichier.
      - mode link (Fichiers non liés) : le fichier, dans le dossier de sons, est lié sur place (api.api_link) ;
      - mode import (Inbox) : le fichier ou le membre de zip, dans un dossier surveillé, est importé (api.api_import :
        déplacé, copié ou extrait, renommé selon le modèle de nom).
    Refusé, sans rien écrire : pendant une synchro ; fiche invalide ; fichier introuvable, pas audio, hors du dossier
    permis, caché, déjà lié à un son (même écrit autrement ou par un lien dur), ignoré ou déjà importé ; dossier des
    covers introuvable ou impossible à écrire. Si la liaison ou l'import échoue ensuite, le son est retiré et la cover
    copiée par cette action effacée (api_import remet le fichier en place)."""
    require_idle()
    cfg = load_config()
    f = _fiche(body)
    mode = body.get("mode")
    if not body.get("path"):
        raise ApiError("Choisis le fichier de ce son (un son hors SoundCloud sans fichier n'est pas encore possible)")
    if mode == "link":
        if body.get("member"):
            raise ApiError("Un fichier dans un zip s'importe depuis l'Inbox")
        src, member = _source(body, [cfg["tracks_dir"]], "ton dossier de sons")
    elif mode == "import":
        src, member = _source(body, cfg["inbox_dirs"], "un dossier surveillé (Inbox)")
    else:
        raise ApiError("Lier (dossier de sons) ou importer (Inbox) : mode inconnu")
    cover = _cover(body, src, member)
    with LOCK:
        require_idle()  # sous le verrou : une synchro ne peut pas démarrer entre ce contrôle et l'écriture
        lib = load_lib()
        _refuse_taken(lib, src, member)
        t = new_entry(next_id(lib), f)
        written = None
        try:
            if cover:  # avant la liaison : les tags du fichier (réglage « taguer ») reçoivent la cover
                written = _write_cover(cfg, t, cover)
                t["cover_path"] = str(written)
            lib["tracks"].append(t)
            save_lib(lib)
            if mode == "import":
                res = api_import({"id": t["id"], "path": str(src), "member": member})
            else:
                api_link({"id": t["id"], "path": str(src)})
                res = {}
        except Exception:  # retour arrière : ni son à moitié créé, ni cover orpheline (api_import remet le fichier)
            lib = load_lib()
            if any(x["id"] == t["id"] for x in lib["tracks"]):
                lib["tracks"] = [x for x in lib["tracks"] if x["id"] != t["id"]]
                save_lib(lib)
            if written:
                written.unlink(missing_ok=True)
            raise
    how = f"fichier importé : {Path(res['dest']).name}" if mode == "import" else f"fichier lié sur place : {src.name}"
    log(f"Son hors SoundCloud créé : {t['name']} (id {t['id']}, {how}"
        + (f", cover : {written.name}" if written else ", sans cover") + ")")
    return {"ok": True, "id": t["id"], "title": t["name"], **res}
