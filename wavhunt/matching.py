"""Texte et rapprochement : nettoyer les titres et associer des fichiers aux sons (Matcher)."""
from __future__ import annotations

import re
import unicodedata
from difflib import SequenceMatcher


_FREE_BRACKET = re.compile(r"[\[\(\{][^\]\)\}]*\b(free|download|dl|out now|out on)\b[^\]\)\}]*[\]\)\}]", re.I)
_FREE_TAIL = re.compile(r"\s*[|\-–—*]*\s*\b(\**free\s*(dl|download)|out\s+(now\s+)?on\s+\w+)\b.*$", re.I)
_FREE_HEAD = re.compile(r"^\s*(limited\s+)?free\s*(dl|download)\s*[-–—|:]\s*", re.I)
_NOISE = re.compile(r"\b(free\s*(dl|download)|klickaud|limited|out\s+(now\s+)?on\s+\w+|master(ed)?|mstr|"
                    r"v\d+|24\s*bit|16\s*bit|wav|mp3|\d{3,4}x\d{3,4})\b", re.I)
_TRANS = str.maketrans({"ø": "o", "Ø": "o", "æ": "ae", "Æ": "ae", "ß": "ss", "œ": "oe", "đ": "d", "ł": "l"})


def clean_title(t: str) -> str:
    t = _FREE_HEAD.sub("", t or "")
    t = _FREE_BRACKET.sub("", t)
    t = _FREE_TAIL.sub("", t)
    t = re.sub(r"\(\s*\)|\[\s*\]", "", t)
    return re.sub(r"\s{2,}", " ", t).strip(" -–—|*")


def is_free_mention(group: str) -> bool:
    """Le texte d'un groupe entre parenthèses ou crochets est-il une mention de téléchargement (« FREE DL »,
    « BUY = FREE DOWNLOAD », « OUT NOW »…) ? Même règle que clean_title."""
    return bool(_FREE_BRACKET.fullmatch(f"({group})"))


def split_artist_title(name: str, raw: dict) -> tuple[str, str]:
    clean = clean_title(name) or name
    m = re.match(r"^(.+?)\s+[-–—|]\s+(.+)$", clean)
    if m:
        return m.group(1).strip(), m.group(2).strip()
    pm = (raw.get("publisher_metadata") or {}).get("artist")
    return (pm or (raw.get("user") or {}).get("username") or "").strip(), clean


def norm(s: str) -> str:
    s = unicodedata.normalize("NFKD", (s or "").translate(_TRANS))
    s = "".join(c for c in s if not unicodedata.combining(c)).lower()
    s = s.replace("_", " ")
    s = _NOISE.sub(" ", s)
    s = re.sub(r"[^a-z0-9]+", " ", s)
    return " ".join(s.split())


# mots trop génériques pour prouver qu'un fichier correspond à un son
_STOP = {"extended", "mix", "edit", "remix", "radio", "original", "vip", "cut", "version", "rework", "bootleg",
         "the", "a", "x", "vs", "feat", "ft", "and", "de", "la", "le", "les", "dj", "s", "1", "2"}


def _tokens(s: str) -> set:
    toks = set(s.split())
    return (toks - _STOP) or toks


_BRACKETS = re.compile(r"\[[^\]]*\]|\{[^}]*\}")  # tags de label / catalogue : « [INNERGATE RECORDS] », « [NRGS004] »


def _pair_score(fn: str, at: str, ti: str, raw: str, F: set, T: set, A: set) -> float:
    """Compare mot par mot (y compris des mots collés : « 3Litres » = « 3 Litres ») et lettre par lettre."""
    if not fn or not T:
        return 0.0
    fc, ac = fn.replace(" ", ""), at.replace(" ", "")
    if not (F & A) and not any(len(w) >= 4 and w in fc for w in A):  # tri rapide
        return 0.0
    in_file = lambda w: w in F or ((len(w) >= 3 or w.isdigit()) and w in fc)  # mot du son retrouvé dans le fichier
    in_track = lambda w: w in A or (len(w) >= 3 and w in ac)                  # mot du fichier retrouvé dans le son
    a = SequenceMatcher(None, fn, at).ratio()
    b = SequenceMatcher(None, fn, ti).ratio()
    r = SequenceMatcher(None, fn, raw).ratio() if raw and raw != at else 0.0
    k = SequenceMatcher(None, fc, ac).ratio() if (fc != fn or ac != at) else 0.0  # sans espaces
    c = sum(map(in_file, T)) / len(T)
    d = sum(map(in_track, F)) / len(F)
    s = max(a, b, r, k, (c + d) / 2)
    return min(s, 0.5 + 0.5 * c)  # aucun mot du titre dans le nom de fichier = pas une correspondance


