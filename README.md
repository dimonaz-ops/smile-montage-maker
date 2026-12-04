# Smile Montage Maker

Automatic video editing for events: give it a folder of clips and a song, and it
builds a montage the **length of the song** from the **best smiling moments**,
never showing the **same person twice in a row**.

Each run produces up to **two variants**, each as an editable Premiere timeline
(XML) and a rendered MP4:

- `event_montage_flat.xml` / `.mp4`: fixed clip length
- `event_montage_beatsync.xml` / `.mp4`: clips cut on the song's beats

The `.xml` files are Final Cut Pro 7 / Premiere Pro timelines where every cut is
a real, trimmable clip with the song on the audio track.

## The two rules

1. **Smiling**: every sampled frame is scored by the dominant face's "happy"
   emotion (DeepFace). Only moments above `--smile-threshold` are used, ranked
   so the biggest smiles come first.
2. **No consecutive repeats**: each moment's face gets an identity embedding
   (Facenet). Embeddings are clustered into people, and the sequencer never
   places the same person in two adjacent clips.

## Install (Windows)

1. Install Python 3.10+ from https://www.python.org/downloads/ and tick
   **"Add python.exe to PATH"**.
2. Double-click `setup.bat` (or run `pip install -r requirements.txt`).

FFmpeg comes bundled through `imageio-ffmpeg`. The first run downloads about
220 MB of face-model weights, so it needs internet once.

## Use the app

Double-click `run_montage_maker.bat` (or run `python montage_gui.py`), pick a
clips folder and a song, and press **Start**. The window shows progress for
both phases (finding smiles, then rendering), and has a Cancel button.
Non-technical users: see [README_PHOTOGRAPHER.md](README_PHOTOGRAPHER.md).

## Use the command line

```bash
# folder of clips -> builds BOTH flat and beat-synced versions
python montage.py --videos ./clips --song ./song.mp3 --outdir ./out

# XML only (skip the slow render), great for a first pass
python montage.py --videos ./clips --song song.mp3 --outdir ./out --no-render

# just the beat-synced version, rendered at Full HD
python montage.py --videos ./clips --song song.mp3 --outdir ./out --only beatsync --width 1920 --height 1080

# quick low-res preview of the first 10 seconds
python montage.py --videos ./clips --song song.mp3 --outdir ./preview --duration 10 --width 640 --height 360
```

By default the output resolution matches the most common resolution among
your clips. Clips that don't match are scaled to fit and centred on black,
never stretched.

## Open the timeline in Premiere

File → Import → pick the `.xml`. The XML stores absolute paths from the machine
that built it, so on another computer Premiere shows the media as offline:
right-click → **Link Media**, point it at one clip in your clips folder, and
Premiere relinks the rest by filename. The song must be available too.

## Tuning

All knobs live in `config.py`; most are also CLI flags.

| Flag | Effect |
|------|--------|
| `--smile-threshold` (0 to 1) | Higher keeps only big smiles. Lower it if too few moments are kept. |
| `--clip-len` | Seconds shown per moment in the flat variant. |
| `--sample-interval` | Analyse one frame every N seconds. Lower is more thorough but slower. |
| `--identity-distance` | Lower is stricter about who counts as the "same person". |
| `--detector` | `retinaface` (default, accurate) or `opencv`/`ssd` (faster, misses small faces). |
| `--analysis-max-width` | Frames are downscaled to this width before face detection (default 1920). |
| `--min-face` | Ignore faces narrower than this many pixels after downscaling (default 24). |
| `--duration` | Force a length instead of the song's. |
| `--max-videos` | Only use the first N clips. |
| `--debug` | Print detector errors instead of skipping them silently. |

Each clip prints a diagnostic line, for example
`faces found in 9/9 sampled frame(s); max smile=1.00; pass smile>=0.5: 6; kept 4`,
so you can see whether a clip was dropped for having no faces, low smiles, or
blur.

## Performance notes

- **Scan cache**: face analysis is cached per clip in `<outdir>/scan_cache`.
  Re-running with a different smile threshold, variant or resolution skips the
  slow analysis entirely, and an interrupted run resumes where it stopped.
- **Rendering** goes one clip at a time and joins the pieces with FFmpeg, so
  memory stays flat even with dozens of 4K sources. It is still the slow part:
  expect hours for a full-length montage from 4K footage on a laptop.
- **4K footage**: keep `--analysis-max-width` at 1920 or above. At 960, faces
  in 4K frames shrink below the detector's minimum and nothing is found.

## Limitations

- Smile and identity detection are heuristic; review the XML timeline before
  the final render.
- If only one person is detected, rule 2 can't be satisfied and the montage may
  be shorter than the song.
- `analysis.py` (`FrameAnalyzer.analyze`) is the single place to swap the
  face/smile/identity backend, for example MediaPipe blendshapes plus
  InsightFace, without touching the rest of the pipeline.

## Project layout

| File | Role |
|------|------|
| `montage.py` | CLI entry point and pipeline orchestration |
| `montage_gui.py` | Tkinter desktop app wrapping the CLI |
| `analysis.py` | Face detection, smile score, identity embedding |
| `selection.py` | Moment picking, people clustering, sequencing |
| `premiere_export.py` | FCP7/Premiere XML writer |
| `render.py` | MP4 renderer |
| `config.py` | All defaults |
