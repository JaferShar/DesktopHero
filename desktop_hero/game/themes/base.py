"""
game/themes/base.py – base class for all themes.

A theme only decides HOW things look and which words are used. The logic (core.py) is the same.
The world (world.py) owns the shared parts: cameras, life/water bars, spine, banners, buttons,
debug panel and the effect list. A theme draws: background, player, enemy, third HUD row, extras.
"""
import math
import random

import pygame

from modules.encounters import IDLE_HIT_AFTER, POWER_COST, STAND_UP_TIME

GROUND_Y = 615


def white_silhouette(surf):
    s = surf.copy()
    s.fill((255, 255, 255), special_flags=pygame.BLEND_RGB_MAX)
    return s


def red_tint(surf, k):
    s = surf.copy()
    s.fill((int(120 * k), 0, 0), special_flags=pygame.BLEND_RGB_ADD)
    return s


class Theme:
    key = "base"
    label = "?"
    button_color = (120, 100, 170)
    enemy_names = {"slime": "Schleim", "bat": "Fledermaus", "golem": "Golem"}
    player_pos = (260, GROUND_Y)       # midbottom of the player
    enemy_pos = (960, GROUND_Y)        # midbottom of the enemy
    wins_label = "Siege"
    texts = {
        "ambush": "{name} greift an!  Steh auf!  {left}",
        "ambush_hit": "STEH AUF!  Du wirst getroffen!",
        "fight": "Squat = Zauber!  ({reps})",
        "power_ready": "  ·  Kraftzauber bereit!",
        "victory": "SIEG!",
        "power_popup": "KRAFTZAUBER!",
        "rep_popup": "+1 Mana",
        "bad_posture": "Sitz gerade!",
        "power_label": "Kraftzauber bereit",
    }
    banner_colors = {"ambush": (255, 220, 120), "ambush_hit": (255, 90, 90),
                     "fight": (150, 255, 150), "victory": (255, 230, 120)}
    panel_fill = (10, 8, 25)
    panel_border = (120, 100, 170)
    banner_border = (200, 170, 90)

    def __init__(self, world):
        self.w = world
        self.bg = None

    # ---- texts -------------------------------------------------------------
    def title(self, kind):
        return self.enemy_names.get(kind, kind)

    def banner(self):
        w = self.w
        enc = w.core.encounters
        if enc.state == "AMBUSH" and enc.enemy:
            left = STAND_UP_TIME - (w.core.now - enc.state_since)
            if left > 0:
                return self.texts["ambush"].format(name=self.title(enc.enemy.kind), left=f"{left:.0f}"), self.banner_colors["ambush"]
            return self.texts["ambush_hit"], self.banner_colors["ambush_hit"]
        if enc.state == "FIGHT" and enc.enemy:
            if enc.shout_loaded(w.core.now):
                extra = self.texts.get("shout_ready", "  ·  Feuerball geladen!")
            else:
                extra = self.texts["power_ready"] if w.core.gauges.stamina.value >= POWER_COST else ""
            return self.texts["fight"].format(reps=enc.enemy.exercise.reps) + extra, self.banner_colors["fight"]
        if enc.state == "VICTORY":
            return self.texts["victory"], self.banner_colors["victory"]
        return None

    # ---- shared enemy logic ----------------------------------------------------
    def windup(self):
        """0..1: how close the enemy is to striking (for shaking / tension)."""
        core = self.w.core
        enc = core.encounters
        if enc.state == "FIGHT":
            left = IDLE_HIT_AFTER - (core.now - enc.last_rep_time)
            return max(0.0, min(1.0, 1 - left / 1.5)) if left < 1.5 else 0.0
        if enc.state == "AMBUSH":
            left = STAND_UP_TIME - (core.now - enc.state_since)
            return max(0.0, min(1.0, 1 - left / 1.5)) if left < 1.5 else 0.6
        return 0.0

    def draw_sprite_enemy(self, screen, off, assets, fly_kinds=("bat",)):
        """Sprite enemy with pop-in, idle, wind-up (red shaking), lunge attack, hit flash, HP bar."""
        w = self.w
        enc = w.core.encounters
        e = enc.enemy
        if e is None or enc.state == "VICTORY":
            if e is None:
                w.last_enemy_rect = None
            return
        now = w.t
        attacking = now < w.enemy_attack_until
        fr = assets.get(f"enemy_{e.kind}_{'attack' if attacking else 'idle'}", now, fps=8 if attacking else 2.5)
        if fr is None:
            return
        k = min(1.0, (now - w.enemy_appear_t) / 0.45)
        if k < 1:
            scale = (1.0 + 0.25 * math.sin(k * math.pi)) * k ** 0.5
            fr = pygame.transform.scale(fr, (max(1, int(fr.get_width() * scale)), max(1, int(fr.get_height() * scale))))
        x, y = self.enemy_pos
        if e.kind in fly_kinds:
            y -= 140 + 12 * math.sin(now * 5)
        wu = self.windup()
        if wu > 0:
            x += random.uniform(-4, 4) * wu
            fr = red_tint(fr, wu)
        if attacking:
            x -= 160 * math.sin((w.enemy_attack_until - now) / 0.35 * math.pi)
        if now < w.enemy_flash_until:
            fr = white_silhouette(fr)
        rect = fr.get_rect(midbottom=(x, y))
        screen.blit(fr, (rect.x + off[0], rect.y + off[1]))
        w.last_enemy_rect = rect
        w.last_enemy_frame = fr
        self.draw_hp_bar(screen, rect.centerx, rect.y - 30, e)

    def draw_hp_bar(self, screen, cx, y, e, fill_color=(220, 50, 60)):
        w = self.w
        bar = pygame.Rect(cx - 80, y, 160, 12)
        pygame.draw.rect(screen, (40, 30, 40), bar, border_radius=4)
        fill = bar.copy()
        fill.width = int(bar.width * max(e.hp, 0) / e.max_hp)
        pygame.draw.rect(screen, fill_color, fill, border_radius=4)
        pygame.draw.rect(screen, (230, 220, 200), bar, 2, border_radius=4)
        name = w.f_small.render(f"{self.title(e.kind)}  {max(e.hp, 0)}/{e.max_hp}", True, (255, 255, 255))
        screen.blit(name, (bar.centerx - name.get_width() // 2, bar.y - 22))

    def enemy_center(self):
        if self.w.last_enemy_rect:
            return self.w.last_enemy_rect.center
        return (self.enemy_pos[0], self.enemy_pos[1] - 80)

    # ---- to override ----------------------------------------------------------
    def update(self, dt):
        pass

    def draw_background(self, screen, off):
        screen.fill((20, 20, 30))

    def draw_player(self, screen, off):
        pass

    def draw_enemy(self, screen, off):
        pass

    def on_event(self, ev):
        pass

    def draw_row3(self, screen, x, y):
        """Third HUD row (default: mana stars)."""
        self.w.draw_icon_row(screen, "icon_mana", self.w.core.gauges.stamina.value, x, y)

    def draw_overlay(self, screen):
        """Extras above everything else (e.g. the fish list)."""
        pass

    def summary(self):
        return ""
