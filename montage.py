#!/usr/bin/env python3
"""
Event montage builder.

Input : ~30 videos of people at an event + one song.
Output: a montage the length of the song, made of the best SMILING moments,
        never showing the same person in two consecutive clips.

Each run produces TWO variants, each as an editable Premiere XML + an MP4:
    event_montage_flat.*       -> fixed clip length
    event_montage_beatsync.*   -> clips cut on the song's beats

Output resolution defaults to the dominant resolution of your input clips
(override with --width/--height).

Usage:
    python montage.py --videos ./clips --song ./song.mp3 --outdir ./out
    python montage.py --videos a.mp4 b.mp4 --song song.wav --outdir ./out --no-render
    python montage.py --videos ./clips --song song.mp3 --outdir ./out --only flat

Run  python montage.py --help  for every knob.
"""
from __future__ import annotations

import argparse
import glob
import hashlib
import json
import os
import sys
from collections import Counter
from typing import List

import cv2
import numpy as np

from config import Config
from analysis import FrameAnalyzer
from selection import (ScoredMoment, Candidate, pick_moments_per_source,
                       cluster_identities, sequence_to_length)
from premiere_export import write_fcpxml


# ----------------------------------------------------------------- inputs

def collect_videos(inputs: List[str], cfg: Config) -> List[str]:
    files: List[str] = []
    for item in inputs:
        if os.path.isdir(item):
            for ext in cfg.video_exts:
                files.extend(glob.glob(os.path.join(item, f"*{ext}")))
                files.extend(glob.glob(os.path.join(item, f"*{ext.upper()}")))
        elif os.path.isfile(item):
            files.append(item)
        else:
            print(f"  ! skipping (not found): {item}")
    return sorted(set(files))


def detect_canvas(videos: List[str]) -> tuple:
    """Output resolution = the most common (width, height) across the inputs."""
    counts = Counter()
    for p in videos:
        cap = cv2.VideoCapture(p)
        if cap.isOpened():
            w = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH) or 0)
            h = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT) or 0)
            if w and h:
                counts[(w, h)] += 1
        cap.release()
    if not counts:
        return 1920, 1080
    return counts.most_common(1)[0][0]


def song_duration(path: str) -> float:
    from moviepy.editor import AudioFileClip
    with AudioFileClip(path) as a:
        return float(a.duration)


def beat_slot_durations(song_path: str, total: float, beats_per_clip: int = 2) -> List[float]:
    import librosa
    y, sr = librosa.load(song_path, mono=True)
    _, beat_frames = librosa.beat.beat_track(y=y, sr=sr)
    beats = list(librosa.frames_to_time(beat_frames, sr=sr))
    if len(beats) < 2:
        return []
    cut_points = beats[::beats_per_clip]
    if cut_points[0] > 0:
        cut_points = [0.0] + cut_points
    if cut_points[-1] < total:
        cut_points.append(total)
    return [cut_points[i + 1] - cut_points[i] for i in range(len(cut_points) - 1)]


# ----------------------------------------------------------------- scanning

def scan_video(path: str, analyzer: FrameAnalyzer, cfg: Config) -> tuple:
    """Returns (moments, sampled_frame_count)."""
    cap = cv2.VideoCapture(path)
    if not cap.isOpened():
        print(f"  ! could not open {path}")
        return [], 0

    fps = cap.get(cv2.CAP_PROP_FPS) or 30.0
    frame_count = cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0
    duration = (frame_count / fps) if fps else 0.0
    src_w = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH) or 0)
    src_h = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT) or 0)
    step = max(1, int(round(fps * cfg.sample_interval)))

    moments: List[ScoredMoment] = []
    idx = 0
    sampled = 0
    while True:
        ok, frame = cap.read()
        if not ok:
            break
        if idx % step == 0:
            sampled += 1
            small = frame
            if frame.shape[1] > cfg.analysis_max_width:
                scale = cfg.analysis_max_width / frame.shape[1]
                small = cv2.resize(frame, (cfg.analysis_max_width,
                                           int(frame.shape[0] * scale)))
            faces = analyzer.analyze(small)
            if faces:
                best = max(faces, key=lambda f: f.smile * (f.area ** 0.5))
                moments.append(ScoredMoment(
                    source=path, time=idx / fps, smile=best.smile,
                    sharpness=best.sharpness, embedding=best.embedding,
                    src_fps=fps, src_duration=duration, src_w=src_w, src_h=src_h,
                ))
        idx += 1

    cap.release()
    return moments, sampled


