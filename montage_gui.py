#!/usr/bin/env python3
"""
Smile Montage Maker — simple GUI for the event-montage pipeline.

Pick a folder of clips and a song, press Start. The heavy lifting runs in a
separate process (montage.py), so the window stays responsive and Cancel
really cancels. Output: editable Premiere XML timeline(s) and optionally
rendered MP4(s).
"""
from __future__ import annotations

import os
import queue
import re
import subprocess
import sys
import threading
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

APP_DIR = os.path.dirname(os.path.abspath(__file__))

SCAN_RE = re.compile(r"^\[(\d+)/(\d+)\] scanning")
SEG_RE = re.compile(r"segment (\d+)/(\d+)")

RESOLUTIONS = {
    "Match source (native)": None,
    "Full HD (1920×1080)": (1920, 1080),
    "HD (1280×720)": (1280, 720),
}
VARIANTS = {
    "Both versions": None,
    "Fixed-length cuts only": "flat",
    "Beat-synced cuts only": "beatsync",
}


class App:
    def __init__(self, root: tk.Tk):
        self.root = root
        self.proc: subprocess.Popen | None = None
        self.q: queue.Queue[str] = queue.Queue()

        root.title("Smile Montage Maker")
        root.geometry("720x560")
        root.minsize(640, 480)

        pad = {"padx": 8, "pady": 4}
        frm = ttk.Frame(root)
        frm.pack(fill="both", expand=True, padx=10, pady=10)
        frm.columnconfigure(1, weight=1)

        # --- inputs ---
        self.clips_var = tk.StringVar()
        self.song_var = tk.StringVar()
        self.out_var = tk.StringVar()

        ttk.Label(frm, text="Clips folder:").grid(row=0, column=0, sticky="w", **pad)
        ttk.Entry(frm, textvariable=self.clips_var).grid(row=0, column=1, sticky="ew", **pad)
        ttk.Button(frm, text="Browse…", command=self.pick_clips).grid(row=0, column=2, **pad)

        ttk.Label(frm, text="Song (audio file):").grid(row=1, column=0, sticky="w", **pad)
        ttk.Entry(frm, textvariable=self.song_var).grid(row=1, column=1, sticky="ew", **pad)
        ttk.Button(frm, text="Browse…", command=self.pick_song).grid(row=1, column=2, **pad)

        ttk.Label(frm, text="Output folder:").grid(row=2, column=0, sticky="w", **pad)
        ttk.Entry(frm, textvariable=self.out_var).grid(row=2, column=1, sticky="ew", **pad)
        ttk.Button(frm, text="Browse…", command=self.pick_out).grid(row=2, column=2, **pad)

        # --- options ---
        opts = ttk.LabelFrame(frm, text="Options")
        opts.grid(row=3, column=0, columnspan=3, sticky="ew", **pad)
        for c in range(4):
            opts.columnconfigure(c, weight=1)

        ttk.Label(opts, text="Version:").grid(row=0, column=0, sticky="w", **pad)
        self.variant_var = tk.StringVar(value="Both versions")
        ttk.Combobox(opts, textvariable=self.variant_var, state="readonly",
                     values=list(VARIANTS)).grid(row=0, column=1, sticky="ew", **pad)

        ttk.Label(opts, text="Resolution:").grid(row=0, column=2, sticky="w", **pad)
        self.res_var = tk.StringVar(value="Full HD (1920×1080)")
        ttk.Combobox(opts, textvariable=self.res_var, state="readonly",
                     values=list(RESOLUTIONS)).grid(row=0, column=3, sticky="ew", **pad)

        ttk.Label(opts, text="Smile strictness:").grid(row=1, column=0, sticky="w", **pad)
        self.smile_var = tk.DoubleVar(value=0.5)
        smile_row = ttk.Frame(opts)
        smile_row.grid(row=1, column=1, columnspan=2, sticky="ew", **pad)
        smile_row.columnconfigure(0, weight=1)
        self.smile_label = ttk.Label(smile_row, text="0.50", width=5)
        ttk.Scale(smile_row, from_=0.1, to=0.9, variable=self.smile_var,
                  command=lambda v: self.smile_label.config(text=f"{float(v):.2f}")
                  ).grid(row=0, column=0, sticky="ew")
        self.smile_label.grid(row=0, column=1, padx=(6, 0))

        self.render_var = tk.BooleanVar(value=True)
        ttk.Checkbutton(opts, text="Render MP4 video (slow; untick for XML only)",
                        variable=self.render_var).grid(row=1, column=3, sticky="w", **pad)

        # --- progress ---
        self.phase_var = tk.StringVar(value="Ready.")
        ttk.Label(frm, textvariable=self.phase_var).grid(row=4, column=0, columnspan=3,
                                                         sticky="w", **pad)
        self.bar = ttk.Progressbar(frm, maximum=100.0)
        self.bar.grid(row=5, column=0, columnspan=3, sticky="ew", **pad)

        self.log = tk.Text(frm, height=12, state="disabled", wrap="none",
                           font=("Consolas", 9))
        self.log.grid(row=6, column=0, columnspan=3, sticky="nsew", **pad)
        frm.rowconfigure(6, weight=1)

        # --- buttons ---
        btns = ttk.Frame(frm)
        btns.grid(row=7, column=0, columnspan=3, sticky="e", **pad)
        self.start_btn = ttk.Button(btns, text="Start", command=self.start)
        self.cancel_btn = ttk.Button(btns, text="Cancel", command=self.cancel,
                                     state="disabled")
        self.open_btn = ttk.Button(btns, text="Open output folder",
                                   command=self.open_out, state="disabled")
        self.open_btn.pack(side="left", padx=4)
        self.cancel_btn.pack(side="left", padx=4)
        self.start_btn.pack(side="left", padx=4)

        root.protocol("WM_DELETE_WINDOW", self.on_close)
        self.poll()

    # ---------------------------------------------------------------- pickers
    def pick_clips(self):
        d = filedialog.askdirectory(title="Choose the folder with your video clips")
        if d:
            self.clips_var.set(d)
            if not self.out_var.get():
                self.out_var.set(os.path.join(d, "montage_out"))

    def pick_song(self):
        f = filedialog.askopenfilename(title="Choose the song", filetypes=[
            ("Audio", "*.mp3 *.wav *.m4a *.aac *.flac *.ogg"), ("All files", "*.*")])
        if f:
            self.song_var.set(f)

    def pick_out(self):
        d = filedialog.askdirectory(title="Choose the output folder")
        if d:
            self.out_var.set(d)

    def open_out(self):
        out = self.out_var.get()
        if out and os.path.isdir(out):
            os.startfile(out)

    # ---------------------------------------------------------------- run
    def start(self):
        clips, song, out = self.clips_var.get(), self.song_var.get(), self.out_var.get()
        if not os.path.isdir(clips):
            messagebox.showerror("Missing input", "Please choose a folder with video clips.")
            return
        if not os.path.isfile(song):
            messagebox.showerror("Missing input", "Please choose the song (an audio file).")
            return
        if not out:
            out = os.path.join(clips, "montage_out")
            self.out_var.set(out)

        cmd = [sys.executable, "-u", os.path.join(APP_DIR, "montage.py"),
               "--videos", clips, "--song", song, "--outdir", out,
               "--smile-threshold", f"{self.smile_var.get():.2f}"]
        variant = VARIANTS[self.variant_var.get()]
        if variant:
            cmd += ["--only", variant]
        res = RESOLUTIONS[self.res_var.get()]
        if res:
            cmd += ["--width", str(res[0]), "--height", str(res[1])]
        if not self.render_var.get():
            cmd += ["--no-render"]

        self.log_clear()
        self.log_line("Starting… the first run downloads face-detection models "
                      "(~220 MB), so it needs internet and a few extra minutes.\n")
        flags = subprocess.CREATE_NO_WINDOW if hasattr(subprocess, "CREATE_NO_WINDOW") else 0
        try:
            self.proc = subprocess.Popen(
                cmd, cwd=APP_DIR, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                text=True, encoding="utf-8", errors="replace", creationflags=flags)
        except Exception as e:
            messagebox.showerror("Could not start", str(e))
            return

        threading.Thread(target=self.reader, daemon=True).start()
        self.start_btn.config(state="disabled")
        self.cancel_btn.config(state="normal")
        self.open_btn.config(state="disabled")
        self.phase_var.set("Working…")
        self.bar.config(value=0)

    def reader(self):
        assert self.proc and self.proc.stdout
        for line in self.proc.stdout:
            self.q.put(line)
        self.q.put(f"__EXIT__{self.proc.wait()}")

    def cancel(self):
        if self.proc and self.proc.poll() is None:
            subprocess.run(["taskkill", "/F", "/T", "/PID", str(self.proc.pid)],
                           capture_output=True)
            self.log_line("\nCancelled.\n")
            self.phase_var.set("Cancelled.")

    def on_close(self):
        if self.proc and self.proc.poll() is None:
            if not messagebox.askyesno("Quit", "A montage is still building. "
                                       "Cancel it and quit?"):
                return
            self.cancel()
        self.root.destroy()

    # ---------------------------------------------------------------- polling
    def poll(self):
        try:
            while True:
                line = self.q.get_nowait()
                if line.startswith("__EXIT__"):
                    self.finished(int(line[8:]))
                else:
                    self.progress(line)
                    self.log_line(line)
        except queue.Empty:
            pass
        self.root.after(100, self.poll)

    def progress(self, line: str):
        m = SCAN_RE.match(line)
        if m:
            n, total = int(m.group(1)), int(m.group(2))
            self.phase_var.set(f"Step 1/2 — finding smiles: clip {n} of {total}")
            self.bar.config(value=100.0 * n / max(1, total))
            return
        m = SEG_RE.search(line)
        if m:
            n, total = int(m.group(1)), int(m.group(2))
            self.phase_var.set(f"Step 2/2 — rendering video: clip {n} of {total}")
            self.bar.config(value=100.0 * n / max(1, total))
            return
        if "muxing audio" in line:
            self.phase_var.set("Step 2/2 — adding the song…")
        elif "Wrote editable Premiere XML" in line:
            self.phase_var.set("Timeline exported.")

    def finished(self, code: int):
        self.proc = None
        self.start_btn.config(state="normal")
        self.cancel_btn.config(state="disabled")
        self.open_btn.config(state="normal")
        if code == 0:
            self.bar.config(value=100)
            self.phase_var.set("Done!")
            messagebox.showinfo("Done", "Your montage is ready.\n\n"
                                f"Files are in:\n{self.out_var.get()}")
        elif self.phase_var.get() != "Cancelled.":
            self.phase_var.set("Failed — see the log above.")
            messagebox.showerror("Something went wrong",
                                 "The build did not finish. Scroll the log for "
                                 "the red flags — the last lines usually say why.")

    # ---------------------------------------------------------------- log
    def log_line(self, s: str):
        self.log.config(state="normal")
        self.log.insert("end", s if s.endswith("\n") else s + "\n")
        self.log.see("end")
        self.log.config(state="disabled")

    def log_clear(self):
        self.log.config(state="normal")
        self.log.delete("1.0", "end")
        self.log.config(state="disabled")


def main():
    root = tk.Tk()
    try:
        from ctypes import windll
        windll.shcore.SetProcessDpiAwareness(1)   # crisp text on HiDPI screens
    except Exception:
        pass
    App(root)
    root.mainloop()


if __name__ == "__main__":
    main()
