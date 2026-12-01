"""Tonalité des sons : notations (Camelot, classique, Open Key), cache d'analyse par fichier, tonalité d'un son.

L'analyse elle-même est dans keydetect (tonalité, modèle d'OpenKeyScan) et beatgrid (BPM et grille) ; la tâche de
fond qui analyse la bibliothèque est dans analysis. Ici :
  - keys.json (dossier de données) garde le résultat de chaque fichier (tonalité et grille), avec sa taille, sa date
    et une empreinte du son : quand Wavhunt (ou rekordbox, Mp3tag…) réécrit seulement les tags, il reste valable ;
  - la tonalité d'un son = celle corrigée à la main s'il y en a une, sinon celle de l'analyse de son fichier.
On écrit toujours la notation classique dans les fichiers et dans rekordbox.xml (Am, F#m, Db) : c'est le format du
tag ID3 TKEY, lu par rekordbox, Serato et Traktor. L'interface affiche la notation choisie dans les réglages.
"""
from __future__ import annotations

import hashlib
import re
import threading
from pathlib import Path

from .core import DATA, norm_path, now_iso, read_json, write_json
from . import beatgrid, keydetect

KEYS_PATH = DATA / "keys.json"
MODEL = "openkeyscan3"
CAMELOT = keydetect.CAMELOT        # 1A..12A, 1B..12B
CLASSIC = keydetect.KEY_NAMES      # Abm..C#m, B..E (même ordre)
_PC = {"C": 0, "D": 2, "E": 4, "F": 5, "G": 7, "A": 9, "B": 11}
# numéro Camelot de chaque note (0 = do) : mineures en A (Am = 8A), majeures en B (C = 8B)
_CAM_MINOR = {9: 8, 4: 9, 11: 10, 6: 11, 1: 12, 8: 1, 3: 2, 10: 3, 5: 4, 0: 5, 7: 6, 2: 7}
_CAM_MAJOR = {0: 8, 7: 9, 2: 10, 9: 11, 4: 12, 11: 1, 6: 2, 1: 3, 8: 4, 3: 5, 10: 6, 5: 7}

_cache: dict | None = None
_lock = threading.Lock()


# ── notations ───────────────────────────────────────────────────────────────────────────────────────────────────
def _pc_to_camelot(pc: int, minor: bool) -> str:
    return f"{_CAM_MINOR[pc % 12]}A" if minor else f"{_CAM_MAJOR[pc % 12]}B"


def to_camelot(s) -> str | None:
    """'8A', '1m' (Open Key), 'Am', 'A minor', 'F#m', 'Ebm', 'D♭', 'G# Minor'… -> Camelot ('8A'), sinon None."""
    if not s:
        return None
    s = str(s).strip().replace("♯", "#").replace("♭", "b").replace("\x00", "")
    m = re.fullmatch(r"0?(1[0-2]|[1-9])\s*([ABab])", s)
    if m:
        return f"{int(m.group(1))}{m.group(2).upper()}"
    m = re.fullmatch(r"0?(1[0-2]|[1-9])\s*([mdMD])", s)  # Open Key : 1d = C (8B), 1m = Am (8A)
    if m:
        return f"{(int(m.group(1)) + 6) % 12 + 1}{'A' if m.group(2).lower() == 'm' else 'B'}"
    s = re.sub(r"^([A-Ga-g][#b]?)\s*/\s*[A-Ga-g][#b]?", r"\1", s)  # « D#/Eb minor » (OpenKeyScan)
    m = re.match(r"([A-Ga-g])\s*([#b]?)\s*(.*)$", s)
    if not m or s.lower() in ("o", "off"):
        return None
    pc = (_PC[m.group(1).upper()] + {"#": 1, "b": -1, "": 0}[m.group(2)]) % 12
    rest = m.group(3).strip().lower()
    if rest and not re.match(r"(m|min|minor|maj|major|moll|dur)\b|m$", rest):
        return None
    return _pc_to_camelot(pc, "min" in rest or "moll" in rest or re.match(r"m\b|m$", rest) is not None)


def classic(c: str | None) -> str | None:
    return CLASSIC[CAMELOT.index(c)] if c in CAMELOT else None


# ── tag du fichier ──────────────────────────────────────────────────────────────────────────────────────────────
def read_tag_key(p: Path) -> str | None:
    """Tonalité déjà écrite dans le fichier (ID3 TKEY, ou INITIALKEY / KEY en FLAC/OGG), en Camelot."""
    try:
        import mutagen
        f = mutagen.File(p)
    except Exception:
        return None
    tags = getattr(f, "tags", None)
    if not tags:
        return None
    try:
        if hasattr(tags, "getall"):  # ID3 (MP3, WAV, AIFF)
            for fr in tags.getall("TKEY"):
                for x in fr.text:
                    if to_camelot(x):
                        return to_camelot(x)
            return None
        for k in ("initialkey", "INITIALKEY", "key", "KEY"):  # Vorbis (FLAC, OGG)
            for x in tags.get(k) or []:
                if to_camelot(x):
                    return to_camelot(x)
        for k in ("----:com.apple.iTunes:initialkey", "----:com.apple.iTunes:INITIALKEY"):  # MP4 (m4a)
            for x in tags.get(k) or []:
                v = bytes(x).decode("utf-8", "replace") if isinstance(x, bytes) else str(x)
                if to_camelot(v):
                    return to_camelot(v)
    except Exception:
        return None
    return None


# ── cache keys.json ─────────────────────────────────────────────────────────────────────────────────────────────
def _load() -> dict:
    global _cache
    if _cache is None:
        _cache = read_json(KEYS_PATH, {}) or {}
    return _cache


def _save() -> None:
    write_json(KEYS_PATH, _load())