_NORMS: dict = {}  # (artiste, titre, nom) -> textes normalisés : la bibliothèque est relue à chaque rafraîchissement


def _track_norms(artist: str, title: str, name: str) -> tuple:
    k = (artist, title, name)
    v = _NORMS.get(k)
    if v is None:
        if len(_NORMS) > 20000:
            _NORMS.clear()
        ti, at, raw = norm(title), norm(f"{artist} {title}"), norm(name)
        # même chose sans ce qui est entre crochets
        bti, bat = norm(_BRACKETS.sub(" ", title)), norm(_BRACKETS.sub(" ", f"{artist} {title}"))
        braw = norm(_BRACKETS.sub(" ", name))
        v = _NORMS[k] = ((ti, at, raw, _tokens(ti), _tokens(at) | _tokens(raw)),
                         (bti, bat, braw, _tokens(bti), _tokens(bat) | _tokens(braw)))
    return v


class Matcher:
    """Score de similarité nom de fichier <-> son SoundCloud (0..1). `sig` résume tout ce qui compte pour les
    scores (titres, artistes, durées) : deux Matcher de même `sig` donnent les mêmes scores."""

    def __init__(self, tracks):
        self.tn, self.tb, self.by_id, sig = {}, {}, {}, []
        for t in tracks:
            artist, title, name = t.get("artist") or "", t.get("title") or "", t.get("name") or ""
            self.tn[t["id"]], self.tb[t["id"]] = _track_norms(artist, title, name)
            self.by_id[t["id"]] = t
            sig.append((t["id"], artist, title, name, t.get("duration")))
        self.sig = hash(tuple(sig))

    def score(self, f: dict, t: dict) -> float:
        fn = f.get("_n")
        if fn is None:  # sans le numéro de piste (« 23 - Artiste - Titre » dans les zips)
            stem = re.sub(r"^\s*\d{1,3}\s*(?:[-._)]+|\.\s)\s*", "", f["stem"])
            fn = f["_n"] = norm(stem)
            f["_nb"] = norm(_BRACKETS.sub(" ", stem))
        ti, at, raw, T, A = self.tn[t["id"]]
        s = _pair_score(fn, at, ti, raw, _tokens(fn), T, A)
        fb, (bti, bat, braw, bT, bA) = f["_nb"], self.tb[t["id"]]
        if fb != fn or bat != at:  # un tag entre crochets d'un côté : on compare aussi sans
            # légère pénalité : à égalité, la version au nom exact l'emporte
            s = max(s, 0.97 * _pair_score(fb, bat, bti, braw, _tokens(fb), bT, bA))
        if not s:
            return 0.0
        fd, td = f.get("duration"), t.get("duration")
        if fd and td and abs(fd - td) < 2.5:
            s = min(1.0, s + 0.06)
        return round(s, 3)


def best_pairs(tracks, files, threshold):
    """Association gloutonne 1-pour-1 (meilleurs scores d'abord)."""
    m = Matcher(tracks)
    cands = []
    for t in tracks:
        for f in files:
            s = m.score(f, t)
            if s >= threshold:
                cands.append((s, t["id"], f))
    cands.sort(key=lambda x: -x[0])
    used_t, used_f, out = set(), set(), []
    for s, tid, f in cands:
        if tid in used_t or f["path"] in used_f:
            continue
        used_t.add(tid)
        used_f.add(f["path"])
        out.append((tid, f, s))
    return out
