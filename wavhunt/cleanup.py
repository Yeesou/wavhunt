"""Entretien du dossier de sons : fichiers audio qui ne sont liés à aucun son.

Un fichier peut rester dans le dossier après avoir été remplacé par une meilleure version : il n'est plus dans la
bibliothèque (ni fichier principal, ni autre version), mais il occupe encore la place. Le nettoyage ne touche JAMAIS :

  - les fichiers liés (local_path, alt_paths), y compris ceux d'un son retiré de SoundCloud ;
  - les copies du dossier AIFF (protégées par les correspondances « mirror » de library.json, même si le dossier
    AIFF est le dossier des sons) ;
  - les fichiers ignorés (×), que l'utilisateur a explicitement écartés ;
  - les fichiers repris de rekordbox (copiés ou préparés par « Reprendre de rekordbox ») : ta collection rekordbox
    les utilise et ils attendent d'être liés ; sauf un ancien fichier remplacé par un meilleur (replaced_files) ;
  - les fichiers en cours d'analyse (on réessaiera au prochain passage) ;
  - les fichiers cachés (nom en « . » ou attribut Windows), les non-audio et les sous-dossiers (non scannés).

La suppression ne touche que les fichiers confirmés dans l'aperçu (chemin et taille) ET encore non liés quand la
liste est recalculée : un fichier lié, modifié ou apparu entre-temps n'est pas supprimé (compté à part).

Après suppression, les analyses de ces fichiers sont retirées de keys.json, ainsi que les anciennes entrées mortes
du dossier (fichier disparu dont le dossier parent existe encore), et leurs réglages repris de rekordbox
(rekordbox_reprise.json, même règle). Une copie AIFF dont la source disparaît n'est pas
supprimée : seule la correspondance devenue morte est retirée de library.json.
"""
from __future__ import annotations

import os
from pathlib import Path

from .core import AUDIO_EXT, norm_path, scan_files, within
from . import keys
from .rekordbox import aiff_folder


def _ignored_paths(lib: dict) -> set[str]:
    """Chemins des fichiers ignorés (« chemin|membre » dans library.json)."""
    out = set()
    for key in lib.get("ignored_files") or []:
        p = str(key).split("|")[0]
        if p:
            out.add(norm_path(p))
    return out


def _linked_paths(lib: dict) -> set[str]:
    """Fichiers référencés par un son : fichier principal, autres versions, copies AIFF."""
    out = set()
    for t in lib["tracks"]:
        if t.get("local_path"):
            out.add(norm_path(t["local_path"]))
        out.update(norm_path(p) for p in t.get("alt_paths") or [])
        out.update(norm_path(p) for p in (t.get("mirror") or {}).values())
    return out


def _replaced_paths(lib: dict) -> set[str]:
    """Anciens fichiers remplacés par un meilleur (import, liaison, doublons) : c'est eux que le nettoyage vise."""
    return {norm_path(p) for t in lib["tracks"] for p in t.get("replaced_files") or []}


def protected_paths(lib: dict) -> set[str]:
    """Tous les chemins à ne jamais supprimer (liés + copies AIFF + ignorés)."""
    return _linked_paths(lib) | _ignored_paths(lib)


def _file_ids(lib: dict) -> set[tuple[int, int]]:
    """Identités (volume, inode) des fichiers protégés : attrape un même fichier écrit autrement (casse, lien dur,
    chemin UNC…). Vide sur les systèmes qui ne donnent pas d'inode."""
    ids = set()
    for t in lib["tracks"]:
        paths = [t.get("local_path"), *(t.get("alt_paths") or []), *((t.get("mirror") or {}).values())]
        for p in paths:
            if not p:
                continue
            try:
                st = Path(p).stat()
            except OSError:
                continue
            if st.st_ino:
                ids.add((st.st_dev, st.st_ino))
    return ids


def _hidden(p: Path) -> bool:
    if p.name.startswith("."):
        return True
    if os.name == "nt":
        try:
            return bool(p.stat().st_file_attributes & 0x2)  # FILE_ATTRIBUTE_HIDDEN
        except OSError:
            pass
    return False


def _checkable_dirs(cfg: dict) -> Path:
    """Vérifie que le dossier des sons peut être nettoyé sans ambiguïté, et le renvoie."""
    root = Path(cfg["tracks_dir"])
    if not root.is_dir():
        raise ValueError("Dossier des sons introuvable : vérifie le chemin dans les paramètres.")
    if norm_path(aiff_folder(cfg)) == norm_path(root):
        raise ValueError("Le dossier AIFF est le même que le dossier des sons : choisis un autre dossier AIFF "
                         "avant de nettoyer (sinon ses copies seraient prises pour des fichiers non liés).")
    if any(norm_path(root) == norm_path(d) for d in cfg.get("inbox_dirs") or []):
        raise ValueError("Le dossier des sons est aussi un dossier surveillé (Inbox) : retire-le des dossiers "
                         "surveillés avant de nettoyer, sinon les nouveaux téléchargements seraient pris pour "
                         "des fichiers non liés.")
    return root


