"""
Per-frame face analysis.

Default backend: DeepFace, because a single dependency gives us BOTH signals
we need:
  * Rule 1 (smiling)  -> the "happy" emotion score
  * Rule 2 (identity) -> a face-recognition embedding

Swap-out point: if you prefer a different stack (e.g. MediaPipe Face Landmarker
blendshapes for a stronger smile signal + InsightFace for identity), just
re-implement `FrameAnalyzer.analyze` to return a list of `DetectedFace`.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import List, Optional

import cv2
import numpy as np


@dataclass
class DetectedFace:
    bbox: tuple                       # (x, y, w, h) in pixels of the analysed frame
    smile: float                      # 0..1, higher = more smiling
    embedding: Optional[np.ndarray]   # identity vector, or None if it failed
    sharpness: float                  # variance-of-Laplacian of the face crop
    confidence: float                 # detector confidence

    @property
    def area(self) -> float:
        return float(self.bbox[2] * self.bbox[3])


def _sharpness(gray_crop: np.ndarray) -> float:
    if gray_crop.size == 0:
        return 0.0
    return float(cv2.Laplacian(gray_crop, cv2.CV_64F).var())


class FrameAnalyzer:
    def __init__(self, cfg):
        self.cfg = cfg
        self._DeepFace = None  # imported lazily so the XML exporter needs no TF

    def _deepface(self):
        if self._DeepFace is None:
            from deepface import DeepFace  # heavy import (TensorFlow)
            self._DeepFace = DeepFace
        return self._DeepFace

    def analyze(self, frame_bgr: np.ndarray) -> List[DetectedFace]:
        DeepFace = self._deepface()
        H, W = frame_bgr.shape[:2]

        try:
            results = DeepFace.analyze(
                frame_bgr,
                actions=["emotion"],
                detector_backend=self.cfg.detector_backend,
                enforce_detection=False,
                silent=True,
            )
        except Exception as e:
            if self.cfg.debug:
                print(f"      [debug] DeepFace.analyze failed: {type(e).__name__}: {e}")
            return []

        if isinstance(results, dict):      # older DeepFace returns a single dict
            results = [results]

        faces: List[DetectedFace] = []
        for r in results:
            region = r.get("region", {})
            x, y = int(region.get("x", 0)), int(region.get("y", 0))
            w, h = int(region.get("w", 0)), int(region.get("h", 0))
            conf = float(r.get("face_confidence", 1.0) or 0.0)

            # DeepFace's "no face found" fallback returns the whole frame at conf 0.
            if conf <= 0 or w <= 0 or h <= 0:
                continue
            if w >= 0.98 * W and h >= 0.98 * H:
                continue
            if w < self.cfg.min_face_px:
                continue

            x, y = max(0, x), max(0, y)
            crop = frame_bgr[y:y + h, x:x + w]
            if crop.size == 0:
                continue

            gray = cv2.cvtColor(crop, cv2.COLOR_BGR2GRAY)
            sharp = _sharpness(gray)

            emotions = r.get("emotion", {}) or {}
            smile = float(emotions.get("happy", 0.0)) / 100.0

            embedding = None
            try:
                rep = DeepFace.represent(
                    crop,
                    model_name=self.cfg.embedding_model,
                    detector_backend="skip",   # crop is already a face
                    enforce_detection=False,
                    align=False,
                )
                if rep:
                    embedding = np.asarray(rep[0]["embedding"], dtype=np.float32)
            except Exception as e:
                if self.cfg.debug:
                    print(f"      [debug] DeepFace.represent failed: {type(e).__name__}: {e}")
                embedding = None

            faces.append(DetectedFace((x, y, w, h), smile, embedding, sharp, conf))

        return faces
