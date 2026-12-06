"""
camera.py – opens any camera source behind the same interface (read / isOpened / release).

  open_camera("0")          -> local webcam 0
  open_camera("http://...") -> phone stream (DroidCam / IP Webcam)
  open_camera("oak")        -> Luxonis OAK-D, RGB camera via DepthAI v3
  open_camera("reachy")     -> Reachy Mini head camera (USB), found by name, so the /dev/video number doesn't matter

The OAK-D is NOT a normal webcam: cv2.VideoCapture does not see it, so it goes through DepthAI.
"""
import glob
import os

import cv2

OAK_SIZE = (640, 480)   # plenty for MediaPipe, keeps latency low
OAK_FPS = 30


class OakCamera:
    def __init__(self, size=OAK_SIZE, fps=OAK_FPS):
        import depthai as dai   # only imported when you actually use the OAK

        self._pipeline = dai.Pipeline()
        cam = self._pipeline.create(dai.node.Camera).build(dai.CameraBoardSocket.CAM_A)
        out = cam.requestOutput(size, dai.ImgFrame.Type.BGR888p, fps=fps)
        self._queue = out.createOutputQueue(maxSize=4, blocking=False)
        self._pipeline.start()

    def isOpened(self):
        return self._pipeline.isRunning()

    def read(self):
        msg = self._queue.get()            # waits for the next frame
        if msg is None:
            return False, None
        return True, msg.getCvFrame()

    def release(self):
        try:
            self._pipeline.stop()
        except Exception:
            pass


def find_reachy():
    """Number of the Reachy Mini camera's video device (/dev/videoN), or None if it is not plugged in."""
    found = []
    for d in glob.glob("/sys/class/video4linux/video*"):
        try:
            name = open(os.path.join(d, "name")).read()
            index = open(os.path.join(d, "index")).read().strip()
        except OSError:
            continue
        if "reachy" in name.lower() and index == "0":     # index 0 = the picture node (1 = metadata)
            found.append(int(d.rsplit("video", 1)[1]))
    return min(found) if found else None


def open_camera(source="0"):
    source = str(source)
    if source.lower() == "oak":
        return OakCamera()
    if source.lower() == "reachy":
        n = find_reachy()
        if n is None:
            raise RuntimeError("Reachy Mini camera not found (is the USB cable plugged in?)")
        return cv2.VideoCapture(n, cv2.CAP_V4L2)
    if source.isdigit():
        return cv2.VideoCapture(int(source))
    return cv2.VideoCapture(source)


class ThreadedCamera:
    """
    Reads a camera in its own thread and always keeps only the NEWEST frame.
    With several cameras no camera waits for another one, and nothing lags behind.

      cam = ThreadedCamera("oak")
      frame_id, frame = cam.latest()     # (0, None) until the first frame arrives
    """

    def __init__(self, source, name=""):
        import threading

        self.name = name or str(source)
        self._cap = open_camera(source)
        if not self._cap.isOpened():
            raise RuntimeError(f"Could not open camera '{source}' ({self.name})")
        self._lock = threading.Lock()
        self._frame = None
        self._id = 0
        self._running = True
        self._thread = threading.Thread(target=self._loop, daemon=True)
        self._thread.start()

    def _loop(self):
        import time as _time
        while self._running:
            try:
                ok, frame = self._cap.read()
            except Exception:                 # camera closed while shutting down, or a hiccup
                if not self._running:
                    break
                _time.sleep(0.05)
                continue
            if not ok or frame is None:
                continue
            with self._lock:
                self._frame = frame
                self._id += 1

    def latest(self):
        with self._lock:
            return self._id, (None if self._frame is None else self._frame.copy())

    def release(self):
        self._running = False
        self._thread.join(timeout=1.0)
        self._cap.release()
