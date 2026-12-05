"""
sprites.py – pixel-art enemies (own designs) and a drawing function.

Every sprite is a list of strings. Each letter is a color from the palette, '.' = transparent.
A new enemy = a new bitmap + palette, no new code.
"""
import cv2

SPRITES = {
    "slime": {
        "palette": {"G": (80, 200, 60), "D": (40, 120, 30), "W": (255, 255, 255), "K": (20, 20, 20)},
        "pixels": [
            "....GGGG....",
            "..GGGGGGGG..",
            ".GGGGGGGGGG.",
            ".GWKGGGGWKG.",
            "GGWKGGGGWKGG",
            "GGGGGGGGGGGG",
            "GGGGDDDDGGGG",
            "GDGGGGGGGGDG",
            ".DDDDDDDDDD.",
        ],
    },
    "bat": {
        "palette": {"P": (140, 60, 120), "D": (80, 30, 70), "R": (40, 40, 230), "K": (20, 20, 20)},
        "pixels": [
            "P.....PP.....P",
            "PP...PPPP...PP",
            "PPP.PPPPPP.PPP",
            "PPPPPRPPRPPPPP",
            "PPPPPPPPPPPPPP",
            ".PPP.PKKP.PPP.",
            "..P...PP...P..",
            "......DD......",
        ],
    },
    "golem": {
        "palette": {"S": (150, 150, 150), "D": (90, 90, 90), "Y": (40, 220, 240), "K": (20, 20, 20)},
        "pixels": [
            "...SSSSSS...",
            "..SSSSSSSS..",
            "..SYYSSYYS..",
            "..SSSSSSSS..",
            "SSSDDDDDDSSS",
            "SSSSSSSSSSSS",
            "SS.SSSSSS.SS",
            "SS.SSSSSS.SS",
            "...SS..SS...",
            "..DDD..DDD..",
        ],
    },
}


def sprite_size(name, scale):
    px = SPRITES[name]["pixels"]
    return len(px[0]) * scale, len(px) * scale


def draw_sprite(frame, x, y, name, scale=6, flash=False):
    """Draws the sprite with its top-left corner at (x, y). flash=True -> all white (hit effect)."""
    spr = SPRITES[name]
    h, w = frame.shape[:2]
    for r, row in enumerate(spr["pixels"]):
        for c, ch in enumerate(row):
            if ch == ".":
                continue
            color = (255, 255, 255) if flash else spr["palette"][ch]
            x0, y0 = x + c * scale, y + r * scale
            if 0 <= x0 < w and 0 <= y0 < h:
                cv2.rectangle(frame, (x0, y0), (x0 + scale - 1, y0 + scale - 1), color, -1)
