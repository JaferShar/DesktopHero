"""
MCP server that exposes the simulated ElRobot (MuJoCo) as robot tools.

Any MCP client can drive it: the agent.py script (Claude Sonnet via the API),
Claude Code (`claude mcp add elrobot -- python robot_mcp_server.py`) or Claude Desktop.

    python robot_mcp_server.py                       # stdio MCP server + web UI (http://localhost:8090)
    ELROBOT_UI=viewer python robot_mcp_server.py     # MuJoCo viewer window instead
    ELROBOT_UI=none python robot_mcp_server.py       # headless (ELROBOT_NO_VIEWER=1 works too)

Design: the LLM never sends joint angles. It gets a small set of task-level tools
(scene state, move gripper to x/y/z, open/close) and this server does the
inverse kinematics and the motion. Later the same tools can drive the real arm.

Coordinates: metres, robot base at the origin, +z up, the arm faces +y.
NEVER print() to stdout here: stdout is the MCP channel. Log to stderr.
"""
import functools
import os
import sys
import threading
import time
import logging

# UI: web (browser page with sim + cameras, default) | viewer (MuJoCo window) | none
UI = os.environ.get("ELROBOT_UI", "none" if os.environ.get("ELROBOT_NO_VIEWER") == "1" else "web")
if UI == "web":
    os.environ.setdefault("MUJOCO_GL", "egl")    # offscreen rendering; must be set before importing mujoco

import numpy as np
import mujoco

try:                                   # mcp >= 2.0
    from mcp.server.mcpserver import MCPServer as _Server
except ImportError:                    # mcp 1.x
    from mcp.server.fastmcp import FastMCP as _Server

logging.basicConfig(stream=sys.stderr, level=logging.INFO, format="[elrobot] %(message)s")
log = logging.getLogger("elrobot")

HERE = os.path.dirname(os.path.abspath(__file__))
SCENE = os.environ.get("ELROBOT_SCENE", os.path.join(HERE, "elrobot_scene.xml"))
# Pure contact physics by default, so the sim predicts what the real gripper will do.
# ELROBOT_GRASP_ASSIST=1 attaches grasped objects to the gripper (demo fallback only).
GRASP_ASSIST = os.environ.get("ELROBOT_GRASP_ASSIST", "0") == "1"
# sim:  simulation only.
# twin: the sim mirrors the real arm (read only, nothing is sent to the robot, motion tools disabled).
# real: every motion is checked in the sim first (IK, collisions, grasp), then the same joint
#       trajectory is sent to the real arm; the sim keeps mirroring the real readings.
MODE = os.environ.get("ELROBOT_MODE", "sim")
if MODE not in ("sim", "twin", "real"):
    sys.exit(f"ELROBOT_MODE={MODE!r}: use sim, twin or real")
MIRROR = MODE in ("twin", "real")
FINGER_PER_RAD = 0.0115     # finger slide per gripper gear radian (equality in elrobot_scene.xml)

ARM_JOINTS = [f"rev_motor_0{i}" for i in range(1, 8)]
GRIPPER_ACT = "servo_08"
GRIPPER_OPEN, GRIPPER_CLOSED = 0.0, 2.2
OBJECTS = ["cube", "pen_red", "pen_blue", "paper"]
# reachable with the gripper pointing down (measured with the IK below)
WORKSPACE = dict(x=(-0.25, 0.25), y=(0.08, 0.30), z=(0.0, 0.12))

# ----------------------------------------------------------------------------
model = mujoco.MjModel.from_xml_path(SCENE)
data = mujoco.MjData(model)
ik_data = mujoco.MjData(model)
lock = threading.RLock()

tcp_id = model.site("tcp").id
arm_qadr = np.array([model.jnt_qposadr[model.joint(n).id] for n in ARM_JOINTS])
arm_dadr = np.array([model.jnt_dofadr[model.joint(n).id] for n in ARM_JOINTS])
arm_lo = np.array([model.jnt_range[model.joint(n).id][0] for n in ARM_JOINTS])
arm_hi = np.array([model.jnt_range[model.joint(n).id][1] for n in ARM_JOINTS])
arm_act = np.array([model.actuator(n.replace("rev_motor_", "servo_")).id for n in ARM_JOINTS])
grip_act = model.actuator(GRIPPER_ACT).id
grip_q = model.jnt_qposadr[model.joint("rev_motor_08").id]

attached = {"name": None, "pos": None, "rot": None}   # grasp-assist state

plan_data = mujoco.MjData(model)          # real mode: the sim check runs on this copy
_j1_body = int(model.jnt_bodyid[model.joint("rev_motor_01").id])


def _subtree(root):
    out, todo = set(), [root]
    while todo:
        b = todo.pop()
        out.add(b)
        todo += [c for c in range(1, model.nbody) if model.body_parentid[c] == b and c != b]
    return out


ROBOT_BODIES = _subtree(_j1_body)         # moving robot parts: J1 link .. jaws
bot = None                                # RealElRobot in real/twin mode
real_error = None                         # why the real arm was not enabled at startup


