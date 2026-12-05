"""
camera.py – eine Funktion für alle Kamera-Quellen.

    cap = open_camera("0")      # lokale Kamera mit Index 0 (OpenCV / V4L2)
    cap = open_camera("oak")    # OAK-D (Farbkamera über depthai)
    cap = open_camera("http://<handy-ip>:4747/video")   # Stream-URL

Alle Quellen verhalten sich wie cv2.VideoCapture:
    cap.isOpened(), ok, frame = cap.read(), cap.release()
frame ist immer ein BGR-Bild (numpy-Array), wie OpenCV es erwartet.
"""
import cv2

OAK_SIZE = (1280, 720)   # Auflösung der OAK-Farbkamera
OAK_FPS = 30


class OakCapture:
    """OAK-D-Farbkamera mit derselben Schnittstelle wie cv2.VideoCapture (depthai v3)."""

    def __init__(self, size=OAK_SIZE, fps=OAK_FPS):
        self._pipeline = None
        self._queue = None
        try:
            import depthai as dai
        except ImportError:
            print("depthai nicht installiert (pip install depthai)")
            return
        try:
            pipeline = dai.Pipeline()
            cam = pipeline.create(dai.node.Camera).build(dai.CameraBoardSocket.CAM_A)
            out = cam.requestOutput(size, dai.ImgFrame.Type.BGR888i, fps=fps)
            self._queue = out.createOutputQueue(maxSize=4, blocking=False)
            pipeline.start()
            self._pipeline = pipeline
        except Exception as exc:   # keine OAK, keine Rechte, schon von anderem Programm belegt ...
            print(f"OAK lässt sich nicht öffnen: {exc}")
            self._queue = None

    def isOpened(self):
        return self._pipeline is not None and self._pipeline.isRunning()

    def read(self):
        if not self.isOpened():
            return False, None
        msg = self._queue.get()          # wartet auf das nächste Bild
        if msg is None:
            return False, None
        return True, msg.getCvFrame()

    def release(self):
        if self._pipeline is not None:
            self._pipeline.stop()
            self._pipeline = None


def open_camera(src):
    """src: "oak", eine Zahl (als int oder String) oder eine URL."""
    src = str(src).strip()
    if src.lower() == "oak":
        return OakCapture()
    if src.isdigit():
        return cv2.VideoCapture(int(src), cv2.CAP_V4L2)
    return cv2.VideoCapture(src)
