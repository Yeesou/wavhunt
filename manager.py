#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Wavhunt — SoundCloud -> fichiers HQ -> rekordbox

  python manager.py              ouvre l'application (fenêtre pywebview, sinon le navigateur)
  python manager.py serve        interface dans le navigateur (http://127.0.0.1:8765)
  python manager.py sync         synchronise les playlists (+ DL SoundCloud officiels + covers)
  python manager.py sync --no-download --no-covers
  python manager.py rekordbox    régénère rekordbox.xml

Données et réglages (config.json, library.json, caches) : dans le dossier de l'utilisateur,
  Windows %APPDATA%\\Wavhunt · macOS ~/Library/Application Support/Wavhunt · Linux ~/.local/share/Wavhunt
Token SoundCloud (optionnel, pour les DL officiels) : oauth_token.txt dans ce dossier, ou variable SC_OAUTH_TOKEN.
"""
from __future__ import annotations

import argparse
import base64
import json
import mimetypes
import os
import re
import shutil
import socket
import struct
from array import array
import subprocess
import sys
import threading
import time
import unicodedata
import urllib.parse as up
import webbrowser
import zipfile
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from datetime import datetime, timezone
from difflib import SequenceMatcher
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from xml.sax.saxutils import quoteattr

try:
    import requests
except ImportError:  # pragma: no cover
    sys.exit("Il manque le module 'requests' :  python -m pip install requests")

for _s in (sys.stdout, sys.stderr):
    if hasattr(_s, "reconfigure"):
        _s.reconfigure(encoding="utf-8", errors="replace")

APP_TITLE = "Wavhunt"
APP_NAME = "Wavhunt"        # nom du dossier de données
OLD_APP_NAME = "HQ-tracks"  # ancien nom : ses données sont recopiées une fois (voir _data_dir)
__version__ = "0.3.0"
HERE = Path(__file__).resolve().parent
RES = Path(getattr(sys, "_MEIPASS", HERE))  # fichiers du programme (ui.html) ; dossier temporaire dans un .exe


def _user_dir(kind: str) -> Path:
    """Vrai dossier Musique / Téléchargements de l'utilisateur (sous Windows, même s'il a été déplacé)."""
    if os.name == "nt":
        try:
            import winreg
            value = {"music": "My Music", "downloads": "{374DE290-123F-4565-9164-39C4925E467B}"}[kind]
            key = r"Software\Microsoft\Windows\CurrentVersion\Explorer\User Shell Folders"
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, key) as k:
                p = Path(os.path.expandvars(winreg.QueryValueEx(k, value)[0]))
            if p.is_dir():
                return p
        except OSError:
            pass
    return Path.home() / ("Music" if kind == "music" else "Downloads")


_DATA_MIGRATED: list[str] = []  # fichiers recopiés depuis l'ancien dossier (journalisé au démarrage)


def _data_dir() -> Path:
    """Données de l'utilisateur (config, bibliothèque, caches), hors du dossier du programme.
    Windows : %APPDATA%\\Wavhunt · macOS : ~/Library/Application Support/Wavhunt · Linux : ~/.local/share/Wavhunt.
    La variable WAVHUNT_DATA (ou l'ancienne HQ_TRACKS_DATA) permet d'en utiliser un autre (tests, version portable)."""
    custom = os.environ.get("WAVHUNT_DATA") or os.environ.get("HQ_TRACKS_DATA")
    if custom:
        d = Path(custom)
        d.mkdir(parents=True, exist_ok=True)
        return d
    if os.name == "nt":
        root = Path(os.environ.get("APPDATA") or Path.home() / "AppData" / "Roaming")
    elif sys.platform == "darwin":
        root = Path.home() / "Library" / "Application Support"
    else:
        root = Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local" / "share")
    d, old = root / APP_NAME, root / OLD_APP_NAME
    first = not (d / "config.json").exists()
    d.mkdir(parents=True, exist_ok=True)
    if first and (old / "config.json").exists():  # l'app s'appelait HQ-tracks : on recopie (l'ancien reste en place)
        for name in ("config.json", "library.json", "links.json", "cache.json", "oauth_token.txt"):
            if (old / name).exists() and not (d / name).exists():
                shutil.copy2(old / name, d / name)
                _DATA_MIGRATED.append(name)
        if (old / "webview").is_dir():  # réglages d'affichage (volume, vue…) : au mieux, des fichiers peuvent être verrouillés
            try:
                shutil.copytree(old / "webview", d / "webview", dirs_exist_ok=True)
            except (shutil.Error, OSError):
                pass
    return d


DATA = _data_dir()
CONFIG_PATH = DATA / "config.json"
LIB_PATH = DATA / "library.json"
CACHE_PATH = DATA / "cache.json"
LINKS_PATH = DATA / "links.json"
TOKEN_PATH = DATA / "oauth_token.txt"
LOG_FILE = DATA / "app.log"
UI_PATH = RES / "ui.html"
MUSIC_DIR = _user_dir("music")
# anciennes versions : données à côté du script
LEGACY_FILES = {"config.json": CONFIG_PATH, "library.json": LIB_PATH, ".cache.json": CACHE_PATH,
                ".links.json": LINKS_PATH, "oauth_token.txt": TOKEN_PATH}

API = "https://api-v2.soundcloud.com"
UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/130.0 Safari/537.36")
AUDIO_EXT = {".wav", ".aif", ".aiff", ".flac", ".mp3", ".m4a", ".aac", ".ogg", ".opus"}
IMG_EXT = {".jpg", ".jpeg", ".png", ".webp"}
LOSSY = {"mp3", "m4a", "aac", "ogg", "opus"}

DEFAULT_CONFIG = {
    "playlists": [],
    "likes": "",
    "tracks_dir": str(MUSIC_DIR / "Wavhunt"),
    "covers_dir": str(MUSIC_DIR / "Wavhunt" / "covers"),
    "inbox_dirs": [str(_user_dir("downloads"))],
    "rekordbox_xml": "",  # vide = rekordbox.xml dans le dossier des sons
    "filename_template": "{artist} - {title}",
    "cover_size": "t500x500",
    "download_covers": "all",
    "match_threshold": 0.75,
    "alt_threshold": 0.85,
    "lq_kbps": 250,
    "port": 8765,
    "rekordbox_folder": "SoundCloud",
    "sync_on_start": False,
    "ui_accent": "acid",
    "ui_density": "comfortable",
}
ACCENTS = ("acid", "menthe", "cyan", "glacier", "lavande", "rose", "ambre", "blanc")
APP_WINDOW = None  # fenêtre pywebview (mode application) : sert aux sélecteurs de dossier natifs

LOG: list[str] = []
LOCK = threading.RLock()
SYNC_STATE = {"running": False, "started_at": None, "finished_at": None, "error": None, "summary": None}


# ───────────────────────────── utilitaires ─────────────────────────────

def now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def log(msg: str) -> None:
    """Journal : mémoire (onglet Journal), console si elle existe, et fichier app.log dans le dossier de données.
    Ne doit JAMAIS lever d'exception : sans console (pythonw + pywebview), la sortie standard est un fichier nul
    en cp1252 qui plante sur « → » ou « ✗ », ce qui coupait les requêtes en plein milieu."""
    line = f"[{datetime.now():%H:%M:%S}] {msg}"
    LOG.append(line)
    del LOG[:-800]
    try:
        print(line, flush=True)
    except Exception:
        pass
    try:
        if LOG_FILE.exists() and LOG_FILE.stat().st_size > 1_000_000:
            LOG_FILE.replace(LOG_FILE.with_name("app.old.log"))
        with open(LOG_FILE, "a", encoding="utf-8") as fh:
            fh.write(f"{datetime.now():%Y-%m-%d} {line}\n")
    except OSError:
        pass


def read_json(path: Path, default):
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except FileNotFoundError:
        return default


def write_json(path: Path, data) -> None:
    path = Path(path)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(tmp, path)


def migrate_legacy() -> None:
    """Une seule fois : copie les données d'une ancienne version (à côté du script) vers le dossier de données.
    Les originaux ne sont pas supprimés."""
    if _DATA_MIGRATED:
        log(f"Données de l'ancien dossier {OLD_APP_NAME} recopiées dans {DATA} ({', '.join(_DATA_MIGRATED)}). "
            f"L'ancien dossier ne sert plus : tu pourras le supprimer.")
        _DATA_MIGRATED.clear()
    if CONFIG_PATH.exists() or not (HERE / "config.json").exists() or HERE == DATA:
        return
    copied = []
    for name, dest in LEGACY_FILES.items():
        src = HERE / name
        if src.exists() and not dest.exists():
            shutil.copy2(src, dest)
            copied.append(name)
    old_xml = HERE / "rekordbox.xml"
    if old_xml.exists():  # rekordbox pointe peut-être déjà dessus : on garde ce chemin
        cfg = read_json(CONFIG_PATH, {}) or {}
        cfg.setdefault("rekordbox_xml", str(old_xml))
        write_json(CONFIG_PATH, cfg)
    if copied:
        log(f"Données copiées vers {DATA} ({', '.join(copied)}). Les anciens fichiers de {HERE} ne servent plus.")


def load_config() -> dict:
    cfg = read_json(CONFIG_PATH, None)
    if cfg is None:
        write_json(CONFIG_PATH, DEFAULT_CONFIG)
        cfg = {}
    return {**DEFAULT_CONFIG, **cfg}


def xml_path(cfg: dict) -> Path:
    return Path(cfg.get("rekordbox_xml") or Path(cfg["tracks_dir"]) / "rekordbox.xml")


_JWT = re.compile(r"eyJ[\w-]+\.[\w-]+\.[\w-]+")


def clean_token(raw) -> str:
    """Valeur du cookie oauth_token telle que collée : enlève espaces, retours à la ligne, guillemets,
    « oauth_token= », « OAuth » et un « ; » final."""
    tok = re.sub(r"\s+", "", str(raw or "")).strip("\"';")
    return re.sub(r"^(oauth_token=|oauth|bearer)", "", tok, flags=re.I).strip("\"'")


def token_looks_valid(tok: str) -> bool:
    # Nouveau format (JWT « eyJ… », ~1000 caractères, valable 24 h) ou ancien format « 2-123456-… ».
    return bool((_JWT.fullmatch(tok) and len(tok) <= 8192) or re.fullmatch(r"[\w.\-]{10,200}", tok))


def token_expiry(tok: str | None) -> float | None:
    """Date d'expiration (timestamp) d'un token JWT, lue sans vérifier la signature ; None si inconnue."""
    if not tok or not _JWT.fullmatch(tok):
        return None
    try:
        p = tok.split(".")[1]
        return float(json.loads(base64.urlsafe_b64decode(p + "=" * (-len(p) % 4)))["exp"])
    except (ValueError, KeyError, TypeError):
        return None


def fmt_when(ts: float) -> str:
    d = datetime.fromtimestamp(ts)
    return f"{'aujourd’hui' if d.date() == datetime.now().date() else f'le {d:%d/%m}'} à {d:%H:%M}"


def load_token() -> str | None:
    tok = os.environ.get("SC_OAUTH_TOKEN") or ""
    if not tok and TOKEN_PATH.exists():
        tok = TOKEN_PATH.read_text(encoding="utf-8")
    return clean_token(tok) or None


def load_lib() -> dict:
    lib = read_json(LIB_PATH, None) or {}
    lib.setdefault("version", 1)
    lib.setdefault("playlists", [])
    lib.setdefault("tracks", [])
    return lib


def save_lib(lib: dict) -> None:
    lib["updated_at"] = now_iso()
    clean = {k: v for k, v in lib.items() if k not in ("orphans", "token_configured", "config", "sync", "xml_path")}
    write_json(LIB_PATH, clean)


def norm_path(p) -> str:
    return os.path.normcase(os.path.abspath(str(p)))


def within(path: Path, roots) -> bool:
    try:
        p = norm_path(Path(path).resolve())
    except OSError:
        return False
    for r in roots:
        r = norm_path(Path(r).resolve()).rstrip("\\/")
        if p == r or p.startswith(r + os.sep):
            return True
    return False


def safe_name(s: str) -> str:
    s = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "", s)
    s = re.sub(r"\s+", " ", s).strip().rstrip(". ")
    return s[:150] or "track"


def unique_path(p: Path) -> Path:
    if not p.exists():
        return p
    i = 2
    while True:
        q = p.with_name(f"{p.stem} ({i}){p.suffix}")
        if not q.exists():
            return q
        i += 1


def make_basename(t: dict, cfg: dict) -> str:
    return safe_name(cfg["filename_template"].format(
        artist=t.get("artist") or "", title=t.get("title") or "",
        uploader=t.get("uploader") or "", id=t["id"]))


def scan_files(d, exts) -> list[dict]:
    d = Path(d)
    if not d.is_dir():
        return []
    out = []
    for p in d.iterdir():
        try:
            if p.is_file() and p.suffix.lower() in exts:
                st = p.stat()
                out.append({"path": str(p), "name": p.name, "stem": p.stem, "dir": p.parent.name,
                            "size": st.st_size, "mtime": int(st.st_mtime)})
        except OSError:
            continue
    return out


# ───────────────────────────── texte / matching ─────────────────────────────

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


class Matcher:
    """Score de similarité nom de fichier <-> son SoundCloud (0..1)."""

    def __init__(self, tracks):
        self.tn, self.tb = {}, {}
        for t in tracks:
            artist, title = t.get("artist") or "", t.get("title") or ""
            ti, at, raw = norm(title), norm(f"{artist} {title}"), norm(t.get("name") or "")
            self.tn[t["id"]] = (ti, at, raw, _tokens(ti), _tokens(at) | _tokens(raw))
            # même chose sans ce qui est entre crochets
            bti, bat = norm(_BRACKETS.sub(" ", title)), norm(_BRACKETS.sub(" ", f"{artist} {title}"))
            braw = norm(_BRACKETS.sub(" ", t.get("name") or ""))
            self.tb[t["id"]] = (bti, bat, braw, _tokens(bti), _tokens(bat) | _tokens(braw))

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


# ───────────────────────────── analyse audio ─────────────────────────────

@contextmanager
def open_audio(path, member: str | None = None):
    """Ouvre un fichier audio, ou un fichier à l'intérieur d'un zip (member)."""
    if member is None:
        with open(path, "rb") as f:
            yield f
    else:
        with zipfile.ZipFile(path) as z, z.open(member) as f:
            yield f


def wav_info(path: Path, member: str | None = None) -> dict | None:
    with open_audio(path, member) as f:
        riff = f.read(12)
        if len(riff) < 12 or riff[:4] not in (b"RIFF", b"RF64") or riff[8:12] != b"WAVE":
            return None
        fmt, data_size = None, None
        while True:
            h = f.read(8)
            if len(h) < 8:
                break
            cid, size = h[:4], struct.unpack("<I", h[4:])[0]
            if cid == b"fmt ":
                d = f.read(size)
                afmt, ch, sr, brate, _align, bits = struct.unpack("<HHIIHH", d[:16])
                fmt = {"channels": ch, "sample_rate": sr, "bits": bits, "byte_rate": brate, "float": afmt == 3}
                if size & 1:
                    f.seek(1, 1)
            elif cid == b"data":
                data_size = size
                break
            else:
                f.seek(size + (size & 1), 1)
    if not fmt:
        return None
    out = {"sample_rate": fmt["sample_rate"], "bits": fmt["bits"], "channels": fmt["channels"],
           "kbps": round(fmt["byte_rate"] * 8 / 1000)}
    if data_size and data_size != 0xFFFFFFFF and fmt["byte_rate"]:
        out["duration"] = round(data_size / fmt["byte_rate"], 1)
    return out


_PEAKS_CACHE: dict = {}


def wav_peaks(path: Path, n: int = 800) -> list | None:
    """Forme d'onde d'aperçu (style CDJ) d'un WAV : n couples (crête, RMS) entre 0 et 1.
    Lit seulement de petites fenêtres réparties dans le fichier : rapide même sur 100 Mo."""
    key = (str(path), path.stat().st_mtime, n)
    if key in _PEAKS_CACHE:
        return _PEAKS_CACHE[key]
    with open(path, "rb") as f:
        riff = f.read(12)
        if riff[:4] != b"RIFF" or riff[8:12] != b"WAVE":
            return None
        fmt, data_off, data_size = None, None, None
        while True:
            h = f.read(8)
            if len(h) < 8:
                break
            cid, size = h[:4], struct.unpack("<I", h[4:])[0]
            if cid == b"fmt ":
                d = f.read(size)
                afmt, ch, _sr, _br, align, bits = struct.unpack("<HHIIHH", d[:16])
                if afmt == 0xFFFE and len(d) >= 26:  # WAVE_FORMAT_EXTENSIBLE : vrai format dans le SubFormat
                    afmt = struct.unpack("<H", d[24:26])[0]
                fmt = (afmt, ch, align, bits)
                if size & 1:
                    f.seek(1, 1)
            elif cid == b"data":
                data_off, data_size = f.tell(), size
                break
            else:
                f.seek(size + (size & 1), 1)
        if not fmt or data_off is None or fmt[2] == 0:
            return None
        afmt, ch, align, bits = fmt
        frames = data_size // align
        if frames <= 0 or bits not in (16, 24, 32):
            return None
        step = frames / n
        win = max(1, min(2048, int(step)))
        out = []
        for i in range(n):
            f.seek(data_off + int(i * step) * align)
            buf = f.read(win * align)
            if bits == 24:
                vals = [int.from_bytes(buf[j:j + 3], "little", signed=True) for j in range(0, len(buf) - 2, align)]
                full = 8388608
            else:
                a = array("f" if afmt == 3 else ("h" if bits == 16 else "i"))
                a.frombytes(buf[:len(buf) // a.itemsize * a.itemsize])
                vals = a[::ch]
                full = 1.0 if afmt == 3 else (32768 if bits == 16 else 2147483648)
            if not vals:
                out.append([0, 0])
                continue
            pk = max(abs(max(vals)), abs(min(vals))) / full
            rms = (sum(v * v for v in vals) / len(vals)) ** 0.5 / full
            out.append([round(min(pk, 1.0), 3), round(min(rms, 1.0), 3)])
    _PEAKS_CACHE[key] = out
    return out


_MP3_BR = [0, 32, 40, 48, 56, 64, 80, 96, 112, 128, 160, 192, 224, 256, 320]
_MP3_SR = [44100, 48000, 32000]


def mp3_info(path: Path, total: int, member: str | None = None) -> dict | None:
    with open_audio(path, member) as f:
        head = f.read(10)
        off = 0
        if head[:3] == b"ID3":
            off = 10 + ((head[6] & 0x7F) << 21 | (head[7] & 0x7F) << 14 | (head[8] & 0x7F) << 7 | (head[9] & 0x7F))
        f.seek(off)
        buf = f.read(65536)
    if buf[4:8] == b"styp":  # segments AAC du stream SoundCloud collés dans un .mp3 = rip
        return {"real_format": "aac", "rip": True}
    if buf[4:8] == b"ftyp":  # AAC/M4A renommé en .mp3
        return {"real_format": "aac"}
    for i in range(len(buf) - 48):
        if buf[i] != 0xFF or (buf[i + 1] & 0xE0) != 0xE0:
            continue
        b1, b2 = buf[i + 1], buf[i + 2]
        version, layer, bri, sri = (b1 >> 3) & 3, (b1 >> 1) & 3, b2 >> 4, (b2 >> 2) & 3
        if version != 3 or layer != 1 or bri in (0, 15) or sri == 3:
            continue  # MPEG-1 Layer III uniquement
        kbps, sr = _MP3_BR[bri], _MP3_SR[sri]
        xoff = i + 4 + (17 if (buf[i + 3] >> 6) == 3 else 32)
        tag = buf[xoff:xoff + 4]
        if tag in (b"Xing", b"Info") and len(buf) >= xoff + 12:
            flags = struct.unpack(">I", buf[xoff + 4:xoff + 8])[0]
            if flags & 1:
                frames = struct.unpack(">I", buf[xoff + 8:xoff + 12])[0]
                dur = frames * 1152 / sr
                if dur > 0:
                    return {"kbps": round((total - off) * 8 / dur / 1000) if tag == b"Xing" else kbps,
                            "sample_rate": sr, "duration": round(dur, 1), "vbr": tag == b"Xing"}
        return {"kbps": kbps, "sample_rate": sr, "duration": round((total - off) * 8 / (kbps * 1000), 1)}
    return None


def probe_audio(path: Path, sc_duration: float | None = None, lq_kbps: int = 250,
                member: str | None = None, size: int | None = None) -> dict:
    info: dict = {"ext": Path(member or path).suffix.lower().lstrip(".")}
    try:
        info["size"] = size if size is not None else path.stat().st_size
    except OSError:
        return info
    try:
        if info["ext"] == "wav":
            info.update(wav_info(path, member) or {})
        elif info["ext"] == "mp3":
            info.update(mp3_info(path, info["size"], member) or {})
    except Exception:  # fichier exotique : on garde au moins taille/extension
        pass
    if "kbps" not in info and sc_duration and info["ext"] in LOSSY:
        info["kbps"] = round(info["size"] * 8 / sc_duration / 1000)
        info["kbps_estimated"] = True
    info["lossless"] = info["ext"] in ("wav", "aif", "aiff", "flac")
    info["lq"] = bool(info.get("rip")) or (info["ext"] in LOSSY and bool(info.get("kbps")) and info["kbps"] < lq_kbps)
    return info


# ───────────────────────────── SoundCloud ─────────────────────────────

class SoundCloud:
    def __init__(self, token: str | None = None):
        self.s = requests.Session()
        self.s.headers["User-Agent"] = UA
        self.token = token
        c = read_json(CACHE_PATH, {})
        self.cid = c.get("client_id") if time.time() - c.get("ts", 0) < 3 * 86400 else None
        if not self.cid:
            self.cid = self._fetch_client_id()

    def _fetch_client_id(self) -> str:
        html = self.s.get("https://soundcloud.com/", timeout=20).text
        for src in reversed(re.findall(r'<script[^>]+src="([^"]+\.js)"', html)):
            m = re.search(r'client_id\s*:\s*"([0-9a-zA-Z]{32})"', self.s.get(src, timeout=20).text)
            if m:
                write_json(CACHE_PATH, {"client_id": m.group(1), "ts": time.time()})
                return m.group(1)
        raise RuntimeError("client_id SoundCloud introuvable (le site a peut-être changé)")

    def get(self, path: str, auth: bool = False, **params):
        r = None
        for attempt in range(2):
            headers = {"Authorization": f"OAuth {self.token}"} if auth and self.token else {}
            r = self.s.get(f"{API}{path}", params={**params, "client_id": self.cid}, headers=headers, timeout=30)
            if r.status_code in (401, 403) and attempt == 0 and not auth:
                self.cid = self._fetch_client_id()
                continue
            return r
        return r

    def playlist(self, url: str):
        r = self.get("/resolve", url=url)
        r.raise_for_status()
        pl = r.json()
        stubs = pl.get("tracks", [])
        ids = [t["id"] for t in stubs]
        full = {}
        for i in range(0, len(ids), 50):
            rr = self.get("/tracks", ids=",".join(map(str, ids[i:i + 50])))
            rr.raise_for_status()
            for t in rr.json():
                full[t["id"]] = t
        return pl, [full.get(t["id"], t) for t in stubs]

    def likes(self, url: str) -> list[tuple[str, dict]]:
        """Sons likés (publics) d'un profil : [(date du like, son)], du plus récent au plus ancien."""
        r = self.get("/resolve", url=re.sub(r"/likes/?$", "", url.rstrip("/")))
        r.raise_for_status()
        r = self.get(f"/users/{r.json()['id']}/track_likes", limit=200, linked_partitioning=1)
        r.raise_for_status()
        d, out = r.json(), []
        for _ in range(100):
            out += [(i.get("created_at"), i["track"]) for i in d.get("collection", []) if i.get("track")]
            if not d.get("next_href"):
                break
            r = self.s.get(d["next_href"], params={"client_id": self.cid}, timeout=30)
            r.raise_for_status()
            d = r.json()
        return out

    def download_url(self, track_id: int):
        if not self.token:
            return None, "pas de token SoundCloud"
        r = self.get(f"/tracks/{track_id}/download", auth=True)
        if r.status_code == 200:
            return r.json().get("redirectUri"), None
        if r.status_code == 401:
            return None, "token refusé (expiré ?)"
        return None, f"HTTP {r.status_code}"


def artwork(url: str | None, size: str) -> str | None:
    if not url:
        return None
    return re.sub(r"-(large|t\d+x\d+|crop|original|small|badge|tiny|mini)\.", f"-{size}.", url)


# ── liens « Buy it » ──
# kind : gate (DL gratuit contre du support) > store (WAV/AIFF) > store_lossy (mp3/aac) > stream (écoute seule)
SERVICES = [
    (r"hypeddit\.com/(?!link/|about|blog|pricing|login|signup)[\w.-]+", "Hypeddit", "gate"),
    (r"droploud\.com/(?:track|gate)/", "Droploud", "gate"),
    (r"toneden\.io/[^/]+/post/", "ToneDen", "gate"),
    (r"fangate\.eu/tracks/", "Fangate", "gate"),
    (r"(?<![\w.])gate\.fm/", "Gate.fm", "gate"),
    (r"(?<![\w.])unlock\.to/", "Unlock", "gate"),
    (r"beatport\.com/(?:[a-z]{2}/)?(?:release|track|label)/", "Beatport", "store"),
    (r"bandcamp\.com", "Bandcamp", "store"),
    (r"traxsource\.com/(?:title|track)/", "Traxsource", "store"),
    (r"junodownload\.com/products/", "Juno", "store"),
    (r"itunes\.apple\.com|music\.apple\.com/.*[?&]app=itunes", "iTunes", "store_lossy"),
    (r"amazon\.[a-z.]+/(?:dp|music|.*/dp)/", "Amazon", "store_lossy"),
    (r"open\.spotify\.com/(?:intl-[a-z]+/)?(?:track|album)/", "Spotify", "stream"),
    (r"music\.apple\.com/", "Apple Music", "stream"),
    (r"deezer\.com/(?:[a-z]{2}/)?(?:track|album)/", "Deezer", "stream"),
    (r"youtube\.com/watch|youtu\.be/", "YouTube", "stream"),
    (r"tidal\.com/(?:browse/)?(?:track|album)/", "Tidal", "stream"),
]
KIND_RANK = {"gate": 0, "store": 1, "store_lossy": 2, "stream": 3, "other": 4}
SMART_DOMAINS = ("lnk.to", "ffm.to", "idm.fm", "fanlink.tv", "fanlink.to", "found.ee", "smarturl.it", "orcd.co",
                 "song.link", "odesli.co", "push.fm", "li.sten.to", "bfan.link", "too.fm", "linktr.ee", "lnk.bio",
                 "distrokid.com", "hypeddit.com/link")
LINK_TTL = {"gate": 2 * 86400, "smart": 30 * 86400}
_FREE_WORD = re.compile(r"\bfree\b|name\s*your\s*price|\bnyp\b|gratuit", re.I)


def service_of(url: str):
    for pat, name, kind in SERVICES:
        if re.search(pat, url, re.I):
            return {"name": name, "url": url, "kind": kind}
    return None


def _services_in(text: str) -> list[dict]:
    text = text.replace("\\/", "/").replace("&amp;", "&")
    found = {}
    for u in re.findall(r"https?://[^\s\"'<>\\)]+", text):
        s = service_of(u.rstrip(".,;!»"))
        if s:
            found.setdefault(s["name"], s)
    return sorted(found.values(), key=lambda s: KIND_RANK[s["kind"]])


def inspect_link(url: str, cache: dict, session) -> dict:
    """Où mène un lien Buy it. Ne visite que les gates (pour savoir si elles sont en ligne) et les liens
    multi-plateformes (pour lister les stores). Bandcamp/Beatport ne sont pas visités (protection anti-bot)."""
    host = up.urlparse(url).netloc.lower().removeprefix("www.")
    direct = service_of(url)
    smart = any(d in (host + up.urlparse(url).path) for d in SMART_DOMAINS)
    if direct and direct["kind"] != "gate" and not smart:
        return {"kind": direct["kind"], "services": [direct], "alive": None}
    if not direct and not smart:
        return {"kind": "other", "services": [], "alive": None}
    ttl = LINK_TTL["gate" if direct else "smart"]
    c = cache.get(url)
    if c and time.time() - c.get("ts", 0) < ttl:
        return c
    info = {"ts": time.time(), "alive": None}
    try:
        r = session.get(url, timeout=20, allow_redirects=True)
        dead = r.status_code in (404, 410) or up.urlparse(r.url).path in ("", "/")
        info["alive"] = not dead
        if direct:
            info.update(kind="gate", services=[direct])
        else:
            svcs = [s for s in _services_in(r.text) if up.urlparse(s["url"]).netloc.lower() != host]
            info.update(kind=svcs[0]["kind"] if svcs else "other", services=svcs)
    except Exception as e:
        info.update(kind="gate" if direct else "other", services=[direct] if direct else [], error=str(e))
        info["ts"] = time.time() - ttl + 3600  # on réessaie dans 1 h
    cache[url] = info
    return info


def classify(raw: dict, link_info=None) -> dict:
    """Décide comment récupérer un son : bouton Download SC, lien Buy it (gate/store/stream) ou description."""
    out = {"acquire": "none", "acquire_url": None, "acquire_note": None, "stores": [], "link_alive": None}
    if raw.get("downloadable") and raw.get("has_downloads_left"):
        return {**out, "acquire": "sc_download", "acquire_url": raw.get("permalink_url")}
    pu = raw.get("purchase_url") or ""
    free = bool(_FREE_WORD.search(raw.get("purchase_title") or ""))
    if pu:
        li = (link_info(pu) if link_info else None) or {"kind": (service_of(pu) or {}).get("kind", "other"),
                                                         "services": [s for s in [service_of(pu)] if s], "alive": None}
        svcs, kind = li.get("services") or [], li.get("kind", "other")
        out.update(stores=svcs, link_alive=li.get("alive"))
        best = svcs[0]["url"] if svcs and svcs[0]["kind"] in ("gate", "store", "store_lossy") else pu
        if kind == "gate":
            out.update(acquire="free_gate", acquire_url=best)
        elif kind == "store" and free and any(s["name"] == "Bandcamp" for s in svcs):
            out.update(acquire="free_gate", acquire_url=best, acquire_note="Bandcamp · name your price : mets 0")
        elif kind == "store":
            out.update(acquire="buy", acquire_url=best)
        elif kind == "store_lossy":
            out.update(acquire="buy", acquire_url=best, acquire_note="dispo seulement en lossy (iTunes / Amazon)")
        elif kind == "stream":
            names = ", ".join(s["name"] for s in svcs[:3])
            out.update(acquire="none", acquire_url=pu, acquire_note=f"Buy it → streaming seulement ({names})")
        else:
            out.update(acquire="free_gate" if free else "buy", acquire_url=pu)
        if out["acquire"] == "free_gate" and li.get("alive") is False:
            out["acquire_note"] = "la gate semble hors ligne (lien mort)"
        return out
    svcs = [s for s in _services_in(raw.get("description") or "") if s["kind"] in ("gate", "store")]
    if svcs:
        out.update(stores=svcs, acquire_url=svcs[0]["url"],
                   acquire="free_gate" if svcs[0]["kind"] == "gate" else "buy",
                   acquire_note="lien trouvé dans la description")
    return out


def build_entry(raw: dict, old: dict | None, cfg: dict, link_info=None) -> dict:
    old = old or {}
    keep = {k: old.get(k) for k in ("local_path", "match", "file", "cover_path")}
    user_fields = {"notes": old.get("notes", ""), "ignored": old.get("ignored", False),
                   "wanted": old.get("wanted", False), "alt_paths": old.get("alt_paths") or [],
                   "alt_rejected": old.get("alt_rejected") or [], "liked_at": None,
                   "first_seen": old.get("first_seen") or now_iso(),
                   "manual": old.get("manual", False), "manual_at": old.get("manual_at")}
    if "title" not in raw:  # son privé / supprimé : on garde ce qu'on savait
        e = dict(old) if old else {"id": raw["id"], "url": None, "name": f"(indisponible) #{raw['id']}",
                                   "artist": "", "title": f"(indisponible) #{raw['id']}", "acquire": "none"}
        e.update(keep, **user_fields, playlists=[], removed=False, sc_unavailable=True)
        return e
    user = raw.get("user") or {}
    name = raw.get("title") or ""
    artist, title = split_artist_title(name, raw)
    acq = classify(raw, link_info)
    return {
        "id": raw["id"],
        "url": raw.get("permalink_url"),
        "name": name,
        "artist": artist,
        "title": title,
        "uploader": user.get("username"),
        "uploader_url": user.get("permalink_url"),
        "playlists": [],
        "duration": round((raw.get("full_duration") or raw.get("duration") or 0) / 1000, 1),
        "genre": (raw.get("genre") or "").strip() or None,
        "tags": raw.get("tag_list") or "",
        "label": raw.get("label_name") or None,
        "release_date": raw.get("release_date") or raw.get("display_date"),
        "created_at": raw.get("created_at"),
        "plays": raw.get("playback_count"),
        "likes": raw.get("likes_count"),
        "policy": raw.get("policy"),
        "artwork_url": artwork(raw.get("artwork_url") or user.get("avatar_url"), cfg["cover_size"]),
        **acq,
        "purchase_url": raw.get("purchase_url") or None,
        "purchase_title": (raw.get("purchase_title") or "").strip() or None,
        **keep,
        **user_fields,
        "removed": False,
        "sc_unavailable": False,
    }


def status_of(t: dict) -> str:
    return "local" if t.get("local_path") else (t.get("acquire") or "none")


def in_scope(t: dict) -> bool:
    """Ce qui fait partie de ta liste : sons des playlists, sons déjà en local, likes marqués « je le veux »,
    sons ajoutés à la main (et les anciens sons retirés). Les autres likes restent « à trier » : pas de cover,
    pas dans rekordbox."""
    return bool(t.get("playlists") or t.get("local_path") or t.get("wanted") or t.get("manual") or t.get("removed"))


def derive(t: dict) -> dict:
    t["status"] = status_of(t)
    t["triage"] = not in_scope(t)
    return t


# ───────────────────────────── synchro ─────────────────────────────

def filename_from_cd(cd: str | None) -> str | None:
    if not cd:
        return None
    m = re.search(r"filename\*\s*=\s*(?:UTF-8'')?([^;]+)", cd, re.I)
    if m:
        return up.unquote(m.group(1).strip().strip('"'))
    m = re.search(r'filename\s*=\s*"?([^";]+)"?', cd, re.I)
    return m.group(1).strip() if m else None


def download_track(sc: SoundCloud, t: dict, cfg: dict) -> bool:
    url, err = sc.download_url(t["id"])
    if not url:
        log(f"  ✗ {t['name']} : {err}")
        t["last_error"] = err
        return False
    tmp = None
    try:
        with sc.s.get(url, stream=True, timeout=60) as r:
            r.raise_for_status()
            fname = filename_from_cd(r.headers.get("Content-Disposition")) or \
                up.unquote(up.urlparse(r.url).path.rsplit("/", 1)[-1])
            ext = Path(fname).suffix.lower() or ".wav"
            dest = unique_path(Path(cfg["tracks_dir"]) / (make_basename(t, cfg) + ext))
            tmp = dest.with_name(dest.name + ".part")
            with open(tmp, "wb") as fh:
                for chunk in r.iter_content(1 << 16):
                    fh.write(chunk)
            os.replace(tmp, dest)
    except Exception as e:
        if tmp and tmp.exists():
            tmp.unlink()
        log(f"  ✗ {t['name']} : {e}")
        t["last_error"] = str(e)
        return False
    t.pop("last_error", None)
    if ext not in AUDIO_EXT:
        log(f"  ⚠ {t['name']} : fichier non audio reçu ({dest.name}), pas lié")
        t["last_error"] = f"fichier non audio : {dest}"
        return False
    t["local_path"] = str(dest)
    t["match"] = {"method": "download", "at": now_iso(), "original_filename": fname}
    log(f"  ✓ {dest.name}")
    return True


def reconcile_local(entries: list[dict], cfg: dict) -> tuple[int, int]:
    """Vérifie les liens existants, associe automatiquement les fichiers du dossier de sons, puis rattache
    les fichiers restants comme « autre version » d'un son déjà en local (Extended / Radio Edit / DJ Cut…)."""
    files = scan_files(cfg["tracks_dir"], AUDIO_EXT)
    linked = set()
    for t in entries:
        lp = t.get("local_path")
        if lp and Path(lp).exists():
            linked.add(norm_path(lp))
        elif lp:
            log(f"  ⚠ fichier disparu : {lp}")
            t["local_path"], t["match"], t["file"] = None, None, None
        t["alt_paths"] = [p for p in (t.get("alt_paths") or []) if Path(p).exists() and t.get("local_path")]
        linked |= {norm_path(p) for p in t["alt_paths"]}
    free = [f for f in files if norm_path(f["path"]) not in linked]
    for f in free:
        f["duration"] = probe_audio(Path(f["path"])).get("duration")
    todo = [t for t in entries if not t.get("local_path") and (t.get("match") or {}).get("method") != "unlinked"]
    idx = {t["id"]: t for t in entries}
    n = 0
    for tid, f, s in best_pairs(todo, free, cfg["match_threshold"]):
        idx[tid]["local_path"] = f["path"]
        idx[tid]["match"] = {"method": "auto", "score": s, "at": now_iso()}
        linked.add(norm_path(f["path"]))
        n += 1
    owners = [t for t in entries if t.get("local_path")]
    m = Matcher(owners)
    n_alt = 0
    for f in free:
        if norm_path(f["path"]) in linked:
            continue
        s, t = max(((m.score(f, o), o) for o in owners), key=lambda x: x[0], default=(0, None))
        if t and s >= cfg["alt_threshold"] and \
                norm_path(f["path"]) not in {norm_path(p) for p in t.get("alt_rejected") or []}:
            t["alt_paths"].append(f["path"])
            linked.add(norm_path(f["path"]))
            n_alt += 1
    return n, n_alt


def sync_covers(entries: list[dict], cfg: dict) -> int:
    covers_dir = Path(cfg["covers_dir"])
    used = set()
    for t in entries:
        cp = t.get("cover_path")
        if cp and Path(cp).exists():
            used.add(norm_path(cp))
        else:
            t["cover_path"] = None
    want_all = cfg.get("download_covers") == "all"
    need = [t for t in entries if not t.get("cover_path") and (want_all or t.get("local_path"))]
    imgs = [f for f in scan_files(covers_dir, IMG_EXT) if norm_path(f["path"]) not in used]
    idx = {t["id"]: t for t in entries}
    for tid, f, _s in best_pairs(need, imgs, cfg["match_threshold"]):
        idx[tid]["cover_path"] = f["path"]
    need = [t for t in need if not t.get("cover_path") and t.get("artwork_url")]
    lock = threading.Lock()

    def fetch(t):
        url = t["artwork_url"]
        ext = Path(up.urlparse(url).path).suffix.lower() or ".jpg"
        try:
            r = requests.get(url, headers={"User-Agent": UA}, timeout=30)
            r.raise_for_status()
            with lock:
                dest = unique_path(covers_dir / (make_basename(t, cfg) + ext))
                dest.write_bytes(r.content)
            t["cover_path"] = str(dest)
            return True
        except Exception as e:
            log(f"  ✗ cover {t['name']} : {e}")
            return False

    with ThreadPoolExecutor(6) as ex:
        return sum(ex.map(fetch, need))


def sync(download: bool = True, covers: bool = True) -> dict:
    cfg = load_config()
    Path(cfg["tracks_dir"]).mkdir(parents=True, exist_ok=True)
    Path(cfg["covers_dir"]).mkdir(parents=True, exist_ok=True)
    log("Synchro SoundCloud…")
    sc = SoundCloud(load_token())
    with LOCK:
        lib = load_lib()
    old = {t["id"]: t for t in lib["tracks"]}
    fetched = []
    for url in cfg["playlists"]:
        pl, raws = sc.playlist(url)  # une erreur ici annule la synchro (évite de marquer des sons « retirés » à tort)
        fetched.append((url, pl, raws))
        log(f"  {pl.get('title')} : {len(raws)} sons")

    # likes désactivés dans les réglages = liste vide « sûre » : les likes jamais gardés sont oubliés
    liked, likes_ok = [], not cfg.get("likes")
    if cfg.get("likes"):
        try:
            liked = sc.likes(cfg["likes"])
            likes_ok = True
            log(f"  likes : {len(liked)} sons")
        except Exception as e:
            log(f"  ⚠ likes illisibles ({e}) : on garde ceux de la dernière synchro")

    # sons ajoutés à la main : relus à chaque synchro, sauf ceux déjà vus dans une playlist ou un like
    seen = {r["id"] for _u, _p, raws in fetched for r in raws} | {r["id"] for _d, r in liked}
    manual_ids = [tid for tid, o in old.items() if o.get("manual") and tid not in seen]
    manual_raws = []
    for i in range(0, len(manual_ids), 50):
        rr = sc.get("/tracks", ids=",".join(map(str, manual_ids[i:i + 50])))
        rr.raise_for_status()
        manual_raws += [r for r in rr.json() if r.get("id")]
    if manual_ids:
        log(f"  hors playlists (ajoutés à la main) : {len(manual_ids)} sons")

    # où mènent les boutons « Buy it » des sons qu'on n'a pas encore (cache dans .links.json)
    # (pour les likes : seulement ceux que tu as marqués « je le veux »)
    has_local = lambda o: bool(o and o.get("local_path") and Path(o["local_path"]).exists())
    wanted = lambda o: bool(o and o.get("wanted"))
    urls = {r["purchase_url"] for _u, _p, raws in fetched for r in raws
            if r.get("purchase_url") and not has_local(old.get(r["id"]))}
    urls |= {r["purchase_url"] for _d, r in liked
             if r.get("purchase_url") and wanted(old.get(r["id"])) and not has_local(old.get(r["id"]))}
    urls |= {r["purchase_url"] for r in manual_raws if r.get("purchase_url") and not has_local(old.get(r["id"]))}
    link_cache = read_json(LINKS_PATH, {})
    with ThreadPoolExecutor(6) as ex:
        infos = dict(zip(urls, ex.map(lambda u: inspect_link(u, link_cache, sc.s), urls)))
    write_json(LINKS_PATH, link_cache)
    dead = sum(1 for i in infos.values() if i.get("kind") == "gate" and i.get("alive") is False)
    log(f"{len(infos)} lien(s) Buy it analysé(s)" + (f", {dead} gate(s) hors ligne" if dead else ""))

    new: dict[int, dict] = {}
    playlists = []
    for url, pl, raws in fetched:
        slug = pl.get("permalink") or url.rstrip("/").rsplit("/", 1)[-1]
        playlists.append({"slug": slug, "id": pl.get("id"), "source": url,
                          "title": pl.get("title") or slug, "url": pl.get("permalink_url") or url,
                          "artwork_url": artwork(pl.get("artwork_url"), "t300x300"),
                          "track_ids": [r["id"] for r in raws]})
        for raw in raws:
            tid = raw["id"]
            if tid not in new:
                new[tid] = build_entry(raw, old.get(tid), cfg, infos.get)
            if slug not in new[tid]["playlists"]:
                new[tid]["playlists"].append(slug)

    for liked_at, raw in liked:
        tid = raw["id"]
        if tid not in new:
            new[tid] = build_entry(raw, old.get(tid), cfg, infos.get if wanted(old.get(tid)) else None)
        new[tid]["liked_at"] = liked_at

    for raw in manual_raws:
        if raw["id"] not in new:
            new[raw["id"]] = build_entry(raw, old.get(raw["id"]), cfg, infos.get)

    first_likes = likes_ok and not lib.get("likes")
    added = [tid for tid, t in new.items() if tid not in old and not (first_likes and not t["playlists"])] if old else []
    removed = []
    for tid, t in old.items():
        if tid in new:
            continue
        if not likes_ok and t.get("liked_at") and not t.get("playlists"):
            new[tid] = t  # likes pas relus cette fois : on ne touche à rien
            continue
        t["liked_at"] = None
        if t.get("manual"):  # ajouté à la main mais plus lisible sur SoundCloud (supprimé / privé) : on le garde
            t["playlists"], t["sc_unavailable"] = [], True
            new[tid] = t
            continue
        if t.get("local_path") or t.get("wanted") or t.get("playlists") or t.get("removed") or t.get("notes"):
            if not t.get("removed"):
                t["removed"], t["removed_at"], t["playlists"] = True, now_iso(), []
                removed.append(tid)
            new[tid] = t
        # sinon : like retiré d'un son jamais gardé → on l'oublie
    entries = list(new.values())

    n_auto, n_alt = reconcile_local(entries, cfg)
    if n_auto:
        log(f"{n_auto} fichier(s) du dossier de sons associé(s) automatiquement")
    if n_alt:
        log(f"{n_alt} fichier(s) rattaché(s) comme autre version d'un son")

    downloaded = []
    todo = [t for t in entries if not t.get("local_path") and t.get("acquire") == "sc_download"
            and not t.get("ignored") and not t.get("removed") and in_scope(t)]
    if todo and download:
        exp = token_expiry(sc.token)
        if not sc.token:
            log(f"⚠ {len(todo)} son(s) ont le bouton Download SoundCloud mais aucun token n'est configuré "
                f"→ Paramètres › SoundCloud")
        elif exp and exp < time.time():
            log(f"⚠ Token SoundCloud expiré ({fmt_when(exp)}) : {len(todo)} son(s) non téléchargé(s) "
                f"→ recolle le cookie oauth_token dans Paramètres › SoundCloud")
        else:
            log(f"Téléchargement de {len(todo)} son(s) SoundCloud…")
            downloaded = [t["id"] for t in todo if download_track(sc, t, cfg)]

    for t in entries:
        t["file"] = probe_audio(Path(t["local_path"]), t.get("duration"), cfg["lq_kbps"]) if t.get("local_path") else None

    if covers:  # pas de covers pour les likes « à trier »
        n = sync_covers([t for t in entries if in_scope(t)], cfg)
        if n:
            log(f"{n} cover(s) téléchargée(s)")

    for t in entries:
        derive(t)

    scoped = [t for t in entries if in_scope(t) and not t.get("removed")]
    summary = {
        "at": now_iso(),
        "total": len(scoped),
        "local": sum(1 for t in scoped if t["status"] == "local"),
        "triage": sum(1 for t in entries if t["triage"]),
        "added_ids": added, "removed_ids": removed, "downloaded_ids": downloaded,
        "auto_matched": n_auto, "alt_matched": n_alt,
    }
    with LOCK:
        lib = load_lib()
        lib["playlists"] = playlists
        if likes_ok:
            lib["likes"] = ({"url": cfg["likes"], "title": "likes", "track_ids": [r["id"] for _d, r in liked]}
                            if cfg.get("likes") else None)
        lib["tracks"] = entries
        lib["last_sync"] = summary
        save_lib(lib)
        export_rekordbox(lib, cfg)
    log(f"Terminé : {summary['local']}/{summary['total']} en local · {len(added)} nouveau(x) · "
        f"{len(removed)} retiré(s) · {len(downloaded)} téléchargé(s) · {summary['triage']} like(s) à trier")
    return summary


# ───────────────────────────── export rekordbox ─────────────────────────────

_CTRL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f]")
_KIND = {"wav": "WAV File", "mp3": "MP3 File", "aif": "AIFF File", "aiff": "AIFF File",
         "flac": "FLAC File", "m4a": "M4A File", "aac": "M4A File"}