def _obj_qadr(name):
    jid = model.body(name).jntadr[0]
    return model.jnt_qposadr[jid], model.jnt_dofadr[jid]


# ----------------------------------------------------------------------------
# simulation thread: steps physics in real time and refreshes the viewer
def sim_loop(use_viewer=False):
    viewer = mujoco.viewer.launch_passive(model, data) if use_viewer else None
    last_sync = 0.0
    while viewer is None or viewer.is_running():
        t0 = time.time()
        with lock:
            if MIRROR:
                _apply_twin()
            mujoco.mj_step(model, data)
            if attached["name"] and (GRASP_ASSIST or MODE == "real"):
                _carry_attached(data)
            if viewer and t0 - last_sync > 1 / 60:
                viewer.sync()
                last_sync = t0
        time.sleep(max(0.0, model.opt.timestep - (time.time() - t0)))
    log.info("viewer closed")
    os._exit(0)


# ----------------------------------------------------------------------------
# twin mode: the real arm's joint readings drive the simulated arm
twin = {"q": None, "t": 0.0, "error": "waiting for the first reading"}
_finger_qadr = [model.jnt_qposadr[model.joint(j).id] for j in ("rev_motor_08_1", "rev_motor_08_2")]
_mirror_dadr = [model.jnt_dofadr[model.joint(j).id]
                for j in ARM_JOINTS + ["rev_motor_08", "rev_motor_08_1", "rev_motor_08_2"]]


def twin_loop(bot, hz=30.0):
    """Read the real joints (sim radians) at ~30 Hz. Never sends anything."""
    last_warn = 0.0
    while True:
        try:
            q = np.array(bot.read_joints(max_age=0.25))
            twin.update(q=q, t=time.time(), error=None)
        except Exception as e:          # stale / missing readings, Station down, no calibration
            twin["error"] = str(e)
            if time.time() - last_warn > 5:
                log.warning("twin: %s", e)
                last_warn = time.time()
        time.sleep(1 / hz)


def _apply_twin():
    """Pin the sim arm to the newest real reading (called with the lock held, before mj_step).
    ctrl is set to the same pose so the position actuators do not pull against it."""
    q = twin["q"]
    if q is None:
        return
    data.qpos[arm_qadr] = q[:7]
    data.qpos[grip_q] = q[7]
    data.qpos[_finger_qadr[0]] = -FINGER_PER_RAD * q[7]
    data.qpos[_finger_qadr[1]] = FINGER_PER_RAD * q[7]
    data.qvel[_mirror_dadr] = 0.0
    data.ctrl[arm_act] = q[:7]
    data.ctrl[grip_act] = float(np.clip(q[7], GRIPPER_OPEN, GRIPPER_CLOSED))


def _twin_state():
    if not MIRROR:
        return None
    age = time.time() - twin["t"] if twin["t"] else None
    ok = twin["error"] is None and age is not None and age < 0.5
    st = {"ok": ok, "age_ms": None if age is None else round(age * 1000),
          "error": None if ok else (twin["error"] or f"last reading {age:.1f} s old")}
    if MODE == "real":
        torque = bot.torque_on() if bot else []
        st.update(controls=True, enabled=bool(bot and bot.enabled and torque),
                  torque_on=len(torque), stopped=bot.stopped if bot else "not connected")
    return st


class SimCheckFailed(RuntimeError):
    """The motion failed its check in the simulation; the real arm did not move."""


def _motion_tool(fn):
    """twin: motion tools do nothing. real: safety stops and failed sim checks become tool errors."""
    @functools.wraps(fn)
    def wrapper(*args, **kwargs):
        if MODE == "twin":
            return {"ok": False, "error": "twin mode: the simulation mirrors the real arm; "
                                          "motion tools are disabled (nothing is sent to the robot)"}
        if MODE != "real":
            return fn(*args, **kwargs)
        from robot_bridge import SafetyStop
        try:
            return fn(*args, **kwargs)
        except SafetyStop as e:
            state = ("The real arm holds its position" if bot and bot.enabled and bot.torque_on()
                     else "The real arm has torque OFF (limp)")
            return {"ok": False, "error": f"SAFETY STOP: {e}. {state}. "
                                          "Stop and tell the user; only a human can resume (web UI)."}
        except SimCheckFailed as e:
            return {"ok": False, "error": f"refused by the simulation check: {e}. "
                                          "The real arm did not move."}
    return wrapper


def _carry_attached(d):
    """Grasp assist: keep the attached object fixed relative to the TCP (in MjData d)."""
    qa, da = _obj_qadr(attached["name"])
    R = d.site_xmat[tcp_id].reshape(3, 3)
    p = d.site_xpos[tcp_id]
    pos = p + R @ attached["pos"]
    quat = np.zeros(4)
    mujoco.mju_mat2Quat(quat, (R @ attached["rot"]).flatten())
    d.qpos[qa:qa + 3] = pos
    d.qpos[qa + 3:qa + 7] = quat
    d.qvel[da:da + 6] = 0


