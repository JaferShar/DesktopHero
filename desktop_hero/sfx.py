"""
sfx.py – sound effects for Desktop Hero, generated with the ElevenLabs Sound Effects API.

  python sfx.py --prefetch            generate every missing sound (prints a credit estimate first)
  python sfx.py --prefetch --yes      same, without asking
  python sfx.py --normalize           make all cached sounds equally loud (originals stay in <theme>/raw/)
  python sfx.py --test wizard         play all sounds of one theme one after another (cute / fishing)

- Files: assets/sfx/<theme>/<name>.mp3 (+ <name>.prompt = the prompt it was made from;
  if the prompt in this file changes, --prefetch generates that sound again).
- In the game: Sfx.on_event(ev) is the ONE place that maps game events -> sounds.
- Playback via pygame.mixer, non-blocking. Missing file / no mixer / no network -> silent, never a crash.
- No music on purpose: every prompt asks for a plain sound effect.
"""
import os
import re
import shutil
import subprocess
import sys
import time

import voice  # noqa: F401  (loads .env -> ELEVENLABS_API_KEY)

HERE = os.path.dirname(os.path.abspath(__file__))
SFX_DIR = os.path.join(HERE, "assets", "sfx")
SFX_MODEL = "eleven_text_to_sound_v2"
CREDITS_PER_SECOND = 40          # rough estimate for the credit warning (check your ElevenLabs usage page)
SFX_VOLUME = 1.0                 # same as the voice (ffplay plays at full volume; files are normalized to ~-16 dB like the voice)
AMBIENCE_VOLUME = 1.0            # the ambience file itself is quieter (TARGET_AMBIENCE_DB)
# Loudness after generation (ElevenLabs output varies by 30+ dB). Mean volume in dB, a limiter catches the peaks.
TARGET_DB = -16.0
TARGET_AMBIENCE_DB = -24.0
NO_MUSIC = " No music, no melody, sound effect only."

# name -> (prompt, duration in seconds)
SOUNDS = {
    "wizard": {
        "enemy_appear": ("Dark magical portal whooshes open with a low rumble and an evil growl", 2.0),
        "spell_cast":   ("Short magic wand zap, sparkling energy bolt whoosh", 0.8),
        "power_spell":  ("Huge powerful fireball spell launch, deep roaring whoosh with crackling energy", 1.6),
        "enemy_hit":    ("Magic bolt impact on a monster, crunchy hit with a short creature grunt", 0.8),
        "player_hit":   ("Monster claw slash hitting a person, swoosh and painful thud", 0.9),
        "victory":      ("Monster dissolves into magic dust, sparkling shimmer and a final fading poof", 2.0),
        "defeat":       ("Heavy body falls on stone floor, magic energy fizzles out", 1.6),
        "drink":        ("Drinking a potion, glass bottle gulp gulp and a refreshing sparkle", 1.4),
        "rep":          ("Tiny magic mana sparkle, soft glittering pling", 0.6),
        "posture_bad":  ("Old wooden staff creaking and a spine bone cracking, uncomfortable creak", 1.0),
        "water_low":    ("Empty glass potion bottle tapped, hollow dry clink", 0.8),
        "ambience":     ("Wizard tower at night: crackling fireplace and a low soft magical hum, steady background ambience", 15.0),
    },
    "cute": {
        "enemy_appear": ("Cartoon grumpy cloud puffs into view, soft pop and a pouty little grumble", 1.4),
        "spell_cast":   ("Cute cartoon heart shot, soft bubbly boing pop", 0.7),
        "power_spell":  ("Big cartoon magic heart blast, bubbly whoosh with lots of sparkles", 1.4),
        "enemy_hit":    ("Soft cartoon squish hit, a giggle squeak", 0.7),
        "player_hit":   ("Cartoon bonk on the head, rubber toy squeak", 0.7),
        "victory":      ("Cartoon creature happily giggles, then a sparkly poof of glitter", 1.8),
        "defeat":       ("Cartoon balloon slowly deflating, sad wobbly fizzle", 1.6),
        "drink":        ("Cute slurp through a straw and a happy bubbly blip", 1.2),
        "rep":          ("Tiny soft bubble pop with a glitter sparkle", 0.5),
        "posture_bad":  ("Cartoon rubber toy squeaks and squishes, uncomfortable stretchy creak", 0.9),
        "water_low":    ("Cartoon empty cup tapped, little hollow tok tok", 0.7),
        "ambience":     ("Peaceful candy meadow: light breeze, distant songbirds chirping, soft rustling leaves, steady background ambience", 15.0),
    },
    "fishing": {
        "bite":         ("Fishing bobber suddenly pulled under water, plop and quick splash", 1.0),
        "reel":         ("Fishing reel cranking, fast mechanical clicking ratchet", 0.9),
        "splash":       ("Big fish thrashing at the water surface, strong splashing", 1.4),
        "line_tension": ("Fishing line under heavy tension, rod creaking and line whizzing out of the reel", 1.2),
        "catch":        ("Fish pulled out of the water into a landing net, wet splash and flopping fish", 1.8),
        "line_snap":    ("Fishing line snaps with a twang, then a small splash far away", 1.2),
        "drink":        ("Drinking water from a metal thermos cup, gulp gulp and a satisfied breath", 1.4),
        "rep":          ("Short fishing reel click, two quick ticks", 0.5),
        "posture_bad":  ("Old wooden dock planks creaking under weight", 1.0),
        "water_low":    ("Empty metal water bottle shaken, hollow dry rattle", 0.8),
        "ambience":     ("Calm lake morning: gentle water lapping on the shore, birds chirping, light wind in reeds, steady background ambience", 15.0),
    },
}
AMBIENCE = "ambience"


