"""
Schritt 5 – Anzeigen (Life / Food / Stamina) im Bild, Life an die Haltung gekoppelt.

  Haltung als Score 0..1: 0 -> Life sinkt voll, 0.5 -> neutral, 1 -> Life regeneriert voll
  Food sinkt mit der Zeit (Demo: in 3 Minuten leer)
  Taste d = "getrunken" (Platzhalter, bis die Trink-Erkennung kommt)

Start:   python step05_gauges.py oak        (oder Kameranummer / Handy-URL)
Tasten:  c = Haltung kalibrieren   d = trinken   q = beenden
"""
import sys
import time

import cv2

from camera import open_camera
from gauges import Gauges
from hud import draw_hud, draw_posture_bar
from modules.posture import PostureChecker
from pose import PoseDetector, draw_skeleton

_SRC = sys.argv[1] if len(sys.argv) > 1 else "0"
COLORS = {"GOOD": (0, 200, 0), "BAD": (0, 0, 255), "UNKNOWN": (160, 160, 160)}

cap = open_camera(_SRC)
if not cap.isOpened():
    sys.exit(f"Kamera {_SRC} lässt sich nicht öffnen")

detector = PoseDetector()
posture = PostureChecker()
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

    if posture.update(kps, now):
        print(f"[{time.strftime('%H:%M:%S')}] Haltung -> {posture.state}")

    for name, ev in gauges.update(dt, posture_score=posture.score):
        # Hier kommt später die ElevenLabs-Stimme dran
        print(f"[{time.strftime('%H:%M:%S')}] EVENT {name}: {ev}")

    cv2.putText(frame, f"HALTUNG: {posture.state}", (10, 30),
                cv2.FONT_HERSHEY_SIMPLEX, 0.8, COLORS[posture.state], 2)
    draw_hud(frame, gauges)
    draw_posture_bar(frame, posture.score)

    cv2.imshow("Desktop Hero - Schritt 5", frame)
    key = cv2.waitKey(1) & 0xFF
    if key == ord("q"):
        break
    if key == ord("c") and posture.calibrate():
        print("Haltung kalibriert")
    if key == ord("d"):
        gauges.drink()
        print("getrunken -> Food +")

cap.release()
detector.close()
cv2.destroyAllWindows()
