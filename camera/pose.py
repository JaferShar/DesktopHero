"""
pose.py – MediaPipe-Pose verpackt für die Schritte 3, 4 und später.

    detector = PoseDetector()
    kps = detector.detect(frame)     # None oder Liste mit 33 (x_px, y_px, visibility)
    draw_skeleton(frame, kps)

Braucht die Modelldatei pose_landmarker_lite.task (siehe step02_pose.py).
"""
import atexit
import os
import time

import cv2
import mediapipe as mp
from mediapipe.tasks import python as mp_python
from mediapipe.tasks.python import vision

MODEL_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "pose_landmarker_lite.task")

# MediaPipe-Indizes
NOSE = 0
EAR_L, EAR_R = 7, 8
SHOULDER_L, SHOULDER_R = 11, 12
ELBOW_L, ELBOW_R = 13, 14
WRIST_L, WRIST_R = 15, 16
HIP_L, HIP_R = 23, 24
KNEE_L, KNEE_R = 25, 26
ANKLE_L, ANKLE_R = 27, 28

SKELETON = [
    (SHOULDER_L, SHOULDER_R), (SHOULDER_L, ELBOW_L), (ELBOW_L, WRIST_L),
    (SHOULDER_R, ELBOW_R), (ELBOW_R, WRIST_R),
    (SHOULDER_L, HIP_L), (SHOULDER_R, HIP_R), (HIP_L, HIP_R),
    (HIP_L, KNEE_L), (KNEE_L, ANKLE_L), (HIP_R, KNEE_R), (KNEE_R, ANKLE_R),
    (EAR_L, SHOULDER_L), (EAR_R, SHOULDER_R),
]


class PoseDetector:
    def __init__(self, model_path=MODEL_PATH):
        if not os.path.exists(model_path):
            raise FileNotFoundError(
                f"Modell fehlt: {model_path}\n"
                "Laden mit: wget https://storage.googleapis.com/mediapipe-models/pose_landmarker/"
                "pose_landmarker_lite/float16/latest/pose_landmarker_lite.task")
        options = vision.PoseLandmarkerOptions(
            base_options=mp_python.BaseOptions(model_asset_path=model_path),
            running_mode=vision.RunningMode.VIDEO,
            num_poses=1,
        )
        self._landmarker = vision.PoseLandmarker.create_from_options(options)
        atexit.register(self.close)   # sauber schließen, sonst meckert MediaPipe beim Beenden
        self._t0 = time.monotonic()
        self._last_ts = -1

    def close(self):
        if self._landmarker is not None:
            self._landmarker.close()
            self._landmarker = None

    def detect(self, frame):
        """BGR-Bild -> Liste mit 33 (x, y, visibility) in Pixeln, oder None ohne Person."""
        ts = max(int((time.monotonic() - self._t0) * 1000), self._last_ts + 1)
        self._last_ts = ts
        rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
        result = self._landmarker.detect_for_video(
            mp.Image(image_format=mp.ImageFormat.SRGB, data=rgb), ts)
        if not result.pose_landmarks:
            return None
        h, w = frame.shape[:2]
        return [(l.x * w, l.y * h, l.visibility if l.visibility is not None else 0.0)
                for l in result.pose_landmarks[0]]


def draw_skeleton(frame, kps, min_vis=0.5):
    """Zeichnet Linien und Punkte; unsichere Punkte (visibility < min_vis) werden ausgelassen."""
    if kps is None:
        return
    pt = lambda i: (int(kps[i][0]), int(kps[i][1]))
    for a, b in SKELETON:
        if kps[a][2] >= min_vis and kps[b][2] >= min_vis:
            cv2.line(frame, pt(a), pt(b), (255, 200, 0), 2)
    for i, k in enumerate(kps):
        if k[2] >= min_vis:
            cv2.circle(frame, pt(i), 4, (0, 255, 0), -1)
