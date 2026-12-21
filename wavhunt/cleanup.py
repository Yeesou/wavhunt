"""Entretien du dossier de sons : fichiers audio qui ne sont liés à aucun son.

Un fichier peut rester dans le dossier après avoir été remplacé par une meilleure version : il n'est plus dans la
bibliothèque (ni fichier principal, ni autre version), mais il occupe encore la place. Le nettoyage ne touche JAMAIS :

  - les fichiers liés (local_path, alt_paths), y compris ceux d'un son retiré de SoundCloud et d'un son hors
    SoundCloud ;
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
supprimée : seule la correspondance devenue morte est retirée de library.json. La fiche de version restée sur un
fichier supprimé (table version_data, module versions : nom de mix saisi, grille calée à la main, tonalité corrigée)
est purgée ; celle d'un fichier encore lié n'est jamais touchée.

Doublons (bouton « Supprimer » de Fichiers non liés) : un fichier de cette liste est un doublon quand un son a un
fichier principal, présent sur le disque, du même mix (même durée à 2 s près) et au moins aussi bon (sans perte face à
un MP3/M4A ; sinon débit égal ou meilleur, à 5 % près ; deux sans perte : pas moins de bits ni de fréquence). Le son
est celui dont le fichier est l'ancien fichier remplacé (replaced_files), sinon celui auquel son nom ressemble le plus
(score ≥ DUP_SCORE). Jamais proposé : un fichier marqué « Pas un doublon » sur ce son (not_dup), un fichier qui porte
une correction à la main (grille ou tonalité de la principale, ou fiche de version d'une autre version : grid, key).
La suppression d'un doublon recalcule tout au moment d'agir et ne touche qu'un fichier
confirmé avec le même fichier gardé que dans l'aperçu : si le fichier gardé a disparu, changé de son ou de qualité,
le doublon reste.
"""
from __future__ import annotations

import os
import zipfile
from pathlib import Path

from .core import AUDIO_EXT, norm_path, scan_files, within
from .matching import Matcher
from .audio import duration_of, probe_audio
from . import keys, versions
from .rekordbox import aiff_folder
from .inbox import imported_sources

DUP_SCORE = 0.85  # nom du fichier assez proche du son pour parler de doublon (comme les sons jumeaux de Doublons)
SAME_MIX_S = 2.0  # même durée à 2 s près : le même mix dans un autre fichier (voir sync.same_mix)


def _ignored(lib: dict) -> set[tuple[str, str | None]]:
    """Fichiers ignorés : (chemin, membre du zip ou None), d'après les clés « chemin|membre » de library.json."""
    out = set()
    for key in lib.get("ignored_files") or []:
        p, _, m = str(key).partition("|")
        if p:
            out.add((norm_path(p), m or None))
    return out


def _ignored_paths(lib: dict) -> set[str]:
    """Chemins des fichiers ignorés (« chemin|membre » dans library.json)."""
    return {p for p, _m in _ignored(lib)}


def _files_of(t: dict) -> list[str]:
    """Fichiers référencés par un son : fichier principal, autres versions, copies AIFF."""
    return [p for p in (t.get("local_path"), *(t.get("alt_paths") or []), *((t.get("mirror") or {}).values())) if p]


def _linked_paths(lib: dict) -> set[str]:
    """Fichiers référencés par un son : fichier principal, autres versions, copies AIFF."""
    return {norm_path(p) for t in lib["tracks"] for p in _files_of(t)}


def _replaced_paths(lib: dict) -> set[str]:
    """Anciens fichiers remplacés par un meilleur (import, liaison, doublons) : c'est eux que le nettoyage vise."""
    return {norm_path(p) for t in lib["tracks"] for p in t.get("replaced_files") or []}


def protected_paths(lib: dict) -> set[str]:
    """Tous les chemins à ne jamais supprimer (liés + copies AIFF + ignorés)."""
    return _linked_paths(lib) | _ignored_paths(lib)


