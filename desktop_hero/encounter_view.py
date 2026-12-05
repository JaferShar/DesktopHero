"""
encounter_view.py – draws the encounter: enemy, enemy HP, banner, hit effects.
"""
import cv2

from sprites import draw_sprite, sprite_size

SCALE = 7
FONT = cv2.FONT_HERSHEY_DUPLEX


def _banner(frame, text, color):
    h, w = frame.shape[:2]
    (tw, th), _ = cv2.getTextSize(text, FONT, 0.9, 2)
    x = (w - tw) // 2
    cv2.rectangle(frame, (x - 12, 12), (x + tw + 12, 24 + th + 12), (20, 20, 20), -1)
    cv2.putText(frame, text, (x, 24 + th), FONT, 0.9, color, 2)


def draw_encounter(frame, mgr, now, stand_up_time):
    h, w = frame.shape[:2]

    # red flash when the player gets hit
    if now < mgr.player_hit_flash_until:
        overlay = frame.copy()
        overlay[:] = (0, 0, 200)
        cv2.addWeighted(overlay, 0.35, frame, 0.65, 0, frame)

    if mgr.enemy is None:
        if mgr.wins:
            cv2.putText(frame, f"Siege: {mgr.wins}", (w - 140, 30), FONT, 0.7, (255, 255, 255), 2)
        return

    e = mgr.enemy
    sw, sh = sprite_size(e.kind, SCALE)
    x, y = w - sw - 20, 120
    # enemy bobs slightly up and down
    bob = int(4 * ((now * 2) % 2 > 1))
    if mgr.state != "VICTORY":
        draw_sprite(frame, x, y + bob, e.kind, SCALE, flash=now < e.hit_flash_until)

    # enemy HP bar
    bar_w = sw
    filled = int(bar_w * max(e.hp, 0) / e.max_hp)
    cv2.rectangle(frame, (x, y - 18), (x + bar_w, y - 8), (40, 40, 40), -1)
    cv2.rectangle(frame, (x, y - 18), (x + filled, y - 8), (40, 40, 220), -1)
    label = f"{e.title} {max(e.hp, 0)}/{e.max_hp}"
    (lw, _), _ = cv2.getTextSize(label, FONT, 0.5, 1)
    cv2.putText(frame, label, (min(x, w - lw - 8), y - 24), FONT, 0.5, (255, 255, 255), 1)

    if mgr.state == "AMBUSH":
        left = stand_up_time - (now - mgr.state_since)
        if left > 0:
            _banner(frame, f"Ein {e.title} greift an! Steh auf! {left:.0f}", (40, 200, 255))
        else:
            _banner(frame, "STEH AUF! Du wirst getroffen!", (40, 40, 255))
    elif mgr.state == "FIGHT":
        ex = e.exercise
        _banner(frame, f"Kaempfe! {ex.name.upper()} = Treffer  ({ex.reps})", (80, 255, 80))
    elif mgr.state == "VICTORY":
        _banner(frame, f"SIEG! {e.title} besiegt!", (60, 230, 255))