# ----------------------------------------------------------------- scan cache
# Analysis results are cached per video so interrupted runs resume and
# re-runs with different thresholds skip re-analysis. Only knobs that change
# WHAT gets detected are part of the key; smile/sharpness thresholds are
# applied after loading.

def _cache_path(cache_dir: str, path: str, cfg: Config) -> str:
    st = os.stat(path)
    sig = "|".join([os.path.basename(path), str(st.st_size),
                    cfg.detector_backend, cfg.embedding_model,
                    str(cfg.analysis_max_width), str(cfg.sample_interval),
                    str(cfg.min_face_px)])
    return os.path.join(cache_dir, hashlib.md5(sig.encode()).hexdigest() + ".json")


def scan_video_cached(path: str, analyzer: FrameAnalyzer, cfg: Config,
                      cache_dir: str) -> tuple:
    """Returns (moments, sampled_frame_count, was_cached)."""
    cf = _cache_path(cache_dir, path, cfg)
    if os.path.exists(cf):
        try:
            with open(cf, "r", encoding="utf-8") as f:
                data = json.load(f)
            moments = [ScoredMoment(
                source=path, time=d["time"], smile=d["smile"],
                sharpness=d["sharpness"],
                embedding=(np.asarray(d["embedding"], dtype=np.float32)
                           if d["embedding"] is not None else None),
                src_fps=d["src_fps"], src_duration=d["src_duration"],
                src_w=d["src_w"], src_h=d["src_h"],
            ) for d in data["moments"]]
            return moments, data["sampled"], True
        except Exception:
            pass  # corrupt cache entry -> rescan

    moments, sampled = scan_video(path, analyzer, cfg)
    try:
        with open(cf, "w", encoding="utf-8") as f:
            json.dump({"sampled": sampled, "moments": [
                {"time": m.time, "smile": m.smile, "sharpness": m.sharpness,
                 "embedding": (m.embedding.tolist() if m.embedding is not None else None),
                 "src_fps": m.src_fps, "src_duration": m.src_duration,
                 "src_w": m.src_w, "src_h": m.src_h}
                for m in moments]}, f)
    except Exception as e:
        print(f"  ! could not write scan cache ({e})")
    return moments, sampled, False


# ----------------------------------------------------------------- main

