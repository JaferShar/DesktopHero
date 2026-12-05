"""
game/themes/cute.py – Cute: pastel candy world, a kitten with a heart wand
cheers up grumpy creatures (pouty cloud, grumpy donut, grumble bear) with heart beams.
Sprites: assets/cute/<name>.png (same names as below), otherwise built-in placeholders.
"""
import math
import random

import pygame

from game.assets import Assets, _bitmap, _bob, _pad
from game.effects import PINK, Dissolve, FloatingText, Particle, ScreenFlash, SpellBolt, burst
from game.themes.base import GROUND_Y, Theme
from modules.encounters import POWER_COST

W, H = 1280, 720
RAINBOW = [(255, 120, 150), (255, 190, 120), (255, 240, 140), (160, 230, 170), (140, 200, 255), (190, 160, 255)]

HERO_PAL = {"P": (255, 200, 220), "D": (235, 150, 180), "W": (255, 255, 255), "E": (70, 45, 80),
            "N": (255, 110, 150), "R": (200, 160, 255), "S": (255, 225, 130), "H": (255, 90, 150)}
HERO_IDLE = [
    "..P......P......",
    ".PPP....PPP.....",
    ".PDPPPPPPDP.....",
    "PPPPPPPPPPPP....",
    "PPWEPPPPWEPP....",
    "PPEEPPPPEEPP....",
    "PPPPPNNPPPPP....",
    ".PPPPPPPPPP.....",
    "..RRRRRRRR..HH..",
    ".RRRRRRRRRRSHH..",
    ".RRRRRRRRRR.S...",
    "..RRRRRRRR......",
    "..PP....PP......",
]
HERO_CAST = [
    "..P......P......",
    ".PPP....PPP.....",
    ".PDPPPPPPDP...HH",
    "PPPPPPPPPPPP.SHH",
    "PPWEPPPPWEPPS...",
    "PPEEPPPPEEPS....",
    "PPPPPNNPPPS.....",
    ".PPPPPPPPPP.....",
    "..RRRRRRRR......",
    ".RRRRRRRRRR.....",
    ".RRRRRRRRRR.....",
    "..RRRRRRRR......",
    "..PP....PP......",
]
ENEMIES = {
    "slime": ({"C": (240, 240, 250), "G": (195, 195, 220), "E": (60, 60, 90), "M": (130, 80, 130), "R": (130, 180, 255)},
              ["....CCCC......", "..CCCCCCCC....", ".CCCCCCCCCCC..", "CCCECCCCECCCC.", "CCCCCCCCCCCCCC",
               "CCCCCMMMMCCCCC", ".GGGGGGGGGGGG.", "..R...R...R...", ".R...R...R...."]),
    "bat": ({"D": (225, 175, 120), "I": (255, 150, 195), "S": (120, 215, 255), "Y": (255, 235, 120),
             "E": (70, 40, 60), "M": (130, 60, 90)},
            ["....DDDDDD....", "..DIIIIIIIID..", ".DIISIIIIYIID.", "DIIEIIIIIIEIID", "DIIIY....SIIID",
             "DIIS......IIID", "DIIIIMMMMIIIID", ".DIIYIIIISIID.", "..DDDDDDDDDD.."]),
    "golem": ({"B": (205, 155, 115), "D": (165, 115, 85), "E": (50, 35, 30), "N": (90, 55, 45), "K": (245, 215, 175)},
              ["BB........BB", "BBB......BBB", ".BBBBBBBBBB.", "BBEBBBBBBEBB", "BBBBBNNBBBBB",
               "BBBBDDDDBBBB", ".BBKKKKKKBB.", "BBBKKKKKKBBB", "BB.KKKKKK.BB", "..BBB..BBB.."]),
}
SPARKLE = ["...X...", "...X...", "XXXXXXX", ".XXXXX.", "..XXX..", ".XX.XX.", "XX...XX"]