# ----------------------------------------------------------------------------
# inverse kinematics (damped least squares, 7 arm joints)
def _target_rot(yaw_deg):
    """Gripper pointing down; jaws close along the horizontal direction yaw_deg."""
    yaw = np.radians(yaw_deg)
    x = np.array([np.cos(yaw), np.sin(yaw), 0.0])   # closing direction
    y = np.array([0.0, 0.0, -1.0])                   # finger direction = down
    z = np.cross(x, y)
    return np.column_stack([x, y, z])


def solve_ik(pos, yaw_deg, q_start):
    Rd = _target_rot(yaw_deg)
    ik_data.qpos[:] = data.qpos
    ik_data.qpos[arm_qadr] = q_start
    jacp = np.zeros((3, model.nv))
    jacr = np.zeros((3, model.nv))
    for _ in range(400):
        mujoco.mj_kinematics(model, ik_data)
        mujoco.mj_comPos(model, ik_data)
        p = ik_data.site_xpos[tcp_id]
        R = ik_data.site_xmat[tcp_id].reshape(3, 3)
        e_pos = pos - p
        e_rot = 0.5 * sum(np.cross(R[:, i], Rd[:, i]) for i in range(3))
        if np.linalg.norm(e_pos) < 1e-3 and np.linalg.norm(e_rot) < 1e-2:
            break
        mujoco.mj_jacSite(model, ik_data, jacp, jacr, tcp_id)
        J = np.vstack([jacp[:, arm_dadr], 0.3 * jacr[:, arm_dadr]])
        e = np.concatenate([e_pos, 0.3 * e_rot])
        dq = J.T @ np.linalg.solve(J @ J.T + 1e-4 * np.eye(6), e)
        q = np.clip(ik_data.qpos[arm_qadr] + np.clip(dq, -0.2, 0.2), arm_lo, arm_hi)
        ik_data.qpos[arm_qadr] = q
    mujoco.mj_kinematics(model, ik_data)
    err = float(np.linalg.norm(pos - ik_data.site_xpos[tcp_id]))
    return ik_data.qpos[arm_qadr].copy(), err


_rng = np.random.default_rng(0)


def solve_ik_best(pos, yaw_deg):
    """Try the current pose first, then a few other start poses (avoids local minima)."""
    with lock:
        q_now = data.qpos[arm_qadr].copy()
    best = solve_ik(pos, yaw_deg, q_now)
    seeds = [np.zeros(7)] + [_rng.uniform(arm_lo, arm_hi) * 0.6 for _ in range(20)]   # stops early
    for s in seeds:
        if best[1] < 0.002:
            break
        cand = solve_ik(pos, yaw_deg, s)
        if cand[1] < best[1]:
            best = cand
    return best


def _move_arm(q_goal, duration):
    if MODE == "real":
        _real_move(q_goal, None, duration)
        return
    with lock:
        q0 = data.ctrl[arm_act].copy()
    steps = max(1, int(duration * 50))
    for k in range(1, steps + 1):
        s = k / steps
        s = s * s * (3 - 2 * s)                       # smooth start/stop
        with lock:
            data.ctrl[arm_act] = q0 + s * (q_goal - q0)
        time.sleep(duration / steps)
    time.sleep(0.4)                                   # let it settle


def _tcp():
    with lock:
        return data.site_xpos[tcp_id].copy()


def _gripper_opening():
    with lock:
        q = data.qpos[grip_q]
    return float(np.clip(1 - q / GRIPPER_CLOSED, 0, 1))


JAW_BODIES = {model.body("Gripper_Jaw_01_v1_1").id, model.body("Gripper_Jaw_02_v1_1").id}


def _gripped_object(d=None):
    """Name of the object both jaws are touching, or None."""
    d = data if d is None else d
    touching = {}
    for i in range(d.ncon):
        c = d.contact[i]
        b1, b2 = model.geom_bodyid[c.geom1], model.geom_bodyid[c.geom2]
        for jaw, other in ((b1, b2), (b2, b1)):
            if jaw in JAW_BODIES:
                touching.setdefault(model.body(other).name, set()).add(jaw)
    for name, jaws in touching.items():
        if name in OBJECTS and len(jaws) == 2:
            return name
    return None


def _wait_gripper(timeout):
    """Wait until the gripper gear stops moving."""
    t_end = time.time() + timeout
    time.sleep(0.2)
    while time.time() < t_end:
        with lock:
            v = abs(float(data.qvel[model.jnt_dofadr[model.joint("rev_motor_08").id]]))
        if v < 0.05:
            break
        time.sleep(0.05)


def _r(v):
    return [round(float(x), 3) for x in v]


# ----------------------------------------------------------------------------
# real mode: check every motion in the sim, then send the same trajectory to the real arm
REAL_RATE = 40.0            # Hz, command stream to the real arm
GRIP_HOLD_MARGIN = 0.15     # rad: real gripper stalled this far before closed = something is held
GRIP_SQUEEZE = 0.10         # rad beyond the stall point: gentle squeeze (plus the servo torque limit)


