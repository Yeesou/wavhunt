"""Inbox : fichiers téléchargés à trier, et les sons manquants qui leur correspondent. Un fichier déjà importé
sans être déplacé (copié d'un autre disque, extrait d'un zip, voir api.api_import) n'est plus proposé."""
from __future__ import annotations

import os
import time
import zipfile
from pathlib import Path

from .core import AUDIO_EXT, LOCK, find_track, load_config, load_lib, norm_path, scan_files
from .matching import Matcher
from .audio import probe_audio


_PROBE_CACHE: dict = {}


def _walk_files(d: Path):
    """(fichier, dossier affiché) de tous les fichiers d'un dossier surveillé, sous-dossiers compris.
    JDownloader range chaque paquet dans son propre sous-dossier : sans ça, ses sons restent invisibles."""
    for root, dirs, files in os.walk(d):
        dirs[:] = [x for x in dirs if not x.startswith(".") and x != "__MACOSX"]
        rel = Path(root).relative_to(d)
        label = rel.as_posix() if rel.parts else d.name
        for name in files:
            yield Path(root) / name, label


def scan_inbox(cfg: dict, since: float | None = None) -> list[dict]:
    """Fichiers audio des dossiers inbox (sous-dossiers compris), plus les fichiers audio rangés dans
    des .zip (sans rien extraire)."""
    items = []
    for d in cfg["inbox_dirs"]:
        d = Path(d)
        if not d.is_dir():
            continue
        for p, folder in _walk_files(d):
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
            base = {"path": str(p), "dir": folder, "mtime": int(arrived)}
            if ext in AUDIO_EXT:
                items.append({**base, "member": None, "name": p.name, "stem": p.stem, "size": st.st_size})
            elif ext == ".zip":
                try:
                    with zipfile.ZipFile(p) as z:
                        infos = z.infolist()
                except (zipfile.BadZipFile, OSError, ValueError):
                    continue
                zip_label = p.relative_to(d).as_posix()
                for i in infos:
                    name = i.filename.replace("\\", "/")
                    leaf = name.rsplit("/", 1)[-1]
                    if (i.is_dir() or "__MACOSX/" in name or leaf.startswith("._")
                            or Path(leaf).suffix.lower() not in AUDIO_EXT):
                        continue
                    items.append({**base, "member": i.filename, "name": leaf, "stem": Path(leaf).stem,
                                  "dir": zip_label, "zip": True, "size": i.file_size})
    return items


def _imported(lib: dict) -> set:
    """Fichiers déjà importés sans être déplacés (copiés d'un autre disque, extraits d'un zip) : (chemin, membre,
    taille) retenus dans match.source par api_import. Un fichier modifié depuis (autre taille) revient, et aussi
    quand sa copie n'existe plus (supprimée, disque débranché) : le son en a de nouveau besoin."""
    out = set()
    for t in lib["tracks"]:
        s = (t.get("match") or {}).get("source")
        if s and s.get("path") and t.get("local_path") and Path(t["local_path"]).exists():
            out.add((norm_path(s["path"]), s.get("member") or None, s.get("size")))
    return out


def _not_imported(files: list[dict], lib: dict) -> list[dict]:
    done = _imported(lib)
    return [f for f in files if (norm_path(f["path"]), f.get("member") or None, f["size"]) not in done] if done else files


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
    files = _scored_files(_not_imported(scan_inbox(cfg, since), lib), missing, cfg)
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
    t = find_track(lib, tid)
    linked = {norm_path(o["local_path"]) for o in lib["tracks"] if o.get("local_path")}
    linked |= {norm_path(p) for o in lib["tracks"] for p in o.get("alt_paths") or []}
    files = [dict(f, kind="library", member=None) for f in scan_files(cfg["tracks_dir"], AUDIO_EXT)
             if norm_path(f["path"]) not in linked]
    files += [dict(f, kind="inbox") for f in _not_imported(scan_inbox(cfg), lib)]
    m = Matcher([t])
    for f in files:
        f["score"] = m.score(f, t)
        f.pop("_n", None); f.pop("_nb", None)
    files = sorted((f for f in files if f["score"] > 0), key=lambda f: -f["score"])[:25]
    for f in files:
        f["file"] = _probe_item(f, cfg, t.get("duration"))
    return {"files": files}
