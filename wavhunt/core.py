"""Socle commun : nom et dossiers de l'app, réglages, journal, fichiers JSON, bibliothèque,
token SoundCloud, chemins de fichiers et erreurs renvoyées à l'interface."""
from __future__ import annotations

import base64
import json
import os
import re
import shutil
import sys
import threading
from datetime import datetime, timezone
from pathlib import Path


APP_TITLE = "Wavhunt"
APP_NAME = "Wavhunt"        # nom du dossier de données
OLD_APP_NAME = "HQ-tracks"  # ancien nom : ses données sont recopiées une fois (voir _data_dir)


HERE = Path(__file__).resolve().parent.parent  # dossier du programme (sc-manager), au-dessus de wavhunt/
RES = Path(getattr(sys, "_MEIPASS", HERE))  # fichiers du programme (dossier ui/) ; dossier temporaire dans un .exe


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
    "rekordbox_collection": "",  # export XML de ta collection rekordbox à reprendre ; vide = Musique\rekordbox-collection.xml
    "filename_template": "{artist} - {title}",
    "cover_size": "t500x500",
    "download_covers": "all",
    "match_threshold": 0.75,
    "alt_threshold": 0.85,
    "lq_kbps": 250,
    "port": 8765,
    "rekordbox_folder": "SoundCloud",
    "sync_on_start": False,
    "write_tags": True,  # compléter titre/artiste/cover dans les fichiers importés, liés ou téléchargés
    "aiff_enabled": False,  # dossier AIFF « prêt pour rekordbox » tenu à jour (les originaux ne bougent pas)
    "aiff_dir": "",  # vide = « <dossier de sons> AIFF », à côté
    "detect_keys": True,  # tonalité (modèle d'OpenKeyScan) et BPM/grille des fichiers, en tâche de fond
    "export_grid": True,  # BPM + grille (calée sur le kick) dans rekordbox.xml, à la place de l'analyse rekordbox
    "key_notation": "camelot",  # affichage : camelot (8A), classic (Am) ou openkey (1m)
    "ui_accent": "acid",
    "ui_density": "comfortable",
}
ACCENTS = ("acid", "menthe", "cyan", "glacier", "lavande", "rose", "ambre", "blanc")
APP_WINDOW = None  # fenêtre pywebview (mode application), posée par desktop.run_app : sélecteurs de dossier natifs

LOG: list[str] = []
LOCK = threading.RLock()
SYNC_STATE = {"running": False, "started_at": None, "finished_at": None, "error": None, "summary": None}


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
    lib.setdefault("ignored_files", [])  # fichiers non liés que l'utilisateur ne veut pas lier (« chemin|membre du zip »)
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


class ApiError(Exception):
    pass


def find_track(lib, tid):
    for t in lib["tracks"]:
        if t["id"] == tid:
            return t
    raise ApiError("Son introuvable")


def require_idle():
    if SYNC_STATE["running"]:
        raise ApiError("Synchro en cours, réessaie dans un instant")
