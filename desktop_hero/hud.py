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
