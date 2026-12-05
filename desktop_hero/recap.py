"""
recap.py – the session recap as a short radio play: mentor (theme narrator) and the spine talk about
YOUR session (squats, drinks, posture, enemies, fish). Generated live with ElevenLabs Text to Dialogue.

  python recap.py --dry          print a dialogue from example stats (free, no API call)
  python recap.py --test wizard  generate + play one from example stats (~600 credits; cute / fishing too)

In the game: key r (and at exit, unless --no-recap). Files: assets/recaps/ (same dialogue = no second payment).
If the API fails, the dialogue is printed and the game keeps running.
"""
import hashlib
import os
import shutil
import subprocess
import sys
import threading
import time

import voice as voice_mod

HERE = os.path.dirname(os.path.abspath(__file__))
RECAP_DIR = os.path.join(HERE, "assets", "recaps")
DIALOGUE_MODELS = ["eleven_v4", "eleven_v3"]


# ------------------------------------------------------------------ statistics
class SessionStats:
    """Counts the session from the game events (core.emit) + time-weighted posture score (core.step)."""

    def __init__(self):
        self.start = time.monotonic()
        self.squats = 0
        self.drinks = 0
        self.wins = 0
        self.defeats = 0
        self.player_hits = 0
        self.bad_posture = 0
        self._p_sum = 0.0
        self._p_time = 0.0

    def on_event(self, ev):
        name, val = ev
        if name in ("rep", "enemy_hit"):        # every hit in a fight is one squat too
            self.squats += 1
        elif name == "drink":
            self.drinks += 1
        elif name == "victory":
            self.wins += 1
        elif name == "defeat":
            self.defeats += 1
        elif name == "player_hit":
            self.player_hits += 1
        elif name == "posture" and val == "BAD":
            self.bad_posture += 1

    def sample(self, score, dt):
        if score is not None and 0 < dt < 1:
            self._p_sum += score * dt
            self._p_time += dt

    def posture_avg(self):
        return self._p_sum / self._p_time if self._p_time > 5 else None

    def minutes(self):
        return (time.monotonic() - self.start) / 60

    def has_activity(self):
        return bool(self.squats or self.drinks or self.wins or self.defeats or self.bad_posture
                    or self._p_time > 60)

    def as_dict(self, fish=None):
        return {"minutes": self.minutes(), "squats": self.squats, "drinks": self.drinks, "wins": self.wins,
                "defeats": self.defeats, "bad_posture": self.bad_posture, "posture_avg": self.posture_avg(),
                "fish": list(fish or [])}


# ------------------------------------------------------------------ the dialogue (German)
def _times(n):
    return {0: "kein einziges Mal", 1: "einmal", 2: "zweimal", 3: "dreimal"}.get(n, f"{n} Mal")


def _cap(t):
    return t[:1].upper() + t[1:]


def _minutes(m):
    m = int(round(m))
    if m < 1:
        return "Nicht einmal eine Minute"
    return "Eine Minute" if m == 1 else f"{m} Minuten"


