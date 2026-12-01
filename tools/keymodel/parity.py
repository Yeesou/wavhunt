"""Compare la détection de tonalité de Wavhunt (numpy + ONNX) à celle d'OpenKeyScan (librosa + PyTorch).

À lancer avec le Python d'un clone d'openkeyscan-analyzer (il a librosa et torch) :

    <clone>/.venv/Scripts/python tools/keymodel/parity.py <clone> <dossier ou fichiers audio> [--spectre]

--spectre : compare aussi les spectres bande par bande (écart moyen, rapport d'amplitude par octave).
Le dernier bilan s'écrit dans tools/keymodel/parity-last.json.
"""
from __future__ import annotations

import json
import sys
import time
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from wavhunt import keydetect  # noqa: E402


def oks_spec(path: Path):
    import librosa
    y, sr = librosa.load(path, sr=44100, mono=True)
    c = librosa.cqt(y.astype(np.float32), sr=44100, hop_length=8820, n_bins=105, bins_per_octave=24, fmin=65)
    return np.log1p(np.abs(c))


def main() -> None:
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    spectre = "--spectre" in sys.argv
    clone, targets = Path(args[0]), [Path(a) for a in args[1:]]
    sys.path.insert(0, str(clone))
    import torch
    from eval import load_model
    model = load_model(clone / "checkpoints" / "openkeyscan3.pt", torch.device("cpu"))

    files = []
    for t in targets:
        files += sorted(p for p in t.rglob("*") if p.suffix.lower() in keydetect.EXTS) if t.is_dir() else [t]
    same = 0
    rows, t_ours, t_ref = [], 0.0, 0.0
    ratios = []
    for f in files:
        t0 = time.time()
        ours = keydetect.detect(f)
        t_ours += time.time() - t0
        t0 = time.time()
        ref_spec = oks_spec(f)
        with torch.no_grad():
            ref = int(model(torch.tensor(ref_spec[:, :-2])[None, None]).argmax())
        t_ref += time.time() - t0
        ok = ours["camelot"] == keydetect.CAMELOT[ref]
        same += ok
        row = {"file": f.name, "wavhunt": ours["camelot"], "openkeyscan": keydetect.CAMELOT[ref], "confidence": ours["confidence"]}
        if spectre:
            y, sr = keydetect.load_mono(f)
            mine = keydetect.cqt(y, sr)
            n = min(mine.shape[1], ref_spec.shape[1])
            a, b = np.expm1(mine[:, :n]), np.expm1(ref_spec[:, :n])
            m = b > np.percentile(b, 50)
            ratios.append([float(np.median(a[k][m[k]] / b[k][m[k]])) if m[k].any() else np.nan for k in range(105)])
            row["ecart_spectre"] = round(float(np.abs(mine[:, :n] - ref_spec[:, :n]).mean()), 4)
            row["frames"] = [mine.shape[1], ref_spec.shape[1]]
        rows.append(row)
        print(("  " if ok else "≠ ") + json.dumps(row, ensure_ascii=False), flush=True)
    if ratios:
        r = np.nanmedian(np.array(ratios), axis=0)
        for o in range(5):
            seg = r[105 - 24 * (o + 1): 105 - 24 * o] if o < 4 else r[: 105 - 96]
            print(f"octave {o} (depuis le haut) : rapport d'amplitude Wavhunt/librosa médian {np.nanmedian(seg):.4f}")
    print(f"\n{same}/{len(files)} tonalités identiques — Wavhunt {t_ours / max(1, len(files)):.2f} s/fichier, "
          f"OpenKeyScan {t_ref / max(1, len(files)):.2f} s/fichier")
    (Path(__file__).parent / "parity-last.json").write_text(json.dumps(rows, ensure_ascii=False, indent=1), encoding="utf-8")


if __name__ == "__main__":
    if len(sys.argv) < 3:
        sys.exit(__doc__)
    main()
