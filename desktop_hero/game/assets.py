"""
game/assets.py – all graphics of the game world.

For every sprite the code first looks for  assets/<name>.png .
  - Sprite sheet: all frames side by side in ONE row, same width each.
  - Transparent background (PNG with alpha).
  - Any pixel size (e.g. 32x32 or 64x64 per frame) – scaled up sharply (nearest neighbour).
If the file is missing, a built-in PLACEHOLDER is used.

-> To swap in real art later: just put the PNG into assets/, no code change.
   `python make_asset_templates.py` writes all placeholders + assets/README.md as a template.
"""
import os

import pygame

ASSET_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "assets")

# name -> frames, display height in the 1280x720 world, what it is, idea for the image AI
SPRITE_SPECS = {
    "wizard_idle": {"frames": 2, "h": 190, "desc": "Spieler-Zauberer, Ruhe-Animation (atmet/wippt)",
                    "prompt": "young wizard student in a long blue robe and pointy hat holding a wand, side view facing right, idle breathing animation, 2 frames"},
    "wizard_cast": {"frames": 2, "h": 190, "desc": "Zauberer wirft einen Zauber (bei jedem Squat-Treffer)",
                    "prompt": "same wizard casting a spell, wand thrust forward, robe flowing, 2 frames"},
    "wizard_hurt": {"frames": 1, "h": 190, "desc": "Zauberer wird getroffen",
                    "prompt": "same wizard recoiling from a hit, 1 frame"},
    "enemy_slime_idle": {"frames": 2, "h": 150, "desc": "Couch-Schleim, Ruhe (wabbelt)",
                         "prompt": "lazy green slime monster, side view facing left, idle wobble, 2 frames"},
    "enemy_slime_attack": {"frames": 2, "h": 150, "desc": "Couch-Schleim greift an",
                           "prompt": "same slime lunging forward to attack, 2 frames"},
    "enemy_bat_idle": {"frames": 2, "h": 130, "desc": "Fledermaus, Ruhe (flattert)",
                       "prompt": "mischievous purple bat monster, facing left, wing flap, 2 frames"},
    "enemy_bat_attack": {"frames": 2, "h": 130, "desc": "Fledermaus greift an",
                         "prompt": "same bat diving to bite, 2 frames"},
    "enemy_golem_idle": {"frames": 2, "h": 250, "desc": "Stein-Golem (Endgegner), Ruhe",
                         "prompt": "big stone golem boss with glowing cracks, facing left, idle, 2 frames"},
    "enemy_golem_attack": {"frames": 2, "h": 250, "desc": "Stein-Golem schlägt zu",
                           "prompt": "same golem smashing with its fist, 2 frames"},
    "icon_heart": {"frames": 3, "h": 26, "desc": "Leben: voll, halb, leer",
                   "prompt": "16x16 icons in a row: full red heart, half heart, empty heart outline"},
    "icon_water": {"frames": 3, "h": 26, "desc": "Wasser: voll, halb, leer",
                   "prompt": "16x16 icons in a row: full blue water drop, half drop, empty drop outline"},
    "icon_mana": {"frames": 3, "h": 26, "desc": "Mana: voll, halb, leer",
                  "prompt": "16x16 icons in a row: full glowing purple magic star, half star, empty star outline"},
    "spell_bolt": {"frames": 2, "h": 40, "desc": "OPTIONAL: normales Zaubergeschoss (sonst im Code gezeichnet)",
                   "prompt": "small glowing golden magic orb projectile with sparkles, 2 frames"},
    "spell_power": {"frames": 2, "h": 70, "desc": "OPTIONAL: Kraftzauber-Geschoss (sonst im Code gezeichnet)",
                    "prompt": "large swirling purple-gold magic orb projectile, 2 frames"},
    "background": {"frames": 1, "h": 720, "desc": "OPTIONAL: Hintergrund 1280x720 (sonst im Code gezeichnet)",
                   "prompt": "pixel art night scene, magic academy castle on a hill, starry sky, moon, stone courtyard floor at the bottom, 1280x720"},
}
OPTIONAL = {"spell_bolt", "spell_power", "background"}   # these have a code fallback

# ----------------------------------------------------------------------------- placeholders
WIZARD_PAL = {"H": (110, 60, 180), "S": (250, 220, 80), "F": (240, 200, 160), "E": (30, 30, 40),
              "R": (60, 80, 170), "D": (40, 50, 120), "W": (130, 85, 45), "T": (255, 245, 190),
              "B": (60, 45, 40), "K": (210, 170, 60)}
