"""Fichiers audio : format et qualité (WAV, AIFF, MP3…), décodage (soundfile, puis ffmpeg), forme d'onde, et
conversion WAV → AIFF sans perte."""
from __future__ import annotations

import hashlib
import os
import shutil
import struct
import subprocess
import sys
import threading
import zipfile
from array import array
from collections import OrderedDict
from contextlib import contextmanager
from functools import lru_cache
from pathlib import Path

from .core import LOSSY, norm_path


@contextmanager
def open_audio(path, member: str | None = None):
    """Ouvre un fichier audio, ou un fichier à l'intérieur d'un zip (member)."""
    if member is None:
        with open(path, "rb") as f:
            yield f
    else:
        with zipfile.ZipFile(path) as z, z.open(member) as f:
            yield f


def wav_info(path: Path, member: str | None = None) -> dict | None:
    with open_audio(path, member) as f:
        riff = f.read(12)
        if len(riff) < 12 or riff[:4] not in (b"RIFF", b"RF64") or riff[8:12] != b"WAVE":
            return None
        fmt, data_size = None, None
        while True:
            h = f.read(8)
            if len(h) < 8:
                break
            cid, size = h[:4], struct.unpack("<I", h[4:])[0]
            if cid == b"fmt ":
                d = f.read(size)
                afmt, ch, sr, brate, _align, bits = struct.unpack("<HHIIHH", d[:16])
                fmt = {"channels": ch, "sample_rate": sr, "bits": bits, "byte_rate": brate, "float": afmt == 3}
                if size & 1:
                    f.seek(1, 1)
            elif cid == b"data":
                data_size = size
                break
            else:
                f.seek(size + (size & 1), 1)
    if not fmt:
        return None
    out = {"sample_rate": fmt["sample_rate"], "bits": fmt["bits"], "channels": fmt["channels"],
           "kbps": round(fmt["byte_rate"] * 8 / 1000)}
    if data_size and data_size != 0xFFFFFFFF and fmt["byte_rate"]:
        out["duration"] = round(data_size / fmt["byte_rate"], 1)
    return out


def _ext80(rate: float) -> bytes:
    """Fréquence d'échantillonnage au format flottant 80 bits de l'AIFF."""
    import math
    if rate <= 0:
        return b"\x00" * 10
    mant, exp = math.frexp(rate)  # rate = mant × 2^exp, 0.5 ≤ mant < 1
    return struct.pack(">HQ", exp + 16382, int(mant * (1 << 64)))


def _from_ext80(b: bytes) -> float:
    exp, mant = struct.unpack(">HQ", b[:10])
    if exp & 0x7FFF == 0 and mant == 0:
        return 0.0
    return (-1 if exp & 0x8000 else 1) * mant * 2.0 ** ((exp & 0x7FFF) - 16383 - 63)


