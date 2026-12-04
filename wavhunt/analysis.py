"""Analyse en tâche de fond (tonalité + BPM/grille) : tous les fichiers de la bibliothèque qui ne l'ont pas encore été.

Lancée au démarrage, après une synchro, un import ou une liaison, et quand on active le réglage. Un seul fichier à
la fois (≈ 3 à 4 s chacun) : l'interface reste fluide. Les résultats vont dans keys.json (voir keys) ; à la fin,
rekordbox.xml est réécrit avec tonalités et grilles. Les fichiers eux-mêmes ne sont pas modifiés ici : tonalité et
BPM sont écrits dans les nouveaux fichiers (réglage « taguer les nouveaux fichiers ») et par « Écrire les tags ».
"""
from __future__ import annotations

import threading
import time
from pathlib import Path

from .core import LOCK, load_config, load_lib, log, norm_path, now_iso, save_lib
from . import keydetect, keys
from .rekordbox import export_rekordbox, mirror_all

STATE = {"running": False, "done": 0, "total": 0, "current": None, "current_path": None,
         "finished_at": None, "errors": 0}
_again = threading.Event()
_stop = threading.Event()
_start_lock = threading.Lock()


def library_files(lib: dict) -> list[Path]:
    """Fichiers des sons (principal + autres versions), sans doublon, dans l'ordre de la bibliothèque."""
    seen, out = set(), []
    for t in lib["tracks"]:
        for p in ([t["local_path"]] if t.get("local_path") else []) + list(t.get("alt_paths") or []):
            k = norm_path(p)
            if k not in seen and keys.can_analyze(p) and Path(p).is_file():
                seen.add(k)
                out.append(Path(p))
    return out


def pending(lib: dict) -> list[Path]:
    return [p for p in library_files(lib) if keys.needs_analysis(p)]


def status(lib: dict | None = None) -> dict:
    """Pour l'interface : réglage, raison si indisponible, progression."""
    cfg = load_config()
    out = {"enabled": bool(cfg.get("detect_keys", True)), "unavailable": keydetect.available(),
           "running": STATE["running"], "done": STATE["done"], "total": STATE["total"],
           "current": STATE["current"], "finished_at": STATE["finished_at"]}
    if lib is not None and out["enabled"] and not out["unavailable"]:
        files = library_files(lib)
        out["files"] = len(files)
        out["pending"] = sum(1 for p in files if keys.needs_analysis(p))
    return out


def start() -> bool:
    """Lance l'analyse si elle est activée et possible. Déjà en cours : elle refera un tour à la fin."""
    cfg = load_config()
    if not cfg.get("detect_keys", True):
        return False
    reason = keydetect.available()
    if reason:
        return False
    with _start_lock:
        if STATE["running"]:
            _again.set()
            return True
        STATE.update(running=True, done=0, total=0, current=None, errors=0)
        _stop.clear()
    threading.Thread(target=_run, name="tonalites", daemon=True).start()
    return True


def stop() -> None:
    _stop.set()


def _run() -> None:
    analysed = 0
    try:
        while True:
            _again.clear()
            with LOCK:
                todo = pending(load_lib())
            if not todo:
                break
            STATE.update(total=STATE["done"] + len(todo))
            if analysed == 0:
                log(f"Tonalités : analyse de {len(todo)} fichier(s) en tâche de fond…")
            t0 = time.time()
            for p in todo:
                if _stop.is_set() or not load_config().get("detect_keys", True):
                    break
                STATE["current"] = p.name
                STATE["current_path"] = str(p)
                try:
                    if keys.needs_analysis(p) and p.is_file():
                        e = keys.analyze(p)
                        if e.get("error"):
                            STATE["errors"] += 1
                            log(f"  ⚠ tonalité de {p.name} : {e['error']}")
                        analysed += 1
                except Exception as ex:  # fichier supprimé ou verrouillé entre-temps
                    STATE["errors"] += 1
                    log(f"  ⚠ tonalité de {p.name} : {ex}")
                STATE["done"] += 1
                STATE["current_path"] = None
            if analysed:
                log(f"Tonalités : {analysed} fichier(s) analysé(s) en {time.time() - t0:.0f} s")
            if _stop.is_set() or not _again.is_set():
                break
        if analysed:
            cfg = load_config()
            with LOCK:
                lib = load_lib()
                if cfg.get("aiff_enabled"):  # les copies AIFF reçoivent la tonalité et le BPM analysés
                    try:
                        mirror_all(lib, cfg)
                        save_lib(lib)
                    except Exception as e:
                        log(f"⚠ dossier AIFF non mis à jour : {e}")
                try:
                    export_rekordbox(lib, cfg)
                except Exception as e:
                    log(f"⚠ rekordbox.xml non mis à jour : {e}")
    finally:
        STATE.update(running=False, current=None, current_path=None, finished_at=now_iso())
