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
