"""
hud.py – draws the three gauges as pixel icons (own design, no game assets).

  Life    = red hearts
  Food    = blue water drops
  Stamina = yellow lightning bolts

draw_hud(frame, gauges) draws in the bottom-left corner.
"""
import cv2

from gauges import MAX_POINTS

ICONS = {
    "heart": [
        ".XX.XX.",
        "XXXXXXX",
        "XXXXXXX",
        "XXXXXXX",
        ".XXXXX.",
        "..XXX..",
        "...X...",
    ],
    "drop": [
        "...X...",
        "..XXX..",
        ".XXXXX.",
        "XXXXXXX",
        "XXXXXXX",
        ".XXXXX.",
        "..XXX..",
    ],
    "bolt": [
        "....XX.",
        "...XX..",
        "..XXXX.",
        "...XX..",
        "..XX...",
        ".XX....",
        "XX.....",
    ],
}

# BGR colors
COLORS = {"heart": (40, 40, 220), "drop": (230, 160, 40), "bolt": (40, 210, 240)}
EMPTY = (60, 60, 60)
OUTLINE = (20, 20, 20)

PX = 3            # size of one "pixel"
GAP = 4           # space between icons
ICON_W = 7 * PX


def _draw_icon(frame, x, y, icon, fill):
    """fill: 0 = empty, 1 = half, 2 = full."""
    rows = ICONS[icon]
    color = COLORS[icon]
    half_col = len(rows[0]) // 2 + 1
    for r, row in enumerate(rows):
        for c, ch in enumerate(row):
            if ch != "X":
                continue
            filled = fill == 2 or (fill == 1 and c < half_col)
            x0, y0 = x + c * PX, y + r * PX
            cv2.rectangle(frame, (x0, y0), (x0 + PX - 1, y0 + PX - 1),
                          color if filled else EMPTY, -1)


def _draw_bar(frame, x, y, icon, value):
    points = int(round(value))
    for i in range(MAX_POINTS // 2):
        fill = max(0, min(2, points - 2 * i))
        _draw_icon(frame, x + i * (ICON_W + GAP), y, icon, fill)


def draw_hud(frame, gauges, margin=12):
    h = frame.shape[0]
    bar_h = 7 * PX
    rows = [("heart", gauges.life.value),
            ("drop", gauges.food.value),
            ("bolt", gauges.stamina.value)]
    width = (MAX_POINTS // 2) * (ICON_W + GAP)
    top = h - margin - len(rows) * (bar_h + 8)
    # dark background so it is readable on any image
    overlay = frame.copy()
    cv2.rectangle(overlay, (margin - 6, top - 6), (margin + width + 2, h - margin + 2), OUTLINE, -1)
    cv2.addWeighted(overlay, 0.55, frame, 0.45, 0, frame)
    for i, (icon, value) in enumerate(rows):
        _draw_bar(frame, margin, top + i * (bar_h + 8), icon, value)


def _score_color(score):
    """0 -> red, 0.5 -> yellow, 1 -> green (BGR)."""
    if score < 0.5:
        t = score / 0.5
        return (40, int(40 + 180 * t), 220)          # red -> yellow
    t = (score - 0.5) / 0.5
    return (40, 220, int(220 - 180 * t))              # yellow -> green


def draw_posture_bar(frame, score, margin=12, segments=10):
    """
    Posture as a gradient bar directly above the HUD: 10 pixel blocks,
    as many filled as the score says, colored from red (0) to green (1).
    score=None -> grey bar "?" (no person visible).
    """
    h = frame.shape[0]
    bar_h = 7 * PX
    hud_top = h - margin - 3 * (bar_h + 8)
    y = hud_top - 26
    seg_w = ICON_W + GAP
    width = segments * seg_w
    overlay = frame.copy()
    cv2.rectangle(overlay, (margin - 6, y - 6), (margin + width + 2, y + 16), OUTLINE, -1)
    cv2.addWeighted(overlay, 0.55, frame, 0.45, 0, frame)
    filled = 0 if score is None else int(round(score * segments))
    color = (120, 120, 120) if score is None else _score_color(score)
    for i in range(segments):
        x0 = margin + i * seg_w
        cv2.rectangle(frame, (x0, y), (x0 + ICON_W - 1, y + 10), color if i < filled else EMPTY, -1)
    label = "?" if score is None else f"{int(round(score * 100))}%"
    cv2.putText(frame, label, (margin + width + 8, y + 10), cv2.FONT_HERSHEY_SIMPLEX, 0.45, (255, 255, 255), 1, cv2.LINE_AA)
