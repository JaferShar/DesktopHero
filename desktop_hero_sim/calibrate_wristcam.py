"""
Calibrate the wrist camera against the arm (real mode, needs the web UI for the STOP button).

    python calibrate_wristcam.py        # http://localhost:8090

1. The gripper goes down at (2, 17) cm with open jaws. You put the object on the desk
   exactly between the jaws (centred), then press Enter.
2. The arm lifts to the viewing height and notes where the object appears in the image
   (p0 = "object directly under the gripper").
3. It moves 2 cm in x, back, 2 cm in y, back; from how far the object moves in the image it
   learns the pixel -> millimetre mapping J. The last view checks that p0 repeats.
Writes wristcam.json. Redo it if the camera mount moves.
"""
import os
import sys
import time

os.environ["ELROBOT_MODE"] = "real"
os.environ.setdefault("ELROBOT_UI", "web")
os.environ.setdefault("MUJOCO_GL", "egl")

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import robot_mcp_server as rs                     # noqa: E402
import wristcam                                   # noqa: E402

X0, Y0 = 0.02, 0.17         # calibration spot (close to the base: low joint load)
H_VIEW = 0.10               # gripper (TCP) height above the desk while looking
STEP = 0.02                 # m the gripper moves in x and in y
YAW = 0.0


def check(r, what):
    if not r.get("ok"):
        raise RuntimeError(f"{what}: {r.get('error')}")


def look(x, y):
    """Move to the view pose and return the pixel of the blob nearest the image point p0
    (before p0 is known: the largest blob)."""
    check(rs.view_from(x, y, H_VIEW + (rs.DESK_Z or 0.0), YAW), f"view from ({x:.2f}, {y:.2f})")
    t = time.time()
    time.sleep(0.4)
    img = wristcam.fresh_frame(rs.cams, after=t + 0.3)
    blobs = wristcam.detect(img)
    if not blobs:
        import cv2
        path = os.path.join(HERE, "wristcam_fail.jpg")
        cv2.imwrite(path, img)
        raise RuntimeError(f"the wrist camera sees no coloured object from ({x*100:.0f}, {y*100:.0f}) cm "
                           f"(frame saved: {path})")
    return blobs[0][0], rs._tcp()[:2].copy()     # pixel, ACTUAL gripper x, y (from the joint readings)


def main():
    rs.start_simulation(ui=os.environ["ELROBOT_UI"])
    if rs.bot is None or not rs.bot.enabled:
        print(f"real arm not ready: {rs.real_error}")
        return 1
    if rs.cams is None:
        print("no camera reader (needs the web UI mode and Station)")
        return 1
    print(f"\nWeb UI with the STOP button: http://localhost:{os.environ.get('ELROBOT_UI_PORT', '8090')}")
    if input("Ready? Desk clear around (2, 17) cm, one person at STOP. [y/N] ").strip().lower() not in ("y", "yes"):
        return 1

    import mujoco
    with rs.lock:                              # sim objects out of the way (only the real one counts)
        for j in range(rs.model.njnt):
            if rs.model.jnt_type[j] == mujoco.mjtJoint.mjJNT_FREE:
                rs.data.qpos[rs.model.jnt_qposadr[j]] = 1.0 + 0.1 * j

    # 1. object exactly between the open jaws
    rs.open_gripper()
    z_low = rs._safe_grasp_z(X0, Y0, YAW, 0.01 + (rs.DESK_Z or 0.0))
    check(rs.view_from(X0, Y0, z_low + 0.03, YAW), "above the spot")
    check(rs.view_from(X0, Y0, z_low, YAW), "down to the desk")
    input("Put the object on the desk exactly CENTRED between the open jaws, hands away, Enter ... ")
    obj = rs._tcp()[:2].copy()                 # where the object really is: under the real gripper
    check(rs.view_from(X0, Y0, z_low + 0.03, YAW), "lift")

    # 2. views from the spot and shifted by 2 cm; all with the ACTUAL gripper positions
    p0, g0 = look(X0, Y0)
    px, gx = look(X0 + STEP, Y0)
    p0b, g0b = look(X0, Y0)
    py, gy = look(X0, Y0 + STEP)
    p0c, g0c = look(X0, Y0)
    J = np.column_stack([px - p0, py - p0]) @ np.linalg.inv(np.column_stack([gx - g0, gy - g0]))
    pc = p0 - J @ (g0 - obj)                   # pixel of an object exactly under the gripper
    resid = [np.linalg.norm(np.linalg.solve(J, p - pc) - (g - obj)) for p, g in ((p0b, g0b), (p0c, g0c))]
    mm_per_px = 1000 / np.mean(np.linalg.norm(J, axis=0))
    print(f"   object under the gripper appears at pixel {np.round(pc)}; about {mm_per_px:.2f} mm per pixel")
    print(f"   repeat views agree within {max(resid) * 1000:.1f} mm")
    if abs(np.linalg.det(J)) < 1e3 or max(resid) > 0.003:
        print("calibration looks wrong (object moved? not detected reliably?): nothing saved")
        return 1
    wc = wristcam.WristCam()
    wc.save(H_VIEW, YAW, pc, J, {"spot": [float(obj[0]), float(obj[1])],
                                  "repeatability_mm": round(max(resid) * 1000, 2)})
    print(f"saved {wc.path}")
    est = wc.to_desk(gx, px)
    print(f"   self-check: seen from 2 cm away the object is at ({est[0]*100:.1f}, {est[1]*100:.1f}) cm, "
          f"really at ({obj[0]*100:.1f}, {obj[1]*100:.1f}) cm")
    rs.go_home()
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
            rs.bot.stop("calibrate_wristcam.py ended")
            print("the arm holds its pose (torque on). Release: python robot_bridge.py --release")
    sys.stdout.flush()
    os._exit(code)
