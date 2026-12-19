"""Versions d'un son : leur ordre, leur nom de mix et leur nom affiché.

Module pur : ni réseau ni écriture, il ne lit que des noms (titre et artiste du son, noms de ses fichiers).
library.json reste la source de vérité sur les fichiers : local_path (version principale), puis alt_paths (autres
versions), dans cet ordre. La liste des sons (une ligne par version : api.track_view les renvoie avec leur fichier,
leur durée, leur tonalité et leur BPM), le lecteur, rekordbox.xml et le tag titre écrit dans les fichiers (et leurs
copies AIFF) prennent leur nom ici, pour qu'une version porte le même nom partout. Un son sans fichier principal
(disparu, ou pris par un autre son) n'a aucune version pour rekordbox.xml et les tags (of) ; la liste montre quand
même ses autres versions (others), jusqu'à ce que la synchro en promeuve une.

Nom affiché :
  - la version principale porte le titre du son tel quel (un son à une seule version garde donc son nom) ;
  - une autre version dont le mix est connu porte « Titre (Nom du mix) » ;
  - une autre version à nommer porte le nom de son fichier sans l'artiste.
Devinette du mix : le dernier groupe entre parenthèses ou crochets du nom du fichier, en écartant un numéro de copie
(« (2) »), un groupe déjà présent dans le titre du son (sans tenir compte de la casse ni des accents) et les mentions
de téléchargement (« [FREE DL] », « [OUT NOW] »… : même règle que matching.clean_title). À défaut, la principale est
« Original Mix » (jamais affiché, puisqu'elle porte le titre nu) et les autres sont à nommer.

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
GUESSED, UNNAMED = "guessed", "unnamed"  # mix deviné / à nommer

_GROUP = re.compile(r"\(([^()\[\]]*)\)|\[([^()\[\]]*)\]")  # (…) ou […], sans imbrication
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


def _version(t: dict, path: str, main: bool) -> dict:
    title = t.get("title") or ""
    guessed = guess_mix(path, title)
    mix = guessed or (ORIGINAL_MIX if main else None)
    if main:
        name = t.get("title")
    elif mix and title:
        name = f"{title} ({mix})"
    else:  # à nommer (ou son sans titre) : le nom du fichier
        name = _strip_artist(Path(path).stem, t.get("artist"))
    return {"path": path, "main": main, "mix": mix, "state": GUESSED if mix else UNNAMED, "name": name,
            "mix_default": main and not guessed}


def of(t: dict) -> list[dict]:
    """Les versions du son `t`, la principale d'abord : {"path", "main", "mix", "state", "name", "mix_default"}.
    mix_default : le mix est l'« Original Mix » par défaut de la principale, absent du nom de son fichier (la liste
    ne le cherche pas : il n'est affiché nulle part). Sans fichier principal : aucune (voir others)."""
    if not t.get("local_path"):
        return []
    return [_version(t, t["local_path"], True)] + others(t)


def others(t: dict) -> list[dict]:
    """Les autres versions du son `t` (alt_paths), nommées comme dans of(), même quand il n'a plus de fichier
    principal (disparu, ou pris par un autre son) : la liste leur garde leur ligne jusqu'à ce que la synchro en
    promeuve une. rekordbox.xml et les tags ne prennent que of()."""
    return [_version(t, a, False) for a in t.get("alt_paths") or []]


def name_of(t: dict, path) -> str | None:
    """Nom affiché de la version du son `t` dont le fichier est `path` (même écrit autrement : casse, chemin
    relatif). None : ce fichier n'est pas une version de ce son."""
    k = norm_path(path)
    return next((v["name"] for v in of(t) if norm_path(v["path"]) == k), None)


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