def _contact_name(b, g):
    """Name of a non-robot thing in contact: object body, 'desk', 'pen_cup'; None for the robot base."""
    if b != 0:
        return model.body(b).name
    name = model.geom(g).name
    if not name:
        return None                 # unnamed world geoms = the robot's fixed base
    return "pen_cup" if name.startswith("cup_") else name


def _robot_contacts(d, held=None):
    """{(robot part, other thing)} for every contact between a moving robot part and the world.
    With held=<object>: also (object, other thing) for the carried object, except with the robot
    and the desk (putting it down is fine; hitting the cup or another object is not)."""
    out = set()
    held_b = model.body(held).id if held else -1
    for i in range(d.ncon):
        c = d.contact[i]
        b1, b2 = model.geom_bodyid[c.geom1], model.geom_bodyid[c.geom2]
        if held_b in (b1, b2):
            ob, og = (b2, c.geom2) if b1 == held_b else (b1, c.geom1)
            other = None if ob in ROBOT_BODIES else _contact_name(ob, og)
            if other and other != "desk":
                out.add((held, other))
            continue
        if (b1 in ROBOT_BODIES) == (b2 in ROBOT_BODIES):
            continue
        rb, ob, og = (b1, b2, c.geom2) if b1 in ROBOT_BODIES else (b2, b1, c.geom1)
        other = _contact_name(ob, og)
        if other:
            out.add((model.body(rb).name, other))
    return out


def _set_arm(d, q, qd=None):
    d.qpos[arm_qadr] = q[:7]
    d.qvel[arm_dadr] = 0.0 if qd is None else qd[:7]
    d.ctrl[arm_act] = q[:7]


def _rollout(q0, goal, T, allow=()):
    """Run the planned trajectory in a copy of the live sim. The arm joints are pinned to the plan
    (the real servos track within ~1 deg); the gripper and the objects are simulated.
    Returns new robot-world contacts (except allowed ones) and the predicted grasp."""
    with lock:
        mujoco.mj_copyData(plan_data, model, data)
    d = plan_data
    _set_arm(d, q0)
    d.ctrl[grip_act] = float(np.clip(q0[7], GRIPPER_OPEN, GRIPPER_CLOSED))
    mujoco.mj_forward(model, d)
    held = attached["name"]
    before = _robot_contacts(d, held)                # e.g. resting on the desk at the start
    dt = model.opt.timestep
    n, settle = int(T / dt), int(0.4 / dt)
    hits = {}
    for k in range(n + settle):
        s = min(1.0, k * dt / T)
        s2 = min(1.0, (k + 1) * dt / T)
        q = q0 + (s * s * (3 - 2 * s)) * (goal - q0)
        q_next = q0 + (s2 * s2 * (3 - 2 * s2)) * (goal - q0)
        _set_arm(d, q, (q_next - q) / dt)
        d.ctrl[grip_act] = float(np.clip(q[7], GRIPPER_OPEN, GRIPPER_CLOSED))
        mujoco.mj_step(model, d)
        if attached["name"]:
            _carry_attached(d)
        if k % 5 == 0:
            for part, other in _robot_contacts(d, held) - before:
                if other not in allow and other != held:
                    hits.setdefault(other, part)
    return {"collisions": [f"{part} would hit {other}" for other, part in hits.items()],
            "holding": _gripped_object(d)}


def _real_move(q_arm, grip, duration, allow=()):
    """Sim check, then stream the same smooth joint trajectory to the real arm.
    q_arm: 7 targets or None (keep); grip: gripper gear target or None (keep)."""
    from robot_bridge import GRIPPER_SPEED, MAX_JOINT_SPEED, SafetyStop
    if bot is None or not bot.enabled:
        raise SafetyStop("the real arm is not enabled" + (f" ({real_error})" if real_error else ""))
    if bot.stopped:
        raise SafetyStop(f"emergency stop is latched ({bot.stopped})")
    lo, hi = np.array(bot.limits()).T
    q0 = np.clip(np.array(bot._cmd, dtype=float), lo, hi)
    goal = q0.copy()
    if q_arm is not None:
        goal[:7] = q_arm
    if grip is not None:
        goal[7] = grip
    goal = np.clip(goal, lo, hi)
    # duration so the smoothstep peak (1.5 x average) stays under 90 % of the bridge speed limits
    T = max(duration, 0.3,
            1.5 * float(np.max(np.abs(goal[:7] - q0[:7]))) / (0.9 * MAX_JOINT_SPEED),
            1.5 * abs(goal[7] - q0[7]) / (0.9 * GRIPPER_SPEED))
    check = _rollout(q0, goal, T, allow)
    if check["collisions"]:
        raise SimCheckFailed("; ".join(check["collisions"]))
    t0 = time.time()
    while True:
        s = min(1.0, (time.time() - t0) / T)
        q = q0 + (s * s * (3 - 2 * s)) * (goal - q0)
        bot.write_joints(q[:7], q[7])
        if s >= 1.0:
            break
        time.sleep(1 / REAL_RATE)
    for _ in range(int(0.4 * REAL_RATE)):           # settle on the final target
        bot.write_joints(goal[:7], goal[7])
        time.sleep(1 / REAL_RATE)
    return check