def pcm_layout(path: Path) -> dict | None:
    """Où est le son dans un WAV ou un AIFF : canaux, fréquence, bits, ordre des octets, position et taille des données.
    None si ce n'est pas du PCM lisible (MP3, AIFF-C compressé…)."""
    with open(path, "rb") as f:
        head = f.read(12)
        if head[:4] == b"RIFF" and head[8:12] == b"WAVE":
            kind, en = "wav", "<"
        elif head[:4] == b"FORM" and head[8:12] in (b"AIFF", b"AIFC"):
            kind, en = "aiff", ">"
        else:
            return None
        out = {"kind": kind, "endian": en, "float": False, "id3": None}
        total = path.stat().st_size
        pos = 12
        while pos + 8 <= total:
            f.seek(pos)
            h = f.read(8)
            cid, size = h[:4], struct.unpack(en + "I", h[4:])[0]
            if kind == "wav" and cid == b"fmt ":
                d = f.read(size)
                afmt, ch, sr, _br, align, bits = struct.unpack("<HHIIHH", d[:16])
                if afmt == 0xFFFE and len(d) >= 26:  # WAVE_FORMAT_EXTENSIBLE : vrai format dans le SubFormat
                    afmt = struct.unpack("<H", d[24:26])[0]
                if afmt not in (1, 3):
                    return None
                out.update(channels=ch, rate=sr, bits=bits, align=align, float=afmt == 3)
            elif kind == "aiff" and cid == b"COMM":
                d = f.read(size)
                ch, frames, bits = struct.unpack(">hIh", d[:8])
                comp = d[18:22] if head[8:12] == b"AIFC" and len(d) >= 22 else b"NONE"
                if comp == b"sowt":  # AIFF-C « petit-boutiste »
                    out["endian"] = "<"
                elif comp in (b"fl32", b"FL32"):
                    out["float"] = True
                elif comp not in (b"NONE", b"none"):
                    return None
                out.update(channels=ch, rate=_from_ext80(d[8:18]), bits=bits, align=ch * ((bits + 7) // 8), frames=frames)
            elif cid == b"data" and kind == "wav":
                out.update(data_off=pos + 8, data_size=size)
            elif cid == b"SSND" and kind == "aiff":
                skip = struct.unpack(">I", f.read(4))[0]
                out.update(data_off=pos + 16 + skip, data_size=size - 8 - skip)
            elif cid.strip().upper() in (b"ID3", b"ID32"):
                out["id3"] = (pos + 8, size)
            pos += 8 + size + (size & 1)
    if "align" not in out or "data_off" not in out or not out["align"]:
        return None
    if kind == "aiff":
        out["data_size"] = min(out["data_size"], out["frames"] * out["align"])
    out["data_size"] = min(out["data_size"], max(0, total - out["data_off"]))
    return out


def aiff_info(path: Path) -> dict | None:
    L = pcm_layout(path)
    if not L or L["kind"] != "aiff":
        return None
    byte_rate = L["rate"] * L["align"]
    return {"sample_rate": round(L["rate"]), "bits": L["bits"], "channels": L["channels"],
            "kbps": round(byte_rate * 8 / 1000), "duration": round(L["data_size"] / byte_rate, 1) if byte_rate else None}


# ── décodage : soundfile (libsndfile) d'abord, puis ffmpeg pour ce qu'il ne lit pas (m4a, aac, opus) ──────────

UNKNOWN_FRAMES = 2 ** 32  # ≈ 27 h à 44,1 kHz : au-delà, l'en-tête ne donne pas la longueur


@lru_cache(maxsize=1)
def ffmpeg_exe() -> str | None:
    """ffmpeg pour décoder m4a/aac/opus (libsndfile ne le fait pas), sinon None. Cherché dans le PATH, à côté du
    programme, puis dans imageio-ffmpeg (paquet facultatif qui embarque un binaire)."""
    exe = shutil.which("ffmpeg")
    if exe:
        return exe
    name = "ffmpeg.exe" if os.name == "nt" else "ffmpeg"
    here = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent.parent))
    for p in (Path(sys.executable).with_name(name), here / name, Path(__file__).resolve().parent.parent / name):
        if p.is_file():
            return str(p)
    try:
        import imageio_ffmpeg
        return imageio_ffmpeg.get_ffmpeg_exe()
    except Exception:
        return None


def sf_blocks(f, dtype: str = "float32"):
    """Le son d'un fichier ouvert avec soundfile, bloc par bloc (tableaux trames × canaux), jusqu'à la fin. Lu avec
    l'appel de libsndfile lui-même : marche aussi quand l'en-tête ne donne pas la longueur (un FLAC encodé à la volée
    par ffmpeg a total_samples = 0, libsndfile le présente avec 2^63-1 trames ; sf.read essaie d'allouer tout ça, et
    SoundFile.read se repositionne après chaque bloc, ce qui échoue sur ces fichiers)."""
    import numpy as np
    import soundfile as sf
    read, ctype = {"float32": (sf._snd.sf_readf_float, "float*"), "int16": (sf._snd.sf_readf_short, "short*")}[dtype]
    size = 1 << 16
    while True:
        buf = np.empty((size, f.channels), dtype=dtype)
        got = read(f._file, sf._ffi.cast(ctype, buf.ctypes.data), size)
        if got <= 0:
            return
        yield buf[:got]


def sf_stream(path, dtype: str = "float32"):
    """Lit tout un fichier, y compris quand l'en-tête ne donne pas la longueur (voir sf_blocks).
    Renvoie (tableau 2D trames × canaux, fréquence)."""
    import numpy as np
    import soundfile as sf
    with sf.SoundFile(str(path)) as f:
        parts, sr = list(sf_blocks(f, dtype)), f.samplerate
    if not parts:
        raise ValueError("nombre d'échantillons inconnu dans l'en-tête, et aucun son lisible")
    return np.concatenate(parts), int(sr)


