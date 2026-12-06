"""
core.py – the game logic of Desktop Hero, WITHOUT any display.

Both displays (OpenCV: app.py, game world: app_game.py) use exactly this class,
so they are guaranteed to behave identically.

Camera roles (any source: number, "oak", "reachy", phone URL, "off"):
  --front-cam   front view: squats, fights, standing up, drinking    (default: oak)
  --side-cam    side view: posture                                    (default: reachy if plugged in, else front)
  --drink-cam   optional, if drinking should use a different camera   (default: front)
The physical spine (modules/spine_servo.py, if the ESP32 is plugged in) follows the posture score;
--no-spine turns it off.
The same source for several roles is opened only ONCE.
"""
import argparse
import time

import voice as voice_mod
from camera import ThreadedCamera, find_reachy
from gauges import Gauges
from modules.encounters import EncounterManager
from modules.exercises.squat import Squat
from modules.hydration import DrinkDetector
from modules.posture import PostureChecker
from modules.stance import is_standing
from pose import PoseDetector
from recap import SessionStats


def parse_args(argv=None):
    ap = argparse.ArgumentParser(description="Desktop Hero")
    ap.add_argument("--front-cam", "--exercise-cam", dest="front_cam", default="oak",
                    help="front camera: squats/fights/drinking (e.g. oak, reachy, 0, URL)")
    ap.add_argument("--side-cam", "--posture-cam", dest="side_cam", default=None,
                    help="side camera for posture; default = reachy if plugged in, else same as --front-cam; 'off' = no posture")
    ap.add_argument("--drink-cam", default=None, help="camera for drinking (default: --front-cam)")
    ap.add_argument("--lang", default="de", choices=["de", "en"], help="voice language")
    ap.add_argument("--no-voice", action="store_true", help="start without voice")
    ap.add_argument("--mic", action="store_true", help="shout spells via microphone (ElevenLabs realtime STT)")
    ap.add_argument("--no-recap", action="store_true", help="no radio-play recap at exit (key r still works)")
    ap.add_argument("--fullscreen", action="store_true", help="start in fullscreen")
    ap.add_argument("--pip", action="store_true", help="(OpenCV version) side camera thumbnail also in normal mode")
    ap.add_argument("--theme", default="wizard", choices=["wizard", "cute", "fishing"], help="theme at start")
    ap.add_argument("--layout", default="auto", choices=["auto", "landscape", "portrait"],
                    help="screen layout; auto = portrait if the screen is taller than wide")
    ap.add_argument("--portrait", dest="layout", action="store_const", const="portrait", help="= --layout portrait")
    ap.add_argument("--rotate", type=int, default=0, choices=[0, 90, 270],
                    help="screen only physically turned: draw portrait and turn the picture (90 or 270)")
    ap.add_argument("--display", type=int, default=0, help="which screen the window opens on (0, 1, ...)")
    ap.add_argument("--no-reachy", action="store_true",
                    help="don't wake the Reachy Mini at start / put it to sleep at the end")
    ap.add_argument("--no-spine", action="store_true",
                    help="don't drive the physical spine (STS3215 servo on the Nano ESP32)")
    return ap.parse_args(argv)


class Source:
    """One camera + its own MediaPipe instance + the latest result."""

    def __init__(self, src):
        self.src = src
        self.cam = ThreadedCamera(src)
        self.pose = PoseDetector()
        self.frame_id = 0
        self.frame = None
        self.kps = None
        self.fps = 0.0
        self._t_last = time.monotonic()

    def poll(self):
        """Fetch the newest frame; run MediaPipe only on NEW frames. Returns True if new."""
        fid, frame = self.cam.latest()
        if frame is None or fid == self.frame_id:
            return False
        now = time.monotonic()
        dt = now - self._t_last
        self._t_last = now
        if dt > 0:
            self.fps = 0.9 * self.fps + 0.1 * (1.0 / dt) if self.fps else 1.0 / dt
        self.frame_id, self.frame = fid, frame
        self.kps = self.pose.detect(frame)
        return True

    def close(self):
        self.cam.release()
        self.pose.close()


