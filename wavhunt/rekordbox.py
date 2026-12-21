"""rekordbox : dossier AIFF à côté (copies prêtes à importer, originaux intacts) et export rekordbox.xml.

Dossier AIFF (mirror_track) :
  - WAV 16/24 bits convertis en AIFF, autres formats copiés, puis tagués (titre, artiste, cover, tonalité, BPM) ; les
    tags d'une copie ne sont réécrits que si quelque chose a changé (_TAGGED) ;
  - FLAC, Opus, OGG (jamais tagués ici) : lien dur vers l'original au lieu d'une copie, sans place en plus ; copie si
    le disque ne le permet pas. Un lien dur n'est jamais écrit par Wavhunt ;
  - une copie prise par un autre original depuis le lancement n'est jamais réutilisée (_CLAIMED), même avant
    l'enregistrement de library.json ; un original déplacé garde sa copie ;
  - tout se fait sous FILE_LOCK, un son à la fois ; mirror_library fait tout le dossier hors de LOCK.
rekordbox.xml : export_soon (un instant plus tard, une fois pour plusieurs changements) ou export_now, hors de LOCK.
Commentaire de chaque son : sa page SoundCloud, ou le lien d'origine d'un son hors SoundCloud (library.page_url) ;
playlists « hors playlists » (ajoutés à la main) et « hors SoundCloud » en plus de tes playlists.
Les grilles et repères (cues) repris de rekordbox (rbimport, keys.rb_*) y sont renvoyés tels quels, avec tous leurs
marqueurs : un Import To Collection ne les efface pas."""
from __future__ import annotations

import atexit
import os
import re
import shutil
import threading
import urllib.parse as up
from pathlib import Path
from xml.sax.saxutils import quoteattr

from .core import (FILE_LOCK, LOCK, load_config, load_lib, log, norm_path, now_iso, save_lib, within,
                   write_bytes_atomic, xml_path)
from .audio import can_aiff, probe_audio, wav_to_aiff
from .library import page_url
from .tags import TAGGABLE, bpm_for_tag, cover_of, key_for_tag, tag_file
from . import keys, versions


def aiff_folder(cfg: dict) -> Path:
    """Dossier « prêt pour rekordbox » : à côté du dossier de sons (« <dossier> AIFF »), sauf réglage contraire."""
    return Path(cfg.get("aiff_dir") or f"{Path(cfg['tracks_dir'])} AIFF")


_CLAIMED: dict = {}  # copie (norm_path) -> original qui l'a prise, depuis le lancement (voir mirror_track)
_TAGGED: dict = {}   # copie (norm_path) -> (taille, date, tags voulus) après le dernier passage de tag_file


def _same_file(a: Path, b: Path) -> bool:
    try:
        return os.path.samefile(a, b)
    except OSError:
        return False


def _hard_link(src: Path, dest: Path) -> bool:
    """Lien dur : le même fichier sous deux noms, sans place en plus sur le disque. Impossible (autre disque, clé
    FAT/exFAT…) : False, et on copie."""
    try:
        os.link(src, dest)
        return True
    except OSError:
        return False


def _other_owner(dest, mine: str) -> bool:
    """La copie `dest` a-t-elle été prise par un autre original, qui existe toujours ? Un original déplacé ou
    renommé (suivi par la synchro) n'existe plus à son ancien chemin : sa copie reste au même son."""
    c = _CLAIMED.get(norm_path(dest))
    return bool(c and c != mine and Path(c).exists())


def _cover_sig(t: dict):
    cp = t.get("cover_path")
    try:
        st = Path(cp).stat() if cp else None
    except OSError:
        st = None
    return (cp, st.st_size, st.st_mtime_ns) if st else None