def file_url(p: Path) -> str:
    # Windows : file://localhost/C:/… ; macOS / Linux : file://localhost/Users/… (sans double « / »)
    return "file://localhost/" + up.quote(p.resolve().as_posix().lstrip("/"), safe="/:")


def export_rekordbox(lib: dict, cfg: dict) -> Path:
    entries = [t for t in lib["tracks"] if t.get("local_path") and Path(t["local_path"]).exists()]
    q = lambda v: quoteattr(_CTRL.sub("", str(v if v is not None else "")))
    rows, ids = [], {}  # ids : son -> [TrackID de la version principale, puis des autres versions]
    for t in entries:
        files = [(Path(t["local_path"]), t.get("file") or {}, t.get("title"))]
        files += [(Path(p), probe_audio(Path(p), None, cfg["lq_kbps"]), Path(p).stem)
                  for p in t.get("alt_paths") or [] if Path(p).exists()]
        for path, f, name in files:
            key = len(rows) + 1
            ids.setdefault(t["id"], []).append(key)
            rows.append({
                "TrackID": key, "Name": name, "Artist": t.get("artist"),
                "Genre": t.get("genre") or "", "Kind": _KIND.get(f.get("ext", ""), ""),
                "Size": f.get("size") or "", "TotalTime": int(f.get("duration") or t.get("duration") or 0),
                "DateAdded": (t.get("first_seen") or now_iso())[:10], "BitRate": f.get("kbps") or "",
                "SampleRate": f.get("sample_rate") or "", "Label": t.get("label") or "",
                "Comments": t.get("url") or "", "Location": file_url(path),
            })
    out = ['<?xml version="1.0" encoding="UTF-8"?>', '<DJ_PLAYLISTS Version="1.0.0">',
           '  <PRODUCT Name="rekordbox" Version="6.0.0" Company="AlphaTheta"/>',
           f'  <COLLECTION Entries="{len(rows)}">']
    out += ["    <TRACK " + " ".join(f"{k}={q(v)}" for k, v in r.items()) + "/>" for r in rows]
    out.append("  </COLLECTION>")
    pls = list(lib.get("playlists", []))
    if lib.get("likes"):  # seulement les likes que tu as en local
        pls.append(lib["likes"])
    manual = [t["id"] for t in lib["tracks"] if t.get("manual") and not t.get("playlists")]
    if manual:  # sons ajoutés à la main qui ne sont (plus) dans aucune playlist
        pls.append({"title": "hors playlists", "track_ids": manual})
    out += ["  <PLAYLISTS>", '    <NODE Type="0" Name="ROOT" Count="1">',
            f'      <NODE Type="0" Name={q(cfg["rekordbox_folder"])} Count="{len(pls)}">']
    for pl in pls:
        keys = [k for i in pl["track_ids"] for k in ids.get(i, [])]
        out.append(f'        <NODE Name={q(pl["title"])} Type="1" KeyType="0" Entries="{len(keys)}">')
        out += [f'          <TRACK Key="{k}"/>' for k in keys]
        out.append("        </NODE>")
    out += ["      </NODE>", "    </NODE>", "  </PLAYLISTS>", "</DJ_PLAYLISTS>", ""]
    path = xml_path(cfg)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(out), encoding="utf-8")
    return path


