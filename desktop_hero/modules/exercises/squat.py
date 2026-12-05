"""
modules/exercises/squat.py – squats via the knee angle (hip – knee – ankle).

Standing ~170°, deep squat < 100°.
Uses the SMALLER knee angle of the visible legs: when one leg is hidden,
MediaPipe often guesses it as straight, and that guessed leg must not
stop the rep from counting.
"""
from geometry import joint_angle
from modules.exercises.base import Exercise
from pose import ANKLE_L, ANKLE_R, HIP_L, HIP_R, KNEE_L, KNEE_R

LEGS = [(HIP_L, KNEE_L, ANKLE_L), (HIP_R, KNEE_R, ANKLE_R)]


class Squat(Exercise):
    name = "squat"
    down_below = 100.0   # a bit generous for the demo
    up_above = 160.0

    def measure(self, kps):
        angles = []
        for leg in LEGS:
            if min(kps[i][2] for i in leg) < self.min_vis:
                continue
            hip, knee, ankle = (kps[i] for i in leg)
            angles.append(joint_angle(hip, knee, ankle))
        return min(angles) if angles else None
