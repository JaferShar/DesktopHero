"""
Calibrate the real ElRobot against the simulation. READ ONLY: sends nothing to the arm.

    python calibrate.py          # then open http://localhost:8092

1. You put the real arm by hand in the sim zero pose (shown in the browser):
   upper arm straight up, forearm + wrist straight forward, gripper OPEN.
   The raw servo readings become the offsets.
2. For every joint you move only that joint; the script checks which servo moved
   (servo id <-> joint) and the sim mirrors the real arm live, so you can see
   whether it turns the same way. Answer n to flip the sign.
3. The gripper cannot be moved by hand (geared servo + rack): its open and closed
   positions come from the end stops Station recorded in its own calibration.
   You only say whether it is open or closed right now.

Writes calibration.json (old one kept as calibration.json.bak).
Run it again whenever the arm is re-assembled or calibrated in the Station UI
(Station's calibration writes a servo offset that shifts the raw readings).
"""
import os
import sys

os.environ.setdefault("MUJOCO_GL", "egl")
os.environ.setdefault("ELROBOT_MODE", "twin")

import json
import logging
import math
import shutil
import threading
import time

import mujoco
import numpy as np

from robot_bridge import (CAL_FILE, JOINTS, LABELS, RAD_PER_TICK, TICKS, RealElRobot,
                          StaleReading, default_joint_cal, ticks_to_rad)

HERE = os.path.dirname(os.path.abspath(__file__))
SCENE = os.environ.get("ELROBOT_SCENE", os.path.join(HERE, "elrobot_scene.xml"))
PORT = int(os.environ.get("ELROBOT_CAL_PORT", "8092"))
FINGER_PER_RAD = 0.0115        # finger slide per gear radian (equality in elrobot_scene.xml)
MIN_MOVE_TICKS = 120           # ~10 degrees: a joint counts as "moved"


def ask_yes(prompt):
    return input(f"{prompt} [Y/n] ").strip().lower() not in ("n", "no")