# ───────────────────────────── API (interface) ─────────────────────────────

class ApiError(Exception):
    pass


def _find(lib, tid):
    for t in lib["tracks"]:
        if t["id"] == tid:
            return t
    raise ApiError("Son introuvable")


def _require_idle():
    if SYNC_STATE["running"]:
        raise ApiError("Synchro en cours, réessaie dans un instant")


def api_library() -> dict:
    cfg = load_config()
    with LOCK:
        lib = load_lib()
    linked = set()
    for t in lib["tracks"]:
        lp = t.get("local_path")
        if lp and not Path(lp).exists():
            t["missing_file"], t["local_path"], t["file"] = lp, None, None
        if t.get("local_path"):
            linked.add(norm_path(t["local_path"]))
        t["alt_paths"] = [p for p in t.get("alt_paths") or [] if Path(p).exists()]
        linked |= {norm_path(p) for p in t["alt_paths"]}
        derive(t)
    orphans = [f for f in scan_files(cfg["tracks_dir"], AUDIO_EXT) if norm_path(f["path"]) not in linked]
    m = Matcher(lib["tracks"])
    for f in orphans:
        f["file"] = probe_audio(Path(f["path"]), None, cfg["lq_kbps"])
        f["duration"] = f["file"].get("duration")
        best = max(((m.score(f, t), t) for t in lib["tracks"]), key=lambda x: x[0], default=(0, None))
        if best[1] is not None and best[0] >= 0.65:
            f["suggestion"] = {"id": best[1]["id"], "score": best[0]}
        f.pop("_n", None); f.pop("_nb", None)
    lib["orphans"] = orphans
    lib["token_configured"] = bool(load_token())
    lib["token_expires"] = token_expiry(load_token())
    lib["config"] ={**{k: cfg[k] for k in ("tracks_dir", "covers_dir", "inbox_dirs", "match_threshold",
                                            "ui_accent", "ui_density")},
                     "data_dir": str(DATA), "token_path": str(TOKEN_PATH)}
    lib["xml_path"] = str(xml_path(cfg))
    lib["sync"] = dict(SYNC_STATE)
    return lib


