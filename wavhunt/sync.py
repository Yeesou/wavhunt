"""Synchronisation : playlists et likes SoundCloud, DL officiels, covers, fichiers déjà présents."""
from __future__ import annotations

import os
import re
import threading
import time
import urllib.parse as up
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import requests

from .core import (
    AUDIO_EXT, IMG_EXT, LINKS_PATH, LOCK, SYNC_STATE, UA, fmt_when, load_config, load_lib, load_token, log,
    make_basename, norm_path, now_iso, read_json, save_lib, scan_files, token_expiry, unique_path, write_json
)
from .matching import Matcher, best_pairs
from .audio import duration_of, probe_audio
from .soundcloud import SoundCloud, artwork
from .links import add_prices, description_links, inspect_link
from .library import build_entry, derive, in_scope
from .tags import tag_track_files
from .rekordbox import export_rekordbox, mirror_all
from . import analysis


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


SAME_MIX_S = 2.0  # même durée à 2 s près : le même mix dans un autre fichier (format, qualité), pas une autre version


def same_mix(a, b) -> bool:
    """Deux fichiers du même mix (l'ancien m4a et le FLAC qui l'a remplacé…) : durées connues et égales à 2 s près.
    Une vraie autre version (Extended, Radio Edit, sans predrop) dure autrement."""
    da, db = duration_of(a), duration_of(b)
    return bool(da and db and abs(da - db) < SAME_MIX_S)


def reconcile_local(entries: list[dict], cfg: dict) -> tuple[int, int]:
    """Vérifie les liens existants, associe automatiquement les fichiers du dossier de sons, puis rattache
    les fichiers restants comme « autre version » d'un son déjà en local (Extended / Radio Edit / DJ Cut…).
    Jamais touchés : les fichiers remplacés par un meilleur (replaced_files, voir api._mark_replaced), et, comme autre
    version, un fichier du même mix que le principal (same_mix) : ils deviendraient des doublons dans rekordbox."""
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
        if t.get("replaced_files"):  # fichier remplacé disparu (supprimé, nettoyé) : la référence part avec lui
            t["replaced_files"] = [p for p in t["replaced_files"] if Path(p).exists()]
    # Un fichier remplacé par un meilleur (import, liaison) reste dans « Fichiers non liés » : jamais ré-associé ni
    # rattaché comme « autre version » automatiquement (sinon il revient dans rekordbox comme un doublon)
    replaced = {norm_path(p) for t in entries for p in t.get("replaced_files") or []}
    free = [f for f in files if norm_path(f["path"]) not in linked and norm_path(f["path"]) not in replaced]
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
                norm_path(f["path"]) not in {norm_path(p) for p in t.get("alt_rejected") or []} and \
                not same_mix(f["path"], t["local_path"]):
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
    # liens multi-plateformes et raccourcis des descriptions (free DL, stores cachés derrière)
    todo_raws = [r for _u, _p, raws in fetched for r in raws if not has_local(old.get(r["id"]))]
    todo_raws += [r for _d, r in liked if wanted(old.get(r["id"])) and not has_local(old.get(r["id"]))]
    todo_raws += [r for r in manual_raws if not has_local(old.get(r["id"]))]
    urls |= {u for r in todo_raws for u in description_links(r)}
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

    # prix des sons à acheter (Bandcamp, Hardstyle.com, Hardtunes, iTunes ; gardés une semaine dans .links.json)
    try:
        n_prices = add_prices([t for t in entries if in_scope(t)], link_cache, sc.s)
        write_json(LINKS_PATH, link_cache)
        if n_prices:
            log(f"{n_prices} prix de boutique lu(s)")
    except Exception as e:
        log(f"  ⚠ prix des boutiques : {e}")

    if covers:  # pas de covers pour les likes « à trier »
        n = sync_covers([t for t in entries if in_scope(t)], cfg)
        if n:
            log(f"{n} cover(s) téléchargée(s)")

    if downloaded and cfg.get("write_tags"):  # après les covers, pour les inclure dans le tag
        for t in entries:
            if t["id"] in downloaded and tag_track_files(t, cfg, analyze=True)["ok"]:
                t["file"] = probe_audio(Path(t["local_path"]), t.get("duration"), cfg["lq_kbps"])

    if cfg.get("aiff_enabled"):  # dossier AIFF « prêt pour rekordbox » : seulement ce qui a changé
        r = mirror_all({"tracks": entries}, cfg)
        if r["converted"] or r["copied"] or r["errors"]:
            log(f"Dossier AIFF : {r['converted']} converti(s), {r['copied']} copié(s)"
                + (f", {r['errors']} erreur(s)" if r["errors"] else ""))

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
        analysis.start()  # tonalité des nouveaux fichiers, en tâche de fond

    threading.Thread(target=run, daemon=True).start()
    return True
