"""
reachy.py – wake the Reachy Mini (Lite, USB) at game start, put it to sleep at the end.

  python reachy.py wake     start the daemon if needed, motors on, wake up (head moves!)
  python reachy.py sleep    go to sleep, motors off
  python reachy.py status   is the daemon there, are the motors on?

The Reachy SDK lives in its own conda env (`reachy`, see README) so it can't break mediapipe/depthai.
The game only talks to the daemon over HTTP (localhost:8000), so nothing extra is needed in `desktopHero`.

The daemon is started with --no-media: camera, microphone and speaker stay with the game.
Not plugged in / daemon won't start -> message, game keeps running.
"""
import json
import os
import subprocess
import sys
import time
import urllib.request

URL = os.environ.get("DH_REACHY_URL", "http://localhost:8000")
DAEMON = os.environ.get("DH_REACHY_DAEMON",
                        os.path.expanduser("~/miniforge3/envs/reachy/bin/reachy-mini-daemon"))
DAEMON_ARGS = ["--no-media", "--no-wake-up-on-start", "--no-goto-sleep-on-stop", "--no-nfc", "--headless"]
START_TIMEOUT = 30      # s until the daemon answers
MOVE_TIME = 3.0         # s the wake-up / sleep move takes (roughly)


def _call(path, post=False, timeout=3):
    req = urllib.request.Request(URL + path, method="POST" if post else "GET")
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read() or "null")


def status():
    """Daemon status dict, or None if no daemon answers."""
    try:
        return _call("/api/daemon/status")
    except Exception:
        return None


def _ready(s):
    """True if the daemon is up AND talks to the motors."""
    b = (s or {}).get("backend_status") or {}
    return bool(s) and s.get("state") == "running" and b.get("ready") and not b.get("error")


class Reachy:
    def __init__(self):
        self._proc = None       # only set if WE started the daemon
        self.awake = False

    def _wait_ready(self):
        t = time.time()
        while time.time() - t < START_TIMEOUT:
            if self._proc and self._proc.poll() is not None:
                print("[reachy] daemon stopped right away (see .reachy_daemon.log) -> no Reachy movement")
                self._proc = None
                return False
            if _ready(status()):
                return True
            time.sleep(0.5)
        s = status()
        err = s and (s.get("error") or (s.get("backend_status") or {}).get("error"))
        print(f"[reachy] motors not ready ({err or 'timeout'}) -> check power supply / USB; no Reachy movement")
        return False

    def _ensure_daemon(self):
        s = status()
        if _ready(s):
            return True
        if s:
            # daemon answers, but its motor backend is down (e.g. power was off) -> restart the backend
            print("[reachy] daemon is there but the motors are not connected -> reconnecting ...")
            try:
                _call("/api/daemon/start?wake_up=false", post=True)
            except Exception as e:
                print(f"[reachy] reconnect failed: {e}")
                return False
            return self._wait_ready()
        if not os.path.exists(DAEMON):
            print(f"[reachy] daemon not found ({DAEMON}) -> no Reachy movement")
            return False
        print("[reachy] starting daemon ...")
        log = open(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".reachy_daemon.log"), "w")
        self._proc = subprocess.Popen([DAEMON] + DAEMON_ARGS, stdout=log, stderr=subprocess.STDOUT)
        return self._wait_ready()

    def wake(self):
        """Motors on + wake-up move. True if it worked."""
        try:
            if not self._ensure_daemon():
                return False
            _call("/api/motors/set_mode/enabled", post=True)
            _call("/api/move/play/wake_up", post=True)
            self.awake = True
            print("[reachy] awake")
            return True
        except Exception as e:
            print(f"[reachy] wake failed: {e}")
            return False

    def sleep(self):
        """Sleep move, motors off, and stop the daemon if we started it."""
        try:
            if _ready(status()):
                _call("/api/move/play/goto_sleep", post=True)
                time.sleep(MOVE_TIME)
                _call("/api/motors/set_mode/disabled", post=True)
                print("[reachy] asleep")
        except Exception as e:
            print(f"[reachy] sleep failed: {e}")
        self.awake = False
        if self._proc:
            self._proc.terminate()
            try:
                self._proc.wait(timeout=10)
            except subprocess.TimeoutExpired:
                self._proc.kill()
            self._proc = None


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else "status"
    if cmd == "wake":
        r = Reachy()
        r.wake()
        r._proc = None          # keep the daemon running after this script ends
    elif cmd == "sleep":
        Reachy().sleep()
    else:
        s = status()
        b = (s or {}).get("backend_status") or {}
        print("no daemon" if not s else
              f"daemon {s.get('state')}, motors {b.get('motor_control_mode')}, "
              f"{'ready' if _ready(s) else 'NOT ready: ' + str(s.get('error') or b.get('error'))}")