WIZARD_IDLE = [
    "......HH........",
    ".....HHHH.......",
    "....HHSHH.......",
    "...HHHHHHH......",
    "..HHHHHHHHHH....",
    "....FFFFF.......",
    "....FEFEF.......",
    "....FFFFF.......",
    "...RRRRRRR......",
    "..RRRRRRRRRWWT..",
    "..RRDRRRRRR.....",
    "..RRRRKRRRR.....",
    "..RRRRRRRRR.....",
    "..RRDRRRRDR.....",
    "..RRRRRRRRR.....",
    "...RRRRRRR......",
    "...BB...BB......",
]
WIZARD_CAST = [
    "......HH........",
    ".....HHHH.......",
    "....HHSHH.......",
    "...HHHHHHH......",
    "..HHHHHHHHHH..T.",
    "....FFFFF....W..",
    "....FEFEF...W...",
    "....FFFFF..R....",
    "...RRRRRRRR.....",
    "..RRRRRRRRR.....",
    "..RRDRRRRRR.....",
    "..RRRRKRRRR.....",
    "..RRRRRRRRR.....",
    "..RRDRRRRDR.....",
    "..RRRRRRRRR.....",
    "...RRRRRRR......",
    "...BB...BB......",
]

ENEMY_PAL = {
    "slime": {"G": (60, 200, 80), "D": (30, 120, 40), "W": (255, 255, 255), "K": (20, 20, 20)},
    "bat": {"P": (120, 60, 140), "D": (70, 30, 80), "R": (230, 40, 40), "K": (20, 20, 20)},
    "golem": {"S": (150, 150, 150), "D": (90, 90, 90), "Y": (240, 220, 40), "K": (20, 20, 20)},
}
ENEMY_BMP = {
    "slime": ["....GGGG....", "..GGGGGGGG..", ".GGGGGGGGGG.", ".GKWGGGGKWG.", "GGKWGGGGKWGG",
              "GGGGGGGGGGGG", "GGGGDDDDGGGG", "GDGGGGGGGGDG", ".DDDDDDDDDD."],
    "bat": ["P.....PP.....P", "PP...PPPP...PP", "PPP.PPPPPP.PPP", "PPPPPRPPRPPPPP",
            "PPPPPPPPPPPPPP", ".PPP.PKKP.PPP.", "..P...PP...P..", "......DD......"],
    "golem": ["...SSSSSS...", "..SSSSSSSS..", "..SYYSSYYS..", "..SSSSSSSS..", "SSSDDDDDDSSS",
              "SSSSSSSSSSSS", "SS.SSSSSS.SS", "SS.SSSSSS.SS", "...SS..SS...", "..DDD..DDD.."],
}

ICON_BMP = {
    "heart": ([".XX.XX.", "XXXXXXX", "XXXXXXX", "XXXXXXX", ".XXXXX.", "..XXX..", "...X..."], (220, 40, 50)),
    "water": (["...X...", "..XXX..", ".XXXXX.", "XXXXXXX", "XXXXXXX", ".XXXXX.", "..XXX.."], (60, 150, 240)),
    "mana": (["...X...", "...X...", "XXXXXXX", ".XXXXX.", "..XXX..", ".XX.XX.", "XX...XX"], (180, 90, 240)),
}
EMPTY_GREY = (70, 70, 80)


def _bitmap(rows, palette, flip=False):
    h, w = len(rows), len(rows[0])
    surf = pygame.Surface((w, h), pygame.SRCALPHA)
    for y, row in enumerate(rows):
        for x, ch in enumerate(row):
            if ch in palette:
                surf.set_at((w - 1 - x if flip else x, y), palette[ch])
    return surf


def _bob(surf, dy=1):
    """Second idle frame: shifted by one pixel (breathing/bobbing)."""
    w, h = surf.get_size()
    out = pygame.Surface((w, h + dy), pygame.SRCALPHA)
    out.blit(surf, (0, dy))
    return out


def _pad(surf, dy=1):
    w, h = surf.get_size()
    out = pygame.Surface((w, h + dy), pygame.SRCALPHA)
    out.blit(surf, (0, 0))
    return out


