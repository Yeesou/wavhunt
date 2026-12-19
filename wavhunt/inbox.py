"""Inbox : fichiers téléchargés à trier, et les sons manquants qui leur correspondent. Un fichier déjà importé
sans être déplacé (copié d'un autre disque, extrait d'un zip, voir api.api_import) n'est plus proposé.

L'interface relit les dossiers surveillés toutes les quelques secondes : seuls les fichiers audio et les .zip sont
examinés (taille et dates données par os.scandir, sans rouvrir chaque fichier), et le contenu d'un zip n'est relu que
s'il a changé."""
from __future__ import annotations

import os
import time
import zipfile
from pathlib import Path

from .core import AUDIO_EXT, LOCK, find_track, load_config, load_lib, norm_path, scan_files
from .matching import Matcher
from .audio import probe_audio


_PROBE_CACHE: dict = {}
_ZIP_CACHE: dict = {}  # (chemin, taille, date) -> [(membre, taille)] : un zip n'est relu que s'il change
_WANTED = AUDIO_EXT | {".zip"}


def _walk_files(d: Path):
    """(entrée os.DirEntry, dossier affiché) des fichiers audio et .zip d'un dossier surveillé, sous-dossiers
    compris. JDownloader range chaque paquet dans son propre sous-dossier : sans ça, ses sons restent invisibles.
    os.scandir donne taille et dates sans rouvrir chaque fichier (Windows), et les autres fichiers (installeurs,
    PDF…) ne sont même pas examinés : le dossier Téléchargements est relu toutes les quelques secondes."""
    stack = [(str(d), None)]  # (dossier, chemin relatif affiché ; None = le dossier surveillé lui-même)
    while stack:
        root, rel = stack.pop()
        try:
            it = os.scandir(root)
        except OSError:
            continue
        with it:
            for e in it:
                try:
                    if e.is_dir(follow_symlinks=False):
                        junction = getattr(e, "is_junction", lambda: False)()  # comme os.walk : pas suivi
                        if not (e.name.startswith(".") or e.name == "__MACOSX" or junction):
                            stack.append((e.path, e.name if rel is None else f"{rel}/{e.name}"))
                    elif os.path.splitext(e.name)[1].lower() in _WANTED and e.is_file():
                        yield e, rel or d.name
                except OSError:
                    continue


def _zip_members(p: Path, st) -> list:
    k = (norm_path(p), st.st_size, st.st_mtime_ns)
    v = _ZIP_CACHE.get(k)
    if v is None:
        with zipfile.ZipFile(p) as z:
            v = [(i.filename, i.file_size) for i in z.infolist() if not i.is_dir()]
        if len(_ZIP_CACHE) > 2000:
            _ZIP_CACHE.clear()
        _ZIP_CACHE[k] = v
    return v


def scan_inbox(cfg: dict, since: float | None = None) -> list[dict]:
    """Fichiers audio des dossiers inbox (sous-dossiers compris), plus les fichiers audio rangés dans
    des .zip (sans rien extraire)."""
    items = []
    for d in cfg["inbox_dirs"]:
        d = Path(d)
        if not d.is_dir():
            continue
        for e, folder in _walk_files(d):
            try:
                st = e.stat()
            except OSError:
                continue
            p = Path(e.path)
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
                    members = _zip_members(p, st)
                except (zipfile.BadZipFile, OSError, ValueError):
                    continue
                zip_label = p.relative_to(d).as_posix()
                for member, size in members:
                    name = member.replace("\\", "/")
                    leaf = name.rsplit("/", 1)[-1]
                    if "__MACOSX/" in name or leaf.startswith("._") or Path(leaf).suffix.lower() not in AUDIO_EXT:
                        continue
                    items.append({**base, "member": member, "name": leaf, "stem": Path(leaf).stem,
                                  "dir": zip_label, "zip": True, "size": size})
    return items


def imported_sources(lib: dict) -> set:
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
    done = imported_sources(lib)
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
