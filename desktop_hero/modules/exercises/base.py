"""
modules/exercises/base.py – base class for all exercises.

A new exercise = a new file with a subclass that implements measure().
Rep counting (down -> up) is the same for all of them and happens here.
"""
import time


class Exercise:
    name = "exercise"
    down_below = 90.0     # angle below this counts as "down"
    up_above = 160.0      # angle above this counts as "up"
    alpha = 0.4           # smoothing
    min_vis = 0.5
    min_rep_interval = 0.6   # seconds; two reps closer together = jitter, not a squat

    def __init__(self):
        self.reps = 0
        self.stage = None     # "up" / "down" / None
        self.angle = None
        self._last_rep = 0.0

    def measure(self, kps):
        """Return the relevant angle in degrees, or None if not visible. Implemented by subclasses."""
        raise NotImplementedError

    def update(self, kps, now=None):
        """Returns True exactly when a full repetition was just completed."""
        if kps is None:
            return False
        raw = self.measure(kps)
        if raw is None:
            return False
        self.angle = raw if self.angle is None else self.angle + self.alpha * (raw - self.angle)

        if self.angle < self.down_below:
            self.stage = "down"
        elif self.angle > self.up_above:
            if self.stage == "down":
                self.stage = "up"
                now = time.monotonic() if now is None else now
                if now - self._last_rep < self.min_rep_interval:
                    return False
                self._last_rep = now
                self.reps += 1
                return True
            self.stage = "up"
        return False