def _sf_file_blocks(path: Path):
    import soundfile as sf
    with sf.SoundFile(str(path)) as f:
        yield from sf_blocks(f)


def _ffmpeg_blocks(path: Path):
    """Le son décodé par ffmpeg, en stéréo, bloc par bloc (trames × 2, entre -1 et 1), sans tout garder en mémoire."""
    import numpy as np
    exe = ffmpeg_exe()
    if not exe:
        raise ValueError("ffmpeg absent")
    cmd = [str(exe), "-v", "error", "-nostdin", "-i", str(path), "-map", "0:a:0", "-ac", "2",
           "-f", "s16le", "-acodec", "pcm_s16le", "-"]
    kw = {"creationflags": subprocess.CREATE_NO_WINDOW} if os.name == "nt" else {}
    pr = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, **kw)
    done, tail = False, b""
    try:
        while True:
            chunk = pr.stdout.read(1 << 18)
            if not chunk:
                break
            chunk = tail + chunk
            k = len(chunk) // 4 * 4  # trames entières : 2 canaux × 16 bits
            tail = chunk[k:]
            if k:
                yield np.frombuffer(chunk[:k], dtype="<i2").reshape(-1, 2).astype(np.float32) / 32768.0
        done = True
    finally:
        if not done:  # lecture abandonnée : on n'attend pas la fin du décodage
            pr.kill()
        pr.stdout.close()
        pr.wait()
    if pr.returncode != 0:
        raise ValueError("décodage ffmpeg impossible")


# ── forme d'onde du lecteur (et de la vue d'ensemble de l'éditeur de grille) ─────────────────────────────────────

_WAVE_SLICES = 16384  # tranches gardées pendant le décodage : entre 1 et 2 fois ce nombre


