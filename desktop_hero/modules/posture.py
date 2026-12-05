"""
modules/posture.py – posture from the SIDE VIEW as a continuous score 0..1.

  score = 1.0  -> perfect posture (as straight as when calibrated)
  score = 0.0  -> very bad posture

Input are two angles to the vertical (what the camera can actually measure):
  neck  = shoulder -> ear   (head pushed forward = large angle)
  torso = hip -> shoulder   (upper body leaning forward = large angle)

Each angle becomes a partial score:
  angle <= "good" value            -> 1.0
  angle >= good + RANGE            -> 0.0
  in between                       -> linear (the gradient)
score = weighted average of both, smoothed (EMA).

state (for events/voice) is derived from the score, with hysteresis + wait times:
  BAD  if score < BAD_BELOW  for at least bad_after seconds
  GOOD if score > GOOD_ABOVE for at least good_after seconds
  between both values the previous state is kept (no flicker)

Calibrating (key c): sit up STRAIGHT -> current angles become "good" (= score 1.0).
"""
from geometry import angle_to_vertical
from pose import EAR_L, EAR_R, HIP_L, HIP_R, SHOULDER_L, SHOULDER_R

SIDES = {
    "links": (EAR_L, SHOULDER_L, HIP_L),
    "rechts": (EAR_R, SHOULDER_R, HIP_R),
}


def _partial(angle, good, rng):
    """1.0 at/below good, 0.0 at good+rng, linear in between."""
    return max(0.0, min(1.0, 1.0 - (angle - good) / rng))


class PostureChecker:
    def __init__(self, neck_good=15.0, torso_good=5.0, neck_range=25.0, torso_range=15.0,
                 neck_weight=0.6, bad_below=0.4, good_above=0.6,
                 bad_after=2.0, good_after=1.0, alpha=0.3, score_alpha=0.15, min_vis=0.5):
        self.neck_good = neck_good          # angle that still counts as perfect
        self.torso_good = torso_good
        self.neck_range = neck_range        # how many degrees past "good" until score 0
        self.torso_range = torso_range
        self.neck_weight = neck_weight      # torso weight = 1 - neck_weight
        self.bad_below = bad_below
        self.good_above = good_above
        self.bad_after = bad_after
        self.good_after = good_after
        self.alpha = alpha                  # smoothing of the angles
        self.score_alpha = score_alpha      # smoothing of the score
        self.min_vis = min_vis

        self.state = "UNKNOWN"
        self.score = None                   # 0..1 or None (no person / not visible)
        self.neck = None
        self.torso = None
        self.side = None
        self._candidate = None
        self._candidate_since = None

    # limits for the old displays (step 3/4): angle at which the score reaches 0
    @property
    def neck_max(self):
        return self.neck_good + self.neck_range

    @property
    def torso_max(self):
        return self.torso_good + self.torso_range

    def _pick_side(self, kps):
        """Use whichever body side the camera sees better."""
        best, best_vis = None, -1.0
        for name, idx in SIDES.items():
            vis = min(kps[i][2] for i in idx)
            if vis > best_vis:
                best, best_vis = name, vis
        return best, best_vis

    def raw_score(self, neck, torso):
        w = self.neck_weight
        return (w * _partial(neck, self.neck_good, self.neck_range)
                + (1 - w) * _partial(torso, self.torso_good, self.torso_range))

    def update(self, kps, now):
        """Returns True if the STATE (GOOD/BAD/UNKNOWN) changed. The score is in self.score."""
        old = self.state

        if kps is None:
            self._reset()
            return old != self.state
        side, vis = self._pick_side(kps)
        if vis < self.min_vis:
            self._reset()
            return old != self.state

        ear, sh, hip = (kps[i] for i in SIDES[side])
        neck_raw = angle_to_vertical(sh, ear)
        torso_raw = angle_to_vertical(hip, sh)
        if self.neck is None or side != self.side:
            self.neck, self.torso = neck_raw, torso_raw
        else:
            self.neck += self.alpha * (neck_raw - self.neck)
            self.torso += self.alpha * (torso_raw - self.torso)
        self.side = side

        s = self.raw_score(self.neck, self.torso)
        self.score = s if self.score is None else self.score + self.score_alpha * (s - self.score)

        # state from the score, with hysteresis
        if self.score < self.bad_below:
            raw = "BAD"
        elif self.score > self.good_above:
            raw = "GOOD"
        else:
            raw = self.state if self.state != "UNKNOWN" else "GOOD"

        if raw == self.state:
            self._candidate = None
        else:
            if raw != self._candidate:
                self._candidate, self._candidate_since = raw, now
            needed = self.bad_after if raw == "BAD" else self.good_after
            if self.state == "UNKNOWN" or now - self._candidate_since >= needed:
                self.state = raw
                self._candidate = None
        return old != self.state

    def calibrate(self):
        """Call while sitting STRAIGHT: current angles = score 1.0."""
        if self.neck is None:
            return False
        self.neck_good = self.neck
        self.torso_good = self.torso
        self.score = 1.0
        return True

    def _reset(self):
        self.state = "UNKNOWN"
        self.score = None
        self.neck = self.torso = self.side = None
        self._candidate = None