class DesktopHeroCore:
    def __init__(self, args):
        self.args = args
        front = args.front_cam
        if front == "off":
            raise SystemExit("--front-cam must not be 'off' (it is the main camera).")
        side = args.side_cam
        if side is None:
            side = "reachy" if find_reachy() is not None else front
            if side == front:
                print("[camera] Reachy camera not found -> side view uses the front camera")
        drink = args.drink_cam or front
        self.roles = {"front": front, "side": side, "drink": drink}

        self.reachy = None
        if not args.no_reachy and find_reachy() is not None:     # Reachy plugged in -> wake it up
            from reachy import Reachy
            self.reachy = Reachy()
            self.reachy.wake()

        self.sources = {}
        for src in set(s for s in self.roles.values() if s != "off"):
            self.sources[src] = Source(src)
        self.front = self.sources[front]
        self.side = self.sources.get(side)
        self.drink_src = self.sources.get(drink)

        voice_mod.LANG = args.lang
        self.voice = voice_mod.Voice(enabled=not args.no_voice)
        self.gauges = Gauges()
        self.posture = PostureChecker() if self.side else None
        self.spine = None                  # physical spine: follows the posture score
        if self.posture and not getattr(args, "no_spine", False):
            from modules.spine_servo import SpineServo
            spine = SpineServo()
            self.spine = spine if spine.connected else None
        self.drink = DrinkDetector()
        self.free_squat = Squat()          # squats outside of fights -> mana
        self.last = time.monotonic()
        self.encounters = EncounterManager(self.last, self.gauges)
        self.standing = False
        self.recent = []                   # [(time string, event), ...] for the debug view
        self.listeners = []                # e.g. the game world: called with every event
        self.stats = SessionStats()        # for the recap (recap.py)
        self.mic = None
        if getattr(args, "mic", False):
            from mic import Mic
            self.mic = Mic()
        self.now = self.last

    # ------------------------------------------------------------------
    def ready(self):
        return self.front.frame is not None

    def emit(self, ev):
        stamp = time.strftime("%H:%M:%S")
        print(f"[{stamp}] EVENT {ev}")
        self.recent.append((stamp, ev))
        self.stats.on_event(ev)
        del self.recent[:-10]
        self.voice.on_event(ev)
        for fn in self.listeners:
            fn(ev)

    def step(self):
        """One pass: fetch cameras, run all modules, emit events. Returns the list of events."""
        new = {name: s.poll() for name, s in self.sources.items()}
        if not self.ready():
            return []
        now = time.monotonic()
        dt, self.last = now - self.last, now
        self.now = now
        kps = self.front.kps

        events = []
        if self.posture and new.get(self.side.src) and self.posture.update(self.side.kps, now):
            if self.posture.state == "BAD":
                events.append(("posture", "BAD"))

        self.standing = is_standing(kps)
        events += self.encounters.update(now, kps, self.standing)

        if self.encounters.state != "FIGHT" and new.get(self.front.src):
            if self.free_squat.update(kps, now):
                self.gauges.rep()
                events.append(("rep", self.free_squat.reps))

        d = self.drink_src
        if d and new.get(d.src) and self.drink.update(d.kps, d.frame, now):
            self.gauges.drink()
            events.append(("drink", self.drink.drinks))

        if self.mic:
            for cmd in self.mic.drain():
                if cmd == "power":
                    self.shout_power()
                elif cmd == "drink":
                    self.manual_drink()
        if self.spine:
            self.spine.set_score(self.posture.score)
        events += self.gauges.update(dt, posture_score=self.posture.score if self.posture else None)
        self.stats.sample(self.posture.score if self.posture else None, dt)
        for ev in events:
            self.emit(ev)
        return events

    # --- keys ------------------------------------------------------------
    def trigger_encounter(self):
        for ev in self.encounters.trigger(time.monotonic()):
            self.emit(ev)

    def shout_power(self):
        """'Feuerball!' (microphone) or key p."""
        if self.encounters.shout(time.monotonic()):
            self.emit(("shout", "power"))
        else:
            print("Feuerball only works in a fight")

    def manual_drink(self):
        self.gauges.drink()
        self.emit(("drink", "manual"))

    def calibrate(self):
        ok = bool(self.posture and self.posture.calibrate())
        print("Posture calibrated" if ok else "Calibration not possible")
        return ok

    def toggle_voice(self):
        self.voice.enabled = not self.voice.enabled

    def charging(self):
        """True while the player is in the 'down' phase of a squat during a fight (wand charges)."""
        e = self.encounters
        return bool(e.enemy and e.state == "FIGHT" and e.enemy.exercise.stage == "down")

    def current_exercise(self):
        e = self.encounters
        return e.enemy.exercise if (e.enemy and e.state == "FIGHT") else self.free_squat

    def close(self):
        if self.spine:
            self.spine.close()             # back to straight
        if self.mic:
            self.mic.close()
        for s in self.sources.values():
            s.close()
        if self.reachy:
            self.reachy.sleep()
