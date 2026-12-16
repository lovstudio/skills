"""Shared timeline: shot boundaries, sound cues and narration anchors used by render and audio."""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np

SLOW = 0.14  # pen speed during the zoom shot, relative to the rest of that stage


def smooth(x):
    x = np.clip(x, 0.0, 1.0)
    return x * x * (3 - 2 * x)


def ramp(t, a, b):
    return float(smooth((t - a) / (b - a))) if b > a else float(t >= a)


@dataclass
class Timeline:
    stages: list
    stage_seconds: list
    intro: float = 4.2
    reveal: float = 6.5
    cta: float = 0.0            # 0 = no call-to-action card
    zoom_stage: int | None = None
    zoom: float = 4.2

    def __post_init__(self):
        starts = np.cumsum([self.intro] + list(self.stage_seconds))
        self.stage_start = [float(v) for v in starts[:-1]]
        self.draw_end = float(starts[-1])
        if self.zoom_stage is not None:
            d = self.stage_seconds[self.zoom_stage]
            self._zoom_rel = (1.0, d - 1.0)
            tau = np.linspace(0, d, 2001)
            w0, w1 = self._zoom_rel
            speed = 1 - (1 - SLOW) * (smooth((tau - w0) / 0.6) * (1 - smooth((tau - (w1 - 0.6)) / 0.6)))
            cum = np.concatenate([[0], np.cumsum((speed[1:] + speed[:-1]) / 2 * np.diff(tau))])
            self._warp = (tau, cum / cum[-1])

    @property
    def cta_start(self):
        return self.draw_end + self.reveal

    @property
    def duration(self):
        return self.cta_start + self.cta

    def stage_at(self, sec):
        """Index of the drawing stage at `sec`; -1 during the intro, len(stages) after drawing."""
        if sec < self.intro:
            return -1
        if sec >= self.draw_end:
            return len(self.stages)
        return int(np.searchsorted(self.stage_start, sec, side="right")) - 1

    def progress(self, k, sec):
        """Fraction of stage k's single turn completed at `sec` (slowed inside the zoom shot)."""
        tau = min(max(sec - self.stage_start[k], 0.0), self.stage_seconds[k])
        if k == self.zoom_stage:
            return float(np.interp(tau, *self._warp))
        return tau / self.stage_seconds[k]

    def zoom_env(self, sec):
        if self.zoom_stage is None:
            return 0.0
        s0 = self.stage_start[self.zoom_stage]
        w0, w1 = self._zoom_rel
        return ramp(sec, s0 + w0 - 0.2, s0 + w0 + 0.7) * (1 - ramp(sec, s0 + w1 - 0.9, s0 + w1))

    def cues(self):
        """Sound cues: (time, kind, value)."""
        c = [(0.75, "whoosh", 1.0), (0.8, "scan", 1.8), (self.intro - 1.0, "spawn", 0)]
        for k, t in enumerate(self.stage_start):
            c.append((t, "stage", k))
            if k:
                c.append((t, "roll", k))
        if self.zoom_stage is not None:
            s0 = self.stage_start[self.zoom_stage]
            c += [(s0 + self._zoom_rel[0] - 0.2, "zoom_in", 0), (s0 + self._zoom_rel[1] - 0.9, "zoom_out", 0)]
        c += [(self.draw_end - 2.8, "riser", 3.4), (self.draw_end + 0.6, "impact", 0),
              (self.draw_end + 2.2, "whoosh", 0.6)]
        if self.cta:
            c += [(self.cta_start + 0.9 + 0.28 * i, "blip", i) for i in range(4)]
        return sorted(c)

    def anchors(self):
        """Earliest start times for narration lines, by anchor name."""
        a = {"intro": 0.4, "reveal": self.draw_end + 2.8}  # after the impact boom has decayed
        n = len(self.stages)
        a["idea"] = self.stage_start[min(1, n - 1)]
        a["detail"] = self.stage_start[min(5, n - 1)]
        a["final"] = self.stage_start[-1] + 0.2
        if self.zoom_stage is not None:
            a["zoom"] = self.stage_start[self.zoom_stage] + self._zoom_rel[0] + 0.3
        if self.cta:
            a["cta"] = self.cta_start + 0.5
        return a
