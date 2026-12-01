"""BPM et grille d'un fichier audio, calés sur l'attaque du kick (numpy seulement).

Pourquoi pas l'analyse de rekordbox : sur de la hard techno elle se cale souvent sur le contretemps (la queue
saturée du kick et la basse montent ~100 ms après le temps : la grille et donc le phrasing sont décalés d'un
demi-temps), donne parfois 80 au lieu de 160, et des BPM « presque entiers » (159,97) qui font dériver la grille.

  1. attaques : flux spectral (montée du spectre en log) entre 120 Hz et 4 kHz, trames de 512 échantillons tous
     les 64. Ni le grave (queue du kick, basse) ni l'aigu (charleys sur les contretemps) : le « clic » du kick ;
  2. tempo approximatif : autocorrélation (peigne P, 2P, 4P), 70-230 BPM ; 120 ou 180 : celui qui empile le mieux
     les attaques ; 80 -> 160 s'il y a un kick (dans le grave) à chaque temps du tempo double ;
  3. tempo exact : hauteur du pic quand on replie les attaques sur la période (le kick s'empile, le reste non) ;
     BPM entier (les DAW travaillent en BPM entiers) si la dérive qu'il donnerait sur tout le morceau reste sous
     4 ms, sinon la pente mesurée sur les kicks ;
  4. premier temps : médiane des écarts des kicks à la grille (robuste aux passages où autre chose domine),
     corrigée de ~2 ms (calibré sur des exports FL Studio, dont le premier temps est à 0) ;
  5. temps 1 de la mesure : celui des 4 temps où le son change le plus souvent (entrées et sorties de parties).

Pas de modèle ici, seulement du traitement du signal. Le résultat dit s'il est sûr (« sure ») : sans kick régulier
(tempo qui change, passages sans kick trop longs), on laisse la grille à rekordbox.
"""
from __future__ import annotations

VERSION = 2                     # change quand l'algorithme change : les grilles sont recalculées
N_FFT, HOP = 512, 64
BAND = (120.0, 4000.0)
BIAS_S = -0.002                 # le pic du flux arrive ~2 ms avant l'attaque
MAX_RES_MS = 4.0                # au-delà, les kicks ne tombent pas assez régulièrement : grille « à vérifier »


def onset_flux(y, sr, band=BAND):
    import numpy as np
    pad = N_FFT // 2
    yp = np.pad(y, (pad, pad))
    n = 1 + len(y) // HOP
    win = np.hanning(N_FFT).astype(np.float32)
    f = np.fft.rfftfreq(N_FFT, 1 / sr)
    m = (f >= band[0]) & (f < band[1])
    out = np.zeros(n, np.float32)
    prev = None
    for a in range(0, n, 4096):
        idx = np.arange(a, min(a + 4096, n)) * HOP
        fr = yp[idx[:, None] + np.arange(N_FFT)[None, :]] * win
        S = np.log1p(100 * np.abs(np.fft.rfft(fr, axis=1)[:, m]))
        S0 = np.vstack([(prev if prev is not None else S[0])[None, :], S[:-1]])
        out[a:a + len(idx)] = np.maximum(S - S0, 0).mean(axis=1)
        prev = S[-1]
    return out, sr / HOP


def _tempo_estimate(o, fr) -> float:
    import numpy as np
    x = o - o.mean()
    n = 1 << int(np.ceil(np.log2(2 * len(x))))
    X = np.fft.rfft(x, n)
    ac = np.fft.irfft(X * np.conj(X), n)[: len(x)]
    ac /= ac[0] + 1e-12
    bpms = np.arange(70.0, 230.0, 0.02)
    lag = 60.0 * fr / bpms

    def at(l):
        i = np.floor(l).astype(int)
        f = l - i
        ok = i + 1 < len(ac)
        v = np.zeros_like(l)
        v[ok] = ac[i[ok]] * (1 - f[ok]) + ac[i[ok] + 1] * f[ok]
        return v
    return float(bpms[np.argmax(at(lag) + 0.5 * at(2 * lag) + 0.25 * at(4 * lag))])


def _fold(o, fr, period, bins):
    import numpy as np
    pos = ((np.arange(len(o)) / fr) % period) / period
    return np.bincount((pos * bins).astype(int).clip(0, bins - 1), weights=o, minlength=bins)


