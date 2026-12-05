"""
Schritt 2 – Körper-Keypoints (Pose Landmarks) mit MediaPipe erkennen und einzeichnen.

Vorher Modell laden (einmalig, ~6 MB):
  wget https://storage.googleapis.com/mediapipe-models/pose_landmarker/pose_landmarker_lite/float16/latest/pose_landmarker_lite.task

Start:   python step02_pose.py
Beenden: q

MediaPipe liefert 33 Keypoints. Für uns wichtig (Index):
   0 Nase | 7/8 Ohr L/R | 11/12 Schulter L/R | 13/14 Ellbogen L/R | 15/16 Handgelenk L/R
  23/24 Hüfte L/R | 25/26 Knie L/R | 27/28 Knöchel L/R
"""
import sys
import time

import cv2

from camera import open_camera
import mediapipe as mp
from mediapipe.tasks import python as mp_python
from mediapipe.tasks.python import vision

MODEL_PATH = "pose_landmarker_lite.task"
# Kamera-Quelle: Zahl = lokale Kamera (0, 1, ...), "oak" = OAK-D, sonst URL (Handy)
_SRC = sys.argv[1] if len(sys.argv) > 1 else "0"
CAM_SOURCE = int(_SRC) if _SRC.isdigit() else _SRC

# Linien zwischen Keypoints, damit man ein Skelett sieht
SKELETON = [
    (11, 12), (11, 13), (13, 15), (12, 14), (14, 16),   # Arme
    (11, 23), (12, 24), (23, 24),                       # Rumpf
    (23, 25), (25, 27), (24, 26), (26, 28),             # Beine
    (7, 11), (8, 12),                                   # Ohr–Schulter (für die Haltung)
]

options = vision.PoseLandmarkerOptions(
    base_options=mp_python.BaseOptions(model_asset_path=MODEL_PATH),
    running_mode=vision.RunningMode.VIDEO,
    num_poses=1,
)
landmarker = vision.PoseLandmarker.create_from_options(options)

cap = open_camera(_SRC)
if not cap.isOpened():
    sys.exit(f"Kamera {CAM_SOURCE} lässt sich nicht öffnen")

t0 = time.monotonic()
last_ts = -1

while True:
    ok, frame = cap.read()
    if not ok:
        break

    ts = int((time.monotonic() - t0) * 1000)
    ts = max(ts, last_ts + 1)          # MediaPipe braucht streng steigende Zeitstempel
    last_ts = ts

    rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
    result = landmarker.detect_for_video(
        mp.Image(image_format=mp.ImageFormat.SRGB, data=rgb), ts)

    h, w = frame.shape[:2]
    if result.pose_landmarks:
        lms = result.pose_landmarks[0]
        pts = [(int(l.x * w), int(l.y * h)) for l in lms]
        for a, b in SKELETON:
            cv2.line(frame, pts[a], pts[b], (255, 200, 0), 2)
        for i, p in enumerate(pts):
            cv2.circle(frame, p, 4, (0, 255, 0), -1)
            if i in (0, 7, 8, 11, 12, 15, 16, 23, 24, 25, 26):
                cv2.putText(frame, str(i), (p[0] + 5, p[1] - 5),
                            cv2.FONT_HERSHEY_SIMPLEX, 0.4, (255, 255, 255), 1)
    else:
        cv2.putText(frame, "keine Person erkannt", (10, 30),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.8, (0, 0, 255), 2)

    cv2.imshow("Desktop Hero - Schritt 2", frame)
    if cv2.waitKey(1) & 0xFF == ord("q"):
        break

cap.release()
cv2.destroyAllWindows()
