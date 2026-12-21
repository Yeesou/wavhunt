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
    api_import ; aucun réseau n'est ouvert et links.json n'est pas écrit. Sans fichier (`path` absent), le son
    rejoint ta liste avec le statut de son lien d'origine, analysé hors du verrou dans une copie du cache des liens ;
    links.json n'est écrit sous LOCK qu'après le succès de la création. Sa cover ne peut être qu'une image du disque
    ou aucune. Dans les deux cas, la cover choisie (celle du fichier, une image du disque, ou aucune) est copiée dans
    le dossier des covers. Refusé sans rien écrire : pendant une synchro ;
    fiche invalide (artiste et titre obligatoires : ils nomment le fichier importé et la cover) ; fichier hors du
    dossier permis, caché (nom en « . », attribut caché), déjà lié à un son (même écrit autrement ou par un lien
    dur), ignoré ou déjà importé (cleanup.taken) ; dossier des covers introuvable ou impossible à écrire. Si
    l'import échoue (fichier ouvert dans un autre programme…), le son est retiré et sa cover effacée ; api_import ne
    laisse pas de copie à moitié faite. Noté dans le Journal.
  - api_update : modifie la fiche d'un son hors SoundCloud (artiste, titre, genre, label, année, lien d'origine,
    cover : l'actuelle conservée si `cover` est absent, « celle du fichier », une image du disque ou aucune). Un
    changement de lien recalcule le statut d'un son sans fichier seulement (même analyse que la création, hors du
    verrou dans une copie du cache ; links.json n'est écrit sous LOCK qu'après le succès, jamais en cas de refus ou
    d'échec ; si la fiche ou le lien a changé entre-temps, refusé avec un message clair). Un son avec fichier ne
    déclenche aucune analyse de lien. Refusé pour un son SoundCloud (sa fiche vient de SoundCloud), pendant une
    synchro, ou si la fiche est invalide ; rien n'est écrit en cas de refus (la nouvelle cover copiée est effacée si
    l'enregistrement échoue). Un changement d'artiste ou de titre se répercute sur les noms affichés des versions,
    rekordbox.xml, les tags des fichiers (seulement si le réglage « taguer les fichiers » est actif, et sans écraser
    un tag à toi) et les copies du dossier AIFF (quand il est tenu à jour), même sans fichier principal (versions
    restantes). Une cover changée laisse l'ancienne copie sur le disque (aucune suppression). Noté dans le Journal.
  - api_remove : « Retirer de ma liste » sur un son hors SoundCloud, en aperçu par défaut (`preview` absent ou vrai :
    ne touche à rien, même pendant une synchro, et montre ce qui est perdu — la fiche saisie, les notes, la grille
    calée à la main et la tonalité corrigée de la principale, le nom de mix saisi, la grille et la tonalité des
    autres versions — et ce qui reste : fichiers liés et autres versions qui repassent dans Fichiers non liés, cover
    copiée, copies AIFF, avec leur taille). Avec `preview: false`, recalculé sous le verrou et refusé pendant une
    synchro : le son quitte library.json (ses références croisées mortes, comme les ids `twin_ok` d'autres sons, sont
    retirées) ; aucun fichier n'est supprimé ni déplacé. Noté dans le Journal.
  - api_link_sc : lie un son hors SoundCloud à un son SoundCloud (id ou lien de sa page), en aperçu par défaut
    (`preview` absent ou vrai : ne touche à rien, même pendant une synchro ; ni library.json, ni links.json, ni aucun
    fichier). L'aperçu dit lequel des deux cas s'applique - `case` : « absent » (le son SoundCloud n'est pas dans la
    bibliothèque) ou « merge » (il y est déjà : playlist, like, ajout à la main) -, la fiche avant et après, ce qui
    change et ce qui est gardé. Avec `preview: false`, la résolution SoundCloud et l'analyse des liens de la fiche
    (même cache links.json que les « Buy it », lu dans une copie hors du verrou) se font hors du verrou, puis tout
    est recalculé sous `LOCK` et `require_idle()` (refusé pendant une synchro, ou si `id` n'est pas un son hors
    SoundCloud, si le son SoundCloud est introuvable ou si le lien n'est pas celui d'un son) ; sous le verrou,
    l'analyse n'utilise que les résultats déjà en cache, sans réseau (un lien qui changerait entre-temps est refusé
    avec un message clair), et links.json n'est écrit sous LOCK qu'après le succès de la liaison. Noté dans le
    Journal. Absent : le son prend l'id et la fiche SoundCloud et devient un son ajouté à la main (`manual`, plus de
    marqueur `hors_sc` ; « hors playlists » tant qu'il n'est dans aucune playlist) ; il garde ses fichiers, versions et
    leurs données, corrections, notes, et sa cover copiée si SoundCloud ne fournit pas de vrai artwork SoundCloud
    (`raw.artwork_url`, pas seulement l'avatar de l'uploader que build_entry met dans `artwork_url` par défaut ; sinon
    l'artwork SoundCloud est utilisé et l'ancienne copie reste sur le disque) ; les autres sons qui citaient son id
    dans `twin_ok` citent le nouvel id. Fusion : la fiche du son SoundCloud est reconstruite, ses playlists, son
    like, son état « retiré » et sa fiche d'ajout à la main sont gardés ; sans fichier il reçoit la version
    principale et les autres versions du son hors SoundCloud, sinon il garde sa principale, ses corrections et ses
    versions et les fichiers du son hors SoundCloud deviennent ses autres versions (sauf ceux qu'il cite déjà :
    principale, autres versions, fichiers écartés ou remplacés) ; les données de version et les corrections (grille,
    tonalité) suivent leurs fichiers, y compris pour des fichiers déjà cités par la cible quand celle-ci n'avait pas
    de données pour eux (celles de la cible priment) ; les notes sont mises bout à bout ; `alt_rejected`,
    `replaced_files`, `not_dup` et `twin_ok` sont unis (sans le son hors SoundCloud) ; les correspondances AIFF
    (`mirror`) des fichiers repris suivent, puis le dossier AIFF est mis à jour si le réglage est actif ; la cover
    du son hors SoundCloud n'est reprise que si la cible n'a ni cover ni vrai artwork SoundCloud ; un son SoundCloud
    qui ne serait pas dans ta liste (like hors playlist, sans fichier) devient ajouté à la main (`manual`) pour y
    rester ; le son hors SoundCloud quitte library.json et les autres sons qui le citaient dans `twin_ok` citent
    l'id SoundCloud ; le même mix dans deux fichiers est ensuite proposé par l'écran Doublons. La synchro suivante
    traite le son comme n'importe quel son SoundCloud (ajouté à la main ou dans ses playlists). L'aperçu et l'action
    partagent la même fonction de construction (`_link_entry`).

