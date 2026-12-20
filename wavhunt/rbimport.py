"""Reprise de rekordbox : ce que tu as réglé dans rekordbox (grilles, tonalités, repères) revient dans Wavhunt, et
les fichiers de ta collection rekordbox que Wavhunt ne connaît pas arrivent dans « Fichiers non liés ».

Source : l'export XML de ta collection rekordbox (Fichier › Exporter la collection au format xml, ou Préférences ›
Avancé › Autres › XML Auto Export, qui l'écrit à la fermeture de rekordbox). Jamais le rekordbox.xml de Wavhunt :
refusé, par son chemin et par sa signature.

Comme toute action qui modifie des fichiers (AGENTS.md) : aperçu par défaut ({preview: true}) ; l'action recalcule
la même liste (make_plan) et n'applique que les éléments cochés encore identiques (même identifiant).

  - Grilles : proposées quand elles diffèrent de celle que Wavhunt envoie à rekordbox (comparées dans le temps de
    rekordbox, MP3 compris). Cochées quand elles ressemblent à un réglage fait dans rekordbox ; pas cochées (avec la
    raison) face à une grille calée à la main dans Wavhunt (même non envoyée à rekordbox), ou face à une grille
    sûre de Wavhunt quand elles ressemblent à l'analyse de rekordbox (demi-temps, ×2 / ÷2, BPM « presque rond » qui dérive, à plus de 8 ms du
    kick). Gardées par fichier (keys.rb_*) avec tous leurs
    marqueurs, renvoyées telles quelles ; le BPM du fichier (tag) suit. Elles remplacent une grille calée dans
    l'éditeur ; « Revenir à l'analyse » dans l'éditeur les retire.
  - Tonalités : proposées non cochées. Fichier principal : comme une correction à la main ; autre version : par
    fichier. Le tag du fichier suit (dossier de sons seulement).
  - Repères (cues) : toujours gardés, renvoyés tels quels dans rekordbox.xml (un Import To Collection ne les
    efface pas).
  - Fichiers que Wavhunt ne connaît pas : dans le dossier de sons, ils sont déjà dans « Fichiers non liés » et
    leurs réglages rekordbox les y attendent (titre et artiste aident à trouver le son) ; ailleurs, ils sont
    COPIÉS dans le dossier de sons (l'original et rekordbox ne sont pas touchés), avec leurs réglages.
    Reconnus, jamais recopiés : même chemin (casse, Unicode), copie du dossier AIFF, même son sous un autre nom.
  - Jamais touchés (comptés) : fichiers ignorés (×), Téléchargements (l'Inbox s'en charge), sons en streaming,
    sampler et enregistrements de rekordbox, fichiers cachés, absents ou non audio, copies AIFF orphelines, anciens
    fichiers remplacés par un meilleur (replaced_files : des doublons à retirer de rekordbox).
  - L'action exige le fichier exact de l'aperçu et sa date : un export réécrit depuis est refusé (« Relire »).
  - Un fichier verrouillé ou disparu pendant l'action est compté en erreur, le reste continue. Refus pendant une
    synchro, si le dossier de sons n'existe pas ou s'il n'y a pas la place pour les copies.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import stat
import unicodedata
import urllib.parse as up
import xml.etree.ElementTree as ET
from pathlib import Path

from .core import (
    AUDIO_EXT, CONFIG_PATH, LOCK, MUSIC_DIR, ApiError, load_config, load_lib, log, norm_path, read_json, require_idle,
    save_lib, scan_files, unique_path, within, write_json, xml_path
)
from . import keys, versions
from .rekordbox import aiff_folder, export_now, mirror_taken, mirror_track
from .tags import bpm_text, write_key_bpm

PHASE_MS = 1.5  # en dessous, deux grilles sont la même (rekordbox arrondit à la ms)


def collection_path(cfg: dict, given: str | None = None) -> Path:
    return Path(given or cfg.get("rekordbox_collection") or MUSIC_DIR / "rekordbox-collection.xml")


def nkey(p) -> str:
    """Chemin comparable : casse, séparateurs, et Unicode (rekordbox et Windows n'écrivent pas tous « é » pareil)."""
    return unicodedata.normalize("NFC", norm_path(p))


# ── lecture de l'export ─────────────────────────────────────────────────────────────────────────────────────────
def _float(v, default=0.0) -> float:
    try:
        return float(v)
    except (TypeError, ValueError):
        return default


def read_collection(p: Path, cfg: dict) -> dict:
    if not p.is_file():
        raise ApiError(f"Export rekordbox introuvable : {p}. Dans rekordbox : Fichier › Exporter la collection au "
                       "format xml, et enregistre-le à cet endroit (ou choisis le fichier).")
    wavhunt_msg = ("C'est le rekordbox.xml écrit par Wavhunt, pas l'export de ta collection rekordbox : "
                   "exporte ta collection dans un autre fichier (Fichier › Exporter la collection au format xml).")
    if nkey(p) == nkey(xml_path(cfg)):
        raise ApiError(wavhunt_msg)
    try:
        root = ET.parse(p).getroot()
    except (ET.ParseError, OSError) as e:
        raise ApiError(f"Export rekordbox illisible : {e}")
    coll, prod = root.find("COLLECTION"), root.find("PRODUCT")
    if root.tag != "DJ_PLAYLISTS" or coll is None:
        raise ApiError("Ce fichier n'est pas un export XML de rekordbox")
    if prod is not None and prod.get("Version") == "6.0.0" and prod.get("Company") == "AlphaTheta":
        raise ApiError(wavhunt_msg)  # signature de rekordbox.export_rekordbox
    tracks = []
    for t in coll.findall("TRACK"):
        loc = t.get("Location") or ""
        path = None
        if loc.startswith("file://localhost/"):
            s = up.unquote(loc[len("file://localhost/"):])
            path = Path(s if re.match(r"[A-Za-z]:", s) else "/" + s)
        markers = []
        for x in t.findall("TEMPO"):
            bpm = _float(x.get("Bpm"))
            if bpm > 0:
                b = int(_float(x.get("Battito"), 1))
                markers.append({"inizio": round(_float(x.get("Inizio")), 3), "bpm": round(bpm, 2),
                                "battito": b if b in (1, 2, 3, 4) else 1, "metro": x.get("Metro") or "4/4"})
        tracks.append({"path": path, "loc": loc, "name": t.get("Name") or "", "artist": t.get("Artist") or "",
                       "tonality": t.get("Tonality") or "", "grid": markers,
                       "cues": [dict(x.attrib) for x in t.findall("POSITION_MARK")]})
    return {"path": str(p), "mtime": p.stat().st_mtime, "version": prod.get("Version", "") if prod is not None else "",
            "tracks": tracks}


# ── comparaisons ────────────────────────────────────────────────────────────────────────────────────────────────
def _same_grid(wh: dict | None, markers: list) -> bool:
    if not wh or not markers:
        return False
    if wh.get("markers"):  # déjà reprise : on compare marqueur par marqueur
        return [(m["inizio"], m["bpm"], m["battito"]) for m in wh["markers"]] == \
               [(m["inizio"], m["bpm"], m["battito"]) for m in markers]
    if len(markers) != 1:
        return False
    m = markers[0]
    if round(wh["bpm"], 2) != round(m["bpm"], 2):
        return False
    P = 60 / wh["bpm"]
    k = round((m["inizio"] - wh["inizio"]) / P)
    d = m["inizio"] - (wh["inizio"] + k * P)
    return abs(d) * 1000 <= PHASE_MS and m["battito"] == (wh["battito"] - 1 + k) % 4 + 1


def _rb_mistake(wh: dict, m: dict) -> str | None:
    """Une grille rekordbox qui ressemble à une erreur classique de rekordbox face à une grille sûre de Wavhunt."""
    r = m["bpm"] / wh["bpm"]
    for f, why in ((2, "tempo doublé"), (0.5, "tempo divisé par deux"), (1.5, "tempo ×1,5"), (2 / 3, "tempo ×2/3")):
        if abs(r - f) < 0.01 * f:
            return f"{why} : erreur classique de l'analyse rekordbox"
    if abs(m["bpm"] - wh["bpm"]) < 0.15:
        if abs(wh["bpm"] - round(wh["bpm"])) < 1e-3 and abs(m["bpm"] - round(m["bpm"])) >= 0.005:
            return "BPM « presque rond » qui dérive : celui de l'analyse rekordbox"
        P = 60 / wh["bpm"]
        if abs((m["inizio"] - wh["inizio"]) % P - P / 2) < 0.015:
            return "décalée d'un demi-temps : rekordbox s'est calé sur la basse, pas sur le kick"
    return None


FAR_MS = 8.0  # au-delà, une grille rekordbox au même BPM n'est plus sur le kick repéré par Wavhunt


def _why_unchecked(wh: dict | None, markers: list, by_hand: bool) -> str | None:
    """Pourquoi une grille rekordbox n'est pas cochée d'office (None = cochée). Elle remplace une grille de Wavhunt :
    on ne coche que ce qui ressemble à un réglage fait dans rekordbox, pas à son analyse. Une grille calée à la main
    dans Wavhunt n'est jamais cochée d'office, même quand elle n'est pas envoyée à rekordbox (wh None)."""
    if by_hand:
        if not wh:
            return ("tu l'as calée dans Wavhunt (pas envoyée à rekordbox : « Envoyer BPM et grille » est désactivé) ; "
                    "coche seulement si tu préfères celle de rekordbox")
        return ("tu l'as calée dans Wavhunt : rekordbox n'a peut-être pas encore reçu la tienne "
                "(Import To Collection) ; coche seulement si tu l'as réglée dans rekordbox depuis")
    if not wh:
        return None  # Wavhunt n'a pas de grille sûre : rekordbox garde la sienne de toute façon
    if len(markers) > 1:
        return None  # plusieurs marqueurs : forcément réglée à la main dans rekordbox
    m = markers[0]
    why = _rb_mistake(wh, m)
    if why:
        return why
    if round(m["bpm"], 2) == round(wh["bpm"], 2):
        P = 60 / wh["bpm"]
        d = (m["inizio"] - wh["inizio"] + P / 2) % P - P / 2
        if abs(d) * 1000 > FAR_MS:
            return f"à {abs(d) * 1000:.0f} ms du kick repéré par Wavhunt : écoute-la avant de la reprendre"
    return None


def _desc(g: dict | None) -> str:
    if not g:
        return ""
    ms = g.get("markers") or [g]
    return (f"{bpm_text(float(ms[0]['bpm']))} BPM · 1er temps à {ms[0]['inizio'] * 1000:.0f} ms (temps {ms[0]['battito']})"
            + (f" · {len(ms)} marqueurs" if len(ms) > 1 else ""))


def _key_desc(c: str | None) -> str:
    return f"{c} ({keys.classic(c)})" if c else ""


def _item_id(*parts) -> str:
    return hashlib.sha1(json.dumps(parts, sort_keys=True, ensure_ascii=False).encode()).hexdigest()[:16]


def _hidden(p: Path) -> bool:
    """Nom en « . » ou attribut caché de Windows."""
    try:
        return p.name.startswith(".") or bool(getattr(p.stat(), "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_HIDDEN)
    except OSError:
        return False


def _bytes_sig(p: Path) -> str | None:
    """Même fichier octet pour octet (début, fin et taille) : pour les formats sans empreinte du son (m4a…)."""
    try:
        size = p.stat().st_size
        with open(p, "rb") as f:
            h = hashlib.sha1(f.read(1 << 18))
            if size > 1 << 19:
                f.seek(-(1 << 18), 2)
                h.update(f.read())
        return f"{size}:{h.hexdigest()}"
    except OSError:
        return None


class _Same:
    """Retrouve un fichier connu qui a le même son sous un autre nom (copie renommée, tags réécrits, lien dur)."""

    def __init__(self, files: list[Path]):
        self.files, self.ident, self.sig = files, None, None

    def _build(self):
        self.ident, self.sig = {}, {}
        for f in self.files:
            e = keys.entry(f)
            i = (e or {}).get("ident") or (keys._identity(f) if f.suffix.lower() not in (".m4a", ".aac", ".opus") else None)
            if i:
                self.ident.setdefault(i, f)
            s = _bytes_sig(f)
            if s:
                self.sig.setdefault(s, f)

    def find(self, p: Path) -> Path | None:
        if self.ident is None:
            self._build()
        try:
            st = p.stat()
            for f in self.files:  # lien dur ou même fichier par un autre chemin
                try:
                    if os.path.samestat(st, f.stat()):
                        return f
                except OSError:
                    continue
        except OSError:
            return None
        i = keys._identity(p) if p.suffix.lower() not in (".m4a", ".aac", ".opus") else None
        return (self.ident.get(i) if i else None) or self.sig.get(_bytes_sig(p) or "")


# ── plan (aperçu et action partagent cette fonction) ────────────────────────────────────────────────────────────
def make_plan(lib: dict, cfg: dict, coll: dict) -> dict:
    tracks_dir, aiff = Path(cfg["tracks_dir"]), aiff_folder(cfg)
    known = {}  # chemin comparable -> (son, fichier source, rôle) ; les copies AIFF renvoient à leur source
    for t in lib["tracks"]:
        files = ([(t["local_path"], "main")] if t.get("local_path") else []) + \
                [(a, "alt") for a in t.get("alt_paths") or []]
        for f, role in files:
            known[nkey(f)] = (t, f, role)
        for src, cp in (t.get("mirror") or {}).items():
            hit = next(((f, r) for f, r in files if nkey(f) == nkey(src)), None)
            if hit:
                known[nkey(cp)] = (t, hit[0], hit[1])
    ignored = {nkey(k.split("|")[0]) for k in lib.get("ignored_files") or []}
    replaced = {nkey(p) for t in lib["tracks"] for p in t.get("replaced_files") or []}
    linked_paths = [Path(f) for _, f, _ in known.values()]
    orphans = [Path(f["path"]) for f in scan_files(tracks_dir, AUDIO_EXT) if nkey(f["path"]) not in known]
    same = _Same([p for p in linked_paths if p.exists()] + orphans)
    orphan_keys = {nkey(p) for p in orphans}
    rb_home = MUSIC_DIR / "rekordbox"  # sampler, enregistrements… de rekordbox
    grids, keys_, cues, attach, copy = [], [], [], [], []
    counts = {k: 0 for k in ("identiques", "streaming", "rekordbox", "telechargements", "ignores", "introuvables",
                             "caches", "aiff_orphelines", "deja_non_lies", "remplaces")}
    # rekordbox peut avoir plusieurs entrées pour un même fichier (sa copie AIFF, une copie renommée…) : celle que
    # Wavhunt lui envoie passe en premier, et chaque réglage (grille, tonalité, repères) n'est pris qu'une fois
    sent = set()
    for t in lib["tracks"]:
        mirror = {nkey(s): c for s, c in (t.get("mirror") or {}).items()} if cfg.get("aiff_enabled") else {}
        for f in (t.get("local_path"), *(t.get("alt_paths") or [])):
            if f:
                sent.add(nkey(mirror.get(nkey(f), f)))
    entries = sorted(coll["tracks"], key=lambda r: 0 if r["path"] is not None and nkey(r["path"]) in sent else 1)
    seen = set()
    for r in entries:
        p = r["path"]
        if p is None:
            counts["streaming"] += 1  # streaming (SoundCloud, Beatport…) ou emplacement inconnu : pas de fichier
            continue
        k = nkey(p)
        hit = known.get(k)
        target = None
        if not hit:
            if not p.is_file():
                counts["introuvables"] += 1
                continue
            if within(p, [rb_home]):
                counts["rekordbox"] += 1
                continue
            if _hidden(p) or p.suffix.lower() not in AUDIO_EXT:
                counts["caches"] += 1
                continue
            twin = same.find(p)
            if twin is not None:
                hit = known.get(nkey(twin))
                if not hit:
                    target = twin  # même son qu'un fichier non lié du dossier
            elif k in orphan_keys:
                target = p
        if hit:
            t, src, role = hit
            ks = nkey(src)
            label = f"{t.get('artist')} - {t.get('title')}" if t.get("artist") else t.get("title")
            base = {"track_id": t["id"], "title": label, "file": str(src), "file_name": Path(src).name, "role": role}
            manual = keys.manual_grid(t, src)
            mine = keys.grid(src, manual)
            mine = mine if mine and mine.get("sure") else None
            exported = cfg.get("detect_keys", True) and cfg.get("export_grid", True)  # comme rekordbox._grid
            wh = mine if mine and (exported or mine.get("src") == "rekordbox") else None
            changed = False
            # une grille calée à la main compte même si elle n'est pas envoyée : c'est ton réglage
            if r["grid"] and (ks, "grid") not in seen and not _same_grid(wh or (mine if manual else None), r["grid"]):
                why = _why_unchecked(wh, r["grid"], manual is not None)
                grids.append({**base, "kind": "grid", "id": _item_id("grid", nkey(src), r["grid"]), "markers": r["grid"],
                              "wavhunt": _desc(wh) or (f"{_desc(mine)} (calée à la main, pas envoyée à rekordbox)"
                                                       if manual and mine else "pas de grille sûre (rekordbox garde la sienne)"),
                              "rekordbox": _desc({"markers": r["grid"]}), "checked": why is None, "why": why or ""})
                changed = True
            seen.add((ks, "grid")) if r["grid"] else None
            c = keys.to_camelot(r["tonality"])
            cur = keys.file_key(t, src)
            if c and (ks, "key") not in seen and c != cur:
                keys_.append({**base, "kind": "key", "id": _item_id("key", nkey(src), c), "camelot": c,
                              "wavhunt": _key_desc(cur) or "aucune", "rekordbox": _key_desc(c), "checked": False})
                changed = True
            seen.add((ks, "key")) if c else None
            stored = (keys.rb_entry(src) or {}).get("cues") or []
            if (ks, "cues") not in seen and r["cues"] != stored:
                cues.append({**base, "kind": "cues", "n": len(r["cues"]), "cues": r["cues"]})
                changed = True
            seen.add((ks, "cues"))
            counts["identiques"] += not changed
            continue
        if target is not None or k in orphan_keys:  # déjà dans « Fichiers non liés »
            if nkey(target or p) in ignored:
                counts["ignores"] += 1
            elif nkey(target or p) in replaced:
                counts["remplaces"] += 1  # ancien fichier remplacé par un meilleur : un doublon dans rekordbox
            else:
                counts["deja_non_lies"] += 1
                attach.append({"kind": "attach", "file": str(target or p), "file_name": Path(target or p).name,
                               "artist": r["artist"], "title": r["name"], "from": str(p), "grid": r["grid"],
                               "key": keys.to_camelot(r["tonality"]), "cues": r["cues"]})
            continue
        if k in ignored:
            counts["ignores"] += 1
        elif within(p, cfg.get("inbox_dirs") or []):
            counts["telechargements"] += 1
        elif within(p, [aiff]):
            counts["aiff_orphelines"] += 1  # copie faite par Wavhunt dont la source a disparu : on ne la ressuscite pas
        else:
            try:
                size = p.stat().st_size
            except OSError:
                counts["introuvables"] += 1
                continue
            copy.append({"kind": "copy", "id": _item_id("copy", k, size), "from": str(p), "file_name": p.name,
                         "size": size, "artist": r["artist"], "title": r["name"], "grid": r["grid"],
                         "key": keys.to_camelot(r["tonality"]), "cues": r["cues"], "checked": True})
    return {"export": {"path": coll["path"], "mtime": coll["mtime"], "version": coll["version"],
                       "tracks": len(coll["tracks"])},
            "tracks_dir": str(tracks_dir), "grids": grids, "keys": keys_, "cues": cues, "attach": attach,
            "copy": copy, "copy_size": sum(c["size"] for c in copy), "counts": counts}


# ── action ──────────────────────────────────────────────────────────────────────────────────────────────────────
def _copy(src: Path, dest: Path) -> None:
    tmp = dest.with_name(dest.name + ".wavhunt.part")  # extension non audio : invisible pour les scans
    try:
        shutil.copy2(src, tmp)
        if tmp.stat().st_size != src.stat().st_size:
            raise OSError("copie incomplète")
        os.replace(tmp, dest)
    finally:
        if tmp.exists():
            try:
                tmp.unlink()
            except OSError:
                pass


def apply_plan(plan: dict, accept: set, cfg: dict) -> dict:
    from .api import _set_key  # même règle qu'une correction de tonalité dans la fiche
    tracks_dir = Path(cfg["tracks_dir"])
    done = {"grilles": 0, "tonalites": 0, "reperes": 0, "non_lies": 0, "copies": 0}
    errors = []
    todo_copy = [c for c in plan["copy"] if c["id"] in accept]
    if todo_copy:
        if not tracks_dir.is_dir():
            raise ApiError(f"Dossier de sons introuvable : {tracks_dir}")
        need = sum(c["size"] for c in todo_copy)
        if shutil.disk_usage(tracks_dir).free < need + (200 << 20):
            raise ApiError(f"Pas assez de place dans {tracks_dir} pour copier {need / 1e9:.1f} Go")
    # 1. copies (hors du verrou : ça peut être long ; l'original n'est pas touché)
    copied = []
    for c in todo_copy:
        src = Path(c["from"])
        dest = unique_path(tracks_dir / src.name)
        try:
            _copy(src, dest)
            copied.append((c, dest))
        except OSError as e:
            errors.append(f"{src.name} : {e}")
    with LOCK:
        lib = load_lib()
        by_id = {t["id"]: t for t in lib["tracks"]}
        touched = {}

        def current(item):  # le fichier appartient-il toujours à ce son, avec le même rôle ?
            t = by_id.get(item["track_id"])
            if not t:
                return None
            ok = (item["role"] == "main" and t.get("local_path") and nkey(t["local_path"]) == nkey(item["file"])) or \
                 (item["role"] == "alt" and any(nkey(a) == nkey(item["file"]) for a in t.get("alt_paths") or []))
            return t if ok else None

        for g in plan["grids"]:
            if g["id"] not in accept:
                continue
            t = current(g)
            if not t:
                errors.append(f"{g['file_name']} : relié à un autre son entre-temps")
                continue
            p = Path(g["file"])
            keys.rb_update(p, grid=g["markers"])
            if g["role"] == "main":
                t["grid_manual"] = None  # la grille réglée dans rekordbox est la plus récente
            versions.set_grid(t, p, None)  # idem pour une autre version : sa grille calée à la main est remplacée
            if cfg.get("write_tags") and within(p, [tracks_dir]):
                try:
                    write_key_bpm(p, t, bpm=bpm_text(float(g["markers"][0]["bpm"])))
                except Exception as e:
                    errors.append(f"BPM non écrit dans {p.name} : {e}")
            touched[t["id"]] = t
            done["grilles"] += 1
        for k in plan["keys"]:
            if k["id"] not in accept:
                continue
            t = current(k)
            if not t:
                errors.append(f"{k['file_name']} : relié à un autre son entre-temps")
                continue
            p = Path(k["file"])
            if k["role"] == "main":
                _set_key(lib, cfg, t, k["camelot"])  # écrit aussi le tag ; la copie AIFF suit
            else:
                keys.rb_update(p, key=k["camelot"])
                versions.set_key(t, p, None)  # la tonalité réglée dans rekordbox remplace une correction à la main
                if cfg.get("write_tags") and within(p, [tracks_dir]):
                    try:
                        write_key_bpm(p, t, key=keys.classic(k["camelot"]))
                    except Exception as e:
                        errors.append(f"tonalité non écrite dans {p.name} : {e}")
                touched[t["id"]] = t
            done["tonalites"] += 1
        for c in plan["cues"]:
            if current(c):
                keys.rb_update(Path(c["file"]), cues=c["cues"] or None)
                done["reperes"] += 1
        for a in plan["attach"]:
            if Path(a["file"]).is_file():
                keys.rb_update(Path(a["file"]), artist=a["artist"] or None, title=a["title"] or None, **{"from": a["from"]},
                               grid=a["grid"] or None, key=a["key"], cues=a["cues"] or None)
                done["non_lies"] += 1
        for c, dest in copied:
            keys.rb_update(dest, artist=c["artist"] or None, title=c["title"] or None, **{"from": c["from"]},
                           grid=c["grid"] or None, key=c["key"], cues=c["cues"] or None)
            done["copies"] += 1
        if cfg.get("aiff_enabled"):  # les copies AIFF reprennent les tags modifiés
            for t in touched.values():
                try:
                    mirror_track(t, cfg, mirror_taken(lib, t))
                except Exception as e:
                    errors.append(f"dossier AIFF : {e}")
        keys.rb_purge()
        save_lib(lib)
    try:  # hors du verrou (voir rekordbox.export_now)
        export_now()
    except Exception as e:
        errors.append(f"rekordbox.xml non mis à jour : {e}")
    log("Reprise de rekordbox : " + ", ".join(f"{v} {k.replace('_', ' ')}" for k, v in done.items() if v)
        + (f" · {len(errors)} erreur(s)" if errors else "") if any(done.values()) or errors else
        "Reprise de rekordbox : rien à reprendre")
    for e in errors:
        log(f"  ⚠ {e}")
    return {"ok": True, "done": done, "errors": errors}


def api_rekordbox_import(body: dict) -> dict:
    """{path?, preview: true (par défaut) | false, accept: [identifiants cochés dans l'aperçu], mtime}. L'action
    exige le fichier de l'aperçu (path) et sa date (mtime, celle de export.mtime) : un autre fichier, ou un export
    réécrit depuis l'aperçu, appliquerait des repères et des fichiers que tu n'as pas vus."""
    cfg = load_config()
    preview = body.get("preview", True) is not False
    if not preview:
        require_idle()
        if not body.get("path") or body.get("mtime") is None:
            raise ApiError("Aperçu manquant : relis l'export rekordbox avant d'appliquer")
    p = collection_path(cfg, body.get("path"))
    coll = read_collection(p, cfg)
    if not preview:
        try:
            same = abs(float(body["mtime"]) - coll["mtime"]) < 1e-3
        except (TypeError, ValueError):
            same = False
        if not same:
            raise ApiError("L'export rekordbox a changé depuis l'aperçu : clique sur Relire, vérifie, puis applique")
    if body.get("path") and nkey(p) != nkey(collection_path(cfg)):  # on retient le fichier choisi
        with LOCK:
            raw = read_json(CONFIG_PATH, {}) or {}
            raw["rekordbox_collection"] = str(p)
            write_json(CONFIG_PATH, raw)
    with LOCK:
        lib = load_lib()
    plan = make_plan(lib, cfg, coll)
    if preview:
        return plan
    return apply_plan(plan, set(body.get("accept") or []), cfg)