CUTE_SPECS = {
    "hero_idle": {"frames": 2, "h": 170, "desc": "Kätzchen-Heldin, Ruhe", "prompt": "cute pastel kitten magical girl with a heart wand, facing right, idle, 2 frames"},
    "hero_cast": {"frames": 2, "h": 170, "desc": "Kätzchen schickt Herzstrahl", "prompt": "same kitten raising the heart wand, casting, 2 frames"},
    "hero_hurt": {"frames": 1, "h": 170, "desc": "Kätzchen wird angestupst", "prompt": "same kitten with teary eyes, 1 frame"},
    "enemy_slime_idle": {"frames": 2, "h": 140, "desc": "Schmollwolke", "prompt": "grumpy little rain cloud with a pout, facing left, 2 frames"},
    "enemy_slime_attack": {"frames": 2, "h": 140, "desc": "Schmollwolke greift an", "prompt": "same cloud raining angrily, 2 frames"},
    "enemy_bat_idle": {"frames": 2, "h": 120, "desc": "Grummel-Donut (fliegt)", "prompt": "grumpy pink-iced donut with sprinkles, floating, 2 frames"},
    "enemy_bat_attack": {"frames": 2, "h": 120, "desc": "Grummel-Donut greift an", "prompt": "same donut charging, 2 frames"},
    "enemy_golem_idle": {"frames": 2, "h": 230, "desc": "Brummbär (Endgegner)", "prompt": "big grumpy teddy bear boss, facing left, 2 frames"},
    "enemy_golem_attack": {"frames": 2, "h": 230, "desc": "Brummbär haut zu", "prompt": "same bear stomping, 2 frames"},
    "icon_sparkle": {"frames": 3, "h": 26, "desc": "Glitzer (Mana): voll, halb, leer", "prompt": "16x16 icons: full pink sparkle star, half, empty"},
    "background": {"frames": 1, "h": 720, "desc": "OPTIONAL Hintergrund 1280x720", "prompt": "pastel candy land, rainbow, cotton clouds, 1280x720"},
}


def _cute_placeholder(name):
    if name == "hero_idle":
        a = _bitmap(HERO_IDLE, HERO_PAL)
        return [_pad(a), _bob(a)]
    if name == "hero_cast":
        a = _bitmap(HERO_CAST, HERO_PAL)
        return [_pad(a), _pad(a)]
    if name == "hero_hurt":
        pal = dict(HERO_PAL, E=(90, 140, 230))
        return [_pad(_bitmap(HERO_IDLE, pal))]
    if name.startswith("enemy_"):
        kind, anim = name.split("_")[1], name.split("_")[2]
        pal, rows = ENEMIES[kind]
        a = _bitmap(rows, pal)
        if anim == "idle":
            return [_pad(a), _bob(a)]
        b = pygame.Surface((a.get_width() + 2, a.get_height() + 1), pygame.SRCALPHA)
        b.blit(a, (0, 1))
        c = pygame.Surface((a.get_width() + 2, a.get_height() + 1), pygame.SRCALPHA)
        c.blit(a, (2, 0))
        return [c, b]
    if name == "icon_sparkle":
        full = _bitmap(SPARKLE, {"X": (255, 120, 200)})
        empty = _bitmap(SPARKLE, {"X": (120, 100, 120)})
        half = empty.copy()
        half.blit(full, (0, 0), pygame.Rect(0, 0, 4, 7))
        return [full, half, empty]
    return None