def _attach(name):
    """Real mode: the sim object follows the gripper while the real one is held."""
    with lock:
        tcp = data.site_xpos[tcp_id].copy()
        R = data.site_xmat[tcp_id].reshape(3, 3)
        b = model.body(name).id
        attached.update(name=name, pos=R.T @ (data.xpos[b] - tcp),
                        rot=R.T @ data.xmat[b].reshape(3, 3))


# jaw gap (between the pads) = JAW_GAP_OPEN - JAW_GAP_PER_RAD * gear angle (measured in this model)
JAW_GAP_OPEN, JAW_GAP_PER_RAD = 0.0502, 0.023
PRESHAPE_MARGIN = 0.010     # m: open only this much wider than the object before a grasp


MIN_GRASP_HEIGHT = 0.008    # m: flatter objects (paper) cannot be picked with the jaws
# m between the jaw tips and the desk at the lowest grasp; thin objects (pens) need the tips
# below their middle, so this must stay small. The real arm's height accuracy depends on the calibration.
DESK_CLEARANCE = float(os.environ.get("ELROBOT_DESK_CLEARANCE", "0.0015"))
grasp = {"yaw": 0.0, "height": 0.015}   # how the held object was picked: used by place_at
_GEOM = mujoco.mjtGeom


def _wrap_yaw(deg):
    """A parallel gripper is symmetric: yaw and yaw+180 are the same grasp. Map to (-90, 90]."""
    return float(-((-deg + 90.0) % 180.0 - 90.0))


def _object_half_height(name):
    """Vertical half extent of the object as it lies now."""
    gid = model.geom(name + "_geom").id
    size, typ = model.geom_size[gid], _GEOM(int(model.geom_type[gid]))   # np.int32 fails `in`
    with lock:
        R = data.geom_xmat[gid].reshape(3, 3).copy()
    if typ == _GEOM.mjGEOM_BOX:
        return float(np.sum(np.abs(R[2, :]) * size))
    if typ in (_GEOM.mjGEOM_CAPSULE, _GEOM.mjGEOM_CYLINDER):
        return float(size[0] + abs(R[2, 2]) * size[1])
    return float(size[0])


def _grasp_options(name):
    """[(yaw_deg, width_m)] top grasps for the object as it lies now, best first:
    a pen is gripped across its axis, a box across a side that fits between the jaws."""
    gid = model.geom(name + "_geom").id
    size, typ = model.geom_size[gid], _GEOM(int(model.geom_type[gid]))   # np.int32 fails `in`
    with lock:
        R = data.geom_xmat[gid].reshape(3, 3).copy()
    yaw_of = lambda v: _wrap_yaw(np.degrees(np.arctan2(v[1], v[0])))
    if typ in (_GEOM.mjGEOM_CAPSULE, _GEOM.mjGEOM_CYLINDER):
        axis = R[:, 2]
        if abs(axis[2]) > 0.7:                       # standing upright: any direction works
            return [(0.0, 2 * float(size[0])), (90.0, 2 * float(size[0]))]
        return [(_wrap_yaw(yaw_of(axis) + 90.0), 2 * float(size[0]))]
    if typ == _GEOM.mjGEOM_BOX:
        sides = sorted(((float(size[k]) * 2, R[:, k]) for k in range(3) if abs(R[2, k]) < 0.7),
                       key=lambda t: t[0])           # horizontal box axes, narrowest first
        return [(yaw_of(ax), w) for w, ax in sides if w < JAW_GAP_OPEN - 0.004]
    return [(0.0, 2 * float(size[0])), (90.0, 2 * float(size[0]))]


_zmin = None
_sag = {"at": None, "offset": np.zeros(3)}    # real mode: last measured servo sag (aim - reached)


def _safe_grasp_z(x, y, yaw, z_wanted):
    """Lowest TCP height >= z_wanted at which the jaws clear the desk by DESK_CLEARANCE at THIS
    spot, for both IK solutions (yaw, yaw+180). Kinematic check on a copy of the scene."""
    d = mujoco.MjData(model)
    with lock:
        d.qpos[:] = data.qpos
    z = max(z_wanted, _z_min_grasp() - DESK_CLEARANCE - 0.002)
    for _ in range(25):                          # 1 mm steps, at most 25 mm up
        clear = True
        for yw in (yaw, yaw + 180.0):
            q, err = solve_ik_best(np.array([x, y, z]), yw)
            if err > 0.01:
                continue
            d.qpos[arm_qadr] = q
            mujoco.mj_forward(model, d)
            if any(o == "desk" for _, o in _robot_contacts(d)):
                clear = False
                break
        if clear:
            return max(z_wanted, z + DESK_CLEARANCE)
        z += 0.001
    return z + DESK_CLEARANCE


