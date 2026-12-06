"""
Wrist camera: find objects on the desk and convert their pixel position to desk x, y.

The camera sits on the gripper and looks down past the jaws. Calibrated once with
calibrate_wristcam.py at one viewing height and gripper yaw:
    p0  pixel where an object appears when it lies exactly under the gripper centre
    J   2x2, pixel change per metre the GRIPPER moves (x, y)   (object fixed)
With the gripper at g (same height and yaw as the calibration) an object seen at pixel p is at
    o = g - J^-1 (p - p0)

Detection: coloured things on the white desk (saturation > 60, brightness > 25), so the
black jaws and the grey shadow of the arm are ignored; the fixed jaw area of the image is
masked except the gap between the jaws.
"""
import json
import os
import time

import cv2
import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
CAL_FILE = os.path.join(HERE, "wristcam.json")
MIN_AREA = 600            # px (1280x720): smaller blobs are noise
S_MIN, V_MIN = 60, 25     # coloured and not black: objects in the arm's shadow are dark (V ~40)
# the jaws are fixed in the image (camera on the gripper): ignore that band except the gap
# between them, and the dark arm parts along the top edge (measured on 1280x720 frames)
TOP_EDGE, JAW_TOP, JAW_BOTTOM, GAP_X = 40, 455, 660, (500, 780)


def _ignore_mask(h, w):
    m = np.zeros((h, w), bool)
    sy, sx = h / 720.0, w / 1280.0
    m[: int(TOP_EDGE * sy)] = True
    band = np.zeros((h, w), bool)
    band[int(JAW_TOP * sy):] = True
    band[int(JAW_TOP * sy): int(JAW_BOTTOM * sy), int(GAP_X[0] * sx): int(GAP_X[1] * sx)] = False
    return m | band


def decode(jpeg):
    return cv2.imdecode(np.frombuffer(jpeg, np.uint8), cv2.IMREAD_COLOR)


def detect(img, min_area=MIN_AREA):
    """Coloured blobs: [(centre (u, v), area_px, mean BGR)], largest first."""
    hsv = cv2.cvtColor(cv2.GaussianBlur(img, (7, 7), 0), cv2.COLOR_BGR2HSV)
    keep = (hsv[..., 1] > S_MIN) & (hsv[..., 2] > V_MIN) & ~_ignore_mask(*img.shape[:2])
    mask = keep.astype(np.uint8) * 255
    mask = cv2.morphologyEx(mask, cv2.MORPH_OPEN, np.ones((5, 5), np.uint8))
    n, lab, stats, cent = cv2.connectedComponentsWithStats(mask)
    out = []
    for i in range(1, n):
        a = int(stats[i, cv2.CC_STAT_AREA])
        if a >= min_area:
            col = img[lab == i].mean(axis=0)
            out.append((np.array(cent[i]), a, col))
    return sorted(out, key=lambda b: -b[1])


def fresh_frame(cams, after, timeout=2.0):
    """A wrist camera frame received after time `after` (so it shows the arm at rest)."""
    t_end = time.time() + timeout
    while time.time() < t_end:
        f = cams.frame("arm")
        if f is not None and time.time() - f[1] > after:
            return decode(f[0])
        time.sleep(0.03)
    raise RuntimeError("no fresh wrist camera frame (is Station streaming the arm camera?)")


class WristCam:
    def __init__(self, path=CAL_FILE):
        self.path = path
        self.cal = None
        if os.path.exists(path):
            with open(path) as fh:
                self.cal = json.load(fh)

    @property
    def ready(self):
        return self.cal is not None

    def save(self, h_view, yaw, p0, J, extra=None):
        self.cal = {"h_view": h_view, "yaw": yaw, "p0": list(map(float, p0)),
                    "J": [list(map(float, r)) for r in np.asarray(J)],
                    "calibrated_at": time.strftime("%Y-%m-%d %H:%M:%S"), **(extra or {})}
        with open(self.path, "w") as fh:
            json.dump(self.cal, fh, indent=2)

    def to_desk(self, gripper_xy, pixel):
        """Desk x, y of an object seen at `pixel` with the gripper at gripper_xy (view pose)."""
        J = np.array(self.cal["J"])
        return np.asarray(gripper_xy) - np.linalg.solve(J, np.asarray(pixel) - np.array(self.cal["p0"]))

    def nearest_blob(self, img, gripper_xy, expected_xy=None):
        """The detected blob closest to the expected desk position (default: under the gripper)."""
        blobs = detect(img)
        if not blobs:
            return None
        exp = np.asarray(gripper_xy if expected_xy is None else expected_xy)
        best = min(blobs, key=lambda b: np.linalg.norm(self.to_desk(gripper_xy, b[0]) - exp))
        return {"pixel": best[0], "area": best[1], "xy": self.to_desk(gripper_xy, best[0])}


def detect_objects(img, min_area=MIN_AREA):
    """Like detect(), with shape and colour for classifying:
    [{pixel, area, hue (0-180), elongation (major/minor axis), axis_px (unit vector of the long
    axis in the image)}], largest first."""
    hsv = cv2.cvtColor(cv2.GaussianBlur(img, (7, 7), 0), cv2.COLOR_BGR2HSV)
    keep = (hsv[..., 1] > S_MIN) & (hsv[..., 2] > V_MIN) & ~_ignore_mask(*img.shape[:2])
    mask = cv2.morphologyEx(keep.astype(np.uint8) * 255, cv2.MORPH_OPEN, np.ones((5, 5), np.uint8))
    n, lab, stats, cent = cv2.connectedComponentsWithStats(mask)
    out = []
    for i in range(1, n):
        a = int(stats[i, cv2.CC_STAT_AREA])
        if a < min_area:
            continue
        ys, xs = np.nonzero(lab == i)
        cov = np.cov(np.vstack([xs, ys]))
        evals, evecs = np.linalg.eigh(cov)                 # ascending
        elong = float(np.sqrt(max(evals[1], 1e-6) / max(evals[0], 1e-6)))
        hue = float(np.median(hsv[..., 0][lab == i]))
        out.append({"pixel": np.array(cent[i]), "area": a, "hue": hue, "elongation": elong,
                    "axis_px": evecs[:, 1]})
    return sorted(out, key=lambda o: -o["area"])


def classify(det):
    """'pen_red' / 'pen_blue' for long thin coloured things, else 'snack' (round)."""
    if det["elongation"] > 2.5:
        h = det["hue"]
        if h < 15 or h > 160:
            return "pen_red"
        if 95 <= h <= 135:
            return "pen_blue"
        return "pen"
    return "snack"