def event_to_sfx(ev, theme, power=False):
    """THE central mapping: game event -> [(sound name, delay in s), ...]."""
    name, val = ev
    fish = theme == "fishing"
    if name == "encounter":
        return [("bite" if fish else "enemy_appear", 0.0)]
    if name == "power_spell":
        return [("splash" if fish else "power_spell", 0.0)]
    if name == "enemy_hit":
        if fish:
            return [("reel", 0.0)]
        out = [] if power else [("spell_cast", 0.0)]          # power: power_spell already plays
        return out + [("enemy_hit", 0.32 if power else 0.24)]  # impact when the bolt arrives
    if name == "player_hit":
        return [("line_tension" if fish else "player_hit", 0.0)]
    if name == "victory":
        return [("catch" if fish else "victory", 0.35)]
    if name == "defeat":
        return [("line_snap" if fish else "defeat", 0.0)]
    if name == "drink":
        return [("drink", 0.0)]
    if name in ("rep", "shout"):                              # shout: "I heard you" sparkle
        return [("rep", 0.0)]
    if name == "posture" and val == "BAD":
        return [("posture_bad", 0.0)]
    if name == "food" and val == "low":
        return [("water_low", 0.0)]
    return []


def sound_path(theme, name):
    return os.path.join(SFX_DIR, theme, f"{name}.mp3")


def raw_path(theme, name):
    """The untouched ElevenLabs file; the playable file is always made from this one."""
    return os.path.join(SFX_DIR, theme, "raw", f"{name}.mp3")


def mean_volume(path):
    """Mean volume in dB (ffmpeg volumedetect), or None."""
    try:
        out = subprocess.run(["ffmpeg", "-hide_banner", "-nostats", "-i", path, "-af", "volumedetect",
                              "-f", "null", "-"], capture_output=True, text=True, timeout=30).stderr
        m = re.search(r"mean_volume: (-?[0-9.]+) dB", out)
        return float(m.group(1)) if m else None
    except Exception:
        return None


