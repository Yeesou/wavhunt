"""Versions d'un son : leur ordre, leur nom de mix et leur nom affiché.

Module pur : ni réseau ni écriture, il ne lit que des noms (titre et artiste du son, noms de ses fichiers).
library.json reste la source de vérité sur les fichiers : local_path (version principale), puis alt_paths (autres
versions), dans cet ordre. La liste des sons (une ligne par version : api.track_view les renvoie avec leur fichier,
leur durée, leur tonalité et leur BPM), le lecteur, rekordbox.xml et le tag titre écrit dans les fichiers (et leurs
copies AIFF) prennent leur nom ici, pour qu'une version porte le même nom partout. Un son sans fichier principal
(disparu, ou pris par un autre son) n'a plus de version principale (of) mais garde ses autres versions (others) : la
liste, rekordbox.xml, les tags et le dossier AIFF les prennent (of(t) or others(t)), jusqu'à ce que la synchro en
promeuve une ou qu'on en fasse la principale.

Nom affiché :
  - la version principale porte le titre du son tel quel (un son à une seule version garde donc son nom) ;
  - une autre version dont le mix est connu porte « Titre (Nom du mix) » ;
  - une autre version à nommer porte le nom de son fichier sans l'artiste.
Devinette du mix : le dernier groupe entre parenthèses ou crochets du nom du fichier, en écartant un numéro de copie
(« (2) »), un groupe déjà présent dans le titre du son (sans tenir compte de la casse ni des accents) et les mentions
de téléchargement (« [FREE DL] », « [OUT NOW] »… : même règle que matching.clean_title). À défaut, la principale est
« Original Mix » (jamais affiché, puisqu'elle porte le titre nu) et les autres sont à nommer.

Nom du mix saisi (fiche, section « Versions » : api.api_version_mix → set_mix) : il remplace la devinette partout
(liste, lecteur, rekordbox.xml, tag titre, copies AIFF) ; un nom vide la fait revenir. Refusé si le fichier n'est ni
la principale ni une autre version du son (comparé avec norm_path : casse, chemin relatif) et pendant une synchro.
Le tag titre déjà écrit dans le fichier et sa copie AIFF ne suit que s'il vaut l'ancien nom affiché (écrit par
Wavhunt) : un titre mis par l'utilisateur reste (api._retitle_version → tags.retitle, selon les réglages « taguer
les fichiers » et dossier AIFF tenu à jour). C'est un choix de l'utilisateur, pas un cache : library.json le garde
dans la table des données de version du son, `version_data` = {norm_path(fichier): {"mix": …, "grid": …, "key": …}}
(typed_mix, typed_grid, typed_key ; un autre nom que la liste « versions » calculée par api.annotate_keys pour
l'interface). La grille calée à la main et la tonalité corrigée d'une version autre que la principale y sont rangées,
attachées à leur fichier ; celles de la principale restent dans les champs `grid_manual` et `key_manual`, et changent
de place avec elle (demote / promote) pour rester attachées au bon fichier.
  - Gardé : l'entrée d'un fichier encore principal ou autre version du son, même introuvable (disque débranché, délai
    de grâce de la synchro). « Principale » ne change rien : chaque fichier garde son nom.
  - Suivi : fichier déplacé ou renommé (sync.remap_paths → follow_moves) ; fichier lié à un autre son, ou dont les
    versions passent au son gardé (« Prendre » de l'écran Doublons) : l'entrée va avec lui (give).
  - Purgé (prune), seulement les entrées réellement mortes : fichier sorti des versions (« Ce n'est pas une
    version… », remix sorti : api._unfile_version, après un aperçu qui annonce le nom perdu), mis de côté (écran
    Doublons), remplacé ou délié, oublié par la synchro (disparu, dossier présent ; principal disparu remplacé par
    un autre fichier pendant le délai de grâce), supprimé par le nettoyage des fichiers non liés.
  - Reconstruit depuis SoundCloud (library.build_entry) : la table est reprise telle quelle.
  - Limite connue : une version renommée sur le disque avant d'avoir été analysée (ou analyse coupée) n'a pas
    d'empreinte dans keys.json, donc sync.find_moved ne la retrouve pas ; elle revient comme fichier non lié et son nom
    de mix est perdu, comme ses autres références (correspondance AIFF, fichier ignoré…). Un fichier déplacé sous le
    même nom est suivi.

Remixes rangés comme versions (remix_credit, misfiled_remixes) : un remix est un autre son, jamais une version.
  - Sélectionnée : une autre version dont le nom de fichier porte un crédit de remix (un groupe entre parenthèses ou
    crochets qui se termine par « Remix ») absent du titre du son et du nom de son fichier principal.
  - Protégés : la version principale (jamais sélectionnée), et un crédit déjà dans le titre (« Fugue 451 (Von Bikräv
    Remix) ») ou dans le nom du fichier principal, sans tenir compte de la casse ni des accents.
  - Pas repéré : un edit d'un autre DJ, sans le mot « Remix » (retiré à la main depuis la fiche).
Une seule règle, remix_credit : misfiled_remixes la passe sur les autres versions de chaque son pour l'aperçu et
l'action de api.api_unfile_remixes (refusée pendant une synchro ; les fichiers sortent de alt_paths vers alt_rejected,
aucun fichier n'est touché), et sync.reconcile_local l'applique à chaque fichier libre avant de le ranger comme
version : il ne range jamais un tel fichier comme version."""
from __future__ import annotations

