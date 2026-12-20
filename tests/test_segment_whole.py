"""Mode « son entier » de /api/segment (éditeur de grille), sur des données jetables.

    python tests/test_segment_whole.py

Rien ne touche aux vrais fichiers ni aux vraies données : WAVHUNT_DATA pointe vers un dossier temporaire avant
d'importer Wavhunt. Le script fabrique un WAV de 45 s (pour vérifier qu'il n'y a plus la limite de 40 s), un FLAC
de 4 s, un FLAC dont l'en-tête ne donne pas la longueur, un fichier hors bibliothèque, et interroge la vraie route
/api/segment du serveur. Sort avec un code non nul si un test échoue.
"""
from __future__ import annotations

import http.client
import io
import json
import os
import shutil
import sys
import tempfile
import threading
import urllib.parse as up
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
TMP = Path(tempfile.mkdtemp(prefix="wavhunt-segment-"))
os.environ["WAVHUNT_DATA"] = str(TMP / "data")
sys.path.insert(0, str(ROOT))

import numpy as np  # noqa: E402
import soundfile as sf  # noqa: E402

from wavhunt import core  # noqa: E402
from wavhunt import api as api_mod  # noqa: E402

if Path(core.DATA).resolve() != (TMP / "data").resolve():
    sys.exit(f"Arrêt : les données de l'app ne sont pas dans le dossier jetable ({core.DATA})")

from wavhunt.server import Handler, Server  # noqa: E402

RESULTS = {"PASS": 0, "FAIL": 0}
SONS, AILLEURS, COVERS, INBOX = TMP / "sons", TMP / "ailleurs", TMP / "covers", TMP / "inbox"


def check(name: str, ok: bool, detail: str = "") -> None:
    RESULTS["PASS" if ok else "FAIL"] += 1
    print(f"{'PASS' if ok else 'FAIL'}  {name}" + (f"  ({detail})" if detail and not ok else ""))


def sine(seconds: float, sr: int):
    n = round(seconds * sr)
    t = np.arange(n, dtype=np.float64) / sr
    y = (10000 * np.sin(2 * np.pi * 220 * t)).astype(np.int16)
    return np.column_stack([y, -y])


def write_audio(path: Path, seconds: float, sr: int, **kw) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    sf.write(str(path), sine(seconds, sr), sr, subtype="PCM_16", **kw)
    return path


def write_mono(path: Path, seconds: float, sr: int) -> Path:
    n = round(seconds * sr)
    t = np.arange(n, dtype=np.float64) / sr
    y = (10000 * np.sin(2 * np.pi * 220 * t)).astype(np.int16)
    sf.write(str(path), y, sr, subtype="PCM_16")
    return path


def unknown_length(src: Path, dest: Path) -> Path:
    """Copie d'un FLAC dont l'en-tête ne donne pas la longueur (total_samples = 0, comme un FLAC encodé à la volée)."""
    b = bytearray(src.read_bytes())
    assert b[:4] == b"fLaC" and b[4] & 0x7F == 0  # STREAMINFO en premier
    v = int.from_bytes(b[18:26], "big") & ~((1 << 36) - 1)  # 20 bits fréquence, 3 canaux, 5 bits/éch., 36 longueur
    b[18:26] = v.to_bytes(8, "big")
    dest.write_bytes(bytes(b))
    return dest


def wav_info(body: bytes) -> dict:
    with sf.SoundFile(io.BytesIO(body)) as f:
        return {"sr": f.samplerate, "frames": f.frames, "channels": f.channels, "duration": f.frames / f.samplerate}


class FakeCompleted:
    def __init__(self, stdout: bytes = b"", returncode: int = 0):
        self.stdout = stdout
        self.returncode = returncode


