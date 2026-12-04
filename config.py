"""
Central configuration. Edit these to tune the montage.
Every value here is also overridable from the command line (see montage.py).
"""
from dataclasses import dataclass
from typing import Optional


@dataclass
class Config:
    # ---- Output canvas ----
    # None = auto-detect from the inputs (uses the most common source resolution).
    # Clips that don't match are scaled to fit and centred on black (no distortion).
    # Override on the CLI with --width / --height.
    width: Optional[int] = None
    height: Optional[int] = None
    fps: int = 30               # timeline frame rate (also used for the Premiere XML)

    # ---- How each kept moment becomes a clip ----
    clip_len: float = 1.5       # seconds of video shown per kept moment
    min_anchor_spacing: float = 1.5   # min seconds between two kept moments in the SAME source

    # ---- Frame sampling (speed vs. thoroughness) ----
    sample_interval: float = 0.75     # analyse one frame every N seconds of source
    analysis_max_width: int = 1920    # downscale frames to this width before analysis.
                                      # 1920 is 4K-safe: at 960, faces in 4K footage shrink
                                      # below the detector's floor and NOTHING is found.

    # ---- Diagnostics ----
    debug: bool = False               # print detector errors instead of swallowing them

    # ---- Rule 1: smiling ----
    smile_threshold: float = 0.50     # 0..1, minimum "happy" score for a moment to qualify
    min_face_px: int = 24             # ignore faces smaller than this (width in px, downscaled)
    min_sharpness: float = 12.0       # ignore very blurry faces (variance-of-Laplacian)
    max_candidates_per_source: int = 8  # cap kept moments per video so all 30 get represented

    # ---- Rule 2: no consecutive repeats of the same person ----
    # Identity comes from a face-recognition embedding. Two faces are the "same
    # person" when their cosine distance is below this threshold. Tuned for the
    # DeepFace "Facenet" model; raise it if the same person slips through twice,
    # lower it if different people get merged.
    identity_distance_threshold: float = 0.40

    # ---- Analysis backend (DeepFace does BOTH smile emotion AND identity) ----
    detector_backend: str = "retinaface"  # retinaface (accurate, 4K-proven) | opencv (fast but
                                          # misses faces in high-res footage) | mtcnn | ssd
    embedding_model: str = "Facenet"     # Facenet | ArcFace | VGG-Face ...

    # ---- Video extensions to look for when given a folder ----
    video_exts: tuple = (".mp4", ".mov", ".avi", ".mkv", ".m4v", ".wmv", ".flv", ".webm")