def _tag_copy(dest: Path, t: dict, title, src: Path, cfg: dict, cover: list) -> None:
    """Complète les tags d'une copie. Déjà fait avec les mêmes valeurs sur ce même fichier (taille, date) : rien
    à relire. `cover` : [octets, type] lu une fois par son, seulement si une copie en a besoin."""
    key, bpm = key_for_tag(t, src, cfg), bpm_for_tag(src, cfg, t)
    want = (title, t.get("artist"), t.get("genre"), t.get("label"), page_url(t), key, bpm, _cover_sig(t))
    k = norm_path(dest)
    try:
        st = dest.stat()
        if _TAGGED.get(k) == (st.st_size, st.st_mtime_ns, want):
            return
    except OSError:
        return
    if not cover:
        cover.extend(cover_of(t))
    try:
        tag_file(dest, t, title, cover[0], cover[1], key, bpm)
        st = dest.stat()
        _TAGGED[k] = (st.st_size, st.st_mtime_ns, want)
    except Exception as e:
        if "mutagen" not in str(e):
            log(f"  ⚠ tags {dest.name} : {e}")


def mirror_track(t: dict, cfg: dict, taken: set | None = None) -> dict:
    """Copie les fichiers d'un son dans le dossier AIFF : WAV 16/24 bits → AIFF (même son, vérifié), autres formats
    copiés tels quels, puis titre, artiste, album et cover dans la copie. Les fichiers d'origine ne sont JAMAIS
    modifiés. Rien n'est refait si la copie est plus récente que l'original. `taken` : copies des autres sons.
    Avec ou sans fichier principal : les versions restantes (versions.others) ont leur copie aussi ; sans aucune
    version, rien n'est fait et `mirror` n'est pas écrasé.
    Sous FILE_LOCK (un son à la fois) : peut tourner hors de LOCK (mirror_library) pendant que l'interface tague un
    fichier. Une copie prise par un autre original depuis le lancement (_CLAIMED) n'est jamais réutilisée, même si
    ce son-là n'est pas encore enregistré dans library.json."""
    out = {"converted": 0, "copied": 0, "linked": 0, "uptodate": 0, "errors": 0}
    files = versions.of(t) or versions.others(t)
    if not files:
        return out
    d = aiff_folder(cfg)
    d.mkdir(parents=True, exist_ok=True)
    taken = taken or set()
    old, new = t.get("mirror") or {}, {}
    cover: list = []
    with FILE_LOCK:
        for v in files:
            src_s, title = v["path"], v["name"]
            src = Path(src_s)
            if not src.is_file():
                if src_s in old:  # introuvable mais encore lié (disque débranché…) : sa copie reste la sienne
                    new[src_s] = old[src_s]
                continue
            conv = src.suffix.lower() == ".wav" and can_aiff(src)
            ext = ".aiff" if conv else src.suffix.lower()
            mine = norm_path(src)
            other = lambda p: _other_owner(p, mine)
            dest = Path(old[src_s]) if src_s in old else None
            if not dest or not within(dest, [d]) or dest.suffix.lower() != ext or other(dest):
                dest, i = d / (src.stem + ext), 2
                while norm_path(dest) in taken or str(dest) in new.values() or other(dest):  # même nom : on numérote
                    dest, i = d / f"{src.stem} ({i}){ext}", i + 1
            _CLAIMED[norm_path(dest)] = mine
            new[src_s] = str(dest)
            shared = not conv and ext not in TAGGABLE  # FLAC, Opus… : jamais tagué ici, la copie ne change jamais
            if dest.exists() and (_same_file(src, dest) or dest.stat().st_mtime >= src.stat().st_mtime):
                if not shared:
                    _tag_copy(dest, t, title, src, cfg, cover)  # déjà à jour : cover/tonalité arrivées depuis
                out["uptodate"] += 1
                continue
            try:
                if conv:
                    wav_to_aiff(src, dest)
                else:
                    tmp = dest.with_name(f".{dest.name}.wavhunt.tmp")
                    try:
                        tmp.unlink(missing_ok=True)
                        if not (shared and _hard_link(src, tmp)):
                            shutil.copy2(src, tmp)
                        os.replace(tmp, dest)
                    finally:
                        tmp.unlink(missing_ok=True)
                if not shared:  # un lien dur EST l'original : on n'y écrit jamais
                    _tag_copy(dest, t, title, src, cfg, cover)
                out["linked" if shared and _same_file(src, dest) else "converted" if conv else "copied"] += 1
            except Exception as e:
                out["errors"] += 1
                log(f"  ✗ dossier AIFF, {src.name} : {e}")
    t["mirror"] = new
    return out