def _identity(p: Path) -> str | None:
    """Empreinte du son lui-même (longueur + 1 s d'échantillons au milieu) : ne change pas quand on réécrit les tags."""
    try:
        import soundfile as sf
        with sf.SoundFile(str(p)) as f:
            frames, sr, ch = f.frames, f.samplerate, f.channels
            if frames > sr * 2:
                f.seek(frames // 2)
            data = f.read(sr, dtype="int16")
        return f"{frames}:{sr}:{ch}:{hashlib.md5(data.tobytes()).hexdigest()}"
    except Exception:
        return None


def entry(path) -> dict | None:
    """Entrée du cache de ce fichier si c'est toujours le même son (seuls ses tags ont pu changer), sinon None."""
    p = Path(path)
    with _lock:
        e = _load().get(norm_path(p))
    if not e:
        return None
    try:
        st = p.stat()
    except OSError:
        return None
    if (st.st_size, int(st.st_mtime)) == (e.get("size"), e.get("mtime")):
        return e
    ident = _identity(p)  # le fichier a changé : seulement ses tags, ou le son ?
    if ident and ident == e.get("ident"):
        with _lock:
            e.update(size=st.st_size, mtime=int(st.st_mtime))
            _save()
        return e
    return None


def cached(path) -> dict | None:
    """Résultat d'analyse de ce fichier si sa tonalité est à jour, sinon None."""
    e = entry(path)
    return e if e and e.get("model") == MODEL else None


def grid(path) -> dict | None:
    """Grille (BPM, premier temps…) de ce fichier si elle est à jour, sinon None (voir beatgrid.analyse).
    MP3 « gapless » : le premier temps est décalé du délai d'encodage, que rekordbox ne retire pas."""
    e = entry(path)
    g = e.get("grid") if e and e.get("grid_v") == beatgrid.VERSION else None
    if not g or Path(path).suffix.lower() != ".mp3":
        return g
    off = e.get("mp3_offset")
    if off is None:
        off = beatgrid.mp3_gapless_offset(path)
        with _lock:
            e["mp3_offset"] = off
            _save()
    if not off:
        return g
    P = 60 / g["bpm"]
    first, battito = g["inizio"] + off, g["battito"]
    if first >= P:  # le premier temps passe après le deuxième : on repart du temps d'avant
        first, battito = first - P, (battito - 2) % 4 + 1
    return {**g, "inizio": round(first, 4), "battito": battito, "mp3_offset_ms": round(off * 1000, 1)}


def needs_analysis(path) -> bool:
    e = entry(path)
    return not e or e.get("model") != MODEL or e.get("grid_v") != beatgrid.VERSION


def analyze(path) -> dict:
    """Analyse ce qui manque pour ce fichier (tonalité ≈ 1,5 s, grille ≈ 2,5 s) et garde le résultat.
    Ne lève pas d'exception : les erreurs sont dans 'error' (tonalité) et 'grid_error' (grille)."""
    p = Path(path)
    st = p.stat()
    old = entry(p)
    e = dict(old or {})
    e.update(size=st.st_size, mtime=int(st.st_mtime), at=now_iso())
    need_key, need_grid = e.get("model") != MODEL, e.get("grid_v") != beatgrid.VERSION
    if need_key or need_grid:
        try:
            y, sr = keydetect.load_mono(p)
        except Exception as ex:
            y, sr, load_err = None, 0, str(ex)[:200] or ex.__class__.__name__
        if need_key:
            e.update(model=MODEL, camelot=None, conf=None, second=None, error=None)
            try:
                if y is None:
                    raise RuntimeError(load_err)
                r = keydetect.detect_array(y, sr)
                e.update(camelot=r["camelot"], conf=r["confidence"], second=r["second"])
            except Exception as ex:
                e["error"] = str(ex)[:200] or ex.__class__.__name__
            e["tag"] = read_tag_key(p)
        if need_grid:
            e.update(grid_v=beatgrid.VERSION, grid=None, grid_error=None)
            try:
                if y is None:
                    raise RuntimeError(load_err)
                e["grid"] = beatgrid.analyse(y, sr)
            except Exception as ex:
                e["grid_error"] = str(ex)[:200] or ex.__class__.__name__
        del y
    if not old or not e.get("ident"):
        e["ident"] = _identity(p)
    with _lock:
        _load()[norm_path(p)] = e
        _save()
    return e


def can_analyze(p) -> bool:
    return keydetect.can_decode(p)


# ── tonalité d'un son ───────────────────────────────────────────────────────────────────────────────────────────
def track_key(t: dict) -> dict | None:
    """{'camelot', 'src': 'manual'|'auto', 'conf', 'second', 'auto', 'tag'} ; {'error'} ; None = pas encore analysé."""
    e = cached(t["local_path"]) if t.get("local_path") else None
    base = {"auto": e.get("camelot"), "conf": e.get("conf"), "second": e.get("second"), "tag": e.get("tag")} if e else {}
    if t.get("key_manual") in CAMELOT:
        return {"camelot": t["key_manual"], "src": "manual", **base}
    if e and e.get("camelot"):
        return {"camelot": e["camelot"], "src": "auto", **base}
    if e and e.get("error"):
        return {"error": e["error"], "tag": e.get("tag")}
    reason = keydetect.unsupported_reason(t["local_path"]) if t.get("local_path") else None
    if reason:
        return {"error": reason}
    return None


def file_key(t: dict, path) -> str | None:
    """Tonalité (Camelot) d'un des fichiers d'un son : le principal suit la correction à la main, les autres versions
    ont leur propre analyse."""
    if t.get("local_path") and norm_path(path) == norm_path(t["local_path"]):
        k = track_key(t) or {}
        return k.get("camelot")
    e = cached(path)
    return e.get("camelot") if e else None