def build(args) -> None:
    cfg = Config()
    for k in ("clip_len", "smile_threshold", "sample_interval",
              "identity_distance_threshold", "width", "height", "fps",
              "analysis_max_width", "min_face_px"):
        v = getattr(args, k, None)
        if v is not None:
            setattr(cfg, k, v)
    if args.detector:
        cfg.detector_backend = args.detector
    cfg.debug = bool(args.debug)

    os.makedirs(args.outdir, exist_ok=True)

    videos = collect_videos(args.videos, cfg)
    if not videos:
        sys.exit("No input videos found.")
    if args.max_videos:
        videos = videos[:args.max_videos]

    # Output resolution follows the input unless overridden.
    if cfg.width is None or cfg.height is None:
        cfg.width, cfg.height = detect_canvas(videos)
        print(f"Auto-detected output resolution: {cfg.width}x{cfg.height}")
    else:
        print(f"Output resolution (forced): {cfg.width}x{cfg.height}")

    print(f"Found {len(videos)} video(s). Song: {args.song}")
    total = args.duration if args.duration else song_duration(args.song)
    s_dur = song_duration(args.song)
    print(f"Target montage length: {total:.1f}s")

    analyzer = FrameAnalyzer(cfg)

    cache_dir = os.path.join(args.outdir, "scan_cache")
    os.makedirs(cache_dir, exist_ok=True)

    # 1) scan + score every source, keep best smiling moments (Rule 1)
    all_candidates: List[Candidate] = []
    for n, path in enumerate(videos, 1):
        print(f"[{n}/{len(videos)}] scanning {os.path.basename(path)} ...", flush=True)
        moments, sampled, cached = scan_video_cached(path, analyzer, cfg, cache_dir)
        if cached:
            print("     (from scan cache)")
        kept = pick_moments_per_source(moments, cfg)
        if moments:
            max_smile = max(m.smile for m in moments)
            n_smile = sum(1 for m in moments if m.smile >= cfg.smile_threshold)
            n_sharp = sum(1 for m in moments if m.sharpness >= cfg.min_sharpness)
            print(f"     faces found in {len(moments)}/{sampled} sampled frame(s); "
                  f"max smile={max_smile:.2f}; "
                  f"pass smile>={cfg.smile_threshold:g}: {n_smile}; "
                  f"pass sharp>={cfg.min_sharpness:g}: {n_sharp}; "
                  f"kept {len(kept)}")
        else:
            print(f"     NO faces detected in {sampled} sampled frame(s)")
        all_candidates.extend(Candidate(m) for m in kept)

    if not all_candidates:
        sys.exit("No smiling moments passed the threshold. Try lowering --smile-threshold.")

    # 2) identify people so we can avoid consecutive repeats (Rule 2)
    people = cluster_identities(all_candidates, cfg.identity_distance_threshold)
    print(f"Detected ~{people} distinct people across {len(all_candidates)} moments.")
    if people == 1:
        print("  ! Only one person detected — Rule 2 cannot be satisfied; "
              "the montage may be shorter than the song.")

    # 3) beat slots (computed once, reused by the beatsync variant)
    beat_slots = None
    try:
        beat_slots = beat_slot_durations(args.song, total)
        print(f"Beat detection: {len(beat_slots)} beat-length slots.")
    except Exception as e:
        print(f"  ! beat detection unavailable ({e}). Install librosa for the beat-sync version.")

    # 4) decide which variants to build
    variants = []
    if args.only in (None, "flat"):
        variants.append(("flat", None))
    if args.only in (None, "beatsync"):
        if beat_slots:
            variants.append(("beatsync", beat_slots))
        elif args.only == "beatsync":
            sys.exit("Beat-sync requested but beat detection failed (install librosa).")
        else:
            print("  ! skipping beat-sync version (no beats available).")

    # 5) build each variant: sequence -> XML -> render
    for name, slots in variants:
        print(f"\n=== Variant: {name} ===")
        timeline = sequence_to_length(all_candidates, total, cfg, slots)
        if not timeline:
            print("  ! could not build a timeline; skipping.")
            continue
        built = timeline[-1].tl_start + timeline[-1].duration
        print(f"Timeline: {len(timeline)} clips, {built:.1f}s.")

        xml_out = os.path.join(args.outdir, f"event_montage_{name}.xml")
        mp4_out = os.path.join(args.outdir, f"event_montage_{name}.mp4")

        write_fcpxml(timeline, args.song, xml_out, cfg.fps, cfg.width, cfg.height,
                     total_duration=built, song_duration=s_dur,
                     sequence_name=f"Event Montage ({name})")
        print(f"Wrote editable Premiere XML -> {xml_out}")

        if args.no_render:
            print("Skipping render (--no-render).")
        else:
            from render import render_video
            print("Rendering MP4 (this can take a while) ...")
            render_video(timeline, args.song, mp4_out, cfg.width, cfg.height, cfg.fps, built)
            print(f"Wrote video -> {mp4_out}")

    print("\nDone.")


def parse_args():
    p = argparse.ArgumentParser(description="Build a smiling-moments event montage (beat + flat).")
    p.add_argument("--videos", nargs="+", required=True,
                   help="Folder of videos, or a list of video files.")
    p.add_argument("--song", required=True, help="Audio file for the soundtrack.")
    p.add_argument("--outdir", default="./montage_out", help="Output directory.")
    p.add_argument("--duration", type=float, default=None,
                   help="Override montage length in seconds (default = song length).")
    p.add_argument("--only", choices=["flat", "beatsync"], default=None,
                   help="Build just one variant (default: build both).")
    p.add_argument("--clip-len", dest="clip_len", type=float, default=None)
    p.add_argument("--smile-threshold", dest="smile_threshold", type=float, default=None)
    p.add_argument("--sample-interval", dest="sample_interval", type=float, default=None)
    p.add_argument("--identity-distance", dest="identity_distance_threshold",
                   type=float, default=None)
    p.add_argument("--detector", default=None,
                   help="Face detector: opencv | retinaface | mtcnn | ssd")
    p.add_argument("--analysis-max-width", dest="analysis_max_width", type=int, default=None,
                   help="Downscale frames to this width before analysis (default 960; "
                        "raise to 1920+ for 4K footage with small faces).")
    p.add_argument("--min-face", dest="min_face_px", type=int, default=None,
                   help="Ignore faces narrower than this many pixels (after downscale).")
    p.add_argument("--debug", action="store_true",
                   help="Print detector/embedding errors instead of swallowing them.")
    p.add_argument("--width", type=int, default=None, help="Force output width (default: from input).")
    p.add_argument("--height", type=int, default=None, help="Force output height (default: from input).")
    p.add_argument("--fps", type=int, default=None)
    p.add_argument("--no-render", action="store_true", help="Only write the Premiere XMLs.")
    p.add_argument("--max-videos", type=int, default=None, help="Process only the first N (testing).")
    return p.parse_args()


if __name__ == "__main__":
    build(parse_args())
