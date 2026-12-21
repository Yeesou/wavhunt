"""Actions de l'interface sur la bibliothèque : sons, liens, imports, playlists, tags, dossier AIFF, export."""
from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import zipfile
from pathlib import Path

import requests

from .core import (
    AUDIO_EXT, LOSSY, NOTICES, ApiError, CONFIG_PATH, DATA, LINKS_PATH, LOCK, SYNC_STATE, TOKEN_PATH, UA, find_track, load_config,
    load_lib, load_token, log, make_basename, norm_path, now_iso, read_json, require_idle, save_lib, scan_files,
    token_expiry, unique_path, within, write_json, xml_path
)
from .matching import Matcher
from .audio import UNKNOWN_FRAMES, duration_of, ffmpeg_exe, probe_audio, sf_stream
from .soundcloud import SoundCloud, clean_sc_url
from .links import classify, inspect_link
from .library import derive, page_url
from . import core, keys, versions
from .tags import (bpm_for_tag, bpm_text, cover_of, key_for_tag, retitle, set_key_tag, tag_file, tag_track_files,
                   write_key_bpm)
from .rekordbox import aiff_folder, export_now, export_soon, mirror_library, mirror_taken, mirror_track
from . import analysis, cleanup, rbimport


def track_view(t: dict, cfg: dict) -> dict:
    """Le son `t` tel que l'interface le montre, calculé à la volée et jamais enregistré (modifie `t`, une copie lue
    pour l'affichage, après tout save_lib). Un fichier principal disparu est vidé (local_path, gardé dans
    missing_file : le son n'est plus en local), une cover disparue oubliée, une autre version disparue écartée ;
    puis le statut, et la tonalité, le BPM et les versions (annotate_keys). La bibliothèque et les routes qui
    renvoient un son (tonalité, grille) passent toutes par ici : l'interface recopie ce son sur ses lignes. Lit les
    fichiers (existence, durée, qualité) : à appeler hors de LOCK quand c'est possible."""
    lp = t.get("local_path")
    if lp and not Path(lp).exists():
        t["missing_file"], t["local_path"], t["file"] = lp, None, None
    if t.get("cover_path") and not Path(t["cover_path"]).is_file():
        t["cover_path"] = None  # supprimée : l'interface utilise l'artwork SoundCloud, la synchro la retélécharge
    t["alt_paths"] = [p for p in t.get("alt_paths") or [] if Path(p).exists()]
    t["page_url"] = page_url(t)  # lien ↗ de l'interface : SoundCloud, ou lien d'origine d'un son hors SoundCloud
    derive(t)
    return annotate_keys(t, cfg)


def annotate_keys(t: dict, cfg: dict) -> dict:
    """Tonalité, BPM et fichier du son et de chacune de ses versions, pour l'interface (voir track_view).
    t["versions"] : les versions du module versions (la principale d'abord, avec leur nom affiché), chacune avec son
    fichier (format, qualité), sa durée, sa tonalité et sa grille : une ligne de la liste par version. La principale
    reprend la tonalité et la grille du son (key, grid). Sans fichier principal (disparu, ou pris par un autre son) :
    ses autres versions encore là (versions.others), jusqu'à ce que la synchro en promeuve une."""
    on = cfg.get("detect_keys", True)
    t["key"] = _key_view(t, t.get("local_path"), on)
    main =_grid_view(t, t["local_path"], on) if t.get("local_path") else (None, None, None)
    t["grid"], t["grid_auto"], t["grid_error"] = main
    t["versions"] = versions.of(t) if t.get("local_path") else versions.others(t)
    for v in t["versions"]:
        if v["main"]:
            v.update(key=t["key"], grid=t["grid"], grid_auto=t["grid_auto"], grid_error=t["grid_error"])
        else:
            g, auto, err = _grid_view(t, v["path"], on)
            v.update(key=_key_view(t, v["path"], on), grid=g, grid_auto=auto, grid_error=err)
        v.update(_version_file(t, v, cfg))
    return t


def _key_view(t: dict, path, on: bool) -> dict | None:
    """Tonalité d'un fichier du son pour l'interface : détection désactivée, seulement celle corrigée à la main."""
    k = keys.key_of(t, path)
    return k if k and (on or k.get("src") == "manual") else None


def _grid_view(t: dict, path, on: bool) -> tuple:
    """(grille, grille de l'analyse, erreur) d'un fichier du son. BPM + premier temps, dans le temps du son décodé
    (celui du lecteur et de l'éditeur de grille) : calée à la main pour ce fichier s'il y en a une, sinon reprise de
    rekordbox, sinon celle de l'analyse (calée sur le kick)."""
    e = keys.entry(path) if on else None
    manual = keys.manual_grid(t, path)
    rb = keys.rb_grid(path) if not manual else None
    raw = keys.grid_raw(path) if e else None
    g = ({**manual, "src": "manual"} if manual
         else {**keys.to_decoded(path, rb), "markers": len(rb["markers"])} if rb
         else {**raw, "src": "auto"} if raw else None)
    return g, raw, e.get("grid_error") if e else None


def _version_file(t: dict, v: dict, cfg: dict) -> dict:
    """Fichier d'une version (format, qualité) et sa durée : ceux enregistrés pour le fichier principal (comme la liste
    les montrait), sinon mesurés (cleanup.media, gardé en mémoire tant que le fichier ne change pas)."""
    f = t.get("file") if v["main"] else None
    if not (f and f.get("ext")):
        m = cleanup.media(v["path"], cfg)
        return {"file": m["file"], "duration": m["duration"]}
    return {"file": f, "duration": f.get("duration") or cleanup.media(v["path"], cfg)["duration"]}


def api_library() -> dict:
    cfg = load_config()
    with LOCK:
        lib = load_lib()
    # remixes rangés comme versions : la liste de l'action (api_unfile_remixes), avant que la boucle ci-dessous ne
    # délie pour l'affichage les sons dont le fichier principal a disparu
    remixes = _remixes_to_unfile(lib, cfg)
    linked = set()
    for t in lib["tracks"]:
        track_view(t, cfg)
        if t.get("local_path"):
            linked.add(norm_path(t["local_path"]))
        linked |= {norm_path(p) for p in t["alt_paths"]}
        linked |= {norm_path(p) for p in (t.get("mirror") or {}).values()}  # copies AIFF : pas des « non liés »
    orphans = [f for f in scan_files(cfg["tracks_dir"], AUDIO_EXT) if norm_path(f["path"]) not in linked]
    replaced = {norm_path(p): t for t in lib["tracks"] for p in t.get("replaced_files") or []}
    try:  # doublons d'un fichier gardé : bouton « Supprimer » (la même sélection que la suppression, revérifiée alors)
        dupes = {norm_path(f["path"]): f["duplicate"] for f in cleanup.find_duplicates(cfg, lib)["files"]}
    except ValueError:  # dossier AIFF = dossier des sons… : le nettoyage refuse, rien n'est supprimable
        dupes = {}
    m = Matcher(lib["tracks"])
    for f in orphans:
        r = replaced.get(norm_path(f["path"]))
        if r:  # ancien fichier remplacé par un meilleur : un doublon, pas une autre version à lier (écran Doublons)
            f["replaced"] = {"id": r["id"], "title": r.get("title"),
                             "main": Path(r["local_path"]).name if r.get("local_path") else None}
        f.update(cleanup.media(f["path"], cfg))  # qualité, durée (M4A/FLAC : mesurée par mutagen)
        # venu de ta collection rekordbox : son titre et son artiste aident aussi à le trouver
        best = cleanup.best_track(f, lib["tracks"], m)
        if norm_path(f["path"]) in dupes:
            f["duplicate"] = dupes[norm_path(f["path"])]
        if best[1] is not None and best[0] >= 0.65:
            f["suggestion"] = {"id": best[1]["id"], "score": best[0]}
            lp = best[1].get("local_path")  # même durée que le fichier du son (à 2 s près) : sans doute le même mix
            dl = cleanup.media(lp, cfg)["duration"] if lp and f["duration"] else None
            f["same_mix"] = bool(dl and abs(dl - f["duration"]) < 2.0)
            if lp:  # un remix de ce son est un autre son, jamais une version : pas de « Lier comme version »
                f["remix"] = versions.remix_credit(best[1], f["path"])
        f.pop("_n", None); f.pop("_nb", None)
    lib["orphans"] = orphans
    lib["remixes"] = remixes
    lib["mix_max"] = versions.MIX_MAX  # longueur d'un nom de mix saisi : le champ de la fiche s'arrête là
    lib["ignored_files"] = [k for k in lib.get("ignored_files") or [] if Path(k.split("|")[0]).exists()]
    lib["token_configured"] = bool(load_token())
    lib["token_expires"] = token_expiry(load_token())
    lib["config"] ={**{k: cfg[k] for k in ("tracks_dir", "covers_dir", "inbox_dirs", "match_threshold",
                                            "ui_accent", "ui_density", "detect_keys", "key_notation", "export_grid")},
                     "data_dir": str(DATA), "token_path": str(TOKEN_PATH)}
    lib["xml_path"] = str(xml_path(cfg))
    lib["rekordbox_collection"] = str(rbimport.collection_path(cfg))  # export de ta collection rekordbox à reprendre
    aiff = aiff_folder(cfg)  # dossier AIFF « prêt pour rekordbox » (copies, originaux intacts)
    lib["aiff"] = {"dir": str(aiff), "exists": aiff.is_dir(), "auto": bool(cfg.get("aiff_enabled"))}
    lib["can_pick"] = core.APP_WINDOW is not None  # sélecteur d'image natif (fiche d'un son hors SoundCloud)
    lib["sync"] = dict(SYNC_STATE)
    lib["keys"] = analysis.status(lib)
    lib["notices"] = list(NOTICES)  # fichier abîmé mis de côté, sauvegarde reprise : affiché une fois par l'interface
    return lib


