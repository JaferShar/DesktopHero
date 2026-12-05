"""
game/effects.py – animations drawn in code (no image files needed).

Every effect has update(dt) -> False when finished, and draw(screen, offset).
"""
import math
import random

import pygame

GOLD = (255, 220, 110)
PURPLE = (190, 110, 255)
WATER = (60, 150, 240)


PINK = (255, 120, 190)


def draw_heart(screen, cx, cy, s, color):
    r = max(1, s // 3)
    pygame.draw.circle(screen, color, (int(cx - r * 0.9), int(cy - r * 0.3)), r)
    pygame.draw.circle(screen, color, (int(cx + r * 0.9), int(cy - r * 0.3)), r)
    pygame.draw.polygon(screen, color, [(cx - 2 * r, cy - r * 0.1), (cx + 2 * r, cy - r * 0.1), (cx, cy + 2 * r)])


class Particle:
    def __init__(self, pos, vel, life, color, size=4, gravity=0.0, shrink=True, shape="square"):
        self.x, self.y = pos
        self.vx, self.vy = vel
        self.life = self.max_life = life
        self.color = color
        self.size = size
        self.gravity = gravity
        self.shrink = shrink
        self.shape = shape

    def update(self, dt):
        self.life -= dt
        self.vy += self.gravity * dt
        self.x += self.vx * dt
        self.y += self.vy * dt
        return self.life > 0

    def draw(self, screen, off):
        k = self.life / self.max_life
        s = max(1, int(self.size * (k if self.shrink else 1)))
        x, y = self.x + off[0], self.y + off[1]
        if self.shape == "heart":
            draw_heart(screen, x, y, max(4, s), self.color)
        elif self.shape == "circle":
            pygame.draw.circle(screen, self.color, (int(x), int(y)), max(1, s // 2))
        else:
            pygame.draw.rect(screen, self.color, (int(x) - s // 2, int(y) - s // 2, s, s))


def burst(pos, color, n=18, speed=260, life=0.5, size=6, gravity=300, shape="square", spread=(0, 2 * math.pi)):
    out = []
    for _ in range(n):
        a = random.uniform(*spread)
        v = random.uniform(0.3, 1.0) * speed
        out.append(Particle(pos, (math.cos(a) * v, math.sin(a) * v), random.uniform(0.6, 1.0) * life,
                            color, size, gravity, shape=shape))
    return out


class SpellBolt:
    """Magic projectile from the wand to the enemy. Calls on_hit when it arrives."""

    def __init__(self, start, end, power=False, on_hit=None, sprite=None, duration=0.25,
                 color=None, power_color=None, shape="square"):
        self.color = color or GOLD
        self.power_color = power_color or PURPLE
        self.shape = shape
        self.start, self.end = start, end
        self.power = power
        self.on_hit = on_hit
        self.sprite = sprite
        self.t = 0.0
        self.duration = duration
        self.trail = []

    def pos(self):
        k = min(1.0, self.t / self.duration)
        x = self.start[0] + (self.end[0] - self.start[0]) * k
        y = self.start[1] + (self.end[1] - self.start[1]) * k - math.sin(k * math.pi) * 40   # small arc
        return x, y

    def update(self, dt):
        self.t += dt
        x, y = self.pos()
        color = self.power_color if self.power else self.color
        self.trail.append(Particle((x, y), (random.uniform(-30, 30), random.uniform(-30, 30)), 0.3,
                                   color, (14 if self.power else 10) if self.shape == "heart" else (8 if self.power else 5),
                                   shape=self.shape))
        self.trail = [p for p in self.trail if p.update(dt)]
        if self.t >= self.duration:
            if self.on_hit:
                self.on_hit(self.end, self.power)
                self.on_hit = None
            return bool(self.trail)
        return True

    def draw(self, screen, off):
        for p in self.trail:
            p.draw(screen, off)
        if self.t < self.duration:
            x, y = self.pos()
            if self.sprite is not None:
                screen.blit(self.sprite, (x - self.sprite.get_width() / 2 + off[0], y - self.sprite.get_height() / 2 + off[1]))
            else:
                r = 18 if self.power else 11
                for rr, a in ((r * 2, 60), (int(r * 1.4), 120), (r, 255)):
                    glow = pygame.Surface((rr * 2, rr * 2), pygame.SRCALPHA)
                    c = self.power_color if self.power else self.color
                    pygame.draw.circle(glow, (*c, a), (rr, rr), rr)
                    screen.blit(glow, (x - rr + off[0], y - rr + off[1]))
                pygame.draw.circle(screen, (255, 255, 255), (int(x + off[0]), int(y + off[1])), max(3, r // 3))


class FloatingText:
    def __init__(self, pos, text, color, font, life=0.9, rise=80):
        self.x, self.y = pos
        self.text, self.color, self.font = text, color, font
        self.life = self.max_life = life
        self.rise = rise

    def update(self, dt):
        self.life -= dt
        self.y -= self.rise * dt
        return self.life > 0

    def draw(self, screen, off):
        surf = self.font.render(self.text, True, self.color)
        surf.set_alpha(int(255 * min(1.0, self.life / self.max_life * 1.5)))
        shadow = self.font.render(self.text, True, (0, 0, 0))
        shadow.set_alpha(surf.get_alpha())
        screen.blit(shadow, (self.x - surf.get_width() / 2 + 3 + off[0], self.y + 3 + off[1]))
        screen.blit(surf, (self.x - surf.get_width() / 2 + off[0], self.y + off[1]))


class ScreenFlash:
    """Short colored overlay over the whole screen (white = encounter, red = got hit)."""

    def __init__(self, color, life=0.3, alpha=180, vignette=False):
        self.color, self.life, self.max_life, self.alpha, self.vignette = color, life, life, alpha, vignette

    def update(self, dt):
        self.life -= dt
        return self.life > 0

    def draw(self, screen, off):
        a = int(self.alpha * self.life / self.max_life)
        w, h = screen.get_size()
        layer = pygame.Surface((w, h), pygame.SRCALPHA)
        if self.vignette:
            for i in range(12):
                pygame.draw.rect(layer, (*self.color, max(0, a - i * 14)), (i * 8, i * 8, w - i * 16, h - i * 16), 8)
        else:
            layer.fill((*self.color, a))
        screen.blit(layer, (0, 0))


class StripeWipe:
    """RPG battle transition: dark stripes sweep across the screen and back."""

    def __init__(self, life=0.7, stripes=12):
        self.t, self.life, self.stripes = 0.0, life, stripes

    def update(self, dt):
        self.t += dt
        return self.t < self.life

    def draw(self, screen, off):
        w, h = screen.get_size()
        k = self.t / self.life
        cover = math.sin(k * math.pi)             # 0 -> 1 -> 0
        sh = h / self.stripes
        for i in range(self.stripes):
            length = int(w * cover)
            x = 0 if i % 2 == 0 else w - length
            pygame.draw.rect(screen, (15, 10, 30), (x, int(i * sh), length, int(sh) + 1))


class WaterWave:
    """Drinking: water rises over the whole screen, bubbles, then drains again."""

    def __init__(self, font, text="+3 Wasser", rise=0.7, hold=0.4, drain=0.9, level=0.6):
        self.t = 0.0
        self.rise, self.hold, self.drain, self.level = rise, hold, drain, level
        self.font, self.text = font, text
        self.bubbles = []

    def _height(self, h):
        if self.t < self.rise:
            k = self.t / self.rise
        elif self.t < self.rise + self.hold:
            k = 1.0
        else:
            k = max(0.0, 1 - (self.t - self.rise - self.hold) / self.drain)
        k = k * k * (3 - 2 * k)                   # smooth
        return h * self.level * k

    def update(self, dt):
        self.t += dt
        if random.random() < 0.6:
            self.bubbles.append(Particle((random.uniform(0, 1280), 730), (random.uniform(-20, 20), random.uniform(-260, -140)),
                                         random.uniform(0.8, 1.6), (200, 230, 255), random.randint(4, 9), shrink=False))
        self.bubbles = [b for b in self.bubbles if b.update(dt)]
        return self.t < self.rise + self.hold + self.drain

    def draw(self, screen, off):
        w, h = screen.get_size()
        wh = self._height(h)
        if wh > 1:
            top = h - wh
            pts = [(0, h)]
            for x in range(0, w + 20, 20):
                pts.append((x, top + math.sin(x / 70 + self.t * 6) * 10))
            pts.append((w, h))
            layer = pygame.Surface((w, h), pygame.SRCALPHA)
            pygame.draw.polygon(layer, (*WATER, 130), pts)
            pygame.draw.lines(layer, (220, 240, 255, 200), False, pts[1:-1], 4)
            screen.blit(layer, (0, 0))
            for b in self.bubbles:
                if b.y > top:
                    b.draw(screen, (0, 0))
        if self.t < self.rise + self.hold + 0.3:
            surf = self.font.render(self.text, True, (230, 245, 255))
            shadow = self.font.render(self.text, True, (10, 40, 90))
            x, y = w / 2 - surf.get_width() / 2, h * 0.42
            screen.blit(shadow, (x + 4, y + 4))
            screen.blit(surf, (x, y))


class Dissolve:
    """Victory: the enemy breaks into pixels flying apart (colors taken from its sprite)."""

    def __init__(self, sprite, topleft, step=8):
        self.particles = []
        w, h = sprite.get_size()
        for y in range(0, h, step):
            for x in range(0, w, step):
                c = sprite.get_at((x, y))
                if c.a < 100:
                    continue
                pos = (topleft[0] + x, topleft[1] + y)
                v = (random.uniform(-120, 220), random.uniform(-260, -40))
                self.particles.append(Particle(pos, v, random.uniform(0.6, 1.3), (c.r, c.g, c.b), step, gravity=420))
        for _ in range(25):   # sparkles
            self.particles.append(Particle((topleft[0] + random.uniform(0, w), topleft[1] + random.uniform(0, h)),
                                           (random.uniform(-80, 80), random.uniform(-200, -60)), 1.2, GOLD, 5))

    def update(self, dt):
        self.particles = [p for p in self.particles if p.update(dt)]
        return bool(self.particles)

    def draw(self, screen, off):
        for p in self.particles:
            p.draw(screen, off)


class ClawSlash:
    """The enemy hits the wizard: three red claw marks."""

    def __init__(self, center, life=0.35):
        self.cx, self.cy = center
        self.life = self.max_life = life

    def update(self, dt):
        self.life -= dt
        return self.life > 0

    def draw(self, screen, off):
        k = 1 - self.life / self.max_life
        for i in range(3):
            x = self.cx - 30 + i * 30 + off[0]
            y0 = self.cy - 60 + off[1]
            pygame.draw.line(screen, (230, 40, 40), (x + 20, y0), (x - 20 + 0 * k, y0 + int(120 * min(1, k * 2))), 6)


class Ripple:
    """Expanding rings on the water surface."""

    def __init__(self, pos, max_r=70, life=1.0, color=(220, 240, 255), rings=2):
        self.x, self.y = pos
        self.max_r, self.life, self.max_life, self.color, self.rings = max_r, life, life, color, rings

    def update(self, dt):
        self.life -= dt
        return self.life > 0

    def draw(self, screen, off):
        k = 1 - self.life / self.max_life
        layer = pygame.Surface(screen.get_size(), pygame.SRCALPHA)
        for i in range(self.rings):
            kk = max(0.0, k - i * 0.25)
            r = int(self.max_r * kk)
            if r < 2:
                continue
            a = int(200 * (1 - kk))
            pygame.draw.ellipse(layer, (*self.color, a), (self.x - r + off[0], self.y - r * 0.28 + off[1], 2 * r, r * 0.56), 2)
        screen.blit(layer, (0, 0))


def splash(pos, n=26, speed=320, color=(210, 235, 255)):
    """Water splash: droplets flying up and falling back."""
    return [Particle(pos, (random.uniform(-0.5, 0.5) * speed, -random.uniform(0.5, 1.0) * speed),
                     random.uniform(0.5, 0.9), color, random.randint(4, 8), gravity=900, shape="circle")
            for _ in range(n)]