class CuteTheme(Theme):
    key = "cute"
    label = "Cute"
    button_color = (255, 130, 190)
    enemy_names = {"slime": "Schmollwolke", "bat": "Grummel-Donut", "golem": "Brummbär"}
    wins_label = "Aufgeheitert"
    texts = dict(Theme.texts,
                 ambush="{name} ist grummelig!  Steh auf!  {left}",
                 ambush_hit="STEH AUF!  Es piesackt dich!",
                 fight="Squat = Herzchen!  ({reps})",
                 power_ready="  ·  Mega-Herz bereit!",
                 victory="YAY!  Wieder gut gelaunt!",
                 power_popup="MEGA-HERZ!",
                 shout_ready="  ·  Glitzerherz geladen!",
                 rep_popup="+1 Glitzer",
                 bad_posture="Schön gerade sitzen!",
                 power_label="Mega-Herz bereit")
    banner_colors = {"ambush": (255, 120, 170), "ambush_hit": (255, 80, 120),
                     "fight": (120, 90, 200), "victory": (255, 110, 170)}
    panel_fill = (255, 240, 250)
    panel_border = (255, 150, 200)
    banner_border = (255, 150, 200)

    def __init__(self, world):
        super().__init__(world)
        self.assets = Assets(CUTE_SPECS, _cute_placeholder, subdirs=("cute",))
        self.bg = self.assets.get("background") or self._make_background()
        rnd = random.Random(7)
        self.clouds = [[rnd.uniform(0, W), rnd.uniform(60, 300), rnd.uniform(0.6, 1.3), rnd.uniform(8, 22)] for _ in range(6)]
        self.sparkles = [(rnd.uniform(0, W), rnd.uniform(0, 560), rnd.uniform(0, 6.28)) for _ in range(40)]

    def summary(self):
        return self.assets.summary()

    def _make_background(self):
        bg = pygame.Surface((W, H))
        for y in range(H):
            k = y / H
            if k < 0.5:
                kk = k / 0.5
                c = (255 - int(40 * kk), 205 - int(10 * kk), 230 + int(25 * kk))
            else:
                kk = (k - 0.5) / 0.5
                c = (215 - int(15 * kk), 195 + int(30 * kk), 255 - int(20 * kk))
            bg.fill(c, (0, y, W, 1))
        # rainbow arc
        for i, col in enumerate(RAINBOW):
            r = 460 - i * 22
            pygame.draw.arc(bg, col, (640 - r, 560 - r, 2 * r, 2 * r), 0.15, math.pi - 0.15, 22)
        # candy hills
        for (cx, cy, rx, ry, col) in ((180, 640, 360, 200, (180, 235, 200)), (700, 660, 420, 180, (255, 200, 220)),
                                     (1150, 640, 360, 210, (200, 215, 255))):
            pygame.draw.ellipse(bg, col, (cx - rx, cy - ry, 2 * rx, 2 * ry))
        # ground: checkered tiles
        for row, y in enumerate(range(GROUND_Y, H, 26)):
            for i, x in enumerate(range(0, W, 52)):
                col = (255, 214, 232) if (row + i) % 2 == 0 else (255, 248, 252)
                pygame.draw.rect(bg, col, (x, y, 52, 26))
        pygame.draw.line(bg, (255, 160, 200), (0, GROUND_Y), (W, GROUND_Y), 4)
        return bg

    def draw_background(self, screen, off):
        screen.blit(self.bg, off)
        t = self.w.t
        for c in self.clouds:                       # drifting cotton clouds
            c[0] = (c[0] + c[3] * 0.016) % (W + 300)
            x, y, s = c[0] - 150, c[1], c[2]
            for dx, dy, r in ((0, 0, 34), (40, -14, 42), (85, 0, 34), (40, 12, 36)):
                pygame.draw.circle(screen, (255, 255, 255), (int(x + dx * s + off[0]), int(y + dy * s + off[1])), int(r * s))
        for x, y, ph in self.sparkles:              # twinkling sparkles
            k = math.sin(t * 2.5 + ph)
            if k > 0.5:
                s = int(3 + 4 * (k - 0.5))
                col = (255, 255, 255)
                pygame.draw.line(screen, col, (x - s + off[0], y + off[1]), (x + s + off[0], y + off[1]), 2)
                pygame.draw.line(screen, col, (x + off[0], y - s + off[1]), (x + off[0], y + s + off[1]), 2)

    def wand_tip(self):
        fr = self.assets.get("hero_idle", 0)
        x, y = self.player_pos
        return (x + fr.get_width() * 0.38, y - fr.get_height() * 0.38)

    def draw_player(self, screen, off):
        w = self.w
        now = w.t
        core = w.core
        if now < w.hurt_until:
            fr = self.assets.get("hero_hurt", now)
        elif now < w.cast_until:
            fr = self.assets.get("hero_cast", now, fps=8)
        else:
            fr = self.assets.get("hero_idle", now, fps=2)
        score = core.posture.score if core.posture else None
        tilt = 0.0 if score is None else -(1.0 - score) * 14
        img = pygame.transform.rotate(fr, tilt) if abs(tilt) > 0.5 else fr
        x, y = self.player_pos
        y -= abs(math.sin(now * 3)) * 6                        # happy little hop
        if now < w.hurt_until:
            x -= 12 * math.sin((w.hurt_until - now) * 40)
        screen.blit(img, (x - img.get_width() / 2 + off[0], y - img.get_height() + off[1]))
        if core.charging():
            tx, ty = self.wand_tip()
            power = core.gauges.stamina.value >= POWER_COST
            for i in range(3):
                a = now * 4 + i * 2.1
                Particle((tx + math.cos(a) * 30, ty + math.sin(a) * 30), (0, 0), 0.01,
                         (255, 230, 120) if power else PINK, 14, shape="heart").draw(screen, off)

    def draw_enemy(self, screen, off):
        self.draw_sprite_enemy(screen, off, self.assets)

    def draw_row3(self, screen, x, y):
        self.w.draw_icon_row(screen, "icon_sparkle", self.w.core.gauges.stamina.value, x, y, assets=self.assets)

    def on_event(self, ev):
        w = self.w
        name, val = ev
        now = w.t
        if name == "encounter":
            w.effects.append(ScreenFlash((255, 200, 230), 0.5, 220))
            w.effects += burst((W / 2, H / 2), PINK, n=30, speed=500, life=0.8, size=14, gravity=0, shape="heart")
        elif name == "enemy_hit":
            power = w.core.encounters.last_hit_power
            w.cast_until = now + 0.35

            def hit(pos, pw):
                w.effects += burst(pos, (255, 230, 120) if pw else PINK, n=26 if pw else 16, speed=320,
                                   size=16, gravity=200, shape="heart")
                w.effects.append(FloatingText((pos[0], pos[1] - 60), "+♥" if not pw else "+♥♥", PINK, w.f_big))
                w.enemy_flash_until = w.t + 0.18
                w.shake = max(w.shake, 0.1)
            w.effects.append(SpellBolt(self.wand_tip(), self.enemy_center(), power, hit, None,
                                       duration=0.3, color=PINK, power_color=(255, 230, 120), shape="heart"))
            if power:
                w.effects.append(FloatingText((self.player_pos[0], self.player_pos[1] - 240), self.texts["power_popup"],
                                              (255, 120, 190), w.f_big, 1.1, 40))
        elif name == "player_hit":
            cx, cy = self.player_pos[0], self.player_pos[1] - 120
            w.effects += [ScreenFlash((150, 170, 255), 0.4, 150, vignette=True),
                          FloatingText((cx, cy - 80), "Bonk!", (120, 140, 255), w.f_big)]
            w.effects += burst((cx, cy), (140, 190, 255), n=10, speed=200, size=8, gravity=600, shape="circle")
        elif name == "victory":
            if w.last_enemy_frame is not None and w.last_enemy_rect is not None:
                w.effects.append(Dissolve(w.last_enemy_frame, w.last_enemy_rect.topleft))
            w.effects += burst(self.enemy_center(), PINK, n=36, speed=320, life=1.2, size=16, gravity=-60, shape="heart")
        elif name == "rep":
            x, y = self.player_pos[0], self.player_pos[1] - 110
            w.effects += burst((x, y), (255, 150, 210), n=10, speed=160, life=0.7, size=10, gravity=-200, shape="heart")
            w.effects.append(FloatingText((x, y - 90), self.texts["rep_popup"], (255, 110, 180), w.f_med))
