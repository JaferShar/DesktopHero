"""
Schritt 4 – Haltung bewerten: GOOD / BAD mit Glättung und Kalibrierung.

Start:   python step04_posture_state.py
Tasten:  c = kalibrieren (vorher GERADE hinsetzen)
         q = beenden
"""
import sys
import time

import cv2

from camera import open_camera

from modules.posture import PostureChecker
from pose import PoseDetector, draw_skeleton

# Kamera-Quelle: Zahl = lokale Kamera (0, 1, ...), "oak" = OAK-D, sonst URL (Handy)
_SRC = sys.argv[1] if len(sys.argv) > 1 else "0"
CAM_SOURCE = int(_SRC) if _SRC.isdigit() else _SRC
COLORS = {"GOOD": (0, 200, 0), "BAD": (0, 0, 255), "UNKNOWN": (160, 160, 160)}

detector = PoseDetector()
posture = PostureChecker()
cap = open_camera(_SRC)
if not cap.isOpened():
    sys.exit(f"Kamera {CAM_SOURCE} lässt sich nicht öffnen")

while True:
    ok, frame = cap.read()
    if not ok:
        break
    now = time.monotonic()

    kps = detector.detect(frame)
    draw_skeleton(frame, kps)

    if posture.update(kps, now):
        # Hier hängen später Life-Gauge und Sprachausgabe dran
        print(f"[{time.strftime('%H:%M:%S')}] Haltung -> {posture.state}")

    cv2.putText(frame, f"HALTUNG: {posture.state}", (10, 35),
                cv2.FONT_HERSHEY_SIMPLEX, 1.0, COLORS[posture.state], 2)
    if posture.neck is not None:
        cv2.putText(frame,
                    f"neck {posture.neck:4.1f}/{posture.neck_max:4.1f}  "
                    f"torso {posture.torso:4.1f}/{posture.torso_max:4.1f}  ({posture.side})",
                    (10, 70), cv2.FONT_HERSHEY_SIMPLEX, 0.6, (255, 255, 255), 2)
    cv2.putText(frame, "c = kalibrieren (gerade sitzen)   q = beenden",
                (10, frame.shape[0] - 15), cv2.FONT_HERSHEY_SIMPLEX, 0.5, (255, 255, 255), 1)

    cv2.imshow("Desktop Hero - Schritt 4", frame)
    key = cv2.waitKey(1) & 0xFF
    if key == ord("q"):
        break
    if key == ord("c"):
        if posture.calibrate():
            print(f"Kalibriert: neck_max={posture.neck_max:.1f}  torso_max={posture.torso_max:.1f}")
        else:
            print("Kalibrieren nicht möglich – keine Person / Punkte nicht sichtbar")

cap.release()
detector.close()
cv2.destroyAllWindows()
