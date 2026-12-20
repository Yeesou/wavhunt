"""Tonalité des sons : notations (Camelot, classique, Open Key), cache d'analyse par fichier, tonalité d'un son.

L'analyse elle-même est dans keydetect (tonalité, modèle d'OpenKeyScan) et beatgrid (BPM et grille) ; la tâche de
fond qui analyse la bibliothèque est dans analysis. Ici :
  - keys.json (dossier de données) garde le résultat de chaque fichier (tonalité et grille), avec sa taille, sa date
    et une empreinte du son : quand Wavhunt (ou rekordbox, Mp3tag…) réécrit seulement les tags, il reste valable.
    Pendant une analyse, il est écrit au plus toutes les SAVE_EVERY secondes (flush à la fin et à la fermeture). Un
    échec garde les décodeurs du moment (« dec ») : il n'est réessayé que s'ils changent ;
  - la tonalité d'un fichier (key_of) : celle corrigée à la main pour ce fichier s'il y en a une (la principale dans
    key_manual, une autre version dans version_data) ; sinon celle reprise de rekordbox, sinon celle de l'analyse du
    fichier ;
  - sa grille = celle calée à la main dans l'éditeur pour ce fichier (library.json : grid_manual pour la principale,
    version_data pour une autre version), sinon celle reprise de rekordbox, sinon celle de l'analyse. Les grilles sont
    dans le temps du son décodé ; grid() ajoute le décalage des MP3 « gapless » pour l'export rekordbox.
  - rekordbox_reprise.json garde, par fichier, ce qui est repris de rekordbox (rbimport) : grille (tous ses
    marqueurs, dans le temps de rekordbox), tonalité, repères. Priorité : calée/corrigée dans Wavhunt, puis reprise
    de rekordbox, puis l'analyse.
On écrit toujours la notation classique dans les fichiers et dans rekordbox.xml (Am, F#m, Db) : c'est le format du
tag ID3 TKEY, lu par rekordbox, Serato et Traktor. L'interface affiche la notation choisie dans les réglages.
"""
from __future__ import annotations

import atexit
import hashlib
import os
import re
import threading
import time
from pathlib import Path

from .core import DATA, norm_path, now_iso, read_json, write_json
from . import beatgrid, keydetect, versions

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


SAVE_EVERY = 30  # s : pendant l'analyse, keys.json est réécrit au plus toutes les 30 s (et à la fin)
_dirty_since: float | None = None


def _save() -> None:
    global _dirty_since
    write_json(KEYS_PATH, _load())
    _dirty_since = None


def _save_soon() -> None:
    """Enregistre plus tard (appelant sous _lock) : une analyse toutes les 3 s ne réécrit pas tout le fichier à
    chaque fois. Au pire, une coupure perd les 30 dernières secondes d'analyse, refaites au lancement suivant."""
    global _dirty_since
    if _dirty_since is None:
        _dirty_since = time.monotonic()
    elif time.monotonic() - _dirty_since >= SAVE_EVERY:
        _save()


def flush() -> None:
    """Écrit ce qui attend (fin de l'analyse, fermeture de l'appli)."""
    with _lock:
        if _dirty_since is not None:
            _save()


atexit.register(flush)


def forget_under(root, keep=()) -> int:
    """Retire du cache les analyses des fichiers sous `root` qui n'existent plus (fichier supprimé à la main ou par
    le nettoyage). `keep` : chemins normaux à conserver même s'ils sont absents (fichiers liés, copies AIFF). Ne
    touche pas aux entrées d'un sous-dossier disparu : un disque externe débranché garde ses analyses."""
    root_n = norm_path(root)
    keep = set(keep)
    gone = []
    with _lock:
        data = _load()
        for k in data:
            if k in keep or not (k == root_n or k.startswith(root_n + os.sep)):
                continue
            try:
                p = Path(k)
                if not p.exists() and p.parent.is_dir():
                    gone.append(k)
            except OSError:
                continue
        for k in gone:
            data.pop(k, None)
        if gone:
            _save()
    return len(gone)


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


def identity(path) -> str | None:
    return _identity(Path(path))


def stored(path) -> dict | None:
    """Entrée enregistrée pour ce chemin, sans vérifier le fichier (il a pu disparaître ou être déplacé)."""
    with _lock:
        e = _load().get(norm_path(path))
        return dict(e) if e else None


def follow_moves(moved: dict) -> int:
    """Fichiers déplacés ou renommés ({norm_path(ancien): nouveau chemin}) : leur analyse et leurs réglages repris de
    rekordbox suivent. Rien n'est écrasé si le nouveau chemin a déjà les siens."""
    n = 0
    with _lock:
        data = _load()
        for old, new in moved.items():
            k = norm_path(new)
            if old in data and k not in data:
                data[k] = data.pop(old)
                n += 1
        if n:
            _save()
    with _rb_lock:
        data, m = _rb_load(), 0
        for old, new in moved.items():
            k = norm_path(new)
            if old in data and k not in data:
                data[k] = data.pop(old)
                m += 1
        if m:
            write_json(RB_PATH, data)
    return n + m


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
            _save_soon()
        return e
    return None


