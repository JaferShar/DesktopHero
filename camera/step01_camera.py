"""
Schritt 1 – Kamera öffnen und Bild anzeigen.

Start:   python step01_camera.py        (Laptop-Webcam)
         python step01_camera.py 1      (andere Kamera)
         python <skript> http://<handy-ip>:4747/video   (Handy als Kamera)
Beenden: q
"""
import sys
import time

import cv2

from camera import open_camera

# Kamera-Quelle: Zahl = lokale Kamera (0, 1, ...), "oak" = OAK-D, sonst URL (Handy)
_SRC = sys.argv[1] if len(sys.argv) > 1 else "0"
CAM_SOURCE = int(_SRC) if _SRC.isdigit() else _SRC

cap = open_camera(_SRC)
if not cap.isOpened():
    sys.exit(f"Kamera {CAM_SOURCE} lässt sich nicht öffnen")

last = time.time()
while True:
    ok, frame = cap.read()
    if not ok:
        break

    now = time.time()
    fps = 1.0 / max(now - last, 1e-6)
    last = now

    cv2.putText(frame, f"FPS: {fps:.0f}", (10, 30),
                cv2.FONT_HERSHEY_SIMPLEX, 0.8, (0, 255, 0), 2)
    cv2.imshow("Desktop Hero - Schritt 1", frame)
    if cv2.waitKey(1) & 0xFF == ord("q"):
        break

cap.release()
cv2.destroyAllWindows()
