"""
game/world.py – the game world (pygame, 1280x720) with switchable themes.

Shared (same in every theme):
  top left    : life (hearts) + water (drops) + 3rd row from the theme (mana / glitter / fish caught)
  below       : the spine (posture score 0..1)
  top right   : two camera thumbnails: SIDE (posture) and FRONT (exercises/drinking)
  bottom right: 3 touch buttons to switch the theme
  debug mode  : skeleton/YOLO in the thumbnails + debug panel at the bottom
Per theme (game/themes/): background, player, enemy, attack animations, words, extras.
"""
import math
import random

import cv2
import pygame

from debug_view import debug_lines, draw_drink_debug
from game.assets import Assets
from game.effects import ScreenFlash, WaterWave
from game.themes import THEME_KEYS, THEMES
from gauges import MAX_POINTS
from modules.encounters import POWER_COST
from pose import draw_skeleton
from sfx import Sfx

W, H = 1280, 720
GROUND_Y = 615
CAM_W, CAM_H = 256, 192
WHITE = (255, 255, 255)
BTN_W, BTN_H, BTN_GAP = 118, 58, 8


def _font(size, bold=True):
    for name in ("dejavusans", "freesans", "arial"):
        try:
            f = pygame.font.SysFont(name, size, bold=bold)
            if f:
                return f
        except Exception:
            pass
    return pygame.font.Font(None, size + 6)


def _score_color(score):
    if score is None:
        return (120, 120, 130)
    if score < 0.5:
        t = score / 0.5
        return (220, int(40 + 180 * t), 40)
    t = (score - 0.5) / 0.5
    return (int(220 - 180 * t), 220, 40)


def _cv_to_surface(frame, size):
    small = cv2.resize(frame, size)
    rgb = cv2.cvtColor(small, cv2.COLOR_BGR2RGB)
    return pygame.image.frombuffer(rgb.tobytes(), size, "RGB")