L'image choisie comme cover (`image`, chemin donné par toi ou par le sélecteur natif) est la seule exception à
within() : elle peut être n'importe où sur le disque, parce que c'est toi qui la désignes. Elle n'est que lue (jamais
déplacée ni modifiée), et acceptée seulement si ses octets sont ceux d'un JPEG, d'un PNG ou d'un WebP (10 Mo au plus) ;
c'est une copie qui va dans le dossier des covers."""
from __future__ import annotations

import base64
import copy
import re
import time
import urllib.parse as up
from pathlib import Path

import requests

from . import analysis, cleanup, core, versions
from .core import (
    AUDIO_EXT, IMG_EXT, LINKS_PATH, LOCK, UA, ApiError, find_track, load_config, load_lib, log, make_basename,
    norm_path, now_iso, read_json, require_idle, save_lib, unique_path, within, write_json
)
from .links import LINK_TTL, LINK_VERSION, classify, inspect_link, is_smart, service_of
from .matching import split_artist_title
from .tags import COVER_MAX, bpm_for_tag, cover_of, key_for_tag, read_tags, retag, tag_file
from .audio import probe_audio
from .library import build_entry, derive, in_scope
from .soundcloud import SoundCloud
from .adopt import _resolve_track
from .rekordbox import aiff_folder, export_soon, mirror_taken, mirror_track
from .api import _after_change, api_import, api_link, track_view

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


def _link_acq(url: str | None, cache: dict | None = None) -> dict:
    """Champs d'acquisition d'un son hors SoundCloud sans fichier : son lien d'origine passe par la même analyse que
    les « Buy it » SoundCloud (links.classify / inspect_link, cache links.json) — boutique « À acheter », gate
    « Free DL », sinon « Aucun DL ». Le réseau n'est ouvert que si le lien n'est pas déjà dans le cache (ou s'il
    s'agit d'une gate, comme pour un Buy it). Ne touche à aucun fichier : `cache` (copie fournie par l'appelant) est
    rempli, et l'appelant l'écrit sous LOCK après le succès de l'action (_save_links) ; sans `cache`, l'analyse reste
    en mémoire et rien n'est écrit."""
    if not url:
        return _no_acq()
    cache = read_json(LINKS_PATH, {}) if cache is None else cache
    s = requests.Session()
    s.headers["User-Agent"] = UA
    out = classify({"purchase_url": url, "purchase_title": None},
                   lambda u: inspect_link(u, cache, s))
    return {k: out.get(k) for k in _ACQ_FIELDS}