def cached(path) -> dict | None:
    """Résultat d'analyse de ce fichier si sa tonalité est à jour, sinon None."""
    e = entry(path)
    return e if e and e.get("model") == MODEL else None


def manual_grid(t: dict | None, path) -> dict | None:
    """Grille calée à la main pour ce fichier du son `t` : celle de la principale (library.json, « grid_manual »),
    ou celle d'une autre version (version_data, même écrit autrement : casse, chemin relatif). Elle est attachée au
    fichier : si le son est relié à un autre fichier, elle ne s'applique plus à lui."""
    if not t or not path:
        return None
    k = norm_path(path)
    if t.get("local_path") and k == norm_path(t["local_path"]):
        g = t.get("grid_manual")
        return g if g and g.get("file") == k else None
    return versions.typed_grid(t, k)


# ── réglages repris de rekordbox, par fichier ───────────────────────────────────────────────────────────────────
# Grille, tonalité et repères (cues) lus dans l'export XML de ta collection rekordbox (voir rbimport). Rangés par
# fichier, ils suivent le fichier quand il est relié à un son (fichier non lié, autre version…). Ce sont tes choix,
# pas un cache : jamais recalculés, purgés seulement quand le fichier a disparu (rb_purge).
RB_PATH = DATA / "rekordbox_reprise.json"
_rb: dict | None = None
_rb_lock = threading.Lock()


def _rb_load() -> dict:
    global _rb
    if _rb is None:
        _rb = read_json(RB_PATH, {}) or {}
    return _rb


def rb_entry(path) -> dict | None:
    """{grid: [marqueurs TEMPO], key: '8A', cues: [POSITION_MARK], artist, title, from, at} ou None."""
    with _rb_lock:
        e = _rb_load().get(norm_path(path))
        return dict(e) if e else None


def rb_update(path, **fields) -> None:
    """Met à jour les réglages rekordbox d'un fichier ; une valeur None retire le champ."""
    k = norm_path(path)
    with _rb_lock:
        data = _rb_load()
        e = dict(data.get(k) or {})
        for f, v in fields.items():
            if v is None:
                e.pop(f, None)
            else:
                e[f] = v
        e.pop("at", None)
        if e:
            data[k] = {**e, "at": now_iso()}
        else:
            data.pop(k, None)
        write_json(RB_PATH, data)


def rb_purge() -> int:
    """Retire les réglages des fichiers disparus (seulement si leur dossier existe encore : un disque débranché
    garde les siens)."""
    with _rb_lock:
        data = _rb_load()
        gone = []
        for k in data:
            try:
                p = Path(k)
                if not p.exists() and p.parent.is_dir():
                    gone.append(k)
            except OSError:
                continue
        for k in gone:
            data.pop(k)
        if gone:
            write_json(RB_PATH, data)
    return len(gone)


def rb_grid(path) -> dict | None:
    """Grille reprise de rekordbox, dans le temps de rekordbox (telle que dans son XML) : premier marqueur, plus la
    liste complète (`markers`) quand le tempo change en cours de route."""
    ms = (rb_entry(path) or {}).get("grid")
    if not ms:
        return None
    m = ms[0]
    return {"bpm": m["bpm"], "inizio": m["inizio"], "battito": m["battito"], "sure": True, "src": "rekordbox",
            "markers": ms}


def grid_raw(path) -> dict | None:
    """Grille de l'analyse, dans le temps du son décodé ici (celui de l'éditeur de grille), sans correction MP3."""
    e = entry(path)
    return e.get("grid") if e and e.get("grid_v") == beatgrid.VERSION else None


def _mp3_offset(path, e: dict | None = None) -> float:
    """Délai d'encodage d'un MP3 « gapless » (s), que rekordbox ne retire pas ; gardé dans keys.json s'il y a une
    entrée pour ce fichier."""
    if Path(path).suffix.lower() != ".mp3":
        return 0.0
    off = e.get("mp3_offset") if e else None
    if off is None:
        off = beatgrid.mp3_gapless_offset(path)
        if e is not None:
            with _lock:
                e["mp3_offset"] = off
                _save_soon()
    return off or 0.0


def to_decoded(path, g: dict | None) -> dict | None:
    """Grille du temps de rekordbox vers celui du son décodé ici (éditeur de grille) : inverse du décalage MP3."""
    off = _mp3_offset(path, entry(path)) if g else 0.0
    if not off:
        return g
    P = 60 / g["bpm"]
    first, battito = g["inizio"] - off, g["battito"]
    if first < 0:  # le premier temps passe avant le début : on prend le temps suivant
        first, battito = first + P, battito % 4 + 1
    return {**g, "inizio": round(first, 4), "battito": battito}


