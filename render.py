"""
Renders the timeline to an MP4 (H.264 / AAC) with the song as the soundtrack.

Memory-friendly strategy (weak hardware safe): each timeline item is rendered
to its own small segment file with only ONE source reader open at a time, then
the segments are losslessly concatenated with ffmpeg and the song is muxed in.
The old approach (all sources open at once inside one big composite) spawned
40+ concurrent 4K ffmpeg readers and died of resource exhaustion.

Clips of mixed resolution/orientation are scaled to fit the output canvas and
centred on black (no distortion).
"""
from __future__ import annotations

import os
import shutil
import subprocess
import tempfile
from typing import List


def _fit(clip, W, H, CompositeVideoClip):
    scale = min(W / clip.w, H / clip.h)
    resized = clip.resize((max(1, int(clip.w * scale)), max(1, int(clip.h * scale))))
    return (CompositeVideoClip([resized.set_position(("center", "center"))], size=(W, H))
            .set_duration(clip.duration))


def _ffmpeg_exe() -> str:
    import imageio_ffmpeg
    return imageio_ffmpeg.get_ffmpeg_exe()


def render_video(timeline: List, song_path: str, out_path: str,
                 width: int, height: int, fps: int, total_duration: float) -> None:
    from moviepy.editor import VideoFileClip, CompositeVideoClip

    tmpdir = tempfile.mkdtemp(prefix="montage_segs_")
    seg_paths: List[str] = []
    try:
        # 1) render every timeline item as its own segment, one reader at a time
        for i, it in enumerate(timeline):
            print(f"  segment {i + 1}/{len(timeline)} "
                  f"({os.path.basename(it.source)} @ {it.src_in:.2f}s)", flush=True)
            try:
                base = VideoFileClip(it.source)
            except Exception as e:
                print(f"  ! skipping unreadable source {it.source}: {e}", flush=True)
                continue
            try:
                out = min(it.src_out, base.duration)
                seg = _fit(base.subclip(it.src_in, out), width, height,
                           CompositeVideoClip)
                sp = os.path.join(tmpdir, f"seg{i:04d}.mp4")
                seg.write_videofile(sp, fps=fps, codec="libx264",
                                    preset="veryfast", audio=False,
                                    threads=2, verbose=False, logger=None)
                seg_paths.append(sp)
            finally:
                base.close()

        if not seg_paths:
            raise RuntimeError("No clips could be rendered.")

        ffmpeg = _ffmpeg_exe()

        # 2) lossless concat of the segments (identical encoding parameters)
        listfile = os.path.join(tmpdir, "segments.txt")
        with open(listfile, "w", encoding="utf-8") as f:
            for sp in seg_paths:
                f.write("file '" + sp.replace("'", "'\\''") + "'\n")
        concat_path = os.path.join(tmpdir, "concat.mp4")
        subprocess.run([ffmpeg, "-y", "-f", "concat", "-safe", "0",
                        "-i", listfile, "-c", "copy", concat_path],
                       check=True, capture_output=True)

        # 3) mux the song in, trimmed to the montage length
        print("  muxing audio ...", flush=True)
        subprocess.run([ffmpeg, "-y", "-i", concat_path, "-i", song_path,
                        "-map", "0:v:0", "-map", "1:a:0",
                        "-c:v", "copy", "-c:a", "aac", "-b:a", "192k",
                        "-t", f"{total_duration:.3f}", out_path],
                       check=True, capture_output=True)
    finally:
        shutil.rmtree(tmpdir, ignore_errors=True)