def mirror_taken(lib: dict, t: dict) -> set:
    return {norm_path(v) for o in lib["tracks"] if o is not t for v in (o.get("mirror") or {}).values()}


def mirror_all(lib: dict, cfg: dict) -> dict:
    total = {"converted": 0, "copied": 0, "linked": 0, "uptodate": 0, "errors": 0}
    for t in lib["tracks"]:
        if versions.of(t) or versions.others(t):
            r = mirror_track(t, cfg, mirror_taken(lib, t))
            for k in total:
                total[k] += r[k]
    return total


def mirror_library(cfg: dict) -> dict:
    """Met à jour tout le dossier AIFF sans bloquer l'interface : copies faites sur un instantané de la
    bibliothèque, hors de LOCK (ça peut prendre des minutes au premier passage), puis seules les correspondances
    (« mirror ») sont reportées dans library.json, pour les sons dont les fichiers n'ont pas changé entre-temps.
    Un son relié à un autre fichier pendant ce temps garde ce que l'interface a fait ; le prochain passage le
    rattrape."""
    with LOCK:
        snap = load_lib()
    total = mirror_all(snap, cfg)
    done = {t["id"]: (versions.of(t) or versions.others(t), t.get("mirror") or {}) for t in snap["tracks"]
            if versions.of(t) or versions.others(t)}
    with LOCK:
        lib = load_lib()
        changed = False
        for t in lib["tracks"]:
            r = done.get(t["id"])
            if r and (versions.of(t) or versions.others(t)) == r[0] and (t.get("mirror") or {}) != r[1]:
                t["mirror"] = r[1]
                changed = True
        if changed:
            save_lib(lib)
    return total


_CTRL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f]")
_KIND = {"wav": "WAV File", "mp3": "MP3 File", "aif": "AIFF File", "aiff": "AIFF File",
         "flac": "FLAC File", "m4a": "M4A File", "aac": "M4A File"}


def file_url(p: Path) -> str:
    # Windows : file://localhost/C:/… ; macOS / Linux : file://localhost/Users/… (sans double « / »)
    return "file://localhost/" + up.quote(p.resolve().as_posix().lstrip("/"), safe="/:")


def _grid(t: dict, p: Path, cfg: dict) -> dict | None:
    """Grille à donner à rekordbox : celle calée à la main pour ce fichier, sinon celle de l'analyse si elle est sûre
    (kick régulier) ; seulement si l'option est active."""
    if not (cfg.get("detect_keys", True) and cfg.get("export_grid", True)):
        return None
    g = keys.grid(p, keys.manual_grid(t, p))
    return g if g and g.get("sure") else None


_PROBES: dict = {}  # (fichier, taille, date, seuil) -> probe_audio : relu seulement si le fichier change


def _probe(p: Path, cfg: dict) -> dict:
    try:
        st = p.stat()
    except OSError:
        return probe_audio(p, None, cfg["lq_kbps"])
    k = (norm_path(p), st.st_size, st.st_mtime_ns, cfg["lq_kbps"])
    v = _PROBES.get(k)
    if v is None:
        if len(_PROBES) > 20000:
            _PROBES.clear()
        v = _PROBES[k] = probe_audio(p, None, cfg["lq_kbps"])
    return v


