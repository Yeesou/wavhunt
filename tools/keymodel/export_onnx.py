"""Convertit le modèle de tonalité d'OpenKeyScan (PyTorch) en ONNX pour Wavhunt.

Wavhunt n'embarque pas PyTorch : il fait tourner ce modèle avec onnxruntime. Ce script ne sert qu'au moment de
mettre à jour le modèle, depuis un clone de https://github.com/rekordcloud/openkeyscan-analyzer (licence MIT) dont
l'environnement Python a torch, onnx et onnxscript :

    <clone>/.venv/Scripts/python tools/keymodel/export_onnx.py <clone>

Écrit wavhunt/models/openkeyscan.onnx et vérifie que onnxruntime donne les mêmes sorties que PyTorch.
"""
from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import torch

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "wavhunt" / "models" / "openkeyscan.onnx"


def main(clone: Path, checkpoint: str = "checkpoints/openkeyscan3.pt") -> None:
    sys.path.insert(0, str(clone))
    from eval import load_model  # mêmes paramètres que le serveur d'OpenKeyScan (Nf=64, p=0.3)

    model = load_model(clone / checkpoint, torch.device("cpu"))
    dummy = torch.randn(1, 1, 105, 900)
    OUT.parent.mkdir(parents=True, exist_ok=True)
    torch.onnx.export(model, (dummy,), str(OUT), input_names=["cqt"], output_names=["logits"],
                      dynamic_axes={"cqt": {3: "frames"}, "logits": {}}, opset_version=17, dynamo=False)

    import onnxruntime as ort
    sess = ort.InferenceSession(str(OUT), providers=["CPUExecutionProvider"])
    worst = 0.0
    for frames in (37, 300, 1500, 4000):
        x = torch.randn(1, 1, 105, frames)
        with torch.no_grad():
            ref = model(x).numpy()
        got = sess.run(None, {"cqt": x.numpy()})[0]
        assert ref.argmax() == got.argmax(), f"argmax différent pour {frames} trames"
        worst = max(worst, float(np.abs(ref - got).max()))
    print(f"{OUT} ({OUT.stat().st_size / 1e6:.1f} Mo) — écart max PyTorch/ONNX : {worst:.2e}")


if __name__ == "__main__":
    if len(sys.argv) < 2:
        sys.exit(__doc__)
    main(Path(sys.argv[1]).resolve(), *sys.argv[2:])
