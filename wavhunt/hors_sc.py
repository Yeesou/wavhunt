"""Sons hors SoundCloud : des sons qui n'ont pas de page SoundCloud (Bandcamp, YouTube, un ami…), créés depuis un
fichier (bouton « Sans SoundCloud… » de Fichiers non liés et de l'Inbox) ou sans fichier (bouton « Nouveau son hors
SoundCloud » de la vue Sons).

Un son hors SoundCloud a un id entier négatif (le plus petit id moins 1, ids cités par « Pas un doublon » compris),
le marqueur `hors_sc`, ni lien (`url`), ni compteurs, ni durée SoundCloud ; il garde son lien d'origine (`source_url`)
et son année (`release_date`, AAAA). Il fait toujours partie de ta liste (library.in_scope). Sans fichier, son statut
vient de son lien d'origine : la même analyse que les « Buy it » SoundCloud (links.classify / inspect_link, cache
links.json) donne boutique « À acheter », gate « Free DL », sinon « Aucun DL » ; il est recalculé quand le lien
change. Avec un fichier, il est « En local ». La synchro ne le demande jamais à SoundCloud, ne le reconstruit pas et
ne le marque jamais « retiré » ; elle suit ses fichiers déplacés ou renommés, associe un fichier du dossier de sons
qui lui correspond (même sans durée SoundCloud) et ne lui donne jamais une cover devinée. rekordbox.xml et les tags
reçoivent son lien d'origine (library.page_url) ; rekordbox.xml le range aussi dans la playlist « hors SoundCloud ».
Ses fichiers sont protégés comme ceux de n'importe quel son (Fichiers non liés, nettoyage, Doublons : tout passe par
library.json).

  - api_prefill : la fiche pré-remplie depuis les tags du fichier, sinon son nom. Lecture seule. Refuse d'emblée un
    fichier que la création refuserait (pris par un son, ignoré, déjà importé, caché).
  - api_create : crée le son depuis un fichier ou sans fichier. Avec un fichier, il est lié sur place (dossier de
    sons) ou importé (Inbox, membre de zip compris) avec les règles et les contrôles `within` d'api_link /
    api_import. Sans fichier (`path` absent), le son rejoint ta liste avec le statut de son lien d'origine ; sa cover
    ne peut être qu'une image du disque ou aucune. Dans les deux cas, la cover choisie (celle du fichier, une image
    du disque, ou aucune) est copiée dans le dossier des covers. Refusé sans rien écrire : pendant une synchro ;
    fiche invalide (artiste et titre obligatoires : ils nomment le fichier importé et la cover) ; fichier hors du
    dossier permis, caché (nom en « . », attribut caché), déjà lié à un son (même écrit autrement ou par un lien
    dur), ignoré ou déjà importé (cleanup.taken) ; dossier des covers introuvable ou impossible à écrire. Si
    l'import échoue (fichier ouvert dans un autre programme…), le son est retiré et sa cover effacée ; api_import ne
    laisse pas de copie à moitié faite. Noté dans le Journal.
  - api_update : modifie la fiche d'un son hors SoundCloud (artiste, titre, genre, label, année, lien d'origine,
    cover : l'actuelle conservée si `cover` est absent, « celle du fichier », une image du disque ou aucune). Un
    changement de lien recalcule le statut d'un son sans fichier (même analyse, même cache). Refusé pour un son
    SoundCloud (sa fiche vient de SoundCloud), pendant une synchro, ou si la fiche est invalide ; rien n'est écrit en
    cas de refus (la nouvelle cover copiée est effacée si l'enregistrement échoue). Un changement d'artiste ou de
    titre se répercute sur les noms affichés des versions, rekordbox.xml, les tags des fichiers (seulement si le
    réglage « taguer les fichiers » est actif, et sans écraser un tag à toi) et les copies du dossier AIFF (quand il
    est tenu à jour). Une cover changée laisse l'ancienne copie sur le disque (aucune suppression). Noté dans le
    Journal.
  - api_remove : « Retirer de ma liste » sur un son hors SoundCloud, en aperçu par défaut (`preview` absent ou vrai :
    ne touche à rien, même pendant une synchro, et montre ce qui est perdu — la fiche saisie, les notes — et ce qui
    reste : fichiers liés et autres versions qui repassent dans Fichiers non liés, cover copiée, copies AIFF). Avec
    `preview: false`, recalculé sous le verrou et refusé pendant une synchro : le son quitte library.json (ses
    références croisées mortes, comme les ids `twin_ok` d'autres sons, sont retirées) ; aucun fichier n'est supprimé
    ni déplacé. Noté dans le Journal.

L'image choisie comme cover (`image`, chemin donné par toi ou par le sélecteur natif) est la seule exception à
within() : elle peut être n'importe où sur le disque, parce que c'est toi qui la désignes. Elle n'est que lue (jamais
déplacée ni modifiée), et acceptée seulement si ses octets sont ceux d'un JPEG, d'un PNG ou d'un WebP (10 Mo au plus) ;
c'est une copie qui va dans le dossier des covers."""
from __future__ import annotations

