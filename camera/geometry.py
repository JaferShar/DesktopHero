"""geometry.py – kleine Winkel-Helfer für die Haltungs- und Squat-Auswertung."""
import math


def angle_to_vertical(p_from, p_to):
    """Winkel (Grad, 0..180) der Strecke p_from -> p_to zur Senkrechten nach OBEN.

    0  = p_to liegt genau über p_from (z. B. Ohr senkrecht über der Schulter)
    90 = waagerecht. Die Richtung (vorne/hinten) spielt keine Rolle.
    Punkte sind (x, y, ...) in Pixeln; y wächst im Bild nach unten.
    """
    dx = p_to[0] - p_from[0]
    dy = p_from[1] - p_to[1]          # nach oben positiv
    return math.degrees(math.atan2(abs(dx), dy))


def joint_angle(a, b, c):
    """Innenwinkel (Grad, 0..180) am Punkt b zwischen b->a und b->c, z. B. Hüfte-Knie-Knöchel."""
    v1 = (a[0] - b[0], a[1] - b[1])
    v2 = (c[0] - b[0], c[1] - b[1])
    n1 = math.hypot(*v1)
    n2 = math.hypot(*v2)
    if n1 == 0 or n2 == 0:
        return 0.0
    cos = (v1[0] * v2[0] + v1[1] * v2[1]) / (n1 * n2)
    return math.degrees(math.acos(max(-1.0, min(1.0, cos))))
