"""
pose.py – MediaPipe-Pose-Wrapper.

PoseDetector.detect(frame) -> Liste mit 33 Keypoints (x_px, y_px, visibility) oder None.
draw_skeleton(frame, kps) zeichnet das Skelett ein.
"""
import os
import time
import urllib.request

os.environ.setdefault("GLOG_minloglevel", "2")       # fewer MediaPipe log lines
os.environ.setdefault("TF_CPP_MIN_LOG_LEVEL", "2")

import cv2
import mediapipe as mp
from mediapipe.tasks import python as mp_python
from mediapipe.tasks.python import vision

# Keypoint-Indizes, die wir im Projekt brauchen
NOSE = 0
EAR_L, EAR_R = 7, 8
MOUTH_L, MOUTH_R = 9, 10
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


MODEL_URL = ("https://storage.googleapis.com/mediapipe-models/pose_landmarker/"
             "pose_landmarker_lite/float16/latest/pose_landmarker_lite.task")
DEFAULT_MODEL = os.path.join(os.path.dirname(os.path.abspath(__file__)), "pose_landmarker_lite.task")


def ensure_model(path=DEFAULT_MODEL):
    """Downloads the MediaPipe model automatically if it is missing (once, ~6 MB)."""
    if not os.path.exists(path):
        print(f"Model missing, downloading to {path} ...")
        urllib.request.urlretrieve(MODEL_URL, path)
    return path


class PoseDetector:
    def __init__(self, model_path=DEFAULT_MODEL):
        model_path = ensure_model(model_path)
        options = vision.PoseLandmarkerOptions(
            base_options=mp_python.BaseOptions(model_asset_path=model_path),
            running_mode=vision.RunningMode.VIDEO,
            num_poses=1,
        )
        self._landmarker = vision.PoseLandmarker.create_from_options(options)
        self._t0 = time.monotonic()
        self._last_ts = -1

    def detect(self, frame_bgr):
        ts = int((time.monotonic() - self._t0) * 1000)
        ts = max(ts, self._last_ts + 1)   # MediaPipe braucht streng steigende Zeitstempel
        self._last_ts = ts

        rgb = cv2.cvtColor(frame_bgr, cv2.COLOR_BGR2RGB)
        result = self._landmarker.detect_for_video(
            mp.Image(image_format=mp.ImageFormat.SRGB, data=rgb), ts)
        if not result.pose_landmarks:
            return None

        h, w = frame_bgr.shape[:2]
        return [(l.x * w, l.y * h, l.visibility) for l in result.pose_landmarks[0]]

    def close(self):
        """Shut down cleanly (avoids the 'Exception ignored in __del__' message on exit)."""
        if self._landmarker is not None:
            self._landmarker.close()
            self._landmarker = None


def draw_skeleton(frame, kps, min_vis=0.5):
    if kps is None:
        return
    for a, b in SKELETON:
        if kps[a][2] > min_vis and kps[b][2] > min_vis:
            cv2.line(frame, (int(kps[a][0]), int(kps[a][1])),
                     (int(kps[b][0]), int(kps[b][1])), (255, 200, 0), 2)
    for x, y, v in kps:
        if v > min_vis:
            cv2.circle(frame, (int(x), int(y)), 4, (0, 255, 0), -1)
