"""
Schritt 8 – Trinken automatisch erkennen (ersetzt die Taste d).

Setz dich vor die OAK, nimm eine Tasse/Flasche und trink einen Schluck.
  Hand am Mund (Pose) + Tasse/Flasche erkannt (YOLO) für ~1 s  ->  Food +3 Tropfen

Einmalig:  pip install ultralytics    (lädt beim ersten Start yolo11n.pt, ~6 MB)

Start:   python step08_drinking.py oak
Tasten:  o = Objekt-Prüfung an/aus (aus = nur Hand am Mund, zum Testen)
         q = beenden
"""
import sys
import time

import cv2

from camera import open_camera
from gauges import Gauges
from hud import draw_hud
from modules.hydration import DrinkDetector
from pose import PoseDetector, draw_skeleton

_SRC = sys.argv[1] if len(sys.argv) > 1 else "0"

cap = open_camera(_SRC)
if not cap.isOpened():
    sys.exit(f"Kamera {_SRC} lässt sich nicht öffnen")

detector = PoseDetector()
drink = DrinkDetector()
gauges = Gauges()
last = time.monotonic()

while True:
    ok, frame = cap.read()
    if not ok:
        break
    now = time.monotonic()
    dt, last = now - last, now

    kps = detector.detect(frame)
    clean = frame.copy()              # YOLO gets the image WITHOUT drawings
    draw_skeleton(frame, kps)

    if drink.update(kps, clean, now):
        gauges.drink()
        print(f"[{time.strftime('%H:%M:%S')}] GETRUNKEN #{drink.drinks} -> Food +")

    for ev in gauges.update(dt):
        print(f"[{time.strftime('%H:%M:%S')}] EVENT {ev}")

    # --- display ---
    ratio = "-" if drink.ratio is None else f"{drink.ratio:.2f}"
    near = drink.ratio is not None and drink.ratio < drink.near_ratio
    cv2.putText(frame, f"Hand-Mund: {ratio}  (Grenze {drink.near_ratio})", (10, 30),
                cv2.FONT_HERSHEY_SIMPLEX, 0.6, (0, 255, 0) if near else (255, 255, 255), 2)
    obj = "an" if drink.require_object else "AUS"
    seen = "JA" if drink.object_seen else "nein"
    cv2.putText(frame, f"Objekt-Pruefung: {obj}  |  Tasse/Flasche: {seen}", (10, 58),
                cv2.FONT_HERSHEY_SIMPLEX, 0.6, (255, 255, 255), 2)
    cv2.putText(frame, f"Getrunken: {drink.drinks}", (10, 86),
                cv2.FONT_HERSHEY_SIMPLEX, 0.6, (230, 160, 40), 2)
    p = drink.progress(now)
    if p > 0:
        cv2.rectangle(frame, (10, 100), (210, 112), (60, 60, 60), -1)
        cv2.rectangle(frame, (10, 100), (10 + int(200 * p), 112), (230, 160, 40), -1)
    if drink.last_box:
        x1, y1, x2, y2 = drink.last_box
        cv2.rectangle(frame, (x1, y1), (x2, y2), (230, 160, 40), 2)
    draw_hud(frame, gauges)

    cv2.imshow("Desktop Hero - Schritt 8", frame)
    key = cv2.waitKey(1) & 0xFF
    if key == ord("q"):
        break
    if key == ord("o"):
        drink.require_object = not drink.require_object
        print(f"Objekt-Pruefung: {'an' if drink.require_object else 'aus'}")

cap.release()
detector.close()
cv2.destroyAllWindows()
