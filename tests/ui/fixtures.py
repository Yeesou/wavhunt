"""Génère les fixtures FLAC et MP3 du harnais navigateur à partir du WAV 44,1 kHz.

Appelé par tests/ui/fixtures.mjs : les WAV sont écrits directement en node, le FLAC est écrit avec soundfile et le MP3
avec soundfile ou, à défaut, ffmpeg. Si aucun encodeur MP3 n'est disponible, le script le signale et le harnais
l'annonce comme ignoré (jamais compté en PASS). Sortie : une dernière ligne JSON lisible par le harnais.
"""
from __future__ import annotations

import json
import shutil
import subprocess
import sys
from pathlib import Path


def main() -> int:
    if len(sys.argv) != 2:
        print(json.dumps({"error": "usage : fixtures.py <dossier des sons>"}))
        return 1
    sons = Path(sys.argv[1])
    wav = sons / "fixture-44100.wav"
    if not wav.is_file():
        print(json.dumps({"error": f"WAV source introuvable : {wav}"}))
        return 1

    try:
        import soundfile as sf
    except Exception as e:  # soundfile est une dépendance de l'app
        print(json.dumps({"error": f"soundfile indisponible : {e}"}))
        return 1

    try:
        data, sr = sf.read(str(wav), dtype="int16", always_2d=True)
    except Exception as e:
        print(json.dumps({"error": f"lecture du WAV source impossible : {e}"}))
        return 1

    out = {"flac": None, "mp3": None, "mp3_skipped": None}
    flac = sons / "fixture-44100.flac"
    try:
        sf.write(str(flac), data, sr, format="FLAC", subtype="PCM_16")
        if not flac.is_file() or flac.stat().st_size == 0:
            raise RuntimeError("fichier vide")
        out["flac"] = str(flac)
    except Exception as e:
        print(json.dumps({"error": f"écriture du FLAC impossible : {e}"}))
        return 1

    mp3 = sons / "fixture-44100.mp3"
    try:
        sf.write(str(mp3), data, sr, format="MP3", bitrate_mode="CONSTANT", compression_level=0.5)
        if not mp3.is_file() or mp3.stat().st_size == 0:
            raise RuntimeError("fichier vide")
        out["mp3"] = str(mp3)
    except Exception as e_sf:
        try:
            mp3.unlink(missing_ok=True)
        except OSError:
            pass
        exe = shutil.which("ffmpeg")
        if not exe:
            out["mp3_skipped"] = f"soundfile ne sait pas écrire le MP3 ({e_sf}) et ffmpeg est absent"
        else:
            try:
                r = subprocess.run(
                    [exe, "-v", "error", "-y", "-i", str(wav), "-codec:a", "libmp3lame", "-b:a", "192k", str(mp3)],
                    capture_output=True, text=True, timeout=120,
                )
                if r.returncode == 0 and mp3.is_file() and mp3.stat().st_size > 0:
                    out["mp3"] = str(mp3)
                else:
                    detail = (r.stderr or "").strip()[:180]
                    out["mp3_skipped"] = f"ffmpeg n'a pas pu encoder le MP3{f' : {detail}' if detail else ''}"
            except Exception as e_ff:
                out["mp3_skipped"] = f"ffmpeg n'a pas pu encoder le MP3 : {e_ff}"

    print(json.dumps(out, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
