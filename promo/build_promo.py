"""
Builds a 15s GOLD AI promo:
  0.0 -  7.0s : five top-smile moments cut straight from the 4K sources,
                cross-dissolved.
  7.0 - 15.0s : explainer - the real 83-file clip list being scanned, then
                three cards on what the pipeline does.
Audio for the whole 15s comes from the finished montage (yPe44FSatqfzVFk4B-tbBQ.mp4).

The five moments are the highest-scoring smiles in out/event_montage_beatsync.xml
(selection.py sorts the candidate pool by smile score, so the earliest timeline
items are the best ones) and each comes from a different source / person.

Run:  python promo/build_promo.py
"""
from __future__ import annotations

import subprocess
import sys
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parent.parent
CLIPS = ROOT / "clips"
OUT = ROOT / "promo"
WORK = OUT / "_work"
MONTAGE = ROOT / "yPe44FSatqfzVFk4B-tbBQ.mp4"   # audio bed
CLIP_LIST = OUT / "clip_list.txt"

W, H, FPS = 1920, 1080, 30

# The 7s is lifted straight out of the finished montage. Starting at 3.03s the
# beat-synced timeline runs ~1s per shot, so this window holds 7 scene changes
# and they are the highest-smile picks the selector made (selection.py sorts the
# candidate pool by smile score, so the earliest timeline items are the best).
REEL_IN = 3.03
REEL_LEN = 7.0
HEAD_FADE = 0.30         # fade up from black
TAIL_FADE = 0.30         # fade the footage to black before the cards
CARDS_LEN = 8.0
TOTAL = 15.0

# ---------------------------------------------------------------- brand

BG = (11, 11, 13)
INK = (245, 242, 236)
DIM = (92, 90, 96)
GOLD = (212, 175, 55)
GOLD_HI = (240, 199, 94)

SCAN_LEN = 3.2                        # the file-scan scene
CARD_LEN = (CARDS_LEN - SCAN_LEN) / 3  # three cards after it

CARDS = [
    ("It found every real smile.",   "AND NEVER THE SAME FACE TWICE"),
    ("Then cut them to the music.",  "3:43 FILM  \u00b7  230 CUTS  \u00b7  ON THE BEAT"),
    ("GOLD AI",                      "AI VIDEO EDITING"),
]

FONT_DIR = Path("C:/Windows/Fonts")


def _font(names, size):
    for n in names:
        p = FONT_DIR / n
        if p.exists():
            return ImageFont.truetype(str(p), size)
    return ImageFont.load_default()


F_HEAD = _font(["segoeuisl.ttf", "segoeui.ttf", "calibri.ttf", "arial.ttf"], 74)
F_SCAN = _font(["segoeuisl.ttf", "segoeui.ttf", "calibri.ttf", "arial.ttf"], 52)
F_BRAND = _font(["segoeuib.ttf", "arialbd.ttf", "calibrib.ttf"], 128)
F_SUB = _font(["segoeui.ttf", "calibri.ttf", "arial.ttf"], 28)
F_MONO = _font(["consola.ttf", "cour.ttf"], 19)
F_MONO_B = _font(["consolab.ttf", "courbd.ttf"], 19)


def run(cmd):
    print("+", " ".join(str(c) for c in cmd[:6]), "...")
    r = subprocess.run(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
    if r.returncode != 0:
        sys.exit(r.stderr.decode("utf-8", "ignore")[-2500:])


def probe_duration(path: Path) -> float:
    out = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration",
         "-of", "csv=p=0", str(path)],
        check=True, capture_output=True, text=True).stdout.strip()
    return float(out)


def load_clip_list():
    """[(filename, size_bytes)] for the 83 source clips."""
    if CLIP_LIST.exists():
        rows = []
        for line in CLIP_LIST.read_text(encoding="utf-8-sig").splitlines():
            if "|" in line:
                n, s = line.rsplit("|", 1)
                rows.append((n.strip(), int(s)))
        if rows:
            return rows
    return [(p.name, p.stat().st_size) for p in sorted(CLIPS.glob("*.MP4"))]


FILES = load_clip_list()


# ---------------------------------------------------------------- part A: smiles

def build_smile_reel() -> Path:
    """Lift the 7s scene-change window straight out of the finished montage."""
    done = WORK / "part_a.mp4"
    run(["ffmpeg", "-y", "-ss", f"{REEL_IN:.3f}", "-i", str(MONTAGE),
         "-t", f"{REEL_LEN:.3f}", "-an",
         "-vf", (f"scale={W}:{H}:flags=lanczos,fps={FPS},format=yuv420p,"
                 f"fade=t=in:st=0:d={HEAD_FADE},"
                 f"fade=t=out:st={REEL_LEN - TAIL_FADE:.3f}:d={TAIL_FADE}"),
         "-c:v", "libx264", "-crf", "16", "-preset", "medium", str(done)])
    return done


