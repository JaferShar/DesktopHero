"""
Measure where the REAL desk surface is, relative to the robot base (real mode).

    python calibrate_desk.py           # web UI with the STOP button: http://localhost:8090

Why: the joint calibration (calibrate.py) is good to a few degrees, which can put the
gripper several millimetres higher or lower than the simulation thinks (the arm hit the
desk while the sim saw 7.7 mm of clearance). This measures it directly.

At three spots the gripper hovers about 3 cm above the desk and steps down: 3 mm steps,
then 1 mm near the desk. Hold a sheet of paper flat under a fingertip and answer y as soon
as the paper is pinched. The fingertip height is computed from the REAL joint readings.
If the three heights agree (within 3 mm) their mean is saved as desk_z in calibration.json;
twin and real mode then shift the sim desk and its objects by desk_z. If they disagree, a
joint is miscalibrated (run calibrate.py again) and nothing is saved.

Clear the three spots on the real desk first: (0, 13 cm), (10, 18 cm), (-10, 18 cm)
(x to the right, y forward from the robot base). Ctrl+C or the STOP button stops the arm.
"""
import json
import os
import shutil
import sys
import time

SIM_DESK_DROP = 0.02       # the sim desk is lowered while measuring so its check never blocks
os.environ["ELROBOT_MODE"] = "real"
os.environ["ELROBOT_DESK_Z"] = str(-SIM_DESK_DROP)      # read by robot_mcp_server at import
os.environ.setdefault("ELROBOT_UI", "web")
os.environ.setdefault("MUJOCO_GL", "egl")

import mujoco
import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import robot_mcp_server as rs                     # noqa: E402

# close to the base (reach <= ~20 cm): stretched out low, J2 carries the whole arm and its
# servo trips its overload protection (seen at (12, 24) cm)
SPOTS = [(0.0, 0.13), (0.10, 0.18), (-0.10, 0.18)]
HOVER_TIP = 0.030          # fingertips this far above the nominal desk (z = 0) to start
FINE_BELOW = 0.012         # 1 mm steps once the tips are below this (nominal height)
LOWEST_TIP = -0.015        # give up a spot when the tips are 15 mm below nominal
MAX_SPREAD = 0.003


def fingertip_height(q=None):
    """Lowest point of the jaw meshes (m, base frame) for joints q (default: the REAL readings)."""
    q = np.array(rs.bot.read_joints()) if q is None else np.asarray(q)
    d = mujoco.MjData(rs.model)
    d.qpos[rs.arm_qadr] = q[:7]
    d.qpos[rs.grip_q] = q[7]
    d.qpos[rs._finger_qadr[0]] = -rs.FINGER_PER_RAD * q[7]
    d.qpos[rs._finger_qadr[1]] = rs.FINGER_PER_RAD * q[7]
    mujoco.mj_forward(rs.model, d)
    low = 1.0
    for jaw in ("Gripper_Jaw_01_v1_1", "Gripper_Jaw_02_v1_1"):
        b = rs.model.body(jaw).id
        for g in range(rs.model.ngeom):
            if rs.model.geom_bodyid[g] == b and rs.model.geom_type[g] == mujoco.mjtGeom.mjGEOM_MESH:
                mid = rs.model.geom_dataid[g]
                a, n = rs.model.mesh_vertadr[mid], rs.model.mesh_vertnum[mid]
                w = d.geom_xpos[g] + rs.model.mesh_vert[a:a + n] @ d.geom_xmat[g].reshape(3, 3).T
                low = min(low, float(w[:, 2].min()))
    return low


def _flush_keys():
    """Drop keys typed while the arm was moving (else a 'y' meant for the previous step
    answers the next one, one step lower)."""
    try:
        import termios
        termios.tcflush(sys.stdin, termios.TCIFLUSH)
    except Exception:
        pass


def ask_touch(tip):
    """Ask the person holding the paper. 'y' = pinched / touching, 's' = stop."""
    _flush_keys()
    a = input(f"   fingertip at {tip * 1000:+5.1f} mm (by the joint readings). "
              f"Paper pinched? [y = touching / Enter = lower / s = stop] ").strip().lower()
    return "touch" if a in ("y", "yes") else "stop" if a == "s" else "lower"


def check(r, what):
    if not r.get("ok"):
        raise RuntimeError(f"{what}: {r.get('error')}")


touches = []               # joint readings at every touch (for a later J2/J3 offset fit)


