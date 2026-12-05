"""
Arm step 1 – read the ElRobot's joint values live from Station (READ ONLY, sends no commands).

Built on NormaCore's teleop example (st3215-remote-teleop-py) and reuses its modules.
So copy this file INTO that folder:
  cp read_joints.py ~/Projects/DesktopHero/robot-pizza-cup/elrobot/norma-core/software/station/examples/st3215-remote-teleop-py/

Run (from robot-pizza-cup/elrobot, with Station running):
  bash scripts/python_env.sh norma-core/software/station/examples/st3215-remote-teleop-py/read_joints.py --bus 5B3E090192

Output (refreshed about 5x per second):
  motor id | raw value 0-4095 | calibrated range min..max | position in % of the range
"""
import argparse
import asyncio
import logging
import time

from software.station.shared.station_py import new_station_client
from target.gen_python.protobuf.drivers.st3215 import st3215

from state import find_bus, parse_motor_state   # from the teleop example folder


async def maybe_await(x):
    return await x if asyncio.iscoroutine(x) else x


async def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--server", default="localhost")
    parser.add_argument("--bus", required=True, help="bus serial, e.g. 5B3E090192 (follower)")
    parser.add_argument("--hz", type=float, default=5.0, help="print rate")
    args = parser.parse_args()

    logging.basicConfig(level=logging.INFO, format="%(asctime)s - %(message)s")
    logger = logging.getLogger("read_joints")

    client = await new_station_client(args.server, logger)
    queue = asyncio.Queue()
    # Same call as in the teleop example. If your version needs different arguments,
    # copy the follow(...) line from main.py.
    await maybe_await(client.follow("st3215/inference", queue))

    latest = {}          # motor_id -> MotorState
    last_print = 0.0
    last_id = None

    while True:
        entry = await queue.get()
        if entry.ID.ID == last_id:              # skip duplicate frames
            continue
        last_id = entry.ID.ID

        frame = st3215.InferenceStateReader(entry.Data)
        bus = find_bus(frame, args.bus)
        if bus is None:
            continue
        for m in bus.get_motors():
            latest[m.get_id()] = parse_motor_state(m)

        now = time.monotonic()
        if now - last_print < 1.0 / args.hz or not latest:
            continue
        last_print = now

        lines = [f"\n--- bus {args.bus} ---", " id |  raw | range min..max |   % "]
        for mid in sorted(latest):
            s = latest[mid]
            lo, hi = s.range_min, s.range_max
            pct = 100.0 * (s.present_position - lo) / (hi - lo) if hi != lo else float("nan")
            lines.append(f" {mid:2d} | {s.present_position:4d} | {lo:4d} .. {hi:4d}   | {pct:5.1f}")
        print("\n".join(lines), flush=True)


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        pass