def _after_change(lib, cfg, t):
    versions_here = bool(versions.of(t) or versions.others(t))  # une autre version peut rester sans principale
    if cfg.get("write_tags") and versions_here:  # réglage « taguer les nouveaux fichiers » (avec la tonalité)
        tag_track_files(t, cfg, analyze=True)
    t["file"] = probe_audio(Path(t["local_path"]), t.get("duration"), cfg["lq_kbps"]) if t.get("local_path") else None
    versions.prune(t)  # noms de mix des fichiers qui ne sont plus des versions de ce son (remplacé, délié, retiré)
    if cfg.get("aiff_enabled") and versions_here:  # la copie AIFF suit le nouveau fichier (ou les versions restantes)
        try:
            mirror_track(t, cfg, mirror_taken(lib, t))
        except Exception as e:
            log(f"⚠ dossier AIFF non mis à jour : {e}")
    derive(t)
    save_lib(lib)
    export_soon()  # rekordbox.xml : un instant plus tard, hors du verrou
    analysis.start()  # autres versions, ou tags désactivés : la tonalité suit en tâche de fond


def _version_path(t: dict, path, cfg: dict) -> str:
    """Fichier d'une version du son `t` demandée par l'interface (`path` absent : la principale). Refusé si ce
    fichier n'est ni la principale ni une autre version de ce son (comparé avec norm_path), ou s'il est hors du
    dossier de sons : l'interface ne fait lire et modifier que les fichiers de la bibliothèque."""
    if not path:
        return t.get("local_path") or ""
    v = versions.find(t, path)
    if v is None or not within(Path(v["path"]), [cfg["tracks_dir"]]):
        raise ApiError("Ce fichier n'est pas une version de ce son")
    return v["path"]


def _track_audio(tid: int, path=None):
    """Fichier d'un son (la principale, ou la version `path`), prêt pour l'analyse de tonalité (sinon une erreur
    claire)."""
    from . import keydetect
    cfg = load_config()
    with LOCK:
        t = find_track(load_lib(), tid)
    vp = _version_path(t, path, cfg)
    p = Path(vp)
    if not vp or not p.is_file():
        raise ApiError("Ce son n'a pas de fichier local" if not path else "Cette version n'a plus de fichier")
    if not keys.can_analyze(p):
        reason = keydetect.unsupported_reason(p) or "format non pris en charge pour la tonalité"
        raise ApiError(reason[0].upper() + reason[1:])
    reason = keydetect.available()
    if reason:
        raise ApiError(f"Analyse indisponible : {reason}")
    return t, p, keydetect


def api_key_passages(tid: int, path=None) -> dict:
    """Passages mélodiques proposés pour un son ou une de ses versions (`path`), chacun avec sa tonalité. ≈ 2 s."""
    t, p, kd = _track_audio(tid, path)
    y, sr = kd.load_mono(p)
    out = kd.melodic_passages(y, sr)
    for x in out:
        try:
            x["key"] = kd.passage_key(y, sr, x["start"], x["end"])
        except Exception as e:
            x["error"] = str(e)
    return {"duration": round(len(y) / sr, 1), "passages": out}


def api_key_passage(body: dict) -> dict:
    """{id, start, end, path?} : tonalité du passage choisi (secondes) dans la version `path` (défaut : principale)."""
    t, p, kd = _track_audio(int(body["id"]), body.get("path"))
    y, sr = kd.load_mono(p)
    try:
        return kd.passage_key(y, sr, float(body["start"]), float(body["end"]))
    except ValueError as e:
        raise ApiError(str(e))


SEGMENT_MAX_S = 40


def api_segment(tid: int, start: float = 0.0, dur: float = SEGMENT_MAX_S, whole: bool = False,
                path=None) -> tuple[bytes, float]:
    """Extrait audio (WAV 16 bits, ≤ 40 s) ou son entier (`whole=True`, sans limite de durée) du fichier principal
    d'un son ou de la version `path`, pour l'éditeur de grille : il le joue avec un métronome calé à l'échantillon
    près. En mode « son entier », renvoie tout le son décodé en stéréo à sa fréquence ; dans les deux cas, renvoie
    aussi la durée totale du fichier décodé. Lecture seule ; le fichier vient de library.json, jamais de la requête."""
    import io
    import soundfile as sf
    cfg = load_config()
    with LOCK:
        t = find_track(load_lib(), tid)
    vp = _version_path(t, path, cfg)
    p = Path(vp)
    if not vp or not p.is_file():
        raise ApiError("Ce son n'a pas de fichier local" if not path else "Cette version n'a plus de fichier")
    if whole:
        data, sr, total = _segment_whole(p)
    else:
        dur = max(1.0, min(float(dur), SEGMENT_MAX_S))
        try:
            data, sr, total = _read_soundfile(p, float(start), dur)
        except Exception as e:  # m4a, aac, opus… : ffmpeg, comme l'analyse (keydetect.load_mono, 44,1 kHz)
            data, sr, total = _segment_ffmpeg(p, float(start), dur, e)
    buf = io.BytesIO()
    sf.write(buf, data, sr, format="WAV", subtype="PCM_16")
    return buf.getvalue(), total


def _stereo_int16(data):
    """Tableau 2D int16 stéréo (un canal dupliqué, plus de deux canaux tronqués)."""
    import numpy as np
    if data.ndim == 1:
        data = data[:, None]
    if data.shape[1] == 1:
        data = np.repeat(data, 2, axis=1)
    elif data.shape[1] > 2:
        data = data[:, :2]
    return np.ascontiguousarray(data, dtype="<i2")


def _read_soundfile(p: Path, start: float | None = None, dur: float | None = None):
    """Lit le fichier avec soundfile, en entier (`start=None`) ou une fenêtre de `dur` secondes depuis `start`.
    Renvoie (trames int16 2D, fréquence, durée totale). Un FLAC sans longueur dans l'en-tête est lu en entier par
    sf_stream puis découpé ; la fenêtre est tronquée à deux canaux (le mode « son entier » duplique un canal et
    normalise les trames lui-même)."""
    import soundfile as sf
    with sf.SoundFile(str(p)) as f:
        sr, frames = f.samplerate, f.frames
        if frames < UNKNOWN_FRAMES:
            total = frames / sr
            if start is None:
                data = f.read(dtype="int16", always_2d=True)
            else:
                a = max(0, min(int(float(start) * sr), frames))
                f.seek(a)
                data = f.read(int(dur * sr), dtype="int16", always_2d=True)[:, :2]
            return data, sr, total
    # FLAC sans durée dans l'en-tête : lu en entier (≈ 0,3 s), puis découpé
    data, sr = sf_stream(p, "int16")
    total = len(data) / sr
    if start is not None:
        a = max(0, min(int(float(start) * sr), len(data)))
        data = data[a:a + int(dur * sr), :2]
    return data, sr, total


def _segment_whole(p: Path):
    """Le son entier décodé (tableau int16 trames × 2, fréquence, durée) : soundfile d'abord, y compris sans longueur
    dans l'en-tête (sf_stream), puis ffmpeg pour les formats qu'il ne lit pas. Aucune limite de durée."""
    try:
        data, sr, _total = _read_soundfile(p)
    except Exception as e:
        return _whole_ffmpeg(p, e)
    if not len(data):
        raise ApiError("Fichier audio vide ou illisible")
    data = _stereo_int16(data)
    sr = int(sr)
    return data, sr, len(data) / sr


def _grid_decode_error(why: Exception) -> ApiError:
    """Le message unique des échecs ffmpeg de l'éditeur de grille (ffmpeg absent, code de retour ou sortie vide)."""
    return ApiError(f"Lecture du fichier impossible pour l'éditeur de grille : {why}")


