"""
Live camera frames from NormaCore Station (read only).

Station owns the USB cameras and publishes every camera on a normfs queue
`usbvideo/<md5(unique_id)>` as JPEG frames. This module follows those queues in a
background thread and keeps the newest JPEG per camera. It never sends commands.

    cams = StationCams(); cams.start()
    cams.frame("arm")   # -> (jpeg_bytes, age_s, info) or None

Role assignment ("arm" / "top") is stored in cams.json next to this file.
Logs go to stderr only (stdout is the MCP channel in robot_mcp_server.py).
"""
import asyncio
import glob
import json
import logging
import os
import sys
import threading
import time

HERE = os.path.dirname(os.path.abspath(__file__))
NORMA_CORE = os.environ.get(
    "NORMA_CORE_ROOT",
    os.path.join(HERE, "..", "robot-pizza-cup", "elrobot", "norma-core"))
NORMA_CORE = os.path.abspath(NORMA_CORE)
for p in (os.path.join(NORMA_CORE, "software", "station", "shared"), NORMA_CORE):
    if p not in sys.path:
        sys.path.append(p)

STATION_HOST = os.environ.get("STATION_HOST", "localhost")
ROLES_FILE = os.path.join(HERE, "cams.json")
ROLES = ("arm", "top")

log = logging.getLogger("elrobot.cams")


class StationCams(threading.Thread):
    def __init__(self, host=STATION_HOST):
        super().__init__(daemon=True, name="station-cams")
        self.host = host
        self.connected = False
        self.error = None
        self._lock = threading.Lock()
        self._frames = {}        # qid -> dict(jpeg, t, w, h, name)
        self._roles = self._load_roles()

    # ---------------------------------------------------------------- public
    def frame(self, role):
        """Newest frame for a role: (jpeg, age_seconds, info) or None."""
        qid = self.role_qid(role)
        with self._lock:
            f = self._frames.get(qid) if qid else None
            if not f:
                return None
            return f["jpeg"], time.time() - f["t"], dict(qid=qid, name=f["name"], w=f["w"], h=f["h"])

    def role_qid(self, role):
        return self._assign().get(role)

    def _assign(self):
        """Role -> queue: saved choices that are live first, then the other live cameras in order."""
        live = self.live_cameras()
        out = {r: self._roles.get(r) for r in ROLES if self._roles.get(r) in live}
        free = [q for q in live if q not in out.values()]
        for r in ROLES:
            if r not in out and free:
                out[r] = free.pop(0)
        return out

    def live_cameras(self, max_age=3.0):
        now = time.time()
        with self._lock:
            return sorted(q for q, f in self._frames.items() if now - f["t"] < max_age)

    def swap(self):
        """Exchange the arm and top cameras and remember the choice."""
        a, b = self.role_qid("arm"), self.role_qid("top")
        self._roles = {"arm": b, "top": a}
        try:
            with open(ROLES_FILE, "w") as fh:
                json.dump(self._roles, fh, indent=2)
        except OSError as e:
            log.warning("could not save %s: %s", ROLES_FILE, e)

    def status(self):
        roles = self._assign()
        with self._lock:
            sizes = {r: f"{self._frames[q]['w']}×{self._frames[q]['h']}"
                     for r, q in roles.items() if q in self._frames}
        return dict(
            station=self.connected, error=self.error,
            cameras=self.live_cameras(),
            roles={r: roles.get(r) for r in ROLES}, sizes=sizes,
        )

    # -------------------------------------------------------------- internals
    @staticmethod
    def _load_roles():
        try:
            with open(ROLES_FILE) as fh:
                return json.load(fh)
        except (OSError, ValueError):
            return {}

    @staticmethod
    def _queue_ids():
        """Camera queues Station has created (one folder per camera ever seen)."""
        pattern = os.path.join(NORMA_CORE, "bin", "station_data", "*", "usbvideo", "*")
        return sorted({"usbvideo/" + os.path.basename(p) for p in glob.glob(pattern) if os.path.isdir(p)})

    def run(self):
        while True:
            try:
                asyncio.run(self._main())
            except Exception as e:  # station down, import problem, ...
                self.error = f"{type(e).__name__}: {e}"
            self.connected = False
            time.sleep(2.0)

    async def _main(self):
        from station_py import new_station_client
        from target.gen_python.protobuf.drivers.usbvideo import usbvideo

        quiet = logging.getLogger("elrobot.cams.client")
        quiet.setLevel(logging.WARNING)
        client = await new_station_client(self.host, quiet)
        self.connected, self.error = True, None
        log.info("connected to Station at %s", self.host)

        followed = {}
        while True:
            for qid in self._queue_ids():
                if qid not in followed:
                    q = asyncio.Queue(maxsize=4)
                    err = client.follow(qid, q)
                    followed[qid] = asyncio.create_task(self._consume(qid, q, err, usbvideo))
            for qid, task in followed.items():
                if task.done():
                    raise RuntimeError(f"{qid}: {task.exception()}")
            await asyncio.sleep(5.0)   # also picks up cameras plugged in later

    async def _consume(self, qid, q, err, usbvideo):
        while True:
            if not err.empty():
                raise RuntimeError(err.get_nowait())
            try:
                entry = await asyncio.wait_for(q.get(), timeout=1.0)
            except asyncio.TimeoutError:
                continue
            if entry is None:
                raise RuntimeError("stream ended")
            env = usbvideo.RxEnvelopeReader(memoryview(bytes(entry.Data)))
            if env.get_type() != usbvideo.RxEnvelopeType.ET_FRAMES:
                continue
            frames = env.get_frames()
            data = frames.get_frames_data() if frames else None
            if not data:
                continue
            fmt = frames.get_format()
            cam = env.get_camera()
            with self._lock:
                self._frames[qid] = dict(
                    jpeg=bytes(data[-1]), t=time.time(),
                    w=fmt.get_width() if fmt else 0, h=fmt.get_height() if fmt else 0,
                    name=(cam.get_product() if cam else "") or qid)


if __name__ == "__main__":   # quick check: python station_cams.py
    logging.basicConfig(stream=sys.stderr, level=logging.INFO)
    c = StationCams()
    c.start()
    while True:
        time.sleep(1)
        print(c.status(), {r: (c.frame(r) or (None, None, None))[2] for r in ROLES})