def find_orphans(cfg: dict, lib: dict) -> dict:
    """Liste les fichiers audio du dossier des sons qui ne sont liés à aucun son. Ne supprime rien.
    Renvoie {files, bytes, ignored, protected, rekordbox, hidden, busy} ; `files` est trié par nom."""
    root = _checkable_dirs(cfg)
    protected = protected_paths(lib)
    ignored = _ignored_paths(lib)
    replaced = _replaced_paths(lib)
    ids = _file_ids(lib)
    busy = None
    try:  # une analyse peut être en train de lire un fichier tout juste délié : on le laisse tranquille
        from .analysis import STATE as astate
        if astate.get("running") and astate.get("current_path"):
            busy = norm_path(astate["current_path"])
    except Exception:
        pass
    files, n_ignored, n_protected, n_rb, n_hidden, n_busy = [], 0, 0, 0, 0, 0
    for f in scan_files(root, AUDIO_EXT):
        p = Path(f["path"])
        n = norm_path(p)
        if _hidden(p):
            n_hidden += 1
            continue
        if n in ignored:
            n_ignored += 1
            continue
        if n in protected:
            n_protected += 1
            continue
        if busy and n == busy:
            n_busy += 1
            continue
        if ids:
            try:
                st = p.stat()
            except OSError:
                continue
            if st.st_ino and (st.st_dev, st.st_ino) in ids:
                n_protected += 1
                continue
        if n not in replaced and (keys.rb_entry(p) or {}).get("from"):
            n_rb += 1  # copié ou préparé par la reprise de rekordbox : ta collection rekordbox s'en sert
            continue
        files.append(f)
    files.sort(key=lambda f: f["name"].lower())
    return {"files": files, "bytes": sum(f["size"] for f in files), "ignored": n_ignored,
            "protected": n_protected, "rekordbox": n_rb, "hidden": n_hidden, "busy": n_busy, "dir": str(root)}


def delete_orphans(cfg: dict, lib: dict, confirmed: list) -> dict:
    """Supprime les fichiers confirmés dans l'aperçu (`confirmed` : [{path, size}]) qui sont encore dans
    find_orphans, recalculé ici : un aperçu peut avoir vieilli. Un fichier confirmé lié, modifié (taille) ou disparu
    entre-temps n'est pas supprimé (`changed`), ni un fichier non lié qui n'était pas dans l'aperçu (`not_shown`).
    Continue après une erreur (fichier verrouillé…), puis purge le cache d'analyse et les correspondances AIFF
    devenues mortes. La copie AIFF elle-même n'est pas supprimée."""
    plan = find_orphans(cfg, lib)
    ok = {}
    for c in confirmed or []:
        try:
            ok[norm_path(c["path"])] = int(c["size"])
        except (KeyError, TypeError, ValueError):
            continue
    todo = [f for f in plan["files"] if ok.get(norm_path(f["path"])) == f["size"]]
    not_shown = sum(1 for f in plan["files"] if norm_path(f["path"]) not in ok)
    deleted, errors = [], []
    for f in todo:
        p = Path(f["path"])
        if not p.exists():
            continue  # disparu entre-temps (autre programme) : rien à faire
        if not within(p, [cfg["tracks_dir"]]):
            errors.append({"name": f["name"], "error": "hors du dossier des sons"})
            continue
        try:
            p.unlink()
        except OSError as e:
            errors.append({"name": f["name"], "error": e.strerror or str(e)})
            continue
        deleted.append(f)
    gone = {norm_path(f["path"]) for f in deleted}
    purged = keys.forget_under(cfg["tracks_dir"], _linked_paths(lib))
    purged += keys.rb_purge() if deleted else 0  # réglages rekordbox d'un fichier supprimé (ancien remplacé)
    changed = False
    for t in lib["tracks"]:  # correspondances AIFF pointant vers un fichier supprimé : on les enlève
        m = t.get("mirror") or {}
        if not m:
            continue
        keep = {src: dst for src, dst in m.items() if norm_path(src) not in gone}
        if len(keep) != len(m):
            t["mirror"] = keep
            changed = True
    return {**{k: plan[k] for k in ("ignored", "protected", "rekordbox", "hidden", "busy")},
            "changed": len(ok) - len(todo), "not_shown": not_shown,
            "deleted": len(deleted), "bytes": sum(f["size"] for f in deleted),
            "errors": errors, "purged": purged, "library_changed": changed,
            "names": [f["name"] for f in deleted]}
