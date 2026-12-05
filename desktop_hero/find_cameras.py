"""
find_cameras.py – shows which cameras are attached and what each one sees.

Start:   python find_cameras.py
         -> lists all OpenCV cameras (index 0..9) and the OAK-D
         -> then opens a preview window per camera, one after the other
            (any key = next camera)

Afterwards you know: which index is the Reachy, which is the overhead camera, etc.
"""
import glob

import cv2

print("=== Video devices (/dev/video*) ===")
for dev in sorted(glob.glob("/dev/video*")):
    print(" ", dev)
print("Tip: 'v4l2-ctl --list-devices' (package v4l-utils) also shows names like 'Reachy Mini'.\n")

print("=== OpenCV cameras ===")
working = []
for i in range(10):
    cap = cv2.VideoCapture(i, cv2.CAP_V4L2)
    if not cap.isOpened():
        cap.release()
        continue
    ok, frame = cap.read()
    if ok and frame is not None:
        h, w = frame.shape[:2]
        print(f"  index {i}: OK  ({w}x{h})")
        working.append((i, frame))
    cap.release()
if not working:
    print("  no OpenCV camera found")

print("\n=== OAK-D ===")
try:
    import depthai as dai
    devices = dai.Device.getAllAvailableDevices()
    if devices:
        for d in devices:
            print(f"  OAK found: {d.getDeviceId()}  -> use the argument 'oak'")
    else:
        print("  no OAK found (USB rule set? replugged?)")
except ImportError:
    print("  depthai not installed (pip install depthai)")

print("\n=== Previews (any key = next) ===")
for i, frame in working:
    cv2.putText(frame, f"index {i}", (10, 40), cv2.FONT_HERSHEY_SIMPLEX, 1.2, (0, 255, 0), 3)
    cv2.imshow("Camera preview", frame)
    cv2.waitKey(0)
cv2.destroyAllWindows()