def grid(path, manual: dict | None = None) -> dict | None:
    """Grille (BPM, premier temps…) à donner à rekordbox : celle calée à la main (`manual`, voir l'éditeur de
    grille), sinon celle reprise de rekordbox pour ce fichier (rb_grid, déjà dans son temps), sinon celle de
    l'analyse ; None si aucune. MP3 « gapless » : le premier temps est décalé du délai d'encodage, que rekordbox
    ne retire pas."""
    if manual is None:
        rb = rb_grid(path)
        if rb:
            return rb
    e = entry(path)
    g = manual or (e.get("grid") if e and e.get("grid_v") == beatgrid.VERSION else None)
    if not g or not e or Path(path).suffix.lower() != ".mp3":
        return g
    off = _mp3_offset(path, e)
    if not off:
        return g
    P = 60 / g["bpm"]
    first, battito = g["inizio"] + off, g["battito"]
    if first >= P:  # le premier temps passe après le deuxième : on repart du temps d'avant
        first, battito = first - P, (battito - 2) % 4 + 1
    return {**g, "inizio": round(first, 4), "battito": battito, "mp3_offset_ms": round(off * 1000, 1)}


def _retry(e: dict) -> bool:
    """Un échec est réessayé seulement si les décodeurs ont changé depuis (ffmpeg installé, nouvelle version de
    Wavhunt…) : sinon il échouerait encore, à chaque lancement. Un fichier remplacé ou recopié n'a plus d'entrée
    (voir entry) et repart de zéro."""
    return e.get("dec") != keydetect.decoders()


def needs_analysis(path) -> bool:
    e = entry(path)
    return (not e or e.get("model") != MODEL or e.get("grid_v") != beatgrid.VERSION
            or ((bool(e.get("error")) or bool(e.get("grid_error"))) and _retry(e)))


def analyze(path) -> dict:
    """Analyse ce qui manque pour ce fichier (tonalité ≈ 1,5 s, grille ≈ 2,5 s) et garde le résultat.
    Ne lève pas d'exception : les erreurs sont dans 'error' (tonalité) et 'grid_error' (grille)."""
    p = Path(path)
    st = p.stat()
    old = entry(p)
    e = dict(old or {})
    e.update(size=st.st_size, mtime=int(st.st_mtime), at=now_iso())
    retry = _retry(e)
    need_key = e.get("model") != MODEL or (bool(e.get("error")) and retry)
    need_grid = e.get("grid_v") != beatgrid.VERSION or (bool(e.get("grid_error")) and retry)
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
    if e.get("error") or e.get("grid_error"):
        e["dec"] = keydetect.decoders()
    else:
        e.pop("dec", None)
    if not old or not e.get("ident"):
        e["ident"] = _identity(p)
    with _lock:
        _load()[norm_path(p)] = e
        _save_soon()
    return e


def can_analyze(p) -> bool:
    return keydetect.can_decode(p)


# ── tonalité d'un son ───────────────────────────────────────────────────────────────────────────────────────────
def key_of(t: dict, path) -> dict | None:
    """Tonalité d'un des fichiers du son `t` (None : le principal, même s'il n'y en a pas encore) :
    {'camelot', 'src': 'manual'|'rekordbox'|'auto', 'conf', 'second', 'auto', 'tag'} ; {'error'} ; None = pas encore
    analysé. Chaque fichier suit sa correction à la main : celle de la principale (key_manual), ou celle d'une autre
    version (version_data) ; sinon reprise de rekordbox, sinon son analyse."""
    main = not path or bool(t.get("local_path")) and norm_path(path) == norm_path(t["local_path"])
    e = cached(path) if path else None
    base = {"auto": e.get("camelot"), "conf": e.get("conf"), "second": e.get("second"), "tag": e.get("tag")} if e else {}
    manual = t.get("key_manual") if main else None
    if manual not in CAMELOT and path:
        manual = versions.typed_key(t, path)  # une autre version, ou une principale à qui sa correction n'a pas été reportée
    if manual in CAMELOT:
        return {"camelot": manual, "src": "manual", **base}
    rbk = (rb_entry(path) or {}).get("key") if path else None
    if rbk in CAMELOT:  # reprise de rekordbox (fichier lié après la reprise, sinon c'est une correction à la main)
        return {"camelot": rbk, "src": "rekordbox", **base}
    if e and e.get("camelot"):
        return {"camelot": e["camelot"], "src": "auto", **base}
    if e and e.get("error"):
        return {"error": e["error"], "tag": e.get("tag")}
    reason = keydetect.unsupported_reason(path) if path else None
    if reason:
        return {"error": reason}
    return None


def file_key(t: dict, path) -> str | None:
    """Tonalité (Camelot) d'un des fichiers d'un son : chaque fichier suit sa correction à la main (principale ou
    autre version), sinon la reprise de rekordbox, sinon son analyse."""
    return (key_of(t, path) or {}).get("camelot")