def _z_min_grasp():
    """Lowest gripper (TCP) height at which the jaws stay clear of the desk (+DESK_CLEARANCE)."""
    global _zmin
    if _zmin is None:
        d = mujoco.MjData(model)
        z_ok = 0.04
        for z in np.arange(0.04, -0.0005, -0.001):
            q, err = solve_ik(np.array([0.0, 0.15, z]), 0.0, np.zeros(7))
            d.qpos[:] = model.qpos0
            d.qpos[arm_qadr] = q
            mujoco.mj_forward(model, d)
            if err > 0.002 or any(o == "desk" for _, o in _robot_contacts(d)):
                break
            z_ok = float(z)
        _zmin = z_ok + DESK_CLEARANCE
        log.info("lowest safe grasp height: %.1f mm", _zmin * 1000)
    return _zmin


def _preshape(width):
    """Open the gripper just wide enough for the object (smaller footprint next to clutter)."""
    g = float(np.clip((JAW_GAP_OPEN - width - PRESHAPE_MARGIN) / JAW_GAP_PER_RAD,
                      GRIPPER_OPEN, GRIPPER_CLOSED))
    attached["name"] = None
    if MODE == "real":
        _real_move(None, max(g, bot.limits()[7][0]), 0.8)
    else:
        with lock:
            data.ctrl[grip_act] = g
        _wait_gripper(2.0)


def _nearest_object(max_dist=0.05):
    with lock:
        tcp = data.site_xpos[tcp_id].copy()
        d = {n: float(np.linalg.norm(data.xpos[model.body(n).id] - tcp)) for n in OBJECTS}
    n = min(d, key=d.get)
    return n if d[n] < max_dist else None


def _real_open():
    attached["name"] = None
    _real_move(None, bot.limits()[7][0], 0.8)
    return {"ok": True, "opening": round(_gripper_opening(), 2)}


def _real_close():
    closed = bot.limits()[7][1]
    check = _real_move(None, closed, 1.0, allow=tuple(OBJECTS))
    g = bot.read_joints()[7]
    blocked = g < closed - GRIP_HOLD_MARGIN         # the jaws stopped on something
    held = None
    if blocked:
        held = check["holding"] or _nearest_object()
        _real_move(None, min(g + GRIP_SQUEEZE, closed), 0.3, allow=tuple(OBJECTS))   # gentle squeeze
        if held:
            _attach(held)
    return {"ok": True, "holding": held, "real_gripper_blocked": bool(blocked),
            "sim_predicted": check["holding"], "opening": round(_gripper_opening(), 2),
            "note": None if blocked else "the real gripper closed fully: nothing between the jaws"}


# ----------------------------------------------------------------------------
server = _Server(
    "elrobot-sim",
    instructions=(
        "Simulated 7-DOF ElRobot arm with a parallel gripper on a desk. Units: metres. "
        "Robot base at the origin, +z up, the arm faces +y. Call get_scene_state first. "
        "Reachable with the gripper pointing down: x -0.25..0.25, y 0.08..0.30, z 0..0.12. "
        "Prefer pick_object(name) and place_at(x, y). For manual control: open_gripper, move "
        "above the object (z = 0.08), descend to its centre height, close_gripper, lift to z = 0.10. "
        "get_scene_state tells the mode: in 'real' mode every motion is checked in the simulation and "
        "then executed by the REAL arm. If a tool reports a SAFETY STOP, do not retry: stop and tell "
        "the user. Call stop() at once if anything looks wrong."
    ),
)


@server.tool()
def stop() -> dict:
    """Emergency stop: the real arm holds its present position and refuses further motion
    until a human presses RESUME in the web UI. Harmless in simulation."""
    if MODE != "real" or bot is None:
        return {"ok": True, "note": f"{MODE} mode: nothing to stop"}
    bot.stop("stop tool")
    return {"ok": True, "stopped": True, "note": "the real arm holds its position; a human must resume"}


@server.tool()
def get_scene_state() -> dict:
    """Positions (x, y, z in metres) of the gripper and all objects on the desk,
    gripper opening (1 = open, 0 = closed) and what the gripper holds."""
    with lock:
        objs = {}
        for n in OBJECTS:
            b = model.body(n)
            g = model.geom(n + "_geom")
            objs[n] = {"position": _r(data.xpos[b.id]),
                       "half_size": _r(model.geom_size[g.id]),
                       "shape": mujoco.mjtGeom(model.geom_type[g.id]).name.replace("mjGEOM_", "").lower()}
        cup = data.geom_xpos[model.geom("cup_bottom").id]  # static body is fused into world
    return {
        "gripper": {"tcp_position": _r(_tcp()), "opening": round(_gripper_opening(), 2),
                    "holding": attached["name"]},
        "objects": objs,
        "pen_cup": {"position": _r(cup), "inner_half_size": 0.027, "height": 0.09},
        "workspace": {k: list(v) for k, v in WORKSPACE.items()},
        "mode": MODE,
        **({"real_arm": _twin_state()} if MIRROR else {}),
    }


