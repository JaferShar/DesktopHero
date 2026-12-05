"""
Schritt 6 – Squats zählen, jede Wiederholung füllt Stamina auf.

Stell dich 2–3 m vor die Kamera, sodass Hüfte, Knie und Knöchel sichtbar sind.
Seitlich leicht schräg zur Kamera funktioniert am besten (Kniewinkel gut sichtbar).

Start:   python step06_squats.py oak
Tasten:  q = beenden
"""
import sys
import time

import cv2

from camera import open_camera
from gauges import Gauges
from hud import draw_hud
from modules.exercises.squat import Squat
from pose import PoseDetector, draw_skeleton

_SRC = sys.argv[1] if len(sys.argv) > 1 else "0"

cap = open_camera(_SRC)
if not cap.isOpened():
    sys.exit(f"Kamera {_SRC} lässt sich nicht öffnen")

detector = PoseDetector()
exercise = Squat()          # später: Pushup() – sonst ändert sich nichts
gauges = Gauges()
last = time.monotonic()

while True:
    ok, frame = cap.read()
    if not ok:
        break
    now = time.monotonic()
    dt, last = now - last, now

    kps = detector.detect(frame)
    draw_skeleton(frame, kps)

    if exercise.update(kps, now):
        gauges.rep()
        print(f"[{time.strftime('%H:%M:%S')}] {exercise.name} #{exercise.reps} -> Stamina +")

    for name, ev in gauges.update(dt):
        print(f"[{time.strftime('%H:%M:%S')}] EVENT {name}: {ev}")

    angle = "-" if exercise.angle is None else f"{exercise.angle:.0f}"
    cv2.putText(frame, f"{exercise.name.upper()}: {exercise.reps}", (10, 35),
                cv2.FONT_HERSHEY_SIMPLEX, 1.1, (0, 255, 255), 3)
    cv2.putText(frame, f"Knie {angle} deg  |  Phase: {exercise.stage}", (10, 70),
                cv2.FONT_HERSHEY_SIMPLEX, 0.7, (255, 255, 255), 2)
    draw_hud(frame, gauges)

    cv2.imshow("Desktop Hero - Schritt 6", frame)
    if cv2.waitKey(1) & 0xFF == ord("q"):
        break

cap.release()
detector.close()
cv2.destroyAllWindows()
