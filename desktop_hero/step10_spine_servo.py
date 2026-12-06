"""
Schritt 10 – Der physische Spine folgt der Haltung (Seitenkamera -> MediaPipe -> ESP32 -> Servo).

Start:   python step10_spine_servo.py [kamera]     (Standard: reachy; sonst 0, 1, oak, URL ...)
         Bei "reachy" wird der Reachy Mini geweckt (Kopf bewegt sich!) und am Ende schlafen gelegt.
Tasten:  c = kalibrieren (vorher GERADE hinsetzen)
         q = beenden (Spine fährt gerade)

flex = 1 - posture.score   (0 = gerade, 1 = maximal gebeugt). Die Glättung macht der PID im ESP32.
"""
import sys
import time

import cv2

from camera import open_camera
from modules.posture import PostureChecker
from modules.spine_servo import SpineServo
from pose import PoseDetector, draw_skeleton

_SRC = sys.argv[1] if len(sys.argv) > 1 else "reachy"

reachy = None
if _SRC == "reachy":
    from reachy import Reachy
    reachy = Reachy()
    reachy.wake()
    time.sleep(3)                 # wake-up move, then the camera looks forward

detector = PoseDetector()
posture = PostureChecker()
spine = SpineServo()
cap = open_camera(_SRC)
if not cap.isOpened():
    sys.exit(f"Kamera {_SRC} lässt sich nicht öffnen")

try:
    while True:
        ok, frame = cap.read()
        if not ok:
            break
        kps = detector.detect(frame)
        draw_skeleton(frame, kps)
        posture.update(kps, time.monotonic())
        spine.set_score(posture.score)

        txt = "keine Person" if posture.score is None else f"score {posture.score:.2f}  flex {spine.flex:.2f}"
        cv2.putText(frame, txt, (10, 35), cv2.FONT_HERSHEY_SIMPLEX, 0.9, (255, 255, 255), 2)
        cv2.putText(frame, "Spine: " + ("verbunden" if spine.connected else "AUS"), (10, 70),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.6, (0, 200, 0) if spine.connected else (0, 0, 255), 2)
        cv2.putText(frame, "c = kalibrieren (gerade sitzen)   q = beenden",
                    (10, frame.shape[0] - 15), cv2.FONT_HERSHEY_SIMPLEX, 0.5, (255, 255, 255), 1)
        cv2.imshow("Desktop Hero - Schritt 10: Spine", frame)
        key = cv2.waitKey(1) & 0xFF
        if key == ord("q"):
            break
        if key == ord("c"):
            print("Kalibriert" if posture.calibrate() else "Kalibrieren nicht möglich")
finally:
    spine.close()
    cap.release()
    detector.close()
    cv2.destroyAllWindows()
    if reachy:
        reachy.sleep()
