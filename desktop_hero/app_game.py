"""
app_game.py – Desktop Hero as a game world (pygame). main.py / main_debug.py start it.

Logic: core.py (identical for all views). Graphics: game/ (placeholders until real PNGs exist in assets/).
Keys: e=enemy  d=drank (manual)  c=calibrate posture  r=recap (radio play)  p=Feuerball (shout)  m=mute  f / F11=fullscreen  1/2/3=theme  q / Esc=quit
Touch/mouse: the 3 buttons at the bottom switch the theme (wizard / cute / fishing).
Layout: --layout auto|landscape|portrait (auto = portrait if the screen is taller than wide, e.g. a small
vertical screen next to the laptop; --portrait is short for --layout portrait).
--rotate 90|270: the screen is only physically turned (the OS still shows landscape) -> draw portrait and
turn the picture; try the other value if it is upside down.
"""
import os
import sys

import pygame

from core import DesktopHeroCore, parse_args
from game.world import H, PH, PW, W, GameWorld
from recap import Recap


def run(debug=False, argv=None):
    args = parse_args(argv)
    core = DesktopHeroCore(args)
    print("Desktop Hero" + (" [DEBUG]" if debug else ""))
    for role, src in core.roles.items():
        print(f"  {role:6s} -> {src}")
    print("  Tasten: e=Gegner  d=getrunken  c=Haltung kalibrieren  r=Rückblick  p=Feuerball  m=stumm  f=Vollbild  1/2/3=Theme  q=Ende")

    pygame.mixer.pre_init(44100, -16, 2, 512)                 # small buffer -> sound effects without lag
    pygame.init()
    flags = pygame.SCALED | pygame.RESIZABLE
    if args.fullscreen:
        flags |= pygame.FULLSCREEN
    rotate = args.rotate
    portrait = bool(rotate) or want_portrait(args)        # --rotate: screen only physically turned
    size = (PW, PH) if portrait else (W, H)
    win_size = (size[1], size[0]) if rotate else size
    print(f"  Layout: {'portrait' if portrait else 'landscape'} {size[0]}x{size[1]}"
          + (f", gedreht um {rotate}°" if rotate else ""))
    try:
        window = pygame.display.set_mode(win_size, flags, display=args.display)
    except (TypeError, pygame.error):
        window = pygame.display.set_mode(win_size, flags)
    screen = pygame.Surface(size) if rotate else window      # rotate: draw upright, turn when presenting
    view = View(window, screen, rotate)
    pygame.display.set_caption("Desktop Hero" + (" [DEBUG]" if debug else ""))
    import voice as voice_mod
    world = GameWorld(screen, core, debug, theme=args.theme, on_theme_change=voice_mod.set_theme,
                      portrait=portrait)
    core.listeners.append(world.on_event)
    recap = Recap(core.voice)
    world.recap = recap
    print(f"  Theme: {world.theme.key} ({world.theme.summary()})")
    clock = pygame.time.Clock()

    max_frames = int(os.environ.get("DH_MAX_FRAMES", "0"))     # for automated tests only
    frames = 0
    try:
        running = True
        while running:
            for event in pygame.event.get():
                if event.type == pygame.QUIT:
                    running = False
                elif event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
                    world.handle_click(view.to_world(event.pos))   # touch screens usually send this too
                elif event.type == pygame.FINGERDOWN:
                    world.handle_click(view.to_world((event.x * window.get_width(), event.y * window.get_height())))
                elif event.type == pygame.KEYDOWN:
                    k = event.key
                    if k in (pygame.K_q, pygame.K_ESCAPE):
                        running = False
                    elif k == pygame.K_e:
                        core.trigger_encounter()
                    elif k == pygame.K_d:
                        core.manual_drink()
                    elif k == pygame.K_c:
                        core.calibrate()
                    elif k == pygame.K_m:
                        core.toggle_voice()
                    elif k == pygame.K_p:
                        core.shout_power()
                    elif k == pygame.K_r:
                        if recap.busy():
                            recap.stop()
                        else:
                            recap.start(core.stats.as_dict(world.catches), world.theme.key)
                    elif k in (pygame.K_f, pygame.K_F11):
                        pygame.display.toggle_fullscreen()
                    elif k in (pygame.K_1, pygame.K_2, pygame.K_3):
                        world.set_theme(["wizard", "cute", "fishing"][k - pygame.K_1])
            core.step()
            dt = clock.tick(60) / 1000.0
            world.update(dt)
            world.draw(clock.get_fps())
            view.present()
            frames += 1
            if max_frames and frames >= max_frames:
                running = False
        if not max_frames and not args.no_recap and core.voice.enabled and core.stats.has_activity():
            exit_recap(view, world, core, recap, clock)
    finally:
        core.close()
        pygame.quit()


class View:
    """Puts the drawn frame on the window. With --rotate the upright portrait frame is turned by 90/270
    degrees (for a screen that is only physically turned), and clicks are mapped back."""
    def __init__(self, window, canvas, rotate=0):
        self.window, self.canvas, self.rotate = window, canvas, rotate

    def present(self):
        if self.rotate:
            self.window.blit(pygame.transform.rotate(self.canvas, self.rotate), (0, 0))
        pygame.display.flip()

    def to_world(self, pos):
        u, v = pos
        cw, ch = self.canvas.get_size()
        if self.rotate == 90:                                # turned counter-clockwise
            return (cw - 1 - v, u)
        if self.rotate == 270:                               # turned clockwise
            return (v, ch - 1 - u)
        return (u, v)


def want_portrait(args):
    """--layout portrait/landscape, or auto: portrait if the chosen screen is taller than wide."""
    if args.layout != "auto":
        return args.layout == "portrait"
    try:
        sizes = pygame.display.get_desktop_sizes()
        w, h = sizes[args.display] if args.display < len(sizes) else sizes[0]
        return h > w
    except (AttributeError, IndexError, pygame.error):
        return False


def exit_recap(view, world, core, recap, clock):
    """At the end: play the recap; the window stays open with the banner. Any key / closing = skip."""
    if not recap.busy():
        recap.start(core.stats.as_dict(world.catches), world.theme.key)
    pygame.time.wait(100)
    while recap.busy():
        for event in pygame.event.get():
            if event.type in (pygame.QUIT, pygame.KEYDOWN):
                recap.stop()
                return
        world.update(clock.tick(30) / 1000.0)
        world.draw()
        view.present()


if __name__ == "__main__":
    run(debug="--debug" in sys.argv, argv=[a for a in sys.argv[1:] if a != "--debug"])