# ── écriture de rekordbox.xml ───────────────────────────────────────────────────────────────────────────────────
# Une action de l'interface demande l'export (export_soon) : il a lieu un instant plus tard, une seule fois pour
# plusieurs clics rapprochés, avec la bibliothèque relue à ce moment-là et hors de LOCK. export_now l'écrit tout de
# suite (bouton Exporter). Les deux prennent _export_lock puis LOCK : ne jamais les appeler en tenant LOCK.
EXPORT_DELAY = 1.5
_export_lock = threading.Lock()
_timer_lock = threading.Lock()
_timer: threading.Timer | None = None


def export_now() -> Path:
    """Relit la bibliothèque et les réglages, puis réécrit rekordbox.xml. LOCK n'est tenu que pour lire."""
    with _export_lock:
        cfg = load_config()
        with LOCK:
            lib = load_lib()
        return export_rekordbox(lib, cfg)


def _export_bg() -> None:
    global _timer
    with _timer_lock:
        if _timer is threading.current_thread():
            _timer = None
    try:
        export_now()
    except Exception as e:
        log(f"⚠ rekordbox.xml non mis à jour : {e}")


def export_soon(delay: float = EXPORT_DELAY) -> None:
    """rekordbox.xml sera réécrit dans un instant (voir plus haut). Ne bloque pas, même appelé sous LOCK."""
    global _timer
    with _timer_lock:
        if _timer is not None:
            _timer.cancel()
        _timer = threading.Timer(delay, _export_bg)
        _timer.daemon = True
        _timer.start()


def flush_export(timeout: float = 20) -> None:
    """Un export demandé et pas encore fait est fait maintenant (fermeture de l'appli, fin d'une commande)."""
    global _timer
    with _timer_lock:
        t, _timer = _timer, None
    if t is None:
        return
    t.cancel()
    w = threading.Thread(target=_export_bg, daemon=True)  # borné : une fermeture ne reste jamais bloquée
    w.start()
    w.join(timeout)


atexit.register(flush_export)


