"""
modules/posture.py – Haltung bewerten: GOOD / BAD / UNKNOWN.

Kamera steht SEITLICH. Pro Bild:
  neck  = Winkel Schulter->Ohr zur Senkrechten   (Kopf nach vorne -> größer)
  torso = Winkel Hüfte->Schulter zur Senkrechten (nach vorne lehnen -> größer)

Gegen Flackern:
  - Glättung der Winkel (gleitender Mittelwert, EMA)
  - Zustand wechselt erst, wenn die neue Bewertung eine Weile anhält
  - Hysterese: zurück zu GOOD erst ein paar Grad unter dem Grenzwert

Kalibrieren (gerade sitzen, c drücken): Grenzwert = aktueller Wert + Spielraum.
"""
from geometry import angle_to_vertical
from pose import EAR_L, EAR_R, HIP_L, HIP_R, SHOULDER_L, SHOULDER_R

MIN_VIS = 0.5          # Keypoints darunter gelten als unsicher
EMA_ALPHA = 0.3        # Glättung: 1.0 = keine, kleiner = ruhiger, aber träger
NECK_MAX = 25.0        # Grenzwerte ohne Kalibrierung (Grad)
TORSO_MAX = 15.0
NECK_MARGIN = 10.0     # Spielraum über dem kalibrierten Wert
TORSO_MARGIN = 8.0
HYSTERESIS = 2.0       # GOOD erst wieder unter Grenzwert - HYSTERESIS
BAD_HOLD = 2.0         # Sekunden schlechte Haltung, bis BAD
GOOD_HOLD = 1.0        # Sekunden gute Haltung, bis GOOD
LOST_TIMEOUT = 1.5     # Sekunden ohne Person, bis UNKNOWN

SIDES = {"L": (EAR_L, SHOULDER_L, HIP_L), "R": (EAR_R, SHOULDER_R, HIP_R)}


class PostureChecker:
    def __init__(self):
        self.state = "UNKNOWN"
        self.neck = None           # geglättete Winkel (None = gerade nichts messbar)
        self.torso = None
        self.side = None           # "L" oder "R": welche Körperseite gemessen wird
        self.neck_max = NECK_MAX
        self.torso_max = TORSO_MAX
        self._candidate = None     # Zustand, zu dem gerade gewechselt werden möchte
        self._candidate_since = None
        self._last_seen = None

    def _measure(self, kps):
        """Winkel der besser sichtbaren Seite, oder None."""
        if kps is None:
            return None
        best = None
        for side, (e, s, h) in SIDES.items():
            vis = min(kps[e][2], kps[s][2], kps[h][2])
            if vis >= MIN_VIS and (best is None or vis > best[0]):
                best = (vis, side, angle_to_vertical(kps[s], kps[e]),
                        angle_to_vertical(kps[h], kps[s]))
        return best

    def update(self, kps, now):
        """Neues Bild auswerten. Gibt True zurück, wenn sich der Zustand geändert hat."""
        m = self._measure(kps)
        if m is None:
            if self._last_seen is None or now - self._last_seen > LOST_TIMEOUT:
                self.neck = self.torso = self.side = None
                self._candidate = None
                return self._set("UNKNOWN")
            return False

        self._last_seen = now
        _, side, neck, torso = m
        if self.neck is None or side != self.side:
            self.neck, self.torso = neck, torso          # neu starten, nicht glätten
        else:
            self.neck += EMA_ALPHA * (neck - self.neck)
            self.torso += EMA_ALPHA * (torso - self.torso)
        self.side = side

        too_far = self.neck > self.neck_max or self.torso > self.torso_max
        clearly_ok = (self.neck < self.neck_max - HYSTERESIS
                      and self.torso < self.torso_max - HYSTERESIS)
        if too_far:
            wanted = "BAD"
        elif clearly_ok or self.state == "UNKNOWN":
            wanted = "GOOD"
        else:
            wanted = self.state                          # im Hysterese-Band: bleiben

        if wanted == self.state:
            self._candidate = None
            return False
        if wanted != self._candidate:
            self._candidate, self._candidate_since = wanted, now
        hold = BAD_HOLD if wanted == "BAD" else GOOD_HOLD
        if now - self._candidate_since >= hold:
            self._candidate = None
            return self._set(wanted)
        return False

    def calibrate(self):
        """Aktuelle (gerade) Haltung als Bezug nehmen. False, wenn nichts messbar ist."""
        if self.neck is None:
            return False
        self.neck_max = self.neck + NECK_MARGIN
        self.torso_max = self.torso + TORSO_MARGIN
        return True

    def _set(self, state):
        changed = state != self.state
        self.state = state
        return changed
