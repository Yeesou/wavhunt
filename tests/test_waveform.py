"""Forme d'onde du lecteur pour tous les formats (WAV, AIFF, FLAC, MP3, M4A), sur des données jetables.

    python tests/test_waveform.py

Rien ne touche aux vrais fichiers ni aux vraies données : WAVHUNT_DATA pointe vers un dossier temporaire avant
d'importer Wavhunt. Le signal de test est connu d'avance : 4 s de silence, puis 4 s d'un sinus d'amplitude 0,5
(crête 0,5, RMS 0,354), en stéréo à 44,1 kHz. L'onde attendue en découle : silence sur la première moitié des barres,
crête 0,5 et RMS 0,354 sur la seconde. Sort avec un code non nul si un test échoue.
"""
from __future__ import annotations

import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TMP = Path(tempfile.mkdtemp(prefix="wavhunt-onde-"))
os.environ["WAVHUNT_DATA"] = str(TMP / "data")
sys.path.insert(0, str(ROOT))

import numpy as np  # noqa: E402
import soundfile as sf  # noqa: E402

from wavhunt.audio import ffmpeg_exe, waveform  # noqa: E402

SR, SECONDS, N = 44100, 8, 800
PEAK, RMS = 0.5, 0.5 / 2 ** 0.5
RESULTS = {"PASS": 0, "FAIL": 0}


def check(name: str, ok: bool, detail: str = "") -> None:
    RESULTS["PASS" if ok else "FAIL"] += 1
    print(f"{'PASS' if ok else 'FAIL'}  {name}" + (f"  ({detail})" if detail and not ok else ""))


def skip(name: str, why: str) -> None:
    print(f"SKIP  {name}  ({why})")


def signal(loud_first: bool = False):
    """Sinus à 441 Hz (période de 100 échantillons : la crête 0,5 tombe pile sur un échantillon), une moitié muette."""
    t = np.arange(SR * SECONDS)
    y = PEAK * np.sin(2 * np.pi * 441 * t / SR)
    half = len(y) // 2
    if loud_first:
        y[half:] = 0
    else:
        y[:half] = 0
    return np.column_stack([y, y]).astype(np.float32)


def write(name: str, loud_first: bool = False, **kw) -> Path:
    p = TMP / "sons" / name
    p.parent.mkdir(parents=True, exist_ok=True)
    sf.write(str(p), signal(loud_first), SR, **kw)
    return p


def unknown_length(src: Path, name: str) -> Path:
    """Copie d'un FLAC dont l'en-tête ne donne pas la longueur (total_samples = 0, comme un FLAC encodé à la volée)."""
    b = bytearray(src.read_bytes())
    assert b[:4] == b"fLaC" and b[4] & 0x7F == 0  # STREAMINFO en premier
    v = int.from_bytes(b[18:26], "big") & ~((1 << 36) - 1)  # 20 bits fréquence, 3 canaux, 5 bits/éch., 36 longueur
    b[18:26] = v.to_bytes(8, "big")
    p = src.with_name(name)
    p.write_bytes(bytes(b))
    return p