def wrap_ticks(d):
    return (d + TICKS // 2) % TICKS - TICKS // 2


class Mirror(threading.Thread):
    """Copies the real arm into the sim (qpos + mj_forward) at 30 Hz for the browser view."""

    def __init__(self, bot, model, data, lock):
        super().__init__(daemon=True, name="mirror")
        self.bot, self.model, self.data, self.lock = bot, model, data, lock
        self.cal = None            # None: show the zero pose
        self.stale = None
        self.qadr = [model.jnt_qposadr[model.joint(j).id] for j in JOINTS]
        self.fingers = [model.jnt_qposadr[model.joint(j).id] for j in ("rev_motor_08_1", "rev_motor_08_2")]

    def run(self):
        while True:
            q = [0.0] * 8
            if self.cal:
                cj = self.cal["joints"]
                try:
                    raw = self.bot.read_raw([cj[j]["id"] for j in JOINTS])
                    q = [ticks_to_rad(raw[cj[j]["id"]], cj[j]) for j in JOINTS]
                    self.stale = None
                except StaleReading as e:
                    self.stale = str(e)
                    time.sleep(0.1)
                    continue
            with self.lock:
                self.data.qpos[self.qadr] = q
                self.data.qpos[self.fingers[0]] = -FINGER_PER_RAD * q[7]
                self.data.qpos[self.fingers[1]] = FINGER_PER_RAD * q[7]
                mujoco.mj_forward(self.model, self.data)
            time.sleep(1 / 30)


def average_raw(bot, ids, seconds=0.6):
    """Median ticks per servo over a short window, plus the largest spread seen."""
    samples, t0 = [], time.time()
    while time.time() - t0 < seconds:
        samples.append(bot.read_raw(ids))
        time.sleep(0.03)
    out, spread = {}, 0
    for i in ids:
        ref = samples[0][i]
        rel = [wrap_ticks(s[i] - ref) for s in samples]   # robust at the 4095/0 wrap
        out[i] = (ref + int(np.median(rel))) % TICKS
        spread = max(spread, max(rel) - min(rel))
    return out, spread


def hold_still_reading(bot, ids):
    while True:
        raw, spread = average_raw(bot, ids)
        if spread <= 8:
            return raw
        print(f"  the arm moved during the reading ({spread} ticks), hold it still ...")


def calibrate_gripper(bot, c, arm_ids):
    """Gripper open/closed from Station's recorded end stops. Fills c; False on failure."""
    free = [i for i in sorted(bot.motors()) if i not in arm_ids]
    if len(free) != 1:
        print(f"ERROR: expected exactly one servo left for the gripper, found {free}.")
        return False
    c["id"] = free[0]
    m = bot.motors()[c["id"]]
    lo, hi, cur = m["range_min"], m["range_max"], m["pos"]
    span = (hi - lo) % TICKS
    if not m["range_frozen"] or span < 300:
        print(f"ERROR: Station has no saved range for the gripper (servo {c['id']}: {lo}..{hi}, "
              f"saved={m['range_frozen']}).\nCalibrate the arm in the Station web UI first, then run this again.")
        return False
    print(f"STEP 2.8: gripper = servo {c['id']}, Station end stops {lo} .. {hi} ({span} ticks), now {cur}")
    near_lo = abs(wrap_ticks(cur - lo)) <= abs(wrap_ticks(cur - hi))
    sim_closed = c["hi"]
    while True:
        ans = ""
        while ans not in ("o", "c"):
            ans = input("  is the gripper (more) OPEN or (more) CLOSED right now? [o/c] ").strip().lower()[:1]
        open_is_lo = near_lo == (ans == "o")
        c["offset"] = lo if open_is_lo else hi
        c["direction"] = 1 if open_is_lo else -1         # travel from open to closed along the arc
        c["scale"] = sim_closed / span                   # real full travel = sim 0 .. closed
        q = ticks_to_rad(cur, c)
        print(f"  open = tick {c['offset']}, closed = tick {hi if open_is_lo else lo}; "
              f"now {q:.2f} rad (sim: 0 = open, {sim_closed:.2f} = closed)")
        if ask_yes("  does the sim gripper look as open/closed as the real one?"):
            return True
        print("  ok, the other way round:")
        near_lo = not near_lo


def main():
    logging.basicConfig(stream=sys.stderr, level=logging.WARNING, format="[calibrate] %(message)s")
    model = mujoco.MjModel.from_xml_path(SCENE)
    data = mujoco.MjData(model)
    lock = threading.RLock()
    limits = {j: tuple(float(v) for v in model.jnt_range[model.joint(j).id]) for j in JOINTS}

    print("READ ONLY: this script never sends commands to the arm.\n")
    bot = RealElRobot(calibration=None)
    print(f"connecting to Station, follower bus {bot.bus_serial} ...")
    bot.start()
    ids = sorted(bot.motors())
    print(f"servos on the bus: {ids}")
    if len(ids) < 8:
        print("expected 8 servos (7 joints + gripper). Check power and cables in the Station UI.")
        return 1
    if bot.torque_on():
        print(f"WARNING: torque is ON for servos {bot.torque_on()}: you cannot move those by hand.\n"
              f"Turn torque off first (stop teleop / Station UI). This script will not do it.")
        if not ask_yes("continue anyway?"):
            return 1

    from station_cams import StationCams
    from web_ui import WebUI
    cams = StationCams()
    cams.start()
    WebUI(model, data, lock, cams=cams, port=PORT).start()
    mirror = Mirror(bot, model, data, lock)
    mirror.start()

    # ---- 1. zero pose -> offsets
    print(f"\nOpen http://localhost:{PORT}  (the sim shows the zero pose now)")
    print("STEP 1: put the real arm in the same pose by hand:")
    print("  upper arm straight up, forearm and wrist straight forward,")
    print("  jaws opening sideways like in the sim (leave the gripper as it is). Hold it still.")
    input("Press Enter when the arm is in the zero pose ... ")
    zero = hold_still_reading(bot, ids)
    cal = {"bus_serial": bot.bus_serial, "joints": {}}
    for i, j in enumerate(JOINTS):
        c = default_joint_cal(i, *limits[j])
        c["offset"] = zero[c["id"]]
        cal["joints"][j] = c
    mirror.cal = cal
    print("offsets: " + "  ".join(f"{l}={zero[i + 1]}" for i, l in enumerate(LABELS)))
    print("The sim now follows the real arm. Check that it looks the same as the real arm.\n")

    # ---- 2. per arm joint: servo id + sign
    for i, (j, label) in enumerate(zip(JOINTS[:7], LABELS[:7])):
        c = cal["joints"][j]
        while True:
            input(f"STEP 2.{i + 1}: move ONLY {label} by about 30-45 degrees and hold it. Enter ... ")
            now = hold_still_reading(bot, ids)
            moved = {k: abs(wrap_ticks(now[k] - zero[k])) for k in ids}
            sid = max(moved, key=moved.get)
            if moved[sid] < MIN_MOVE_TICKS:
                print(f"  nothing moved more than {MIN_MOVE_TICKS} ticks (~10 deg). Try again.")
                continue
            others = [k for k in ids if k != sid and moved[k] >= MIN_MOVE_TICKS]
            if others:
                print(f"  servos {others} moved too. Move only {label}, then try again.")
                continue
            if sid != c["id"]:
                if not ask_yes(f"  servo {sid} moved, expected servo {c['id']}. Use servo {sid} for {label}?"):
                    continue
                c["id"], c["offset"] = sid, zero[sid]
            break

        q = ticks_to_rad(now[c["id"]], c)
        print(f"  servo {c['id']}: {label} = {math.degrees(q):+.1f} deg")
        while not ask_yes(f"  look at the browser: does the sim {label} turn the SAME way as the real one?"):
            c["direction"] *= -1
            print(f"  flipped: {label} = {math.degrees(ticks_to_rad(now[c['id']], c)):+.1f} deg, check again")
        input(f"  move {label} back to the zero pose. Enter ... ")
        print()

    # ---- 2.8 gripper from Station's recorded end stops (no hand movement)
    if not calibrate_gripper(bot, cal["joints"]["rev_motor_08"], [cal["joints"][j]["id"] for j in JOINTS[:7]]):
        return 1

    used = [cal["joints"][j]["id"] for j in JOINTS]
    if len(set(used)) != len(used):
        print(f"ERROR: two joints use the same servo: {used}. Nothing saved; run again.")
        return 1

    # ---- 3. save
    cal["calibrated_at"] = time.strftime("%Y-%m-%d %H:%M:%S")
    cal["zero_raw"] = {str(k): v for k, v in zero.items()}
    cal["note"] = "q = direction*(ticks-offset)*scale wrapped around the middle of [lo, hi]; written by calibrate.py"
    if os.path.exists(CAL_FILE):
        shutil.copy(CAL_FILE, CAL_FILE + ".bak")
    with open(CAL_FILE, "w") as fh:
        json.dump(cal, fh, indent=2)
    print(f"saved {CAL_FILE}")
    print("Move the arm freely now and compare it with the sim. Ctrl+C to quit.")
    while True:
        time.sleep(1)
        if mirror.stale:
            print(f"  STALE: {mirror.stale}")


if __name__ == "__main__":
    try:
        sys.exit(main())
    except KeyboardInterrupt:
        print()
