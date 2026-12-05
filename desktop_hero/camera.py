"""
camera.py – opens any camera source behind the same interface (read / isOpened / release).

  open_camera("0")          -> local webcam 0
  open_camera("http://...") -> phone stream (DroidCam / IP Webcam)
  open_camera("oak")        -> Luxonis OAK-D, RGB camera via DepthAI v3

The OAK-D is NOT a normal webcam: cv2.VideoCapture does not see it, so it goes through DepthAI.
"""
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


def open_camera(source="0"):
    source = str(source)
    if source.lower() == "oak":
        return OakCamera()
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