import re
import unicodedata
from pathlib import Path

from .core import norm_path
from .matching import is_free_mention

ORIGINAL_MIX = "Original Mix"
GUESSED, UNNAMED, NAMED = "guessed", "unnamed", "named"  # mix deviné / à nommer / saisi par toi
MIX_MAX = 80  # caractères d'un nom de mix saisi (seule définition : api.api_library le donne au champ de la fiche)

_GROUP = re.compile(r"\(([^()\[\]]*)\)|\[([^()\[\]]*)\]")  # (…) ou […], sans imbrication
_WRAPPED = re.compile(r"^\((.*)\)$|^\[(.*)\]$")            # « (No Predrop) » saisi avec ses parenthèses
_COPY = re.compile(r"\d+")                                 # « (2) » : numéro d'une copie
_REMIX = re.compile(r"(?<!\w)remix$", re.I)                # « (Ikkhi Remix) » : crédit de remix


def _comparable(s: str) -> str:
    """Pour comparer deux textes : sans casse ni accents (« Bikräv » = « Bikrav »), espaces simples."""
    s = "".join(c for c in unicodedata.normalize("NFKD", s) if not unicodedata.combining(c))
    return " ".join(s.casefold().split())


def _in(part: str, text: str) -> bool:
    """`part` figure dans `text` en mots entiers (« Edit » n'est pas dans « Credit »)."""
    return bool(re.search(rf"(?<!\w){re.escape(_comparable(part))}(?!\w)", _comparable(text)))


def guess_mix(path: str, title: str | None) -> str | None:
    """Nom du mix deviné depuis le nom du fichier : son dernier groupe entre parenthèses ou crochets, sauf un numéro
    de copie (« (2) »), un groupe déjà présent dans le titre du son ou une mention de téléchargement (« [FREE DL] »).
    None : rien à deviner."""
    groups = [" ".join((a or b).split()) for a, b in _GROUP.findall(Path(path).stem)]
    groups = [g for g in groups
              if g and not _COPY.fullmatch(g) and not is_free_mention(g) and not _in(g, title or "")]
    return groups[-1] if groups else None


def _strip_artist(stem: str, artist: str | None) -> str:
    return re.sub(rf"^{re.escape(artist)}\s*-\s*", "", stem, flags=re.I) if artist else stem


def typed_mix(t: dict, path) -> str | None:
    """Nom du mix saisi pour le fichier `path` du son `t` (table version_data, même écrit autrement : casse, chemin
    relatif). None : pas de nom saisi."""
    return ((t.get("version_data") or {}).get(norm_path(path)) or {}).get("mix")


def typed_grid(t: dict, path) -> dict | None:
    """Grille calée à la main pour le fichier `path` du son `t`, quand il est une autre version que la principale
    (table version_data, même écrit autrement : casse, chemin relatif). None : pas de grille à la main ici."""
    return ((t.get("version_data") or {}).get(norm_path(path)) or {}).get("grid")


def typed_key(t: dict, path) -> str | None:
    """Tonalité corrigée à la main pour le fichier `path` du son `t`, quand il est une autre version que la principale
    (table version_data, même écrit autrement : casse, chemin relatif). None : pas de correction ici."""
    return ((t.get("version_data") or {}).get(norm_path(path)) or {}).get("key")


def _set_data(t: dict, path, field: str, value) -> bool:
    """Range (ou retire si `value` est vide) le champ `field` de la fiche de version du fichier `path` du son `t`.
    False (et rien ne change) : ce fichier n'est ni la principale ni une autre version de ce son."""
    if not path or norm_path(path) not in _files(t):
        return False
    k = norm_path(path)
    data = dict(t.get("version_data") or {})
    entry = {f: v for f, v in (data.get(k) or {}).items() if f != field}
    if value:
        entry[field] = value
    if entry:
        data[k] = entry
    else:
        data.pop(k, None)
    t["version_data"] = data
    return True


def is_main(t: dict, path) -> bool:
    """`path` est-il la version principale du son `t` (même écrit autrement : casse, chemin relatif) ? False quand le
    son n'a pas de fichier principal : une autre version reste une autre version, même sans principale."""
    return bool(path and t.get("local_path") and norm_path(path) == norm_path(t["local_path"]))


