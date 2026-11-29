"""THE MODEL SLOT. This is the only file the model owner needs to edit.

Contract (specs/001-model-slot/contracts/model-adapter.md):
  - __init__(weights_dir) loads the model once from backend/model_slot/weights/ (raise on failure)
  - predict(frame_bgr) -> (mask, score)
      frame_bgr: HxWx3 uint8, BGR (OpenCV order), longest side <= MODEL_MAX_SIDE (default 512)
      mask:      HxW float32 in [0, 1], same H and W as the input (per-pixel crack likelihood)
      score:     float in [0, 1], confidence that this frame shows a crack

Activate it by setting PIPESCOUT_MODEL=real in backend/.env and restarting the backend.
Check it with the "Test model" button on the New inspection screen. See "Crack detector" in the top-level README.md.
"""
from __future__ import annotations

import numpy as np


class CrackModel:
    name = "real"  # shown in the GUI; change to your model's name, e.g. "unet-cracks-v2"

    def __init__(self, weights_dir: str) -> None:
        self.weights_dir = weights_dir
        # Example for a PyTorch segmentation model (add torch to requirements.txt):
        #
        #   import torch
        #   self.torch = torch
        #   self.net = torch.load(f"{weights_dir}/model.pt", map_location="cpu", weights_only=False)
        #   self.net.eval()
        #
        raise NotImplementedError(
            "No real model installed yet: put the weights in backend/model_slot/weights/ and fill in "
            "CrackModel in backend/model_slot/adapter.py (see 'Crack detector' in README.md)."
        )

    def predict(self, frame_bgr: np.ndarray) -> tuple[np.ndarray, float]:
        # Example (PyTorch, binary segmentation with a sigmoid output):
        #
        #   rgb = frame_bgr[:, :, ::-1].astype(np.float32) / 255.0
        #   x = self.torch.from_numpy(rgb.copy()).permute(2, 0, 1)[None]
        #   with self.torch.no_grad():
        #       prob = self.torch.sigmoid(self.net(x))[0, 0].numpy()
        #   crack = prob >= 0.5
        #   score = float(prob[crack].mean()) if crack.any() else float(prob.max())
        #   return prob.astype(np.float32), score
        #
        raise NotImplementedError
