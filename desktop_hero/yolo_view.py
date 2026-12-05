"""
yolo_view.py – diagnosis: what does YOLO see? Draws EVERY detection with class + confidence.

Start:   python yolo_view.py oak
         python yolo_view.py oak 0.15     (lower confidence threshold, default 0.25)
Test:    hold the cup/bottle (1) on the table, (2) in your hand, (3) at your mouth
         -> where does "cup"/"bottle" show up, and where does it disappear?
Keys:    q = quit
"""
import sys

import cv2
from ultralytics import YOLO

from camera import open_camera

_SRC = sys.argv[1] if len(sys.argv) > 1 else "0"
CONF = float(sys.argv[2]) if len(sys.argv) > 2 else 0.25
WATCH = {"cup", "bottle", "wine glass"}

model = YOLO("yolo11n.pt")
cap = open_camera(_SRC)
if not cap.isOpened():
    sys.exit(f"Could not open camera {_SRC}")

while True:
    ok, frame = cap.read()
    if not ok:
        break
    res = model(frame, verbose=False, conf=CONF)[0]
    for box in res.boxes:
        name = res.names[int(box.cls)]
        conf = float(box.conf)
        x1, y1, x2, y2 = map(int, box.xyxy[0].tolist())
        color = (230, 160, 40) if name in WATCH else (120, 120, 120)
        cv2.rectangle(frame, (x1, y1), (x2, y2), color, 3 if name in WATCH else 1)
        cv2.putText(frame, f"{name} {conf:.2f}", (x1, max(15, y1 - 5)),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.55, color, 2)
    cv2.putText(frame, f"conf >= {CONF}", (10, 25), cv2.FONT_HERSHEY_SIMPLEX, 0.7, (255, 255, 255), 2)
    cv2.imshow("YOLO view", frame)
    if cv2.waitKey(1) & 0xFF == ord("q"):
        break

cap.release()
cv2.destroyAllWindows()