_PROBE_CACHE: dict = {}


def scan_inbox(cfg: dict, since: float | None = None) -> list[dict]:
    """Fichiers audio des dossiers inbox, plus les fichiers audio rangés dans des .zip (sans rien extraire)."""
    items = []
    for d in cfg["inbox_dirs"]:
        d = Path(d)
        if not d.is_dir():
            continue
        for p in d.iterdir():
            try:
                if not p.is_file():
                    continue
                st = p.stat()
            except OSError:
                continue
            # date d'arrivée : création (fichier extrait d'un zip = vieille mtime) ou fin d'écriture
            arrived = max(st.st_mtime, getattr(st, "st_birthtime", 0) or 0)
            if since and arrived <= since:
                continue
            ext = p.suffix.lower()
            base = {"path": str(p), "dir": p.parent.name, "mtime": int(arrived)}
            if ext in AUDIO_EXT:
                items.append({**base, "member": None, "name": p.name, "stem": p.stem, "size": st.st_size})
            elif ext == ".zip":
                try:
                    with zipfile.ZipFile(p) as z:
                        infos = z.infolist()
                except (zipfile.BadZipFile, OSError, ValueError):
                    continue
                for i in infos:
                    name = i.filename.replace("\\", "/")
                    leaf = name.rsplit("/", 1)[-1]
                    if (i.is_dir() or "__MACOSX/" in name or leaf.startswith("._")
                            or Path(leaf).suffix.lower() not in AUDIO_EXT):
                        continue
                    items.append({**base, "member": i.filename, "name": leaf, "stem": Path(leaf).stem,
                                  "dir": p.name, "zip": True, "size": i.file_size})
    return items


