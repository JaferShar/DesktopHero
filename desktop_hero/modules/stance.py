"""
modules/stance.py – is the person standing?

Standing = at least one leg fully visible (hip, knee, ankle) AND knee nearly straight.
While seated at the desk the legs are hidden or bent -> not standing.
"""
from geometry import joint_angle
from pose import ANKLE_L, ANKLE_R, HIP_L, HIP_R, KNEE_L, KNEE_R

LEGS = [(HIP_L, KNEE_L, ANKLE_L), (HIP_R, KNEE_R, ANKLE_R)]
STANDING_KNEE_MIN = 150.0


def is_standing(kps, min_vis=0.5):
    if kps is None:
        return False
    for leg in LEGS:
        if min(kps[i][2] for i in leg) < min_vis:
            continue
        hip, knee, ankle = (kps[i] for i in leg)
        if hip[1] < knee[1] < ankle[1] and joint_angle(hip, knee, ankle) > STANDING_KNEE_MIN:
            return True
    return False