def main() -> int:
    print(f"Données jetables : {TMP}\n")
    for d in (SONS, AILLEURS, COVERS, INBOX, TMP / "data"):
        d.mkdir(parents=True, exist_ok=True)
    core.CONFIG_PATH.write_text(json.dumps({"tracks_dir": str(SONS), "covers_dir": str(COVERS),
                                            "inbox_dirs": [str(INBOX)]}), encoding="utf-8")
    wav = write_audio(SONS / "long.wav", 45.0, 22050, format="WAV")
    flac = write_audio(SONS / "flac.flac", 4.0, 48000, format="FLAC")
    flac_unknown = unknown_length(flac, SONS / "sans-longueur.flac")
    outside = write_audio(AILLEURS / "autre.wav", 1.0, 8000, format="WAV")
    empty = SONS / "vide.wav"
    sf.write(str(empty), np.zeros((0, 2), dtype=np.int16), 44100, subtype="PCM_16")
    illisible = SONS / "illisible.m4a"
    illisible.write_bytes(b"pas de l'audio")
    mono = write_mono(SONS / "mono.wav", 1.0, 8000)
    tracks = [
        {"id": 1, "artist": "Test", "title": "WAV 45 s", "local_path": str(wav)},
        {"id": 2, "artist": "Test", "title": "FLAC 4 s", "local_path": str(flac)},
        {"id": 3, "artist": "Test", "title": "FLAC sans longueur", "local_path": str(flac_unknown)},
        {"id": 4, "artist": "Test", "title": "Sans fichier local", "local_path": None},
        {"id": 5, "artist": "Test", "title": "Fichier local absent", "local_path": str(SONS / "absent.wav")},
        {"id": 6, "artist": "Test", "title": "WAV vide", "local_path": str(empty)},
        {"id": 7, "artist": "Test", "title": "Fichier illisible", "local_path": str(illisible)},
        {"id": 8, "artist": "Test", "title": "WAV mono", "local_path": str(mono)},
    ]
    core.save_lib({"tracks": tracks})

    httpd = Server(("127.0.0.1", 0), Handler)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    port = httpd.server_address[1]

    def get(url: str):
        c = http.client.HTTPConnection("127.0.0.1", port, timeout=120)
        c.request("GET", url)
        r = c.getresponse()
        body = r.read()
        headers = {k.lower(): v for k, v in r.getheaders()}
        c.close()
        return r.status, headers, body

    def whole(tid: int, extra: str = ""):
        return get(f"/api/segment?id={tid}&whole=1{extra}")

    def check_audio(label: str, tid: int, sr: int, seconds: float, channels: int = 2):
        code, headers, body = whole(tid)
        check(f"{label} : 200", code == 200, f"code {code}, corps {body[:120]!r}")
        if code != 200:
            return
        info = wav_info(body)
        frames = round(seconds * sr)
        check(f"{label} : fréquence {sr} Hz", info["sr"] == sr, f"reçu {info['sr']}")
        check(f"{label} : nombre d'échantillons {frames}", info["frames"] == frames, f"reçu {info['frames']}")
        check(f"{label} : durée {seconds:g} s", abs(info["duration"] - seconds) < 0.001, f"reçu {info['duration']:.4f}")
        check(f"{label} : {channels} canaux", info["channels"] == channels, f"reçu {info['channels']}")
        total = float(headers.get("x-duration", "nan"))
        check(f"{label} : X-Duration = {seconds:g} s", abs(total - seconds) < 0.0015, f"reçu {headers.get('x-duration')!r}")

    try:
        check_audio("WAV 45 s", 1, 22050, 45.0)
        check_audio("FLAC 4 s", 2, 48000, 4.0)
        check_audio("FLAC sans longueur dans l'en-tête", 3, 48000, 4.0)

        # le chemin vient toujours de la bibliothèque, jamais des paramètres de la requête
        forged = "&path=" + up.quote(str(outside)) + "&local_path=" + up.quote(str(outside)) + "&file=" + up.quote(str(outside))
        code, headers, body = whole(1, forged)
        check("Chemin ignoré : 200", code == 200, f"code {code}")
        if code == 200:
            info = wav_info(body)
            check("Chemin ignoré : c'est le fichier de la bibliothèque (WAV 45 s, 22050 Hz)",
                  (info["sr"], info["frames"]) == (22050, round(45.0 * 22050)),
                  f"reçu {info['sr']} Hz, {info['frames']} trames")

        # refus d'un son sans fichier local (absent de library.json, ou fichier disparu)
        for label, tid in (("sans fichier local", 4), ("fichier local absent", 5)):
            code, _headers, body = whole(tid)
            try:
                error = json.loads(body).get("error", "")
            except ValueError:
                error = ""
            check(f"Refus {label} : 400", code == 400, f"code {code}")
            check(f"Refus {label} : message clair", "pas de fichier local" in error, f"reçu {error!r}")

        code, _headers, body = whole(99)
        check("Son inconnu : 400", code == 400, f"code {code}")
        check("Son inconnu : « Son introuvable »", b"Son introuvable" in body, f"corps {body[:120]!r}")

        # le mode extrait existe toujours et garde sa limite de 40 s
        code, headers, body = get("/api/segment?id=1&start=0&dur=60")
        check("Extrait classique : 200", code == 200, f"code {code}")
        if code == 200:
            info = wav_info(body)
            check("Extrait classique : limité à 40 s", info["frames"] == round(40.0 * 22050),
                  f"reçu {info['frames']} trames, {info['duration']:.2f} s")

        # fenêtres d'extrait : début, durée et durée totale (WAV à longueur connue, FLAC sans longueur)
        code, headers, body = get("/api/segment?id=1&start=10&dur=5")
        check("Extrait fenêtré WAV : 200", code == 200, f"code {code}, corps {body[:120]!r}")
        if code == 200:
            info = wav_info(body)
            check("Extrait fenêtré WAV : 5 s à 22050 Hz",
                  (info["sr"], info["frames"]) == (22050, round(5.0 * 22050)),
                  f"reçu {info['sr']} Hz, {info['frames']} trames")
            check("Extrait fenêtré WAV : X-Duration = durée totale 45 s",
                  abs(float(headers.get("x-duration", "nan")) - 45.0) < 0.0015,
                  f"reçu {headers.get('x-duration')!r}")
        code, headers, body = get("/api/segment?id=3&start=1&dur=2")
        check("Extrait fenêtré FLAC sans longueur : 200", code == 200, f"code {code}, corps {body[:120]!r}")
        if code == 200:
            info = wav_info(body)
            check("Extrait fenêtré FLAC sans longueur : 2 s à 48000 Hz",
                  (info["sr"], info["frames"]) == (48000, round(2.0 * 48000)),
                  f"reçu {info['sr']} Hz, {info['frames']} trames")
            check("Extrait fenêtré FLAC sans longueur : X-Duration = durée totale 4 s",
                  abs(float(headers.get("x-duration", "nan")) - 4.0) < 0.0015,
                  f"reçu {headers.get('x-duration')!r}")

        # son mono : dupliqué en stéréo dans le mode « son entier », comme avant
        code, headers, body = whole(8)
        check("WAV mono (son entier) : 200", code == 200, f"code {code}, corps {body[:120]!r}")
        if code == 200:
            info = wav_info(body)
            check("WAV mono (son entier) : dupliqué en stéréo à sa fréquence",
                  (info["channels"], info["sr"], info["frames"]) == (2, 8000, 8000),
                  f"reçu {info}")

        # fichier vide : erreur distincte, jamais remplacée par l'échec ffmpeg
        code, _headers, body = whole(6)
        try:
            error = json.loads(body).get("error", "")
        except ValueError:
            error = ""
        check("Fichier vide : 400", code == 400, f"code {code}, corps {body[:120]!r}")
        check("Fichier vide : « Fichier audio vide ou illisible » (pas de repli ffmpeg)",
              error == "Fichier audio vide ou illisible", f"reçu {error!r}")

        # fichier que soundfile ne lit pas : repli ffmpeg, échec avec le message unique (ffmpeg présent ou non)
        for label, query in (("son entier", "/api/segment?id=7&whole=1"),
                             ("extrait", "/api/segment?id=7&start=0&dur=1")):
            code, _headers, body = get(query)
            try:
                error = json.loads(body).get("error", "")
            except ValueError:
                error = ""
            check(f"Fichier illisible ({label}) : 400", code == 400, f"code {code}, corps {body[:120]!r}")
            check(f"Fichier illisible ({label}) : message de décodage unique",
                  error.startswith("Lecture du fichier impossible pour l'éditeur de grille : ") and
                  error != "Lecture du fichier impossible pour l'éditeur de grille : ",
                  f"reçu {error!r}")

        print("\n== Helper ffmpeg : une commande, deux modes, un message d'erreur ==")
        pcm = np.array([[100, -100], [200, -200]], dtype="<i2").tobytes()
        with mock.patch.object(api_mod, "ffmpeg_exe", return_value="ffmpeg-faux"), \
                mock.patch.object(api_mod.subprocess, "run", return_value=FakeCompleted(pcm, 0)) as run:
            data, sr, total = api_mod._whole_ffmpeg(flac, ValueError("cause"))
            cmd = run.call_args.args[0]
            check("ffmpeg son entier : entrée directe, sans -ss ni -t",
                  cmd[1:6] == ["-v", "error", "-nostdin", "-i", str(flac)] and "-ss" not in cmd and "-t" not in cmd,
                  str(cmd))
            check("ffmpeg son entier : int16 stéréo à REF_SR et durée calculée",
                  data.tolist() == [[100, -100], [200, -200]] and data.dtype == np.dtype("<i2") and
                  sr == 44100 and abs(total - 2 / 44100) < 1e-12,
                  f"{data!r}, {sr}, {total}")

        with mock.patch.object(api_mod, "ffmpeg_exe", return_value="ffmpeg-faux"), \
                mock.patch.object(api_mod.subprocess, "run", return_value=FakeCompleted(pcm, 0)) as run:
            data, sr, total = api_mod._segment_ffmpeg(flac, 10.0, 2.0, ValueError("cause"))
            cmd = run.call_args.args[0]
            check("ffmpeg extrait : préchauffage 2 s puis fenêtre exacte",
                  cmd[4:12] == ["-ss", "8.000", "-i", str(flac), "-ss", "2.000", "-t", "2.000"], str(cmd))
            check("ffmpeg extrait : int16 stéréo à REF_SR, durée totale via mutagen",
                  data.tolist() == [[100, -100], [200, -200]] and data.dtype == np.dtype("<i2") and
                  sr == 44100 and abs(total - 4.0) < 1e-9,
                  f"{data!r}, {sr}, {total}")

        with mock.patch.object(api_mod, "ffmpeg_exe", return_value="ffmpeg-faux"), \
                mock.patch.object(api_mod.subprocess, "run", return_value=FakeCompleted(pcm, 0)) as run:
            api_mod._segment_ffmpeg(flac, 1.0, 2.0, ValueError("cause"))
            cmd = run.call_args.args[0]
            check("ffmpeg extrait : préchauffage borné à 0 s avant le début",
                  cmd[4:10] == ["-ss", "0.000", "-i", str(flac), "-ss", "1.000"], str(cmd))

        expected_err = "Lecture du fichier impossible pour l'éditeur de grille : cause"
        for label, exe, result in (
            ("absent", None, None),
            ("code de retour non nul", "ffmpeg-faux", FakeCompleted(pcm, 2)),
            ("sortie vide", "ffmpeg-faux", FakeCompleted(b"", 0)),
            ("sortie trop courte", "ffmpeg-faux", FakeCompleted(b"\x00\x00", 0)),
        ):
            with mock.patch.object(api_mod, "ffmpeg_exe", return_value=exe), \
                    mock.patch.object(api_mod.subprocess, "run", return_value=result):
                try:
                    api_mod._whole_ffmpeg(flac, ValueError("cause"))
                    msg = ""
                except core.ApiError as e:
                    msg = str(e)
            check(f"ffmpeg {label} : message unique et inchangé", msg == expected_err, msg)
    finally:
        httpd.shutdown()
        httpd.server_close()
        shutil.rmtree(TMP, ignore_errors=True)
    print(f"\n{RESULTS['PASS']} PASS, {RESULTS['FAIL']} FAIL")
    return 1 if RESULTS["FAIL"] else 0


if __name__ == "__main__":
    sys.exit(main())
