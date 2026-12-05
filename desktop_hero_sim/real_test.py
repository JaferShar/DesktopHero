"""
First motion test of the real ElRobot (step 4a). SUPERVISED: one person at the
12 V power switch, workspace clear, no hands in the arm.

    python real_test.py

Every step asks first (default No). Ctrl+C at any moment = emergency stop:
the arm holds its present position. The steps:
  1. torque ON while holding the current pose (nothing should move)
  2. J1 (base) +10 deg and back, slowly
  3. gripper half open and back
  4. optional: torque OFF (the arm sags: hold it with your hand)

Watch it live in a second terminal:  ELROBOT_MODE=twin python web_ui.py
"""
import logging
import math
import sys
import time

import numpy as np

from robot_bridge import LABELS, MAX_JOINT_SPEED, RealElRobot, SafetyStop

TEST_SPEED = 0.25          # rad/s peak, half of the bridge limit
RATE = 40.0                # Hz command stream


def ask(prompt):
    return input(f"{prompt} [y/N] ").strip().lower() in ("y", "yes")


def deg(v):
    return f"{math.degrees(v):+.1f}°"


def move(bot, target, speed=TEST_SPEED):
    """Stream a smooth trajectory from the last command to target (8 values)."""
    q0 = np.array(bot._cmd)
    target = np.array(target, dtype=float)
    dist = float(np.max(np.abs(target - q0)))
    T = max(0.5, 1.5 * dist / speed)            # smoothstep peak speed = 1.5 x average
    t0 = time.time()
    while True:
        s = min(1.0, (time.time() - t0) / T)
        s = s * s * (3 - 2 * s)
        q = q0 + s * (target - q0)
        bot.write_joints(q[:7], q[7])
        if s >= 1.0:
            break
        time.sleep(1 / RATE)
    for _ in range(int(0.6 * RATE)):            # let the servos settle on the final target
        bot.write_joints(target[:7], target[7])
        time.sleep(1 / RATE)
    real = np.array(bot.read_joints())
    err = np.abs(real - np.array(bot._cmd))
    print("   reached; error per joint: " + " ".join(f"{l}={math.degrees(e):.1f}°" for l, e in zip(LABELS, err)))


def main(bot):
    print(f"bus {bot.bus_serial}: connecting ...")
    bot.start()
    q = np.array(bot.read_joints())
    print("now:    " + " ".join(f"{l}={deg(v)}" for l, v in zip(LABELS, q)))
    print(f"torque on: {bot.torque_on() or 'none'};  speed limit {MAX_JOINT_SPEED} rad/s, test speed {TEST_SPEED} rad/s")
    outside = [(LABELS[k], deg(v), deg(lo), deg(hi)) for k, ((lo, hi), v) in enumerate(zip(bot.limits(), q))
               if not lo <= v <= hi]
    for name, v, lo, hi in outside:
        print(f"NOTE: {name} is at {v}, outside its safe range {lo}..{hi}: "
              f"the first motion brings it back inside (slowly).")

    print("\nOne person at the 12 V power switch, workspace clear. Ctrl+C = stop and hold.")
    if not ask("STEP 1: turn torque ON and hold the current pose?"):
        return
    bot.enable()
    print("   torque on, holding. The arm should NOT have moved.")

    if ask("STEP 2: move J1 (base) +10° and back, slowly?"):
        start = np.array(bot._cmd)
        lo, hi = bot.limits()[0]
        tgt = start.copy()
        tgt[0] = min(start[0] + math.radians(10), hi)
        print(f"   J1 {deg(start[0])} -> {deg(tgt[0])}")
        move(bot, tgt)
        print(f"   J1 back to {deg(start[0])}")
        move(bot, start)

    if ask("STEP 3: gripper half open and back?"):
        start = np.array(bot._cmd)
        lo, hi = bot.limits()[7]
        tgt = start.copy()
        tgt[7] = 0.5 * (lo + hi)
        print(f"   gripper {deg(start[7])} -> {deg(tgt[7])}")
        move(bot, tgt, speed=0.5)
        print(f"   gripper back to {deg(start[7])}")
        move(bot, start, speed=0.5)

    print("\nDone. Torque is ON, the arm holds its pose.")
    if ask("STEP 4: turn torque OFF? The arm will sag or fall: put your hand on it first."):
        bot.release()
        print("   torque off.")
    else:
        print("   leaving torque on (holding). Stop Station or turn off the 12 V supply to release it.")


if __name__ == "__main__":
    logging.basicConfig(stream=sys.stderr, level=logging.WARNING, format="[bridge] %(message)s")
    robot = RealElRobot()
    try:
        main(robot)
    except KeyboardInterrupt:
        print("\nCtrl+C: STOP")
        robot.stop("Ctrl+C")                     # holds the present position (if torque is on)
        if robot.enabled:
            print("The arm holds its present position.")
    except SafetyStop as e:
        print(f"\nSAFETY STOP: {e}\nThe arm holds its present position.")
    except Exception:
        robot.stop("unexpected error")
        raise