def _ffmpeg_pcm(p: Path, why: Exception, start: float | None = None, dur: float | None = None):
    """Décode avec ffmpeg en int16 stéréo à REF_SR : tout le fichier (`start=None`) ou une fenêtre de `dur` secondes
    depuis `start`. Une seule construction de commande et un seul contrôle d'erreur pour les deux modes."""
    import numpy as np
    from .keydetect import REF_SR
    exe = ffmpeg_exe()
    if not exe:
        raise _grid_decode_error(why)
    cmd = [str(exe), "-v", "error", "-nostdin"]
    if start is None:
        cmd += ["-i", str(p)]
    else:
        # recherche rapide 2 s avant, puis coupe exacte après décodage : sans ce préchauffage, les premières trames
        # AAC après la recherche sont fausses (vérifié : mêmes échantillons que le décodage complet de l'analyse)
        start = max(0.0, start)
        pre = max(0.0, start - 2.0)
        cmd += ["-ss", f"{pre:.3f}", "-i", str(p), "-ss", f"{start - pre:.3f}", "-t", f"{dur:.3f}"]
    cmd += ["-map", "0:a:0", "-ac", "2", "-ar", str(REF_SR), "-f", "s16le", "-acodec", "pcm_s16le", "-"]
    kw = {"creationflags": subprocess.CREATE_NO_WINDOW} if os.name == "nt" else {}
    r = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, **kw)
    if r.returncode != 0 or not r.stdout:
        raise _grid_decode_error(why)
    data = np.frombuffer(r.stdout[:len(r.stdout) // 4 * 4], dtype="<i2").reshape(-1, 2)
    if not len(data):
        raise _grid_decode_error(why)
    return data, REF_SR


def _whole_ffmpeg(p: Path, why: Exception):
    data, sr = _ffmpeg_pcm(p, why)
    return data, sr, len(data) / sr


def _segment_ffmpeg(p: Path, start: float, dur: float, why: Exception):
    data, sr = _ffmpeg_pcm(p, why, start, dur)
    try:
        import mutagen
        total = float(mutagen.File(str(p)).info.length)
    except Exception:
        total = 0.0
    return data, sr, total


def api_grid(body: dict) -> dict:
    """Grille calée à la main dans l'éditeur : {id, bpm, inizio, battito, path?} (temps du son décodé, voir
    keys.grid_raw) ou {id, reset: true, path?} pour revenir à l'analyse. `path` : la version à régler (défaut : la
    principale), contrôlée comme une version du son. Enregistrée dans library.json, attachée à ce fichier (principale :
    grid_manual ; autre version : version_data). Avec « taguer les fichiers », le BPM remplace aussi celui du fichier
    (un fichier verrouillé n'empêche pas l'enregistrement : l'erreur est signalée) ; la copie AIFF suit ; rekordbox.xml
    est réécrit."""
    require_idle()
    cfg = load_config()
    tag_error = None
    with LOCK:
        lib = load_lib()
        t = find_track(lib, int(body["id"]))
        vp = _version_path(t, body.get("path"), cfg)
        p = Path(vp)
        if not vp or not p.is_file():
            raise ApiError("Ce son n'a pas de fichier local" if not body.get("path") else "Cette version n'a plus de fichier")
        main = versions.is_main(t, vp)
        if body.get("reset"):
            if main:
                t["grid_manual"] = None
            else:
                versions.set_grid(t, vp, None)
        else:
            try:
                bpm, first, beat = float(body["bpm"]), float(body["inizio"]), int(body.get("battito") or 1)
            except (KeyError, TypeError, ValueError):
                raise ApiError("Grille invalide")
            if not (40 <= bpm <= 300) or not (0 <= first < 60 / bpm + 0.001) or beat not in (1, 2, 3, 4):
                raise ApiError("Grille invalide : BPM entre 40 et 300, premier temps dans la première mesure")
            g = {"bpm": round(bpm, 3), "inizio": round(first, 4), "battito": beat, "sure": True,
                 "file": norm_path(p), "at": now_iso()}
            if main:
                t["grid_manual"] = g
            else:
                versions.set_grid(t, vp, g)
        if keys.rb_grid(p):  # calée ici ou « Revenir à l'analyse » : remplace une grille reprise de rekordbox
            keys.rb_update(p, grid=None)
        g = keys.grid(p, keys.manual_grid(t, p))
        if g and cfg.get("write_tags") and within(p, [cfg["tracks_dir"]]):
            try:
                write_key_bpm(p, t, bpm=bpm_text(float(g["bpm"])))  # crée les tags d'un fichier qui n'en a pas
                if main:
                    t["file"] = probe_audio(p, t.get("duration"), cfg["lq_kbps"])
            except Exception as e:  # fichier ouvert dans rekordbox… : la grille est quand même enregistrée
                tag_error = str(e)
                log(f"⚠ BPM non écrit dans {p.name} : {e}")
        if cfg.get("aiff_enabled"):
            try:
                mirror_track(t, cfg, mirror_taken(lib, t))
            except Exception as e:
                log(f"⚠ dossier AIFF non mis à jour : {e}")
        derive(t)
        save_lib(lib)
        export_soon()  # rekordbox.xml : un instant plus tard, hors du verrou
    where = "" if main else f" (version {versions.name_of(t, vp) or p.name})"
    log(f"Grille de « {t.get('title')} »{where} : " + ("celle de l'analyse" if body.get("reset") else
        f"calée à la main ({t['grid_manual']['bpm']:g} BPM, premier temps à {t['grid_manual']['inizio'] * 1000:.0f} ms)"
        if main else f"calée à la main ({float(body['bpm']):g} BPM, premier temps à {float(body['inizio']) * 1000:.0f} ms)"))
    return {"ok": True, "track": track_view(t, cfg), "tag_error": tag_error}  # enregistré : hors du verrou


def _set_key(lib, cfg, t, camelot, path=None) -> str:
    """Tonalité corrigée à la main (None = revenir à l'analyse) pour la version `path` du son `t` (défaut : la
    principale). La correction est attachée à ce fichier : key_manual pour la principale, version_data pour une autre
    version. Avec « taguer les fichiers », elle remplace aussi la tonalité écrite dans ce fichier (et sa copie du
    dossier AIFF suit). Renvoie le chemin du fichier réglé."""
    if camelot is not None and camelot not in keys.CAMELOT:
        raise ApiError("Tonalité invalide")
    vp = _version_path(t, path, cfg)
    p = Path(vp) if vp else None
    main = versions.is_main(t, vp)
    if main:
        t["key_manual"] = camelot
    elif vp:
        versions.set_key(t, vp, camelot)
    if p and (keys.rb_entry(p) or {}).get("key"):
        keys.rb_update(p, key=None)  # ton choix ici remplace la tonalité reprise de rekordbox
    name = keys.classic(camelot or (keys.cached(p) or {}).get("camelot")) if p else None
    if name and p and p.is_file() and cfg.get("write_tags") and within(p, [cfg["tracks_dir"]]):
        try:
            cover, mime = cover_of(t)
            title = versions.name_of(t, p) or t.get("title")
            tag_file(p, t, title, cover, mime, name)  # pas encore de tag : on l'ajoute avec la tonalité
            if set_key_tag(p, name) == "ok":
                log(f"Tonalité {name} écrite dans {p.name}")
            if main:
                t["file"] = probe_audio(p, t.get("duration"), cfg["lq_kbps"])
        except Exception as e:
            log(f"⚠ tonalité non écrite dans {p.name} : {e}")
    if cfg.get("aiff_enabled") and (versions.of(t) or versions.others(t)):  # une version peut rester sans principale
        try:
            mirror_track(t, cfg, mirror_taken(lib, t))
        except Exception as e:
            log(f"⚠ dossier AIFF non mis à jour : {e}")
    return vp


def api_track(body: dict) -> dict:
    """{id, forget: true} annule un ajout à la main ; {id, key} corrige la tonalité ; {id, notes | ignored | wanted}.
    Renvoie le son tel que la bibliothèque le montre (track_view), calculé une fois enregistré, hors du verrou."""
    require_idle()
    cfg = load_config()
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
            export_soon()  # rekordbox.xml : un instant plus tard, hors du verrou
            log(f"Retiré de ta liste : {t.get('name')} (fichier conservé)")
            return {"ok": True, "forgotten": gone}
        if "key" in body:  # tonalité corrigée à la main ; null = revenir à l'analyse
            vp = _set_key(lib, cfg, t, body["key"] or None, body.get("path"))
            derive(t)
            save_lib(lib)
            export_soon()  # rekordbox.xml : un instant plus tard, hors du verrou
            where = "" if not body.get("path") else f" ({versions.name_of(t, vp) or Path(vp).name})"
            log(f"Tonalité de « {t.get('title')} »{where} : " + (f"{keys.classic(body['key'])} ({body['key']}), "
                                                                    "corrigée à la main" if body.get("key") else "celle de l'analyse"))
        else:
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
    return {"ok": True, "track": track_view(t, cfg)}  # enregistré : hors du verrou


def api_version_mix(body: dict) -> dict:
    """Nom du mix d'une version, saisi dans la fiche : {id, path, mix}. `path` doit être le fichier principal ou une
    autre version de ce son (comparé avec norm_path : casse, chemin relatif), sinon refusé. Le serveur nettoie le nom
    (versions.clean_mix) ; un nom vide remet la devinette ; le même nom une fois nettoyé ne change rien. Retenu dans
    library.json (version_data, par fichier : il suit le fichier déplacé ou renommé) ; la liste, le lecteur et
    rekordbox.xml prennent ce nom, et le tag titre déjà écrit le suit (_retitle_version : seulement s'il vaut l'ancien
    nom affiché ; un titre à toi reste). Refusé pendant une synchro. Renvoie {ok, version}."""
    cfg = load_config()
    with LOCK:
        require_idle()  # sous le verrou : une synchro ne peut pas démarrer entre ce contrôle et l'écriture
        lib = load_lib()
        t = find_track(lib, int(body["id"]))
        before = versions.find(t, body.get("path"))
        if before is None or not versions.set_mix(t, before["path"], body.get("mix")):
            raise ApiError("Ce fichier n'est pas une version de ce son")
        v = versions.find(t, before["path"])
        if v == before:  # le même nom une fois nettoyé (espaces, parenthèses autour) : rien à enregistrer
            return {"ok": True, "version": v}
        _retitle_version(lib, cfg, t, v["path"], before["name"], v["name"])
        save_lib(lib)
    export_soon()  # rekordbox.xml : un instant plus tard, hors du verrou
    log(f"Nom du mix de {Path(v['path']).name} : " + (f"« {v['mix']} »" if v["state"] == versions.NAMED else
        "devinette reprise" + (f" (« {v['mix']} »)" if v["mix"] else " (à nommer)")) + f", affiché « {v['name']} »")
    return {"ok": True, "version": v}


def _retitle_version(lib: dict, cfg: dict, t: dict, path: str, old: str | None, new: str | None) -> None:
    """Le nom affiché de la version `path` du son `t` passe de `old` à `new` (nom de mix saisi ou remis à la
    devinette) : le titre déjà écrit suit (tags.retitle : seulement là où il vaut `old`, le nom que Wavhunt y a écrit ;
    un titre à toi reste), comme les autres tags :
      - dans le fichier, si le réglage « taguer les fichiers » est actif et qu'il est dans le dossier de sons ; un
        titre vide y est complété (tag_file) dès qu'il reste des versions de ce son, avec ou sans fichier principal
        (comme tag_track_files) ;
      - dans sa copie du dossier AIFF, si le dossier AIFF est tenu à jour (copie de library.json, dans ce dossier) ;
        mirror_track complète ensuite un titre vide. Un lien dur (FLAC, Opus…) n'est jamais écrit (retitle refuse).
    Un fichier verrouillé (ouvert dans rekordbox…) est noté dans le Journal : le nom de mix est quand même gardé."""
    if not old or not new or old == new:
        return
    p, n = Path(path), norm_path(path)
    if cfg.get("write_tags") and p.is_file() and within(p, [cfg["tracks_dir"]]):
        try:
            if retitle(p, old, new) == "kept":
                log(f"  {p.name} : titre gardé (pas celui que Wavhunt y avait écrit)")
            if versions.of(t) or versions.others(t):  # une version peut rester sans fichier principal
                cover, mime = cover_of(t)
                tag_file(p, t, new, cover, mime, key_for_tag(t, p, cfg), bpm_for_tag(p, cfg, t))
            if n == norm_path(t.get("local_path") or ""):
                t["file"] = probe_audio(p, t.get("duration"), cfg["lq_kbps"])
        except Exception as e:
            log(f"⚠ titre non écrit dans {p.name} : {e}")
    if not cfg.get("aiff_enabled"):
        return
    copy = next((Path(c) for s, c in (t.get("mirror") or {}).items() if norm_path(s) == n), None)
    if copy and copy.is_file() and within(copy, [aiff_folder(cfg)]):
        try:
            retitle(copy, old, new)
        except Exception as e:
            log(f"⚠ titre non écrit dans {copy.name} (dossier AIFF) : {e}")
    if versions.of(t) or versions.others(t):
        try:
            mirror_track(t, cfg, mirror_taken(lib, t))
        except Exception as e:
            log(f"⚠ dossier AIFF non mis à jour : {e}")


def _give_mirror(giver: dict, taker: dict | None, p) -> None:
    """La copie AIFF du fichier `p` suit le fichier quand il passe de `giver` à `taker` : sinon elle reste « prise »
    par `giver` et le dossier AIFF en reçoit une deuxième (« (2) »). `taker` None : seule la correspondance part, la
    copie reste sur le disque."""
    m = giver.get("mirror") or {}
    for k in [k for k in m if norm_path(k) == norm_path(p)]:
        v = m.pop(k)
        if taker is not None and not any(norm_path(x) == norm_path(p) for x in taker.get("mirror") or {}):
            taker["mirror"] = {**(taker.get("mirror") or {}), str(p): v}


def _other_version(t: dict, path) -> str | None:
    """`path` tel que le son `t` le cite dans ses autres versions (alt_paths, comparé avec norm_path : casse, chemin
    relatif). None : ce n'est pas une autre version de ce son (la principale, le fichier d'un autre son)."""
    n = norm_path(path) if path else None
    return next((a for a in t.get("alt_paths") or [] if norm_path(a) == n), None) if n else None


def _unfile_losses(t: dict, alt: str) -> dict:
    """Ce que l'autre version `alt` du son `t` perd en sortant de ses versions, sans rien modifier (l'aperçu et l'action
    le calculent de la même façon) : `mix`, son nom de mix saisi ; `copy`, sa copie du dossier AIFF, dont seule la
    correspondance part (la copie reste sur le disque) ; `grid`, sa grille calée à la main ; `key`, sa tonalité
    corrigée : versions.prune oublie sa fiche de version (les corrections sont attachées à ce fichier). None : rien
    de ce côté-là."""
    n = norm_path(alt)
    return {"mix": versions.typed_mix(t, alt),
            "copy": next((c for s, c in (t.get("mirror") or {}).items() if norm_path(s) == n), None),
            "grid": versions.typed_grid(t, alt), "key": versions.typed_key(t, alt)}


def _unfile_version(t: dict, alt: str) -> dict:
    """Sort l'autre version `alt` (chemin tel que cité dans alt_paths) des versions du son `t` : elle quitte
    alt_paths et entre dans alt_rejected (la synchro ne la rattache plus à ce son), sa correspondance AIFF, devenue
    morte, est retirée (la copie reste sur le disque), et sa fiche de version est purgée (versions.prune) : nom de mix
    saisi, grille calée à la main, tonalité corrigée. Aucun fichier n'est touché. Une seule logique pour « Ce n'est
    pas une version… » (api_not_version) et la sortie des remixes (api_unfile_remixes). Renvoie ce qui a été perdu
    (_unfile_losses)."""
    lost = _unfile_losses(t, alt)
    n = norm_path(alt)
    t["alt_paths"] = [a for a in t.get("alt_paths") or [] if norm_path(a) != n]
    t["alt_rejected"] = [*(x for x in t.get("alt_rejected") or [] if norm_path(x) != n), alt]
    _give_mirror(t, None, alt)
    versions.prune(t)
    return lost


def api_not_version(body: dict) -> dict:
    """« Ce n'est pas une version… » (fiche, section Versions) : {id, path} d'une autre version de ce son, un remix ou
    l'edit d'un autre DJ rangé là par erreur. Refusé pour un fichier qui n'est pas une autre version de ce son (la
    principale, le fichier d'un autre son ; comparé avec norm_path).
    {preview: true} (défaut) : ne touche à rien, même pendant une synchro. {preview, path, name, title, mix, copy,
    grid, key} : ce qui sera perdu : son nom de mix saisi (`mix`), la correspondance avec sa copie AIFF (`copy`, la
    copie reste), sa grille calée à la main (`grid`) et sa tonalité corrigée (`key`), None quand il n'y en a pas.
    {preview: false} : recalculé sous le verrou (un aperçu peut avoir vieilli), refusé pendant une synchro. Le fichier
    sort des versions (_unfile_version) : alt_rejected, correspondance AIFF et fiche de version (nom de mix, grille,
    tonalité) oubliés, aucun fichier touché. Il repasse dans Fichiers non liés et sort de rekordbox.xml ; c'est
    définitif : pour le retrouver, il faut le lier de nouveau (et refaire nom de mix, grille et tonalité). Renvoie
    {ok, path, mix, copy, grid, key} : ce qui a vraiment été perdu."""
    preview = body.get("preview", True) is not False
    with LOCK:
        if not preview:
            require_idle()  # sous le verrou : une synchro ne peut pas démarrer entre ce contrôle et l'écriture
        lib = load_lib()
        t = find_track(lib, int(body["id"]))
        alt = _other_version(t, body.get("path"))
        if alt is None:
            raise ApiError("Ce fichier n'est pas une autre version de ce son")
        if preview:
            return {"preview": True, "path": alt, "name": versions.name_of(t, alt), "title": t.get("title"),
                    **_unfile_losses(t, alt)}
        lost = _unfile_version(t, alt)
        derive(t)
        save_lib(lib)
    export_soon()  # rekordbox.xml : un instant plus tard, hors du verrou
    log(f"{Path(alt).name} n'est pas une version de « {t.get('title')} » : sorti de ses versions, dans Fichiers non "
        f"liés (fichier conservé, la synchro ne le rattache plus à ce son)"
        + (f" · nom de mix « {lost['mix']} » oublié" if lost["mix"] else "")
        + (f" · grille calée à la main ({lost['grid']['bpm']:g} BPM) oubliée" if lost["grid"] else "")
        + (f" · tonalité corrigée {lost['key']} oubliée" if lost["key"] else "")
        + (f" · sa copie AIFF reste : {Path(lost['copy']).name}" if lost["copy"] else ""))
    return {"ok": True, "path": alt, **lost}


def _unlink_path_everywhere(lib, p: Path, keep=None, adopt_alts: bool = False) -> list[dict]:
    """Retire `p` des autres sons (il va à `keep`). Un son qui perd ainsi son fichier principal garde ses autres
    versions (protégées du nettoyage, elles reviennent avec un nouveau fichier), sauf `adopt_alts` (même morceau :
    « Prendre » de l'écran Doublons) : elles passent à `keep`, avec leur copie AIFF. Renvoie les sons qui ont perdu
    leur fichier principal."""
    lost = []
    for o in lib["tracks"]:
        if o is keep:
            continue
        if o.get("local_path") and norm_path(o["local_path"]) == norm_path(p):
            versions.demote(o, o["local_path"])  # ses corrections restent attachées au fichier qui s'en va
            o["local_path"], o["match"], o["file"] = None, None, None
            lost.append(o)
        o["alt_paths"] = [a for a in o.get("alt_paths") or [] if norm_path(a) != norm_path(p)]
        _give_mirror(o, keep, p)
        versions.give(o, keep, p)  # nom de mix, grille et tonalité corrigés le suivent
        if o in lost and adopt_alts and keep is not None:
            mine = {norm_path(x) for x in [keep.get("local_path"), str(p), *(keep.get("alt_paths") or [])] if x}
            for a in o["alt_paths"]:
                if norm_path(a) not in mine:
                    keep["alt_paths"] = [*(keep.get("alt_paths") or []), a]
                    mine.add(norm_path(a))
                _give_mirror(o, keep, a)
                versions.give(o, keep, a)
            o["alt_paths"] = []
        if o in lost:
            derive(o)
    return lost


def _grid_carry(t: dict, old, new, cache: dict | None = None) -> dict | None | bool:
    """La grille calée à la main sur `old` peut-elle suivre `new` (même mix dans un autre fichier) ?
    None : pas de grille calée à la main sur `old`. False : elle ne peut pas suivre sans risque (autre durée, fichier
    pas encore analysé, analyses en désaccord, décalage de plus de 0,1 s). Sinon la grille pour `new` : décalée de
    l'écart mesuré entre les analyses des deux fichiers, qui doivent avoir le même BPM et le même premier temps."""
    gm = t.get("grid_manual")
    if not gm or not old or not new or gm.get("file") != norm_path(old) or norm_path(old) == norm_path(new):
        return None
    cache = {} if cache is None else cache
    do, dn = _duration(old, cache), _duration(new, cache)
    go, gn = keys.grid_raw(old), keys.grid_raw(new)
    if not (do and dn and abs(do - dn) < 2.0 and go and gn) or abs(go["bpm"] - gn["bpm"]) > 0.02:
        return False
    P = 60 / go["bpm"]
    r = (gn["battito"] - go["battito"]) % 4  # même numéro de temps des deux côtés
    base = gn["inizio"] - go["inizio"] - r * P
    delta = min((base - 4 * P * k for k in range(-3, 4)), key=abs)
    if abs(delta) > 0.1:
        return False
    delta = 0.0 if abs(delta) < 0.003 else delta  # même calage : pas de décalage au bruit de mesure près
    Pm = 60 / gm["bpm"]
    first, beat = gm["inizio"] + delta, gm["battito"]
    while first < 0:
        first, beat = first + Pm, beat % 4 + 1
    while first >= Pm:
        first, beat = first - Pm, (beat - 2) % 4 + 1
    return {**gm, "inizio": round(first, 4), "battito": beat, "file": norm_path(new), "from_file": Path(old).name}


def _grid_preview(t: dict, old, new, giver: dict | None = None, cache: dict | None = None) -> str | None:
    """Ce que deviendrait la grille calée à la main quand `t` passe de `old` à `new`, sans rien modifier : celle que
    `giver` avait calée sur ce fichier même (« Prendre » : elle suit le fichier, sans décalage), sinon la sienne si
    elle peut suivre (voir _grid_carry) et si `new` n'a pas déjà sa propre grille (fiche de version, qui la remplace).
    "suit", "perdue" ou None."""
    g = (giver or {}).get("grid_manual")
    if g and g.get("file") == norm_path(new):
        return "suit"
    if versions.typed_grid(t, new):  # le fichier repris a déjà sa grille : celle de l'ancien est remplacée
        gm = t.get("grid_manual")
        return "perdue" if gm and gm.get("file") == norm_path(old) else None
    c = _grid_carry(t, old, new, cache)
    return "suit" if c else "perdue" if c is False else None


def _mark_replaced(t: dict, previous: str | None, new) -> None:
    """L'ancien fichier principal, remplacé par un autre (import, liaison), reste sur le disque : on le retient pour
    que la synchro ne le ré-associe pas tout seul (il reviendrait dans rekordbox comme un doublon)."""
    if previous and Path(previous).exists() and norm_path(previous) != norm_path(new):
        t["replaced_files"] = [*(p for p in t.get("replaced_files") or [] if norm_path(p) != norm_path(previous)),
                               previous]


def _unmark_replaced(lib: dict, p) -> None:
    """Fichier lié à la main : ce n'est plus un fichier remplacé (ta décision prime)."""
    for o in lib["tracks"]:
        if o.get("replaced_files"):
            o["replaced_files"] = [x for x in o["replaced_files"] if norm_path(x) != norm_path(p)]


def api_link(body: dict) -> dict:
    """{id, path} lie un fichier ; {id, path, alt: true} l'ajoute comme autre version ;
    {id, alt_remove: path} (ancien appel direct de « Ce n'est pas une version… ») : refusé, rien n'est touché ; cette
    action passe par un aperçu (api_not_version) ;
    {id, path: null} délie (le fichier principal et les autres versions) ; {id, make_main: path} échange (sans
    fichier principal, pris par un autre son : cette version le devient, comme à la synchro).
    {id, path, take_alts: true} (« Prendre » de l'écran Doublons, même morceau) : le son qui avait ce fichier lui
    donne aussi ses autres versions. Le fichier garde sa copie AIFF, son nom de mix saisi et ses corrections
    (grille calée à la main, tonalité corrigée : version_data le suivent et redeviennent ceux de la principale). Une
    grille calée à la main de l'ancien principal suit le nouveau quand c'est sûr (même mix, même calage) ; sinon
    `grid: "perdue"` : elle est oubliée avec l'ancien fichier, qui sort des versions (versions.prune)."""
    if "alt_remove" in body:  # une page pas rechargée : sans ce refus, le corps passerait pour un « Délier »
        raise ApiError("Recharge la page : « Ce n'est pas une version… » montre maintenant un aperçu avant d'agir")
    require_idle()
    cfg = load_config()
    note, grid = None, None
    lost_info = {"grid": None, "key": None}
    with LOCK:
        lib = load_lib()
        t = find_track(lib, int(body["id"]))
        path = body.get("path")
        if body.get("make_main"):  # échange version principale <-> autre version
            p = norm_path(body["make_main"])
            alts = t.get("alt_paths") or []
            new_main = next((a for a in alts if norm_path(a) == p), None)
            if not new_main:
                raise ApiError("Ce fichier n'est pas une autre version de ce son")
            versions.demote(t, t.get("local_path"))  # ses corrections restent attachées à son fichier (autre version)
            t["alt_paths"] = [a for a in alts if a != new_main] + ([t["local_path"]] if t.get("local_path") else [])
            t["local_path"] = new_main
            versions.promote(t, new_main)  # les corrections de ce fichier deviennent celles de la principale
            t["match"] = {"method": "manual", "at": now_iso()}
        elif path:
            p = Path(path)
            if not p.is_file() or p.suffix.lower() not in AUDIO_EXT or not within(p, [cfg["tracks_dir"]]):
                raise ApiError("Fichier invalide (il doit être dans le dossier de sons)")
            _unmark_replaced(lib, p)
            if body.get("alt"):
                if not t.get("local_path"):
                    raise ApiError("Ce son n'a pas encore de fichier principal")
                _unlink_path_everywhere(lib, p, keep=t)
                if norm_path(p) != norm_path(t["local_path"]):
                    t["alt_paths"] = [*(t.get("alt_paths") or []), str(p)]
            else:
                previous = t.get("local_path")
                old_key = t.get("key_manual") if previous else None
                old_grid = (t.get("grid_manual") if previous and norm_path(previous) != norm_path(p)
                            and (t.get("grid_manual") or {}).get("file") == norm_path(previous) else None)
                # même mix dans un autre fichier : la grille calée à la main peut suivre (calculée avant l'échange)
                carry = _grid_carry(t, previous, p) if previous and norm_path(previous) != norm_path(p) else None
                n_alts = len(t.get("alt_paths") or [])
                versions.demote(t, previous)  # les corrections de l'ancien fichier restent les siennes
                lost = _unlink_path_everywhere(lib, p, keep=t, adopt_alts=bool(body.get("take_alts")))
                t["alt_paths"] = [a for a in t.get("alt_paths") or [] if norm_path(a) != norm_path(p)]
                _mark_replaced(t, previous, p)
                t["local_path"] = str(p)
                versions.promote(t, p)  # ses corrections (reprises avec le fichier) deviennent celles de la principale
                recovered = bool(t.get("grid_manual")) and (not previous or norm_path(previous) != norm_path(p))
                if recovered or (not t.get("grid_manual") and isinstance(carry, dict)):
                    if not recovered:
                        t["grid_manual"] = carry
                    grid = "suit"
                elif not t.get("grid_manual") and carry is False:
                    grid = "perdue"
                if previous and norm_path(previous) != norm_path(p):
                    preserved = not recovered and grid == "suit"  # seule la grille reportée de l'ancien garde sa grille
                    lost_info = {"grid": None if preserved else old_grid, "key": old_key}
                t["match"] = {"method": "manual", "at": now_iso()}
                adopted = len(t["alt_paths"]) - n_alts
                # deux uploads du même morceau portent souvent le même titre : l'uploader les distingue
                who = lambda x: f"« {x.get('title')} »" + (f" ({x['uploader']})" if x.get("uploader") and any(  # noqa: E731
                    o.get("title") == t.get("title") for o in lost) else "")
                grid_note = {"suit": ", grille calée à la main " + ("du fichier repris reprise" if recovered else "reportée"),
                             "perdue": " · ⚠ la grille calée à la main ne suit pas"
                                        " (calage différent ou pas encore analysé) : recale-la"}.get(grid, "")
                if grid == "suit" and recovered and lost_info["grid"]:
                    grid_note += " (celle de l'ancien fichier est perdue)"
                note = (f"Lié : {p.name} → {who(t)}"
                        + "".join(f" (pris à {who(o)}, qui n'a plus de fichier)" for o in lost)
                        + (f", {adopted} autre(s) version(s) reprise(s) avec lui" if adopted > 0 else "")
                        + (f", ancien fichier conservé : {Path(previous).name}" if previous and norm_path(previous) != norm_path(p) else "")
                        + grid_note
                        + (f" · tonalité corrigée {lost_info['key']} oubliée" if lost_info["key"] else ""))
        else:  # délié : ses autres versions repartent avec lui dans Fichiers non liés
            prev = t.get("local_path")
            old_key = t.get("key_manual")
            old_grid = (t.get("grid_manual") if prev and (t.get("grid_manual") or {}).get("file") == norm_path(prev) else None)
            versions.demote(t, prev)  # ses corrections partent avec lui
            t["local_path"], t["alt_paths"] = None, []
            t["match"] = {"method": "unlinked", "at": now_iso()}
            lost_info = {"grid": old_grid, "key": old_key}
        _after_change(lib, cfg, t)
    if note:
        log(note)
    return {"ok": True, "grid": grid, "lost": lost_info}


def _duration(p, cache: dict) -> float | None:
    """Durée d'un fichier ; un FLAC sans durée dans l'en-tête est décodé (une fois)."""
    k = norm_path(p)
    if k not in cache:
        d = duration_of(p)
        if d is None:
            try:
                y, sr = keys.keydetect.load_mono(Path(p))
                d = len(y) / sr if sr else None
            except Exception:
                d = None
        cache[k] = d
    return cache[k]


def _file_info(p, cache: dict, cfg: dict) -> dict:
    """Ce que l'écran Doublons montre d'un fichier : nom, taille, durée, qualité."""
    P = Path(p)
    try:
        size = P.stat().st_size
    except OSError:
        size = 0
    return {"path": str(p), "name": P.name, "size": size, "duration": round(_duration(p, cache) or 0, 1),
            "file": probe_audio(P, None, cfg["lq_kbps"])}


def _group_id(tid: int, keep: str, gone: list) -> str:
    """Identifiant d'un groupe de doublons : change dès que le fichier gardé ou les fichiers mis de côté changent."""
    raw = json.dumps([tid, norm_path(keep), sorted(norm_path(g) for g in gone)], ensure_ascii=False)
    return hashlib.sha1(raw.encode()).hexdigest()[:16]


def _gone_lost(t: dict, path: str, was_main: bool, grid: str | None) -> dict:
    """Corrections attachées au fichier `path` qui seront perdues en le mettant de côté (Doublons : versions.prune
    efface sa fiche de version) : `grid`, sa grille calée à la main, et `key`, sa tonalité corrigée. Pour l'ancien
    fichier principal (`was_main`, échangé contre un meilleur fichier), sa grille n'est gardée que si `grid` vaut
    "suit" (elle suit le nouveau) ; sa tonalité est perdue (elle ne suit pas un autre fichier)."""
    if was_main:
        gm = t.get("grid_manual")
        gm = gm if grid != "suit" and gm and gm.get("file") == norm_path(path) else None
        return {"grid": gm, "key": t.get("key_manual")}
    return {"grid": versions.typed_grid(t, path), "key": versions.typed_key(t, path)}


def _take_lost(x: dict, y: dict, grid: str | None) -> dict:
    """Corrections de l'ancien fichier principal du son `x` perdues quand `x` prend le fichier de `y` (« Prendre »
    de l'écran Doublons, api_link take_alts) : sa grille calée à la main, sauf si elle suit le nouveau fichier (ni
    remplacée par celle que le fichier pris avait déjà : `grid` "suit" vient alors du fichier pris), et sa tonalité
    corrigée (elle ne suit jamais un autre fichier). Même règle que l'action."""
    old, p = x.get("local_path"), norm_path(y.get("local_path") or "")
    gm = x.get("grid_manual")
    gm = gm if gm and gm.get("file") == norm_path(old) else None
    giver_grid = bool((y.get("grid_manual") or {}).get("file") == p and y.get("grid_manual"))
    return {"grid": gm if gm and (giver_grid or grid == "perdue") else None, "key": x.get("key_manual")}


def dup_versions(lib: dict, cfg: dict | None = None) -> dict:
    """Doublons d'un même son (écran Doublons) :
      - groups / duplicates : « autres versions » qui sont le même mix que le fichier principal (même durée à 2 s
        près : l'ancien m4a à côté d'un FLAC…). Un seul fichier reste par son ; sauf celles que tu as marquées
        « Pas un doublon » (not_dup : même durée, autre mix) ;
      - twins : deux sons SoundCloud du même morceau, chacun avec son fichier du même mix, dont l'un associé
        automatiquement : rekordbox en reçoit deux. Rien d'automatique ici : l'écran propose « Prendre » (api_link,
        l'ancien fichier est marqué remplacé). Sauf ceux marqués « Pas un doublon » (twin_ok)."""
    cfg = cfg or load_config()
    cache, dups, groups, twins = {}, [], [], []
    same = lambda a, b: (lambda x, y: bool(x and y and abs(x - y) < 2.0))(_duration(a, cache), _duration(b, cache))  # noqa: E731
    local = [t for t in lib["tracks"] if t.get("local_path") and Path(t["local_path"]).exists()]
    lossy = lambda p: Path(p).suffix.lower().lstrip(".") in LOSSY  # noqa: E731
    label = lambda t: f"{t.get('artist')} - {t.get('title')}" if t.get("artist") else t.get("title")  # noqa: E731
    for t in local:
        main = t["local_path"]
        distinct = {norm_path(x) for x in t.get("not_dup") or []} | {norm_path(main)}  # le principal écrit autrement : lui-même
        twins_ = [a for a in t.get("alt_paths") or [] if Path(a).exists() and norm_path(a) not in distinct and same(a, main)]
        if not twins_:
            continue
        # un seul fichier reste par son : le principal, ou le premier sans perte (WAV face à un MP3) qui le remplace.
        # Tous les autres (l'ancien principal compris) sont mis de côté : aucun ne doit rester sans rôle.
        best = next((a for a in twins_ if not lossy(a)), None) if lossy(main) else None
        keep = best or main
        gone_list = [g for g in [main, *twins_] if g != keep]
        grid = _grid_preview(t, main, keep, cache=cache) if keep != main else None
        for gone in gone_list:
            dups.append({"id": t["id"], "title": label(t), "path": gone,
                         "action": "swap" if gone == main else "detach", "gone": gone, "name": Path(gone).name,
                         "keep": keep, "main": Path(keep).name,
                         "rekordbox_name": versions.name_of(t, gone),
                         "duration": round(_duration(gone, cache) or 0, 1)})
        groups.append({"id": _group_id(t["id"], keep, gone_list), "track_id": t["id"], "title": label(t),
                       "swap": keep != main, "grid": grid,
                       "keep": {**_file_info(keep, cache, cfg), "was_main": keep == main},
                       "gone": [{**_file_info(g, cache, cfg), "was_main": g == main,
                                 "lost": _gone_lost(t, g, g == main, grid)} for g in gone_list]})
    m = Matcher(local)
    seen = set()
    side = lambda t: {"track_id": t["id"], "title": label(t), "uploader": t.get("uploader"), "url": t.get("url"),  # noqa: E731
                      "hors_sc": bool(t.get("hors_sc")),
                      "playlists": t.get("playlists") or [], "match": (t.get("match") or {}).get("method"),
                      **_file_info(t["local_path"], cache, cfg)}
    for t in local:
        if (t.get("match") or {}).get("method") != "auto":
            continue
        f = {"stem": Path(t["local_path"]).stem, "duration": _duration(t["local_path"], cache)}
        for o in local:
            pair = frozenset((t["id"], o["id"]))
            if o is t or pair in seen or o["id"] in (t.get("twin_ok") or []) or t["id"] in (o.get("twin_ok") or []):
                continue
            if norm_path(o["local_path"]) != norm_path(t["local_path"]) and m.score(f, o) >= 0.85 \
                    and same(t["local_path"], o["local_path"]):
                seen.add(pair)
                # « Prendre » : ce que devient la grille calée à la main de celui qui prend le fichier de l'autre
                take = lambda x, y: _grid_preview(x, x["local_path"], y["local_path"], giver=y, cache=cache)  # noqa: E731
                gt, go = take(t, o), take(o, t)
                twins.append({"id": t["id"], "title": label(t), "file": Path(t["local_path"]).name,
                              "other_id": o["id"], "other_file": Path(o["local_path"]).name,
                              "a": {**side(t), "grid_take": gt, "lost_take": _take_lost(t, o, gt)},
                              "b": {**side(o), "grid_take": go, "lost_take": _take_lost(o, t, go)}})
                break
    return {"duplicates": dups, "groups": groups, "twins": twins}


def replaced_on_disk(lib: dict, cfg: dict) -> list[dict]:
    """Anciens fichiers remplacés par un meilleur (replaced_files) encore dans le dossier de sons, avec leur état :
    « deletable » (dans la liste du nettoyage, cleanup.find_orphans : la même sélection que la suppression),
    « ignored » (ignorés par toi), « linked » (liés à un autre son), « kept » (gardés par le nettoyage pour une autre
    raison, dans `why` : caché, en cours d'analyse, dans un sous-dossier…). Le nettoyage revérifie tout au moment
    d'agir."""
    ign, linked, seen, out = cleanup._ignored_paths(lib), cleanup._linked_paths(lib), set(), []
    try:
        deletable, why = {norm_path(f["path"]) for f in cleanup.find_orphans(cfg, lib)["files"]}, None
    except ValueError as e:  # dossier AIFF = dossier des sons… : le nettoyage refuse, rien n'est supprimable
        deletable, why = set(), str(e)
    for t in lib["tracks"]:
        for p in t.get("replaced_files") or []:
            n, P = norm_path(p), Path(p)
            if n in seen or not P.is_file() or not within(P, [cfg["tracks_dir"]]):
                continue
            seen.add(n)
            state = "linked" if n in linked else "ignored" if n in ign else "deletable" if n in deletable else "kept"
            out.append({"path": str(P), "name": P.name, "size": P.stat().st_size, "track_id": t["id"],
                        "title": f"{t.get('artist')} - {t.get('title')}" if t.get("artist") else t.get("title"),
                        "main": Path(t["local_path"]).name if t.get("local_path") else None, "state": state,
                        **({"why": why or ("dans un sous-dossier : le nettoyage ne regarde que le dossier de sons lui-même"
                                           if norm_path(P.parent) != norm_path(cfg["tracks_dir"])
                                           else "caché, en cours d'analyse ou protégé")} if state == "kept" else {})})
    return sorted(out, key=lambda r: r["name"].lower())


def api_dedupe_versions(body: dict) -> dict:
    """{preview: true (par défaut)} : liste des doublons (écran Doublons) : groupes à nettoyer, sons SoundCloud
    jumeaux et anciens fichiers remplacés encore sur le disque. Ne touche à rien.
    {preview: false, accept: [identifiants de groupes cochés]} : détache les « autres versions » qui sont le même mix
    que le fichier principal. Un seul fichier reste par son : le principal, ou le premier doublon sans perte s'il est
    un MP3/M4A. Liste recalculée à l'action : un groupe qui a changé depuis l'aperçu (autre fichier gardé ou mis de
    côté) n'est pas appliqué (compté dans `changed`). Les fichiers ne sont pas touchés : les autres passent dans
    « Fichiers non liés » (marqués remplacés, la synchro ne les rattache plus) ; leur copie AIFF reste sur le disque,
    sans référence. Leur fiche de version est oubliée avec eux (versions.prune) : l'aperçu annonce les corrections
    perdues (gone[].lost : grid, key). Une grille calée à la main sur l'ancien principal suit le nouveau quand c'est
    sûr (_grid_carry) et que celui-ci n'a pas déjà sa grille (`grid: "suit"`) ; sinon elle est perdue (`grid:
    "perdue"`, le son est listé dans `grids_lost`). La tonalité corrigée de l'ancien principal ne suit pas un
    autre fichier : elle est perdue."""
    preview = body.get("preview", True) is not False
    accept = body.get("accept")
    if not preview:
        require_idle()
        if not isinstance(accept, list):
            raise ApiError("Aperçu manquant : rouvre la liste des doublons avant de nettoyer")
    cfg = load_config()
    if preview:  # lecture seule, sur une copie : le verrou n'est pas tenu pendant la mesure des fichiers (~1 s)
        with LOCK:
            lib = load_lib()
        return {**dup_versions(lib, cfg), "replaced": replaced_on_disk(lib, cfg)}
    with LOCK:
        lib = load_lib()
        found = dup_versions(lib, cfg)  # recalculé sous le verrou au moment d'agir : un aperçu peut avoir vieilli
        by_id = {t["id"]: t for t in lib["tracks"]}
        todo = [g for g in found["groups"] if g["id"] in set(accept)]
        changed = len(set(accept) - {g["id"] for g in found["groups"]})
        done, applied = 0, []
        for g in todo:  # un son à la fois : un seul échange, même avec plusieurs doublons
            t = by_id[g["track_id"]]
            keep = g["keep"]["path"]
            ds = [d["path"] for d in g["gone"]]
            gone = {norm_path(p) for p in ds}
            swap = norm_path(keep) != norm_path(t["local_path"])
            old_main = t.get("local_path")
            carry = _grid_carry(t, old_main, keep) if swap else None  # calculée avant l'échange
            if swap:
                versions.demote(t, old_main)  # ses corrections restent attachées à l'ancien fichier (mis de côté)
            t["alt_paths"] = [a for a in t.get("alt_paths") or [] if norm_path(a) not in gone | {norm_path(keep)}]
            if swap:  # le meilleur fichier devient le principal ; l'ancien principal est mis de côté
                t["local_path"], t["match"] = keep, {"method": "manual", "at": now_iso()}
                versions.promote(t, keep)  # les corrections de ce fichier deviennent celles de la principale
                if not t.get("grid_manual") and g.get("grid") == "suit" and isinstance(carry, dict):
                    t["grid_manual"] = carry  # même mix dans un autre fichier : elle suit si c'est sûr
                g["grid_result"] = g.get("grid")  # "suit" ou "perdue" : l'ancienne grille est gardée ou oubliée
                t["file"] = probe_audio(Path(keep), t.get("duration"), cfg["lq_kbps"])
            t["alt_rejected"] = list({*(t.get("alt_rejected") or []), *ds})
            for p in ds:
                _mark_replaced(t, p, t["local_path"])
            versions.prune(t)  # nom de mix d'un fichier mis de côté : il n'est plus une version de ce son
            applied.append(g)
            derive(t)
            if swap and cfg.get("write_tags"):
                try:
                    tag_track_files(t, cfg)
                except Exception as e:
                    log(f"⚠ tags {Path(keep).name} : {e}")
            if cfg.get("aiff_enabled"):
                try:
                    mirror_track(t, cfg, mirror_taken(lib, t))
                except Exception as e:
                    log(f"⚠ dossier AIFF non mis à jour : {e}")
            done += len(ds)
        if applied:
            save_lib(lib)
            export_soon()  # rekordbox.xml : un instant plus tard, hors du verrou
    log(f"Doublons : {done} fichier(s) mis de côté, gardés dans « Fichiers non liés »"
        + (f" · {changed} son(s) pas touché(s) : changé(s) depuis l'aperçu" if changed else ""))
    for g in applied:
        for d in g["gone"]:
            log(f"  {d['name']} mis de côté (même mix que {g['keep']['name']}"
                + (", le meilleur fichier, qui devient le principal)" if d["was_main"] else ")"))
        if g.get("grid_result") == "suit":
            log(f"  grille calée à la main de « {g['title']} » reportée sur {g['keep']['name']}")
        elif g.get("grid_result") == "perdue":
            log(f"  ⚠ grille calée à la main de « {g['title']} » : elle ne suit pas {g['keep']['name']}, recale-la")
        for d in g["gone"]:
            if (d.get("lost") or {}).get("key"):
                log(f"  tonalité corrigée de {d['name']} (« {g['title']} ») perdue avec lui")
    lost = [g["title"] for g in applied if g.get("grid_result") == "perdue"]
    keys_lost = [g["title"] for g in applied if any((d.get("lost") or {}).get("key") for d in g["gone"])]
    return {"ok": True, "detached": done, "tracks": len(applied), "changed": changed, "grids_lost": lost,
            "keys_lost": keys_lost}


def api_dup_distinct(body: dict) -> dict:
    """« Pas un doublon », retenu dans library.json (la synchro le garde). {id, path} : cette autre version a la
    même durée que le fichier principal mais c'est un autre mix (not_dup). {id, other_id} : ces deux sons
    SoundCloud sont deux morceaux différents (twin_ok, sur les deux). Aucun fichier touché."""
    require_idle()
    with LOCK:
        lib = load_lib()
        t = find_track(lib, int(body["id"]))
        if body.get("path"):
            p = str(body["path"])
            if not any(norm_path(a) == norm_path(p) for a in t.get("alt_paths") or []):
                raise ApiError("Ce fichier n'est pas une autre version de ce son")
            t["not_dup"] = [*(x for x in t.get("not_dup") or [] if norm_path(x) != norm_path(p)), p]
            what = f"{Path(p).name} n'est pas un doublon de {Path(t['local_path']).name if t.get('local_path') else '?'}"
        elif body.get("other_id") is not None:
            o = find_track(lib, int(body["other_id"]))
            if o is t:
                raise ApiError("Choisis deux sons différents")
            for a, b in ((t, o), (o, t)):
                a["twin_ok"] = sorted({*(a.get("twin_ok") or []), b["id"]})
            what = f"« {t.get('title')} » et « {o.get('title')} » sont deux morceaux différents"
        else:
            raise ApiError("Rien à retenir")
        save_lib(lib)
    log(f"Doublons : {what} (retenu)")
    return {"ok": True}


def _remixes_to_unfile(lib: dict, cfg: dict) -> list[dict]:
    """Remixes rangés comme versions (versions.misfiled_remixes) que l'on peut sortir des versions : ceux dont le
    fichier est sur le disque, directement dans le dossier de sons, là où Fichiers non liés les montrera ensuite. Un
    remix rangé dans un sous-dossier ou ailleurs reste tel quel (une fois sorti, il ne serait plus visible nulle part).
    Chaque entrée porte aussi `lost` : ce que sa sortie fera perdre (_unfile_losses : nom de mix saisi, grille calée
    à la main, tonalité corrigée, et sa correspondance AIFF dont la copie reste sur le disque)."""
    root = norm_path(cfg["tracks_dir"])
    by_id = {t["id"]: t for t in lib["tracks"]}
    out = []
    for r in versions.misfiled_remixes(lib["tracks"]):
        if Path(r["path"]).is_file() and norm_path(Path(r["path"]).parent) == root:
            out.append({**r, "lost": _unfile_losses(by_id[r["id"]], r["path"])})
    return out


def api_unfile_remixes(body: dict) -> dict:
    """Remixes rangés comme versions (versions.misfiled_remixes : crédit de remix absent du son).
    {preview: true} (défaut) : {remixes: [{id, title, artist, path, credit, lost}]} (`lost` : nom de mix saisi,
    grille calée à la main, tonalité corrigée et correspondance AIFF qui partiront avec sa sortie ; la copie AIFF
    reste sur le disque). Ne touche à rien.
    {preview: false, files: [{id, path}] de l'aperçu confirmé} : liste recalculée sous le verrou (un aperçu peut avoir
    vieilli) ; seuls les fichiers confirmés ET encore dans la liste sortent des versions (_unfile_version, comme « Ce
    n'est pas une version… ») : ils quittent alt_paths et entrent dans alt_rejected (la synchro ne les rattache plus à
    ce son), leur correspondance AIFF (mirror), devenue morte, est retirée (la copie reste sur le disque) et leur
    fiche de version est oubliée (nom de mix saisi, grille calée à la main, tonalité corrigée). Aucun fichier n'est
    touché : ils repassent dans « Fichiers non liés » et sortent de rekordbox.xml jusqu'à ce que tu les lies ; leurs
    analyses restent dans keys.json (par fichier). Pas touchés : un fichier confirmé disparu du disque (`missing`, ses
    noms), un fichier confirmé qui n'est plus dans la liste (`changed` : lié ailleurs, déjà sorti), un remix rangé
    depuis l'aperçu (`not_shown`). Refusé pendant une synchro. Renvoie aussi `lost` : les pertes réellement subies
    ([{id, title, path, name, mix, copy, grid, key}]). Une ligne par fichier sorti dans le Journal."""
    preview = body.get("preview", True) is not False
    confirmed = body.get("files")
    if not preview and (not isinstance(confirmed, list) or not confirmed):
        raise ApiError("Aperçu manquant : rouvre Fichiers non liés avant de sortir les remixes des versions")
    key = lambda r: (r["id"], norm_path(r["path"]))  # noqa: E731
    cfg = load_config()
    with LOCK:
        if not preview:
            require_idle()  # sous le verrou : une synchro ne peut pas démarrer entre ce contrôle et l'écriture
        lib = load_lib()
        found = _remixes_to_unfile(lib, cfg)
        if preview:
            return {"remixes": found}
        shown = {}  # (son, fichier) que tu as vus et confirmés -> chemin tel que reçu
        for c in confirmed:
            try:
                shown[(int(c["id"]), norm_path(c["path"]))] = str(c["path"])
            except (KeyError, TypeError, ValueError):
                continue
        todo = list({key(r): r for r in found if key(r) in shown}.values())
        done = {key(r) for r in todo}
        missing = [Path(p).name for k, p in shown.items() if k not in done and not Path(p).is_file()]
        changed = len(shown) - len(todo) - len(missing)
        not_shown = sum(1 for r in found if key(r) not in shown)
        by_id = {t["id"]: t for t in lib["tracks"]}
        lost_rows = []
        for r in todo:  # r["path"] : tel que cité dans alt_paths (versions.misfiled_remixes)
            lost = _unfile_version(by_id[r["id"]], r["path"])
            lost_rows.append({"id": r["id"], "title": r["title"], "path": r["path"],
                              "name": Path(r["path"]).name, **lost})
        if todo:
            save_lib(lib)
    if todo:
        export_soon()  # rekordbox.xml : un instant plus tard, hors du verrou
    log(f"Remixes rangés comme versions : {len(todo)} sorti(s) des versions, dans Fichiers non liés"
        + (f" · {len(missing)} introuvable(s) sur le disque, pas touché(s)" if missing else "")
        + (f" · {changed} plus dans la liste depuis l'aperçu, pas touché(s)" if changed else "")
        + (f" · {not_shown} rangé(s) depuis l'aperçu, pas touché(s)" if not_shown else ""))
    for r in lost_rows:
        log(f"  {r['name']} sorti des versions de « {r['title']} » : un autre son ; aucun fichier touché, hors de "
            f"rekordbox.xml jusqu'à ce que tu le lies"
            + (f" · nom de mix « {r['mix']} » oublié" if r.get("mix") else "")
            + (f" · grille calée à la main ({r['grid']['bpm']:g} BPM) oubliée" if r.get("grid") else "")
            + (f" · tonalité corrigée {r['key']} oubliée" if r.get("key") else "")
            + (f" · sa copie AIFF reste : {Path(r['copy']).name}" if r.get("copy") else ""))
    for name in missing:
        log(f"  ⚠ {name} : introuvable sur le disque, pas touché")
    return {"ok": True, "unfiled": len(todo), "missing": missing, "changed": changed, "not_shown": not_shown,
            "lost": lost_rows}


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


def api_clean_orphans(body: dict) -> dict:
    """{preview: true} (défaut) : liste les fichiers audio du dossier des sons liés à aucun son, sans rien toucher.
    {preview: false, files: [{path, size}] de l'aperçu confirmé} : supprime ceux qui sont encore non liés
    (l'interface demande confirmation), purge leurs analyses et les correspondances AIFF devenues mortes. Les fichiers
    liés, ignorés, repris de rekordbox et les copies AIFF ne sont jamais supprimés.
    {dups: true} : seulement les doublons d'un fichier gardé (cleanup.find_duplicates) ; à la suppression, chaque
    fichier est confirmé avec son fichier gardé ({path, size, keep}) et n'est supprimé que s'il en est encore le
    doublon."""
    require_idle()
    cfg = load_config()
    preview = body.get("preview", True) is not False
    dups = body.get("dups") is True
    confirmed = body.get("files")
    if not preview and (not isinstance(confirmed, list) or not confirmed):
        raise ApiError("Liste des fichiers à supprimer manquante : relance l'aperçu")
    with LOCK:
        lib = load_lib()
        try:
            if preview:
                r = cleanup.find_duplicates(cfg, lib) if dups else cleanup.find_orphans(cfg, lib)
            else:
                r = cleanup.delete_orphans(cfg, lib, confirmed, dups=dups)
        except ValueError as e:  # dossier AIFF = dossier des sons, dossier des sons = Inbox…
            raise ApiError(str(e))
        if not preview and r["library_changed"]:
            save_lib(lib)
    if not preview:
        log(f"{'Doublons' if dups else 'Fichiers non liés'} : {r['deleted']} supprimé(s) ({r['bytes'] / 1048576:.1f} Mo)"
            + (f", {len(r['errors'])} erreur(s)" if r["errors"] else "")
            + (f", {r['purged']} analyse(s) purgée(s)" if r["purged"] else "")
            + (f", {r['changed']} gardé(s) car {'plus un doublon, ' if dups else ''}lié(s), modifié(s) ou disparu(s) "
               f"depuis l'aperçu" if r["changed"] else "")
            + (f", {r['not_shown']} nouveau(x) gardé(s) (pas dans l'aperçu)" if r["not_shown"] else ""))
        for e in r["errors"]:
            log(f"  ⚠ {e['name']} : {e['error']}")
        if r["library_changed"]:
            export_soon()  # rekordbox.xml : un instant plus tard, hors du verrou
    return r


def _same_volume(a: Path, b: Path) -> bool:
    """Même disque (volume) : un déplacement est un simple renommage. Sinon (clé USB, disque externe, partage
    réseau), « déplacer » effacerait le fichier de ce disque : on copie."""
    try:
        return a.stat().st_dev == b.stat().st_dev
    except OSError:
        return False


def api_import(body: dict) -> dict:
    """{id, path, member?} : range un fichier d'un dossier surveillé dans le dossier de sons, renommé, et le lie.
    Déplacé s'il est sur le même disque que le dossier de sons (Téléchargements, JDownloader) ; COPIÉ s'il est sur un
    autre disque (clé USB d'un ami, disque externe) : l'original n'est pas touché. Un fichier d'un zip est extrait (le
    zip reste). Copie et zip sont retenus (match.source : chemin, membre, taille) : l'Inbox ne les propose plus.
    Un fichier qu'un autre programme garde ouvert n'est pas déplacé : refus clair, sans copie laissée à moitié."""
    require_idle()
    cfg = load_config()
    src = Path(body["path"])
    member = body.get("member") or None
    if not src.is_file() or not within(src, cfg["inbox_dirs"]):
        raise ApiError("Fichier invalide (il doit être dans un dossier inbox)")
    ext = Path(member or src.name).suffix.lower()
    if ext not in AUDIO_EXT or (member and src.suffix.lower() != ".zip"):
        raise ApiError("Ce n'est pas un fichier audio")
    tracks_dir = Path(cfg["tracks_dir"])
    if not tracks_dir.is_dir():
        raise ApiError(f"Dossier de sons introuvable : {tracks_dir}")
    copy = not member and not _same_volume(src, tracks_dir)
    with LOCK:
        lib = load_lib()
        t = find_track(lib, int(body["id"]))
        dest = unique_path(tracks_dir / (make_basename(t, cfg) + ext))
        source = None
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
            source = {"path": str(src), "member": member, "size": info.file_size}
        elif copy:  # autre disque : copie complète d'abord (nom non audio, invisible des scans), puis renommage
            tmp = dest.with_name(dest.name + ".wavhunt.part")
            try:
                shutil.copy2(src, tmp)
                if tmp.stat().st_size != src.stat().st_size:
                    raise ApiError(f"Copie incomplète de {src.name} (disque plein ou clé retirée ?)")
                os.replace(tmp, dest)
            except OSError as e:
                raise ApiError(f"Copie impossible de {src.name} : {e.strerror or e}")
            finally:
                if tmp.exists():
                    try:
                        tmp.unlink()
                    except OSError:
                        pass
            original = src.name
            # taille de la copie (vérifiée égale à l'original) : relire la clé ici échouerait si elle vient d'être retirée
            source = {"path": str(src), "member": None, "size": dest.stat().st_size}
        else:
            try:
                shutil.move(str(src), str(dest))
            except OSError as e:
                # fichier ouvert ailleurs (Windows refuse de le déplacer) : shutil.move a pu le copier sans pouvoir
                # effacer l'original ; la copie est retirée, l'original reste où il était
                if src.exists():
                    try:
                        dest.unlink(missing_ok=True)
                    except OSError:
                        pass
                raise ApiError(f"Déplacement impossible de {src.name} : il est peut-être ouvert dans un autre "
                               f"programme ({e.strerror or e})")
            original = src.name
        previous = t.get("local_path")
        try:
            _mark_replaced(t, previous, dest)
            versions.demote(t, previous)  # les corrections de l'ancien fichier ne passent pas à celui importé
            t["local_path"] = str(dest)
            versions.promote(t, dest)
            t["match"] = {"method": "import", "at": now_iso(), "original_filename": original,
                          **({"source": source} if source else {})}
            _after_change(lib, cfg, t)
        except Exception:
            # rien d'enregistré : on remet le fichier où il était, pour ne pas le « perdre » entre deux dossiers
            try:
                if member or copy:
                    dest.unlink(missing_ok=True)
                else:
                    shutil.move(str(dest), str(src))
            except OSError:
                pass
            raise
    log(f"Importé : {original} → {dest.name}" + (f" (copié : l'original reste dans {src.parent})" if copy else "")
        + (f" (ancien fichier conservé : {Path(previous).name})" if previous else ""))
    return {"ok": True, "dest": str(dest), "copied": copy}


def api_reveal(body: dict) -> dict:
    cfg = load_config()
    p = Path(body.get("path") or "")
    roots = [cfg["tracks_dir"], cfg["covers_dir"], *cfg["inbox_dirs"], str(DATA), str(xml_path(cfg).parent),
             str(aiff_folder(cfg))]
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
    path = export_now()  # bouton Exporter : tout de suite (la bibliothèque est relue, le verrou n'est pas tenu)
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
        export_soon()  # rekordbox.xml : un instant plus tard, hors du verrou
    waiting = analysis.status(lib)
    log(f"Tags écrits dans {total['ok']} fichier(s) · {total['already']} déjà complet(s)"
        + (f" · tonalité pas encore connue pour {waiting['pending']} fichier(s) : analyse en cours, relance "
           f"« Écrire les tags » quand elle sera finie" if waiting.get("pending") else "")
        + (f" · {total['unsupported']} autre format (flac, opus…) non géré" if total["unsupported"] else "")
        + (f" · {total['odd']} ignoré(s) (structure inhabituelle)" if total["odd"] else "")
        + (f" · {total['errors']} erreur(s)" if total["errors"] else "")
        + (f" · {total['needs_mutagen']} fichier(s) déjà tagué(s) en attente du module mutagen "
           f"(python -m pip install -r requirements.txt, puis relance l'app)" if total["needs_mutagen"] else ""))
    return total


def api_build_aiff(_body=None) -> dict:
    """Bouton « Créer / mettre à jour le dossier AIFF ». Les copies se font hors du verrou (mirror_library) :
    l'interface reste utilisable pendant le premier passage, qui peut prendre des minutes."""
    require_idle()
    cfg = load_config()
    total = mirror_library(cfg)
    export_soon()
    log(f"Dossier AIFF ({aiff_folder(cfg)}) : {total['converted']} WAV converti(s) en AIFF, {total['copied']} autre(s) "
        f"fichier(s) copié(s)" + (f", {total['linked']} FLAC… relié(s) sans copie (lien dur)" if total["linked"] else "")
        + f", {total['uptodate']} déjà à jour" + (f", {total['errors']} erreur(s)" if total["errors"] else ""))
    return {**total, "dir": str(aiff_folder(cfg))}