def normalize_file(theme, name):
    """raw/<name>.mp3 -> <name>.mp3 at the target loudness. Returns (before, after) in dB or None."""
    raw, out = raw_path(theme, name), sound_path(theme, name)
    if not os.path.exists(raw):
        if not os.path.exists(out):
            return None
        os.makedirs(os.path.dirname(raw), exist_ok=True)
        shutil.copy2(out, raw)                      # first time: keep the original
    if not shutil.which("ffmpeg"):
        shutil.copy2(raw, out)
        return None
    before = mean_volume(raw)
    if before is None:
        return None
    target = TARGET_AMBIENCE_DB if name == AMBIENCE else TARGET_DB
    gain = target - before
    tmp = out + ".tmp.mp3"
    cmd = ["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-i", raw,
           "-af", f"volume={gain:.1f}dB,alimiter=limit=0.89:level=false", "-b:a", "128k", tmp]
    if subprocess.run(cmd).returncode != 0:
        print(f"[sfx] normalize failed: {theme}/{name}")
        return None
    os.replace(tmp, out)
    return before, mean_volume(out)


def normalize_all():
    for theme, sounds in SOUNDS.items():
        for name in sounds:
            r = normalize_file(theme, name)
            if r:
                print(f"[sfx] {theme:8s} {name:14s} {r[0]:6.1f} dB -> {r[1]:6.1f} dB")
            else:
                print(f"[sfx] {theme:8s} {name:14s} missing / skipped")


# ------------------------------------------------------------------ playback
class Sfx:
    def __init__(self, theme="wizard", enabled=True):
        self.enabled = enabled
        self.theme = None
        self._sounds = {}           # (theme, name) -> pygame Sound or None
        self._pending = []          # [(time, name)]
        self._amb = None
        self._ok = False
        try:
            import pygame
            self._pg = pygame
            if not pygame.mixer.get_init():
                pygame.mixer.init()
            pygame.mixer.set_num_channels(16)
            pygame.mixer.set_reserved(1)
            self._amb = pygame.mixer.Channel(0)
            self._ok = True
        except Exception as e:
            print(f"[sfx] no audio mixer ({e}) -> silent")
        self.set_theme(theme)

    def _get(self, name, theme=None):
        theme = theme or self.theme
        key = (theme, name)
        if key not in self._sounds:
            path = sound_path(theme, name)
            snd = None
            if self._ok and os.path.exists(path):
                try:
                    snd = _boost(self._pg, self._pg.mixer.Sound(path))
                except Exception as e:
                    print(f"[sfx] cannot load {path}: {e}")
            self._sounds[key] = snd
        return self._sounds[key]

    def set_theme(self, theme):
        if theme == self.theme:
            return
        self.theme = theme
        self._pending = []
        if not self._ok:
            return
        self._amb.stop()
        snd = self._get(AMBIENCE)
        if snd:
            self._amb.set_volume(AMBIENCE_VOLUME)
            self._amb.play(snd, loops=-1, fade_ms=1500)
            if not self.enabled:
                self._amb.pause()

    def set_enabled(self, on):
        if on == self.enabled:
            return
        self.enabled = on
        self._pending = []
        if self._ok:
            self._amb.unpause() if on else self._amb.pause()

    def play(self, name, delay=0.0):
        if not (self._ok and self.enabled):
            return
        if delay > 0:
            self._pending.append((time.monotonic() + delay, name))
            return
        snd = self._get(name)
        if snd is None:
            return
        try:
            ch = self._pg.mixer.find_channel(True)
            if ch:
                ch.set_volume(SFX_VOLUME)
                ch.play(snd)
        except Exception as e:
            print(f"[sfx] play error: {e}")

    def on_event(self, ev, power=False):
        for name, delay in event_to_sfx(ev, self.theme, power):
            self.play(name, delay)

    def update(self):
        """Call once per frame: plays delayed sounds."""
        if not self._pending:
            return
        now = time.monotonic()
        due = [n for t, n in self._pending if t <= now]
        self._pending = [(t, n) for t, n in self._pending if t > now]
        for n in due:
            self.play(n)


def _boost(pg, snd):
    """Amplify a pygame Sound by voice.VOLUME_DB (mixer volume cannot go above 1.0), soft limiter against clipping."""
    if voice.VOLUME_DB <= 0:
        return snd
    try:
        import numpy as np
        a = pg.sndarray.array(snd)
        if a.dtype.kind != "i":
            return snd
        full = float(np.iinfo(a.dtype).max)
        x = a.astype(np.float32) / full * (10 ** (voice.VOLUME_DB / 20))
        x = np.tanh(x)  # soft clip: quiet parts get the full gain, loud peaks are rounded off
        return pg.sndarray.make_sound((x * full * 0.97).astype(a.dtype))
    except Exception as e:
        print(f"[sfx] no boost ({e})")
        return snd