import base64
import re
import urllib.parse as up
from pathlib import Path

import requests

from . import cleanup, core, versions
from .core import (
    AUDIO_EXT, IMG_EXT, LINKS_PATH, LOCK, UA, ApiError, find_track, load_config, load_lib, log, make_basename,
    norm_path, now_iso, read_json, require_idle, save_lib, unique_path, within, write_json
)
from .links import classify, inspect_link
from .matching import split_artist_title
from .tags import COVER_MAX, bpm_for_tag, cover_of, key_for_tag, read_tags, retag, tag_file
from .audio import probe_audio
from .library import derive
from .rekordbox import aiff_folder, export_soon, mirror_taken, mirror_track
from .api import api_import, api_link, track_view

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
        if src is None:
            raise ApiError("Ce son n'a pas encore de fichier : choisis une image ou aucune cover")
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


_STATUS_LABELS = {"buy": "À acheter", "free_gate": "Free DL", "none": "Aucun DL"}
_ACQ_FIELDS = ("acquire", "acquire_url", "acquire_note", "stores", "link_alive")


def _no_acq() -> dict:
    """Statut d'un son sans fichier et sans lien d'origine : « Aucun DL »."""
    return {"acquire": "none", "acquire_url": None, "acquire_note": None, "stores": [], "link_alive": None}


def _link_acq(url: str | None) -> dict:
    """Champs d'acquisition d'un son hors SoundCloud sans fichier : son lien d'origine passe par la même analyse que
    les « Buy it » SoundCloud (links.classify / inspect_link, cache links.json) — boutique « À acheter », gate
    « Free DL », sinon « Aucun DL ». Le réseau n'est ouvert que si le lien n'est pas déjà dans le cache (ou s'il
    s'agit d'une gate, comme pour un Buy it) ; le cache est réécrit s'il a changé."""
    if not url:
        return _no_acq()
    cache = read_json(LINKS_PATH, {})
    before = dict(cache)
    s = requests.Session()
    s.headers["User-Agent"] = UA
    out = classify({"purchase_url": url, "purchase_title": None},
                   lambda u: inspect_link(u, cache, s))
    if cache != before:
        write_json(LINKS_PATH, cache)
    return {k: out.get(k) for k in _ACQ_FIELDS}