def measure_spot(x, y, tip_offset):
    """Step down at (x, y) until the person reports the touch. Returns the fingertip height."""
    z = HOVER_TIP + tip_offset
    check(rs.move_gripper_to(x, y, z, 0.0, 1.5), "hover")
    while True:
        tip = fingertip_height()
        ans = ask_touch(tip)
        if ans == "stop":
            return None
        if ans == "touch":
            touches.append({"x": x, "y": y, "tip": round(tip, 4),
                            "joints": [round(v, 5) for v in rs.bot.read_joints()]})
            return tip
        nominal_tip = z - tip_offset
        step = 0.001 if nominal_tip <= FINE_BELOW else 0.003
        if nominal_tip - step < LOWEST_TIP:
            print("   the desk is much lower than expected here: giving up this spot")
            return None
        z -= step
        check(rs.move_gripper_to(x, y, z, 0.0, 0.6), "step down")


def main():
    rs.start_simulation(ui=os.environ["ELROBOT_UI"])
    if rs.bot is None or not rs.bot.enabled:
        print(f"real arm not ready: {rs.real_error}")
        return 1
    with rs.lock:                              # sim objects out of the way while measuring
        for j in range(rs.model.njnt):
            if rs.model.jnt_type[j] == mujoco.mjtJoint.mjJNT_FREE:
                rs.data.qpos[rs.model.jnt_qposadr[j]] = 1.0 + 0.1 * j
    rs._desk_calibration_running = True

    # distance from the TCP down to the lowest fingertip with the gripper pointing down
    q, _ = rs.solve_ik(np.array([0.0, 0.15, 0.06]), 0.0, np.zeros(7))
    tip_offset = 0.06 - fingertip_height(list(q) + [float(rs.bot.read_joints()[7])])
    print(f"\nWeb UI with the STOP button: http://localhost:{os.environ.get('ELROBOT_UI_PORT', '8090')}")
    print("Clear these spots on the real desk:", ", ".join(f"({x*100:.0f}, {y*100:.0f}) cm" for x, y in SPOTS))
    if input("Ready? One person at the STOP button / 12 V switch. [y/N] ").strip().lower() not in ("y", "yes"):
        return 1

    heights = []
    for i, (x, y) in enumerate(SPOTS, 1):
        print(f"\nSpot {i}/3 at ({x*100:.0f}, {y*100:.0f}) cm: hold the paper under a fingertip")
        h = measure_spot(x, y, tip_offset)
        rs.move_gripper_to(x, y, HOVER_TIP + tip_offset + 0.02, 0.0, 1.0)     # back up
        if h is None:
            print("   no measurement here")
            continue
        heights.append(h)
        print(f"   real desk here: {h * 1000:+.1f} mm relative to the robot base (sim assumed 0)")
    rs.go_home()

    if len(heights) < 2:
        print("\nnot enough measurements: nothing saved")
        return 1
    spread = max(heights) - min(heights)
    mean = float(np.mean(heights))
    print(f"\ndesk heights: {', '.join(f'{h*1000:+.1f}' for h in heights)} mm, spread {spread*1000:.1f} mm")
    log_path = os.path.join(HERE, "desk_touches.json")
    with open(log_path, "w") as fh:
        json.dump({"at": time.strftime("%Y-%m-%d %H:%M:%S"), "touches": touches}, fh, indent=2)
    print(f"touch readings written to {log_path}")
    if spread > MAX_SPREAD:
        print("The spots disagree by more than 3 mm: the joint calibration is off, not just the desk "
              "height. Run calibrate.py again (careful zero pose), then this. Nothing saved.")
        return 1
    path = os.path.join(HERE, "calibration.json")
    shutil.copy(path, path + ".bak")
    with open(path) as fh:
        cal = json.load(fh)
    cal["desk_z"] = round(mean, 4)
    cal["desk_touches"] = touches
    cal["desk_calibrated_at"] = time.strftime("%Y-%m-%d %H:%M:%S")
    with open(path, "w") as fh:
        json.dump(cal, fh, indent=2)
    print(f"saved desk_z = {mean*1000:+.1f} mm in calibration.json (old file: calibration.json.bak)")
    return 0


if __name__ == "__main__":
    try:
        code = main()
    except KeyboardInterrupt:
        print("\nCtrl+C: STOP")
        code = 1
    except RuntimeError as e:
        print(f"\nstopped: {e}")
        code = 1
    finally:
        if rs.bot is not None and rs.bot.enabled:
            rs.bot.stop("calibrate_desk.py ended")      # hold (torque stays on)
            print("the arm holds its pose (torque on). Release: python robot_bridge.py --release")
    sys.stdout.flush()
    os._exit(code)          # skip interpreter teardown (the offscreen renderer thread segfaults there)
