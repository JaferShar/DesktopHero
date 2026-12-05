"""
game/themes/fishing.py – Angeln: a (more realistic, smooth – not pixel) lake at sunrise.

  Idle      : angler sits on the bank, bobber bobs, waves lap the shore, reeds sway, clouds and birds drift
  Encounter : a fish bites (bobber dips, ripples, "!")  -> stand up!
  Squat     : reel in: the crank spins, the rod bends, the fish comes closer
  Idle hit  : the fish pulls back (rod yanks, big splash)
  Victory   : the fish jumps out of the water into your hands -> into the catch log (bottom left)

Optional real art (smooth-scaled, NOT pixelated): put into assets/fishing/
  background.png (1280x720), fish_slime.png (perch), fish_bat.png (pike), fish_golem.png (catfish),
  each fish facing LEFT, transparent background.
"""
import math
import random

import pygame

from game.assets import Assets
from game.effects import FloatingText, Ripple, ScreenFlash, burst, splash
from game.themes.base import Theme

W, H = 1280, 720
HORIZON = 360
ANGLER = (330, 600)               # base of the seat
HANDS = (398, 506)                # where the rod is held
ROD_TIP = (705, 300)
BOBBER = (840, 470)

SPECIES = {   # enemy kind -> name, length on screen, weight range (kg)
    "slime": ("Barsch", 80, (0.3, 1.4)),
    "bat": ("Hecht", 130, (2.0, 7.5)),
    "golem": ("Wels", 175, (6.0, 24.0)),
}

FISHING_SPECS = {
    "background": {"frames": 1, "h": 720, "full": True, "desc": "OPTIONAL: See-Hintergrund 1280x720 (realistisch)",
                   "prompt": "realistic painted lake at sunrise, forest and mountains, calm water, grassy bank on the left, 1280x720"},
    "fish_slime": {"frames": 1, "h": 46, "smooth": True, "desc": "OPTIONAL: Barsch, Blick nach links",
                   "prompt": "realistic european perch, side view facing left, transparent background"},
    "fish_bat": {"frames": 1, "h": 40, "smooth": True, "desc": "OPTIONAL: Hecht, Blick nach links",
                 "prompt": "realistic northern pike, side view facing left, transparent background"},
    "fish_golem": {"frames": 1, "h": 60, "smooth": True, "desc": "OPTIONAL: Wels, Blick nach links",
                   "prompt": "realistic wels catfish, side view facing left, transparent background"},
}


def _lerp(a, b, k):
    return a + (b - a) * k


def _bezier(p0, p1, p2, n=24):
    pts = []
    for i in range(n + 1):
        t = i / n
        x = (1 - t) ** 2 * p0[0] + 2 * (1 - t) * t * p1[0] + t ** 2 * p2[0]
        y = (1 - t) ** 2 * p0[1] + 2 * (1 - t) * t * p1[1] + t ** 2 * p2[1]
        pts.append((x, y))
    return pts