def demote(t: dict, path) -> None:
    """Le fichier `path` cesse d'être la principale du son `t` (échange, promotion, liaison d'un autre fichier) : ses
    corrections (grille calée à la main et tonalité corrigée) passent dans sa fiche de version, pour rester attachées
    à ce fichier. Sans effet si `path` n'est pas la principale du moment."""
    if not is_main(t, path):
        return
    k = norm_path(path)
    g = (t.get("grid_manual") or None)
    g = g if g and g.get("file") == k else None
    key = t.get("key_manual") or None
    if g or key:
        data = dict(t.get("version_data") or {})
        entry = dict(data.get(k) or {})
        if g:
            entry["grid"] = g
        if key:
            entry["key"] = key
        data[k] = entry
        t["version_data"] = data
    t["grid_manual"], t["key_manual"] = None, None


def promote(t: dict, path) -> None:
    """Le fichier `path` devient la principale du son `t` : ses corrections quittent sa fiche de version et prennent
    les champs de la principale (grid_manual, key_manual). Sans effet si `path` n'est pas (encore) la principale."""
    if not is_main(t, path):
        return
    k = norm_path(path)
    data = dict(t.get("version_data") or {})
    entry = dict(data.get(k) or {})
    g, key = entry.pop("grid", None), entry.pop("key", None)
    if entry:
        data[k] = entry
    else:
        data.pop(k, None)
    t["version_data"] = data
    t["grid_manual"] = g or None
    t["key_manual"] = key or None


def _version(t: dict, path: str, main: bool) -> dict:
    title = t.get("title") or ""
    in_name = guess_mix(path, title)                    # le mix lu dans le nom du fichier
    guess = in_name or (ORIGINAL_MIX if main else None)  # la devinette, ce que remet un nom vide
    typed = typed_mix(t, path)
    mix = typed or guess
    if main:
        name = t.get("title")
    elif mix and title:
        name = f"{title} ({mix})"
    else:  # à nommer (ou son sans titre) : le nom du fichier
        name = _strip_artist(Path(path).stem, t.get("artist"))
    return {"path": path, "main": main, "mix": mix, "state": NAMED if typed else GUESSED if mix else UNNAMED,
            "guess": guess, "name": name, "mix_default": main and not in_name and not typed}


def of(t: dict) -> list[dict]:
    """Les versions du son `t`, la principale d'abord : {"path", "main", "mix", "state", "guess", "name",
    "mix_default"}. `mix` : le nom saisi s'il y en a un (state "named"), sinon la devinette (`guess`, state
    "guessed"), sinon None (à nommer, state "unnamed"). mix_default : le mix est l'« Original Mix » par défaut de la
    principale, ni saisi ni dans le nom de son fichier (la liste ne le cherche pas : il n'est affiché nulle part).
    Sans fichier principal : aucune (voir others)."""
    if not t.get("local_path"):
        return []
    return [_version(t, t["local_path"], True)] + others(t)


def others(t: dict) -> list[dict]:
    """Les autres versions du son `t` (alt_paths), nommées comme dans of(), même quand il n'a plus de fichier
    principal (disparu, ou pris par un autre son) : la liste, rekordbox.xml, les tags et le dossier AIFF les gardent
    (of(t) or others(t)) jusqu'à ce que la synchro en promeuve une ou qu'on en fasse la principale."""
    return [_version(t, a, False) for a in t.get("alt_paths") or []]


def _files(t: dict) -> set[str]:
    """Fichiers (norm_path) des versions de `t` : le principal et les autres versions, présents ou non."""
    return {norm_path(p) for p in [t.get("local_path"), *(t.get("alt_paths") or [])] if p}


def clean_mix(mix) -> str:
    """Nom de mix saisi, nettoyé : espaces en trop, parenthèses ou crochets autour (« (No Predrop) »), longueur."""
    s = " ".join(str(mix or "").split())
    m = _WRAPPED.match(s)
    return " ".join((m.group(1) or m.group(2) or "").split())[:MIX_MAX] if m else s[:MIX_MAX]


def set_mix(t: dict, path, mix) -> bool:
    """Retient `mix` comme nom du mix de la version du son `t` dont le fichier est `path` (même écrit autrement :
    casse, chemin relatif). Un nom vide l'oublie : la devinette reprend. False (et rien ne change) : ce fichier n'est
    ni la principale ni une autre version de ce son."""
    if not path or norm_path(path) not in _files(t):
        return False
    k, mix = norm_path(path), clean_mix(mix)
    return _set_data(t, k, "mix", mix)