def _file_ids(lib: dict) -> set[tuple[int, int]]:
    """Identités (volume, inode) des fichiers protégés : attrape un même fichier écrit autrement (casse, lien dur,
    chemin UNC…). Vide sur les systèmes qui ne donnent pas d'inode."""
    return {i for t in lib["tracks"] for i in _ids_of(t)}


def _ids_of(t: dict) -> set[tuple[int, int]]:
    ids = set()
    for p in _files_of(t):
        try:
            st = Path(p).stat()
        except OSError:
            continue
        if st.st_ino:
            ids.add((st.st_dev, st.st_ino))
    return ids


def taken(lib: dict, path, member: str | None = None) -> tuple[str, dict | None] | None:
    """Pourquoi ce fichier (ou ce membre d'un zip) n'est pas libre, avec le son concerné s'il y en a un ; None s'il
    est libre. Les mêmes règles que les écrans (Fichiers non liés, nettoyage, Inbox) :
      - "linked" : fichier principal, autre version ou copie AIFF d'un son, même écrit autrement (casse, chemin
        relatif) ;
      - "hardlink" : le même fichier qu'un de ceux-là sous un autre nom (lien dur : même volume et inode) ;
      - "ignored" : rangé dans « Fichiers ignorés » (×) ;
      - "imported" : copié d'un autre disque ou extrait d'un zip, déjà importé pour un son (l'Inbox ne le propose plus).
    Ne modifie rien."""
    n = norm_path(path)
    if not member:
        for t in lib["tracks"]:
            if n in {norm_path(p) for p in _files_of(t)}:
                return "linked", t
        try:
            st = Path(path).stat()
        except OSError:
            st = None
        if st and st.st_ino:
            owner = next((t for t in lib["tracks"] if (st.st_dev, st.st_ino) in _ids_of(t)), None)
            if owner:
                return "hardlink", owner
    if (n, member or None) in _ignored(lib):
        return "ignored", None
    try:
        if member:
            with zipfile.ZipFile(path) as z:
                size = z.getinfo(member).file_size
        else:
            size = Path(path).stat().st_size
    except (OSError, KeyError, zipfile.BadZipFile):
        return None  # membre absent, zip illisible : l'action qui suit le dira
    if (n, member or None, size) in imported_sources(lib):
        return "imported", None
    return None


def is_hidden(p: Path) -> bool:
    """Fichier caché : nom en « . » (fichiers ._ de macOS…) ou attribut caché de Windows. Le nettoyage n'y touche
    pas ; un son hors SoundCloud ne se crée pas depuis l'un d'eux."""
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
        if is_hidden(p):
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


_MEDIA: dict = {}  # (chemin, taille, date, seuil bas débit) -> {file, duration} : relu seulement si le fichier change
_BEST: dict = {}   # (Matcher.sig, chemin, nom, durée, titre rekordbox) -> (score, id du son)


def media(path, cfg: dict, cache: dict | None = None) -> dict:
    """Qualité et durée d'un fichier, comme les montre Fichiers non liés : {file, duration}. Gardé en mémoire tant
    que le fichier ne change pas (taille, date)."""
    cache = {} if cache is None else cache
    k = norm_path(path)
    if k not in cache:
        try:
            st = Path(path).stat()
            mk = (k, st.st_size, st.st_mtime_ns, cfg["lq_kbps"])
        except OSError:
            mk = None
        v = _MEDIA.get(mk) if mk else None
        if v is None:
            info = probe_audio(Path(path), None, cfg["lq_kbps"])
            v = {"file": info, "duration": info.get("duration") or duration_of(path)}  # M4A/FLAC : par mutagen
            if mk:
                if len(_MEDIA) > 20000:
                    _MEDIA.clear()
                _MEDIA[mk] = v
        cache[k] = {"file": dict(v["file"]), "duration": v["duration"]}
    return cache[k]


