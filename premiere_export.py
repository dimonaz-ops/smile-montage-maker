"""
Exports the timeline as Final Cut Pro 7 XML (xmeml v5).

Premiere Pro imports this directly (File > Import > pick the .xml) and rebuilds
a fully editable sequence: every cut is a real clip item you can trim, reorder,
add transitions to, etc., with the song on the audio track.

xmeml is the most reliable programmatic route into an editable Premiere
timeline; EDL/AAF are alternatives but carry less structure.
"""
from __future__ import annotations

import os
import pathlib
from typing import List
from xml.sax.saxutils import escape


def _s2f(sec: float, fps: int) -> int:
    return int(round(sec * fps))


def _path_to_url(p: str) -> str:
    uri = pathlib.Path(os.path.abspath(p)).as_uri()   # file:///C:/... or file:///home/...
    return uri.replace("file:///", "file://localhost/")


def _rate(fps: int) -> str:
    return f"<rate><timebase>{fps}</timebase><ntsc>FALSE</ntsc></rate>"


def write_fcpxml(timeline: List, song_path: str, out_xml: str,
                 fps: int, width: int, height: int, total_duration: float,
                 song_duration: float, sequence_name: str = "Event Montage") -> None:
    total_f = _s2f(total_duration, fps)
    song_f = _s2f(song_duration, fps)

    parts: List[str] = []
    parts.append('<?xml version="1.0" encoding="UTF-8"?>')
    parts.append('<!DOCTYPE xmeml>')
    parts.append('<xmeml version="5">')
    parts.append(f'  <sequence id="montage-seq">')
    parts.append(f'    <name>{escape(sequence_name)}</name>')
    parts.append(f'    <duration>{total_f}</duration>')
    parts.append(f'    {_rate(fps)}')
    parts.append('    <media>')

    # ---------------- video track ----------------
    parts.append('      <video>')
    parts.append('        <format><samplecharacteristics>')
    parts.append(f'          {_rate(fps)}<width>{width}</width><height>{height}</height>')
    parts.append('        </samplecharacteristics></format>')
    parts.append('        <track>')

    file_ids = {}   # source path -> file id (define file once, then reference)
    for i, it in enumerate(timeline):
        in_f = _s2f(it.src_in, fps)
        dur_f = max(1, _s2f(it.duration, fps))
        out_f = in_f + dur_f
        start_f = _s2f(it.tl_start, fps)
        end_f = start_f + dur_f
        name = escape(os.path.basename(it.source))

        parts.append(f'          <clipitem id="clip-{i}">')
        parts.append(f'            <name>{name}</name>')
        parts.append(f'            <duration>{_s2f(it.src_duration, fps)}</duration>')
        parts.append(f'            {_rate(fps)}')
        parts.append(f'            <start>{start_f}</start><end>{end_f}</end>')
        parts.append(f'            <in>{in_f}</in><out>{out_f}</out>')

        if it.source in file_ids:
            parts.append(f'            <file id="{file_ids[it.source]}"/>')
        else:
            fid = f'file-{len(file_ids)}'
            file_ids[it.source] = fid
            parts.append(f'            <file id="{fid}">')
            parts.append(f'              <name>{name}</name>')
            parts.append(f'              <pathurl>{escape(_path_to_url(it.source))}</pathurl>')
            parts.append(f'              {_rate(fps)}')
            parts.append(f'              <duration>{_s2f(it.src_duration, fps)}</duration>')
            parts.append('              <media><video><samplecharacteristics>')
            parts.append(f'                {_rate(fps)}<width>{it.src_w}</width><height>{it.src_h}</height>')
            parts.append('              </samplecharacteristics></video></media>')
            parts.append('            </file>')
        parts.append('          </clipitem>')

    parts.append('        </track>')
    parts.append('      </video>')

    # ---------------- audio track (the song) ----------------
    song_name = escape(os.path.basename(song_path))
    parts.append('      <audio>')
    parts.append('        <track>')
    parts.append('          <clipitem id="song-clip">')
    parts.append(f'            <name>{song_name}</name>')
    parts.append(f'            <duration>{song_f}</duration>')
    parts.append(f'            {_rate(fps)}')
    parts.append(f'            <start>0</start><end>{total_f}</end>')
    parts.append(f'            <in>0</in><out>{total_f}</out>')
    parts.append('            <file id="file-song">')
    parts.append(f'              <name>{song_name}</name>')
    parts.append(f'              <pathurl>{escape(_path_to_url(song_path))}</pathurl>')
    parts.append(f'              {_rate(fps)}')
    parts.append(f'              <duration>{song_f}</duration>')
    parts.append('              <media><audio><channelcount>2</channelcount></audio></media>')
    parts.append('            </file>')
    parts.append('          </clipitem>')
    parts.append('        </track>')
    parts.append('      </audio>')

    parts.append('    </media>')
    parts.append('  </sequence>')
    parts.append('</xmeml>')

    with open(out_xml, "w", encoding="utf-8") as fh:
        fh.write("\n".join(parts))
