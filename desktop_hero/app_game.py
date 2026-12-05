"""
app_game.py – Desktop Hero as a game world (pygame). main.py / main_debug.py start it.

Logic: core.py (identical for all views). Graphics: game/ (placeholders until real PNGs exist in assets/).
Keys: e=enemy  d=drank (manual)  c=calibrate posture  r=recap (radio play)  p=Feuerball (shout)  m=mute  f / F11=fullscreen  1/2/3=theme  q / Esc=quit
Touch/mouse: the 3 buttons bottom right switch the theme (wizard / cute / fishing).
"""
import os
import sys

import pygame

from core import DesktopHeroCore, parse_args
from game.world import H, W, GameWorld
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
    try:
        screen = pygame.display.set_mode((W, H), flags, display=args.display)
    except (TypeError, pygame.error):
        screen = pygame.display.set_mode((W, H), flags)
    pygame.display.set_caption("Desktop Hero" + (" [DEBUG]" if debug else ""))
    import voice as voice_mod
    world = GameWorld(screen, core, debug, theme=args.theme, on_theme_change=voice_mod.set_theme)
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
                    world.handle_click(event.pos)           # touch screens usually send this too
                elif event.type == pygame.FINGERDOWN:
                    world.handle_click((event.x * W, event.y * H))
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
            pygame.display.flip()
            frames += 1
            if max_frames and frames >= max_frames:
                running = False
        if not max_frames and not args.no_recap and core.voice.enabled and core.stats.has_activity():
            exit_recap(screen, world, core, recap, clock)
    finally:
        core.close()
        pygame.quit()


def exit_recap(screen, world, core, recap, clock):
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
        pygame.display.flip()


if __name__ == "__main__":
    run(debug="--debug" in sys.argv, argv=[a for a in sys.argv[1:] if a != "--debug"])