def export_rekordbox(lib: dict, cfg: dict) -> Path:
    """Écrit rekordbox.xml pour `lib` (lecture seule). Préférer export_soon / export_now, qui relisent la
    bibliothèque et ne tiennent pas LOCK pendant l'écriture."""
    entries = [t for t in lib["tracks"] if t.get("local_path") and Path(t["local_path"]).exists()]
    q = lambda v: quoteattr(_CTRL.sub("", str(v if v is not None else "")))
    rows, ids = [], {}  # ids : son -> [TrackID de la version principale, puis des autres versions]
    for t in entries:
        # nom de chaque version : celui du module versions (principale nue, autres « Titre (Nom du mix) »)
        files = [(Path(v["path"]), (t.get("file") or {}) if v["main"] else _probe(Path(v["path"]), cfg), v["name"])
                 for v in versions.of(t) if v["main"] or Path(v["path"]).exists()]
        # tonalité et grille du fichier d'origine (les copies du dossier AIFF ont le même son)
        # + repères (cues) repris de rekordbox : renvoyés tels quels, pour qu'un Import To Collection ne les efface pas
        files = [(pa, f, nm, key_for_tag(t, pa, cfg), _grid(t, pa, cfg), (keys.rb_entry(pa) or {}).get("cues"))
                 for pa, f, nm in files]
        if cfg.get("aiff_enabled"):  # le dossier AIFF est ta bibliothèque rekordbox : on pointe vers ses copies
            mirror = t.get("mirror") or {}
            files = [(Path(mirror[str(pa)]), _probe(Path(mirror[str(pa)]), cfg), nm, k, g, c)
                     if str(pa) in mirror and Path(mirror[str(pa)]).exists() else (pa, f, nm, k, g, c)
                     for pa, f, nm, k, g, c in files]
        for path, f, name, tonality, grid, cues in files:
            key = len(rows) + 1
            ids.setdefault(t["id"], []).append(key)
            rows.append({
                # tous les attributs, dans l'ordre de l'export de rekordbox (les champs absents valent "" ou 0)
                "TrackID": key, "Name": name, "Artist": t.get("artist") or "", "Composer": "", "Album": "",
                "Grouping": "", "Genre": t.get("genre") or "", "Kind": _KIND.get(f.get("ext", ""), ""),
                "Size": f.get("size") or 0, "TotalTime": int(f.get("duration") or t.get("duration") or 0),
                "DiscNumber": 0, "TrackNumber": 0, "Year": int(y.group()) if (y := re.match(r"\d{4}", t.get("release_date") or "")) else 0,
                "AverageBpm": f"{grid['bpm']:.2f}" if grid else "0.00", "DateAdded": (t.get("first_seen") or now_iso())[:10],
                "BitRate": f.get("kbps") or 0, "SampleRate": f.get("sample_rate") or 0,
                "Comments": page_url(t) or "", "PlayCount": 0, "Rating": 0, "Location": file_url(path),
                "Remixer": "", "Tonality": tonality or "", "Label": t.get("label") or "", "Mix": "",
                "_grid": grid, "_cues": cues,
            })
    out = ['<?xml version="1.0" encoding="UTF-8"?>', '<DJ_PLAYLISTS Version="1.0.0">',
           '  <PRODUCT Name="rekordbox" Version="6.0.0" Company="AlphaTheta"/>',
           f'  <COLLECTION Entries="{len(rows)}">']
    for r in rows:
        g, cues = r.pop("_grid"), r.pop("_cues")
        attrs = " ".join(f"{k}={q(v)}" for k, v in r.items())
        if g or cues:
            out.append(f"    <TRACK {attrs}>")
            # grille : premier temps (s), BPM, temps 1-4 de ce premier temps dans la mesure ; une grille reprise de
            # rekordbox garde tous ses marqueurs (tempo qui change en cours de route)
            for m in (g.get("markers") or [g]) if g else []:
                out.append(f'      <TEMPO Inizio="{m["inizio"]:.3f}" Bpm="{m["bpm"]:.2f}" Metro={q(m.get("metro") or "4/4")}'
                           f' Battito="{m["battito"]}"/>')
            out += [f"      <POSITION_MARK {' '.join(f'{k}={q(v)}' for k, v in c.items())}/>" for c in cues or []]
            out.append("    </TRACK>")
        else:
            out.append(f"    <TRACK {attrs}/>")
    out.append("  </COLLECTION>")
    pls = list(lib.get("playlists", []))
    if lib.get("likes"):  # seulement les likes que tu as en local
        pls.append(lib["likes"])
    manual = [t["id"] for t in lib["tracks"] if t.get("manual") and not t.get("playlists")]
    if manual:  # sons ajoutés à la main qui ne sont (plus) dans aucune playlist
        pls.append({"title": "hors playlists", "track_ids": manual})
    hors_sc = [t["id"] for t in lib["tracks"] if t.get("hors_sc")]
    if hors_sc:  # sons qui n'ont pas de page SoundCloud (l'entrée « Hors SoundCloud » de la barre latérale)
        pls.append({"title": "hors SoundCloud", "track_ids": hors_sc})
    out += ["  <PLAYLISTS>", '    <NODE Type="0" Name="ROOT" Count="1">',
            f'      <NODE Type="0" Name={q(cfg["rekordbox_folder"])} Count="{len(pls)}">']
    for pl in pls:
        tids = [k for i in pl["track_ids"] for k in ids.get(i, [])]
        out.append(f'        <NODE Name={q(pl["title"])} Type="1" KeyType="0" Entries="{len(tids)}">')
        out += [f'          <TRACK Key="{k}"/>' for k in tids]
        out.append("        </NODE>")
    out += ["      </NODE>", "    </NODE>", "  </PLAYLISTS>", "</DJ_PLAYLISTS>", ""]
    path = xml_path(cfg)
    path.parent.mkdir(parents=True, exist_ok=True)
    # jamais à moitié écrit (rekordbox peut le lire à tout moment) ; pas de .bak : il est recalculé à chaque fois
    write_bytes_atomic(path, "\n".join(out).encode("utf-8"), keep_previous=False)
    return path
