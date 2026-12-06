"""
app.py – the SIMPLE OpenCV view (camera image + overlays). Fallback for the game world.

main_cv.py / main_cv_debug.py start it. The logic is in core.py and is identical to the
game world (app_game.py).
"""
import time

import cv2

from core import DesktopHeroCore, parse_args
from debug_view import draw_debug_panel, draw_drink_debug, picture_in_picture
from encounter_view import draw_encounter
from hud import draw_hud, draw_posture_bar
from modules.encounters import STAND_UP_TIME
from pose import draw_skeleton

KEYS_HELP = "e=Gegner  d=getrunken  c=Haltung kalibrieren  m=stumm  f=Vollbild  q=Ende"


def run(debug=False, argv=None):
    args = parse_args(argv)
    core = DesktopHeroCore(args)
    print("Desktop Hero (OpenCV)" + (" [DEBUG]" if debug else ""))
    for role, src in core.roles.items():
        print(f"  {role:6s} -> {src}")
    print("  Tasten: " + KEYS_HELP)

    win = "Desktop Hero" + (" [DEBUG]" if debug else "")
    cv2.namedWindow(win, cv2.WINDOW_NORMAL)
    fullscreen = args.fullscreen
    if fullscreen:
        cv2.setWindowProperty(win, cv2.WND_PROP_FULLSCREEN, cv2.WINDOW_FULLSCREEN)

    try:
        while True:
            core.step()
            if not core.ready():
                time.sleep(0.01)
                if cv2.waitKey(1) & 0xFF == ord("q"):
                    break
                continue
            now = core.now
            front, side, posture = core.front, core.side, core.posture

            view = front.frame.copy()
            if debug:
                draw_skeleton(view, front.kps)
                if core.drink_src is front:
                    draw_drink_debug(view, core.drink, now)
            draw_encounter(view, core.encounters, now, STAND_UP_TIME)
            draw_hud(view, core.gauges)
            if posture:
                draw_posture_bar(view, posture.score)
            if posture and posture.state == "BAD" and not debug:
                h, w = view.shape[:2]
                cv2.putText(view, "Sitz gerade!", (w // 2 - 80, h - 20),
                            cv2.FONT_HERSHEY_DUPLEX, 0.9, (0, 0, 255), 2)
            if side and side is not front and (debug or args.pip) and side.frame is not None:
                thumb = side.frame.copy()
                if debug:
                    draw_skeleton(thumb, side.kps)
                picture_in_picture(view, thumb, f"Haltung: {posture.state}")
            if debug:
                draw_debug_panel(view, {
                    "posture": posture, "posture_src": core.roles["side"],
                    "drink": core.drink, "encounters": core.encounters, "free_exercise": core.free_squat,
                    "standing": core.standing, "gauges": core.gauges,
                    "fps_front": front.fps, "fps_side": side.fps if side else 0.0,
                    "recent_events": core.recent, "spine": core.spine,
                })
            if not core.voice.enabled:
                cv2.putText(view, "STUMM", (view.shape[1] - 90, 22),
                            cv2.FONT_HERSHEY_SIMPLEX, 0.6, (0, 0, 255), 2)

            cv2.imshow(win, view)
            key = cv2.waitKey(1) & 0xFF
            if key == ord("q"):
                break
            if key == ord("e"):
                core.trigger_encounter()
            if key == ord("d"):
                core.manual_drink()
            if key == ord("c"):
                core.calibrate()
            if key == ord("m"):
                core.toggle_voice()
            if key == ord("f"):
                fullscreen = not fullscreen
                cv2.setWindowProperty(win, cv2.WND_PROP_FULLSCREEN,
                                      cv2.WINDOW_FULLSCREEN if fullscreen else cv2.WINDOW_NORMAL)
    finally:
        core.close()
        cv2.destroyAllWindows()