def best_track(f: dict, tracks: list, m: Matcher) -> tuple[float, dict | None]:
    """Le son auquel ressemble le fichier `f` ({path, stem, duration}) : par son nom, ou par le titre et l'artiste que
    lui donnait ta collection rekordbox (remplit alors f["rekordbox"]). Renvoie (score, son). Résultat gardé en
    mémoire tant que ni le fichier (nom, durée) ni les sons (titres, durées : Matcher.sig) ne changent : comparer un
    fichier à tous les sons est ce qui coûte le plus au rafraîchissement de l'interface."""
    rb = keys.rb_entry(f["path"])
    rbt = (rb.get("artist") or "", rb.get("title") or "") if rb and (rb.get("title") or rb.get("artist")) else None
    if rbt:
        f["rekordbox"] = {"artist": rbt[0], "title": rbt[1], "from": rb.get("from")}
    k = (m.sig, norm_path(f["path"]), f.get("stem"), f.get("duration"), rbt)
    hit = _BEST.get(k)
    if hit is not None and (hit[1] is None or hit[1] in m.by_id):
        return hit[0], (m.by_id[hit[1]] if hit[1] is not None else None)
    best = max(((m.score(f, t), t) for t in tracks), key=lambda x: x[0], default=(0, None))
    if rbt:
        g = {"stem": " - ".join(x for x in rbt if x), "duration": f.get("duration")}
        best = max([best, *((m.score(g, t), t) for t in tracks)], key=lambda x: x[0])
    if len(_BEST) > 20000:
        _BEST.clear()
    _BEST[k] = (best[0], best[1]["id"] if best[1] is not None else None)
    return best


def _lossless_res(path) -> tuple[int, int]:
    """(bits, fréquence) d'un fichier sans perte ; 0 quand c'est inconnu."""
    try:
        import mutagen
        i = mutagen.File(str(path)).info
        return int(getattr(i, "bits_per_sample", 0) or 0), int(getattr(i, "sample_rate", 0) or 0)
    except Exception:
        return 0, 0


def _rate(info: dict, duration) -> float:
    """Débit (kb/s) d'un fichier avec perte : mesuré, sinon déduit de la taille et de la durée."""
    if info.get("kbps"):
        return float(info["kbps"])
    return info.get("size", 0) * 8 / duration / 1000 if duration else 0.0


def not_worse(keep: dict, f: dict) -> bool:
    """Le fichier gardé (`keep`) est-il au moins aussi bon que `f` ? Chacun {path, file, duration}. Dans le doute
    (débit inconnu), non."""
    a, b = keep["file"], f["file"]
    if bool(a.get("lossless")) != bool(b.get("lossless")):
        return bool(a.get("lossless"))
    if a.get("lossless"):  # deux fichiers sans perte (FLAC et WAV…) : pas moins de bits ni une fréquence plus basse
        (ba, sa), (bb, sb) = _lossless_res(keep["path"]), _lossless_res(f["path"])
        return ba >= bb and sa >= sb
    if bool(a.get("lq")) != bool(b.get("lq")):  # un rip / bas débit face à un fichier correct
        return not a.get("lq")
    ra, rb = _rate(a, keep["duration"]), _rate(b, f["duration"])
    return bool(ra and rb) and ra >= rb * 0.95  # même débit à 5 % près (pochette, tags) : même qualité


