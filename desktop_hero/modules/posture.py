"""
modules/posture.py – Haltung aus der SEITENANSICHT bewerten.

Zwei Winkel zur Senkrechten:
  neck  = Schulter -> Ohr   (Kopf nach vorne geschoben = großer Winkel)
  torso = Hüfte -> Schulter (Oberkörper nach vorne gebeugt = großer Winkel)

Zustände: "UNKNOWN" (keine Person / Punkte verdeckt), "GOOD", "BAD".
Damit es nicht flackert:
  - Winkel werden geglättet (EMA)
  - BAD erst, wenn mindestens BAD_AFTER Sekunden am Stück schlecht
  - GOOD erst, wenn mindestens GOOD_AFTER Sekunden am Stück gut
"""
from geometry import angle_to_vertical
from pose import EAR_L, EAR_R, HIP_L, HIP_R, SHOULDER_L, SHOULDER_R

SIDES = {
    "links": (EAR_L, SHOULDER_L, HIP_L),
    "rechts": (EAR_R, SHOULDER_R, HIP_R),
}


class PostureChecker:
    def __init__(self, neck_max=40.0, torso_max=10.0,
                 bad_after=2.0, good_after=1.0, alpha=0.3, min_vis=0.5):
        self.neck_max = neck_max
        self.torso_max = torso_max
        self.bad_after = bad_after
        self.good_after = good_after
        self.alpha = alpha
        self.min_vis = min_vis

        self.state = "UNKNOWN"
        self.neck = None
        self.torso = None
        self.side = None
        self._candidate = None
        self._candidate_since = None

    def _pick_side(self, kps):
        """Nimm die Körperseite, die die Kamera besser sieht."""
        best, best_vis = None, -1.0
        for name, idx in SIDES.items():
            vis = min(kps[i][2] for i in idx)
            if vis > best_vis:
                best, best_vis = name, vis
        return best, best_vis

    def update(self, kps, now):
        """Gibt True zurück, wenn sich der Zustand geändert hat."""
        old = self.state

        if kps is None:
            self._reset("UNKNOWN")
            return old != self.state

        side, vis = self._pick_side(kps)
        if vis < self.min_vis:
            self._reset("UNKNOWN")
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

        raw = "BAD" if (self.neck > self.neck_max or self.torso > self.torso_max) else "GOOD"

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

    def calibrate(self, neck_margin=12.0, torso_margin=8.0):
        """Aufrufen, während man GERADE sitzt: aktuelle Winkel + Toleranz = Grenze."""
        if self.neck is None:
            return False
        self.neck_max = self.neck + neck_margin
        self.torso_max = self.torso + torso_margin
        return True

    def _reset(self, state):
        self.state = state
        self.neck = self.torso = self.side = None
        self._candidate = None