@server.tool()
@_motion_tool
def move_gripper_to(x: float, y: float, z: float, yaw_deg: float = 0.0,
                    duration: float = 1.5) -> dict:
    """Move the gripper centre (between the jaws) to x, y, z in metres, pointing down.
    yaw_deg sets the jaw closing direction in the horizontal plane (0 = along x, 90 = along y).
    Fails without moving if the target is out of reach."""
    target = np.array([x, y, z])
    for k, (lo, hi) in zip("xyz", WORKSPACE.values()):
        v = {"x": x, "y": y, "z": z}[k]
        if not lo <= v <= hi:
            return {"ok": False, "error": f"{k}={v} outside workspace {lo}..{hi}"}
    with lock:
        q_now = data.qpos[arm_qadr].copy()
    # aim point P: real mode pre-compensates the servo sag measured at the last nearby target
    sag = _sag["offset"] if (MODE == "real" and _sag["at"] is not None
                             and np.linalg.norm(target - _sag["at"]) < 0.06) else np.zeros(3)
    cands, best_err = [], 1e9
    for yw in (yaw_deg, yaw_deg + 180.0):        # parallel jaws: yaw and yaw+180 grip the same way
        for P_try in ([target + sag, target] if sag.any() else [target]):
            q_c, e_c = solve_ik_best(P_try, yw)
            best_err = min(best_err, e_c)
            if e_c <= 0.01:
                cands.append((float(np.max(np.abs(q_c - q_now))), yw, q_c, P_try))
                break
    if not cands:
        return {"ok": False, "error": f"unreachable with the gripper pointing down "
                                      f"(closest {best_err*100:.1f} cm away)"}
    _, yaw_deg, q, P = min(cands, key=lambda c: c[0])   # least joint motion
    _move_arm(q, max(0.3, duration))
    # closed-loop touch-up: commanding P gives R, so the servo sag is P - R; aim at target + sag
    for _ in range(2):
        R = _tcp()
        if np.linalg.norm(target - R) < 0.003:
            break
        P2 = target + (P - R)
        q2, err2 = solve_ik(P2, yaw_deg, q)
        if err2 > 0.01:
            break
        q, P = q2, P2
        _move_arm(q, 0.4)
    reached = _tcp()
    if MODE == "real":
        _sag.update(at=target.copy(), offset=P - reached)
    return {"ok": True, "tcp_position": _r(reached),
            "error_cm": round(float(np.linalg.norm(reached - target)) * 100, 2)}


@server.tool()
@_motion_tool
def open_gripper() -> dict:
    """Open the gripper fully (releases anything it holds)."""
    if MODE == "real":
        return _real_open()
    attached["name"] = None
    with lock:
        data.ctrl[grip_act] = GRIPPER_OPEN
    _wait_gripper(2.0)
    return {"ok": True, "opening": round(_gripper_opening(), 2)}


@server.tool()
@_motion_tool
def close_gripper() -> dict:
    """Close the gripper. Reports whether an object is now held."""
    if MODE == "real":
        return _real_close()
    with lock:
        data.ctrl[grip_act] = GRIPPER_CLOSED
    _wait_gripper(3.0)
    with lock:
        tcp = data.site_xpos[tcp_id].copy()
        held = _gripped_object()                   # both jaws touch the object
        if held:
            nearest = held
            if True:
                R = data.site_xmat[tcp_id].reshape(3, 3)
                b = model.body(nearest).id
                attached.update(name=nearest,
                                pos=R.T @ (data.xpos[b] - tcp),
                                rot=R.T @ data.xmat[b].reshape(3, 3))
    return {"ok": True, "holding": held, "opening": round(_gripper_opening(), 2),
            "note": None if held else "nothing between the jaws"}


@server.tool()
@_motion_tool
def pick_object(name: str) -> dict:
    """One-call pick: open, approach from above, descend, grasp and lift the named object
    (e.g. "cube", "pen_red"). The jaws are turned to fit the object (pens are gripped across).
    Returns whether it is held. Use this instead of the single steps when you can."""
    if name not in OBJECTS:
        return {"ok": False, "error": f"unknown object {name}, choose from {OBJECTS}"}
    half_h = _object_half_height(name)
    if 2 * half_h < MIN_GRASP_HEIGHT:
        return {"ok": False, "error": f"{name} is too flat to pick up with the gripper "
                                      f"({2 * half_h * 1000:.0f} mm high)"}
    options = _grasp_options(name)
    if not options:
        return {"ok": False, "error": f"{name} is too wide for the gripper"}
    with lock:
        pos = data.xpos[model.body(name).id].copy()
    x, y = float(pos[0]), float(pos[1])
    for yaw, width in options:               # next option if the approach would hit something
        _preshape(width)
        z_grasp = _safe_grasp_z(x, y, yaw, float(pos[2]))   # thin objects: as low as the desk allows here
        for z, dur in [(0.08, 1.5), (z_grasp, 1.0)]:
            r = move_gripper_to(x, y, z, yaw, dur)
            if not r["ok"]:
                break
        if r["ok"]:
            break
        if "refused by the simulation check" not in r.get("error", ""):
            return {"ok": False, "step": "approach", **r}
        move_gripper_to(x, y, 0.08, yaw, 1.0)    # back up before the next orientation
    else:
        return {"ok": False, "step": "approach", **r}
    c = close_gripper()
    grasp.update(yaw=yaw, height=z_grasp - (float(pos[2]) - half_h))   # TCP above the object's bottom
    lift = move_gripper_to(x, y, 0.08, yaw, 1.0)     # back to the approach point (known reachable)
    if not lift["ok"]:
        return {"ok": False, "step": "lift", "holding": c["holding"], **lift}
    return {"ok": bool(c["holding"]), "holding": c["holding"], "yaw_deg": round(yaw),
            "tcp_position": _r(_tcp())}


