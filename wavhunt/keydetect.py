"""Tonalité d'un fichier audio, avec le modèle d'OpenKeyScan (réseau de neurones entraîné sur de la musique électronique).

Le modèle vient de https://github.com/rekordcloud/openkeyscan-analyzer (licence MIT, voir models/OPENKEYSCAN-LICENSE.txt),
converti en ONNX par tools/keymodel/export_onnx.py : pas besoin de PyTorch, seulement numpy et onnxruntime.

Le modèle attend le spectre que calcule OpenKeyScan avec librosa (transformée à Q constant : 105 bandes de 65 Hz à
~1,3 kHz, 2 par demi-ton, 5 trames par seconde, log(1 + |x|)). On le recalcule ici en numpy, sans librosa ni numba :
mêmes filtres (fenêtre de Hann, normalisés L1), mais tout à la fréquence d'échantillonnage du fichier au lieu de
rééchantillonner octave par octave. tools/keymodel/parity.py vérifie qu'on retrouve les tonalités d'OpenKeyScan.

numpy, onnxruntime et soundfile sont importés à la demande : sans eux, available() renvoie False et le reste de
Wavhunt fonctionne normalement. Les fichiers que libsndfile ne lit pas (m4a, aac, opus, ou un FLAC dont l'en-tête
n'indique pas la durée) passent par ffmpeg s'il est installé (ou par le paquet imageio-ffmpeg) ; sinon ils restent
simplement non analysés.
"""
from __future__ import annotations

import os
import shutil
import subprocess
import sys
import threading
from functools import lru_cache
from pathlib import Path

FMIN, N_BINS, BPO = 65.0, 105, 24     # paramètres de la CQT d'OpenKeyScan
FPS = 5                               # hop de 8820 échantillons à 44,1 kHz = 0,2 s
REF_SR = 44100                        # OpenKeyScan rééchantillonne tout à 44,1 kHz
# Ordre des classes du modèle : 0-11 = 1A-12A (mineures), 12-23 = 1B-12B (majeures)
CAMELOT = [f"{i % 12 + 1}{'A' if i < 12 else 'B'}" for i in range(24)]
_MINOR = ["Abm", "Ebm", "Bbm", "Fm", "Cm", "Gm", "Dm", "Am", "Em", "Bm", "F#m", "C#m"]   # 1A..12A
_MAJOR = ["B", "F#", "Db", "Ab", "Eb", "Bb", "F", "C", "G", "D", "A", "E"]                # 1B..12B
KEY_NAMES = _MINOR + _MAJOR
NATIVE_EXTS = {".wav", ".aif", ".aiff", ".flac", ".mp3", ".ogg"}   # lus par soundfile/libsndfile
FFMPEG_EXTS = {".m4a", ".aac", ".mp4", ".opus"}                    # lus par ffmpeg s'il est installé
EXTS = NATIVE_EXTS | FFMPEG_EXTS

_LOCK = threading.Lock()


def _model_path() -> Path:
    base = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent.parent))
    for p in (base / "wavhunt" / "models" / "openkeyscan.onnx", Path(__file__).resolve().parent / "models" / "openkeyscan.onnx"):
        if p.exists():
            return p
    return Path(__file__).resolve().parent / "models" / "openkeyscan.onnx"


def available() -> str | None:
    """None si la détection peut tourner, sinon la raison (module ou modèle manquant)."""
    for mod in ("numpy", "onnxruntime", "soundfile"):
        try:
            __import__(mod)
        except ImportError:
            return f"module Python « {mod} » manquant"
    if not _model_path().exists():
        return "modèle de tonalité absent (wavhunt/models/openkeyscan.onnx)"
    return None


@lru_cache(maxsize=1)
def _session():
    import onnxruntime as ort
    opts = ort.SessionOptions()
    opts.intra_op_num_threads = 2          # l'analyse tourne en tâche de fond : on laisse de la place à l'interface
    opts.log_severity_level = 3
    return ort.InferenceSession(str(_model_path()), opts, providers=["CPUExecutionProvider"])