def set_grid(t: dict, path, grid: dict | None) -> bool:
    """Retient (ou oublie si None) la grille calée à la main de la version du son `t` dont le fichier est `path` (même
    écrit autrement : casse, chemin relatif). False (et rien ne change) : ce fichier n'est ni la principale ni une
    autre version de ce son."""
    if not path or norm_path(path) not in _files(t):
        return False
    g = None
    if grid:
        g = {**grid, "file": norm_path(path)}
    return _set_data(t, path, "grid", g)


def set_key(t: dict, path, camelot: str | None) -> bool:
    """Retient (ou oublie si None) la tonalité corrigée à la main de la version du son `t` dont le fichier est `path`
    (même écrit autrement : casse, chemin relatif). False (et rien ne change) : ce fichier n'est ni la principale ni
    une autre version de ce son."""
    if not path or norm_path(path) not in _files(t):
        return False
    return _set_data(t, path, "key", camelot or None)


def prune(t: dict) -> int:
    """Retire les données de version devenues mortes : celles d'un fichier qui n'est plus ni la principale ni une
    autre version de `t` (sorti des versions, mis de côté, remplacé, délié, disparu). Celles d'une version encore
    citée sont gardées, même si son fichier est introuvable (disque débranché). Renvoie le nombre d'entrées retirées."""
    data = t.get("version_data") or {}
    files = _files(t)
    keep = {k: v for k, v in data.items() if k in files and v}
    if len(keep) != len(data):
        t["version_data"] = keep
    return len(data) - len(keep)


def give(giver: dict, taker: dict | None, path) -> None:
    """Le fichier `path` passe du son `giver` au son `taker` (liaison à un autre son, « Prendre » de l'écran
    Doublons) : ses données de version le suivent, sauf si `taker` en a déjà pour ce fichier. `taker` None : elles
    sont oubliées."""
    k = norm_path(path)
    data = giver.get("version_data") or {}
    if k not in data:
        return
    giver["version_data"] = {x: v for x, v in data.items() if x != k}
    if taker is not None and k not in (taker.get("version_data") or {}):
        taker["version_data"] = {**(taker.get("version_data") or {}), k: data[k]}


def follow_moves(t: dict, moved: dict) -> None:
    """Fichiers déplacés ou renommés ({norm_path(ancien): nouveau chemin}, sync.find_moved) : leurs données de
    version suivent (grille et tonalité attachées au fichier). Rien n'est écrasé si le nouveau chemin a déjà les
    siennes."""
    data = t.get("version_data") or {}
    if not any(k in moved for k in data):
        return
    out = {k: v for k, v in data.items() if k not in moved}
    for k, v in data.items():
        if k in moved:
            nk = norm_path(moved[k])
            g = v.get("grid")
            if isinstance(g, dict) and g.get("file") == k:
                v = {**v, "grid": {**g, "file": nk}}
            out.setdefault(nk, v)
    t["version_data"] = out


def find(t: dict, path) -> dict | None:
    """La version du son `t` dont le fichier est `path` (même écrit autrement : casse, chemin relatif), telle que of()
    la donne ; sans fichier principal, parmi others(). None : ce fichier n'est pas une version de ce son."""
    if not path:
        return None
    k = norm_path(path)
    return next((v for v in of(t) or others(t) if norm_path(v["path"]) == k), None)


def name_of(t: dict, path) -> str | None:
    """Nom affiché de la version du son `t` dont le fichier est `path` (voir find). None : ce fichier n'est pas une
    version de ce son."""
    v = find(t, path)
    return v["name"] if v else None


def remix_credit(t: dict, path) -> str | None:
    """Crédit de remix (« Ikkhi Remix ») que porte le nom du fichier `path` et que le son `t` n'a pas : un groupe
    entre parenthèses ou crochets qui se termine par « Remix », absent du titre du son et du nom de son fichier
    principal. Ce fichier est alors un autre son, jamais une version de `t`. None : pas de tel crédit."""
    main = Path(t["local_path"]).stem if t.get("local_path") else ""
    for a, b in _GROUP.findall(Path(path).stem):
        g = " ".join((a or b).split())
        if _REMIX.search(g) and not _in(g, t.get("title") or "") and not _in(g, main):
            return g
    return None


def misfiled_remixes(tracks: list[dict]) -> list[dict]:
    """Remixes rangés comme versions : les autres versions (alt_paths) dont le nom porte un crédit de remix absent
    du son (remix_credit). [{"id", "title", "artist", "path", "credit"}], dans l'ordre de la bibliothèque. La même
    sélection sert à l'aperçu, à l'action qui les sort des versions, et à la synchro qui ne les rattache plus."""
    return [{"id": t["id"], "title": t.get("title"), "artist": t.get("artist"), "path": p, "credit": c}
            for t in tracks if t.get("local_path") for p in t.get("alt_paths") or [] if (c := remix_credit(t, p))]
