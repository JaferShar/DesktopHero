"""
Builds a stable MuJoCo scene for the NormaCore ElRobot from elrobot_follower.urdf.

Run it in the folder that has elrobot_follower.urdf and assets/:
    python build_scene.py
    python -m mujoco.viewer --mjcf=elrobot_scene.xml

What it fixes compared to the raw URDF:
  - adds position motors for the 8 servos (rev_motor_01 .. rev_motor_08)
  - stops the robot's own parts from colliding with each other (the main cause of the jitter)
  - adds joint damping/armature, a stable integrator, floor, light, table and a few objects
"""
import mujoco

URDF = "elrobot_follower.urdf"
OUT = "elrobot_scene.xml"

ARM_JOINTS = [f"rev_motor_0{i}" for i in range(1, 8)]  # 7 arm joints
GRIPPER_JOINT = "rev_motor_08"                          # gripper gear
JAW_JOINTS = ["rev_motor_08_1", "rev_motor_08_2"]  # coupled to the gear via the URDF <mimic>

# Collision bits: robot geoms never touch each other, but do touch floor/table/objects
ROBOT = dict(contype=2, conaffinity=1)
WORLD = dict(contype=1, conaffinity=3)

spec = mujoco.MjSpec.from_file(URDF)
spec.modelname = "elrobot_scene"

# --- physics options --------------------------------------------------------
spec.option.timestep = 0.002
spec.option.integrator = mujoco.mjtIntegrator.mjINT_IMPLICITFAST
spec.option.cone = mujoco.mjtCone.mjCONE_ELLIPTIC   # better friction for grasping
spec.option.impratio = 10
spec.option.noslip_iterations = 5           # stops grasped objects from sliding

# --- robot geoms: no self-collision, colours --------------------------------
for g in spec.geoms:
    if g.contype == 0 and g.conaffinity == 0:   # visual-only geom from <visual>
        pass
    else:                                       # collision geom from <collision>
        g.contype, g.conaffinity = ROBOT["contype"], ROBOT["conaffinity"]
        g.group = 3                             # hide collision copies by default
    if "ST3215" in (g.meshname or ""):
        g.rgba = [0.1, 0.1, 0.1, 1]
    else:
        g.rgba = [0.75, 0.75, 0.78, 1]

# --- gripper finger pads ----------------------------------------------------
# MuJoCo collides with the convex hull of a mesh; for the L-shaped jaws the hull is a
# thick block that wedges objects. Replace the jaw collision with thin boxes on the
# real finger pads (measured from the meshes, in the gripper-base frame, jaws open).
PADS = {  # jaw body: (pad centre, half size)
    "Gripper_Jaw_01_v1_1": ([0.0290, 0.092, -0.001], [0.0024, 0.0114, 0.0165]),
    "Gripper_Jaw_02_v1_1": ([-0.0258, 0.092, 0.000], [0.0023, 0.0119, 0.0170]),
}
for jaw, (centre, half) in PADS.items():
    body = spec.body(jaw)
    for g in body.geoms:                          # jaw mesh: visual only from now on
        if g.contype:
            g.contype, g.conaffinity = 0, 0
    body.add_geom(name=jaw.replace("Gripper_", "").replace("_v1_1", "").lower() + "_pad",
                  type=mujoco.mjtGeom.mjGEOM_BOX, size=half,
                  pos=[c - o for c, o in zip(centre, body.pos)],   # jaw frame = gripper frame + offset
                  contype=ROBOT["contype"], conaffinity=ROBOT["conaffinity"],
                  friction=[1.5, 0.02, 0.002], condim=4, group=3, rgba=[1, 0.3, 0.3, 0.5])

# --- TCP site: point between the gripper jaws (used for IK / MCP tools) ----
# all URDF link frames are world-aligned at zero pose: local +y = finger direction,
# local x = jaw closing direction
# measured from the real jaw meshes: fingers span y = 0.08..0.104, pad centre at y = 0.09
spec.body("Gripper_Base_v1_1").add_site(name="tcp", pos=[0.0015, 0.09, 0.0],
                                         size=[0.006, 0, 0], rgba=[1, 0, 1, 0.6])

# --- joints: damping + armature (servo gearbox) -----------------------------
for j in spec.joints:
    j.damping = [0.3, 0, 0]
    j.armature = 0.01
spec.joint(GRIPPER_JOINT).damping = [0.02, 0, 0]   # else the weak gripper closes slowly
for name in JAW_JOINTS:
    spec.joint(name).damping = [1.0, 0, 0]
    spec.joint(name).armature = 0.001

# --- actuators: position servos ---------------------------------------------
for name in ARM_JOINTS + [GRIPPER_JOINT]:
    j = spec.joint(name)
    a = spec.add_actuator()
    a.name = name.replace("rev_motor_", "servo_")
    a.target = name
    a.trntype = mujoco.mjtTrn.mjTRN_JOINT
    a.ctrllimited = 1
    a.ctrlrange = list(j.range)
    a.forcelimited = 1
    if name == GRIPPER_JOINT:
        # the gear drives the jaws with a 1:0.0115 ratio, so the full 2.94 Nm would
        # squeeze with ~250 N and shoot the cube out. 0.25 Nm is about 20 N per jaw.
        # (collision uses the meshes' convex hulls, so the jaws stop a bit later than the real ones)
        a.set_to_position(kp=3.0, kv=0.05)
        a.forcerange = [-0.8, 0.25]             # open strongly, squeeze gently
    else:
        a.set_to_position(kp=40.0, kv=0.8)
        a.forcerange = [-2.94, 2.94]            # ST3215 effort from the URDF

