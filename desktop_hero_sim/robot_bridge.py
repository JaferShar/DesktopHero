"""
Real ElRobot follower arm via NormaCore Station: servo ticks <-> SIM radians.

Reading never sends anything. Writing (step 4) only happens after enable() and is
guarded: see the SAFETY section below.

Station owns the servo bus. Every motor's raw registers arrive on the normfs
queue "st3215/inference"; this module follows it in a background thread and
keeps the newest reading per servo.

    bot = RealElRobot().start()          # waits for the first reading
    bot.read_raw()                       # {motor_id: ticks 0..4095}
    bot.read_joints()                    # 8 sim radians: 7 arm + gripper gear

Conversion per joint (calibration.json, written by calibrate.py):
    q = direction * (ticks - offset) * scale, wrapped into the joint's window
    (one full servo turn centred on the middle of the URDF limits).

Quick read test (prints live values while you move the arm by hand):
    python robot_bridge.py
Torque off (asks first; hand on the arm):
    python robot_bridge.py --release

SAFETY (write path)
  enable()      speed + acceleration caps and goal = present position are written
                BEFORE torque on (the servos power up with goal 0, speed 0 = maximum).
                Then it checks that nothing moved.
  write_joints  targets are clamped to the URDF limits AND Station's recorded end stops
                (minus a margin; the servos themselves have no angle limits), rate-limited
                to MAX_JOINT_SPEED per joint whatever the caller sends, and only sent
                while the readings are fresh, free of jumps and servo errors, and the arm
                tracks the previous command (a blocked / colliding arm stops).
  stop()        latching emergency stop: holds the present position. resume() clears it.
  release()     torque off. The arm sags or falls: only with a hand on the arm.
  NOTE: on these servos writing a goal position switches torque back ON. So hold() only
  writes to servos whose torque is on, and write_joints() refuses while any torque is off.

Never print() from library code: in the MCP server stdout is the protocol channel.
"""
import asyncio
import fcntl
import json
import logging
import math
import os
import struct
import sys
import threading
import time

import numpy as np

import station_cams  # noqa: F401  (puts norma-core / station_py on sys.path)

HERE = os.path.dirname(os.path.abspath(__file__))
CAL_FILE = os.path.join(HERE, "calibration.json")
ELROBOT_ENV = os.path.join(HERE, "..", "robot-pizza-cup", "elrobot", "elrobot.env")
STATION_HOST = os.environ.get("STATION_HOST", "localhost")

TICKS = 4096
RAD_PER_TICK = 2 * math.pi / TICKS
JOINTS = [f"rev_motor_0{i}" for i in range(1, 9)]       # 7 arm + gripper gear
LABELS = ["J1", "J2", "J3", "J4", "J5", "J6", "J7", "Gripper"]

# register addresses inside a motor's state bytes (same as Station's teleop example)
RAM_TORQUE_ENABLE = 0x28
RAM_ACC = 0x29                  # u8, unit 100 steps/s^2, 0 = maximum
RAM_GOAL_POSITION = 0x2A
RAM_GOAL_SPEED = 0x2E           # u16, steps/s, 0 = maximum
RAM_TORQUE_LIMIT = 0x30         # u16, 0..1000 = 0..100 % (EEPROM max is 500 on this arm)
RAM_PRESENT_POSITION = 0x38
RAM_PRESENT_LOAD = 0x3C         # u16, 0.1 % of max torque, bit 10 = direction
RAM_STATUS = 0x41             # error bits (Station driver memory.rs; the teleop example wrongly uses 0x40)
RAM_PRESENT_CURRENT = 0x45

# safety parameters (environment variables override)
MAX_JOINT_SPEED = float(os.environ.get("ELROBOT_MAX_SPEED", "0.5"))      # rad/s, arm joints
GRIPPER_SPEED = float(os.environ.get("ELROBOT_GRIPPER_SPEED", "1.0"))     # rad/s, gripper gear
GRIPPER_TORQUE_LIMIT = int(os.environ.get("ELROBOT_GRIPPER_TORQUE", "250"))  # 25 %: gentle squeeze
HW_SPEED_FACTOR = 1.3           # servo speed register = 1.3 x software limit (hardware backstop)
HW_ACC = 20                     # 2000 steps/s^2
LIMIT_MARGIN_TICKS = 30         # stay ~2.6 deg inside Station's recorded end stops
TRACK_MAX = float(os.environ.get("ELROBOT_TRACK_MAX", "0.25"))  # rad the arm may lag the command
JUMP_TICKS = 200                # reading change between two frames that is physically impossible
READ_MAX_AGE = 0.15             # s
STATUS_IGNORE = 0x01            # status bit 0 = input voltage warning (not a stop reason)