def _probe_item(f: dict, cfg: dict, sc_duration=None) -> dict:
    key = (f["path"], f.get("member"), f["mtime"], f["size"], sc_duration)
    if key not in _PROBE_CACHE:
        _PROBE_CACHE[key] = probe_audio(Path(f["path"]), sc_duration, cfg["lq_kbps"],
                                        member=f.get("member"), size=f["size"])
    return _PROBE_CACHE[key]


def _scored_files(files, tracks, cfg, top=3, min_score=0.62):
    m = Matcher(tracks)
    dur = {t["id"]: t.get("duration") for t in tracks}
    for f in files:
        f["file"] = _probe_item(f, cfg)
        f["duration"] = f["file"].get("duration")
        scores = sorted(((m.score(f, t), t["id"]) for t in tracks), reverse=True)[:top]
        f["suggestions"] = [{"id": tid, "score": s} for s, tid in scores if s >= min_score]
        if not f["file"].get("kbps") and f["suggestions"]:  # estimation via la durée SoundCloud
            f["file"] = _probe_item(f, cfg, dur[f["suggestions"][0]["id"]])
        f.pop("_n", None); f.pop("_nb", None)
    files.sort(key=lambda f: (-(f["suggestions"][0]["score"] if f["suggestions"] else 0), -f["mtime"]))
    return files


def api_inbox(since: float | None = None) -> dict:
    started = time.time()  # pris avant le scan pour ne rater aucun fichier arrivé pendant
    cfg = load_config()
    with LOCK:
        lib = load_lib()
    missing = [t for t in lib["tracks"] if not (t.get("local_path") and Path(t["local_path"]).exists())
               and not t.get("removed")]
    files = _scored_files(scan_inbox(cfg, since), missing, cfg)
    if since:
        files = [f for f in files if f["suggestions"]]
    else:  # sans correspondance parmi les manquants : est-ce un doublon d'un son déjà en local ?
        local = [t for t in lib["tracks"] if t.get("local_path")]
        lm = Matcher(local)
        for f in files:
            if not f["suggestions"] and local:
                s, t = max(((lm.score(f, t), t) for t in local), key=lambda x: x[0])
                if s >= 0.8:
                    f["duplicate_of"] = {"id": t["id"], "score": s}
            f.pop("_n", None); f.pop("_nb", None)
    return {"files": files, "dirs": cfg["inbox_dirs"], "now": started}


def api_candidates(tid: int) -> dict:
    cfg = load_config()
    with LOCK:
        lib = load_lib()
    t = _find(lib, tid)
    linked = {norm_path(o["local_path"]) for o in lib["tracks"] if o.get("local_path")}
    linked |= {norm_path(p) for o in lib["tracks"] for p in o.get("alt_paths") or []}
    files = [dict(f, kind="library", member=None) for f in scan_files(cfg["tracks_dir"], AUDIO_EXT)
             if norm_path(f["path"]) not in linked]
    files += [dict(f, kind="inbox") for f in scan_inbox(cfg)]
    m = Matcher([t])
    for f in files:
        f["score"] = m.score(f, t)
        f.pop("_n", None); f.pop("_nb", None)
    files = sorted((f for f in files if f["score"] > 0), key=lambda f: -f["score"])[:25]
    for f in files:
        f["file"] = _probe_item(f, cfg, t.get("duration"))
    return {"files": files}