def _wave_of(blocks, n: int) -> list | None:
    """n couples (crête, RMS) entre 0 et 1, tous canaux confondus, d'un son lu bloc par bloc (tableaux trames ×
    canaux, entre -1 et 1). Une seule passe, sans garder le son, quel que soit le découpage des blocs : la longueur
    peut n'être connue qu'à la fin (FLAC sans durée dans l'en-tête, ffmpeg). Le son est découpé en tranches de `hop`
    trames (crête, somme des carrés, nombre d'échantillons) ; quand il y en a trop, elles sont regroupées deux par
    deux et `hop` double : la mémoire reste bornée, même pour un mix de deux heures. Un échantillon aberrant (NaN
    dans un WAV flottant) compte comme du silence. None si le son est vide."""
    import numpy as np
    hop, rest = 16, None
    peaks, sumsq, counts = np.zeros(0, np.float32), np.zeros(0, np.float64), np.zeros(0, np.int64)

    def add_slices(h):  # une ligne de h = une tranche
        nonlocal peaks, sumsq, counts
        peaks = np.concatenate([peaks, h.max(axis=1)])
        sumsq = np.concatenate([sumsq, np.square(h, dtype=np.float64).sum(axis=1)])
        counts = np.concatenate([counts, np.full(len(h), h.shape[1], np.int64)])

    for b in blocks:
        b = np.nan_to_num(np.abs(b), nan=0.0, posinf=1.0)
        if rest is not None and len(rest):
            b = np.concatenate([rest, b])
        m = len(b) // hop * hop
        if m:
            add_slices(b[:m].reshape(m // hop, -1))
        rest = b[m:]
        if len(peaks) > 2 * _WAVE_SLICES:  # regroupées deux par deux (une tranche impaire reste seule à la fin)
            k = len(peaks) // 2 * 2
            peaks = np.concatenate([peaks[:k].reshape(-1, 2).max(axis=1), peaks[k:]])
            sumsq = np.concatenate([sumsq[:k].reshape(-1, 2).sum(axis=1), sumsq[k:]])
            counts = np.concatenate([counts[:k].reshape(-1, 2).sum(axis=1), counts[k:]])
            hop *= 2
    if rest is not None and len(rest):
        add_slices(rest.reshape(1, -1))
    if not len(peaks):
        return None
    # chaque barre regroupe les tranches de sa part du son (moins de tranches que de barres : elles se répètent)
    starts = np.minimum(np.arange(n) * len(peaks) // n, len(peaks) - 1)
    peak = np.maximum.reduceat(peaks, starts)
    rms = np.sqrt(np.add.reduceat(sumsq, starts) / np.add.reduceat(counts, starts))
    return [[round(min(float(p), 1.0), 3), round(min(float(r), 1.0), 3)] for p, r in zip(peak, rms)]


def _decoded_wave(path: Path, n: int) -> list | None:
    """Même chemin que l'extrait de l'éditeur de grille : soundfile d'abord, puis ffmpeg pour ce qu'il ne lit pas."""
    for blocks in (_sf_file_blocks, _ffmpeg_blocks):
        try:
            out = _wave_of(blocks(path), n)
        except Exception:
            continue
        if out:
            return out
    return None


def _wave_millis(path: Path, n: int) -> array | None:
    """L'onde d'un fichier, à plat et en millièmes (crête, RMS, crête, RMS…) : 3 Ko au lieu de 100 en listes Python.
    None si le fichier est illisible."""
    try:
        out = _decoded_wave(path, n) or _pcm_wave(path, n)
        return array("H", (round(v * 1000) for pair in out for v in pair)) if out else None
    except Exception:  # illisible, ou valeur aberrante (NaN dans un WAV flottant lu sans numpy) : pas d'onde
        return None


_WAVE_CACHE: OrderedDict = OrderedDict()  # (chemin, date de modification, taille, n) -> _wave_millis
_WAVE_CACHE_MAX = 1000                    # ≈ 3 Ko par fichier
_WAVE_CACHE_LOCK = threading.Lock()


def waveform(path, n: int = 800) -> list | None:
    """Forme d'onde d'aperçu (style CDJ) de tout fichier audio que l'app sait décoder (WAV, AIFF, FLAC, MP3, OGG ;
    m4a, aac, opus avec ffmpeg) : n couples (crête, RMS) entre 0 et 1, None si le fichier est illisible. Sans numpy
    ni soundfile, seuls les WAV et AIFF ont une onde (lue directement). Calculée une fois par fichier, puis gardée en
    mémoire tant que le fichier ne change pas (date de modification, taille) : un fichier remplacé est recalculé."""
    path = Path(path)
    try:
        st = path.stat()
    except OSError:
        return None
    key = (norm_path(path), st.st_mtime_ns, st.st_size, n)
    with _WAVE_CACHE_LOCK:
        millis = _WAVE_CACHE.get(key)
        if millis is not None:
            _WAVE_CACHE.move_to_end(key)
    if millis is None:
        millis = _wave_millis(path, n)
        if millis is None:
            return None
        with _WAVE_CACHE_LOCK:
            _WAVE_CACHE[key] = millis
            while len(_WAVE_CACHE) > _WAVE_CACHE_MAX:
                _WAVE_CACHE.popitem(last=False)
    return [[millis[i] / 1000, millis[i + 1] / 1000] for i in range(0, len(millis), 2)]


def _pcm_wave(path: Path, n: int) -> list | None:
    """Repli sans numpy ni soundfile, pour un WAV ou un AIFF PCM : lit seulement de petites fenêtres réparties dans
    le fichier (rapide même sur 100 Mo). None pour tout autre fichier."""
    L = pcm_layout(path)
    if not L:
        return None
    ch, align, bits, data_off, en = L["channels"], L["align"], L["bits"], L["data_off"], L["endian"]
    frames = L["data_size"] // align
    if frames <= 0 or bits not in (16, 24, 32):
        return None
    with open(path, "rb") as f:
        step = frames / n
        win = max(1, min(2048, int(step)))
        out = []
        for i in range(n):
            f.seek(data_off + int(i * step) * align)
            buf = f.read(win * align)
            if bits == 24:
                order = "little" if en == "<" else "big"
                vals = [int.from_bytes(buf[j:j + 3], order, signed=True) for j in range(0, len(buf) - 2, align)]
                full = 8388608
            else:
                a = array("f" if L["float"] else ("h" if bits == 16 else "i"))
                a.frombytes(buf[:len(buf) // a.itemsize * a.itemsize])
                if en == ">":
                    a.byteswap()
                vals = a[::ch]
                full = 1.0 if L["float"] else (32768 if bits == 16 else 2147483648)
            if not vals:
                out.append([0, 0])
                continue
            pk = max(abs(max(vals)), abs(min(vals))) / full
            rms = (sum(v * v for v in vals) / len(vals)) ** 0.5 / full
            out.append([round(min(pk, 1.0), 3), round(min(rms, 1.0), 3)])
    return out


_MP3_BR = [0, 32, 40, 48, 56, 64, 80, 96, 112, 128, 160, 192, 224, 256, 320]
_MP3_SR = [44100, 48000, 32000]


def mp3_info(path: Path, total: int, member: str | None = None) -> dict | None:
    with open_audio(path, member) as f:
        head = f.read(10)
        off = 0
        if head[:3] == b"ID3":
            off = 10 + ((head[6] & 0x7F) << 21 | (head[7] & 0x7F) << 14 | (head[8] & 0x7F) << 7 | (head[9] & 0x7F))
        f.seek(off)
        buf = f.read(65536)
    if buf[4:8] == b"styp":  # segments AAC du stream SoundCloud collés dans un .mp3 = rip
        return {"real_format": "aac", "rip": True}
    if buf[4:8] == b"ftyp":  # AAC/M4A renommé en .mp3
        return {"real_format": "aac"}
    for i in range(len(buf) - 48):
        if buf[i] != 0xFF or (buf[i + 1] & 0xE0) != 0xE0:
            continue
        b1, b2 = buf[i + 1], buf[i + 2]
        version, layer, bri, sri = (b1 >> 3) & 3, (b1 >> 1) & 3, b2 >> 4, (b2 >> 2) & 3
        if version != 3 or layer != 1 or bri in (0, 15) or sri == 3:
            continue  # MPEG-1 Layer III uniquement
        kbps, sr = _MP3_BR[bri], _MP3_SR[sri]
        xoff = i + 4 + (17 if (buf[i + 3] >> 6) == 3 else 32)
        tag = buf[xoff:xoff + 4]
        if tag in (b"Xing", b"Info") and len(buf) >= xoff + 12:
            flags = struct.unpack(">I", buf[xoff + 4:xoff + 8])[0]
            if flags & 1:
                frames = struct.unpack(">I", buf[xoff + 8:xoff + 12])[0]
                dur = frames * 1152 / sr
                if dur > 0:
                    return {"kbps": round((total - off) * 8 / dur / 1000) if tag == b"Xing" else kbps,
                            "sample_rate": sr, "duration": round(dur, 1), "vbr": tag == b"Xing"}
        return {"kbps": kbps, "sample_rate": sr, "duration": round((total - off) * 8 / (kbps * 1000), 1)}
    return None


def duration_of(path) -> float | None:
    """Durée (s) de n'importe quel format lu par mutagen (FLAC et m4a compris, que probe_audio ne mesure pas) ;
    None si inconnue (FLAC encodé à la volée sans durée dans l'en-tête…)."""
    try:
        import mutagen
        f = mutagen.File(str(path))
        d = float(f.info.length) if f is not None and f.info else 0.0
        return d if d > 0 else None
    except Exception:
        return None


def probe_audio(path: Path, sc_duration: float | None = None, lq_kbps: int = 250,
                member: str | None = None, size: int | None = None) -> dict:
    info: dict = {"ext": Path(member or path).suffix.lower().lstrip(".")}
    try:
        info["size"] = size if size is not None else path.stat().st_size
    except OSError:
        return info
    try:
        if info["ext"] == "wav":
            info.update(wav_info(path, member) or {})
        elif info["ext"] == "mp3":
            info.update(mp3_info(path, info["size"], member) or {})
        elif info["ext"] in ("aif", "aiff") and member is None:
            info.update(aiff_info(path) or {})
    except Exception:  # fichier exotique : on garde au moins taille/extension
        pass
    if "kbps" not in info and sc_duration and info["ext"] in LOSSY:
        info["kbps"] = round(info["size"] * 8 / sc_duration / 1000)
        info["kbps_estimated"] = True
    info["lossless"] = info["ext"] in ("wav", "aif", "aiff", "flac")
    info["lq"] = bool(info.get("rip")) or (info["ext"] in LOSSY and bool(info.get("kbps")) and info["kbps"] < lq_kbps)
    return info


# rekordbox (et les CDJ) n'affichent pas les pochettes intégrées aux WAV : le WAV n'a pas de place prévue pour les
# métadonnées, rekordbox les garde dans sa propre base. L'AIFF contient le MÊME son non compressé (mêmes échantillons,
# octets dans l'autre ordre) et porte un vrai tag ID3 : titre, artiste, cover. Chaque conversion est vérifiée
# octet par octet avant de remplacer quoi que ce soit.

def swap_pcm(buf: bytes, bits: int) -> bytes:
    """Change l'ordre des octets de chaque échantillon (petit-boutiste ↔ gros-boutiste)."""
    if bits == 16:
        a = array("h")
        a.frombytes(buf)
        a.byteswap()
        return a.tobytes()
    out = bytearray(len(buf))  # 24 bits : on inverse les 3 octets de chaque échantillon
    out[0::3], out[1::3], out[2::3] = buf[2::3], buf[1::3], buf[0::3]
    return bytes(out)


def can_aiff(path: Path) -> bool:
    """WAV PCM 16 ou 24 bits (ce que lisent les CDJ) : convertible sans perte. Les WAV flottants restent en WAV."""
    try:
        L = pcm_layout(path)
    except OSError:
        return False
    return bool(L and L["kind"] == "wav" and not L["float"] and L["bits"] in (16, 24) and L["data_size"] > 0
                and L["align"] == L["channels"] * L["bits"] // 8)


def wav_to_aiff(src: Path, dest: Path) -> None:
    """Écrit `dest` (AIFF) avec exactement les échantillons de `src` (WAV) et son tag ID3 s'il en a un (cues Serato…).
    Vérifie le résultat avant de le mettre en place ; `src` n'est pas touché."""
    L = pcm_layout(src)
    if not can_aiff(src):
        raise ValueError("WAV non convertible (format particulier)")
    ch, bits, align = L["channels"], L["bits"], L["align"]
    frames = L["data_size"] // align
    data_len = frames * align
    with open(src, "rb") as f:
        id3 = b""
        if L["id3"]:
            f.seek(L["id3"][0])
            id3 = f.read(L["id3"][1])
    if shutil.disk_usage(dest.parent).free < data_len + 50_000_000:
        raise OSError("plus assez de place sur le disque")
    ssnd = 8 + data_len
    size = 4 + (8 + 18) + (8 + ssnd + (ssnd & 1)) + ((8 + len(id3) + (len(id3) & 1)) if id3 else 0)
    tmp = dest.with_name(f".{dest.name}.wavhunt.tmp")
    h_src, h_out = hashlib.sha1(), hashlib.sha1()
    try:
        with open(src, "rb") as fi, open(tmp, "wb") as fo:
            fo.write(b"FORM" + struct.pack(">I", size) + b"AIFF")
            fo.write(b"COMM" + struct.pack(">I", 18) + struct.pack(">hIh", ch, frames, bits) + _ext80(L["rate"]))
            fo.write(b"SSND" + struct.pack(">I", ssnd) + b"\x00" * 8)
            fi.seek(L["data_off"])
            remaining, step = data_len, align * 65536
            while remaining:
                buf = fi.read(min(step, remaining))
                if not buf or len(buf) % align:
                    raise OSError("WAV tronqué")
                h_src.update(buf)
                sw = swap_pcm(buf, bits)
                h_out.update(sw)
                fo.write(sw)
                remaining -= len(buf)
            if ssnd & 1:
                fo.write(b"\x00")
            if id3:
                fo.write(b"ID3 " + struct.pack(">I", len(id3)) + id3 + (b"\x00" if len(id3) & 1 else b""))
        # vérification : structure relue, et chaque échantillon remis dans l'ordre WAV = l'original
        M = pcm_layout(tmp)
        if not M or (M["channels"], M["bits"], round(M["rate"]), M["data_size"]) != (ch, bits, round(L["rate"]), data_len):
            raise OSError("vérification de la structure ratée")
        h_back, h_raw = hashlib.sha1(), hashlib.sha1()
        with open(tmp, "rb") as fv:
            fv.seek(M["data_off"])
            remaining = data_len
            while remaining:
                buf = fv.read(min(align * 65536, remaining))
                h_raw.update(buf)
                h_back.update(swap_pcm(buf, bits))
                remaining -= len(buf)
        if h_raw.digest() != h_out.digest() or h_back.digest() != h_src.digest():
            raise OSError("vérification du son ratée")
        os.replace(tmp, dest)
    finally:
        tmp.unlink(missing_ok=True)