def build_dialogue(s, theme):
    """-> [(speaker, text)], speaker = theme narrator or 'spine'. Kept short (< ~45 s)."""
    M, S = theme, "spine"
    lines = []
    intro = {
        "wizard": "So, junger Held, Zeit für einen Rückblick. {t} hast du heute am Schreibtisch gekämpft.",
        "cute": "[excited] Juhu, Rückblick-Zeit! {t} waren wir heute zusammen!",
        "fishing": "So, mein Junge. {t} saßen wir heute zusammen am See.",
    }[theme]
    lines.append((M, intro.format(t=_minutes(s["minutes"]))))
    lines.append((S, "[sighs] Und mich fragt mal wieder keiner."))

    n = s["squats"]
    if n >= 20:
        praise = {"wizard": "Deine Beine sind stärker als jeder Zauberstab.",
                  "cute": "Deine Beine glitzern ja richtig!",
                  "fishing": "So viel Kraft hatte am See noch keiner."}[theme]
        lines.append((M, f"[excited] {n} Kniebeugen! {praise}"))
    elif n >= 1:
        word = "eine Kniebeuge" if n == 1 else f"{n} Kniebeugen"
        lines.append((M, f"{_cap(word)}. Das ist ein Anfang, aber da geht noch mehr."))
    else:
        lines.append((M, "[sighs] Keine einzige Kniebeuge. Nicht eine."))

    if theme == "fishing":
        fish = s.get("fish") or []
        if fish:
            name, kg = max(fish, key=lambda f: f[1])
            kg_txt = f"{kg:.1f}".replace(".", ",")
            count = "einen Fisch" if len(fish) == 1 else f"{len(fish)} Fische"
            lines.append((M, f"Du hast {count} gefangen. Der größte war ein {name} mit {kg_txt} Kilo."))
        else:
            lines.append((M, "Kein einziger Fisch. Aber Angeln ist eben Geduld."))
    else:
        w = s["wins"]
        foe = {"wizard": ("einen Gegner", "Gegner"), "cute": ("ein Grummelwesen", "Grummelwesen")}[theme]
        if w:
            what = foe[0] if w == 1 else f"{w} {foe[1]}"
            verb = "besiegt" if theme == "wizard" else "wieder zum Lachen gebracht"
            lines.append((M, f"Du hast {what} {verb}."))
        else:
            lines.append((M, "Gegner besiegt hast du heute keinen."))
    if s["defeats"]:
        if theme == "fishing":
            lines.append((S, f"Und {_times(s['defeats'])} ist dir die Leine gerissen. Ich habe mitgezittert!"))
        else:
            lines.append((S, f"Und {_times(s['defeats'])} bist du umgefallen. Ich habe es genau gespürt!"))

    d = s["drinks"]
    if d >= 4:
        lines.append((M, f"Getrunken hast du {_times(d)}. Sehr vernünftig."))
    elif d >= 1:
        lines.append((M, f"Getrunken hast du nur {_times(d)}. Ein bisschen mehr Wasser wäre gut."))
    else:
        lines.append((M, "[annoyed] Und getrunken hast du gar nichts. Gar nichts!"))

    p = s["posture_avg"]
    bad = s["bad_posture"]
    if p is None:
        lines.append((S, "Mich hat heute niemand angeschaut. Typisch."))
    elif p >= 0.75:
        lines.append((S, f"[excited] Und ich? Ich war heute richtig gerade! Im Schnitt {int(p * 100)} Prozent! "
                         f"Ich fühle mich wie ein junger Bambus!"))
    elif p >= 0.5:
        lines.append((S, f"[sighs] Im Schnitt {int(p * 100)} Prozent Haltung. {_cap(_times(bad))} war ich krumm. "
                         f"Es geht so."))
    else:
        lines.append((S, f"[crying] {int(p * 100)} Prozent! {_cap(_times(bad))} hast du mich zusammengefaltet! "
                         f"Ich bin eine Wirbelsäule, keine Brezel!"))

    outro = {
        "wizard": "Morgen kämpfen wir weiter. Und du, Wirbelsäule, hör auf zu jammern.",
        "cute": "Morgen wird es noch glitzeriger! Und du, Wirbelsäule, nicht so traurig sein.",
        "fishing": "Morgen werfen wir wieder aus. Und du, Wirbelsäule, sei nicht so empfindlich.",
    }[theme]
    lines.append((M, outro))
    lines.append((S, "[sighs] Ich jammere nicht. Ich kommentiere."))
    lines.append((M, "[laughs] Bis morgen!"))
    return lines


# ------------------------------------------------------------------ generation + playback
def _client():
    key = os.getenv("ELEVENLABS_API_KEY")
    if not key:
        raise RuntimeError("no ELEVENLABS_API_KEY")
    from elevenlabs.client import ElevenLabs
    return ElevenLabs(api_key=key)