def _after_change(lib, cfg, t):
    t["file"] = probe_audio(Path(t["local_path"]), t.get("duration"), cfg["lq_kbps"]) if t.get("local_path") else None
    if not t.get("local_path"):
        t["alt_paths"] = []
    derive(t)
    save_lib(lib)
    try:  # un export raté ne doit pas annuler l'import / la liaison
        export_rekordbox(lib, cfg)
    except Exception as e:
        log(f"⚠ rekordbox.xml non mis à jour : {e}")


def api_track(body: dict) -> dict:
    _require_idle()
    with LOCK:
        lib = load_lib()
        t = _find(lib, int(body["id"]))
        if body.get("forget"):  # annule un ajout à la main ; le fichier reste dans le dossier de sons
            if not t.get("manual"):
                raise ApiError("Ce son n'a pas été ajouté à la main")
            t["manual"], t["manual_at"] = False, None
            gone = not t.get("playlists") and not t.get("liked_at")
            if gone:
                lib["tracks"] = [x for x in lib["tracks"] if x is not t]
            else:
                derive(t)
            save_lib(lib)
            try:
                export_rekordbox(lib, load_config())
            except Exception as e:
                log(f"⚠ rekordbox.xml non mis à jour : {e}")
            log(f"Retiré de ta liste : {t.get('name')} (fichier conservé)")
            return {"ok": True, "forgotten": gone}
        if "notes" in body:
            t["notes"] = str(body["notes"])[:4000]
        if "ignored" in body:
            t["ignored"] = bool(body["ignored"])
        if "wanted" in body:
            t["wanted"] = bool(body["wanted"])
            if t["wanted"] and not t.get("local_path") and t.get("purchase_url"):
                # on regarde tout de suite où mène son Buy it (les likes « à trier » ne sont pas analysés)
                cache = read_json(LINKS_PATH, {})
                s = requests.Session()
                s.headers["User-Agent"] = UA
                sc_dl = t.get("acquire") == "sc_download"
                t.update(classify({"purchase_url": t["purchase_url"], "purchase_title": t.get("purchase_title"),
                                   "downloadable": sc_dl, "has_downloads_left": sc_dl},
                                  lambda u: inspect_link(u, cache, s)))
                write_json(LINKS_PATH, cache)
        derive(t)
        save_lib(lib)
    return {"ok": True, "track": t}


def _unlink_path_everywhere(lib, p: Path, keep=None):
    for o in lib["tracks"]:
        if o is keep:
            continue
        if o.get("local_path") and norm_path(o["local_path"]) == norm_path(p):
            o["local_path"], o["match"], o["file"], o["alt_paths"] = None, None, None, []
            derive(o)
        o["alt_paths"] = [a for a in o.get("alt_paths") or [] if norm_path(a) != norm_path(p)]


def api_link(body: dict) -> dict:
    """{id, path} lie un fichier ; {id, path, alt: true} l'ajoute comme autre version ;
    {id, alt_remove: path} retire une autre version ; {id, path: null} délie."""
    _require_idle()
    cfg = load_config()
    with LOCK:
        lib = load_lib()
        t = _find(lib, int(body["id"]))
        path = body.get("path")
        if body.get("alt_remove"):
            p = norm_path(body["alt_remove"])
            t["alt_paths"] = [a for a in t.get("alt_paths") or [] if norm_path(a) != p]
            t["alt_rejected"] = list({*(t.get("alt_rejected") or []), body["alt_remove"]})
        elif body.get("make_main"):  # échange version principale <-> autre version
            p = norm_path(body["make_main"])
            alts = t.get("alt_paths") or []
            new_main = next((a for a in alts if norm_path(a) == p), None)
            if not new_main or not t.get("local_path"):
                raise ApiError("Ce fichier n'est pas une autre version de ce son")
            t["alt_paths"] = [a for a in alts if a != new_main] + [t["local_path"]]
            t["local_path"] = new_main
            t["match"] = {"method": "manual", "at": now_iso()}
        elif path:
            p = Path(path)
            if not p.is_file() or p.suffix.lower() not in AUDIO_EXT or not within(p, [cfg["tracks_dir"]]):
                raise ApiError("Fichier invalide (il doit être dans le dossier de sons)")
            if body.get("alt"):
                if not t.get("local_path"):
                    raise ApiError("Ce son n'a pas encore de fichier principal")
                _unlink_path_everywhere(lib, p, keep=t)
                if norm_path(p) != norm_path(t["local_path"]):
                    t["alt_paths"] = [*(t.get("alt_paths") or []), str(p)]
            else:
                _unlink_path_everywhere(lib, p, keep=t)
                t["alt_paths"] = [a for a in t.get("alt_paths") or [] if norm_path(a) != norm_path(p)]
                t["local_path"] = str(p)
                t["match"] = {"method": "manual", "at": now_iso()}
        else:
            t["local_path"] = None
            t["match"] = {"method": "unlinked", "at": now_iso()}
        _after_change(lib, cfg, t)
    return {"ok": True}


def api_import(body: dict) -> dict:
    _require_idle()
    cfg = load_config()
    src = Path(body["path"])
    member = body.get("member") or None
    if not src.is_file() or not within(src, cfg["inbox_dirs"]):
        raise ApiError("Fichier invalide (il doit être dans un dossier inbox)")
    ext = Path(member or src.name).suffix.lower()
    if ext not in AUDIO_EXT or (member and src.suffix.lower() != ".zip"):
        raise ApiError("Ce n'est pas un fichier audio")
    with LOCK:
        lib = load_lib()
        t = _find(lib, int(body["id"]))
        dest = unique_path(Path(cfg["tracks_dir"]) / (make_basename(t, cfg) + ext))
        if member:  # extrait juste ce fichier du zip (le zip reste dans les Téléchargements)
            tmp = dest.with_name(dest.name + ".part")
            with zipfile.ZipFile(src) as z:
                try:
                    info = z.getinfo(member)
                except KeyError:
                    raise ApiError("Fichier introuvable dans le zip")
                with z.open(info) as fsrc, open(tmp, "wb") as fdst:
                    shutil.copyfileobj(fsrc, fdst, 1 << 20)
            os.replace(tmp, dest)
            original = f"{src.name} › {Path(member).name}"
        else:
            shutil.move(str(src), str(dest))
            original = src.name
        previous = t.get("local_path")
        try:
            t["local_path"] = str(dest)
            t["match"] = {"method": "import", "at": now_iso(), "original_filename": original}
            _after_change(lib, cfg, t)
        except Exception:
            # rien d'enregistré : on remet le fichier où il était, pour ne pas le « perdre » entre deux dossiers
            try:
                if member:
                    dest.unlink(missing_ok=True)
                else:
                    shutil.move(str(dest), str(src))
            except OSError:
                pass
            raise
    log(f"Importé : {original} → {dest.name}" + (f" (ancien fichier conservé : {Path(previous).name})" if previous else ""))
    return {"ok": True, "dest": str(dest)}


def api_reveal(body: dict) -> dict:
    cfg = load_config()
    p = Path(body.get("path") or "")
    roots = [cfg["tracks_dir"], cfg["covers_dir"], *cfg["inbox_dirs"], str(DATA), str(xml_path(cfg).parent)]
    if not p.exists():
        raise ApiError("Ce fichier n'existe pas (encore) : lance une synchro ou un export")
    if not within(p, roots):
        raise ApiError("Chemin non autorisé")
    if os.name == "nt":
        subprocess.Popen(f'explorer /select,"{p.resolve()}"')
    else:
        subprocess.Popen(["open", "-R", str(p)] if sys.platform == "darwin" else ["xdg-open", str(p.parent)])
    return {"ok": True}


def api_rekordbox(_body=None) -> dict:
    cfg = load_config()
    with LOCK:
        lib = load_lib()
        path = export_rekordbox(lib, cfg)
    return {"ok": True, "path": str(path)}


def clean_sc_url(url: str, session) -> str:
    """Normalise un lien SoundCloud collé (lien de partage, mobile, on.soundcloud.com, ?si=…)."""
    url = (url or "").strip()
    if not re.match(r"https?://", url, re.I):
        url = "https://" + url
    p = up.urlparse(url)
    host = p.netloc.lower().removeprefix("www.").removeprefix("m.")
    if host == "on.soundcloud.com":  # lien court de l'appli mobile
        p = up.urlparse(session.get(url, timeout=20, allow_redirects=True).url)
        host = p.netloc.lower().removeprefix("www.").removeprefix("m.")
    if host != "soundcloud.com":
        raise ApiError("Ce n'est pas un lien SoundCloud")
    return "https://soundcloud.com" + p.path.rstrip("/")


def api_playlists(body: dict) -> dict:
    """{add: url} ajoute une playlist à config.json ; {remove: url, slug} la retire. La synchro suit."""
    _require_idle()
    raw_cfg = read_json(CONFIG_PATH, {}) or {}
    urls = list(load_config()["playlists"])
    same = lambda a, b: a.rstrip("/").lower() == b.rstrip("/").lower()
    if body.get("add"):
        sc = SoundCloud()
        url = clean_sc_url(body["add"], sc.s)
        if "/sets/" not in url:
            raise ApiError("Il faut le lien d'une playlist (soundcloud.com/…/sets/…)")
        r = sc.get("/resolve", url=url)
        if r.status_code in (401, 403, 404):
            raise ApiError("Playlist introuvable : si elle est privée, colle le lien de partage complet")
        r.raise_for_status()
        pl = r.json()
        if pl.get("kind") != "playlist":
            raise ApiError("Ce lien n'est pas une playlist")
        with LOCK:
            known = {p.get("id") for p in load_lib()["playlists"]}
        if pl.get("id") in known or any(same(u, url) for u in urls):
            raise ApiError(f"« {pl.get('title')} » est déjà suivie")
        urls.append(url)
        msg = f"Playlist « {pl.get('title')} » ajoutée ({pl.get('track_count', '?')} sons)"
    elif body.get("remove"):
        slug = body.get("slug") or ""
        keep = [u for u in urls if not same(u, body["remove"])
                and not (slug and re.search(rf"/sets/{re.escape(slug)}(?:/|$)", u, re.I))]
        if len(keep) == len(urls):
            raise ApiError("Playlist introuvable dans config.json")
        urls = keep
        msg = "Playlist retirée (aucun fichier supprimé)"
    else:
        raise ApiError("Rien à faire")
    raw_cfg["playlists"] = urls
    write_json(CONFIG_PATH, raw_cfg)
    log(msg)
    return {"ok": True, "message": msg}


# ── sons ajoutés à la main : un fichier en local qui n'est dans aucune de tes playlists ──
# Le son devient une source à lui seul (champ « manual ») : la synchro le relit à chaque fois. Tant qu'il n'est dans
# aucune playlist il porte le tag « hors playlists » ; ajouté à une playlist, le tag disparaît ; retiré, il revient.

def _looks_like_url(q: str) -> bool:
    return bool(re.match(r"(https?://)?((www|m|on)\.)?soundcloud\.com/", q.strip(), re.I))


def _resolve_track(sc: SoundCloud, url: str) -> dict:
    url = clean_sc_url(url, sc.s)
    if "/sets/" in url:
        raise ApiError("C'est le lien d'une playlist : colle le lien du son lui-même")
    r = sc.get("/resolve", url=url)
    if r.status_code in (401, 403, 404):
        raise ApiError("Son introuvable sur SoundCloud (supprimé, privé, ou lien incomplet)")
    r.raise_for_status()
    raw = r.json()
    if raw.get("kind") != "track":
        raise ApiError("Ce lien n'est pas celui d'un son (profil ou playlist ?)")
    return raw