@server.tool()
@_motion_tool
def place_at(x: float, y: float) -> dict:
    """One-call place: carry the held object to x, y, lower it onto the desk, release
    and move back up."""
    held = attached["name"] or "object"
    yaw = grasp["yaw"]                        # keep the orientation it was picked with
    z_place = max(_z_min_grasp(), grasp["height"] + 0.004)   # object bottom ~4 mm above the desk
    r = move_gripper_to(x, y, 0.08, yaw, 1.5)
    if not r["ok"]:
        return {"ok": False, "step": "carry", **r}
    r = move_gripper_to(x, y, z_place, yaw, 1.0)
    if not r["ok"]:
        return {"ok": False, "step": "lower", **r}
    open_gripper()
    move_gripper_to(x, y, 0.08, yaw, 0.8)
    return {"ok": True, "placed": held, "at": [round(x, 3), round(y, 3)]}


@server.tool()
@_motion_tool
def go_home() -> dict:
    """Move the arm to a safe pose above the desk."""
    return move_gripper_to(0.0, 0.18, 0.10, 0.0, 1.5)


# ----------------------------------------------------------------------------
def _ui_status():
    """Extra fields for the web UI header (called with the sim lock held)."""
    return {"holding": _gripped_object(), "real_arm": _twin_state()}


def _start_web_ui():
    try:
        from web_ui import WebUI
        cams = None
        if os.environ.get("ELROBOT_CAMS", "1") == "1":
            from station_cams import StationCams
            cams = StationCams()
            cams.start()
        controls = None
        if MODE == "real":
            controls = {"stop": lambda: bot and bot.stop("STOP button (web UI)"),
                        "resume": lambda: bot and bot.enabled and bot.resume(),
                        "release": lambda: bot and bot.release(),
                        "enable": lambda: bot and bot.enable()}
        WebUI(model, data, lock, status_fn=_ui_status, cams=cams, controls=controls).start()
        return True
    except Exception as e:      # e.g. port in use
        log.warning("web UI not started: %s", e)
        return False


def start_simulation(ui=UI):
    """Start the physics thread and the chosen UI (web | viewer | none).
    Real mode needs its own web UI (its STOP button): without it the arm is not enabled."""
    with lock:
        data.ctrl[arm_act] = data.qpos[arm_qadr]
    if ui == "viewer":
        import mujoco.viewer  # noqa: F401  (needed before launch_passive)
    global bot
    ui_ok = ui != "web" or _start_web_ui()
    if MIRROR:
        from robot_bridge import RealElRobot
        bot = RealElRobot()
        try:
            bot.start(timeout=5.0)              # keeps retrying in the background if this fails
            log.info("%s mode: real arm on bus %s", MODE, bot.bus_serial)
            if MODE == "real" and not ui_ok:
                raise RuntimeError(f"the web UI (STOP button) could not start on port "
                                   f"{os.environ.get('ELROBOT_UI_PORT', '8090')}: another UI is running there. "
                                   "Close it; real mode does not enable the arm without its own STOP button")
            if MODE == "real":
                outside = bot.enable()          # torque on, holding the present pose
                log.info("real mode: torque ON, holding the present pose%s",
                         f" ({', '.join(outside)} outside the safe range: the first motion moves it in)"
                         if outside else "")
        except Exception as e:
            global real_error
            real_error = str(e)
            log.warning("%s mode: real arm not ready: %s%s", MODE, e,
                        " (motion tools will refuse)" if MODE == "real" else "")
        if MODE == "real" and ui != "web":
            log.warning("real mode WITHOUT the web UI: no STOP button (use Ctrl+C or the stop tool)")
        threading.Thread(target=twin_loop, args=(bot,), daemon=True, name="twin").start()
    threading.Thread(target=sim_loop, args=(ui == "viewer",), daemon=True).start()


if __name__ == "__main__":
    start_simulation()
    log.info("simulation running (%s mode), MCP server on stdio", MODE)
    try:
        server.run()
    finally:
        if bot is not None and bot.enabled:
            bot.stop("server exit")             # hold the pose; torque stays on
            log.info("real arm holds its pose (torque still on)")