# ---------------------------------------------------------------- drawing helpers

def _text_ls(draw, xy, text, font, fill, spacing=0):
    x, y = xy
    for ch in text:
        draw.text((x, y), ch, font=font, fill=fill)
        x += draw.textlength(ch, font=font) + spacing


def _width_ls(draw, text, font, spacing=0):
    if not text:
        return 0
    return sum(draw.textlength(c, font=font) for c in text) + spacing * (len(text) - 1)


def _ease_out(t):
    return 1 - (1 - t) ** 3


_BG_CACHE = None


def _background():
    """Warm vignette. Built once, copied per frame."""
    global _BG_CACHE
    if _BG_CACHE is None:
        glow = Image.new("RGB", (W, H), BG)
        gd = ImageDraw.Draw(glow)
        for r in range(760, 0, -40):
            k = 1 - r / 760.0
            c = (int(BG[0] + 26 * k * k), int(BG[1] + 20 * k * k), int(BG[2] + 8 * k * k))
            gd.ellipse([W // 2 - r * 2, H // 2 - r, W // 2 + r * 2, H // 2 + r], fill=c)
        _BG_CACHE = glow
    return _BG_CACHE.copy()


def _mix(c, a):
    return tuple(int(BG[i] + (c[i] - BG[i]) * a) for i in range(3))


# ---------------------------------------------------------------- scene 1: file scan

COLS, ROWS = 3, 28
COL_X = (196, 760, 1324)
GRID_Y0, ROW_H = 214, 25


def render_scan_frame(t: float) -> Image.Image:
    """The 83 real filenames, with a gold scan line sweeping through them."""
    img = _background()
    d = ImageDraw.Draw(img)

    fade_in = 0.30
    a = _ease_out(min(1.0, t / fade_in))
    if t > SCAN_LEN - 0.18:
        a *= max(0.0, (SCAN_LEN - t) / 0.18)

    # the sweep runs from just above the grid to just below it
    sweep_start, sweep_end = 0.35, SCAN_LEN - 0.55
    prog = min(1.0, max(0.0, (t - sweep_start) / (sweep_end - sweep_start)))
    scan_y = GRID_Y0 - 18 + prog * (ROWS * ROW_H + 36)

    head = "AI watched all 83 clips."
    wtxt = d.textlength(head, font=F_SCAN)
    d.text(((W - wtxt) / 2, 104), head, font=F_SCAN, fill=_mix(INK, a))

    done_count = 0
    for i, (name, size) in enumerate(FILES):
        col, row = i // ROWS, i % ROWS
        if col >= COLS:
            break
        x = COL_X[col]
        y = GRID_Y0 + row * ROW_H
        passed = y + ROW_H * 0.5 <= scan_y
        if passed:
            done_count += 1

        label = name.replace("20251230_", "")
        if passed:
            # drawn tick (Consolas has no U+2713 glyph)
            cy = y + 12
            d.line([(x + 2, cy), (x + 6, cy + 5)], fill=_mix(GOLD, a), width=2)
            d.line([(x + 6, cy + 5), (x + 14, cy - 5)], fill=_mix(GOLD, a), width=2)
            d.text((x + 26, y), label, font=F_MONO, fill=_mix((196, 178, 132), a))
            d.text((x + 200, y), f"{size / 1e6:6.1f} MB", font=F_MONO,
                   fill=_mix((120, 106, 76), a))
        else:
            d.text((x + 26, y), label, font=F_MONO, fill=_mix(DIM, a * 0.75))
            d.text((x + 200, y), f"{size / 1e6:6.1f} MB", font=F_MONO,
                   fill=_mix((58, 57, 62), a))

    # the scan line itself
    if 0.0 < prog < 1.0:
        gx0, gx1 = COL_X[0] - 34, COL_X[2] + 330
        for k, off in enumerate((0, 1, 2)):
            fade = (1 - k / 3.0) * a
            d.rectangle([gx0, scan_y + off, gx1, scan_y + off + 1], fill=_mix(GOLD_HI, fade))
        for k in range(1, 9):          # soft trail above the line
            yy = scan_y - k * 3
            if yy > GRID_Y0 - 20:
                d.rectangle([gx0, yy, gx1, yy + 1],
                            fill=_mix(GOLD, a * 0.16 * (1 - k / 9.0)))

    counter = f"{done_count:03d} / {len(FILES):03d}"
    _text_ls(d, (COL_X[2] + 150, 150), counter, F_SUB, _mix(GOLD_HI, a), 3)

    sub = "8.1 GB  \u00b7  4K  \u00b7  FRAME BY FRAME"
    ws = _width_ls(d, sub, F_SUB, 5)
    _text_ls(d, ((W - ws) / 2, 962), sub, F_SUB, _mix(GOLD, a), 5)
    return img


# ---------------------------------------------------------------- scenes 2-4: cards

def render_card_frame(idx: int, t: float) -> Image.Image:
    head, sub = CARDS[idx]
    is_brand = (idx == len(CARDS) - 1)

    img = _background()
    d = ImageDraw.Draw(img)

    fade_in, fade_out = 0.26, 0.20
    if t < fade_in:
        a = _ease_out(t / fade_in)
    elif t > CARD_LEN - fade_out and not is_brand:
        a = max(0.0, (CARD_LEN - t) / fade_out)
    else:
        a = 1.0
    rise = (1 - _ease_out(min(1.0, t / fade_in))) * 26 - (t / CARD_LEN) * 6

    if is_brand:
        gap = 14
        wtxt = _width_ls(d, head, F_BRAND, gap)
        y = H / 2 - 108 + rise
        _text_ls(d, ((W - wtxt) / 2, y), head, F_BRAND, _mix(GOLD_HI, a), gap)
        rw = wtxt * 0.55 * a
        ry = y + 168
        d.rectangle([(W - rw) / 2, ry, (W + rw) / 2, ry + 3], fill=_mix(GOLD, a))
        ws = _width_ls(d, sub, F_SUB, 5)
        _text_ls(d, ((W - ws) / 2, ry + 34), sub, F_SUB, _mix((176, 170, 158), a), 5)
    else:
        y = H / 2 - 62 + rise
        wtxt = d.textlength(head, font=F_HEAD)
        d.text(((W - wtxt) / 2, y), head, font=F_HEAD, fill=_mix(INK, a))
        ws = _width_ls(d, sub, F_SUB, 5)
        ty = y + 116
        d.rectangle([(W - ws) / 2 - 42, ty + 16, (W - ws) / 2 - 18, ty + 18],
                    fill=_mix(GOLD, a))
        _text_ls(d, ((W - ws) / 2, ty), sub, F_SUB, _mix(GOLD, a), 5)
    return img


def render_explainer_frame(f: int, total: int) -> Image.Image:
    t = f / FPS
    if t < SCAN_LEN:
        img = render_scan_frame(t)
    else:
        ct = t - SCAN_LEN
        idx = min(int(ct // CARD_LEN), len(CARDS) - 1)
        img = render_card_frame(idx, ct - idx * CARD_LEN)
    # 8-second progress hairline across the whole explainer
    d = ImageDraw.Draw(img)
    d.rectangle([0, H - 4, W, H - 2], fill=(26, 25, 28))
    d.rectangle([0, H - 4, int(W * (f / (total - 1))), H - 2], fill=GOLD)
    return img


def build_explainer() -> Path:
    dst = WORK / "part_b.mp4"
    total = int(round(CARDS_LEN * FPS))
    cmd = ["ffmpeg", "-y",
           "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}",
           "-r", str(FPS), "-i", "-", "-an",
           "-c:v", "libx264", "-crf", "16", "-preset", "medium",
           "-pix_fmt", "yuv420p", str(dst)]
    print("+ rendering", total, "explainer frames")
    p = subprocess.Popen(cmd, stdin=subprocess.PIPE,
                         stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
    for f in range(total):
        p.stdin.write(render_explainer_frame(f, total).tobytes())
        if f % 30 == 0:
            print(f"  frame {f}/{total}", flush=True)
    p.stdin.close()
    err = p.stderr.read().decode("utf-8", "ignore")
    if p.wait() != 0:
        sys.exit("ffmpeg failed on the explainer:\n" + err[-2000:])
    return dst


# ---------------------------------------------------------------- assemble

def main():
    WORK.mkdir(parents=True, exist_ok=True)
    if not MONTAGE.exists():
        sys.exit(f"missing audio source: {MONTAGE}")

    a = build_smile_reel()
    b = build_explainer()

    final = OUT / "goldai_promo_15s.mp4"
    run(["ffmpeg", "-y",
         "-i", str(a), "-i", str(b), "-i", str(MONTAGE),
         "-filter_complex",
         f"[0:v][1:v]concat=n=2:v=1:a=0[v];"
         # audio starts where the picture does, so the 7s stays beat-locked and
         # the music simply carries on under the explainer
         f"[2:a]atrim={REEL_IN}:{REEL_IN + TOTAL},asetpts=PTS-STARTPTS,"
         f"afade=t=in:st=0:d=0.35,afade=t=out:st={TOTAL - 1.2}:d=1.2[a]",
         "-map", "[v]", "-map", "[a]",
         "-c:v", "libx264", "-crf", "18", "-preset", "medium",
         "-pix_fmt", "yuv420p", "-profile:v", "high", "-level", "4.1",
         "-c:a", "aac", "-b:a", "192k", "-ar", "48000",
         "-movflags", "+faststart", "-t", f"{TOTAL}", str(final)])

    print("\nwrote", final)
    print(subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration,size",
         "-of", "default=noprint_wrappers=1", str(final)],
        capture_output=True, text=True).stdout)


if __name__ == "__main__":
    main()
