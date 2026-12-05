"""
Schritt 9 – Desktop Hero spricht: Gegner, Trinken, Anzeigen – alles mit ElevenLabs-Stimme.

Kombiniert Schritt 7 (Gegner + Squats) und Schritt 8 (Trinken) und hängt die Stimme an alle Ereignisse.

Einmalig:
  pip install elevenlabs
  sudo apt install ffmpeg                  # für ffplay (Audio abspielen)
  export ELEVENLABS_API_KEY=dein_key       # ohne Key: Sätze nur als Text im Terminal
  python voice.py --prefetch               # optional: alle Sätze vorab erzeugen -> keine Verzögerung

Start:   python step09_voice.py oak
Tasten:  e = Gegner   m = Stimme stumm/an   q = beenden
"""
import sys
import time

import cv2

from camera import open_camera
from encounter_view import draw_encounter
from gauges import Gauges
from hud import draw_hud
from modules.encounters import STAND_UP_TIME, EncounterManager
from modules.hydration import DrinkDetector
from modules.stance import is_standing
from pose import PoseDetector, draw_skeleton
from voice import Voice

_SRC = sys.argv[1] if len(sys.argv) > 1 else "0"

cap = open_camera(_SRC)
if not cap.isOpened():
    sys.exit(f"Kamera {_SRC} lässt sich nicht öffnen")

detector = PoseDetector()
gauges = Gauges()
drink = DrinkDetector()
voice = Voice()
last = time.monotonic()
encounters = EncounterManager(last, gauges)

while True:
    ok, frame = cap.read()
    if not ok:
        break
    now = time.monotonic()
    dt, last = now - last, now

    kps = detector.detect(frame)
    clean = frame.copy()
    draw_skeleton(frame, kps)

    events = encounters.update(now, kps, is_standing(kps))
    if drink.update(kps, clean, now):
        gauges.drink()
        events.append(("drink", drink.drinks))
    events += gauges.update(dt)

    for ev in events:
        print(f"[{time.strftime('%H:%M:%S')}] EVENT {ev}")
        voice.on_event(ev)

    draw_encounter(frame, encounters, now, STAND_UP_TIME)
    draw_hud(frame, gauges)
    if not voice.enabled:
        cv2.putText(frame, "STUMM", (10, 30), cv2.FONT_HERSHEY_SIMPLEX, 0.7, (0, 0, 255), 2)

    cv2.imshow("Desktop Hero - Schritt 9", frame)
    key = cv2.waitKey(1) & 0xFF
    if key == ord("q"):
        break
    if key == ord("e"):
        for ev in encounters.trigger(now):
            print(f"[{time.strftime('%H:%M:%S')}] EVENT {ev}")
            voice.on_event(ev)
    if key == ord("m"):
        voice.enabled = not voice.enabled

cap.release()
detector.close()
cv2.destroyAllWindows()