log = logging.getLogger("elrobot.bridge")


class StaleReading(RuntimeError):
    """A servo reading is missing or too old."""


class SafetyStop(RuntimeError):
    """The bridge refused to move or stopped the arm."""


_owner_fd = None


def _claim_arm(bus_serial):
    """Only ONE process may command the arm (each has its own STOP button and its own idea of
    where the arm is). Exclusive lock for the life of this process; raises if another holds it."""
    global _owner_fd
    if _owner_fd is not None:
        return
    path = os.path.join(HERE, f".arm_{bus_serial}.lock")
    fd = os.open(path, os.O_RDWR | os.O_CREAT, 0o644)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        owner = os.pread(fd, 64, 0).decode(errors="replace").strip() or "?"
        os.close(fd)
        raise SafetyStop(f"another process (pid {owner}) already controls the arm: close it first")
    os.ftruncate(fd, 0)
    os.pwrite(fd, f"{os.getpid()} {' '.join(sys.argv)[:200]}".encode(), 0)
    _owner_fd = fd


_STATUS_BITS = {0: "input voltage", 1: "position sensor", 2: "overheat", 3: "overcurrent",
                4: "angle", 5: "overload (too much load: the servo lets go briefly)"}


def _status_text(v):
    return ", ".join(t for b, t in _STATUS_BITS.items() if v >> b & 1) or f"status {v}"


def follower_serial():
    """Follower bus serial: $ELROBOT_BUS, else FOLLOWER_SERIAL from elrobot.env."""
    if os.environ.get("ELROBOT_BUS"):
        return os.environ["ELROBOT_BUS"]
    try:
        with open(ELROBOT_ENV) as fh:
            for line in fh:
                k, _, v = line.strip().partition("=")
                if k == "FOLLOWER_SERIAL" and v:
                    return v.strip().strip('"')
    except OSError:
        pass
    raise RuntimeError("no follower bus serial: set ELROBOT_BUS or FOLLOWER_SERIAL in elrobot.env")


def _u16(b, addr):
    return struct.unpack_from("<H", b, addr)[0] if len(b) >= addr + 2 else 0


def _position(raw):
    """Station encodes negative positions with bit 15; map everything to 0..4095."""
    if raw & 0x8000:
        return (TICKS - (raw & 0xFFF)) & 0xFFF
    return raw & 0xFFF


# ---------------------------------------------------------------------------- calibration math
def default_joint_cal(i, lo, hi):
    return dict(id=i + 1, offset=2048, direction=1, scale=RAD_PER_TICK, lo=lo, hi=hi)


def ticks_to_rad(ticks, c):
    """Raw ticks -> sim radians, wrapped into one servo turn centred on the joint range."""
    period = TICKS * c["scale"]
    q = c["direction"] * ((ticks - c["offset"]) % TICKS) * c["scale"]
    center = 0.5 * (c["lo"] + c["hi"])
    return center + ((q - center + period / 2) % period) - period / 2


def rad_to_ticks(q, c):
    """Sim radians -> raw ticks (0..4095). Used from step 4 on."""
    return int(round(c["offset"] + c["direction"] * q / c["scale"])) % TICKS


def load_calibration(path=CAL_FILE):
    with open(path) as fh:
        cal = json.load(fh)
    missing = [j for j in JOINTS if j not in cal.get("joints", {})]
    if missing:
        raise ValueError(f"{path}: missing joints {missing}")
    return cal


