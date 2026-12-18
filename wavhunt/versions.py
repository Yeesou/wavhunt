"""Versions d'un son : leur ordre, leur nom de mix et leur nom affiché.

Module pur : ni réseau ni écriture, il ne lit que des noms (titre et artiste du son, noms de ses fichiers).
library.json reste la source de vérité sur les fichiers : local_path (version principale), puis alt_paths (autres
versions), dans cet ordre. rekordbox.xml et le tag titre écrit dans les fichiers (et leurs copies AIFF) prennent leur
nom ici, pour qu'une version porte le même nom partout.

Nom affiché :
  - la version principale porte le titre du son tel quel (un son à une seule version garde donc son nom) ;
  - une autre version dont le mix est connu porte « Titre (Nom du mix) » ;
  - une autre version à nommer porte le nom de son fichier sans l'artiste.
Devinette du mix : le dernier groupe entre parenthèses ou crochets du nom du fichier, en écartant un numéro de copie
(« (2) »), un groupe déjà présent dans le titre du son (sans tenir compte de la casse ni des accents) et les mentions
de téléchargement (« [FREE DL] », « [OUT NOW] »… : même règle que matching.clean_title). À défaut, la principale est
« Original Mix » (jamais affiché, puisqu'elle porte le titre nu) et les autres sont à nommer."""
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
    mix = guess_mix(path, title) or (ORIGINAL_MIX if main else None)
    if main:
        name = t.get("title")
    elif mix and title:
        name = f"{title} ({mix})"
    else:  # à nommer (ou son sans titre) : le nom du fichier
        name = _strip_artist(Path(path).stem, t.get("artist"))
    return {"path": path, "main": main, "mix": mix, "state": GUESSED if mix else UNNAMED, "name": name}


def of(t: dict) -> list[dict]:
    """Les versions du son `t`, la principale d'abord : {"path", "main", "mix", "state", "name"}."""
    if not t.get("local_path"):
        return []
    return [_version(t, t["local_path"], True)] + [_version(t, a, False) for a in t.get("alt_paths") or []]


def name_of(t: dict, path) -> str | None:
    """Nom affiché de la version du son `t` dont le fichier est `path` (même écrit autrement : casse, chemin
    relatif). None : ce fichier n'est pas une version de ce son."""
    k = norm_path(path)
    return next((v["name"] for v in of(t) if norm_path(v["path"]) == k), None)