def _sc_brief(raw: dict, known: dict) -> dict:
    user = raw.get("user") or {}
    artist, title = split_artist_title(raw.get("title") or "", raw)
    t = known.get(raw["id"])
    return {"id": raw["id"], "url": raw.get("permalink_url"), "title": title, "artist": artist,
            "uploader": user.get("username"),
            "duration": round((raw.get("full_duration") or raw.get("duration") or 0) / 1000, 1),
            "artwork": artwork(raw.get("artwork_url") or user.get("avatar_url"), "large"),
            "plays": raw.get("playback_count"), "created_at": raw.get("created_at"),
            "known": {"playlists": t.get("playlists") or [], "liked": bool(t.get("liked_at")),
                      "triage": bool(t.get("triage")), "manual": bool(t.get("manual")),
                      "local": bool(t.get("local_path"))} if t else None}


def api_sc_search(q: str) -> dict:
    """Recherche de sons sur SoundCloud, ou résolution d'un lien collé."""
    q = (q or "").strip()[:200]
    if not q:
        return {"results": []}
    sc = SoundCloud()
    with LOCK:
        known = {t["id"]: t for t in load_lib()["tracks"]}
    if _looks_like_url(q):
        return {"results": [_sc_brief(_resolve_track(sc, q), known)], "by_link": True}
    if re.match(r"(https?://|www\.)", q, re.I):
        raise ApiError("Ce n'est pas un lien SoundCloud : colle le lien du son sur soundcloud.com, ou tape son titre")
    r = sc.get("/search/tracks", q=q, limit=15, linked_partitioning=1)
    r.raise_for_status()
    raws = [x for x in r.json().get("collection", []) if x.get("kind") == "track" and x.get("id")]
    return {"results": [_sc_brief(x, known) for x in raws]}


def _fetch_cover(t: dict, cfg: dict) -> str | None:
    url = t.get("artwork_url")
    if not url:
        return None
    r = requests.get(url, headers={"User-Agent": UA}, timeout=30)
    r.raise_for_status()
    Path(cfg["covers_dir"]).mkdir(parents=True, exist_ok=True)
    ext = Path(up.urlparse(url).path).suffix.lower() or ".jpg"
    dest = unique_path(Path(cfg["covers_dir"]) / (make_basename(t, cfg) + ext))
    dest.write_bytes(r.content)
    return str(dest)


def api_adopt(body: dict) -> dict:
    """{id | url, path?, member?, mode: "link" | "import"} : ajoute un son SoundCloud à ta liste (hors playlists),
    puis lie le fichier de ton dossier de sons (mode link) ou importe celui de l'Inbox (mode import)."""
    _require_idle()
    cfg = load_config()
    sc = SoundCloud()
    if body.get("url"):
        raw = _resolve_track(sc, body["url"])
    else:
        r = sc.get("/tracks", ids=str(int(body["id"])))
        r.raise_for_status()
        raw = next((x for x in r.json() if x.get("id") == int(body["id"])), None)
        if not raw:
            raise ApiError("Son introuvable sur SoundCloud")
    cache = read_json(LINKS_PATH, {})
    entry = build_entry(raw, None, cfg, lambda u: inspect_link(u, cache, sc.s))  # hors du verrou : réseau
    write_json(LINKS_PATH, cache)
    with LOCK:
        lib = load_lib()
        t = next((x for x in lib["tracks"] if x["id"] == raw["id"]), None)
        new = t is None
        if new:
            t = entry
            lib["tracks"].append(t)
        t["manual"], t["manual_at"], t["removed"] = True, t.get("manual_at") or now_iso(), False
        derive(t)
        save_lib(lib)
    label = f"{t['artist']} - {t['title']}" if t.get("artist") else t["title"]
    log(f"Ajouté à la main : {label}" + ("" if new else " (déjà connu)"))
    res = {"ok": True, "id": t["id"], "title": label, "new": new, "in_playlists": bool(t.get("playlists"))}
    if body.get("path"):  # le fichier : erreurs remontées telles quelles (le son reste ajouté)
        if body.get("mode") == "import":
            res.update(api_import({"id": t["id"], "path": body["path"], "member": body.get("member")}))
        else:
            api_link({"id": t["id"], "path": body["path"]})
    with LOCK:
        lib = load_lib()
        t = _find(lib, raw["id"])
        if not t.get("cover_path") and (cfg.get("download_covers") == "all" or t.get("local_path")):
            try:
                t["cover_path"] = _fetch_cover(t, cfg)
                save_lib(lib)
            except Exception as e:
                log(f"  ✗ cover {t['name']} : {e}")
    return res


# ── paramètres ──

SETTINGS_KEYS = ("tracks_dir", "covers_dir", "inbox_dirs", "rekordbox_xml", "likes", "sync_on_start",
                 "filename_template", "cover_size", "download_covers", "lq_kbps", "match_threshold",
                 "alt_threshold", "rekordbox_folder", "ui_accent", "ui_density")


def _sc_me(token: str) -> str | None:
    """Pseudo SoundCloud associé au token (None si refusé)."""
    s = SoundCloud()
    r = s.s.get(f"{API}/me", params={"client_id": s.cid}, headers={"Authorization": f"OAuth {token}"}, timeout=15)
    return r.json().get("username") if r.status_code == 200 else None


def api_settings_get() -> dict:
    cfg = load_config()
    return {"config": {k: cfg[k] for k in SETTINGS_KEYS}, "defaults": {k: DEFAULT_CONFIG[k] for k in SETTINGS_KEYS},
            "xml_effective": str(xml_path(cfg)), "data_dir": str(DATA), "log_file": str(LOG_FILE),
            "token_configured": bool(load_token()), "token_from_env": bool(os.environ.get("SC_OAUTH_TOKEN")),
            "token_expires": token_expiry(load_token()), "can_pick": APP_WINDOW is not None, "version": __version__, "accents": ACCENTS}


def _abs_dir(value, label: str, create: bool) -> str:
    p = Path(str(value or "").strip().strip('"')).expanduser()
    if not str(value or "").strip() or not p.is_absolute():
        raise ApiError(f"{label} : il faut un chemin complet, par exemple {MUSIC_DIR / 'Wavhunt'}")
    if not p.is_dir():
        if not create:
            raise ApiError(f"{label} : dossier introuvable ({p})")
        p.mkdir(parents=True, exist_ok=True)
    return str(p)


def _likes_url(value) -> str:
    v = str(value or "").strip()
    if not v:
        return ""
    sc = SoundCloud()
    url = clean_sc_url(v, sc.s)
    parts = up.urlparse(url).path.strip("/").split("/")
    if not parts[0] or len(parts) > 2 or (len(parts) == 2 and parts[1] != "likes"):
        raise ApiError("Pour les likes, colle le lien de ton profil (soundcloud.com/ton-pseudo)")
    r = sc.get("/resolve", url=f"https://soundcloud.com/{parts[0]}")
    if r.status_code != 200 or r.json().get("kind") != "user":
        raise ApiError("Profil SoundCloud introuvable")
    return f"https://soundcloud.com/{parts[0]}/likes"


def api_settings_save(body: dict) -> dict:
    """Enregistre un ou plusieurs réglages après vérification."""
    _require_idle()
    ch = {}
    for k, v in body.items():
        if k == "tracks_dir":
            ch[k] = _abs_dir(v, "Dossier des sons", create=True)
        elif k == "covers_dir":
            ch[k] = _abs_dir(v, "Dossier des covers", create=True)
        elif k == "inbox_dirs":
            if not isinstance(v, list):
                raise ApiError("Liste de dossiers attendue")
            dirs = []
            for d in v:
                d = _abs_dir(d, "Dossier surveillé", create=False)
                if norm_path(d) not in {norm_path(x) for x in dirs}:
                    dirs.append(d)
            ch[k] = dirs
        elif k == "rekordbox_xml":
            v = str(v or "").strip().strip('"')
            if v:
                p = Path(v).expanduser()
                if p.is_dir() or not p.suffix:
                    p = p / "rekordbox.xml"
                if not p.is_absolute() or p.suffix.lower() != ".xml":
                    raise ApiError("rekordbox.xml : chemin complet d'un fichier .xml (ou d'un dossier) attendu")
                p.parent.mkdir(parents=True, exist_ok=True)
                v = str(p)
            ch[k] = v
        elif k == "likes":
            ch[k] = _likes_url(v)
        elif k == "filename_template":
            v = str(v or "").strip()
            if "{title}" not in v:
                raise ApiError("Le modèle de nom doit contenir {title}")
            try:
                v.format(artist="a", title="t", uploader="u", id=1)
            except (KeyError, IndexError, ValueError):
                raise ApiError("Modèle de nom invalide : utilise {artist}, {title}, {uploader} ou {id}")
            ch[k] = v
        elif k in ("cover_size", "download_covers", "ui_accent", "ui_density"):
            allowed = {"cover_size": ("t500x500", "original"), "download_covers": ("all", "downloaded"),
                       "ui_accent": ACCENTS, "ui_density": ("comfortable", "compact")}[k]
            if v not in allowed:
                raise ApiError(f"Valeur invalide pour {k}")
            ch[k] = v
        elif k in ("match_threshold", "alt_threshold"):
            try:
                f = round(float(v), 2)
            except (TypeError, ValueError):
                raise ApiError("Nombre attendu")
            if not 0.5 <= f <= 0.99:
                raise ApiError("Le seuil doit être entre 0.50 et 0.99")
            ch[k] = f
        elif k == "lq_kbps":
            if int(v) not in (128, 192, 250, 320):
                raise ApiError("Seuil LQ invalide")
            ch[k] = int(v)
        elif k == "rekordbox_folder":
            v = str(v or "").strip()
            if not v or len(v) > 60:
                raise ApiError("Nom du dossier rekordbox : 1 à 60 caractères")
            ch[k] = v
        elif k == "sync_on_start":
            ch[k] = bool(v)
        else:
            raise ApiError(f"Réglage inconnu : {k}")
    raw = read_json(CONFIG_PATH, {}) or {}
    raw.update(ch)
    write_json(CONFIG_PATH, raw)
    if ch.keys() & {"tracks_dir", "rekordbox_xml", "rekordbox_folder"}:
        try:
            with LOCK:
                export_rekordbox(load_lib(), load_config())
        except Exception as e:
            log(f"⚠ rekordbox.xml non mis à jour : {e}")
    if ch.keys() - {"ui_accent", "ui_density"}:
        log("Réglages modifiés : " + ", ".join(sorted(ch)))
    return api_settings_get()


def api_token(body: dict) -> dict:
    """Enregistre (ou retire) le token SoundCloud de l'utilisateur, après vérification auprès de SoundCloud.
    Le token n'est jamais renvoyé à l'interface."""
    tok = clean_token(body.get("token"))
    if not tok:
        TOKEN_PATH.unlink(missing_ok=True)
        log("Token SoundCloud retiré")
        return {"token_configured": bool(load_token()), "username": None, "token_expires": None}
    if not token_looks_valid(tok):
        raise ApiError("Ça ne ressemble pas à un token SoundCloud : copie seulement la valeur du cookie "
                       "oauth_token (elle commence en général par eyJ…)")
    exp = token_expiry(tok)
    if exp and exp < time.time():
        raise ApiError(f"Ce token a expiré ({fmt_when(exp)}). SoundCloud le renouvelle toutes les 24 h : "
                       "recopie la valeur actuelle du cookie oauth_token.")
    try:
        user = _sc_me(tok)
    except requests.RequestException:
        raise ApiError("Impossible de joindre SoundCloud pour vérifier le token (connexion internet ?)")
    if not user:
        raise ApiError("SoundCloud refuse ce token (expiré ou mal copié)")
    TOKEN_PATH.write_text(tok, encoding="utf-8")
    log(f"Token SoundCloud enregistré ({user}" + (f", expire {fmt_when(exp)})" if exp else ")"))
    return {"token_configured": True, "username": user, "token_expires": exp}


