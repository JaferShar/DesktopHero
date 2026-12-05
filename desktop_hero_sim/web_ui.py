"""
Browser UI for the ElRobot simulation: 3D sim view (left), arm camera and
top camera from NormaCore Station (right), joint bars (bottom).

Runs inside the process that owns the MuJoCo model (robot_mcp_server.py with
ELROBOT_UI=web, the default) and only READS the simulation state.

    python web_ui.py            # sim + UI without the MCP server (for testing)
    python web_ui.py --demo     # same, and the arm keeps picking/placing the snack

Open http://localhost:8090  (ELROBOT_UI_PORT to change it).
Rendering is offscreen (MUJOCO_GL=egl, set before mujoco is imported).
Never print() here: in the MCP server stdout is the protocol channel.
"""
import json
import logging
import os
import queue
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import numpy as np

log = logging.getLogger("elrobot.ui")

PORT = int(os.environ.get("ELROBOT_UI_PORT", "8090"))
RENDER_W, RENDER_H, FPS = 960, 720, 30
BG = np.array([0.075, 0.085, 0.11])          # page background = fog = empty sky
JOINTS = [f"rev_motor_0{i}" for i in range(1, 9)]
LABELS = ["J1", "J2", "J3", "J4", "J5", "J6", "J7", "Gripper"]
HOME_VIEW = dict(lookat=(0.0, 0.13, 0.06), distance=0.78, azimuth=-130.0, elevation=-32.0)