# --- world: floor, light, table, objects ------------------------------------
wb = spec.worldbody
spec.visual.headlight.ambient = [0.4, 0.4, 0.4]

tex = spec.add_texture(name="grid", type=mujoco.mjtTexture.mjTEXTURE_2D,
                       builtin=mujoco.mjtBuiltin.mjBUILTIN_CHECKER,
                       rgb1=[0.2, 0.3, 0.4], rgb2=[0.1, 0.2, 0.3],
                       width=300, height=300)
mat = spec.add_material(name="grid", texrepeat=[8, 8])
mat.textures[mujoco.mjtTextureRole.mjTEXROLE_RGB] = "grid"

# the floor is the desk surface; the robot base sits on it at z = 0
wb.add_geom(name="desk", type=mujoco.mjtGeom.mjGEOM_PLANE,
            size=[1, 1, 0.05], pos=[0, 0, 0], material="grid", **WORLD)
wb.add_light(pos=[0, -0.2, 1.2], dir=[0, 0, -1])

# objects sit in front of the arm (it points along +y in its zero pose, and the
# base joint only turns +-89 deg); move them by changing the pos values below

def free_object(name, pos, **geom):
    b = wb.add_body(name=name, pos=pos)
    b.add_freejoint()
    b.add_geom(name=name + "_geom", **geom, **WORLD)

# pens start lying on the desk (z = radius) and have rolling friction (condim 6): without it a
# sim capsule keeps rolling forever after the slightest touch (real pens are hexagonal / stop quickly)
PEN = dict(type=mujoco.mjtGeom.mjGEOM_CAPSULE, size=[0.006, 0.06, 0], mass=0.01,
           condim=6, friction=[1.0, 0.005, 0.002])
free_object("pen_red", [0.13, 0.20, 0.006], quat=[0.7071, 0, 0.7071, 0], rgba=[0.8, 0.1, 0.1, 1], **PEN)
free_object("pen_blue", [-0.14, 0.18, 0.006], quat=[0.7071, 0.7071, 0, 0], rgba=[0.1, 0.2, 0.8, 1], **PEN)
# parked off the desk (x, y = 0.6) until the wrist camera sees a black pen on the real desk
free_object("pen_black", [0.6, 0.6, 0.006], quat=[0.7071, 0, 0.7071, 0], rgba=[0.08, 0.08, 0.08, 1], **PEN)
free_object("paper", [-0.06, 0.30, 0.002], type=mujoco.mjtGeom.mjGEOM_BOX,
            size=[0.05, 0.07, 0.001], mass=0.005, rgba=[0.95, 0.95, 0.95, 1])
# close to the base: stretched out low, J2 exceeds the servos' overload protection (25 % for 2 s)
# the real object is a round snack ball, ~2 cm. Modelled as a 2 cm box: same width and height
# for grasp planning, but it neither squeezes out of the jaws nor rolls away like a sim sphere.
free_object("snack", [0.02, 0.17, 0.0101], type=mujoco.mjtGeom.mjGEOM_BOX,
            size=[0.010, 0.010, 0.010], mass=0.006, rgba=[0.55, 0.33, 0.15, 1],
            friction=[1.5, 0.01, 0.001], condim=4)

# pen cup (static) as 4 thin walls + bottom
WITH_CUP = False          # there is no pen cup on the real desk
if WITH_CUP:
    cup = wb.add_body(name="pen_cup", pos=[0.17, 0.08, 0])
    for i, (dx, dy, sx, sy) in enumerate([(0.03, 0, 0.003, 0.03), (-0.03, 0, 0.003, 0.03),
                                          (0, 0.03, 0.03, 0.003), (0, -0.03, 0.03, 0.003)]):
        cup.add_geom(name=f"cup_wall{i}", type=mujoco.mjtGeom.mjGEOM_BOX, size=[sx, sy, 0.045],
                     pos=[dx, dy, 0.045], rgba=[0.2, 0.6, 0.3, 1], **WORLD)
    cup.add_geom(name="cup_bottom", type=mujoco.mjtGeom.mjGEOM_BOX, size=[0.03, 0.03, 0.003],
                 pos=[0, 0, 0.003], rgba=[0.2, 0.6, 0.3, 1], **WORLD)

# --- compile, check, save ---------------------------------------------------
model = spec.compile()
data = mujoco.MjData(model)
mujoco.mj_forward(model, data)
for _ in range(1000):                      # 2 s settle test
    mujoco.mj_step(model, data)
arm_q = [data.joint(n).qpos[0] for n in ARM_JOINTS]
print("joints:", [model.joint(i).name for i in range(model.njnt)])
print("actuators:", [model.actuator(i).name for i in range(model.nu)])
print("after 2 s, arm joint angles (should be near 0):", [round(float(q), 3) for q in arm_q])
print("max joint speed (should be small):", round(float(abs(data.qvel).max()), 4))

with open(OUT, "w") as f:
    f.write(spec.to_xml())
print(f"saved {OUT}  ->  python -m mujoco.viewer --mjcf={OUT}")
