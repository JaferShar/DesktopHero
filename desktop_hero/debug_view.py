"""
debug_view.py – everything you only see in the DEBUG version.

  - Skeleton on both cameras
  - Posture: state, neck/torso angle vs. limit, which body side
  - Drinking: hand-mouth value, every cup/bottle box from YOLO (blue = at the mouth), progress bar
  - Squats: knee angle, phase, reps; stance (standing / sitting)
  - Encounter state, FPS of each camera, the last events
"""
import cv2

FONT = cv2.FONT_HERSHEY_SIMPLEX
WHITE = (255, 255, 255)
GREEN = (0, 220, 0)
RED = (0, 0, 255)
GREY = (160, 160, 160)
BLUE = (230, 160, 40)
POSTURE_COLORS = {"GOOD": GREEN, "BAD": RED, "UNKNOWN": GREY}


def _panel(frame, x, y, lines, scale=0.5):
    """Semi-transparent text box, lines = [(text, color), ...]."""
    if not lines:
        return
    h_line = int(22 * scale / 0.5)
    w = max(cv2.getTextSize(t, FONT, scale, 1)[0][0] for t, _ in lines) + 14
    h = h_line * len(lines) + 8
    overlay = frame.copy()
    cv2.rectangle(overlay, (x, y), (x + w, y + h), (20, 20, 20), -1)
    cv2.addWeighted(overlay, 0.6, frame, 0.4, 0, frame)
    for i, (text, color) in enumerate(lines):
        cv2.putText(frame, text, (x + 7, y + h_line * (i + 1)), FONT, scale, color, 1, cv2.LINE_AA)


def draw_drink_debug(frame, drink, now):
    for name, conf, (x1, y1, x2, y2), at_mouth in drink.debug_boxes:
        color = BLUE if at_mouth else GREY
        cv2.rectangle(frame, (x1, y1), (x2, y2), color, 3 if at_mouth else 1)
        cv2.putText(frame, f"{name} {conf:.2f}", (x1, max(14, y1 - 5)), FONT, 0.5, color, 2)
    p = drink.progress(now)
    if p > 0:
        cv2.rectangle(frame, (10, 8), (210, 18), (60, 60, 60), -1)
        cv2.rectangle(frame, (10, 8), (10 + int(200 * p), 18), BLUE, -1)


def debug_lines(state):
    """state = dict with everything the app knows right now -> list of (text, color)."""
    lines = []
    p = state["posture"]
    if p is not None:
        sc = "-" if p.score is None else f"{p.score:.2f}"
        lines.append((f"Haltung: {p.state}  Score {sc}  [{state['posture_src']}]", POSTURE_COLORS[p.state]))
        if p.neck is not None:
            lines.append((f"  neck {p.neck:4.1f} (gut<={p.neck_good:.0f}, 0 bei {p.neck_max:.0f})  "
                          f"torso {p.torso:4.1f} (gut<={p.torso_good:.0f}, 0 bei {p.torso_max:.0f})  ({p.side})", WHITE))
    else:
        lines.append(("Haltung: aus (keine Kamera)", GREY))
    spine = state.get("spine")
    if spine is not None:
        lines.append((f"Spine (Servo): flex {spine.flex:.2f}", GREEN))
    elif p is not None:
        lines.append(("Spine (Servo): nicht verbunden", GREY))

    d = state["drink"]
    ratio = "-" if d.ratio is None else f"{d.ratio:.2f}"
    near = d.ratio is not None and d.ratio < d.near_ratio
    lines.append((f"Trinken: Hand-Mund {ratio} (<{d.near_ratio})  Gefaess am Mund: "
                  f"{'JA' if d.object_seen else 'nein'}  #{d.drinks}", GREEN if near else WHITE))

    enc = state["encounters"]
    ex = enc.enemy.exercise if (enc.enemy and enc.state == "FIGHT") else state["free_exercise"]
    angle = "-" if ex.angle is None else f"{ex.angle:.0f}"
    lines.append((f"{ex.name}: Knie {angle}  Phase {ex.stage}  Reps {ex.reps}", WHITE))
    lines.append((f"Stand: {'STEHT' if state['standing'] else 'sitzt'}   Begegnung: {enc.state}", WHITE))

    g = state["gauges"]
    lines.append((f"Life {g.life.value:4.1f}  Food {g.food.value:4.1f}  Stamina {g.stamina.value:4.1f}", WHITE))
    lines.append((f"FPS front {state['fps_front']:4.1f}   side {state['fps_side']:4.1f}", GREY))
    for t, ev in state["recent_events"][-4:]:
        lines.append((f"{t} {ev}", BLUE))
    return lines


def draw_debug_panel(frame, state):
    _panel(frame, 8, 70, debug_lines(state))


def picture_in_picture(frame, small, label, scale=0.33, margin=10):
    """Small image of the side camera in the top-right corner."""
    if small is None:
        return
    h, w = frame.shape[:2]
    sw = int(w * scale)
    sh = int(small.shape[0] * sw / small.shape[1])
    thumb = cv2.resize(small, (sw, sh))
    x, y = w - sw - margin, h - sh - margin
    frame[y:y + sh, x:x + sw] = thumb
    cv2.rectangle(frame, (x, y), (x + sw, y + sh), WHITE, 1)
    cv2.putText(frame, label, (x + 5, y + 16), FONT, 0.45, WHITE, 1, cv2.LINE_AA)
