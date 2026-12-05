"""
Schritt 7 – Zufällige Gegner-Begegnungen.

  Ein Gegner erscheint -> 5 s Zeit zum Aufstehen, sonst Treffer (Herzen sinken)
  Stehst du -> jeder Squat ist ein Treffer gegen den Gegner
  Zu lange keine Wiederholung -> der Gegner schlägt zu
  Gegner besiegt -> Belohnung (Stamina + Life)

Start:   python step07_encounter.py oak
Tasten:  e = Gegner sofort erscheinen lassen (zum Testen/für die Demo)
         d = trinken   q = beenden
"""
import sys
import time

import cv2

from camera import open_camera
from encounter_view import draw_encounter
from gauges import Gauges
from hud import draw_hud
from modules.encounters import STAND_UP_TIME, EncounterManager
from modules.stance import is_standing
from pose import PoseDetector, draw_skeleton

_SRC = sys.argv[1] if len(sys.argv) > 1 else "0"

cap = open_camera(_SRC)
if not cap.isOpened():
    sys.exit(f"Kamera {_SRC} lässt sich nicht öffnen")

detector = PoseDetector()
gauges = Gauges()
last = time.monotonic()
encounters = EncounterManager(last, gauges)

while True:
    ok, frame = cap.read()
    if not ok:
        break
    now = time.monotonic()
    dt, last = now - last, now

    kps = detector.detect(frame)
    draw_skeleton(frame, kps)
    standing = is_standing(kps)

    events = encounters.update(now, kps, standing)
    events += gauges.update(dt)          # Haltung kommt später von der Reachy
    for ev in events:
        # Hier hängt später ElevenLabs dran ("Ein Schleim! Steh auf!", "Treffer!", ...)
        print(f"[{time.strftime('%H:%M:%S')}] EVENT {ev}")

    draw_encounter(frame, encounters, now, STAND_UP_TIME)
    draw_hud(frame, gauges)
    cv2.putText(frame, "STEHT" if standing else "sitzt", (10, frame.shape[0] - 120),
                cv2.FONT_HERSHEY_SIMPLEX, 0.6, (255, 255, 255), 2)

    cv2.imshow("Desktop Hero - Schritt 7", frame)
    key = cv2.waitKey(1) & 0xFF
    if key == ord("q"):
        break
    if key == ord("e"):
        for ev in encounters.trigger(now):
            print(f"[{time.strftime('%H:%M:%S')}] EVENT {ev}")
    if key == ord("d"):
        gauges.drink()

cap.release()
detector.close()
cv2.destroyAllWindows()