class GameWorld:
    def __init__(self, screen, core, debug=False, theme="wizard", on_theme_change=None):
        self.screen = screen
        self.core = core
        self.debug = debug
        self.on_theme_change = on_theme_change
        self.f_tiny = _font(12, bold=False)
        self.f_small = _font(15, bold=False)
        self.f_med = _font(20)
        self.f_big = _font(34)
        self.f_huge = _font(64)
        self.icons = Assets(subdirs=("wizard", ""))          # hearts / drops / stars
        self.effects = []
        self.t = 0.0
        self.shake = 0.0
        self.cast_until = -1.0
        self.hurt_until = -1.0
        self.enemy_attack_until = -1.0
        self.enemy_flash_until = -1.0
        self.enemy_appear_t = -10.0
        self.spine_flash_until = -1.0
        self.last_enemy_rect = None
        self.last_enemy_frame = None
        self.catches = []                                    # [(name, kg)] – fishing log
        self._themes = {}
        self.theme = None
        self.buttons = []
        self.recap = None                                    # set by app_game (recap.Recap)
        self.sfx = Sfx(theme if theme in THEME_KEYS else "wizard", enabled=core.voice.enabled)
        self.set_theme(theme if theme in THEME_KEYS else "wizard")

    # ------------------------------------------------------------------ themes
    def set_theme(self, key):
        if key not in self._themes:
            cls = THEMES[THEME_KEYS.index(key)]
            self._themes[key] = cls(self)
        self.theme = self._themes[key]
        self.sfx.set_theme(key)
        self.effects = []
        self.last_enemy_rect = None
        if self.on_theme_change:
            self.on_theme_change(key)

    def _button_rects(self):
        x0 = W - 12 - len(THEMES) * (BTN_W + BTN_GAP) + BTN_GAP
        return [(pygame.Rect(x0 + i * (BTN_W + BTN_GAP), H - BTN_H - 10, BTN_W, BTN_H), cls) for i, cls in enumerate(THEMES)]

    def handle_click(self, pos):
        """Mouse/touch -> True if a theme button was hit."""
        for rect, cls in self._button_rects():
            if rect.collidepoint(pos):
                self.set_theme(cls.key)
                return True
        return False

    def draw_buttons(self, screen):
        for rect, cls in self._button_rects():
            active = self.theme.key == cls.key
            layer = pygame.Surface(rect.size, pygame.SRCALPHA)
            r, g, b = cls.button_color
            layer.fill((r, g, b, 235 if active else 140))
            screen.blit(layer, rect.topleft)
            pygame.draw.rect(screen, WHITE if active else (210, 210, 220), rect, 3 if active else 1, border_radius=10)
            icon = {"wizard": "★", "cute": "♥", "fishing": "≋"}.get(cls.key, "•")
            t1 = self.f_med.render(icon, True, WHITE)
            t2 = self.f_small.render(cls.label, True, WHITE)
            screen.blit(t1, (rect.centerx - t1.get_width() // 2, rect.y + 4))
            screen.blit(t2, (rect.centerx - t2.get_width() // 2, rect.bottom - t2.get_height() - 5))

    # ------------------------------------------------------------------ events
    def on_event(self, ev):
        name, val = ev
        now = self.t
        if name == "encounter":
            self.enemy_appear_t = now
        elif name == "player_hit":
            self.enemy_attack_until = now + 0.35
            self.hurt_until = now + 0.35
            self.shake = max(self.shake, 0.3)
        elif name == "defeat":
            self.effects.append(ScreenFlash((0, 0, 0), 1.2, 220))
        elif name == "drink":
            self.effects.append(WaterWave(self.f_huge))
        elif name == "posture" and val == "BAD":
            self.spine_flash_until = now + 1.5
        self.theme.on_event(ev)
        self.sfx.on_event(ev, power=self.core.encounters.last_hit_power)

    # ------------------------------------------------------------------ shared drawing
    def panel(self, screen, rect, alpha=170):
        th = self.theme
        layer = pygame.Surface(rect.size, pygame.SRCALPHA)
        layer.fill((*th.panel_fill, alpha))
        screen.blit(layer, rect.topleft)
        pygame.draw.rect(screen, th.panel_border, rect, 2, border_radius=6)

    def _text_color(self):
        return (90, 60, 110) if self.theme.key == "cute" else WHITE

    def draw_icon_row(self, screen, icon, value, x, y, assets=None):
        assets = assets or self.icons
        points = int(round(value))
        for i in range(MAX_POINTS // 2):
            fill = max(0, min(2, points - 2 * i))
            fr = assets.frame(icon, {2: 0, 1: 1, 0: 2}[fill])
            screen.blit(fr, (x + i * (fr.get_width() + 4), y))

    def draw_banner(self, screen, text, color, y=262):
        surf = self.f_big.render(text, True, color)
        pad = 16
        rect = pygame.Rect(W // 2 - surf.get_width() // 2 - pad, y - pad, surf.get_width() + 2 * pad, surf.get_height() + 2 * pad)
        layer = pygame.Surface(rect.size, pygame.SRCALPHA)
        fill = (255, 245, 252, 225) if self.theme.key == "cute" else (15, 10, 30, 210)
        layer.fill(fill)
        screen.blit(layer, rect.topleft)
        pygame.draw.rect(screen, self.theme.banner_border, rect, 3, border_radius=8)
        screen.blit(surf, (rect.x + pad, rect.y + pad))

    def draw_hud(self, screen):
        g = self.core.gauges
        self.panel(screen, pygame.Rect(12, 12, 340, 112))
        self.draw_icon_row(screen, "icon_heart", g.life.value, 24, 22)
        self.draw_icon_row(screen, "icon_water", g.food.value, 24, 56)
        self.theme.draw_row3(screen, 24, 90)
        if g.stamina.value >= POWER_COST and self.core.encounters.state == "FIGHT":
            pygame.draw.rect(screen, (255, 210, 120), (16, 86, 330, 34), 2, border_radius=6)
            t = self.f_small.render(self.theme.texts["power_label"], True, (255, 220, 150))
            screen.blit(t, (346 - t.get_width(), 126))

    def draw_spine(self, screen):
        p = self.core.posture
        rect = pygame.Rect(12, 136, 150, 300)
        self.panel(screen, rect)
        screen.blit(self.f_small.render("Rückgrat", True, self._text_color()), (rect.x + 10, rect.y + 6))
        score = p.score if p else None
        color = _score_color(score)
        curve = 0.0 if score is None else 1.0 - score
        n = 10
        bottom, top = rect.bottom - 52, rect.y + 62
        base_x = rect.x + 58
        flash = self.t < self.spine_flash_until and int(self.t * 8) % 2 == 0
        pts = []
        for i in range(n):
            k = i / (n - 1)
            pts.append((base_x + curve * 46 * math.sin(math.pi * k * 0.85) + curve * 30 * k ** 3,
                        bottom - (bottom - top) * k))
        pygame.draw.rect(screen, color, (base_x - 30, bottom + 6, 60, 14), border_radius=6)
        for i, (x, y) in enumerate(pts):
            wdt = 34 - i * 1.4
            pygame.draw.rect(screen, (255, 80, 80) if flash else color, (x - wdt / 2, y - 7, wdt, 13), border_radius=5)
            pygame.draw.rect(screen, (20, 20, 30), (x - wdt / 2, y - 7, wdt, 13), 1, border_radius=5)
        hx, hy = pts[-1][0] + curve * 26, pts[-1][1] - 26
        pygame.draw.circle(screen, (235, 230, 215), (int(hx), int(hy)), 19)
        pygame.draw.circle(screen, (30, 30, 40), (int(hx + 6), int(hy - 2)), 4)
        label = "aus" if p is None else ("?" if score is None else f"{int(round(score * 100))}%")
        txt = self.f_med.render(label, True, color)
        screen.blit(txt, (rect.centerx - txt.get_width() // 2, rect.bottom - 30))

    def draw_cameras(self, screen):
        core = self.core
        slots = [("SEITE · Haltung", core.side, W - 20 - 2 * CAM_W - 12),
                 ("FRONT · Übungen", core.front, W - 20 - CAM_W)]
        for label, src, x in slots:
            rect = pygame.Rect(x, 20, CAM_W, CAM_H)
            if src is None or src.frame is None:
                pygame.draw.rect(screen, (25, 20, 40), rect)
                t = self.f_small.render("aus" if src is None else "startet…", True, (160, 160, 170))
                screen.blit(t, (rect.centerx - t.get_width() // 2, rect.centery))
            else:
                frame = src.frame.copy()
                if self.debug:
                    draw_skeleton(frame, src.kps)
                    if src is core.drink_src:
                        draw_drink_debug(frame, core.drink, core.now)
                screen.blit(_cv_to_surface(frame, (CAM_W, CAM_H)), rect.topleft)
            pygame.draw.rect(screen, self.theme.banner_border, rect, 2, border_radius=4)
            tag = self.f_small.render(label, True, WHITE)
            bg = pygame.Surface((tag.get_width() + 10, tag.get_height() + 4), pygame.SRCALPHA)
            bg.fill((0, 0, 0, 160))
            screen.blit(bg, (rect.x + 4, rect.bottom - tag.get_height() - 8))
            screen.blit(tag, (rect.x + 9, rect.bottom - tag.get_height() - 6))
        enc = core.encounters
        if enc.wins:
            t = self.f_med.render(f"{self.theme.wins_label}: {enc.wins}", True, (255, 230, 150))
            screen.blit(t, (W - 20 - t.get_width(), 20 + CAM_H + 10))

    def draw_debug(self, screen, render_fps):
        core = self.core
        lines = debug_lines({
            "posture": core.posture, "posture_src": core.roles["side"], "drink": core.drink,
            "encounters": core.encounters, "free_exercise": core.free_squat, "standing": core.standing,
            "gauges": core.gauges, "fps_front": core.front.fps,
            "fps_side": core.side.fps if core.side else 0.0, "recent_events": core.recent,
        })
        lines.append((f"Render {render_fps:4.1f} FPS | Theme {self.theme.key}: {self.theme.summary()}", (160, 160, 160)))
        right = W - 12 - len(THEMES) * (BTN_W + BTN_GAP)
        rect = pygame.Rect(8, GROUND_Y + 4, right - 16, H - GROUND_Y - 8)
        layer = pygame.Surface(rect.size, pygame.SRCALPHA)
        layer.fill((10, 8, 25, 215))
        screen.blit(layer, rect.topleft)
        cols = 2
        rows = max(1, (len(lines) + cols - 1) // cols)
        line_h = min(17, (rect.height - 8) // rows)
        for i, (text, bgr) in enumerate(lines):
            col, row = divmod(i, rows)
            screen.blit(self.f_tiny.render(text, True, (bgr[2], bgr[1], bgr[0])),
                        (rect.x + 8 + col * (rect.width // cols), rect.y + 5 + row * line_h))

    # ------------------------------------------------------------------ main
    def update(self, dt):
        self.t += dt
        self.shake = max(0.0, self.shake - dt)
        self.effects = [fx for fx in self.effects if fx.update(dt)]
        self.theme.update(dt)
        self.sfx.set_enabled(self.core.voice.enabled)      # m = mute mutes effects too
        self.sfx.update()

    def draw(self, render_fps=0.0):
        screen = self.screen
        off = (random.uniform(-8, 8) * self.shake * 4, random.uniform(-8, 8) * self.shake * 4) if self.shake else (0, 0)
        self.theme.draw_background(screen, off)
        if not self.core.ready():
            t = self.f_big.render("Kamera startet …", True, WHITE)
            screen.blit(t, (W // 2 - t.get_width() // 2, H // 2))
            self.draw_buttons(screen)
            return
        self.theme.draw_enemy(screen, off)
        self.theme.draw_player(screen, off)
        for fx in self.effects:
            fx.draw(screen, off)
        banner = self.theme.banner()
        if banner:
            self.draw_banner(screen, *banner)
        p = self.core.posture
        if p and p.state == "BAD" and not self.debug:
            t = self.f_med.render(self.theme.texts["bad_posture"], True, (255, 110, 110))
            px, py = self.theme.player_pos
            screen.blit(t, (px - t.get_width() // 2 + 40, py - 250))
        self.draw_hud(screen)
        self.draw_spine(screen)
        self.theme.draw_overlay(screen)
        self.draw_cameras(screen)
        if self.debug:
            self.draw_debug(screen, render_fps)
        self.draw_buttons(screen)
        msg = self.recap.status_text() if self.recap else None
        if msg:
            self.draw_banner(screen, msg, (255, 230, 150), y=170)
        if not self.core.voice.enabled:
            t = self.f_small.render("STUMM", True, (255, 90, 90))
            screen.blit(t, (W - 20 - t.get_width(), 20 + CAM_H + 36))