def draw_fish(screen, x, y, length, kind, alpha=255, angle=0.0, sprite=None, tint_water=False):
    """Smoothly drawn fish facing LEFT, center at (x, y)."""
    if sprite is not None:
        img = pygame.transform.smoothscale(sprite, (int(length), int(length * sprite.get_height() / sprite.get_width())))
    else:
        L = int(length)
        ratio = {"slime": 0.42, "bat": 0.26, "golem": 0.34}[kind]
        Hh = int(L * ratio)
        img = pygame.Surface((int(L * 1.25), int(Hh * 1.8)), pygame.SRCALPHA)
        cy = img.get_height() // 2
        if kind == "slime":      # perch: green, dark stripes, red fins
            back, belly, fin = (95, 120, 55), (205, 200, 120), (230, 110, 60)
        elif kind == "bat":      # pike: olive with pale spots
            back, belly, fin = (85, 105, 60), (200, 205, 160), (150, 120, 70)
        else:                    # catfish: dark grey-brown
            back, belly, fin = (70, 65, 60), (150, 140, 125), (60, 55, 50)
        bx = int(L * 0.05)
        # tail (on the right, because the fish faces left)
        tx = bx + L - 4
        pygame.draw.polygon(img, fin, [(tx - 6, cy), (tx + int(L * 0.22), cy - int(Hh * 0.75)), (tx + int(L * 0.15), cy),
                                       (tx + int(L * 0.22), cy + int(Hh * 0.75))])
        # dorsal fin
        pygame.draw.polygon(img, fin, [(bx + int(L * 0.35), cy - Hh // 2 + 2), (bx + int(L * 0.5), cy - int(Hh * 0.95)),
                                       (bx + int(L * 0.68), cy - Hh // 2 + 2)])
        # body: back + belly
        pygame.draw.ellipse(img, back, (bx, cy - Hh // 2, L, Hh))
        pygame.draw.ellipse(img, belly, (bx + int(L * 0.08), cy, int(L * 0.8), Hh // 2 - 1))
        if kind == "slime":
            for i in range(5):
                sx = bx + int(L * (0.3 + i * 0.12))
                pygame.draw.line(img, (40, 55, 25), (sx, cy - Hh // 2 + 3), (sx - 4, cy + Hh // 4), 4)
        elif kind == "bat":
            rnd = random.Random(5)
            for _ in range(14):
                pygame.draw.circle(img, (215, 210, 140), (bx + rnd.randint(int(L * 0.25), int(L * 0.9)),
                                                         cy + rnd.randint(-Hh // 3, Hh // 6)), 2)
        else:
            for s in (-1, 1):
                pygame.draw.line(img, (40, 35, 30), (bx + 6, cy + 2), (bx - int(L * 0.12), cy + s * int(Hh * 0.6) + 8), 2)
        # head + eye
        pygame.draw.ellipse(img, back, (bx - 2, cy - Hh // 2 + 2, int(L * 0.32), Hh - 4))
        pygame.draw.circle(img, (240, 240, 230), (bx + int(L * 0.1), cy - Hh // 6), max(2, Hh // 7))
        pygame.draw.circle(img, (20, 20, 20), (bx + int(L * 0.1), cy - Hh // 6), max(1, Hh // 12))
    if tint_water:
        img = img.copy()
        img.fill((40, 80, 120, 0), special_flags=pygame.BLEND_RGBA_ADD)
    if angle:
        img = pygame.transform.rotate(img, angle)
    if alpha < 255:
        img.set_alpha(alpha)
    screen.blit(img, (x - img.get_width() / 2, y - img.get_height() / 2))


class CaughtFishArc:
    """Victory: the fish jumps out of the water in an arc into the angler's hands."""

    def __init__(self, theme, kind, start, end, on_done, duration=0.95):
        self.theme, self.kind, self.start, self.end, self.on_done = theme, kind, start, end, on_done
        self.t, self.duration = 0.0, duration

    def update(self, dt):
        self.t += dt
        if self.t >= self.duration and self.on_done:
            self.on_done()
            self.on_done = None
        return self.t < self.duration + 0.6

    def draw(self, screen, off):
        k = min(1.0, self.t / self.duration)
        x = _lerp(self.start[0], self.end[0], k)
        y = _lerp(self.start[1], self.end[1], k) - math.sin(k * math.pi) * 150
        name, length, _ = SPECIES[self.kind]
        angle = 30 * math.cos(k * math.pi) + (15 * math.sin(self.t * 30) if k < 1 else 0)
        draw_fish(screen, x + off[0], y + off[1], length * 0.9, self.kind, angle=angle,
                  sprite=self.theme.assets.get(f"fish_{self.kind}"))


class FishingTheme(Theme):
    key = "fishing"
    label = "Angeln"
    button_color = (40, 130, 170)
    enemy_names = {k: v[0] for k, v in SPECIES.items()}
    player_pos = ANGLER
    enemy_pos = (1000, 560)
    wins_label = "Fänge"
    texts = dict(Theme.texts,
                 ambush="Es hat angebissen!  Steh auf!  {left}",
                 ambush_hit="STEH AUF!  Der Fisch haut ab!",
                 fight="Squat = Kurbeln!  ({reps})",
                 power_ready="  ·  Kraftzug bereit!",
                 victory="GEFANGEN!",
                 power_popup="KRAFTZUG!",
                 shout_ready="  ·  Kraftzug geladen!",
                 rep_popup="+1 Kraft",
                 bad_posture="Gerade sitzen!",
                 power_label="Kraftzug bereit")
    banner_colors = {"ambush": (255, 225, 150), "ambush_hit": (255, 120, 110),
                     "fight": (190, 235, 255), "victory": (255, 225, 150)}
    panel_fill = (10, 25, 35)
    panel_border = (120, 170, 190)
    banner_border = (170, 200, 210)

    def __init__(self, world):
        super().__init__(world)
        self.assets = Assets(FISHING_SPECS, lambda n: None, subdirs=("fishing",))
        self.bg = self.assets.get("background") or self._make_background()
        rnd = random.Random(11)
        self.clouds = [[rnd.uniform(0, W), rnd.uniform(40, 200), rnd.uniform(0.7, 1.5), rnd.uniform(4, 10)] for _ in range(5)]
        self.reeds = [(rnd.uniform(430, 600), rnd.uniform(560, 650), rnd.uniform(60, 120), rnd.uniform(0, 6.28)) for _ in range(22)]
        self.grass = [(rnd.uniform(0, 520), rnd.uniform(0.5, 1.0), rnd.uniform(0, 6.28)) for _ in range(60)]
        self.glitter = [(rnd.uniform(-70, 70), rnd.uniform(HORIZON + 10, 640), rnd.uniform(0, 6.28)) for _ in range(70)]
        self.birds = []
        self.reel_angle = 0.0
        self.reel_until = -1.0
        self.pull_until = -1.0
        self.yank_until = -1.0
        self.fish_x = None
        self.next_ripple = 0.0
        self.landed = None           # kind of the fish currently flying to the angler

    def summary(self):
        return self.assets.summary()

    # ---------------------------------------------------------------- background
    def _make_background(self):
        bg = pygame.Surface((W, H))
        for y in range(HORIZON):                              # dawn sky
            k = y / HORIZON
            c = (int(_lerp(70, 250, k ** 1.4)), int(_lerp(115, 185, k)), int(_lerp(190, 150, k)))
            bg.fill(c, (0, y, W, 1))
        glow = pygame.Surface((W, H), pygame.SRCALPHA)       # sun glow
        for r, a in ((220, 25), (150, 40), (90, 70), (50, 140)):
            pygame.draw.circle(glow, (255, 230, 170, a), (900, 300), r)
        pygame.draw.circle(glow, (255, 245, 215, 255), (900, 300), 34)
        bg.blit(glow, (0, 0))
        far = [(0, 300), (140, 250), (300, 285), (460, 235), (640, 290), (820, 245), (980, 290), (1140, 255), (1280, 290), (1280, HORIZON), (0, HORIZON)]
        pygame.draw.polygon(bg, (120, 130, 165), far)          # far mountains
        rnd = random.Random(2)
        pts = [(0, HORIZON)]
        for x in range(0, W + 20, 18):                        # tree line
            pts.append((x, HORIZON - 22 - rnd.randint(0, 30)))
        pts.append((W, HORIZON))
        pygame.draw.polygon(bg, (40, 70, 60), pts)
        for y in range(HORIZON, H):                           # lake
            k = (y - HORIZON) / (H - HORIZON)
            bg.fill((int(_lerp(150, 25, k ** 0.6)), int(_lerp(165, 70, k ** 0.6)), int(_lerp(185, 100, k ** 0.6))), (0, y, W, 1))
        refl = pygame.Surface((W, H), pygame.SRCALPHA)        # sun reflection column
        for y in range(HORIZON, H, 3):
            k = (y - HORIZON) / (H - HORIZON)
            wdt = int(40 + 90 * k)
            pygame.draw.line(refl, (255, 220, 160, int(70 * (1 - k))), (900 - wdt, y), (900 + wdt, y), 2)
        bg.blit(refl, (0, 0))
        return bg

    def _bank_points(self, t):
        base = [(0, 515), (120, 505), (260, 512), (380, 530), (470, 565), (540, 610), (590, 660), (620, 720)]
        return base

    def draw_background(self, screen, off):
        t = self.w.t
        screen.blit(self.bg, off)
        for c in self.clouds:                                 # soft drifting clouds
            c[0] = (c[0] + c[3] * 0.016) % (W + 400)
            layer = pygame.Surface((360, 120), pygame.SRCALPHA)
            for dx, dy, rx, ry in ((60, 50, 90, 30), (140, 40, 110, 40), (230, 55, 90, 30)):
                pygame.draw.ellipse(layer, (255, 240, 235, 120), (dx - rx // 2, dy - ry // 2, rx, ry))
            screen.blit(pygame.transform.smoothscale(layer, (int(360 * c[2]), int(120 * c[2]))), (c[0] - 300 + off[0], c[1] + off[1]))
        # water shimmer lines
        for i in range(36):
            y = HORIZON + 12 + (i * 37) % (H - HORIZON - 20)
            x = (i * 173 + t * (12 + i % 5 * 4)) % (W + 200) - 100
            k = (y - HORIZON) / (H - HORIZON)
            pygame.draw.line(screen, (200, 220, 235), (x + off[0], y + off[1]), (x + 30 + 40 * k + off[0], y + off[1]), 2)
        for dx, y, ph in self.glitter:                        # sun glitter
            if math.sin(t * 6 + ph) > 0.7:
                k = (y - HORIZON) / (H - HORIZON)
                pygame.draw.line(screen, (255, 240, 200), (900 + dx * (0.5 + k) + off[0], y + off[1]),
                                 (900 + dx * (0.5 + k) + 8 + off[0], y + off[1]), 2)
        # birds
        if random.random() < 0.002 and len(self.birds) < 3:
            self.birds.append([-30, random.uniform(80, 220), random.uniform(60, 110)])
        for b in self.birds:
            b[0] += b[2] * 0.016
            flap = math.sin(t * 10 + b[1]) * 6
            pygame.draw.lines(screen, (40, 40, 50), False, [(b[0] - 10, b[1] - flap), (b[0], b[1]), (b[0] + 10, b[1] - flap)], 2)
        self.birds = [b for b in self.birds if b[0] < W + 40]
        # bank with lapping waves
        bank = self._bank_points(t)
        pygame.draw.polygon(screen, (70, 105, 55), [(x + off[0], y + off[1]) for x, y in bank] + [(0 + off[0], 720 + off[1])])
        pygame.draw.polygon(screen, (95, 80, 60), [(x + 6 + off[0], y + 14 + off[1]) for x, y in bank[3:]] +
                            [(620 + off[0], 720 + off[1]), (360 + off[0], 720 + off[1])])
        foam = [(x + 4 + 6 * math.sin(t * 1.6 + i) + off[0], y + 6 + 3 * math.sin(t * 2.1 + i * 0.7) + off[1])
                for i, (x, y) in enumerate(bank[2:])]
        pygame.draw.lines(screen, (225, 238, 245), False, foam, 3)
        for x, s, ph in self.grass:                           # grass on the bank
            gy = 520 + (x / 520) * 20
            sway = math.sin(t * 1.5 + ph) * 4
            pygame.draw.line(screen, (55, 95, 45), (x + off[0], gy + 14 + off[1]), (x + sway + off[0], gy - 10 * s + off[1]), 2)
        for x, y, h, ph in self.reeds:                        # reeds at the water's edge
            sway = math.sin(t * 1.2 + ph) * 8
            pygame.draw.line(screen, (90, 110, 60), (x + off[0], y + off[1]), (x + sway + off[0], y - h + off[1]), 3)
            pygame.draw.ellipse(screen, (110, 75, 45), (x + sway - 3 + off[0], y - h - 4 + off[1], 7, 22))

    # ---------------------------------------------------------------- angler + rod
    def _tension(self):
        w = self.w
        now = w.t
        enc = w.core.encounters
        t = 0.0
        if enc.state == "FIGHT":
            t = 0.45 + 0.4 * self.windup()
        elif enc.state == "AMBUSH":
            t = 0.2 + 0.25 * max(0.0, math.sin(now * 9))
        if now < self.pull_until:
            t = max(t, 0.9)
        if now < self.yank_until:
            t = 1.0
        return min(1.0, t)

    def rod_tip(self):
        tens = self._tension()
        return (ROD_TIP[0] + 50 * tens, ROD_TIP[1] + 140 * tens)

    def line_target(self):
        w = self.w
        enc = w.core.encounters
        if enc.state == "FIGHT" and enc.enemy:
            return self._fish_pos()
        if enc.state == "VICTORY":
            return None
        y = BOBBER[1] + 4 * math.sin(w.t * 2)
        if enc.state == "AMBUSH":
            y += 16 * max(0.0, math.sin(w.t * 9))          # bobber gets pulled under
        return (BOBBER[0], y)

    def _fish_pos(self):
        w = self.w
        e = w.core.encounters.enemy
        progress = 1 - max(e.hp, 0) / e.max_hp
        target = 1120 - 470 * progress
        if w.t < self.yank_until:
            target += 110 * math.sin((self.yank_until - w.t) / 0.5 * math.pi)
        self.fish_x = target if self.fish_x is None else self.fish_x + (target - self.fish_x) * 0.08
        y = 540 + 18 * math.sin(w.t * 3.1)
        return (self.fish_x, y)

    def draw_player(self, screen, off):
        w = self.w
        now = w.t
        core = w.core
        ox, oy = off
        score = core.posture.score if core.posture else None
        hunch = 0.0 if score is None else (1.0 - score)
        breathe = math.sin(now * 1.6) * 2
        bx, by = ANGLER
        # seat (wooden box)
        pygame.draw.rect(screen, (125, 90, 55), (bx - 45 + ox, by - 42 + oy, 90, 44), border_radius=4)
        for i in range(3):
            pygame.draw.line(screen, (95, 65, 40), (bx - 45 + ox, by - 30 + i * 13 + oy), (bx + 45 + ox, by - 30 + i * 13 + oy), 2)
        hip = (bx + ox, by - 44 + oy)
        # legs
        knee = (bx + 62 + ox, by - 40 + oy)
        foot = (bx + 70 + ox, by + 6 + oy)
        pygame.draw.line(screen, (45, 60, 90), hip, knee, 18)
        pygame.draw.line(screen, (45, 60, 90), knee, foot, 16)
        pygame.draw.ellipse(screen, (50, 40, 35), (foot[0] - 6, foot[1] - 6, 30, 14))
        # torso (leans forward with bad posture)
        ang = math.radians(8 + 26 * hunch)
        sh = (hip[0] + math.sin(ang) * 70, hip[1] - math.cos(ang) * 70 + breathe)
        pygame.draw.line(screen, (85, 105, 60), hip, sh, 40)
        pygame.draw.circle(screen, (85, 105, 60), (int(sh[0]), int(sh[1])), 20)
        # head + hat
        head = (sh[0] + 6 + 22 * hunch, sh[1] - 26 + 8 * hunch)
        pygame.draw.circle(screen, (225, 185, 150), (int(head[0]), int(head[1])), 17)
        pygame.draw.ellipse(screen, (170, 150, 100), (head[0] - 27, head[1] - 16, 54, 12))
        pygame.draw.rect(screen, (180, 160, 110), (head[0] - 15, head[1] - 30, 30, 17), border_radius=6)
        pygame.draw.circle(screen, (40, 30, 30), (int(head[0] + 9), int(head[1] - 2)), 2)
        # rod (bends with tension) – drawn before the arms
        tip = self.rod_tip()
        hands = (HANDS[0] + ox, HANDS[1] + oy + breathe * 0.5)
        tens = self._tension()
        mid = ((hands[0] + tip[0]) / 2 + 30 * tens, (hands[1] + tip[1]) / 2 + 90 * tens - 40)
        pts = _bezier((hands[0] - 30, hands[1] + 18), mid, (tip[0] + ox, tip[1] + oy))
        for i in range(len(pts) - 1):
            wdt = max(2, int(7 - i * 0.22))
            pygame.draw.line(screen, (60, 45, 35), pts[i], pts[i + 1], wdt)
        pygame.draw.line(screen, (190, 150, 100), (hands[0] - 30, hands[1] + 18), (hands[0] + 2, hands[1] + 2), 9)   # cork grip
        # reel with spinning crank
        if now < self.reel_until:
            self.reel_angle += 0.55
        rc = (hands[0] - 6, hands[1] + 16)
        pygame.draw.circle(screen, (160, 165, 170), (int(rc[0]), int(rc[1])), 12)
        pygame.draw.circle(screen, (100, 105, 110), (int(rc[0]), int(rc[1])), 12, 2)
        hx, hy = rc[0] + math.cos(self.reel_angle) * 15, rc[1] + math.sin(self.reel_angle) * 15
        pygame.draw.line(screen, (70, 70, 75), rc, (hx, hy), 3)
        pygame.draw.circle(screen, (40, 40, 40), (int(hx), int(hy)), 4)
        # arms
        pygame.draw.line(screen, (80, 100, 55), sh, hands, 12)
        pygame.draw.line(screen, (80, 100, 55), sh, (hx, hy) if now < self.reel_until else (rc[0] - 4, rc[1] + 6), 11)
        pygame.draw.circle(screen, (225, 185, 150), (int(hands[0]), int(hands[1])), 7)
        # fishing line
        target = self.line_target()
        if target:
            tx, ty = tip[0] + ox, tip[1] + oy
            gx, gy = target[0] + ox, target[1] + oy
            sag = 0 if w.core.encounters.state == "FIGHT" else 60
            line = _bezier((tx, ty), ((tx + gx) / 2, (ty + gy) / 2 + sag), (gx, gy), 16)
            pygame.draw.lines(screen, (235, 235, 230), False, line, 1)
            if w.core.encounters.state != "FIGHT":                       # bobber
                pygame.draw.circle(screen, (230, 50, 40), (int(gx), int(gy) - 4), 7)
                pygame.draw.circle(screen, (245, 245, 245), (int(gx), int(gy) + 3), 6)
        # "!" on a bite
        if w.core.encounters.state == "AMBUSH" and int(now * 4) % 2 == 0:
            t = w.f_huge.render("!", True, (255, 220, 90))
            screen.blit(t, (head[0] - t.get_width() / 2, head[1] - 110))

    # ---------------------------------------------------------------- fish
    def draw_enemy(self, screen, off):
        w = self.w
        enc = w.core.encounters
        e = enc.enemy
        now = w.t
        if enc.state == "AMBUSH" and now > self.next_ripple:
            w.effects.append(Ripple((BOBBER[0], BOBBER[1] + 8), 60, 0.9))
            self.next_ripple = now + 0.6
        if e is None or enc.state != "FIGHT":
            if enc.state != "FIGHT":
                self.fish_x = None
            w.last_enemy_rect = None if e is None or enc.state != "FIGHT" else w.last_enemy_rect
            return
        x, y = self._fish_pos()
        name, length, _ = SPECIES[e.kind]
        angle = 12 * math.sin(now * 7) * (0.5 + self.windup())           # thrashing
        draw_fish(screen, x + off[0], y + off[1], length, e.kind, alpha=170, angle=angle,
                  sprite=self.assets.get(f"fish_{e.kind}"), tint_water=True)
        if random.random() < 0.03 + 0.1 * self.windup():
            w.effects += splash((x, 505), n=8, speed=180)
        w.last_enemy_rect = pygame.Rect(int(x - length / 2), int(y - 30), int(length), 60)
        self.draw_hp_bar(screen, int(x), 430, e, fill_color=(70, 170, 220))

    def draw_row3(self, screen, x, y):
        """Instead of mana: the number of fish caught."""
        n = len(self.w.catches)
        for i in range(min(n, 9)):
            draw_fish(screen, x + 14 + i * 30, y + 13, 26, "slime")
        t = self.w.f_small.render(f"× {n}" if n else "noch kein Fisch", True, (220, 235, 245))
        screen.blit(t, (x + (min(n, 9) * 30 + 8 if n else 4), y + 4))

    def draw_overlay(self, screen):
        """Catch log bottom left."""
        w = self.w
        rect = pygame.Rect(12, 452, 230, 150)
        w.panel(screen, rect)
        n = len(w.catches)
        title = w.f_small.render(f"Fangbuch – {n} Fisch{'e' if n != 1 else ''}", True, (230, 240, 245))
        screen.blit(title, (rect.x + 10, rect.y + 8))
        for i, (name, kg) in enumerate(reversed(w.catches[-5:])):
            txt = w.f_small.render(f"{name}", True, (210, 225, 235))
            kgt = w.f_small.render(f"{kg:.1f} kg".replace(".", ","), True, (255, 225, 150))
            screen.blit(txt, (rect.x + 14, rect.y + 34 + i * 22))
            screen.blit(kgt, (rect.right - 14 - kgt.get_width(), rect.y + 34 + i * 22))

    # ---------------------------------------------------------------- events
    def on_event(self, ev):
        w = self.w
        name, val = ev
        now = w.t
        if name == "encounter":
            w.effects += splash((BOBBER[0], BOBBER[1] + 6), n=14, speed=200)
            w.effects.append(Ripple((BOBBER[0], BOBBER[1] + 8), 90, 1.2, rings=3))
        elif name == "enemy_hit":
            power = w.core.encounters.last_hit_power
            self.reel_until = now + (0.9 if power else 0.6)
            self.pull_until = now + 0.35
            e = w.core.encounters.enemy
            if e:
                fx, fy = self._fish_pos()
                w.effects += splash((fx, 505), n=22 if power else 12, speed=300 if power else 220)
                w.effects.append(Ripple((fx, 510), 80, 0.8))
                w.effects.append(FloatingText((fx, 450), "Zug!" if not power else "Kraftzug!",
                                              (255, 230, 150) if power else (230, 245, 255), w.f_big))
            w.shake = max(w.shake, 0.08)
        elif name == "player_hit":
            self.yank_until = now + 0.5
            e = w.core.encounters.enemy
            fx = self._fish_pos()[0] if e else BOBBER[0]
            w.effects += splash((fx, 505), n=30, speed=360)
            w.effects += [ScreenFlash((220, 30, 30), 0.4, 160, vignette=True),
                          FloatingText((ANGLER[0] + 60, ANGLER[1] - 250), "Er zieht zurück!", (255, 120, 110), w.f_med)]
        elif name == "victory":
            kind = val
            fx = self.fish_x if self.fish_x is not None else 800
            sp_name, _, (lo, hi) = SPECIES.get(kind, ("Fisch", 80, (0.5, 2.0)))
            kg = random.uniform(lo, hi)
            w.effects += splash((fx, 505), n=40, speed=420)

            def landed():
                w.catches.append((sp_name, kg))
                w.effects.append(FloatingText((HANDS[0] + 40, HANDS[1] - 140), f"{sp_name}  {kg:.1f} kg".replace(".", ","),
                                              (255, 230, 150), w.f_big, 2.0, 30))
                w.effects += burst((HANDS[0], HANDS[1] - 40), (255, 235, 160), n=24, speed=220, life=0.9, gravity=100)
            w.effects.append(CaughtFishArc(self, kind, (fx, 520), (HANDS[0] + 20, HANDS[1] - 30), landed))
        elif name == "rep":
            w.effects.append(FloatingText((ANGLER[0] + 40, ANGLER[1] - 230), self.texts["rep_popup"], (190, 230, 255), w.f_med))