def generate(lines):
    """Text to Dialogue -> path of the mp3 (cached by content)."""
    inputs = [{"text": t, "voice_id": voice_mod.voice_id_for(sp)} for sp, t in lines]
    h = hashlib.md5(repr(inputs).encode()).hexdigest()[:16]
    path = os.path.join(RECAP_DIR, f"recap_{h}.mp3")
    if os.path.exists(path):
        return path
    client = _client()
    last = None
    for model in DIALOGUE_MODELS:
        for lang in (True, False):
            kw = dict(inputs=inputs, model_id=model, output_format="mp3_44100_128")
            if lang:
                kw["language_code"] = "de"
            try:
                audio = b"".join(client.text_to_dialogue.convert(**kw))
            except Exception as e:
                last = e
                status, body = getattr(e, "status_code", None), getattr(e, "body", None)
                print(f"[recap] {model}{' +de' if lang else ''} failed: status={status} body={str(body)[:200]}")
                if status in (401, 402, 403, 429):
                    raise
                continue
            os.makedirs(RECAP_DIR, exist_ok=True)
            with open(path, "wb") as f:
                f.write(audio)
            print(f"[recap] model {model} -> {path}")
            return path
    raise last


def _player():
    if shutil.which("ffplay"):
        return ["ffplay", "-nodisp", "-autoexit", "-loglevel", "quiet"]
    if shutil.which("mpg123"):
        return ["mpg123", "-q"]
    return None


class Recap:
    """Runs in a background thread. status: idle / working / playing / error."""

    def __init__(self, voice=None):
        self.voice = voice
        self.status = "idle"
        self._proc = None
        self._stop = False

    def busy(self):
        return self.status in ("working", "playing")

    def start(self, stats, theme):
        if self.busy():
            return
        self._stop = False
        self.status = "working"
        threading.Thread(target=self._run, args=(stats, theme), daemon=True).start()

    def stop(self):
        self._stop = True
        if self._proc and self._proc.poll() is None:
            self._proc.terminate()

    def status_text(self):
        return {"working": "Rückblick wird erstellt …", "playing": "Rückblick läuft  (r = Stopp)",
                "error": None}.get(self.status)

    def _run(self, stats, theme):
        lines = build_dialogue(stats, theme)
        chars = sum(len(t) for _, t in lines)
        print(f"[recap] {len(lines)} lines, {chars} characters (~{chars} credits if new):")
        for sp, t in lines:
            print(f"   {sp:8s} {t}")
        if self.voice:
            self.voice.paused = True                 # the narrator stays quiet during the radio play
        try:
            path = generate(lines)
            player = _player()
            if path and player and not self._stop:
                self.status = "playing"
                self._proc = subprocess.Popen(player + [path])
                self._proc.wait()
            self.status = "idle"
        except Exception as e:
            print(f"[recap] not available: {str(e)[:200]}")
            self.status = "error"
        finally:
            self._proc = None
            if self.voice:
                self.voice.paused = False


EXAMPLE = {"minutes": 47, "squats": 34, "drinks": 2, "wins": 3, "defeats": 1, "bad_posture": 5,
           "posture_avg": 0.46, "fish": [("Barsch", 0.8), ("Hecht", 3.4), ("Barsch", 1.1)]}

if __name__ == "__main__":
    if "--dry" in sys.argv:
        for th in ("wizard", "cute", "fishing"):
            lines = build_dialogue(EXAMPLE, th)
            print(f"--- {th}: {sum(len(t) for _, t in lines)} characters")
            for sp, t in lines:
                print(f"   {sp:8s} {t}")
    elif "--test" in sys.argv:
        i = sys.argv.index("--test")
        theme = sys.argv[i + 1] if len(sys.argv) > i + 1 else "wizard"
        r = Recap()
        r.start(EXAMPLE, theme)
        time.sleep(0.2)
        while r.busy():
            time.sleep(0.2)
    else:
        print(__doc__)