def api_pick_folder(body: dict) -> dict:
    """Ouvre le sélecteur de dossier natif (seulement dans la fenêtre de l'application)."""
    if APP_WINDOW is None:
        raise ApiError("Le sélecteur de dossier n'existe que dans l'application : colle le chemin à la main.")
    import webview
    kind = getattr(getattr(webview, "FileDialog", None), "FOLDER", None) or getattr(webview, "FOLDER_DIALOG")
    start = str(body.get("start") or "")
    res = APP_WINDOW.create_file_dialog(kind, directory=start if start and Path(start).is_dir() else "")
    path = (res[0] if isinstance(res, (list, tuple)) else res) if res else None
    return {"path": path}


def start_sync(download: bool, covers: bool = True) -> bool:
    with LOCK:
        if SYNC_STATE["running"]:
            return False
        SYNC_STATE.update(running=True, started_at=now_iso(), error=None, summary=None)

    def run():
        try:
            SYNC_STATE["summary"] = sync(download=download, covers=covers)
        except Exception as e:
            log(f"✗ Erreur : {e}")
            SYNC_STATE["error"] = str(e)
        finally:
            SYNC_STATE.update(running=False, finished_at=now_iso())

    threading.Thread(target=run, daemon=True).start()
    return True


class Handler(BaseHTTPRequestHandler):
    server_version = "HQTracks/1.0"

    def log_message(self, *_a):
        pass

    def _host_ok(self) -> bool:
        return (self.headers.get("Host") or "").split(":")[0] in ("127.0.0.1", "localhost")

    def _send(self, code: int, body: bytes, ctype: str):
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def _json(self, obj, code=200):
        self._send(code, json.dumps(obj, ensure_ascii=False).encode("utf-8"), "application/json; charset=utf-8")

    def do_GET(self):
        if not self._host_ok():
            return self.send_error(403)
        u = up.urlparse(self.path)
        q = up.parse_qs(u.query)
        try:
            if u.path in ("/", "/index.html"):
                return self._send(200, UI_PATH.read_bytes(), "text/html; charset=utf-8")
            if u.path == "/api/settings":
                return self._json(api_settings_get())
            if u.path == "/api/library":
                return self._json(api_library())
            if u.path == "/api/inbox":
                return self._json(api_inbox(float(q["since"][0]) if q.get("since") else None))
            if u.path == "/api/peaks":
                cfg = load_config()
                p = Path(q.get("path", [""])[0])
                ok = p.suffix.lower() == ".wav" and p.is_file() and within(p, [cfg["tracks_dir"], *cfg["inbox_dirs"]])
                return self._json({"peaks": wav_peaks(p) if ok else None})
            if u.path == "/api/candidates":
                return self._json(api_candidates(int(q["id"][0])))
            if u.path == "/api/sc-search":
                return self._json(api_sc_search(q.get("q", [""])[0]))
            if u.path == "/api/status":
                return self._json({**SYNC_STATE, "log": LOG[-300:]})
            if u.path == "/media":
                return self._media(q.get("path", [""])[0])
            self.send_error(404)
        except ApiError as e:
            self._json({"error": str(e)}, 400)
        except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
            pass
        except Exception as e:
            log(f"✗ {u.path} : {e}")
            self._json({"error": str(e)}, 500)

    def do_POST(self):
        if not self._host_ok() or self.headers.get("X-HQ") != "1":
            return self.send_error(403)
        u = up.urlparse(self.path)
        try:
            n = int(self.headers.get("Content-Length") or 0)
            body = json.loads(self.rfile.read(n) or b"{}")
            routes = {"/api/settings": api_settings_save, "/api/token": api_token, "/api/pick-folder": api_pick_folder,
                      "/api/track": api_track, "/api/link": api_link, "/api/import": api_import,
                      "/api/reveal": api_reveal, "/api/rekordbox": api_rekordbox, "/api/adopt": api_adopt}
            if u.path == "/api/playlists":  # modifie config.json puis relance une synchro
                res = api_playlists(body)
                start_sync(bool(body.get("download", True)))
                return self._json(res)
            if u.path == "/api/sync":
                ok = start_sync(bool(body.get("download", True)), bool(body.get("covers", True)))
                return self._json({"ok": ok, "running": True})
            if u.path in routes:
                return self._json(routes[u.path](body))
            self.send_error(404)
        except ApiError as e:
            self._json({"error": str(e)}, 400)
        except Exception as e:
            log(f"✗ {u.path} : {e}")
            self._json({"error": str(e)}, 500)

    def _media(self, path: str):
        cfg = load_config()
        p = Path(path) if path else None
        if not p or not p.is_file() or not within(p, [cfg["tracks_dir"], cfg["covers_dir"], *cfg["inbox_dirs"]]):
            return self.send_error(404)
        size = p.stat().st_size
        ctype = mimetypes.guess_type(p.name)[0] or "application/octet-stream"
        start, end = 0, size - 1
        m = re.match(r"bytes=(\d*)-(\d*)", self.headers.get("Range") or "")
        if m and (m.group(1) or m.group(2)):
            if m.group(1):
                start = int(m.group(1))
                end = int(m.group(2)) if m.group(2) else size - 1
            else:
                start = max(0, size - int(m.group(2)))
            end = min(end, size - 1)
            if start > end:
                self.send_response(416)
                self.send_header("Content-Range", f"bytes */{size}")
                return self.end_headers()
            self.send_response(206)
            self.send_header("Content-Range", f"bytes {start}-{end}/{size}")
        else:
            self.send_response(200)
        self.send_header("Content-Type", ctype)
        self.send_header("Accept-Ranges", "bytes")
        self.send_header("Content-Length", str(end - start + 1))
        if p.suffix.lower() in IMG_EXT:
            self.send_header("Cache-Control", "max-age=86400")
        self.end_headers()
        with open(p, "rb") as f:
            f.seek(start)
            remaining = end - start + 1
            while remaining > 0:
                chunk = f.read(min(1 << 16, remaining))
                if not chunk:
                    break
                self.wfile.write(chunk)
                remaining -= len(chunk)


class Server(ThreadingHTTPServer):
    """Sous Windows, SO_REUSEADDR laisse deux serveurs écouter le même port (et se voler les requêtes) :
    on y réserve le port en exclusivité pour qu'une 2e instance le voie occupé."""
    daemon_threads = True
    allow_reuse_address = os.name != "nt"

    def server_bind(self):
        if os.name == "nt" and hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
            self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        super().server_bind()


def serve(port: int, open_browser: bool = True):
    httpd = Server(("127.0.0.1", port), Handler)
    url = f"http://127.0.0.1:{port}/"
    log(f"Interface : {url}  (Ctrl+C pour arrêter)")
    if load_config().get("sync_on_start"):
        start_sync(download=True)
    if open_browser:
        threading.Timer(0.6, lambda: webbrowser.open(url)).start()
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        pass


def _start_server(port: int):
    """Démarre l'API en arrière-plan. Renvoie (serveur ou None si une instance tourne déjà, url)."""
    try:
        httpd = Server(("127.0.0.1", port), Handler)
    except OSError:
        url = f"http://127.0.0.1:{port}/"
        try:  # le port est pris : est-ce déjà Wavhunt ? on s'y branche
            requests.get(url + "api/status", timeout=2).raise_for_status()
            log("Wavhunt tourne déjà : nouvelle fenêtre sur l'instance existante")
            return None, url
        except Exception:  # port pris par autre chose : on en prend un libre
            httpd = Server(("127.0.0.1", 0), Handler)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    return httpd, f"http://127.0.0.1:{httpd.server_address[1]}/"


def _window_size(webview) -> tuple[int, int]:
    try:
        s = webview.screens[0]
        return min(1440, s.width - 60), min(900, s.height - 90)
    except Exception:
        return 1280, 800


def run_app(port: int, smoke_test: bool = False) -> int:
    """Application de bureau : l'interface dans une vraie fenêtre (pywebview), sans navigateur ni console.
    Les liens externes (gates, stores, SoundCloud) s'ouvrent dans le navigateur habituel."""
    try:
        import webview
    except ImportError:
        log("pywebview n'est pas installé (python -m pip install pywebview) : ouverture dans le navigateur")
        serve(port)
        return 0
    for s in (sys.stdout, sys.stderr):  # sans console, pywebview met un fichier nul en cp1252 : on le passe en UTF-8
        try:
            s.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass
    if os.name == "nt":  # barre des tâches : l'icône de Wavhunt, pas celle de Python, et un groupe à part
        try:
            import ctypes
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(APP_TITLE)
        except Exception:
            pass
    httpd, url = _start_server(port)
    w, h = _window_size(webview)
    win = webview.create_window(APP_TITLE, url, width=w, height=h, min_size=(900, 600),
                                background_color="#09090B", text_select=True)
    global APP_WINDOW
    APP_WINDOW = win
    if httpd and not smoke_test and load_config().get("sync_on_start"):
        start_sync(download=True)
    result = {"ok": not smoke_test}

    def smoke():  # test automatique : la page charge-t-elle la bibliothèque ?
        js = ("JSON.stringify({title: document.title, tracks: (typeof LIB !== 'undefined' && LIB) ? LIB.tracks.length : null,"
              " rows: document.querySelectorAll('#rows tr').length, view: S.tab,"
              " empty: document.querySelector('#noRows').hidden ? null : document.querySelector('#noRows').innerText})")
        for _ in range(60):
            time.sleep(0.5)
            try:
                state = json.loads(win.evaluate_js(js) or "{}")
            except Exception:
                continue
            if state.get("tracks") is not None:
                log(f"Smoke test OK : {state}")
                result["ok"] = True
                break
        else:
            log("Smoke test : la bibliothèque ne s'est pas chargée")
        win.destroy()

    storage = DATA / "webview"  # garde le localStorage (volume, vue, filtres) entre deux lancements
    storage.mkdir(exist_ok=True)
    log(f"Application : {url}")
    icon = RES / "branding" / "wavhunt.ico"
    webview.start(smoke if smoke_test else None, private_mode=False, storage_path=str(storage),
                  icon=str(icon) if icon.exists() and os.name == "nt" else None)  # macOS : icône du bundle .app
    if httpd:
        httpd.shutdown()
    return 0 if result["ok"] else 1


def main():
    ap = argparse.ArgumentParser(description="Wavhunt (SoundCloud → fichiers HQ → rekordbox)")
    sub = ap.add_subparsers(dest="cmd")
    s = sub.add_parser("sync", help="synchroniser les playlists SoundCloud")
    s.add_argument("--no-download", action="store_true", help="ne pas télécharger les DL SoundCloud")
    s.add_argument("--no-covers", action="store_true", help="ne pas télécharger les covers")
    p = sub.add_parser("app", help="ouvrir l'application (fenêtre) — commande par défaut")
    p.add_argument("--port", type=int)
    p.add_argument("--smoke-test", action="store_true", help="ouvre, vérifie que tout charge, puis ferme")
    v = sub.add_parser("serve", help="interface dans le navigateur")
    v.add_argument("--port", type=int)
    v.add_argument("--no-browser", action="store_true")
    sub.add_parser("rekordbox", help="régénérer rekordbox.xml")
    a = ap.parse_args()
    migrate_legacy()
    cfg = load_config()
    if a.cmd == "sync":
        sync(download=not a.no_download, covers=not a.no_covers)
    elif a.cmd == "rekordbox":
        print(api_rekordbox()["path"])
    elif a.cmd == "serve":
        serve(a.port or cfg["port"], open_browser=not a.no_browser)
    else:
        sys.exit(run_app(getattr(a, "port", None) or cfg["port"], getattr(a, "smoke_test", False)))


if __name__ == "__main__":
    main()