# ---------------------------------------------------------------------------- the arm
class RealElRobot:
    def __init__(self, bus_serial=None, calibration=CAL_FILE, host=STATION_HOST):
        self.bus_serial = bus_serial or follower_serial()
        self.host = host
        self.cal = None
        if isinstance(calibration, dict):
            self.cal = calibration
        elif calibration and os.path.exists(calibration):
            self.cal = load_calibration(calibration)
        self.connected = False
        self.error = None
        self._lock = threading.Lock()
        self._motors = {}           # id -> dict(pos, goal, torque, current, status, t)
        self._t_frame = 0.0
        self._jump = None           # (servo id, ticks, time) of the last impossible jump
        self._peak = {}             # servo id -> peak load (%) since pop_peak_load()
        self._loop = None           # asyncio loop + client of the reader thread (used to send)
        self._client = None
        self._wlock = threading.RLock()
        self.enabled = False
        self.stopped = None         # reason string while the emergency stop is latched
        self._cmd = None            # last commanded joints (sim rad, 8 values)
        self._t_cmd = 0.0
        self._limits = None         # [(lo, hi)] sim rad per joint

    # ------------------------------------------------------------------ lifecycle
    def start(self, timeout=10.0):
        threading.Thread(target=self._run, daemon=True, name="robot-bridge").start()
        t0 = time.time()
        while time.time() - t0 < timeout:
            with self._lock:
                if self._motors:
                    return self
            time.sleep(0.05)
        raise StaleReading(f"no servo readings from bus {self.bus_serial} within {timeout:.0f}s "
                           f"(Station running? arm powered? last error: {self.error})")

    # ------------------------------------------------------------------ reading
    def motors(self):
        """Snapshot of everything we know per servo id (for diagnostics)."""
        now = time.time()
        with self._lock:
            return {i: dict(m, age=now - m["t"]) for i, m in self._motors.items()}

    def read_raw(self, ids=None, max_age=0.25):
        """{motor_id: ticks}. Raises StaleReading if a servo is missing or too old."""
        ms = self.motors()
        ids = ids or sorted(ms)
        out = {}
        for i in ids:
            m = ms.get(i)
            if m is None:
                raise StaleReading(f"servo {i} not on bus {self.bus_serial}")
            if m["age"] > max_age:
                raise StaleReading(f"servo {i} reading is {m['age']*1000:.0f} ms old")
            out[i] = m["pos"]
        return out

    def read_joints(self, max_age=0.25):
        """8 values in SIM radians (rev_motor_01..07, gripper gear rev_motor_08)."""
        if self.cal is None:
            raise RuntimeError("no calibration.json yet: run calibrate.py")
        cj = self.cal["joints"]
        raw = self.read_raw([cj[j]["id"] for j in JOINTS], max_age)
        return [ticks_to_rad(raw[cj[j]["id"]], cj[j]) for j in JOINTS]

    def torque_on(self):
        return sorted(i for i, m in self.motors().items() if m["torque"])

    # ------------------------------------------------------------------ writing
    def pop_peak_load(self):
        """{joint label: peak load %} since the last call (only joints above 5 %)."""
        with self._lock:
            peak, self._peak = self._peak, {}
        return {self._label(i): v for i, v in sorted(peak.items()) if v > 5}

    def _label(self, servo_id):
        for j, l in zip(JOINTS, LABELS):
            if self.cal and self.cal["joints"][j]["id"] == servo_id:
                return l
        return f"servo {servo_id}"

    def _ids(self):
        return [self.cal["joints"][j]["id"] for j in JOINTS]

    def limits(self):
        """[(lo, hi)] in sim rad: URDF limits intersected with Station's end stops (minus margin)."""
        ms = self.motors()
        out = []
        for j in JOINTS:
            c = self.cal["joints"][j]
            lo, hi = c["lo"], c["hi"]
            m = ms.get(c["id"])
            if m and m.get("range_frozen") and m["range_max"] - m["range_min"] > 2 * LIMIT_MARGIN_TICKS:
                ends = sorted(self._lin_rad(t, c) for t in (m["range_min"] + LIMIT_MARGIN_TICKS,
                                                            m["range_max"] - LIMIT_MARGIN_TICKS))
                lo, hi = max(lo, ends[0]), min(hi, ends[1])
            else:   # no recorded end stops: stay well inside the URDF limits
                pad = LIMIT_MARGIN_TICKS * c["scale"]
                lo, hi = lo + pad, hi - pad
            out.append((lo, hi))
        return out

    @staticmethod
    def _lin_rad(ticks, c):
        """Ticks -> rad without wrapping (position-mode servos move linearly 0..4095)."""
        return c["direction"] * (ticks - c["offset"]) * c["scale"]

    @staticmethod
    def _lin_ticks(q, c):
        return int(round(c["offset"] + c["direction"] * q / c["scale"]))

    def _send(self, writes):
        """writes: [(register, {servo_id: bytes})] -> one command pack to Station (waits for the ack)."""
        from station_py import send_commands
        from target.gen_python.protobuf.drivers.st3215 import st3215
        from target.gen_python.protobuf.station import commands as station_commands, drivers
        if self._loop is None or self._client is None or not self.connected:
            raise SafetyStop("not connected to Station")
        pack = []
        for address, values in writes:
            cmd = st3215.Command(
                target_bus_serial=self.bus_serial,
                sync_write=st3215.ST3215SyncWriteCommand(address=address, motors=[
                    st3215.ST3215SyncWriteCommand_MotorWrite(motor_id=i, value=v) for i, v in values.items()]))
            pack.append(station_commands.DriverCommand(
                type=drivers.StationCommandType.STC_ST3215_COMMAND, body=cmd.encode()))
        fut = asyncio.run_coroutine_threadsafe(send_commands(self._client, pack), self._loop)
        fut.result(timeout=1.0)

    def _safe_reading(self):
        """Fresh joint readings with no jumps and no servo errors, else emergency stop."""
        try:
            q = self.read_joints(max_age=READ_MAX_AGE)
        except StaleReading as e:
            self.stop(f"readings missing: {e}")
            raise SafetyStop(self.stopped)
        if self._jump and time.time() - self._jump[2] < 1.0:
            self.stop(f"servo {self._jump[0]} reading jumped {self._jump[1]} ticks")
            raise SafetyStop(self.stopped)
        ms = self.motors()
        bad = {i: m["status"] for i, m in ms.items() if m["status"] & ~STATUS_IGNORE}
        if bad:
            self.stop("servo error: " + "; ".join(f"{self._label(i)}: {_status_text(v)}" for i, v in bad.items()))
            raise SafetyStop(self.stopped)
        off = [i for i in self._ids() if not ms[i]["torque"]]
        if off:      # released by someone else: a goal write would silently re-arm them
            self.stop(f"torque is off on servos {off} (released?): enable again before moving")
            raise SafetyStop(self.stopped)
        return np.array(q)

    def enable(self):
        """Torque on, holding the CURRENT pose. Returns joints outside the safe limits (if any)."""
        if self.cal is None:
            raise RuntimeError("no calibration.json: run calibrate.py")
        _claim_arm(self.bus_serial)
        with self._wlock:
            ids = self._ids()
            raw = self.read_raw(ids, max_age=READ_MAX_AGE)
            self._limits = self.limits()
            speed = {}
            for k, j in enumerate(JOINTS):
                c = self.cal["joints"][j]
                v = (GRIPPER_SPEED if k == 7 else MAX_JOINT_SPEED) * HW_SPEED_FACTOR / c["scale"]
                speed[c["id"]] = max(50, int(v)).to_bytes(2, "little")
            grip = self.cal["joints"]["rev_motor_08"]["id"]
            # caps and goal = present FIRST: the servos hold goal 0 / speed 0 (= max) right now
            self._send([(RAM_GOAL_SPEED, speed),
                        (RAM_ACC, {i: bytes([HW_ACC]) for i in ids}),
                        (RAM_TORQUE_LIMIT, {grip: GRIPPER_TORQUE_LIMIT.to_bytes(2, "little")}),
                        (RAM_GOAL_POSITION, {i: raw[i].to_bytes(2, "little") for i in ids})])
            time.sleep(0.15)
            self._send([(RAM_TORQUE_ENABLE, {i: b"\x01" for i in ids})])
            self.stopped = None
            self.enabled = True
            self._cmd = np.array(self.read_joints(max_age=READ_MAX_AGE))
            self._t_cmd = time.time()
        time.sleep(0.5)
        after = self.read_raw(ids, max_age=READ_MAX_AGE)
        moved = {i: abs((after[i] - raw[i] + 2048) % 4096 - 2048) for i in ids}
        if max(moved.values()) > 25:
            self.stop(f"the arm moved when torque came on: {moved}")
            raise SafetyStop(self.stopped)
        off = [i for i, m in self.motors().items() if i in ids and not m["torque"]]
        if off:
            self.stop(f"torque did not come on for servos {off}")
            raise SafetyStop(self.stopped)
        q = self._cmd
        return [LABELS[k] for k, (lo, hi) in enumerate(self._limits) if not lo <= q[k] <= hi]

    def write_joints(self, q_arm, gripper):
        """Send one target (7 arm joints + gripper gear, sim rad). Call it at 25-50 Hz along a
        trajectory: each call moves at most MAX_JOINT_SPEED * dt from the previous command.
        Returns the 8 values actually commanded. Raises SafetyStop (arm holding) on any problem."""
        with self._wlock:
            if not self.enabled:
                raise SafetyStop("not enabled: call enable() first")
            if self.stopped:
                raise SafetyStop(f"emergency stop is latched ({self.stopped}); call resume()")
            want = np.array(list(q_arm) + [gripper], dtype=float)
            if want.shape != (8,) or not np.all(np.isfinite(want)):
                raise SafetyStop(f"bad target {want}")
            lo, hi = np.array(self._limits).T
            want = np.clip(want, lo, hi)
            real = self._safe_reading()
            lag = np.abs(real[:7] - self._cmd[:7])
            if lag.max() > TRACK_MAX:
                k = int(lag.argmax())
                self.stop(f"{LABELS[k]} is {math.degrees(lag[k]):.0f} deg away from its command "
                          f"(blocked or collision?)")
                raise SafetyStop(self.stopped)
            now = time.time()
            dt = min(max(now - self._t_cmd, 0.0), 0.04)      # no big catch-up step after a pause
            vmax = np.array([MAX_JOINT_SPEED] * 7 + [GRIPPER_SPEED]) * dt
            cmd = self._cmd + np.clip(want - self._cmd, -vmax, vmax)
            goals = {}
            for k, j in enumerate(JOINTS):
                c = self.cal["joints"][j]
                m = self._motors.get(c["id"], {})
                t = self._lin_ticks(cmd[k], c)
                t_lo = m.get("range_min", 0) + LIMIT_MARGIN_TICKS if m.get("range_frozen") else LIMIT_MARGIN_TICKS
                t_hi = m.get("range_max", 4095) - LIMIT_MARGIN_TICKS if m.get("range_frozen") else 4095 - LIMIT_MARGIN_TICKS
                goals[c["id"]] = min(max(t, t_lo), t_hi).to_bytes(2, "little")   # final guard in ticks
            self._send([(RAM_GOAL_POSITION, goals)])
            self._cmd, self._t_cmd = cmd, now
            return cmd.tolist()

    def set_gripper_torque(self, limit):
        """Gripper force limit (0..1000 = 0..100 %, max 500 on this arm). RAM register only:
        it does not move anything and does not switch torque on."""
        with self._wlock:
            if not self.enabled:
                raise SafetyStop("not enabled")
            gid = self.cal["joints"]["rev_motor_08"]["id"]
            self._send([(RAM_TORQUE_LIMIT, {gid: int(max(50, min(500, limit))).to_bytes(2, "little")})])

    def hold(self):
        """Command every servo that has torque on to its present position.
        (Never writes to a released servo: a goal write would switch its torque back on.)"""
        with self._wlock:
            ms = self.motors()
            raw = self.read_raw(self._ids(), max_age=1.0)
            on = {i: p for i, p in raw.items() if ms[i]["torque"]}
            if on:
                self._send([(RAM_GOAL_POSITION, {i: p.to_bytes(2, "little") for i, p in on.items()})])
            try:
                self._cmd = np.array(self.read_joints(max_age=1.0))
            except StaleReading:
                pass
            self._t_cmd = time.time()

    def stop(self, reason="stop"):
        """Emergency stop: latch first (blocks every further write), then hold position."""
        self.stopped = reason
        log.warning("STOP: %s", reason)
        if self.enabled:
            try:
                self.hold()
            except Exception as e:
                log.error("hold after stop failed: %s (use the power switch if the arm moves)", e)

    def resume(self):
        """Clear the emergency stop; the next motion starts from the present position."""
        with self._wlock:
            self.hold()
            self._jump = None
            self.stopped = None

    def release(self):
        """Torque off for all servos. The arm sags / falls: only with a hand on it."""
        with self._wlock:
            self.stopped = "released (torque off)"
            self._send([(RAM_TORQUE_ENABLE, {i: b"\x00" for i in self._ids()})])
            self.enabled = False

    # ------------------------------------------------------------------ internals
    def _run(self):
        while True:
            try:
                asyncio.run(self._main())
            except Exception as e:
                self.error = f"{type(e).__name__}: {e}"
                log.warning("bridge: %s (retrying)", self.error)
            self.connected = False
            time.sleep(1.0)

    async def _main(self):
        from station_py import new_station_client
        from target.gen_python.protobuf.drivers.st3215 import st3215

        quiet = logging.getLogger("elrobot.bridge.client")
        quiet.setLevel(logging.WARNING)
        client = await new_station_client(self.host, quiet)
        q = asyncio.Queue(maxsize=8)
        err = client.follow("st3215/inference", q)
        self._loop, self._client = asyncio.get_running_loop(), client
        self.connected, self.error = True, None
        while True:
            if not err.empty():
                raise RuntimeError(err.get_nowait())
            try:
                entry = await asyncio.wait_for(q.get(), timeout=1.0)
            except asyncio.TimeoutError:
                continue
            if entry is None:
                raise RuntimeError("inference stream ended")
            self._parse(st3215.InferenceStateReader(memoryview(bytes(entry.Data))))

    def _parse(self, state):
        now = time.time()
        for bus in state.get_buses() or []:
            info = bus.get_bus()
            if not info or info.get_serial_number() != self.bus_serial:
                continue
            upd = {}
            for m in bus.get_motors() or []:
                b = bytes(m.get_state())
                if len(b) < RAM_PRESENT_CURRENT + 2:
                    continue                      # no register dump yet for this servo
                upd[m.get_id()] = dict(
                    pos=_position(_u16(b, RAM_PRESENT_POSITION)),
                    goal=_position(_u16(b, RAM_GOAL_POSITION)),
                    torque=b[RAM_TORQUE_ENABLE] != 0,
                    status=b[RAM_STATUS],
                    current=_u16(b, RAM_PRESENT_CURRENT),
                    load=(_u16(b, RAM_PRESENT_LOAD) & 0x3FF) / 10.0,      # percent
                    # end stops recorded by Station's calibration (raw ticks)
                    range_min=m.get_range_min(), range_max=m.get_range_max(),
                    range_frozen=bool(m.get_range_freezed()),
                    t=now)
            with self._lock:
                for i, m in upd.items():
                    old = self._motors.get(i)
                    if old and now - old["t"] < 0.2:
                        d = abs((m["pos"] - old["pos"] + 2048) % 4096 - 2048)
                        if d > JUMP_TICKS:
                            self._jump = (i, d, now)
                self._motors.update(upd)
                self._t_frame = now
                for i, m in upd.items():
                    self._peak[i] = max(self._peak.get(i, 0.0), m["load"])


