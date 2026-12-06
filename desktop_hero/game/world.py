"""
game/world.py – the game world (pygame) with switchable themes.

Two layouts:
  landscape (1280x720) – the original: HUD, spine and cameras are drawn on top of the scene
  portrait  (720x1280) – for a small vertical screen: the scene (still drawn at 1280x720 into its own
                         buffer) sits in the middle, the HUD is above it, cameras/spine/buttons below it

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

W, H = 1280, 720                 # the scene is always drawn at this size
PW, PH = 720, 1280               # portrait screen
SCENE_CROP = (80, 0, 1120, 720)  # part of the scene shown in portrait (player ... enemy)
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


def make_layout(portrait):
    """Where the shared UI parts go. All rects are in screen coordinates."""
    R = pygame.Rect
    if not portrait:
        return {
            "size": (W, H), "hud": R(12, 12, 340, 112), "spine": R(12, 136, 150, 300),
            "cams": [R(W - 20 - 2 * CAM_W - 12, 20, CAM_W, CAM_H), R(W - 20 - CAM_W, 20, CAM_W, CAM_H)],
            "wins": (W - 20, 20 + CAM_H + 10), "mute": (W - 20, 20 + CAM_H + 36),
            "overlay": R(12, 452, 230, 150), "banner_y": 262, "recap_y": 170,
            "debug": R(8, GROUND_Y + 4, W - 12 - 3 * (BTN_W + BTN_GAP) - 16, H - GROUND_Y - 8), "debug_cols": 2,
        }
    sh = round(PW * SCENE_CROP[3] / SCENE_CROP[2])           # 463
    scene = R(0, 150, PW, sh)
    cam_y = scene.bottom + 12
    cw = (PW - 36) // 2
    ch = cw * 3 // 4
    low = cam_y + ch + 12
    return {
        "size": (PW, PH), "hud": R(12, 12, 340, 112), "scene": scene,
        "cams": [R(12, cam_y, cw, ch), R(24 + cw, cam_y, cw, ch)],
        "spine": R(12, low, 150, 300), "overlay": R(176, low, PW - 188, 150),
        "hud2": R(364, 12, PW - 376, 112), "wins": (PW - 26, 24), "mute": (PW - 26, 56), "banner_y": scene.y + 18, "recap_y": scene.bottom - 70,
        "debug": R(176, low + 158, PW - 188, 300 - 158), "debug_cols": 2,
    }


def _cv_to_surface(frame, size):
    small = cv2.resize(frame, size)
    rgb = cv2.cvtColor(small, cv2.COLOR_BGR2RGB)
    return pygame.image.frombuffer(rgb.tobytes(), size, "RGB")


class GameWorld:
    def __init__(self, screen, core, debug=False, theme="wizard", on_theme_change=None, portrait=False):
        self.screen = screen
        self.portrait = portrait
        self.layout = make_layout(portrait)
        self.size = self.layout["size"]
        self.scene = pygame.Surface((W, H)) if portrait else None   # portrait: the scene is drawn here first
        self._backdrops = {}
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
        sw, sh = self.size
        if self.portrait:                                    # centered at the bottom
            x0 = (sw - (len(THEMES) * (BTN_W + BTN_GAP) - BTN_GAP)) // 2
        else:
            x0 = sw - 12 - len(THEMES) * (BTN_W + BTN_GAP) + BTN_GAP
        return [(pygame.Rect(x0 + i * (BTN_W + BTN_GAP), sh - BTN_H - 10, BTN_W, BTN_H), cls) for i, cls in enumerate(THEMES)]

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

    def _gold(self):
        """Gold-ish highlight text that stays readable on the light cute background."""
        return (200, 100, 150) if self.theme.key == "cute" else (255, 225, 150)

    def draw_icon_row(self, screen, icon, value, x, y, assets=None):
        assets = assets or self.icons
        points = int(round(value))
        for i in range(MAX_POINTS // 2):
            fill = max(0, min(2, points - 2 * i))
            fr = assets.frame(icon, {2: 0, 1: 1, 0: 2}[fill])
            screen.blit(fr, (x + i * (fr.get_width() + 4), y))

    def draw_banner(self, screen, text, color, y=None):
        y = self.layout["banner_y"] if y is None else y
        sw = self.size[0]
        pad = 16
        surf = self.f_big.render(text, True, color)
        if surf.get_width() > sw - 2 * pad - 16:             # too wide (portrait) -> smaller font
            surf = self.f_med.render(text, True, color)
        rect = pygame.Rect(sw // 2 - surf.get_width() // 2 - pad, y - pad, surf.get_width() + 2 * pad, surf.get_height() + 2 * pad)
        layer = pygame.Surface(rect.size, pygame.SRCALPHA)
        fill = (255, 245, 252, 225) if self.theme.key == "cute" else (15, 10, 30, 210)
        layer.fill(fill)
        screen.blit(layer, rect.topleft)
        pygame.draw.rect(screen, self.theme.banner_border, rect, 3, border_radius=8)
        screen.blit(surf, (rect.x + pad, rect.y + pad))

    def draw_hud(self, screen):
        g = self.core.gauges
        r = self.layout["hud"]
        self.panel(screen, r)
        if self.portrait:                                    # right panel: wins, STUMM, power ready
            self.panel(screen, self.layout["hud2"])
        self.draw_icon_row(screen, "icon_heart", g.life.value, r.x + 12, r.y + 10)
        self.draw_icon_row(screen, "icon_water", g.food.value, r.x + 12, r.y + 44)
        self.theme.draw_row3(screen, r.x + 12, r.y + 78)
        if g.stamina.value >= POWER_COST and self.core.encounters.state == "FIGHT":
            pygame.draw.rect(screen, (255, 210, 120), (r.x + 4, r.y + 74, r.width - 10, 34), 2, border_radius=6)
            t = self.f_small.render(self.theme.texts["power_label"], True, self._gold())
            if self.portrait:                                # right of the panel, the scene starts below it
                r2 = self.layout["hud2"]
                screen.blit(t, (r2.right - 12 - t.get_width(), r2.bottom - t.get_height() - 10))
            else:
                screen.blit(t, (r.right - 6 - t.get_width(), r.bottom + 2))

    def draw_spine(self, screen):
        p = self.core.posture
        rect = self.layout["spine"]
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
        slots = [("SEITE · Haltung", core.side), ("FRONT · Übungen", core.front)]
        for (label, src), rect in zip(slots, self.layout["cams"]):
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
                screen.blit(_cv_to_surface(frame, rect.size), rect.topleft)
            pygame.draw.rect(screen, self.theme.banner_border, rect, 2, border_radius=4)
            tag = self.f_small.render(label, True, WHITE)
            bg = pygame.Surface((tag.get_width() + 10, tag.get_height() + 4), pygame.SRCALPHA)
            bg.fill((0, 0, 0, 160))
            screen.blit(bg, (rect.x + 4, rect.bottom - tag.get_height() - 8))
            screen.blit(tag, (rect.x + 9, rect.bottom - tag.get_height() - 6))
        enc = core.encounters
        if enc.wins:
            t = self.f_med.render(f"{self.theme.wins_label}: {enc.wins}", True, self._gold())
            right, y = self.layout["wins"]
            screen.blit(t, (right - t.get_width(), y))

    def draw_debug(self, screen, render_fps):
        core = self.core
        lines = debug_lines({
            "posture": core.posture, "posture_src": core.roles["side"], "drink": core.drink,
            "encounters": core.encounters, "free_exercise": core.free_squat, "standing": core.standing,
            "gauges": core.gauges, "fps_front": core.front.fps,
            "fps_side": core.side.fps if core.side else 0.0, "recent_events": core.recent,
            "spine": core.spine,
        })
        lines.append((f"Render {render_fps:4.1f} FPS | Theme {self.theme.key}: {self.theme.summary()}", (160, 160, 160)))
        rect = self.layout["debug"]
        layer = pygame.Surface(rect.size, pygame.SRCALPHA)
        layer.fill((10, 8, 25, 215))
        screen.blit(layer, rect.topleft)
        cols = self.layout["debug_cols"]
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
        ready = self.core.ready()
        scene = self.scene if self.portrait else screen
        self.theme.draw_background(scene, off)
        if self.portrait:
            screen.blit(self._backdrop(), (0, 0))
        if ready:
            self.theme.draw_enemy(scene, off)
            self.theme.draw_player(scene, off)
            for fx in self.effects:
                fx.draw(scene, off)
        if self.portrait:
            self._blit_scene()
        if not ready:
            t = self.f_big.render("Kamera startet …", True, WHITE)
            screen.blit(t, (self.size[0] // 2 - t.get_width() // 2, self.size[1] // 2))
            self.draw_buttons(screen)
            return
        banner = self.theme.banner()
        if banner:
            self.draw_banner(screen, *banner)
        p = self.core.posture
        if p and p.state == "BAD" and not self.debug:
            t = self.f_med.render(self.theme.texts["bad_posture"], True, (255, 110, 110))
            if self.portrait:
                sr = self.layout["scene"]
                screen.blit(t, (sr.centerx - t.get_width() // 2, sr.bottom - t.get_height() - 10))
            else:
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
            self.draw_banner(screen, msg, (255, 230, 150), y=self.layout["recap_y"])
        if not self.core.voice.enabled:
            t = self.f_small.render("STUMM", True, (255, 90, 90))
            right, y = self.layout["mute"]
            screen.blit(t, (right - t.get_width(), y))

    # ------------------------------------------------------------------ portrait helpers
    def _blit_scene(self):
        """Cut the action part out of the 1280x720 scene and scale it into the scene slot."""
        dst = self.layout["scene"]
        part = self.scene.subsurface(pygame.Rect(SCENE_CROP))
        self.screen.blit(pygame.transform.smoothscale(part, dst.size), dst.topleft)
        pygame.draw.rect(self.screen, self.theme.banner_border, dst.inflate(0, 2), 2)

    def _backdrop(self):
        """Full-screen background around the scene: the theme's background, stretched and darkened (cached)."""
        key = self.theme.key
        if key not in self._backdrops:
            sw, sh = self.size
            src = self.scene.subsurface(pygame.Rect(SCENE_CROP))
            k = sh / src.get_height()
            big = pygame.transform.smoothscale(src, (int(src.get_width() * k), sh))
            bd = pygame.Surface((sw, sh))
            bd.blit(big, ((sw - big.get_width()) // 2, 0))
            shade = pygame.Surface((sw, sh), pygame.SRCALPHA)
            shade.fill((255, 255, 255, 90) if key == "cute" else (0, 0, 0, 120))
            bd.blit(shade, (0, 0))
            self._backdrops[key] = bd
        return self._backdrops[key]