def check_wave(label: str, w, lossy: bool = False) -> None:
    """Format de l'API (n couples crête/RMS entre 0 et 1) et forme attendue : silence, puis sinus."""
    ok_shape = (isinstance(w, list) and len(w) == N
                and all(isinstance(x, list) and len(x) == 2 and 0 <= x[1] <= x[0] <= 1 for x in w))
    check(f"{label} : {N} couples crête/RMS entre 0 et 1, RMS ≤ crête", ok_shape,
          f"reçu {type(w).__name__} de {len(w) if isinstance(w, list) else '-'} éléments")
    if not ok_shape:
        return
    # loin de la bascule (au milieu) et des bords : un MP3 décale un peu le son (délai de l'encodeur)
    quiet, loud = w[:N // 2 - 20], w[N // 2 + 20:N - 20]
    tol_q, tol_l = (0.02, 0.05) if lossy else (0.002, 0.01)
    worst_q = max(x[0] for x in quiet)
    check(f"{label} : moitié muette à zéro", worst_q <= tol_q, f"crête max {worst_q}")
    pk = [x[0] for x in loud]
    rm = [x[1] for x in loud]
    check(f"{label} : crête du sinus ≈ {PEAK}", all(abs(v - PEAK) <= tol_l for v in pk), f"de {min(pk)} à {max(pk)}")
    check(f"{label} : RMS du sinus ≈ {RMS:.3f}", all(abs(v - RMS) <= tol_l for v in rm), f"de {min(rm)} à {max(rm)}")


def same(label: str, a, b, tol: float = 0.002) -> None:
    ok = isinstance(a, list) and isinstance(b, list) and len(a) == len(b) and all(
        abs(x[0] - y[0]) <= tol and abs(x[1] - y[1]) <= tol for x, y in zip(a, b))
    check(label, ok)


def test_formats() -> None:
    wav = write("son.wav", subtype="PCM_16")
    flac = write("son.flac", subtype="PCM_16")
    aiff = write("son.aiff", subtype="PCM_16")
    w_wav = waveform(wav)
    check_wave("WAV", w_wav)
    check_wave("AIFF", waveform(aiff))
    w_flac = waveform(flac)
    check_wave("FLAC", w_flac)
    same("FLAC : même onde que le WAV du même son", w_flac, w_wav)
    w_nolen = waveform(unknown_length(flac, "sans-longueur.flac"))
    check_wave("FLAC sans longueur dans l'en-tête", w_nolen)
    same("FLAC sans longueur : même onde que le FLAC normal", w_nolen, w_flac)

    if "MP3" in sf.available_formats():
        check_wave("MP3", waveform(write("son.mp3", format="MP3")), lossy=True)
    else:
        skip("MP3", "pas d'encodeur MP3 dans cette version de libsndfile")

    y = signal()
    y[SR * 6, 0] = np.nan  # un échantillon aberrant dans la moitié sonore
    nan = TMP / "sons" / "flottant-nan.wav"
    sf.write(str(nan), y, SR, subtype="FLOAT")
    check_wave("WAV flottant avec un échantillon NaN (compté comme silence)", waveform(nan))

    exe = ffmpeg_exe()
    if exe:
        m4a = TMP / "sons" / "son.m4a"
        subprocess.run([exe, "-v", "error", "-y", "-i", str(wav), "-c:a", "aac", "-b:a", "256k", str(m4a)], check=True)
        check_wave("M4A (ffmpeg)", waveform(m4a), lossy=True)
    else:
        skip("M4A (vrai ffmpeg)", "ffmpeg absent : installe-le ou `pip install imageio-ffmpeg` pour tester ce chemin")
        test_ffmpeg_pipe(w_wav)


# Faux ffmpeg (quand le vrai est absent) : rend en s16le stéréo le WAV voisin du fichier demandé, par morceaux de
# taille impaire (des trames coupées en deux), ou échoue (code 1) pour un fichier « casse ». Il ne vérifie pas la
# ligne de commande, seulement la lecture du flux par Wavhunt.
FAKE_FFMPEG = """
import sys
import numpy as np
import soundfile as sf
src = sys.argv[sys.argv.index("-i") + 1]
if "casse" in src:
    sys.stdout.buffer.write(b"\\0" * 1001)
    sys.exit(1)
d, _ = sf.read(src[:-4] + ".wav", dtype="int16", always_2d=True)
b = np.ascontiguousarray(d[:, :2]).astype("<i2").tobytes()
for i in range(0, len(b), 7777):
    sys.stdout.buffer.write(b[i:i + 7777])
"""


def test_ffmpeg_pipe(w_wav) -> None:
    d = TMP / "faux-ffmpeg"
    d.mkdir()
    (d / "faux_ffmpeg.py").write_text(FAKE_FFMPEG, encoding="utf-8")
    if os.name == "nt":
        (d / "ffmpeg.cmd").write_text(f'@"{sys.executable}" "%~dp0faux_ffmpeg.py" %*\r\n', encoding="utf-8")
    else:
        exe = d / "ffmpeg"
        exe.write_text(f'#!/bin/sh\nexec "{sys.executable}" "$(dirname "$0")/faux_ffmpeg.py" "$@"\n', encoding="utf-8")
        exe.chmod(0o755)
    old = os.environ["PATH"]
    os.environ["PATH"] = str(d) + os.pathsep + old
    ffmpeg_exe.cache_clear()
    try:
        m4a, broken = TMP / "sons" / "son.m4a", TMP / "sons" / "casse.m4a"
        for f in (m4a, broken):  # illisibles par soundfile : seul ffmpeg peut les décoder
            f.write_bytes(b"\x00\x00\x00\x20ftypM4A " + b"\x00" * 4000)
        w = waveform(m4a)
        check_wave("M4A via ffmpeg (faux ffmpeg, flux coupé au milieu des trames)", w)
        same("M4A via ffmpeg : même onde que le WAV du même son", w, w_wav)
        check("ffmpeg en échec → pas d'onde (None)", waveform(broken) is None)
    finally:
        os.environ["PATH"] = old
        ffmpeg_exe.cache_clear()


def loud_first_half(w) -> bool:
    return isinstance(w, list) and len(w) == N and w[10][0] > 0.4 and w[N - 10][0] < 0.01


def test_cache_and_errors() -> None:
    p = write("remplace.wav", subtype="PCM_16")
    before = waveform(p)
    st = p.stat()
    sf.write(str(p), signal(loud_first=True), SR, subtype="PCM_16")  # même taille, son inversé
    os.utime(p, ns=(st.st_atime_ns, st.st_mtime_ns))
    same("Cache : même fichier, même date de modification → onde gardée, pas recalculée", waveform(p), before)
    os.utime(p, ns=(st.st_atime_ns, st.st_mtime_ns + 2_000_000_000))
    check("Cache : fichier remplacé (nouvelle date) → onde recalculée", loud_first_half(waveform(p)))

    junk = TMP / "sons" / "pas-du-son.mp3"
    junk.write_bytes(b"ceci n'est pas un son " * 500)
    check("Fichier illisible → pas d'onde (None)", waveform(junk) is None)
    empty = TMP / "sons" / "vide.flac"
    empty.write_bytes(b"")
    check("Fichier vide → pas d'onde (None)", waveform(empty) is None)
    check("Fichier absent → pas d'onde (None)", waveform(TMP / "sons" / "absent.wav") is None)


def test_api() -> None:
    """La route /api/peaks du vrai serveur, sur une config jetable : dossier de sons + un dossier surveillé."""
    import http.client
    import json
    import threading
    import urllib.parse

    from wavhunt.core import CONFIG_PATH
    from wavhunt.server import Handler, Server

    sons, inbox, ailleurs = TMP / "sons", TMP / "inbox", TMP / "ailleurs"
    for d in (inbox, ailleurs):
        d.mkdir(parents=True, exist_ok=True)
    CONFIG_PATH.write_text(json.dumps({"tracks_dir": str(sons), "covers_dir": str(sons / "covers"),
                                       "inbox_dirs": [str(inbox)]}), encoding="utf-8")
    flac = write("api.flac", subtype="PCM_16")
    in_inbox = inbox / "telecharge.wav"
    shutil.copy(write("api.wav", subtype="PCM_16"), in_inbox)
    outside = ailleurs / "hors.wav"
    shutil.copy(in_inbox, outside)
    disguised = sons / "son-deguise.txt"  # un vrai WAV, mais pas une extension audio
    shutil.copy(in_inbox, disguised)

    httpd = Server(("127.0.0.1", 0), Handler)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()

    def peaks(path) -> tuple[int, object]:
        c = http.client.HTTPConnection("127.0.0.1", httpd.server_address[1], timeout=60)
        c.request("GET", "/api/peaks?path=" + urllib.parse.quote(str(path)))
        r = c.getresponse()
        body = r.read()
        c.close()
        try:
            return r.status, json.loads(body).get("peaks", "absent")
        except ValueError:
            return r.status, "réponse non JSON"

    try:
        code, w = peaks(flac)
        check("API : FLAC du dossier de sons → 200", code == 200, f"code {code}")
        check_wave("API : FLAC du dossier de sons", w)
        code, w = peaks(in_inbox)
        check("API : WAV d'un dossier surveillé → 200", code == 200, f"code {code}")
        check_wave("API : WAV d'un dossier surveillé", w)
        if "MP3" in sf.available_formats():
            check_wave("API : MP3 du dossier de sons", peaks(write("api.mp3", format="MP3"))[1], lossy=True)
        code, w = peaks(sons / "flottant-nan.wav")
        check("API : WAV flottant avec un NaN → 200, pas d'erreur 500", code == 200, f"code {code}")
        check_wave("API : WAV flottant avec un NaN", w)
        for label, path in (("fichier hors des dossiers autorisés", outside),
                            ("chemin qui ressort du dossier de sons (..)", sons / ".." / "ailleurs" / "hors.wav"),
                            ("extension qui n'est pas audio", disguised),
                            ("fichier illisible", sons / "pas-du-son.mp3"),
                            ("fichier absent", sons / "absent.flac"),
                            ("chemin vide", "")):
            code, w = peaks(path)
            check(f"API : {label} → pas d'onde, sans erreur", code == 200 and w is None, f"code {code}, peaks {w!r:.40}")
    finally:
        httpd.shutdown()
        httpd.server_close()


def main() -> int:
    print(f"Données jetables : {TMP}\n")
    try:
        test_formats()
        test_cache_and_errors()
        test_api()
    finally:
        shutil.rmtree(TMP, ignore_errors=True)
    print(f"\n{RESULTS['PASS']} PASS, {RESULTS['FAIL']} FAIL")
    return 1 if RESULTS["FAIL"] else 0


if __name__ == "__main__":
    sys.exit(main())