# ---------------------------------------------------------------------------- read test
if __name__ == "__main__":
    logging.basicConfig(stream=sys.stderr, level=logging.INFO, format="[bridge] %(message)s")
    if "--release" in sys.argv:          # python robot_bridge.py --release : torque off
        bot = RealElRobot().start()
        on = bot.torque_on()
        if not on:
            print("torque is already off on all servos")
            sys.exit(0)
        if input(f"torque is ON for servos {on}. Torque OFF? The arm sags or falls: "
                 f"put your hand on it first. [y/N] ").strip().lower() not in ("y", "yes"):
            sys.exit(1)
        bot.release()
        time.sleep(0.5)
        print("torque off" if not bot.torque_on() else f"still on: {bot.torque_on()}")
        sys.exit(0)
    bot = RealElRobot()
    print(f"bus {bot.bus_serial} via Station at {bot.host}; READ ONLY, nothing is sent", flush=True)
    bot.start()
    ms = bot.motors()
    print(f"servos: {sorted(ms)}   torque on: {bot.torque_on() or 'none'}", flush=True)
    if bot.cal is None:
        print("no calibration.json yet: showing raw ticks only", flush=True)
    try:
        while True:
            ms = bot.motors()
            raw = "  ".join(f"{i}:{ms[i]['pos']:4d}" for i in sorted(ms))
            line = f"raw {raw}"
            if bot.cal:
                try:
                    q = bot.read_joints()
                    line += "   sim " + " ".join(f"{l}={math.degrees(v):+6.1f}°" for l, v in zip(LABELS, q))
                except StaleReading as e:
                    line += f"   STALE: {e}"
            print("\r" + line, end="", flush=True)
            time.sleep(0.1)
    except KeyboardInterrupt:
        print()
