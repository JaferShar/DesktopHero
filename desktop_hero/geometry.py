"""
geometry.py – Winkel-Helfer (Bildkoordinaten: x nach rechts, y nach UNTEN).
"""
import math


def angle_to_vertical(p_low, p_high):
    """
    Winkel (Grad) zwischen der Senkrechten nach oben und der Linie p_low -> p_high.
    0° = p_high steht genau senkrecht über p_low (z. B. Ohr genau über der Schulter).
    """
    dx = p_high[0] - p_low[0]
    dy = p_low[1] - p_high[1]          # nach oben positiv
    return abs(math.degrees(math.atan2(dx, dy)))


def joint_angle(a, b, c):
    """
    Winkel (Grad) am Punkt b zwischen den Linien b->a und b->c.
    Beispiel Squat: joint_angle(hüfte, knie, knöchel) -> ~170° stehend, <90° tief.
    """
    v1 = (a[0] - b[0], a[1] - b[1])
    v2 = (c[0] - b[0], c[1] - b[1])
    n1 = math.hypot(*v1)
    n2 = math.hypot(*v2)
    if n1 == 0 or n2 == 0:
        return 0.0
    cos = (v1[0] * v2[0] + v1[1] * v2[1]) / (n1 * n2)
    return math.degrees(math.acos(max(-1.0, min(1.0, cos))))