def _fold_phase(o, fr, period, bins=200) -> float:
    import numpy as np
    h = _fold(o, fr, period, bins)
    h = np.convolve(np.r_[h[-2:], h, h[:2]], np.ones(5) / 5, mode="same")[2:-2]
    return (np.argmax(h) + 0.5) / bins * period


def _fold_peak(o, fr, period, ms=2.0) -> float:
    bins = max(8, int(period * 1000 / ms))
    return float(_fold(o, fr, period, bins).max() / (len(o) / bins))


def _peaks_near(o, fr, period, phase, n, frac):
    """Pour chaque temps prévu : position (s, interpolée) et force du plus grand pic de flux dans ±frac période."""
    import numpy as np
    win = max(2, int(period * fr * frac))
    ks, ts, ss = [], [], []
    for k in range(n):
        c = int(round((phase + k * period) * fr))
        a, b = max(1, c - win), min(len(o) - 1, c + win)
        if b - a < 3:
            continue
        j = a + int(np.argmax(o[a:b]))
        y0, y1, y2 = float(o[j - 1]), float(o[j]), float(o[min(j + 1, len(o) - 1)])
        den = y0 - 2 * y1 + y2
        ks.append(k)
        ts.append((j + (0.5 * (y0 - y2) / den if den < 0 else 0.0)) / fr)
        ss.append(y1)
    return np.array(ks), np.array(ts), np.array(ss)


def _half_ratio(o, fr, bpm, duration) -> float:
    """Au tempo `bpm` : force des attaques sur les temps impairs / pairs (≈ 1 : un kick à chaque temps)."""
    import numpy as np
    P = 60 / bpm
    ph = _fold_phase(o, fr, 2 * P)
    ks, ts, ss = _peaks_near(o, fr, P, ph, int((duration - ph) / P), 0.05)
    even, odd = ss[ks % 2 == 0], ss[ks % 2 == 1]
    base = float(np.median(o))
    return float((np.median(odd) - base) / (np.median(even) - base + 1e-9)) if len(odd) and len(even) else 0.0


def _bar_phase(y, sr, period, first, n) -> int:
    """Indice (0-3) du temps 1 de la mesure parmi les 4 premiers temps de la grille."""
    import numpy as np
    if n < 64:
        return 0
    hop = int(period * sr)
    E = np.zeros((n, 3))
    edges = (20, 150, 2000, 8000)
    for i in range(n):
        a = int((first + i * period) * sr)
        seg = y[a:a + hop]
        if len(seg) < 256:
            continue
        S = np.abs(np.fft.rfft(seg * np.hanning(len(seg)))) ** 2
        f = np.fft.rfftfreq(len(seg), 1 / sr)
        for b in range(3):
            E[i, b] = np.log(S[(f >= edges[b]) & (f < edges[b + 1])].sum() + 1e-9)
    nov = np.r_[0, np.abs(np.diff(E, axis=0)).sum(axis=1)]
    return int(np.argmax([nov[q::4].mean() for q in range(4)]))


