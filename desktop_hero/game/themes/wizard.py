"""
game/themes/wizard.py – Zauberschule: pixel-art wizard, spells, slime/bat/golem.
Sprites: assets/wizard/<name>.png (or assets/<name>.png), see game/assets.py.
"""
import math
import random

import pygame

from game.assets import Assets
from game.effects import GOLD, PURPLE, ClawSlash, Dissolve, FloatingText, Particle, ScreenFlash, SpellBolt, StripeWipe, burst
from game.themes.base import GROUND_Y, Theme
from modules.encounters import POWER_COST

W, H = 1280, 720


class WizardTheme(Theme):
    key = "wizard"
    label = "Zauberer"
    button_color = (110, 70, 190)

    def __init__(self, world):
        super().__init__(world)
        self.assets = Assets(subdirs=("wizard", ""))
        self.bg = self.assets.get("background") or self._make_background()
        self.stars = [(random.randint(0, W), random.randint(0, 330), random.random() * 6.28) for _ in range(70)]
        self.charge_since = None

    def summary(self):
        return self.assets.summary()

    # ---------------------------------------------------------------- background
    def _make_background(self):
        bg = pygame.Surface((W, H))
        for y in range(H):
            k = y / H
            bg.fill((int(18 + 40 * k), int(14 + 20 * k), int(48 + 50 * k)), (0, y, W, 1))
        pygame.draw.circle(bg, (245, 240, 210), (1080, 330), 46)
        pygame.draw.circle(bg, (38, 30, 80), (1100, 318), 40)
        castle = (28, 22, 52)
        pygame.draw.rect(bg, castle, (380, 360, 520, 260))
        for x, w_, h_ in ((360, 70, 300), (520, 60, 340), (700, 80, 380), (860, 60, 300)):
            pygame.draw.rect(bg, castle, (x, GROUND_Y - h_, w_, h_))
            pygame.draw.polygon(bg, castle, [(x - 8, GROUND_Y - h_), (x + w_ // 2, GROUND_Y - h_ - 70), (x + w_ + 8, GROUND_Y - h_)])
        rnd = random.Random(3)
        for _ in range(26):
            x, y = rnd.randint(390, 880), rnd.randint(380, 560)
            pygame.draw.rect(bg, (250, 200, 90), (x, y, 7, 11))
        pygame.draw.rect(bg, (52, 48, 62), (0, GROUND_Y, W, H - GROUND_Y))
        for row, y in enumerate(range(GROUND_Y, H, 22)):
            off = 0 if row % 2 == 0 else 32
            for x in range(-off, W, 64):
                pygame.draw.rect(bg, (66, 60, 78), (x + 2, y + 2, 60, 18), border_radius=3)
        pygame.draw.line(bg, (90, 82, 110), (0, GROUND_Y), (W, GROUND_Y), 3)
        return bg

    def draw_background(self, screen, off):
        screen.blit(self.bg, off)
        for x, y, ph in self.stars:
            if math.sin(self.w.t * 2 + ph) > 0.6:
                pygame.draw.rect(screen, (255, 255, 220), (x + off[0], y + off[1], 3, 3))

    # ---------------------------------------------------------------- player
    def wand_tip(self):
        fr = self.assets.get("wizard_idle", 0)
        x, y = self.player_pos
        return (x + fr.get_width() * 0.42, y - fr.get_height() * 0.5)

    def draw_player(self, screen, off):
        w = self.w
        now = w.t
        core = w.core
        if now < w.hurt_until:
            fr = self.assets.get("wizard_hurt", now) or self.assets.get("wizard_idle", now)
        elif now < w.cast_until:
            fr = self.assets.get("wizard_cast", now, fps=8)
        else:
            fr = self.assets.get("wizard_idle", now, fps=2)
        score = core.posture.score if core.posture else None
        tilt = 0.0 if score is None else -(1.0 - score) * 16
        img = pygame.transform.rotate(fr, tilt) if abs(tilt) > 0.5 else fr
        x, y = self.player_pos
        if now < w.hurt_until:
            x -= 14 * math.sin((w.hurt_until - now) * 40)
        screen.blit(img, (x - img.get_width() / 2 + off[0], y - img.get_height() + off[1]))
        if core.charging():
            if self.charge_since is None:
                self.charge_since = now
            k = min(1.0, (now - self.charge_since) / 1.0)
            tx, ty = self.wand_tip()
            r = int(10 + 22 * k + 3 * math.sin(now * 20))
            glow = pygame.Surface((r * 4, r * 4), pygame.SRCALPHA)
            c = PURPLE if core.gauges.stamina.value >= POWER_COST else GOLD
            pygame.draw.circle(glow, (*c, 90), (r * 2, r * 2), r * 2)
            pygame.draw.circle(glow, (*c, 200), (r * 2, r * 2), r)
            screen.blit(glow, (tx - r * 2 + off[0], ty - r * 2 + off[1]))
            if random.random() < 0.5:
                a = random.uniform(0, 6.28)
                w.effects.append(Particle((tx + math.cos(a) * 60, ty + math.sin(a) * 60),
                                          (-math.cos(a) * 160, -math.sin(a) * 160), 0.35, c, 4))
        else:
            self.charge_since = None

    def draw_enemy(self, screen, off):
        self.draw_sprite_enemy(screen, off, self.assets)

    # ---------------------------------------------------------------- events
    def on_event(self, ev):
        w = self.w
        name, val = ev
        now = w.t
        if name == "encounter":
            w.effects += [StripeWipe(), ScreenFlash((255, 255, 255), 0.35, 200)]
        elif name == "enemy_hit":
            power = w.core.encounters.last_hit_power
            w.cast_until = now + 0.35
            dmg = 2 if power else 1
            sprite = self.assets.get("spell_power" if power else "spell_bolt", now)

            def hit(pos, pw, dmg=dmg):
                w.effects += burst(pos, PURPLE if pw else GOLD, n=34 if pw else 20, speed=380 if pw else 260)
                w.effects.append(FloatingText((pos[0], pos[1] - 60), f"-{dmg}",
                                              (230, 150, 255) if pw else (255, 90, 90), w.f_big))
                w.enemy_flash_until = w.t + 0.18
                w.shake = max(w.shake, 0.25 if pw else 0.12)
            w.effects.append(SpellBolt(self.wand_tip(), self.enemy_center(), power, hit, sprite,
                                       duration=0.32 if power else 0.24))
            if power:
                w.effects.append(FloatingText((self.player_pos[0], self.player_pos[1] - 260), self.texts["power_popup"],
                                              PURPLE, w.f_big, 1.1, 40))
        elif name == "player_hit":
            cx, cy = self.player_pos[0], self.player_pos[1] - 100
            w.effects += [ClawSlash((cx, cy)), ScreenFlash((220, 20, 20), 0.45, 200, vignette=True),
                          FloatingText((cx, cy - 120), f"-{val // 2} Herz", (255, 80, 80), w.f_med)]
        elif name == "victory":
            if w.last_enemy_frame is not None and w.last_enemy_rect is not None:
                w.effects.append(Dissolve(w.last_enemy_frame, w.last_enemy_rect.topleft))
            w.effects += burst(self.enemy_center(), GOLD, n=40, speed=300, life=1.0)
        elif name == "rep":
            x, y = self.player_pos[0], self.player_pos[1] - 120
            w.effects += burst((x, y), PURPLE, n=14, speed=180, life=0.6, gravity=-200)
            w.effects.append(FloatingText((x, y - 90), self.texts["rep_popup"], (210, 160, 255), w.f_med))