def _placeholder(name):
    if name == "wizard_idle":
        a = _bitmap(WIZARD_IDLE, WIZARD_PAL)
        return [_pad(a), _bob(a)]
    if name == "wizard_cast":
        a = _bitmap(WIZARD_CAST, WIZARD_PAL)
        b = a.copy()
        b.set_at((14, 4), (255, 255, 255))   # sparkle at the wand tip
        return [_pad(a), _pad(b)]
    if name == "wizard_hurt":
        a = _bitmap(WIZARD_IDLE, {k: tuple(min(255, c + 60) if i == 0 else c for i, c in enumerate(v))
                                  for k, v in WIZARD_PAL.items()})
        return [_pad(a)]
    if name.startswith("enemy_"):
        kind, kind_anim = name.split("_")[1], name.split("_")[2]
        a = _bitmap(ENEMY_BMP[kind], ENEMY_PAL[kind])
        if kind_anim == "idle":
            return [_pad(a), _bob(a)]
        lunge = pygame.Surface((a.get_width() + 2, a.get_height() + 1), pygame.SRCALPHA)
        lunge.blit(a, (0, 1))
        back = pygame.Surface((a.get_width() + 2, a.get_height() + 1), pygame.SRCALPHA)
        back.blit(a, (2, 0))
        return [back, lunge]
    if name.startswith("icon_"):
        rows, color = ICON_BMP[name[5:]]
        full = _bitmap(rows, {"X": color})
        empty = _bitmap(rows, {"X": EMPTY_GREY})
        half = empty.copy()
        half_w = len(rows[0]) // 2 + 1
        half.blit(full, (0, 0), pygame.Rect(0, 0, half_w, len(rows)))
        return [full, half, empty]
    return None


# ----------------------------------------------------------------------------- loading
def _scale_to_height(surf, h, smooth=False):
    w = max(1, round(surf.get_width() * h / surf.get_height()))
    if smooth:                                     # realistic art (fishing theme)
        return pygame.transform.smoothscale(surf, (w, h))
    return pygame.transform.scale(surf, (w, h))   # nearest neighbour -> sharp pixels


def _load_sheet(path, frames):
    sheet = pygame.image.load(path).convert_alpha()
    fw = sheet.get_width() // frames
    return [sheet.subsurface(pygame.Rect(i * fw, 0, fw, sheet.get_height())).copy() for i in range(frames)]


class Assets:
    """
    specs       : name -> {"frames", "h", ...}
    placeholder : function name -> list of small Surfaces (or None -> the theme draws it in code)
    subdirs     : where to look for PNGs, in order, e.g. ("wizard", "") = assets/wizard/ then assets/
    """

    def __init__(self, specs=None, placeholder=None, subdirs=("wizard", "")):
        specs = SPRITE_SPECS if specs is None else specs
        placeholder = _placeholder if placeholder is None else placeholder
        self.frames = {}
        self.source = {}          # name -> "png" / "placeholder" / "code"
        for name, spec in specs.items():
            path = None
            for sub in subdirs:
                cand = os.path.join(ASSET_DIR, sub, f"{name}.png")
                if os.path.exists(cand):
                    path = cand
                    break
            if path:
                raw = _load_sheet(path, spec["frames"])
                self.source[name] = "png"
            else:
                raw = placeholder(name)
                self.source[name] = "placeholder" if raw else "code"
            if raw:
                if spec.get("full"):
                    self.frames[name] = [pygame.transform.smoothscale(f, (1280, 720)) for f in raw]
                elif name == "background":
                    self.frames[name] = [pygame.transform.scale(raw[0], (1280, 720))]
                else:
                    self.frames[name] = [_scale_to_height(f, spec["h"], spec.get("smooth", False)) for f in raw]

    def get(self, name, t=0.0, fps=3.0):
        """Animated frame at time t (seconds). None if the sprite does not exist (-> code fallback)."""
        fr = self.frames.get(name)
        if not fr:
            return None
        return fr[int(t * fps) % len(fr)]

    def frame(self, name, i):
        fr = self.frames.get(name)
        return fr[i] if fr else None

    def summary(self):
        pngs = [n for n, s in self.source.items() if s == "png"]
        return f"{len(pngs)} eigene PNGs, Rest Platzhalter" if pngs else "nur Platzhalter-Grafiken"


def raw_placeholder_frames(name):
    """For make_asset_templates.py: unscaled placeholder frames."""
    return _placeholder(name)
