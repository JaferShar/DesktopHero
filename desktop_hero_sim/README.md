# Desktop Hero – ElRobot simulation + MCP control

Claude picks and places objects with a simulated NormaCore ElRobot in MuJoCo,
through an MCP server. Built so the same tools can drive the real arm later
(real → sim → real).

```
agent.py  (Claude, tool use)
   │  MCP over stdio
robot_mcp_server.py  ── IK + motion + grasp check ──>  MuJoCo (elrobot_scene.xml)
```

## Files

| File | What it is |
|---|---|
| `elrobot_follower.urdf` | NormaCore ElRobot model, with a `<mujoco>` block that fixes zero-mass parts |
| `assets/` | the robot's STL meshes (from the norma-core repo) |
| `build_scene.py` | builds `elrobot_scene.xml`: motors, finger pads, TCP point, desk, cube, pens, cup |
| `robot_mcp_server.py` | MCP server: runs the simulation + viewer and exposes robot tools |
| `agent.py` | Claude agent that uses the MCP tools to do a task |
| `web_ui.py` | browser UI: 3D sim view + arm camera + top camera + joint bars (http://localhost:8090) |
| `station_cams.py` | reads the two USB cameras from NormaCore Station (read only) |
| `robot_bridge.py` | real arm via Station: servo ticks <-> sim radians (`RealElRobot`); read only for now |
| `calibrate.py` | records `calibration.json` (offset, sign, scale per joint) with a live sim view on :8092 |
| `calibrate_desk.py` | measures the real desk height under the gripper (paper test at 3 spots) -> `desk_z` in `calibration.json` |
| `wristcam.py` | wrist camera: finds coloured objects on the white desk, pixel -> desk x, y |
| `calibrate_wristcam.py` | learns the wrist camera mapping (object centred between the jaws, 3 views) -> `wristcam.json` |
| `requirements.txt` | Python packages |

## Setup (once)

```bash
conda activate desktopHero          # or your venv – use only one environment
python -m pip install -r requirements.txt
python build_scene.py               # creates elrobot_scene.xml
```

`build_scene.py` must run again whenever you change it (object positions, gains, ...).

## Run

Look at the scene only:
```bash
python -m mujoco.viewer --mjcf=elrobot_scene.xml
```

Twin mode (the sim follows the real arm, nothing is sent to it):
```bash
ELROBOT_MODE=twin python web_ui.py  # open http://localhost:8090
```

Real mode (Claude drives the REAL arm; every motion is checked in the sim first):
```bash
python calibrate.py                 # once (see robot_bridge.py)
python real_test.py                 # supervised first motion test
python calibrate_desk.py            # real desk height (until then the gripper stays >= 4 cm up)
python calibrate_wristcam.py        # wrist camera -> desk mapping (for scan_desk / pick_object)
ELROBOT_MODE=real python agent.py "..."
```
Safety in real mode: targets clamped to the URDF limits and Station's end stops, joint speed
limited in the bridge (0.5 rad/s), gentle gripper (servo torque limit + stall detection),
the motion stops and holds if readings are missing/jump, a servo reports an error or a joint
lags its command (blocked). Emergency stop: the red **STOP** button (or Space) in the web UI,
the `stop` tool, or Ctrl+C. After a stop only a human can resume (button in the web UI).
real -> sim -> real: the arm's joints are mirrored into the sim all the time; `scan_desk` puts the
sim objects where the wrist camera sees the real ones, and `pick_object` looks again right above
the object before it grasps. Arm postures: crouched (J2 forward, J3 folded down) within a joint
load preference of 80 % (ELROBOT_LOAD_BUDGET): IK picks low-load postures, nothing is refused for load.
Only one process may control the arm; real mode needs its own web UI (STOP button).
Torque off after a run: `python robot_bridge.py --release` (hand on the arm).

Web UI without Claude (sim + cameras; `--demo` keeps picking/placing the cube):
```bash
python web_ui.py --demo             # open http://localhost:8090
```
The MCP server starts the same UI by default. Camera images come from Station
(`bash scripts/run.sh` in robot-pizza-cup/elrobot); without Station the panels say "Station offline".
If the arm and top camera are the wrong way round, click **⇅ Swap** (saved in `cams.json`).

Let Claude do a task:
```bash
export ANTHROPIC_API_KEY=sk-ant-...
python agent.py "pick up the cube and put it next to the blue pen"
```

Model: Claude Haiku 5.5 by default (fast). For harder recovery cases:
```bash
ELROBOT_MODEL=claude-sonnet-5-5 python agent.py "..."
```

Use the tools from Claude Code instead of agent.py:
```bash
claude mcp add elrobot -- python /full/path/to/robot_mcp_server.py
```

## Robot tools (MCP)

| Tool | Does |
|---|---|
| `get_scene_state` | gripper and object positions (metres), gripper opening, what is held |
| `pick_object(name)` | open, approach from above, descend, grasp, lift – one call |
| `place_at(x, y)` | carry, lower, release, move up – one call |
| `move_gripper_to(x, y, z, yaw_deg)` | gripper pointing down, IK done by the server |
| `open_gripper` / `close_gripper` | close reports `holding` only if both finger pads touch the object |
| `go_home` | safe pose above the desk |
| `scan_desk` | real mode: the wrist camera looks at the desk and moves the simulated objects to the real ones |
| `stop` | emergency stop (real arm holds; a human resumes in the web UI) |

Coordinates: robot base at the origin, +z up, the arm faces +y.
Reachable with the gripper pointing down: x −0.25…0.25, y 0.08…0.30, z 0…0.12 m.

## Options (environment variables)

| Variable | Default | Meaning |
|---|---|---|
| `ELROBOT_MODEL` | `claude-haiku-5-5` | model used by agent.py |
| `ELROBOT_MODE` | `sim` | `sim` = simulation only; `twin` = the sim mirrors the real arm (read only, motion tools disabled); `real` = every motion is checked in the sim, then the same trajectory runs on the real arm. twin/real need Station + `calibration.json` |
| `ELROBOT_MAX_SPEED` | `0.5` | real arm joint speed limit, rad/s (gripper: `ELROBOT_GRIPPER_SPEED`, 1.0) |
| `ELROBOT_GRIPPER_TORQUE` | `250` | real gripper torque limit, 0..1000 (= 0..100 %): gentle squeeze |
| `ELROBOT_UI` | `web` | `web` = browser UI, `viewer` = MuJoCo window, `none` = headless (`ELROBOT_NO_VIEWER=1` = none) |
| `ELROBOT_UI_PORT` | `8090` | port of the web UI |
| `ELROBOT_CAMS` | `1` | `0` = do not read cameras from Station |
| `STATION_HOST` | `localhost` | NormaCore Station host |
| `ELROBOT_GRASP_ASSIST` | `0` | `1` = attach grasped objects to the gripper (demo fallback, not physical) |
| `ELROBOT_SCENE` | `elrobot_scene.xml` | other scene file |

## Notes

- Grasping is pure contact physics by default, so the sim predicts the real gripper.
  The jaws collide through thin box pads on the real finger surfaces (the mesh hulls would wedge objects).
- Never `print()` in `robot_mcp_server.py` – stdout is the MCP channel. Log to stderr.
- Next step for real → sim → real: replace the two outputs of the server
  (arm joint targets, gripper target) with commands to the real ElRobot, and feed
  its measured joint angles back into the simulation.
