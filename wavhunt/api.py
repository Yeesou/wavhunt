"""Actions de l'interface sur la bibliothèque : sons, liens, imports, playlists, tags, dossier AIFF, export."""
from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
import zipfile
from pathlib import Path

import requests

from .core import (
    AUDIO_EXT, ApiError, CONFIG_PATH, DATA, LINKS_PATH, LOCK, SYNC_STATE, TOKEN_PATH, UA, find_track, load_config,
    load_lib, load_token, log, make_basename, norm_path, now_iso, read_json, require_idle, save_lib, scan_files,
    token_expiry, unique_path, within, write_json, xml_path
)
from .matching import Matcher
from .audio import probe_audio
from .soundcloud import SoundCloud, clean_sc_url
from .links import classify, inspect_link
from .library import derive
from .tags import tag_track_files
from .rekordbox import aiff_folder, export_rekordbox, mirror_all, mirror_taken, mirror_track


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
    lib["ignored_files"] = [k for k in lib.get("ignored_files") or [] if Path(k.split("|")[0]).exists()]
    lib["token_configured"] = bool(load_token())
    lib["token_expires"] = token_expiry(load_token())
    lib["config"] ={**{k: cfg[k] for k in ("tracks_dir", "covers_dir", "inbox_dirs", "match_threshold",
                                            "ui_accent", "ui_density")},
                     "data_dir": str(DATA), "token_path": str(TOKEN_PATH)}
    lib["xml_path"] = str(xml_path(cfg))
    lib["sync"] = dict(SYNC_STATE)
    return lib


def _after_change(lib, cfg, t):
    if cfg.get("write_tags") and t.get("local_path"):  # réglage « taguer les nouveaux fichiers »
        tag_track_files(t, cfg)
    t["file"] = probe_audio(Path(t["local_path"]), t.get("duration"), cfg["lq_kbps"]) if t.get("local_path") else None
    if not t.get("local_path"):
        t["alt_paths"] = []
    if cfg.get("aiff_enabled") and t.get("local_path"):  # la copie AIFF suit le nouveau fichier
        try:
            mirror_track(t, cfg, mirror_taken(lib, t))
        except Exception as e:
            log(f"⚠ dossier AIFF non mis à jour : {e}")
    derive(t)
    save_lib(lib)
    try:  # un export raté ne doit pas annuler l'import / la liaison
        export_rekordbox(lib, cfg)
    except Exception as e:
        log(f"⚠ rekordbox.xml non mis à jour : {e}")


def api_track(body: dict) -> dict:
    require_idle()
    with LOCK:
        lib = load_lib()
        t = find_track(lib, int(body["id"]))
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
    require_idle()
    cfg = load_config()
    with LOCK:
        lib = load_lib()
        t = find_track(lib, int(body["id"]))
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


def api_ignore_file(body: dict) -> dict:
    """{key, ignored} : range un fichier non lié dans « Fichiers ignorés » (ou l'en ressort). Le fichier n'est pas touché."""
    key = str(body.get("key") or "")[:2000]
    if not key or not Path(key.split("|")[0]).exists():
        raise ApiError("Fichier introuvable")
    with LOCK:
        lib = load_lib()
        keys = [k for k in lib.get("ignored_files") or [] if k != key]
        if body.get("ignored", True):
            keys.append(key)
        lib["ignored_files"] = keys
        save_lib(lib)
    return {"ok": True, "ignored_files": keys}


def api_import(body: dict) -> dict:
    require_idle()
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
        t = find_track(lib, int(body["id"]))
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


def api_playlists(body: dict) -> dict:
    """{add: url} ajoute une playlist à config.json ; {remove: url, slug} la retire. La synchro suit."""
    require_idle()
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


def api_write_tags(_body=None) -> dict:
    """Bouton « Écrire les tags » : tous les sons en local."""
    require_idle()
    cfg = load_config()
    total = {"ok": 0, "already": 0, "unsupported": 0, "odd": 0, "errors": 0, "needs_mutagen": 0}
    with LOCK:
        lib = load_lib()
        for t in lib["tracks"]:
            r = tag_track_files(t, cfg)
            for k in total:
                total[k] += r.get(k, 0)
            if r["ok"]:  # la taille du fichier a changé
                t["file"] = probe_audio(Path(t["local_path"]), t.get("duration"), cfg["lq_kbps"])
        save_lib(lib)
        try:
            export_rekordbox(lib, cfg)
        except Exception as e:
            log(f"⚠ rekordbox.xml non mis à jour : {e}")
    log(f"Tags écrits dans {total['ok']} fichier(s) · {total['already']} déjà complet(s)"
        + (f" · {total['unsupported']} autre format (flac, m4a…) non géré" if total["unsupported"] else "")
        + (f" · {total['odd']} ignoré(s) (structure inhabituelle)" if total["odd"] else "")
        + (f" · {total['errors']} erreur(s)" if total["errors"] else "")
        + (f" · {total['needs_mutagen']} fichier(s) déjà tagué(s) en attente du module mutagen "
           f"(python -m pip install -r requirements.txt, puis relance l'app)" if total["needs_mutagen"] else ""))
    return total


def api_build_aiff(_body=None) -> dict:
    """Bouton « Créer / mettre à jour le dossier AIFF »."""
    require_idle()
    cfg = load_config()
    with LOCK:
        lib = load_lib()
        total = mirror_all(lib, cfg)
        save_lib(lib)
        try:
            export_rekordbox(lib, cfg)
        except Exception as e:
            log(f"⚠ rekordbox.xml non mis à jour : {e}")
    log(f"Dossier AIFF ({aiff_folder(cfg)}) : {total['converted']} WAV converti(s) en AIFF, {total['copied']} autre(s) "
        f"fichier(s) copié(s), {total['uptodate']} déjà à jour" + (f", {total['errors']} erreur(s)" if total["errors"] else ""))
    return {**total, "dir": str(aiff_folder(cfg))}