def analyse(y, sr: int) -> dict:
    """{'bpm': 160.0, 'inizio': 0.002, 'battito': 1, 'res_ms': 0.5, 'kicks': 300, 'sure': True}
    inizio : position (s) du premier temps de la grille ; battito : son numéro dans la mesure (1-4)."""
    import numpy as np
    duration = len(y) / sr
    if duration < 20:
        raise ValueError("fichier trop court pour une grille")
    o, fr = onset_flux(y, sr)
    b0 = _tempo_estimate(o, fr)

    o_low, fr_low = onset_flux(y, sr, (30.0, 150.0))   # le grave : le corps du kick

    def local_best(b):  # (BPM, empilement des attaques médium x grave) au mieux à ±0,6 BPM de b
        grid = np.arange(b - 0.6, b + 0.6, 0.02)
        sc = [_fold_peak(o, fr, 60 / x) * _fold_peak(o_low, fr_low, 60 / x) for x in grid]
        return float(grid[int(np.argmax(sc))]), float(max(sc))
    # 120 ou 180 ? Le bon tempo empile tous les kicks au même endroit ; à 3/2 ou 2/3 ils se répartissent
    best = local_best(b0)
    for c in (b0 * 1.5, b0 / 1.5):
        if 70 <= c <= 230:
            cand = local_best(c)
            if cand[1] > 1.15 * best[1]:
                best = cand
    b0 = best[0]
    # 80 ou 160 ? On regarde le grave (le kick), pas les charleys ni les claps : un kick à chaque temps du double ?
    while b0 < 115 and b0 * 2 <= 230 and _half_ratio(o_low, fr_low, b0 * 2, duration) > 0.5:
        b0 *= 2
    grid = np.arange(b0 - 0.6, b0 + 0.6, 0.01)
    b1 = float(grid[np.argmax([_fold_peak(o, fr, 60 / b) for b in grid])])
    fine = np.arange(b1 - 0.02, b1 + 0.02, 0.001)
    bpm = float(fine[np.argmax([_fold_peak(o, fr, 60 / b) for b in fine])])
    P = 60 / (round(bpm) if abs(bpm - round(bpm)) < 0.1 else bpm)
    s = a = 0.0
    drift, k, r, e, ph = 1.0, np.zeros(0), np.zeros(0), np.zeros(1), 0.0
    for _ in range(3):
        ph = _fold_phase(o, fr, P, bins=int(P * 1000))
        ks, ts, ss = _peaks_near(o, fr, P, ph, int((duration - ph) / P), 0.06)
        if len(ks) < 32:
            raise ValueError("pas assez de temps marqués pour une grille")
        strong = ss > np.percentile(ss, 50)
        k, r = ks[strong].astype(float), ts[strong] - ks[strong] * P - ph
        for _ in range(5):                       # droite robuste : écart = a + s.k
            s, a = np.polyfit(k, r, 1)
            e = r - (a + s * k)
            keep = np.abs(e) < max(3 * np.median(np.abs(e)), 0.0015)
            if keep.all() or keep.sum() < 16:
                break
            k, r = k[keep], r[keep]
        drift = abs(s) * (duration / P)
        if drift < 0.004:
            break
        P += s
    c = ph + (float(np.median(r - s * k)) if drift < 0.004 else a)
    first = (c - BIAS_S) % P
    if P - first < 0.003:                         # premier temps à ~0 (juste avant 0 à cause de l'arrondi)
        first = 0.0
    q = _bar_phase(y, sr, P, first, int((duration - first) / P))
    res_ms = float(np.median(np.abs(e))) * 1000
    bpm = 60 / P
    return {"bpm": round(float(bpm), 3), "inizio": round(float(first), 4), "battito": int((-q) % 4 + 1), "res_ms": round(res_ms, 2),
            "kicks": int(len(k)), "sure": bool(res_ms <= MAX_RES_MS and len(k) >= 64)}


def mp3_gapless_offset(path) -> float:
    """Délai (s) qu'un décodeur « gapless » retire au début d'un MP3 et que rekordbox garde : délai d'encodage lu
    dans l'en-tête LAME/FFmpeg + 529 échantillons du décodeur. La grille calculée sur le son décodé ici doit être
    décalée d'autant pour tomber juste dans rekordbox. 0 si le fichier n'a pas cet en-tête (rien n'est retiré)."""
    try:
        with open(path, "rb") as f:
            b = f.read(256 * 1024)
    except OSError:
        return 0.0
    i = 0
    if b[:3] == b"ID3" and len(b) > 10:
        i = 10 + ((b[6] << 21) | (b[7] << 14) | (b[8] << 7) | b[9])
    j = next((x for x in (b.find(t, i, i + 200) for t in (b"Xing", b"Info")) if x >= 0), -1)
    if j < 0:
        return 0.0
    lame = next((x for x in (b.find(t, j, j + 200) for t in (b"LAME", b"Lavc", b"Lavf")) if x >= 0), -1)
    if lame < 0 or lame + 24 > len(b):
        return 0.0
    d = b[lame + 21:lame + 24]
    delay = (d[0] << 4) | (d[1] >> 4)
    try:
        import soundfile as sf
        sr = sf.info(str(path)).samplerate
    except Exception:
        sr = 44100
    return (delay + 529) / sr if 0 < delay < 5000 else 0.0