def _save_links(cache: dict) -> None:
    """Écrit le cache des liens (`links.json`) sous LOCK, après le succès d'une action seulement : fusionne avec ce
    qui est sur le disque entre-temps (une entrée plus récente n'est jamais écrasée par une plus ancienne). Rien
    n'est écrit si le cache n'a pas changé."""
    if not cache:
        return
    with LOCK:
        cur = read_json(LINKS_PATH, {}) or {}
        before = copy.deepcopy(cur)
        for k, v in cache.items():
            old = cur.get(k)
            if not old or (isinstance(v, dict) and (v.get("ts") or 0) >= (old.get("ts") or 0)):
                cur[k] = v
        if cur != before:
            write_json(LINKS_PATH, cur)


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
    covers introuvable ou impossible à écrire. Le lien d'origine n'est analysé (réseau éventuel, hors verrou) que pour
    un son sans fichier : un son créé depuis un fichier ne déclenche ni réseau ni écriture de links.json. Le cache des
    liens n'est écrit sous LOCK qu'après le succès de la création. Si la liaison ou l'import échoue ensuite, le son
    est retiré et la cover copiée par cette action effacée (api_import remet le fichier en place)."""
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
    # sans fichier seulement : le statut du lien (réseau éventuel pour une gate ou un raccourci) est analysé hors du
    # verrou, dans une copie du cache ; links.json n'est écrit qu'après le succès de la création
    cache = read_json(LINKS_PATH, {}) if src is None else None
    acq = _link_acq(f["source_url"], cache) if src is None else _no_acq()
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
    if cache is not None:  # le son est créé : le cache des liens peut être enregistré (sous LOCK)
        _save_links(cache)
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
    reste), y compris pour les versions restantes quand le son n'a plus de fichier principal. Met ensuite le dossier
    AIFF à jour (mirror_track). Un fichier verrouillé est noté au Journal."""
    renamed = t.get("artist") != old_artist or t.get("title") != old_title
    new_names = {v["path"]: v["name"] for v in versions.of(t) or versions.others(t)}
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
    if cfg.get("aiff_enabled"):  # même sans fichier principal : les versions restantes ont leur copie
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
    fichier seulement (même analyse que la création), hors du verrou, dans une copie du cache ; links.json n'est
    écrit sous LOCK qu'après le succès de la modification (jamais en cas de refus ou d'échec, et pas de réseau sous le
    verrou : un changement entre les deux lectures est refusé avec un message clair). Un son avec fichier ne
    déclenche aucune analyse de lien. Refusé, sans rien écrire : pour un son SoundCloud (sa fiche vient de
    SoundCloud), pendant une synchro, ou si la fiche est invalide ; en cas d'échec après la copie de la nouvelle
    cover, celle-ci est effacée. Un changement d'artiste ou de titre se répercute sur les noms affichés des versions,
    rekordbox.xml, les tags des fichiers (si « taguer les fichiers ») et les copies AIFF (si le dossier AIFF est tenu
    à jour), même sans fichier principal (versions restantes) ; l'ancienne cover copiée n'est jamais supprimée. Noté
    dans le Journal. Renvoie {ok, track}."""
    require_idle()
    cfg = load_config()
    with LOCK:
        t0 = find_track(load_lib(), int(body["id"]))
        if not t0.get("hors_sc"):
            raise ApiError("Ce son vient de SoundCloud : sa fiche ne se modifie pas ici")
        f0 = _merged_fiche(t0, body)
        need_acq = f0["source_url"] != t0.get("source_url") and not t0.get("local_path")
    # hors du verrou : réseau éventuel (gate, raccourci), dans une copie du cache ; links.json n'est écrit
    # qu'après le succès de la modification
    cache = read_json(LINKS_PATH, {}) if need_acq else None
    acq = _link_acq(f0["source_url"], cache) if need_acq else None
    written, changes, unchanged = None, [], False
    with LOCK:
        require_idle()  # sous le verrou : une synchro ne peut pas démarrer entre ce contrôle et l'écriture
        lib = load_lib()
        t = find_track(lib, int(body["id"]))
        if not t.get("hors_sc"):
            raise ApiError("Ce son vient de SoundCloud : sa fiche ne se modifie pas ici")
        f = _merged_fiche(t, body)
        old_artist, old_title, old_cover = t.get("artist"), t.get("title"), t.get("cover_path")
        old_versions = [(v["path"], v["name"]) for v in versions.of(t) or versions.others(t)]
        if f["source_url"] != t.get("source_url"):
            if not t.get("local_path"):
                if not need_acq or f["source_url"] != f0["source_url"]:
                    # le lien a changé entre les deux lectures : pas de réseau sous le verrou
                    raise ApiError("La fiche a changé entre-temps : rouvre-la pour changer le lien")
            else:
                acq = None  # un son avec fichier n'a pas de statut à recalculer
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
    if cache is not None:  # la modification a réussi : le cache des liens peut être enregistré (sous LOCK)
        _save_links(cache)
    if unchanged:
        return {"ok": True, "track": track_view(t, cfg)}
    export_soon()  # rekordbox.xml : un instant plus tard, hors du verrou
    log(f"Son hors SoundCloud modifié : {t['name']} (id {t['id']}) · " + " ; ".join(changes))
    return {"ok": True, "track": track_view(t, cfg)}


def _lost_version_data(t: dict) -> dict:
    """Ce que le retrait du son `t` de la liste fait perdre comme réglages de version : la grille calée à la main
    (`grid`) et la tonalité corrigée (`key`) de la principale, et sa fiche `version_data` (`versions` : une ligne par
    fichier, avec son nom affiché, son nom de mix saisi, sa grille calée à la main et sa tonalité corrigée)."""
    vers = []
    for p, data in sorted((t.get("version_data") or {}).items()):
        if not isinstance(data, dict):
            continue
        row = {"path": p, "name": versions.name_of(t, p) or Path(p).name,
               "mix": data.get("mix"), "grid": data.get("grid"), "key": data.get("key")}
        if row["mix"] or row["grid"] or row["key"]:
            vers.append(row)
    return {"grid": t.get("grid_manual") or None, "key": t.get("key_manual") or None, "versions": vers}


def _remain_file(p) -> dict:
    """Un fichier laissé sur le disque par un retrait : chemin, nom, présence et taille (0 s'il a disparu)."""
    P = Path(p)
    exists = P.is_file()
    try:
        size = P.stat().st_size if exists else 0
    except OSError:
        size = 0
    return {"path": str(p), "name": P.name, "exists": exists, "size": size}


def _removal_info(t: dict) -> dict:
    """Ce qu'un retrait de la liste perd et ce qu'il conserve, pour l'aperçu comme pour l'action réelle : la fiche
    saisie, les notes et les réglages de version (`lost` : grille et tonalité de la principale, fiche version_data
    des autres versions) et les fichiers liés (principal et autres versions), la cover copiée et les copies AIFF
    (`remain`, avec leur taille), tous laissés sur le disque."""
    files = [p for p in [t.get("local_path"), *(t.get("alt_paths") or [])] if p]
    cp = t.get("cover_path")
    copies = list((t.get("mirror") or {}).values())
    return {
        "id": t["id"],
        "name": t.get("name") or label(t.get("artist"), t.get("title")),
        "lost": {"artist": t.get("artist"), "title": t.get("title"), "genre": t.get("genre"),
                 "label": t.get("label"), "year": t.get("release_date"), "source_url": t.get("source_url"),
                 "notes": t.get("notes") or "", **_lost_version_data(t)},
        "remain": {
            "files": [_remain_file(p) for p in files],
            "cover": _remain_file(cp) if cp else None,
            "copies": [_remain_file(c) for c in copies],
        },
    }


def api_remove(body: dict) -> dict:
    """{id, preview?: true} : « Retirer de ma liste » sur un son hors SoundCloud. L'aperçu (défaut) ne touche à rien,
    même pendant une synchro, et montre ce qui est perdu (`lost` : fiche saisie, notes, réglages de version : grille
    et tonalité de la principale, nom de mix, grille et tonalité des autres versions) et ce qui reste (`remain` :
    fichiers liés et autres versions qui repassent dans Fichiers non liés, cover copiée, copies AIFF, avec leur
    taille). {preview: false} recalcule sous le verrou, refusé pendant une synchro : le son quitte library.json (les
    références mortes à son id, comme `twin_ok` sur d'autres sons, sont retirées) ; aucun fichier n'est supprimé ni
    déplacé. Noté dans le Journal. Refusé pour un son SoundCloud. Renvoie {preview: true, …} ou
    {ok: true, preview: false, …}."""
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
    lost = info["lost"]
    lost_vd = sum(1 for v in lost.get("versions") or [] if v.get("mix") or v.get("grid") or v.get("key"))
    log(f"Retiré de ta liste : « {info['name']} » (son hors SoundCloud : fiche saisie perdue"
        + (f", {lost_vd} réglage(s) de version perdu(s)" if lost_vd or lost.get("grid") or lost.get("key") else "")
        + f", {len(info['remain']['files'])} fichier(s) conservé(s) dans le dossier de sons et repassés dans « Fichiers non "
        f"liés »" + (f", cover conservée : {cover['name']}" if cover else "") + ")")
    return {"ok": True, "preview": False, **info}


# ── liaison à SoundCloud ────────────────────────────────────────────────────────────────────────────────────────
def _display(t: dict) -> str:
    """Nom d'un son pour les messages : son nom (ou « Artiste - Titre »)."""
    return t.get("name") or label(t.get("artist"), t.get("title"))


def _union_paths(a, b) -> list[str]:
    """Chemins de `a` puis ceux de `b`, sans doublon (norm_path), dans l'ordre."""
    out, seen = [], set()
    for p in [*(a or []), *(b or [])]:
        n = norm_path(p)
        if n not in seen:
            seen.add(n)
            out.append(p)
    return out


def _mirror_paths(e: dict, mirror: dict | None, paths: list[str]) -> None:
    """Reporte dans `e.mirror` les correspondances AIFF de `mirror` pour les fichiers `paths` (par norm_path), sans
    écraser une correspondance déjà présente pour ce fichier."""
    m = dict(e.get("mirror") or {})
    seen = {norm_path(p) for p in m}
    wanted = {norm_path(p) for p in paths}
    for p, c in (mirror or {}).items():
        n = norm_path(p)
        if n in wanted and n not in seen:
            m[p] = c
            seen.add(n)
    e["mirror"] = m


def _link_entry(raw: dict, src: dict, dst: dict | None, cfg: dict, link_info) -> dict:
    """Fiche résultante d'une liaison d'un son hors SoundCloud `src` à un son SoundCloud `raw` : fiche SoundCloud
    (library.build_entry), corrigée de ce que le son hors SoundCloud garde ou apporte. `dst` : le son SoundCloud déjà
    dans la bibliothèque, ou None s'il est absent. N'écrit rien et ne modifie ni `src` ni `dst` (copies internes).

      - absent : le son prend l'id et la fiche SoundCloud ; fichiers, versions et leurs données, corrections, notes et
        cover sont repris par build_entry ; il devient un son ajouté à la main, la cover copiée est abandonnée si
        SoundCloud fournit un vrai artwork (`raw.artwork_url`, pas seulement l'avatar de l'uploader que build_entry
        met dans `artwork_url` par défaut ; la copie reste sur le disque) ; les correspondances AIFF suivent.
      - fusion : playlists, like et état « retiré » du son SoundCloud sont gardés ; sans fichier il reçoit la
        principale, les autres versions et les corrections du son hors SoundCloud ; avec un fichier il garde sa
        principale, ses corrections et ses versions, et les fichiers du son hors SoundCloud deviennent ses autres
        versions sauf ceux déjà cités, leurs données de version et corrections (versions.give, après demote de la
        principale du hors-sc) suivant leurs fichiers ; notes mises bout à bout ; listes unies ; cover du hors-sc
        reprise seulement si la cible n'a ni cover ni vrai artwork SoundCloud ; un son SoundCloud qui ne serait pas
        dans ta liste (like hors playlist, sans fichier) devient ajouté à la main (`manual`) pour y rester."""
    s = copy.deepcopy(src)
    d = copy.deepcopy(dst) if dst is not None else None
    if d is None:
        e = build_entry(raw, s, cfg, link_info)
        e.pop("hors_sc", None)
        e.pop("source_url", None)
        e["id"] = raw["id"]
        if "title" not in raw:  # son SoundCloud indisponible : il prend quand même son id et son statut
            e.update(_no_acq(), name=f"(indisponible) #{raw['id']}", artist="", title=f"(indisponible) #{raw['id']}",
                     url=raw.get("permalink_url"))
        e["manual"], e["manual_at"] = True, s.get("manual_at") or now_iso()
        e["removed"] = False
        if raw.get("artwork_url"):  # vrai artwork SoundCloud seulement (pas l'avatar uploader mis par build_entry)
            e["cover_path"] = None
        e["mirror"] = dict(s.get("mirror") or {})
        e["twin_ok"] = [i for i in dict.fromkeys(e.get("twin_ok") or []) if i not in (s["id"], e["id"])]
        versions.prune(e)
        return e
    e = build_entry(raw, d, cfg, link_info)
    e.pop("hors_sc", None)
    e.pop("source_url", None)
    e["playlists"] = list(d.get("playlists") or [])
    e["liked_at"] = d.get("liked_at")
    e["removed"] = d.get("removed", False)
    e["mirror"] = dict(d.get("mirror") or {})
    src_main = s.get("local_path")
    src_files = [p for p in [src_main, *(s.get("alt_paths") or [])] if p]
    if not d.get("local_path"):
        if src_main:
            e["local_path"], e["match"], e["file"] = src_main, s.get("match"), s.get("file")
        e["alt_paths"] = _union_paths(e.get("alt_paths"), s.get("alt_paths"))
        for p in src_files:
            versions.give(s, e, p)
        data = ((e.get("version_data") or {}).get(norm_path(src_main)) or {}) if src_main else {}
        if src_main and (data.get("grid") or data.get("key")):
            versions.promote(e, src_main)
        elif src_main:
            e["key_manual"], e["grid_manual"] = s.get("key_manual"), s.get("grid_manual")
        _mirror_paths(e, s.get("mirror"), src_files)
    else:
        versions.demote(s, src_main)  # les corrections de la principale du hors-sc passent dans sa fiche de version
        cited = {norm_path(p) for p in [d.get("local_path"), *(d.get("alt_paths") or []),
                                        *(d.get("alt_rejected") or []), *(d.get("replaced_files") or [])] if p}
        added = []
        for p in src_files:
            if norm_path(p) in cited or any(norm_path(a) == norm_path(p) for a in added):
                continue
            added.append(p)
        e["alt_paths"] = [*(e.get("alt_paths") or []), *added]
        kept = {norm_path(p) for p in [e.get("local_path"), *(e.get("alt_paths") or [])] if p}
        for p in src_files:  # données de version des fichiers repris ou déjà cités par la cible (celles de la cible priment)
            if norm_path(p) in kept:
                versions.give(s, e, p)
        _mirror_paths(e, s.get("mirror"), added)
    a, b = e.get("notes") or "", s.get("notes") or ""
    e["notes"] = "\n\n".join(x for x in (a, b) if x)
    for k in ("alt_rejected", "replaced_files", "not_dup"):
        e[k] = _union_paths(e.get(k), s.get(k))
    e["twin_ok"] = [i for i in dict.fromkeys([*(e.get("twin_ok") or []), *(s.get("twin_ok") or [])])
                    if i not in (s["id"], e["id"])]
    if not e.get("cover_path") and not raw.get("artwork_url") and s.get("cover_path"):
        e["cover_path"] = s["cover_path"]  # ni cover cible ni vrai artwork SoundCloud (avatar uploader non compté)
    if not in_scope(e):  # like SoundCloud hors playlist, sans fichier : le son fusionné reste dans ta liste
        e["manual"], e["manual_at"] = True, e.get("manual_at") or now_iso()
    versions.prune(e)
    return e


def _remap_twins(lib: dict, old_id: int, new_id: int) -> None:
    """Les « Pas un doublon » (`twin_ok`) des autres sons qui citaient `old_id` citent désormais `new_id`, sans
    doublon (ordre gardé)."""
    for o in lib["tracks"]:
        ids = o.get("twin_ok") or []
        if old_id not in ids:
            continue
        out = []
        for i in ids:
            j = new_id if i == old_id else i
            if j not in out:
                out.append(j)
        o["twin_ok"] = out


def _link_info(src: dict, dst: dict | None, entry: dict, raw: dict) -> dict:
    """Ce que l'aperçu (et la réponse de l'action) dit d'une liaison : cas (« absent » ou « fusion »), noms avant et
    après, fichiers et versions résultants, ce qui change et ce qui est gardé (listes de phrases, pour l'interface).
    `raw` : la fiche SoundCloud, pour distinguer son vrai artwork de l'avatar de l'uploader que build_entry met dans
    `artwork_url` par défaut."""
    src_name, entry_name = _display(src), _display(entry)
    dst_name = _display(dst) if dst is not None else None
    real_art = bool(raw.get("artwork_url"))
    files = [p for p in [entry.get("local_path"), *(entry.get("alt_paths") or [])] if p]
    vers = versions.of(entry) if entry.get("local_path") else versions.others(entry)
    changes, kept = [], []
    if dst is None:
        changes.append(f"id : {src['id']} → {entry['id']}")
        changes.append(f"fiche : « {src_name} » → « {entry_name} » (vient de SoundCloud)")
        changes.append("le tag « hors SoundCloud » disparaît : ajouté à la main"
                       + (" (hors playlists)" if not entry.get("playlists")
                          else f" (playlists : {', '.join(entry['playlists'])})"))
        if src.get("source_url"):
            changes.append(f"lien : page SoundCloud à la place du lien d'origine ({src['source_url']})")
        if src_files := [p for p in [src.get("local_path"), *(src.get("alt_paths") or [])] if p]:
            kept.append(f"fichiers et versions : {len(src_files)} ({', '.join(Path(p).name for p in src_files)})")
        if entry.get("version_data") or entry.get("key_manual") or entry.get("grid_manual"):
            kept.append("noms de mix, grilles et tonalités corrigés")
        if entry.get("notes"):
            kept.append(f"notes : {entry['notes']}")
        if src.get("cover_path"):
            if entry.get("cover_path") and norm_path(entry["cover_path"]) == norm_path(src["cover_path"]):
                kept.append(f"cover : {Path(entry['cover_path']).name}")
            elif real_art:
                changes.append("cover : artwork SoundCloud à la place de la copie (l'ancienne copie reste sur le disque)")
    else:
        changes.append(f"fusion : « {src_name} » (id {src['id']}) dans « {dst_name} » (id {entry['id']}) ; "
                       "le son hors SoundCloud quitte ta liste")
        changes.append(f"fiche : celle de SoundCloud (« {entry_name} »)")
        dst_main, src_main = dst.get("local_path"), src.get("local_path")
        dst_files = {norm_path(p) for p in [dst_main, *(dst.get("alt_paths") or [])] if p}
        if dst_main:
            kept.append(f"fichier principal du son SoundCloud gardé : {Path(dst_main).name}")
        elif src_main:
            changes.append(f"fichier principal : {Path(src_main).name} repris du son hors SoundCloud")
        added = [p for p in (entry.get("alt_paths") or []) if norm_path(p) not in dst_files]
        if added:
            changes.append(f"autres versions ajoutées : {len(added)} ({', '.join(Path(p).name for p in added)})")
        skipped = [p for p in [src_main, *(src.get("alt_paths") or [])] if p and norm_path(p) in dst_files]
        if skipped:
            kept.append(f"fichiers déjà cités par le son SoundCloud : {', '.join(Path(p).name for p in skipped)}")
        if src.get("notes"):
            changes.append("notes : celles du son hors SoundCloud ajoutées à la suite" if dst.get("notes")
                           else "notes : reprises du son hors SoundCloud")
        if entry.get("notes") and (src.get("notes") or dst.get("notes")):
            kept.append(f"notes : {entry['notes']}")
        if dst.get("cover_path") and entry.get("cover_path") and norm_path(entry["cover_path"]) == norm_path(dst["cover_path"]):
            kept.append(f"cover du son SoundCloud gardée : {Path(entry['cover_path']).name}")
        elif entry.get("cover_path") and src.get("cover_path") and norm_path(entry["cover_path"]) == norm_path(src["cover_path"]):
            changes.append(f"cover : {Path(entry['cover_path']).name} reprise du son hors SoundCloud "
                           "(SoundCloud n'en fournit pas)")
        elif src.get("cover_path") and not dst.get("cover_path") and real_art:
            changes.append("cover : artwork SoundCloud (la cover copiée du son hors SoundCloud n'est pas reprise et "
                           "reste sur le disque)")
        if files:
            kept.append(f"fichiers après fusion : {len(files)} ({', '.join(Path(p).name for p in files)})")
        if entry.get("version_data") or entry.get("key_manual") or entry.get("grid_manual"):
            kept.append("noms de mix, grilles et tonalités corrigés rattachés à leurs fichiers")
    return {
        "case": "absent" if dst is None else "merge",
        "id": src["id"],
        "new_id": entry["id"],
        "from": {"id": src["id"], "artist": src.get("artist"), "title": src.get("title"), "name": src_name,
                 "source_url": src.get("source_url")},
        "into": None if dst is None else {"id": dst["id"], "artist": dst.get("artist"), "title": dst.get("title"),
                                          "name": dst_name},
        "to": {"id": entry["id"], "artist": entry.get("artist"), "title": entry.get("title"), "name": entry_name,
               "url": entry.get("url"), "playlists": list(entry.get("playlists") or []),
               "manual": bool(entry.get("manual")), "artwork_url": entry.get("artwork_url")},
        "notes": entry.get("notes") or "",
        "cover_path": entry.get("cover_path"),
        "files": [{"path": p, "name": Path(p).name} for p in files],
        "versions": [{"path": v["path"], "name": v["name"], "main": v["main"]} for v in vers],
        "changes": changes,
        "kept": kept,
    }


def _frozen_link_info(cache: dict, session):
    """`link_info` pour recalculer une fiche sous LOCK sans jamais ouvrir de réseau : seulement ce que l'analyse
    hors verrou a déjà mis dans `cache`. Un lien qui devrait être visité sans y être (changé entre-temps) est
    refusé avec un message clair, sans toucher au cache."""
    def link_info(url):
        direct = service_of(url)
        smart = is_smart(url)
        if (direct and direct["kind"] != "gate" and not smart) or (not direct and not smart):
            return inspect_link(url, cache, session)  # ce lien ne visite jamais le réseau
        c = cache.get(url)
        ttl = LINK_TTL["gate" if direct else "smart"]
        if not c or c.get("v") != LINK_VERSION or time.time() - c.get("ts", 0) >= ttl:
            raise ApiError("Le lien a changé entre-temps : rouvre la liaison")
        return c  # déjà analysé hors du verrou : renvoyé tel quel, aucun réseau sous le verrou
    return link_info


def api_link_sc(body: dict) -> dict:
    """{id, sc_id? | url?, preview?: true} : lie un son hors SoundCloud à un son SoundCloud (son SoundCloud donné par
    son id `sc_id` ou par le lien `url` de sa page). L'aperçu (défaut) ne touche à rien — ni library.json, ni
    links.json, ni aucun fichier — même pendant une synchro : il dit lequel des deux cas s'applique (« absent » : le
    son SoundCloud n'est pas dans la bibliothèque ; « fusion » : il y est déjà), la fiche avant et après, ce qui
    change et ce qui est gardé. {preview: false} recalcule tout sous le verrou, refusé pendant une synchro ou si le
    son n'est pas un son hors SoundCloud, si le son SoundCloud est introuvable ou si le lien n'est pas celui d'un
    son ; le son SoundCloud et l'analyse des liens de sa fiche (réseau éventuel) sont lus hors du verrou, dans une
    copie du cache links.json ; sous le verrou, la fiche est recalculée avec ces seules analyses en cache (aucun
    réseau : un lien changé entre-temps est refusé avec un message clair), et links.json n'est écrit sous LOCK
    qu'après le succès de la liaison (jamais en aperçu ni en cas de refus). Le Journal note la liaison. Renvoie
    {preview: true, …} ou {ok: true, preview: false, case, from, into, to, files, versions, notes, changes, kept,
    track} (`track` : track_view du son lié). Voir le docstring du module pour ce qui est gardé, fusionné ou
    refusé."""
    preview = body.get("preview", True) is not False
    if not preview:
        require_idle()
    try:
        src_id = int(body["id"])
    except (KeyError, TypeError, ValueError):
        raise ApiError("Son hors SoundCloud invalide")
    with LOCK:
        src0 = find_track(load_lib(), src_id)
        if not src0.get("hors_sc"):
            raise ApiError("Ce son n'est pas un son hors SoundCloud")
    cfg = load_config()
    sc = SoundCloud()
    if body.get("url"):
        raw = _resolve_track(sc, str(body["url"]))
    elif body.get("sc_id") is not None:
        try:
            sid = int(body["sc_id"])
        except (TypeError, ValueError):
            raise ApiError("Son SoundCloud invalide")
        r = sc.get("/tracks", ids=str(sid))
        r.raise_for_status()
        data = r.json()
        raw = next((x for x in (data if isinstance(data, list) else [data])
                    if isinstance(x, dict) and x.get("id") == sid), None)
        if not raw:
            raise ApiError("Son introuvable sur SoundCloud")
    else:
        raise ApiError("Choisis un son SoundCloud, ou colle son lien")
    with LOCK:
        lib0 = load_lib()
        src0 = find_track(lib0, src_id)
        if not src0.get("hors_sc"):
            raise ApiError("Ce son n'est pas un son hors SoundCloud")
        dst0 = next((x for x in lib0["tracks"] if x["id"] == raw["id"]), None)
    cache = read_json(LINKS_PATH, {})
    link_info = lambda u: inspect_link(u, cache, sc.s)  # noqa: E731
    if preview:
        entry0 = _link_entry(raw, src0, dst0, cfg, link_info)  # hors du verrou : réseau éventuel de la fiche
        return {"preview": True, **_link_info(src0, dst0, entry0, raw)}
    _link_entry(raw, src0, dst0, cfg, link_info)  # remplit le cache des liens hors du verrou (rien n'est écrit)
    with LOCK:
        require_idle()  # sous le verrou : une synchro ne peut pas démarrer entre ce contrôle et l'écriture
        lib = load_lib()
        src = find_track(lib, src_id)
        if not src.get("hors_sc"):
            raise ApiError("Ce son n'est pas un son hors SoundCloud")
        dst = next((x for x in lib["tracks"] if x["id"] == raw["id"]), None)
        # recalculé sur la bibliothèque du moment ; les analyses de liens viennent du cache : aucun réseau ici
        entry = _link_entry(raw, src, dst, cfg, _frozen_link_info(cache, sc.s))
        info = _link_info(src, dst, entry, raw)
        if dst is None:
            lib["tracks"] = [entry if x is src else x for x in lib["tracks"]]
        else:
            lib["tracks"] = [entry if x is dst else x for x in lib["tracks"] if x is not src]
        _remap_twins(lib, src_id, entry["id"])
        _after_change(lib, cfg, entry)  # tags, dossier AIFF, derive, enregistrement, rekordbox.xml, analyse
    _save_links(cache)  # la liaison a réussi : le cache des liens est écrit (sous LOCK), jamais en aperçu
    files = [p for p in [entry.get("local_path"), *(entry.get("alt_paths") or [])] if p]
    if info["case"] == "absent":
        log(f"Son hors SoundCloud lié à SoundCloud : « {info['from']['name']} » (id {src_id} → {entry['id']}, fiche "
            f"SoundCloud, ajouté à la main" + (f", {len(files)} fichier(s) conservé(s)" if files else "") + ")")
    else:
        log(f"Son hors SoundCloud lié à SoundCloud : « {info['from']['name']} » (id {src_id}) fusionné dans « "
            f"{info['to']['name']} » (id {entry['id']}" + (f", {len(files)} fichier(s) au total" if files else "") + ")")
    view = track_view(entry, cfg)  # enregistré : hors du verrou
    return {"ok": True, "preview": False, "track": view, **info}