# ------------------------------------------------------------------ generation
def _todo(force=False):
    out = []
    for theme, sounds in SOUNDS.items():
        for name, (prompt, dur) in sounds.items():
            path = sound_path(theme, name)
            ppath = path[:-4] + ".prompt"
            old = open(ppath).read() if os.path.exists(ppath) else None
            if force or not os.path.exists(path) or old != f"{prompt}|{dur}":
                out.append((theme, name, prompt, dur))
    return out


def prefetch(ask=True, force=False):
    todo = _todo(force)
    if not todo:
        print("[sfx] everything is already cached.")
        return
    secs = sum(d for *_, d in todo)
    print(f"[sfx] {len(todo)} sounds to generate, {secs:.0f} s audio "
          f"-> roughly {secs * CREDITS_PER_SECOND:.0f} credits (estimate)")
    for theme, name, _, dur in todo:
        print(f"   {theme:8s} {name:14s} {dur:4.1f} s")
    try:
        answer = input("Generate now? [y/N] ").strip().lower() if ask else "y"
    except EOFError:
        answer = ""
    if answer not in ("y", "j", "yes", "ja"):
        print("[sfx] cancelled.")
        return
    key = os.getenv("ELEVENLABS_API_KEY")
    if not key:
        print("[sfx] no ELEVENLABS_API_KEY -> nothing generated")
        return
    from elevenlabs.client import ElevenLabs
    client = ElevenLabs(api_key=key)
    ok = 0
    for theme, name, prompt, dur in todo:
        path = sound_path(theme, name)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        try:
            audio = b"".join(client.text_to_sound_effects.convert(
                text=prompt + NO_MUSIC, duration_seconds=dur, prompt_influence=0.6,
                loop=(name == AMBIENCE), model_id=SFX_MODEL, output_format="mp3_44100_128"))
        except Exception as e:
            status = getattr(e, "status_code", None)
            body = getattr(e, "body", None)
            print(f"[sfx] {theme}/{name} failed: status={status} body={body if body is not None else str(e)[-300:]}")
            if "missing_permissions" in str(body):
                print("[sfx] -> elevenlabs.io: Developers -> API Keys -> edit your key -> enable 'Sound Effects'.")
            if status in (401, 402, 403, 429) or (status == 422 and ok == 0):
                print("[sfx] stopping: the same error would repeat for every sound.")
                break
            continue
        raw = raw_path(theme, name)
        os.makedirs(os.path.dirname(raw), exist_ok=True)
        with open(raw, "wb") as f:
            f.write(audio)
        normalize_file(theme, name)
        with open(path[:-4] + ".prompt", "w") as f:
            f.write(f"{prompt}|{dur}")
        ok += 1
        print(f"[sfx] ok  {theme}/{name}")
    print(f"[sfx] {ok} of {len(todo)} generated -> {SFX_DIR}")


def test(theme):
    import pygame
    pygame.mixer.init()
    s = Sfx(theme)
    print(f"[sfx] theme {theme}: ambience runs in the background")
    for name in SOUNDS[theme]:
        if name == AMBIENCE:
            continue
        snd = s._get(name)
        if snd is None:
            print(f"   {name:14s} MISSING (run: python sfx.py --prefetch)")
            continue
        print(f"   {name:14s} {SOUNDS[theme][name][0]}")
        s.play(name)
        time.sleep(snd.get_length() + 0.6)
    time.sleep(2)


if __name__ == "__main__":
    if "--prefetch" in sys.argv:
        prefetch(ask="--yes" not in sys.argv, force="--force" in sys.argv)
    elif "--normalize" in sys.argv:
        normalize_all()
    elif "--test" in sys.argv:
        i = sys.argv.index("--test")
        theme = sys.argv[i + 1] if len(sys.argv) > i + 1 else "wizard"
        if theme not in SOUNDS:
            sys.exit(f"theme must be one of {list(SOUNDS)}")
        test(theme)
    else:
        print(__doc__)
