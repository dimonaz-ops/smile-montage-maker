# Smile Montage Maker

Turns a folder of event clips + one song into a highlight montage, automatically:

- finds the moments where people are **genuinely smiling**
- never shows the same person twice in a row
- cuts the montage to the **exact length of your song**
- makes two styles: fixed-length cuts, and cuts synced to the song's beats
- gives you a finished **MP4 video** *and* an editable **Premiere Pro timeline (XML)**

## One-time setup

1. Install Python from https://www.python.org/downloads/
   — during the install, **tick the box "Add python.exe to PATH"**.
2. Double-click **`setup.bat`** and wait for "Setup complete".

That's it. (The very first montage you build will also download the
face-detection models, ~220 MB, so stay online for that run.)

## Making a montage

1. Double-click **`run_montage_maker.bat`**.
2. Pick your **clips folder** and your **song**.
3. Press **Start** and wait. The window shows progress the whole way.

The output folder will contain:

| File | What it is |
|---|---|
| `event_montage_flat.mp4` | finished video, fixed-length cuts |
| `event_montage_beatsync.mp4` | finished video, cuts on the beat |
| `event_montage_*.xml` | the same timelines, editable — in Premiere: File → Import, then relink media to your clips folder when asked |

## Tips

- **Smile strictness** (0.1–0.9): higher = only the biggest smiles make the cut.
  If the log says too few moments were found, lower it and press Start again.
- **Rendering is the slow part.** Untick "Render MP4" to get just the editable
  XML in a couple of minutes; render later once you like the timeline.
- Re-runs are fast: the face analysis of each clip is cached (in
  `scan_cache` inside your output folder), so trying different settings
  doesn't redo the slow work.
- 4K clips and long clips make everything slower — a montage from ~50 clips
  takes a few hours to render on a typical laptop. Start it and go do a shoot.

## If something goes wrong

The log window shows what happened — the last few lines usually say why.
Common cases:

- **"NO faces detected" on every clip** — the footage may be extremely
  high-resolution or unusual; contact the person who gave you this tool.
- **Install problems** — re-run `setup.bat` and photograph the error.
