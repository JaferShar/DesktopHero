"""
Schritt 3 – Haltungswinkel berechnen und anzeigen (noch KEINE Bewertung).

Setz dich SEITLICH zur Kamera. Angezeigt werden:
  neck  = Winkel Schulter->Ohr zur Senkrechten
  torso = Winkel Hüfte->Schulter zur Senkrechten

Test: gerade sitzen, dann Kopf nach vorne schieben, dann nach vorne lehnen.
Notiert euch die Werte – die braucht ihr in Schritt 4.

Start:   python step03_posture_angle.py
Beenden: q
"""
import sys

import cv2

from camera import open_camera

from geometry import angle_to_vertical
from pose import (EAR_L, EAR_R, HIP_L, HIP_R, SHOULDER_L, SHOULDER_R,
                  PoseDetector, draw_skeleton)

# Kamera-Quelle: Zahl = lokale Kamera (0, 1, ...), "oak" = OAK-D, sonst URL (Handy)
_SRC = sys.argv[1] if len(sys.argv) > 1 else "0"
CAM_SOURCE = int(_SRC) if _SRC.isdigit() else _SRC

detector = PoseDetector()
cap = open_camera(_SRC)
if not cap.isOpened():
    sys.exit(f"Kamera {CAM_SOURCE} lässt sich nicht öffnen")

while True:
    ok, frame = cap.read()
    if not ok:
        break

    kps = detector.detect(frame)
    draw_skeleton(frame, kps)

    if kps is not None:
        for name, (e, s, hp) in {"L": (EAR_L, SHOULDER_L, HIP_L),
                                 "R": (EAR_R, SHOULDER_R, HIP_R)}.items():
            vis = min(kps[e][2], kps[s][2], kps[hp][2])
            if vis < 0.5:
                continue
            neck = angle_to_vertical(kps[s], kps[e])
            torso = angle_to_vertical(kps[hp], kps[s])
            y = 30 if name == "L" else 60
            cv2.putText(frame, f"{name}: neck {neck:5.1f}  torso {torso:5.1f}  (vis {vis:.2f})",
                        (10, y), cv2.FONT_HERSHEY_SIMPLEX, 0.7, (0, 255, 255), 2)
    else:
        cv2.putText(frame, "keine Person erkannt", (10, 30),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.8, (0, 0, 255), 2)

    cv2.imshow("Desktop Hero - Schritt 3", frame)
    if cv2.waitKey(1) & 0xFF == ord("q"):
        break

cap.release()
detector.close()
cv2.destroyAllWindows()
