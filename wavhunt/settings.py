"""Paramètres, token SoundCloud, sélecteurs de dossier et d'image (fenêtre de l'application)."""
from __future__ import annotations

import os
import time
import urllib.parse as up
from pathlib import Path

import requests

from . import __version__
from . import core
from .core import (
    ACCENTS, API, ApiError, CONFIG_PATH, DATA, DEFAULT_CONFIG, LOG_FILE, MUSIC_DIR, TOKEN_PATH, clean_token,
    fmt_when, load_config, load_token, log, norm_path, read_json, require_idle, token_expiry,
    token_looks_valid, within, write_json, xml_path
)
from .soundcloud import SoundCloud, clean_sc_url
from .rekordbox import aiff_folder, export_now
from . import analysis


SETTINGS_KEYS = ("tracks_dir", "covers_dir", "inbox_dirs", "rekordbox_xml", "likes", "sync_on_start", "write_tags", "aiff_enabled", "aiff_dir",
                 "filename_template", "cover_size", "download_covers", "lq_kbps", "match_threshold",
                 "alt_threshold", "rekordbox_folder", "ui_accent", "ui_density", "detect_keys", "key_notation", "export_grid")


def _sc_me(token: str) -> str | None:
    """Pseudo SoundCloud associé au token (None si refusé)."""
    s = SoundCloud()
    r = s.s.get(f"{API}/me", params={"client_id": s.cid}, headers={"Authorization": f"OAuth {token}"}, timeout=15)
    return r.json().get("username") if r.status_code == 200 else None


def api_settings_get() -> dict:
    cfg = load_config()
    return {"config": {k: cfg[k] for k in SETTINGS_KEYS}, "defaults": {k: DEFAULT_CONFIG[k] for k in SETTINGS_KEYS},
            "xml_effective": str(xml_path(cfg)), "aiff_effective": str(aiff_folder(cfg)),
            "data_dir": str(DATA), "log_file": str(LOG_FILE),
            "token_configured": bool(load_token()), "token_from_env": bool(os.environ.get("SC_OAUTH_TOKEN")),
            "token_expires": token_expiry(load_token()), "can_pick": core.APP_WINDOW is not None, "version": __version__, "accents": ACCENTS}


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
    require_idle()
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
        elif k == "aiff_dir":
            v = str(v or "").strip().strip('"')
            if v:
                v = _abs_dir(v, "Dossier AIFF", create=True)
                tracks = body.get("tracks_dir") or load_config()["tracks_dir"]
                if within(Path(v), [tracks]) or within(Path(tracks), [v]):
                    raise ApiError("Dossier AIFF : choisis un dossier à côté de ton dossier de sons, pas dedans")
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
        elif k in ("sync_on_start", "write_tags", "aiff_enabled", "detect_keys", "export_grid"):
            ch[k] = bool(v)
        elif k == "key_notation":
            if v not in ("camelot", "classic", "openkey"):
                raise ApiError("Notation de tonalité inconnue")
            ch[k] = v
        else:
            raise ApiError(f"Réglage inconnu : {k}")
    raw = read_json(CONFIG_PATH, {}) or {}
    raw.update(ch)
    write_json(CONFIG_PATH, raw)
    if "detect_keys" in ch:  # activée : on analyse ce qui manque ; désactivée : on arrête après le fichier en cours
        analysis.start() if ch["detect_keys"] else analysis.stop()
    if ch.keys() & {"tracks_dir", "rekordbox_xml", "rekordbox_folder", "detect_keys", "export_grid"}:
        try:
            export_now()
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
    if core.APP_WINDOW is None:
        raise ApiError("Le sélecteur de dossier n'existe que dans l'application : colle le chemin à la main.")
    import webview
    kind = getattr(getattr(webview, "FileDialog", None), "FOLDER", None) or getattr(webview, "FOLDER_DIALOG")
    start = str(body.get("start") or "")
    res = core.APP_WINDOW.create_file_dialog(kind, directory=start if start and Path(start).is_dir() else "")
    path = (res[0] if isinstance(res, (list, tuple)) else res) if res else None
    return {"path": path}


def api_pick_image(body: dict) -> dict:
    """Ouvre le sélecteur de fichier natif sur les images (cover d'un son hors SoundCloud), seulement dans la fenêtre
    de l'application. Ne lit ni ne copie rien : la création du son vérifie et copie l'image choisie."""
    if core.APP_WINDOW is None:
        raise ApiError("Le sélecteur d'image n'existe que dans l'application : colle le chemin à la main.")
    import webview
    kind = getattr(getattr(webview, "FileDialog", None), "OPEN", None) or getattr(webview, "OPEN_DIALOG")
    types = ("Images (*.jpg;*.jpeg;*.png;*.webp)", "Tous les fichiers (*.*)")
    res = core.APP_WINDOW.create_file_dialog(kind, allow_multiple=False, file_types=types)
    path = (res[0] if isinstance(res, (list, tuple)) else res) if res else None
    return {"path": path}
