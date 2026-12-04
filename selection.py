"""
Turns scored frames into an ordered montage timeline while enforcing:
  Rule 1: only smiling moments are ever considered (filtered upstream + here).
  Rule 2: two consecutive clips never show the same person.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import List, Optional

import numpy as np


# ------------------------------------------------------------------ data types

@dataclass
class ScoredMoment:
    """One good frame found in a source video."""
    source: str
    time: float                 # timestamp (s) of the moment in the source
    smile: float                # 0..1
    sharpness: float
    embedding: Optional[np.ndarray]
    src_fps: float
    src_duration: float
    src_w: int
    src_h: int


@dataclass
class Candidate:
    moment: ScoredMoment
    person_id: int = -1

    @property
    def score(self) -> float:
        return self.moment.smile


@dataclass
class TimelineItem:
    source: str
    src_in: float               # in-point in the source (s)
    src_out: float              # out-point in the source (s)
    tl_start: float             # start on the montage timeline (s)
    person_id: int
    src_fps: float
    src_duration: float
    src_w: int
    src_h: int

    @property
    def duration(self) -> float:
        return self.src_out - self.src_in


# ------------------------------------------------------------------ helpers

def _cosine_distance(a: np.ndarray, b: np.ndarray) -> float:
    denom = (np.linalg.norm(a) * np.linalg.norm(b)) + 1e-8
    return 1.0 - float(np.dot(a, b) / denom)


def pick_moments_per_source(moments: List[ScoredMoment], cfg) -> List[ScoredMoment]:
    """Greedily keep the best-smiling, well-spaced moments within one source."""
    qualifying = [m for m in moments
                  if m.smile >= cfg.smile_threshold and m.sharpness >= cfg.min_sharpness]
    qualifying.sort(key=lambda m: m.smile, reverse=True)

    kept: List[ScoredMoment] = []
    for m in qualifying:
        if len(kept) >= cfg.max_candidates_per_source:
            break
        if all(abs(m.time - k.time) >= cfg.min_anchor_spacing for k in kept):
            kept.append(m)
    return kept


def cluster_identities(candidates: List[Candidate], threshold: float) -> int:
    """
    Greedy agglomerative clustering on face embeddings. Each candidate gets a
    person_id. Candidates without an embedding become their own singleton id.
    Returns the number of distinct people found.
    """
    reps: List[np.ndarray] = []   # one representative embedding per cluster
    next_id = 0

    for c in candidates:
        emb = c.moment.embedding
        if emb is None:
            c.person_id = next_id
            next_id += 1
            continue

        best_id, best_dist = -1, 1e9
        for cid, rep in enumerate(reps):
            if rep is None:
                continue
            d = _cosine_distance(emb, rep)
            if d < best_dist:
                best_dist, best_id = d, cid

        if best_id != -1 and best_dist < threshold:
            c.person_id = best_id
        else:
            c.person_id = len(reps)
            reps.append(emb)

    distinct = len({c.person_id for c in candidates})
    return distinct


def sequence_to_length(candidates: List[Candidate], total: float, cfg,
                       slot_durations: Optional[List[float]] = None) -> List[TimelineItem]:
    """
    Order candidates into a timeline of length `total`, never placing the same
    person back-to-back. Highest-smile candidates are preferred. If unique
    moments run out before the song ends, moments are reused (still never
    repeating a person consecutively).

    slot_durations: optional per-slot lengths (for beat sync). If None, every
    clip is cfg.clip_len long.
    """
    pool = sorted(candidates, key=lambda c: c.score, reverse=True)
    if not pool:
        return []

    timeline: List[TimelineItem] = []
    t = 0.0
    last_pid: Optional[int] = None
    slot = 0

    def next_slot_len() -> float:
        if slot_durations and slot < len(slot_durations):
            return slot_durations[slot]
        return cfg.clip_len

    def emit(c: Candidate, start: float, length: float):
        m = c.moment
        # centre the clip on the smiling moment, clamped to the source bounds
        half = length / 2.0
        src_in = m.time - half
        src_out = m.time + half
        if src_in < 0:
            src_in, src_out = 0.0, min(length, m.src_duration)
        if src_out > m.src_duration:
            src_out = m.src_duration
            src_in = max(0.0, src_out - length)
        timeline.append(TimelineItem(
            source=m.source, src_in=src_in, src_out=src_out, tl_start=start,
            person_id=c.person_id, src_fps=m.src_fps, src_duration=m.src_duration,
            src_w=m.src_w, src_h=m.src_h,
        ))

    # ---- pass 1: use each unique moment at most once ----
    remaining = list(pool)
    while t < total and remaining:
        pick = next((c for c in remaining if c.person_id != last_pid), None)
        if pick is None:
            break  # only same-person moments left in the unique pool
        remaining.remove(pick)
        length = min(next_slot_len(), total - t)
        emit(pick, t, length)
        t += length
        last_pid = pick.person_id
        slot += 1

    # ---- pass 2: reuse moments (cycling) to fill the rest of the song ----
    if t < total:
        idx, guard = 0, 0
        limit = len(pool) * 10000
        while t < total and guard < limit:
            guard += 1
            c = pool[idx % len(pool)]
            idx += 1
            if c.person_id == last_pid:
                continue
            length = min(next_slot_len(), total - t)
            emit(c, t, length)
            t += length
            last_pid = c.person_id
            slot += 1
            # If every remaining candidate shares last_pid we can't continue.
            if all(x.person_id == last_pid for x in pool):
                break

    return timeline