def new_entry(tid: int, f: dict, acq: dict | None = None) -> dict:
    """Fiche d'un son hors SoundCloud : mêmes champs qu'un son construit depuis SoundCloud (library.build_entry),
    sans lien, compteurs ni durée SoundCloud ; `acq` porte les champs du statut (lien d'origine analysé, ou « Aucun
    DL » par défaut), le statut restant « En local » dès qu'un fichier est lié."""
    now = now_iso()
    e = {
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
    if acq:
        e.update({k: acq.get(k) for k in _ACQ_FIELDS})
    return e


def api_create(body: dict) -> dict:
    """{artist, title, genre, label, year, source_url, cover: "file" | "image" | "none", image?, path?, member?,
    mode?: "link" | "import" | "none"} : crée un son hors SoundCloud depuis un fichier ou sans fichier.
      - mode link (Fichiers non liés) : le fichier, dans le dossier de sons, est lié sur place (api.api_link) ;
      - mode import (Inbox) : le fichier ou le membre de zip, dans un dossier surveillé, est importé (api.api_import :
        déplacé, copié ou extrait, renommé selon le modèle de nom) ;
      - sans `path` : le son rejoint ta liste sans fichier, avec le statut donné par son lien d'origine (boutique
        « À acheter », gate « Free DL », sinon « Aucun DL ») ; sa cover ne peut être qu'une image ou aucune.
    Refusé, sans rien écrire : pendant une synchro ; fiche invalide ; fichier introuvable, pas audio, hors du dossier
    permis, caché, déjà lié à un son (même écrit autrement ou par un lien dur), ignoré ou déjà importé ; dossier des
    covers introuvable ou impossible à écrire. Si la liaison ou l'import échoue ensuite, le son est retiré et la cover
    copiée par cette action effacée (api_import remet le fichier en place)."""
    require_idle()
    cfg = load_config()
    f = _fiche(body)
    src = member = None
    if body.get("path"):
        mode = body.get("mode")
        if mode == "link":
            if body.get("member"):
                raise ApiError("Un fichier dans un zip s'importe depuis l'Inbox")
            src, member = _source(body, [cfg["tracks_dir"]], "ton dossier de sons")
        elif mode == "import":
            src, member = _source(body, cfg["inbox_dirs"], "un dossier surveillé (Inbox)")
        else:
            raise ApiError("Lier (dossier de sons) ou importer (Inbox) : mode inconnu")
    else:
        mode = "none"
        if body.get("member"):
            raise ApiError("Fichier introuvable")
    cover = _cover(body, src, member)
    acq = _link_acq(f["source_url"])  # hors du verrou : réseau éventuel (gate, raccourci)
    with LOCK:
        require_idle()  # sous le verrou : une synchro ne peut pas démarrer entre ce contrôle et l'écriture
        lib = load_lib()
        if src is not None:
            _refuse_taken(lib, src, member)
        t = new_entry(next_id(lib), f, acq)
        derive(t)
        written = None
        try:
            if cover:  # avant la liaison : les tags du fichier (réglage « taguer ») reçoivent la cover
                written = _write_cover(cfg, t, cover)
                t["cover_path"] = str(written)
            lib["tracks"].append(t)
            save_lib(lib)
            if mode == "import":
                res = api_import({"id": t["id"], "path": str(src), "member": member})
            elif mode == "link":
                api_link({"id": t["id"], "path": str(src)})
                res = {}
            else:
                res = {}
        except Exception:  # retour arrière : ni son à moitié créé, ni cover orpheline (api_import remet le fichier)
            lib = load_lib()
            if any(x["id"] == t["id"] for x in lib["tracks"]):
                lib["tracks"] = [x for x in lib["tracks"] if x["id"] != t["id"]]
                save_lib(lib)
            if written:
                written.unlink(missing_ok=True)
            raise
    if mode == "import":
        how = f"fichier importé : {Path(res['dest']).name}"
    elif mode == "link":
        how = f"fichier lié sur place : {src.name}"
    else:
        how = f"sans fichier, statut : {_STATUS_LABELS.get(t.get('status'), t.get('status'))}"
    log(f"Son hors SoundCloud créé : {t['name']} (id {t['id']}, {how}"
        + (f", cover : {written.name}" if written else ", sans cover") + ")")
    return {"ok": True, "id": t["id"], "title": t["name"], "status": "local" if src is not None else t.get("status"),
            **res}


# ── modification et retrait ────────────────────────────────────────────────────────────────────────────────────
_FICHE_LABELS = {"artist": "artiste", "title": "titre", "genre": "genre", "label": "label",
                 "source_url": "lien d'origine", "release_date": "année"}


def _cover_choice(t: dict, body: dict) -> tuple[str | None, tuple[bytes, str] | None]:
    """Choix de cover d'une modification : (None, None) pour garder la cover actuelle (champ absent ou « keep »),
    ("none", None) pour la retirer, ("set", (octets, extension)) pour copier celle du fichier principal ou une image
    du disque. Refuse un choix inconnu ou un fichier sans cover intégrée lisible (même règle que la création)."""
    if "cover" not in body or body.get("cover") in (None, "", "keep"):
        return None, None
    kind = body.get("cover")
    if kind == "none":
        return "none", None
    if kind not in ("file", "image"):
        raise ApiError("Cover : celle du fichier, une image ou aucune")
    src = None
    if kind == "file":
        lp = t.get("local_path")
        p = Path(lp) if lp else None
        if p and p.is_file():
            src = p
    return "set", _cover({**body, "cover": kind}, src, None)


def _propagate_fiche(cfg: dict, lib: dict, t: dict, old_versions: list[tuple[str, str]], old_artist,
                     old_title) -> None:
    """Répercute un changement d'artiste ou de titre d'un son hors SoundCloud sur ses tags déjà écrits (si le réglage
    « taguer les fichiers » est actif : `retag` remplace titre, artiste et album quand ils valaient l'ancienne fiche,
    `tag_file` complète ce qui manque) et sur les copies du dossier AIFF (quand il est tenu à jour ; un titre à toi
    reste). Met ensuite le dossier AIFF à jour (mirror_track). Un fichier verrouillé est noté au Journal."""
    renamed = t.get("artist") != old_artist or t.get("title") != old_title
    new_names = {v["path"]: v["name"] for v in versions.of(t)}
    cover, mime = cover_of(t)
    main = norm_path(t["local_path"]) if t.get("local_path") else None
    for path, old_vname in old_versions:
        new_vname = new_names.get(path, old_vname)
        p = Path(path)
        if renamed and cfg.get("write_tags") and p.is_file() and within(p, [cfg["tracks_dir"]]):
            try:
                retag(p, old_vname, new_vname, old_artist, t.get("artist"))
                tag_file(p, t, new_vname, cover, mime, key_for_tag(t, p, cfg), bpm_for_tag(p, cfg, t))
                if main and norm_path(path) == main:  # la taille du fichier a changé
                    t["file"] = probe_audio(p, t.get("duration"), cfg["lq_kbps"])
            except Exception as e:
                log(f"⚠ fiche non écrite dans {p.name} : {e}")
        if renamed and cfg.get("aiff_enabled"):
            copy = next((Path(c) for s, c in (t.get("mirror") or {}).items()
                         if norm_path(s) == norm_path(path)), None)
            if copy and copy.is_file() and within(copy, [aiff_folder(cfg)]):
                try:
                    retag(copy, old_vname, new_vname, old_artist, t.get("artist"))
                except Exception as e:
                    log(f"⚠ fiche non écrite dans {copy.name} (dossier AIFF) : {e}")
    if cfg.get("aiff_enabled") and t.get("local_path"):
        try:
            mirror_track(t, cfg, mirror_taken(lib, t))
        except Exception as e:
            log(f"⚠ dossier AIFF non mis à jour : {e}")


def _merged_fiche(t: dict, body: dict) -> dict:
    """La fiche d'un son hors SoundCloud après une modification : les champs présents dans `body` remplacent les
    valeurs actuelles, les autres sont gardés ; le tout passe par `_fiche` (mêmes contrôles qu'à la création)."""
    merged = {"artist": t.get("artist") or "", "title": t.get("title") or "", "genre": t.get("genre") or "",
              "label": t.get("label") or "", "year": t.get("release_date") or "",
              "source_url": t.get("source_url") or ""}
    for k in ("artist", "title", "genre", "label", "year", "source_url"):
        if k in body:
            merged[k] = body.get(k) or ""
    return _fiche(merged)


def api_update(body: dict) -> dict:
    """{id, artist, title, genre, label, year, source_url, cover?: "keep" | "file" | "image" | "none", image?} : met
    à jour la fiche d'un son hors SoundCloud. Un champ absent garde sa valeur actuelle ; `cover` absent ou « keep »
    garde la cover actuelle, « none » la retire, « file » reprend celle intégrée au fichier principal, « image » copie
    l'image du disque (mêmes contrôles que api_create). Un changement de lien recalcule le statut d'un son sans
    fichier (même analyse et même cache que la création), hors du verrou. Refusé, sans rien écrire : pour un son
    SoundCloud (sa fiche vient de SoundCloud), pendant une synchro, ou si la fiche est invalide ; en cas d'échec après
    la copie de la nouvelle cover, celle-ci est effacée. Un changement d'artiste ou de titre se répercute sur les noms
    affichés des versions, rekordbox.xml, les tags des fichiers (si « taguer les fichiers ») et les copies AIFF (si le
    dossier AIFF est tenu à jour) ; l'ancienne cover copiée n'est jamais supprimée. Noté dans le Journal. Renvoie
    {ok, track}."""
    require_idle()
    cfg = load_config()
    with LOCK:
        t0 = find_track(load_lib(), int(body["id"]))
        if not t0.get("hors_sc"):
            raise ApiError("Ce son vient de SoundCloud : sa fiche ne se modifie pas ici")
        f0 = _merged_fiche(t0, body)
        need_acq = f0["source_url"] != t0.get("source_url")
    acq = _link_acq(f0["source_url"]) if need_acq else None  # hors du verrou : réseau éventuel (gate, raccourci)
    written, changes, unchanged = None, [], False
    with LOCK:
        require_idle()  # sous le verrou : une synchro ne peut pas démarrer entre ce contrôle et l'écriture
        lib = load_lib()
        t = find_track(lib, int(body["id"]))
        if not t.get("hors_sc"):
            raise ApiError("Ce son vient de SoundCloud : sa fiche ne se modifie pas ici")
        f = _merged_fiche(t, body)
        old_artist, old_title, old_cover = t.get("artist"), t.get("title"), t.get("cover_path")
        old_versions = [(v["path"], v["name"]) for v in versions.of(t)]
        if f["source_url"] != t.get("source_url"):
            if not need_acq or f["source_url"] != f0["source_url"]:
                acq = _link_acq(f["source_url"])  # rare : le lien a changé entre les deux lectures
        else:
            acq = None
        fields = {"artist": f["artist"], "title": f["title"], "genre": f["genre"], "label": f["label"],
                  "source_url": f["source_url"], "release_date": f["year"]}
        changes = [f"{_FICHE_LABELS[k]} : « {t.get(k) or ''} » → « {v or ''} »"
                   for k, v in fields.items() if t.get(k) != v]
        if acq is not None:
            fields.update(acq)
        kind, cover = _cover_choice(t, body)
        cover_changed = kind == "set" or (kind == "none" and old_cover is not None)
        if not changes and not cover_changed:
            unchanged = True
        else:
            try:
                new_cover = None
                if kind == "set":
                    written = _write_cover(cfg, {**t, "artist": f["artist"], "title": f["title"]}, cover)
                    new_cover = str(written)
                    changes.append(f"cover : {written.name}")
                elif kind == "none" and old_cover is not None:
                    changes.append("cover retirée")
                t.update(fields)
                t["name"] = label(f["artist"], f["title"])
                if kind is not None:
                    t["cover_path"] = new_cover
                _propagate_fiche(cfg, lib, t, old_versions, old_artist, old_title)
                derive(t)
                save_lib(lib)
            except Exception:
                if written:  # la nouvelle cover n'est pas référencée : on l'efface
                    try:
                        written.unlink(missing_ok=True)
                    except OSError:
                        pass
                raise
    if unchanged:
        return {"ok": True, "track": track_view(t, cfg)}
    export_soon()  # rekordbox.xml : un instant plus tard, hors du verrou
    log(f"Son hors SoundCloud modifié : {t['name']} (id {t['id']}) · " + " ; ".join(changes))
    return {"ok": True, "track": track_view(t, cfg)}


def _removal_info(t: dict) -> dict:
    """Ce qu'un retrait de la liste perd et ce qu'il conserve, pour l'aperçu comme pour l'action réelle : la fiche
    saisie (`lost`) et les fichiers liés (principal et autres versions), la cover copiée et les copies AIFF
    (`remain`), tous laissés sur le disque."""
    files = [p for p in [t.get("local_path"), *(t.get("alt_paths") or [])] if p]
    cp = t.get("cover_path")
    copies = list((t.get("mirror") or {}).values())
    return {
        "id": t["id"],
        "name": t.get("name") or label(t.get("artist"), t.get("title")),
        "lost": {"artist": t.get("artist"), "title": t.get("title"), "genre": t.get("genre"),
                 "label": t.get("label"), "year": t.get("release_date"), "source_url": t.get("source_url"),
                 "notes": t.get("notes") or ""},
        "remain": {
            "files": [{"path": p, "name": Path(p).name, "exists": Path(p).exists()} for p in files],
            "cover": {"path": cp, "name": Path(cp).name, "exists": Path(cp).is_file()} if cp else None,
            "copies": [{"path": c, "name": Path(c).name, "exists": Path(c).exists()} for c in copies],
        },
    }


def api_remove(body: dict) -> dict:
    """{id, preview?: true} : « Retirer de ma liste » sur un son hors SoundCloud. L'aperçu (défaut) ne touche à rien,
    même pendant une synchro, et montre ce qui est perdu (`lost` : fiche saisie, notes) et ce qui reste (`remain` :
    fichiers liés et autres versions qui repassent dans Fichiers non liés, cover copiée, copies AIFF). {preview: false}
    recalcule sous le verrou, refusé pendant une synchro : le son quitte library.json (les références mortes à son id,
    comme `twin_ok` sur d'autres sons, sont retirées) ; aucun fichier n'est supprimé ni déplacé. Noté dans le Journal.
    Refusé pour un son SoundCloud. Renvoie {preview: true, …} ou {ok: true, preview: false, …}."""
    preview = body.get("preview", True) is not False
    if not preview:
        require_idle()
    with LOCK:
        if not preview:
            require_idle()  # sous le verrou : une synchro ne peut pas démarrer entre ce contrôle et l'écriture
        lib = load_lib()
        t = find_track(lib, int(body["id"]))
        if not t.get("hors_sc"):
            raise ApiError("Ce son n'est pas un son hors SoundCloud")
        info = _removal_info(t)
        if preview:
            return {"preview": True, **info}
        lib["tracks"] = [x for x in lib["tracks"] if x is not t]
        for o in lib["tracks"]:  # « Pas un doublon » d'un autre son qui citait celui-ci : référence morte
            if o.get("twin_ok"):
                kept = [i for i in o["twin_ok"] if i != t["id"]]
                if kept != o["twin_ok"]:
                    o["twin_ok"] = kept
        save_lib(lib)
    export_soon()  # rekordbox.xml : un instant plus tard, hors du verrou
    cover = info["remain"]["cover"]
    log(f"Retiré de ta liste : « {info['name']} » (son hors SoundCloud : fiche saisie perdue, "
        f"{len(info['remain']['files'])} fichier(s) conservé(s) dans le dossier de sons et repassés dans « Fichiers non "
        f"liés »" + (f", cover conservée : {cover['name']}" if cover else "") + ")")
    return {"ok": True, "preview": False, **info}