def _placeholder(text, sub=""):
    import cv2
    img = np.zeros((480, 640, 3), np.uint8)
    img[:] = (BG[::-1] * 255 * 1.4).astype(np.uint8)
    font = cv2.FONT_HERSHEY_SIMPLEX
    for t, y, s, c in ((text, 230, 0.9, (200, 205, 215)), (sub, 270, 0.55, (130, 140, 155))):
        (w, _), _ = cv2.getTextSize(t, font, s, 1)
        cv2.putText(img, t, ((640 - w) // 2, y), font, s, c, 1, cv2.LINE_AA)
    return cv2.imencode(".jpg", img)[1].tobytes()


class WebUI:
    def __init__(self, model, data, lock, status_fn=None, cams=None, port=PORT, controls=None):
        self.model, self.data, self.lock = model, data, lock
        self.status_fn = status_fn or (lambda: {})
        self.cams = cams
        self.port = port
        self.controls = controls or {}     # real mode: {"stop": fn, "resume": fn}
        self.mode = os.environ.get("ELROBOT_MODE", "sim")
        self._jpeg, self._seq = None, 0
        self._cond = threading.Condition()
        self._viewers = 0
        self._moves = queue.Queue()            # camera moves, applied in the render thread
        self.render_fps = 0.0
        self._jids = [model.joint(n).id for n in JOINTS]
        self._qadr = [model.jnt_qposadr[j] for j in self._jids]
        self._ph = {}

    # ------------------------------------------------------------- lifecycle
    def start(self):
        threading.Thread(target=self._render_loop, daemon=True, name="ui-render").start()
        handler = type("H", (_Handler,), {"ui": self})
        srv = ThreadingHTTPServer(("0.0.0.0", self.port), handler)
        srv.daemon_threads = True
        threading.Thread(target=srv.serve_forever, daemon=True, name="ui-http").start()
        log.info("web UI on http://localhost:%d", self.port)
        return self

    # ------------------------------------------------------------- rendering
    def _render_loop(self):
        import cv2
        import mujoco
        m = self.model
        m.vis.global_.offwidth = max(m.vis.global_.offwidth, RENDER_W)
        m.vis.global_.offheight = max(m.vis.global_.offheight, RENDER_H)
        m.vis.rgba.fog[:] = [*BG, 1]
        m.vis.map.fogstart, m.vis.map.fogend = 1.2, 3.0
        r = mujoco.Renderer(m, RENDER_H, RENDER_W)
        cam = mujoco.MjvCamera()
        cam.type = mujoco.mjtCamera.mjCAMERA_FREE
        self._home(cam)
        bg = (BG * 255).astype(np.uint8)
        n, t_fps = 0, time.time()
        while True:
            t0 = time.time()
            if self._viewers == 0:
                time.sleep(0.1)
                continue
            with self.lock:
                r.update_scene(self.data, cam)
            r.scene.flags[mujoco.mjtRndFlag.mjRND_FOG] = True
            while not self._moves.empty():                 # mouse input from the browser
                act, dx, dy = self._moves.get_nowait()
                try:
                    if act == "home":
                        self._home(cam)
                    else:
                        self._move_camera(mujoco, m, act, dx, dy, r.scene, cam)
                except Exception as e:
                    log.warning("view move failed: %s", e)
            px = r.render()
            px[px.max(axis=2) == 0] = bg                   # empty sky -> background colour
            jpeg = cv2.imencode(".jpg", px[:, :, ::-1], [cv2.IMWRITE_JPEG_QUALITY, 85])[1].tobytes()
            with self._cond:
                self._jpeg, self._seq = jpeg, self._seq + 1
                self._cond.notify_all()
            n += 1
            if time.time() - t_fps > 1.0:
                self.render_fps, n, t_fps = n / (time.time() - t_fps), 0, time.time()
            time.sleep(max(0.0, 1 / FPS - (time.time() - t0)))

    @staticmethod
    def _move_camera(mujoco, m, act, dx, dy, scene, cam):
        try:                                   # mujoco >= 4: no scene argument
            mujoco.mjv_moveCamera(m, int(act), dx, dy, cam)
        except TypeError:                      # mujoco 3.x
            mujoco.mjv_moveCamera(m, int(act), dx, dy, scene, cam)

    @staticmethod
    def _home(cam):
        cam.lookat[:] = HOME_VIEW["lookat"]
        cam.distance = HOME_VIEW["distance"]
        cam.azimuth = HOME_VIEW["azimuth"]
        cam.elevation = HOME_VIEW["elevation"]

    def move_view(self, kind, dx, dy):
        import mujoco
        act = {"orbit": mujoco.mjtMouse.mjMOUSE_ROTATE_V,
               "pan": mujoco.mjtMouse.mjMOUSE_MOVE_V,
               "zoom": mujoco.mjtMouse.mjMOUSE_ZOOM}.get(kind, "home")
        self._moves.put((act, float(dx), float(dy)))

    # ------------------------------------------------------------- data for the page
    def status(self):
        m = self.model
        with self.lock:
            q = [float(self.data.qpos[a]) for a in self._qadr]
            extra = self.status_fn()
        joints = [dict(name=n, label=l, q=v, lo=float(m.jnt_range[j][0]), hi=float(m.jnt_range[j][1]))
                  for n, l, v, j in zip(JOINTS, LABELS, q, self._jids)]
        return dict(mode=self.mode, joints=joints, render_fps=round(self.render_fps, 1),
                    cams=self.cams.status() if self.cams else dict(station=False, error="camera reader off"),
                    **extra)

    def cam_frame(self, role):
        if self.cams is None:
            return self._ph_get("Cameras disabled", "ELROBOT_CAMS=0")
        f = self.cams.frame(role)
        if f is None or f[1] > 3.0:
            if not self.cams.connected:
                return self._ph_get("Station offline", "start it: bash scripts/run.sh")
            return self._ph_get("No signal", f"no live camera for '{role}'")
        return f[0]

    def _ph_get(self, a, b):
        if (a, b) not in self._ph:
            self._ph[(a, b)] = _placeholder(a, b)
        return self._ph[(a, b)]


class _Handler(BaseHTTPRequestHandler):
    ui: WebUI = None

    def log_message(self, *a):          # keep stdout/stderr clean
        pass

    def _send(self, body, ctype, code=200):
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        path = self.path.split("?")[0]
        try:
            if path == "/":
                self._send(PAGE.encode(), "text/html; charset=utf-8")
            elif path == "/status":
                self._send(json.dumps(self.ui.status()).encode(), "application/json")
            elif path == "/sim.mjpg":
                self._stream_sim()
            elif path in ("/cam/arm.mjpg", "/cam/top.mjpg"):
                self._stream_cam(path.split("/")[2].split(".")[0])
            else:
                self._send(b"not found", "text/plain", 404)
        except (BrokenPipeError, ConnectionResetError):
            pass

    def do_POST(self):
        n = int(self.headers.get("Content-Length", 0) or 0)
        try:
            body = json.loads(self.rfile.read(n) or b"{}")
        except ValueError:
            body = {}
        if self.path == "/view":
            self.ui.move_view(body.get("kind"), body.get("dx", 0), body.get("dy", 0))
        elif self.path == "/cams/swap" and self.ui.cams:
            self.ui.cams.swap()
        elif self.path == "/control":
            fn = self.ui.controls.get(body.get("action"))
            if fn is None:
                return self._send(b'{"ok": false}', "application/json", 404)
            try:
                fn()
            except Exception as e:
                log.warning("control %s failed: %s", body.get("action"), e)
                return self._send(json.dumps({"ok": False, "error": str(e)}).encode(), "application/json", 500)
        self._send(b"{}", "application/json")

    def _mjpeg_head(self):
        self.send_response(200)
        self.send_header("Content-Type", "multipart/x-mixed-replace; boundary=frame")
        self.send_header("Cache-Control", "no-store")
        self.end_headers()

    def _part(self, jpeg):
        self.wfile.write(b"--frame\r\nContent-Type: image/jpeg\r\nContent-Length: %d\r\n\r\n" % len(jpeg))
        self.wfile.write(jpeg)
        self.wfile.write(b"\r\n")

    def _stream_sim(self):
        ui = self.ui
        self._mjpeg_head()
        ui._viewers += 1
        try:
            seq = -1
            while True:
                with ui._cond:
                    ui._cond.wait_for(lambda: ui._seq != seq, timeout=1.0)
                    jpeg, seq = ui._jpeg, ui._seq
                if jpeg:
                    self._part(jpeg)
        finally:
            ui._viewers -= 1

    def _stream_cam(self, role):
        last = None
        self._mjpeg_head()
        while True:
            jpeg = self.ui.cam_frame(role)
            if jpeg is not last:
                self._part(jpeg)
                last = jpeg
            time.sleep(1 / 30)


PAGE = r"""<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Desktop Hero · ElRobot</title>
<style>
  :root { --bg:#13161c; --panel:#1b1f27; --line:#2a303b; --text:#e6e9ef; --dim:#8a93a3;
          --accent:#5aa9ff; --ok:#3ecf8e; --warn:#f5a524; --bad:#f2555a; }
  * { box-sizing:border-box; }
  html,body { margin:0; height:100%; background:var(--bg); color:var(--text);
              font:14px/1.4 system-ui, -apple-system, "Segoe UI", sans-serif; }
  body { display:flex; flex-direction:column; }
  header { display:flex; align-items:center; gap:14px; padding:12px 20px; border-bottom:1px solid var(--line); }
  header h1 { font-size:16px; font-weight:600; margin:0; letter-spacing:.2px; }
  header h1 span { color:var(--dim); font-weight:400; }
  .pill { padding:3px 10px; border-radius:999px; font-size:12px; font-weight:600; letter-spacing:.5px;
          text-transform:uppercase; background:#24324a; color:var(--accent); }
  .pill.twin { background:#2c2a45; color:#a99bff; } .pill.real { background:#45262a; color:var(--bad); }
  .spacer { flex:1; }
  .stat { display:flex; align-items:center; gap:7px; color:var(--dim); font-size:13px; }
  .dot { width:8px; height:8px; border-radius:50%; background:var(--bad); }
  .dot.on { background:var(--ok); }
  main { flex:1; min-height:0; display:grid; grid-template-columns:minmax(0,1fr) minmax(300px,32vw);
         gap:14px; padding:14px 20px 18px; }
  .card { background:var(--panel); border:1px solid var(--line); border-radius:12px; overflow:hidden;
          display:flex; flex-direction:column; min-height:0; }
  .card h2 { margin:0; padding:10px 14px; font-size:12px; font-weight:600; color:var(--dim);
             text-transform:uppercase; letter-spacing:.8px; display:flex; align-items:center; gap:8px; }
  .card h2 .meta { margin-left:auto; text-transform:none; letter-spacing:0; font-weight:400; font-size:12px; }
  .view { position:relative; flex:1; min-height:0; background:#13161c; }
  .view img { position:absolute; inset:0; width:100%; height:100%; object-fit:contain; display:block; }
  #sim { cursor:grab; user-select:none; -webkit-user-drag:none; }
  #sim:active { cursor:grabbing; }
  .hint { position:absolute; left:12px; bottom:10px; font-size:12px; color:var(--dim);
          background:rgba(19,22,28,.7); padding:4px 9px; border-radius:6px; pointer-events:none; }
  .right { display:grid; grid-template-rows:1fr 1fr; gap:14px; min-height:0; }
  button { background:#262c37; color:var(--text); border:1px solid var(--line); border-radius:7px;
           padding:4px 10px; font:inherit; font-size:12px; cursor:pointer; }
  button:hover { border-color:var(--accent); }
  .joints { display:grid; grid-template-columns:repeat(8,1fr); gap:10px; padding:12px 14px 14px;
            border-top:1px solid var(--line); }
  .j .top { display:flex; justify-content:space-between; font-size:12px; color:var(--dim); }
  .j .top b { color:var(--text); font-weight:600; font-variant-numeric:tabular-nums; }
  .bar { position:relative; height:6px; margin-top:6px; background:#262c37; border-radius:3px; }
  .bar i { position:absolute; top:-3px; width:4px; height:12px; margin-left:-2px; border-radius:2px;
           background:var(--accent); transition:left .1s linear; }
  .bar i.edge { background:var(--warn); }
  .bar .zero { position:absolute; top:-2px; width:1px; height:10px; background:#4a5263; }
  .info { color:var(--dim); font-size:12px; }
  .estop { background:#c8323a; border-color:#ff6b72; color:#fff; font-weight:700; font-size:14px;
           padding:7px 18px; letter-spacing:1px; }
  .estop:hover { background:#e0353f; border-color:#fff; }
  .latched { color:var(--bad); font-weight:600; }
</style></head>
<body>
<header>
  <h1>Desktop Hero <span>· ElRobot</span></h1>
  <span id="mode" class="pill">sim</span>
  <div class="spacer"></div>
  <div class="stat" id="held"></div>
  <div class="stat" id="real" style="display:none"><span class="dot" id="realdot"></span><span id="realtext"></span></div>
  <div class="stat"><span class="dot" id="stdot"></span><span id="sttext">Station</span></div>
  <span id="ctl" style="display:none">
    <button id="release" title="torque off: the arm goes limp">Release</button>
    <button id="enable" style="display:none" title="torque on, holding the present pose">Torque on</button>
    <button id="resume" style="display:none">Resume</button>
    <button id="estop" class="estop" title="real arm holds its position (also: Space)">STOP</button>
  </span>
</header>
<main>
  <section class="card">
    <h2>Simulation <span class="meta" id="fps"></span><button id="home">Reset view</button></h2>
    <div class="view">
      <img id="sim" src="/sim.mjpg" alt="simulation" draggable="false">
      <div class="hint">drag: rotate · shift/right-drag: pan · wheel: zoom · double-click: reset</div>
    </div>
    <div class="joints" id="joints"></div>
  </section>
  <div class="right">
    <section class="card">
      <h2>Arm camera <span class="meta" id="arm-meta"></span><button id="swap" title="swap arm and top camera">⇅ Swap</button></h2>
      <div class="view"><img src="/cam/arm.mjpg" alt="arm camera"></div>
    </section>
    <section class="card">
      <h2>Top camera · Station <span class="meta" id="top-meta"></span></h2>
      <div class="view"><img src="/cam/top.mjpg" alt="top camera"></div>
    </section>
  </div>
</main>
<script>
const $ = id => document.getElementById(id);
const post = (url, body) => fetch(url, {method:"POST", body: JSON.stringify(body||{})});

// --- view control (mouse on the sim image) ---
const sim = $("sim");
let drag = null;
sim.addEventListener("contextmenu", e => e.preventDefault());
sim.addEventListener("pointerdown", e => { drag = {x:e.clientX, y:e.clientY, pan: e.button===2 || e.shiftKey};
                                           sim.setPointerCapture(e.pointerId); });
sim.addEventListener("pointerup", () => drag = null);
sim.addEventListener("pointermove", e => {
  if (!drag) return;
  const h = sim.clientHeight, dx = (e.clientX - drag.x) / h, dy = (e.clientY - drag.y) / h;
  drag.x = e.clientX; drag.y = e.clientY;
  if (dx || dy) post("/view", {kind: drag.pan ? "pan" : "orbit", dx, dy});
});
sim.addEventListener("wheel", e => { e.preventDefault(); post("/view", {kind:"zoom", dx:0, dy: -e.deltaY/1000}); },
                     {passive:false});
sim.addEventListener("dblclick", () => post("/view", {kind:"home"}));
$("home").onclick = () => post("/view", {kind:"home"});
$("swap").onclick = () => post("/cams/swap");
$("estop").onclick = () => post("/control", {action:"stop"});
$("release").onclick = () => { if (confirm("Torque OFF? The arm will sag or fall: put your hand on it first."))
                                 post("/control", {action:"release"}); };
$("enable").onclick = () => { if (confirm("Torque ON? The arm holds the pose it is in now."))
                                post("/control", {action:"enable"}); };
$("resume").onclick = () => { if (confirm("Resume? The arm stays where it is; the next motion starts from here."))
                                post("/control", {action:"resume"}); };
document.addEventListener("keydown", e => {            // Space = STOP while the controls are shown
  if (e.code === "Space" && $("ctl").style.display !== "none") { e.preventDefault(); post("/control", {action:"stop"}); }
});

// --- joint bars ---
const deg = r => (r*180/Math.PI).toFixed(1) + "°";
function buildJoints(js) {
  $("joints").innerHTML = js.map((j,i) =>
    `<div class="j" title="${j.name}  [${deg(j.lo)} … ${deg(j.hi)}]">
       <div class="top"><span>${j.label}</span><b id="jv${i}"></b></div>
       <div class="bar"><span class="zero" style="left:${100*(0-j.lo)/(j.hi-j.lo)}%"></span><i id="jb${i}"></i></div>
     </div>`).join("");
}
let built = false;
async function tick() {
  try {
    const s = await (await fetch("/status")).json();
    if (!built) { buildJoints(s.joints); built = true; }
    s.joints.forEach((j,i) => {
      const f = Math.min(1, Math.max(0, (j.q - j.lo) / (j.hi - j.lo)));
      $("jv"+i).textContent = j.label === "Gripper" ? (100*f).toFixed(0) + "% closed" : deg(j.q);
      const b = $("jb"+i); b.style.left = (100*f) + "%"; b.classList.toggle("edge", f < .04 || f > .96);
    });
    const m = $("mode"); m.textContent = s.mode; m.className = "pill " + s.mode;
    $("fps").textContent = s.render_fps ? s.render_fps + " fps" : "";
    $("held").textContent = s.holding ? "holding: " + s.holding : "";
    const ra = s.real_arm;
    $("real").style.display = ra ? "" : "none";
    if (ra) {
      const latched = ra.controls && ra.stopped;
      $("realdot").classList.toggle("on", ra.ok && !latched);
      $("realtext").textContent = latched ? "STOPPED · " + ra.stopped
        : ra.ok ? `Real arm · live (${ra.age_ms} ms)${ra.controls ? (ra.torque_on ? ` · torque on (${ra.torque_on}/8)` : " · torque off") : ""}`
        : "Real arm · " + ra.error;
      $("realtext").className = latched && ra.enabled ? "latched" : "";
      if (ra.controls && !ra.enabled) $("realtext").textContent = `Real arm · torque off (limp)` + (ra.ok ? "" : " · " + ra.error);
      $("realtext").title = ra.error || ra.stopped || "";
    }
    $("ctl").style.display = ra && ra.controls ? "" : "none";
    $("resume").style.display = ra && ra.controls && ra.stopped && ra.enabled ? "" : "none";
    $("release").style.display = ra && ra.controls && ra.torque_on ? "" : "none";
    $("enable").style.display = ra && ra.controls && !ra.torque_on ? "" : "none";
    const c = s.cams || {};
    $("stdot").classList.toggle("on", !!c.station);
    $("sttext").textContent = c.station ? `Station · ${(c.cameras||[]).length} camera(s)` : "Station offline";
    for (const r of ["arm","top"]) {
      const q = (c.roles||{})[r];
      const size = (c.sizes||{})[r];
      $(r+"-meta").textContent = q ? (size ? size + " · " : "") + q.replace("usbvideo/","").slice(0,8) : "";
    }
  } catch (e) { $("sttext").textContent = "UI server not reachable"; $("stdot").classList.remove("on"); }
  setTimeout(tick, 100);
}
tick();
</script>
</body></html>
"""


# ----------------------------------------------------------------------------
if __name__ == "__main__":
    import argparse
    import sys
    os.environ.setdefault("MUJOCO_GL", "egl")
    os.environ["ELROBOT_UI"] = "none"            # the server module must not open its own viewer
    p = argparse.ArgumentParser()
    p.add_argument("--demo", action="store_true", help="keep picking and placing the snack")
    args = p.parse_args()
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    import robot_mcp_server as rs

    rs.start_simulation(ui="web")
    if args.demo:
        def demo():
            time.sleep(2)
            while True:
                for step in (lambda: rs.pick_object("snack"), lambda: rs.place_at(0.10, 0.22),
                             lambda: rs.pick_object("snack"), lambda: rs.place_at(-0.05, 0.18),
                             rs.go_home):
                    try:
                        log.info("demo: %s", step())
                    except Exception as e:
                        log.warning("demo step failed: %s", e)
        threading.Thread(target=demo, daemon=True).start()
    try:
        while True:
            time.sleep(1)
    except KeyboardInterrupt:
        pass
