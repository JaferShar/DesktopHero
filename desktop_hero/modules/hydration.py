"""
modules/hydration.py – detects drinking from the front camera.

Two signals:
  1. POSE (every frame): a wrist is close to the mouth
     (distance relative to shoulder width -> works at any distance from the camera).
  2. OBJECT (YOLO every few frames): a cup / bottle / glass is close to the MOUTH
     (not just somewhere on the table). A short memory (OBJECT_MEMORY_S) bridges
     the moments where hand/face hide the cup.

Drinking = hand at the mouth for HOLD_S seconds  AND  cup/bottle at the mouth.
A cup standing on the table while the hand touches the chin does NOT count.
After that a cooldown, so one long sip doesn't count several times.
"""
import math

from pose import MOUTH_L, MOUTH_R, SHOULDER_L, SHOULDER_R, WRIST_L, WRIST_R

DRINK_CLASSES = {"cup", "bottle", "wine glass"}   # COCO class names
DRINK_CONF = 0.35                                 # same minimum confidence for all of them


class DrinkDetector:
    def __init__(self, near_ratio=0.8, hold_s=0.8, cooldown_s=8.0,
                 require_object=True, object_memory_s=1.5, yolo_every=2,
                 yolo_conf=DRINK_CONF, cup_mouth_ratio=0.6, yolo_model="yolo11n.pt", min_vis=0.5):
        self.near_ratio = near_ratio          # wrist-mouth distance / shoulder width
        self.hold_s = hold_s
        self.cooldown_s = cooldown_s
        self.require_object = require_object
        self.object_memory_s = object_memory_s
        self.yolo_every = yolo_every
        self.yolo_conf = yolo_conf
        self.cup_mouth_ratio = cup_mouth_ratio   # gap between mouth and the NEAREST edge of the box / shoulder width
        self.min_vis = min_vis
        self._yolo_model = yolo_model
        self._yolo = None
        self._frame_i = 0

        self.ratio = None
        self.near_since = None
        self.last_object_time = -1e9          # when a cup/bottle was last seen near a hand
        self.last_box = None
        self.debug_boxes = []
        self.last_drink = -1e9
        self.drinks = 0
        self._now = -1e9

    @property
    def object_seen(self):
        return self._now - self.last_object_time <= self.object_memory_s

    # --- helpers ------------------------------------------------------------
    def _mouth_and_scale(self, kps):
        need = (MOUTH_L, MOUTH_R, SHOULDER_L, SHOULDER_R)
        if any(kps[i][2] < self.min_vis for i in need):
            return None, None
        mouth = ((kps[MOUTH_L][0] + kps[MOUTH_R][0]) / 2, (kps[MOUTH_L][1] + kps[MOUTH_R][1]) / 2)
        shoulder_w = math.dist(kps[SHOULDER_L][:2], kps[SHOULDER_R][:2])
        return (mouth, shoulder_w) if shoulder_w >= 1 else (None, None)

    # --- signal 1: hand at the mouth --------------------------------------
    def _hand_mouth_ratio(self, kps):
        mouth, shoulder_w = self._mouth_and_scale(kps)
        if mouth is None:
            return None
        ratios = [math.dist(kps[w][:2], mouth) / shoulder_w
                  for w in (WRIST_L, WRIST_R) if kps[w][2] >= self.min_vis]
        return min(ratios) if ratios else None

    # --- signal 2: cup/bottle at the mouth -----------------------------------
    def _check_object(self, frame, kps, now):
        mouth, shoulder_w = self._mouth_and_scale(kps)
        if mouth is None:
            return
        if self._yolo is None:
            from ultralytics import YOLO
            self._yolo = YOLO(self._yolo_model)
        res = self._yolo(frame, verbose=False, conf=self.yolo_conf)[0]
        self.debug_boxes = []                 # all cups/bottles of this frame (for the debug view)
        for box in res.boxes:
            name = res.names[int(box.cls)]
            if name not in DRINK_CLASSES:
                continue
            x1, y1, x2, y2 = box.xyxy[0].tolist()
            # distance from the mouth to the NEAREST point of the box (0 if the mouth is inside).
            # Matters for long bottles: the bottle top is at the mouth, its center is far away.
            nx = min(max(mouth[0], x1), x2)
            ny = min(max(mouth[1], y1), y2)
            at_mouth = math.dist((nx, ny), mouth) / shoulder_w < self.cup_mouth_ratio
            b = (int(x1), int(y1), int(x2), int(y2))
            self.debug_boxes.append((name, float(box.conf), b, at_mouth))
            if at_mouth:
                self.last_object_time = now
                self.last_box = b

    # --- per frame ----------------------------------------------------------
    def update(self, kps, frame, now):
        """Returns True exactly when a drink is recognized."""
        self._now = now
        if kps is None:
            self.ratio, self.near_since = None, None
            return False

        # YOLO runs in the background every few frames, not only at the mouth
        self._frame_i += 1
        if self.require_object and frame is not None and self._frame_i % self.yolo_every == 0:
            self._check_object(frame, kps, now)
        if now - self.last_object_time > self.object_memory_s:
            self.last_box = None

        self.ratio = self._hand_mouth_ratio(kps)
        near = self.ratio is not None and self.ratio < self.near_ratio
        if not near:
            self.near_since = None
            return False
        if self.near_since is None:
            self.near_since = now

        held = now - self.near_since >= self.hold_s
        ok_object = (not self.require_object) or self.object_seen
        if held and ok_object and now - self.last_drink >= self.cooldown_s:
            self.last_drink = now
            self.drinks += 1
            return True
        return False

    def progress(self, now):
        if self.near_since is None:
            return 0.0
        return min(1.0, (now - self.near_since) / self.hold_s)