@lru_cache(maxsize=4)
def _kernel(sr: int):
    """Filtres de la CQT dans le domaine fréquentiel, pour un fichier à `sr` Hz : (n_fft, lo, hi, K[hi-lo, N_BINS])."""
    import numpy as np
    freqs = FMIN * 2.0 ** (np.arange(N_BINS) / BPO)
    r = 2.0 ** (1.0 / BPO)
    alpha = (r * r - 1) / (r * r + 1)                 # largeur de bande relative (librosa >= 0.10)
    lengths = (1.0 / alpha) * sr / freqs              # longueur de chaque filtre, en échantillons
    n_fft = int(2 ** np.ceil(np.log2(lengths.max())))
    basis = np.zeros((N_BINS, n_fft), dtype=np.complex128)
    for k, (ilen, f) in enumerate(zip(lengths, freqs)):
        n = np.arange(-ilen // 2, ilen // 2, dtype=float)
        sig = np.exp(1j * 2 * np.pi * f / sr * n)
        n_min = int(np.floor(ilen))
        win = 0.5 - 0.5 * np.cos(2 * np.pi * np.arange(n_min) / n_min)    # Hann périodique (scipy get_window)
        win = np.pad(win, (0, len(sig) - n_min))
        sig = sig * win
        sig /= np.abs(sig).sum()                                            # normalisation L1
        start = (n_fft - len(sig)) // 2
        basis[k, start:start + len(sig)] = sig
    basis *= (lengths * REF_SR / sr)[:, None] / n_fft  # longueurs à 44,1 kHz : même échelle qu'OpenKeyScan
    fb = np.fft.fft(basis, axis=1)[:, : n_fft // 2 + 1]
    # Ne garder que la bande utile (comme librosa, on ignore le 1 % de l'énergie la plus faible de chaque filtre)
    mags = np.abs(fb)
    keep = np.zeros(mags.shape, dtype=bool)
    for k in range(N_BINS):
        srt = np.sort(mags[k])
        cut = srt[np.argmin(np.cumsum(srt / mags[k].sum()) < 0.01)]
        keep[k] = mags[k] >= cut
    fb[~keep] = 0
    cols = np.flatnonzero(keep.any(axis=0))
    lo, hi = int(cols.min()), int(cols.max()) + 1
    scale = 1.0 / np.sqrt(lengths * REF_SR / sr)      # librosa : V /= sqrt(longueurs) (calculées à 44,1 kHz)
    return n_fft, lo, hi, (fb[:, lo:hi] * scale[:, None]).T.astype(np.complex64)


def cqt(y, sr: int):
    """Spectre log-magnitude (N_BINS, trames) attendu par le modèle, pour un signal mono float32."""
    import numpy as np
    n_fft, lo, hi, K = _kernel(sr)
    hop = sr / FPS
    n_frames = 1 + int(len(y) // hop)
    pad = n_fft // 2
    yp = np.zeros(len(y) + 2 * pad + n_fft, dtype=np.float32)   # trames centrées, bords à zéro (pad_mode constant)
    yp[pad:pad + len(y)] = y
    out = np.empty((n_frames, N_BINS), dtype=np.complex64)
    step = 64
    for a in range(0, n_frames, step):
        idx = (np.arange(a, min(a + step, n_frames)) * hop).round().astype(np.int64)
        frames = yp[idx[:, None] + np.arange(n_fft)[None, :]]
        out[a:a + len(idx)] = np.fft.rfft(frames, axis=1)[:, lo:hi].astype(np.complex64) @ K
    return np.log1p(np.abs(out)).T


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


def can_decode(path) -> bool:
    """Ce fichier peut-il être décodé ici (nativement, ou via ffmpeg pour m4a/aac/opus) ?"""
    ext = Path(path).suffix.lower()
    return ext in NATIVE_EXTS or (ext in FFMPEG_EXTS and ffmpeg_exe() is not None)


def unsupported_reason(path) -> str | None:
    """Pourquoi ce format ne peut pas être analysé ici (None s'il peut l'être)."""
    ext = Path(path).suffix.lower()
    if can_decode(path):
        return None
    if ext in FFMPEG_EXTS:
        return (f"{ext.lstrip('.')} : ffmpeg est nécessaire pour décoder ce format (installe-le, ou convertis "
                f"le fichier en WAV/MP3)")
    return f"format {ext.lstrip('.') or 'inconnu'} non pris en charge pour la tonalité"


UNKNOWN_FRAMES = 2 ** 32  # ≈ 27 h à 44,1 kHz : au-delà, l'en-tête ne donne pas la longueur


def sf_stream(path, dtype: str = "float32"):
    """Lit tout un fichier dont l'en-tête ne donne pas la longueur : un FLAC encodé à la volée (ffmpeg) a
    total_samples = 0, libsndfile le présente avec 2^63-1 trames. sf.read essaie d'allouer tout ça, et SoundFile.read
    se repositionne après chaque bloc, ce qui échoue sur ces fichiers : on lit bloc par bloc avec l'appel de libsndfile
    lui-même, jusqu'à la fin. Renvoie (tableau 2D trames × canaux, fréquence)."""
    import numpy as np
    import soundfile as sf
    read, ctype = {"float32": (sf._snd.sf_readf_float, "float*"), "int16": (sf._snd.sf_readf_short, "short*")}[dtype]
    parts, n = [], 1 << 16
    with sf.SoundFile(str(path)) as f:
        ch, sr = f.channels, f.samplerate
        while True:
            buf = np.empty((n, ch), dtype=dtype)
            got = read(f._file, sf._ffi.cast(ctype, buf.ctypes.data), n)
            if got <= 0:
                break
            parts.append(buf[:got])
    if not parts:
        raise ValueError("nombre d'échantillons inconnu dans l'en-tête, et aucun son lisible")
    return np.concatenate(parts), int(sr)


def _sf_mono(path: Path):
    """Lecture native (soundfile), y compris un FLAC sans longueur dans l'en-tête (sf_stream)."""
    import numpy as np
    import soundfile as sf
    info = sf.info(str(path))
    if info.frames >= UNKNOWN_FRAMES:
        data, sr = sf_stream(path)
    else:
        data, sr = sf.read(str(path), dtype="float32", always_2d=True)
    return np.ascontiguousarray(data.mean(axis=1)), int(sr)


@lru_cache(maxsize=1)
def decoders() -> str:
    """Ce qui sert à décoder ici : un échec d'analyse n'est réessayé que si ça change (ffmpeg installé depuis…).
    Calculé une fois par lancement."""
    try:
        import soundfile as sf
        v = sf.__version__
    except Exception:
        v = "-"
    return f"sf{v}+stream|ffmpeg:{'oui' if ffmpeg_exe() else 'non'}"


def load_mono(path: Path):
    """Signal mono float32 et fréquence d'échantillonnage. soundfile d'abord (WAV, AIFF, FLAC, MP3, OGG), puis
    ffmpeg pour ce qu'il ne sait pas lire (m4a, aac, opus, ou un FLAC sans durée dans l'en-tête),
    rééchantillonné à 44,1 kHz en PCM 16 bits."""
    import numpy as np
    p = Path(path)
    try:
        return _sf_mono(p)
    except Exception:
        if not ffmpeg_exe():
            raise
    cmd = [str(ffmpeg_exe()), "-v", "error", "-nostdin", "-i", str(p), "-map", "0:a:0", "-ac", "1",
           "-ar", str(REF_SR), "-f", "s16le", "-acodec", "pcm_s16le", "-"]
    kw = {"creationflags": subprocess.CREATE_NO_WINDOW} if os.name == "nt" else {}
    r = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, **kw)
    if r.returncode != 0 or not r.stdout:
        lines = r.stderr.decode("utf-8", "replace").strip().splitlines()
        raise ValueError("décodage ffmpeg impossible" + (f" : {lines[-1]}" if lines else ""))
    y = np.frombuffer(r.stdout, dtype="<i2").astype(np.float32) / 32768.0
    return y, REF_SR


def detect(path) -> dict:
    """{'camelot': '8A', 'key': 'Am', 'confidence': 0.83, 'second': '8B'} pour un fichier audio."""
    return detect_array(*load_mono(Path(path)))


def detect_array(y, sr: int) -> dict:
    """Comme detect, pour un signal mono float32 déjà chargé."""
    if len(y) < sr * 5:
        raise ValueError("fichier trop court pour estimer une tonalité")
    return detect_spec(cqt(y, sr)[:, :-2])   # OpenKeyScan retire les 2 dernières trames


# ── passage mélodique ───────────────────────────────────────────────────────────────────────────────────────────
# Sur du hard, le kick saturé (souvent accordé) couvre la mélodie : on peut analyser un passage seulement (un break,
# une intro mélodique). melodic_passages propose les meilleurs : peu de grave (pas de kick ni de basse), du son dans
# le médium, et des notes nettes (énergie concentrée sur quelques notes). L'utilisateur peut ensuite ajuster.
def _frame_features(S):
    """Par trame (5/s) : grave 65-130 Hz, médium > 185 Hz, netteté des notes (pic du chroma / moyenne)."""
    import numpy as np
    E = np.expm1(S)
    low = E[:14].sum(axis=0)
    mid = E[30:].sum(axis=0)
    C = np.zeros((12, E.shape[1]))
    for b in range(30, E.shape[0]):
        C[int(round(b / 2)) % 12] += E[b]
    clarity = C.max(axis=0) / (C.mean(axis=0) + 1e-9)
    return low, mid, clarity


def melodic_passages(y, sr: int, n: int = 3, min_s: float = 8, max_s: float = 30) -> list[dict]:
    """Passages les plus « mélodiques » : [{'start', 'end', 'score', 'kick_free'}] (secondes), du meilleur au moins bon."""
    import numpy as np
    S = cqt(y, sr)
    low, mid, clarity = _frame_features(S)
    T = S.shape[1]
    loud = np.expm1(S).sum(axis=0)
    audible = loud > 0.08 * np.percentile(loud, 80)
    low_r = low / (np.percentile(low, 80) + 1e-9)            # 1 ≈ niveau habituel du kick et de la basse
    mid_n = mid / (np.percentile(mid, 95) + 1e-9)
    clar_n = (clarity - 1) / (np.percentile(clarity, 95) - 1 + 1e-9)
    score = np.clip(1 - low_r / 0.6, 0, 1) * np.clip(mid_n, 0, 1) * np.clip(clar_n, 0, 1) * audible
    k = FPS * 2
    sm = np.convolve(score, np.ones(k) / k, mode="same")      # moyenne glissante sur 2 s
    out, used = [], np.zeros(T, bool)
    win_min, win_max = int(min_s * FPS), int(max_s * FPS)
    for _ in range(n):
        cand = np.where(used, -1, sm)
        c = int(np.argmax(cand))
        if cand[c] <= 0.02:
            break
        thr = max(0.4 * cand[c], 0.02)
        a = b = c
        while a > 0 and not used[a - 1] and sm[a - 1] >= thr and b - a < win_max:
            a -= 1
        while b < T - 1 and not used[b + 1] and sm[b + 1] >= thr and b - a < win_max:
            b += 1
        if b - a < win_min:                                  # trop court : on élargit autour du centre
            mid_f = (a + b) // 2
            a, b = max(0, mid_f - win_min // 2), min(T - 1, mid_f + win_min // 2)
        used[max(0, a - FPS * 4):b + FPS * 4] = True
        out.append({"start": round(a / FPS, 1), "end": round((b + 1) / FPS, 1), "score": round(float(sm[a:b + 1].mean()), 3),
                    "kick_free": bool(np.median(low_r[a:b + 1]) < 0.3)})
    return sorted(out, key=lambda p: (p["kick_free"], p["score"]), reverse=True)  # sans kick d'abord


def passage_key(y, sr: int, start: float, end: float) -> dict:
    """Tonalité d'un passage seul (≥ 5 s). On calcule le spectre avec 2 s de marge de chaque côté, puis on garde
    les trames du passage : pas d'effet de bord au début et à la fin."""
    start, end = max(0.0, float(start)), min(len(y) / sr, float(end))
    if end - start < 5:
        raise ValueError("passage trop court : il faut au moins 5 secondes")
    pad = 2.0
    a, b = max(0, int((start - pad) * sr)), min(len(y), int((end + pad) * sr))
    S = cqt(y[a:b], sr)
    f0 = int(round((start - a / sr) * FPS))
    f1 = f0 + int(round((end - start) * FPS))
    return {**detect_spec(S[:, f0:f1]), "start": round(start, 1), "end": round(end, 1)}


def detect_spec(spec) -> dict:
    """Tonalité à partir du spectre CQT (log), pour un son entier ou un passage."""
    import numpy as np
    x = spec[None, None].astype(np.float32)
    with _LOCK:
        logits = _session().run(None, {"cqt": x})[0][0]
    p = np.exp(logits - logits.max())
    p /= p.sum()
    order = np.argsort(p)[::-1]
    i, j = int(order[0]), int(order[1])
    return {"camelot": CAMELOT[i], "key": KEY_NAMES[i], "confidence": round(float(p[i]), 3),
            "second": CAMELOT[j], "second_confidence": round(float(p[j]), 3)}


def camelot_to_key(c: str | None) -> str | None:
    return KEY_NAMES[CAMELOT.index(c)] if c in CAMELOT else None