def duplicate_of(f: dict, lib: dict, cfg: dict, best: tuple, cache: dict | None = None) -> dict | None:
    """Le fichier non lié `f` ({path, file, duration}) est-il un doublon d'un fichier gardé (voir en tête du module) ?
    `best` : (score, son) de best_track. Renvoie le fichier gardé {id, title, path, name, ext, size}, sinon None."""
    n = norm_path(f["path"])
    t = next((x for x in lib["tracks"] if any(norm_path(p) == n for p in x.get("replaced_files") or [])), None)
    if t is None:  # pas un ancien fichier remplacé : le son auquel il ressemble, s'il lui ressemble vraiment
        s, t = best
        if t is None or s < DUP_SCORE:
            return None
    main = t.get("local_path")
    if not main or norm_path(main) == n or not Path(main).is_file():
        return None  # le son n'a plus de fichier : ce fichier-là n'est pas un doublon, c'est peut-être le seul
    if n in {norm_path(p) for p in t.get("not_dup") or []}:
        return None  # « Pas un doublon » : même durée, autre mix
    if any((x.get("grid_manual") or {}).get("file") == n or (x.get("key_manual") and versions.is_main(x, n))
           or versions.typed_grid(x, n) or versions.typed_key(x, n) for x in lib["tracks"]):
        return None  # une grille ou une tonalité corrigée à la main est enregistrée sur ce fichier (version quelconque)
    keep = {"path": main, **media(main, cfg, cache)}
    fd = f.get("duration")
    if not (keep["duration"] and fd and abs(keep["duration"] - fd) < SAME_MIX_S):
        return None  # autre durée : une autre version (Extended, Radio Edit…), pas un doublon
    if not not_worse(keep, {"path": f["path"], "file": f["file"], "duration": fd}):
        return None  # meilleur que le fichier gardé : à lier, pas à supprimer
    title = f"{t.get('artist')} - {t.get('title')}" if t.get("artist") else t.get("title")
    return {"id": t["id"], "title": title, "path": str(main), "name": Path(main).name,
            "ext": keep["file"].get("ext"), "size": keep["file"].get("size")}


def find_duplicates(cfg: dict, lib: dict, only: set | None = None) -> dict:
    """Parmi les fichiers que le nettoyage peut supprimer (find_orphans), les doublons d'un fichier gardé ; chacun
    avec `duplicate` (le fichier gardé). `only` : chemins (norm_path) à examiner, les autres sont laissés de côté.
    Ne supprime rien. Même forme que find_orphans."""
    plan = find_orphans(cfg, lib)
    m, cache, files = Matcher(lib["tracks"]), {}, []
    for f in plan["files"]:
        if only is not None and norm_path(f["path"]) not in only:
            continue
        g = {**f, **media(f["path"], cfg, cache)}
        d = duplicate_of(g, lib, cfg, best_track(g, lib["tracks"], m), cache)
        if d:
            files.append({**f, "duplicate": d})
    return {**plan, "files": files, "bytes": sum(f["size"] for f in files)}


def delete_orphans(cfg: dict, lib: dict, confirmed: list, dups: bool = False) -> dict:
    """Supprime les fichiers confirmés dans l'aperçu (`confirmed` : [{path, size}]) qui sont encore dans
    find_orphans, recalculé ici : un aperçu peut avoir vieilli. Un fichier confirmé lié, modifié (taille) ou disparu
    entre-temps n'est pas supprimé (`changed`), ni un fichier non lié qui n'était pas dans l'aperçu (`not_shown`).
    `dups` : seulement des doublons (find_duplicates), chacun confirmé avec son fichier gardé ([{path, size, keep}]) :
    un fichier qui n'est plus un doublon, ou plus du même fichier gardé, n'est pas supprimé (`changed`).
    Continue après une erreur (fichier verrouillé…), puis purge le cache d'analyse et les correspondances AIFF
    devenues mortes. La copie AIFF elle-même n'est pas supprimée."""
    ok, keeps = {}, {}
    for c in confirmed or []:
        try:
            k = norm_path(c["path"])
            ok[k] = int(c["size"])
        except (KeyError, TypeError, ValueError):
            continue
        if isinstance(c.get("keep"), str) and c["keep"]:
            keeps[k] = norm_path(c["keep"])
    plan = find_duplicates(cfg, lib, only=set(ok)) if dups else find_orphans(cfg, lib)
    todo = [f for f in plan["files"] if ok.get(norm_path(f["path"])) == f["size"]
            and (not dups or keeps.get(norm_path(f["path"])) == norm_path(f["duplicate"]["path"]))]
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
    for t in lib["tracks"]:
        changed |= versions.prune(t) > 0  # noms de mix morts : un fichier supprimé n'était plus une version
        m = t.get("mirror") or {}  # correspondances AIFF pointant vers un fichier supprimé : on les enlève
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
