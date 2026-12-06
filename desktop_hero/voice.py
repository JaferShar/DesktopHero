"""
voice.py – Desktop Hero speaks (ElevenLabs), driven by the game events.

  voice = Voice()                    # reads ELEVENLABS_API_KEY from the environment
  voice.on_event(("encounter", "slime"))

- Runs in a background thread: the camera loop never waits for audio.
- Cooldown per event type and "only one sentence at a time": no audio pile-up.
- Cache: each sentence is generated ONCE and stored as an mp3 in .voice_cache/.
  Speaks without delay afterwards (and works offline).
  Generate everything up front:  python voice.py --prefetch
- No API key -> sentences are only printed in the terminal (nothing crashes).

Playback via ffplay (part of ffmpeg: sudo apt install ffmpeg).

Voices: voices.json (python design_voices.py) – one narrator per theme + the spine for posture lines.
Test:   python voice.py --test wizard      (or cute / fishing)
        python voice.py --test-tags wizard  (emotions: whispers / excited / tired / annoyed / the spine suffering)
"""
import hashlib
import os
import queue
import random
import re
import shutil
import subprocess
import sys
import threading
import time

LANG = "de"                               # "de" or "en"
# Extra loudness for ALL audio (voice, recap, sound effects), in dB. A limiter keeps it from clipping.
# Override without code change: DH_VOLUME_DB=12 python main.py
VOLUME_DB = float(os.getenv("DH_VOLUME_DB", "12"))


def player_cmd():
    """Command (list) that plays an mp3 with VOLUME_DB extra gain, or None if no player is installed."""
    if shutil.which("ffplay"):
        return ["ffplay", "-nodisp", "-autoexit", "-loglevel", "quiet",
                "-af", f"volume={VOLUME_DB:.1f}dB,alimiter=limit=0.95:level=false"]
    if shutil.which("mpg123"):
        return ["mpg123", "-q", "-f", str(int(32768 * 10 ** (VOLUME_DB / 20)))]
    return None

VOICE_ID = "pNInz6obpgDQGcFmaJgB"         # fallback: pre-made voice "Adam" (if voices.json is missing)
# Model: everything gets generated ONCE and cached (python voice.py --prefetch), so speed hardly matters
# -> always use the best model. If the account can't use one, the next one in the list is tried.
# Override with env var DH_TTS_MODEL=eleven_v3 (for example).
MODELS = ["eleven_v4", "eleven_v3", "eleven_multilingual_v2"]
if os.environ.get("DH_TTS_MODEL"):
    MODELS = [os.environ["DH_TTS_MODEL"]] + [m for m in MODELS if m != os.environ["DH_TTS_MODEL"]]
MODEL_ID = MODELS[0]                      # currently active model (moves down the list on failure)
FORCE_LANGUAGE = True                     # tell ElevenLabs explicitly: this text is German/English
HERE = os.path.dirname(os.path.abspath(__file__))
CACHE_DIR = os.path.join(HERE, ".voice_cache")


def load_dotenv():
    """Reads KEY=value lines from .env (in desktop_hero/ or the folder above). Already set variables win."""
    for path in (os.path.join(HERE, ".env"), os.path.join(os.path.dirname(HERE), ".env")):
        if not os.path.exists(path):
            continue
        with open(path) as f:
            for line in f:
                line = line.strip()
                if not line or line.startswith("#") or "=" not in line:
                    continue
                key, val = line.split("=", 1)
                key = key.replace("export ", "").strip()
                os.environ.setdefault(key, val.strip().strip('"').strip("'"))


load_dotenv()

# Designed voices (python design_voices.py): speaker -> voice ID.
# Speakers: wizard / cute / fishing = the narrator of that theme, spine = the whiny spine.
VOICES_JSON = os.path.join(HERE, "voices.json")


def load_voices():
    try:
        import json
        with open(VOICES_JSON) as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


VOICES = load_voices()
SPINE_KEYS = {"posture_bad"}              # these sentences are spoken by the spine itself


def voice_id_for(speaker):
    return VOICES.get(speaker) or VOICE_ID


def speaker_for(key, theme=None):
    return "spine" if key in SPINE_KEYS else (theme or THEME)

# Enemy names with article (German needs ein/eine, der/die)
ENEMY_NAMES = {
    "de": {"slime": {"a": "ein Schleim", "the": "der Schleim"},
           "bat": {"a": "eine Fledermaus", "the": "die Fledermaus"},
           "golem": {"a": "ein Golem", "the": "der Golem"}},
    "en": {"slime": {"a": "a slime", "the": "the slime"},
           "bat": {"a": "a bat", "the": "the bat"},
           "golem": {"a": "a golem", "the": "the golem"}},
}


# ---- themes: other enemy names and sentences per theme (everything else falls back to PHRASES) ----
THEME = "wizard"
THEME_ENEMY_NAMES = {
    "de": {"cute": {"slime": {"a": "eine Schmollwolke", "the": "die Schmollwolke"},
                    "bat": {"a": "ein Grummel-Donut", "the": "der Grummel-Donut"},
                    "golem": {"a": "ein Brummbär", "the": "der Brummbär"}},
           "fishing": {"slime": {"a": "ein Barsch", "the": "der Barsch"},
                       "bat": {"a": "ein Hecht", "the": "der Hecht"},
                       "golem": {"a": "ein Wels", "the": "der Wels"}}},
    "en": {"cute": {"slime": {"a": "a pouty cloud", "the": "the pouty cloud"},
                    "bat": {"a": "a grumpy donut", "the": "the grumpy donut"},
                    "golem": {"a": "a grumble bear", "the": "the grumble bear"}},
           "fishing": {"slime": {"a": "a perch", "the": "the perch"},
                       "bat": {"a": "a pike", "the": "the pike"},
                       "golem": {"a": "a catfish", "the": "the catfish"}}},
}
THEME_PHRASES = {
    "de": {
        "cute": {
            "encounter": ["Oh nein, {a_enemy} ist schlecht gelaunt! Steh auf!", "{A_enemy} schmollt! Hoch mit dir!"],
            "fight": ["Kniebeugen verteilen Herzchen! Los!", "Jede Kniebeuge macht gute Laune!"],
            "enemy_hit": ["Herzchen-Treffer!", "Süß gemacht!", "Noch {n}!"],
            "victory": ["Yay! {The_enemy} lächelt wieder!", "Juhu! {The_enemy} ist wieder fröhlich!"],
            "player_hit": ["Bonk! Steh auf!", "Aua, es piesackt dich! Hoch!"],
            "power_spell": ["Riesenherz!", "Volle Glitzerkraft!"],
            "stamina_low": ["Dein Glitzer ist fast leer. Ein paar Kniebeugen füllen ihn auf!"],
        },
        "fishing": {
            "encounter": ["Es hat angebissen! Steh auf und hol ihn rein!", "{A_enemy} hängt an der Angel! Hoch mit dir!"],
            "fight": ["Kurbeln! Jede Kniebeuge zieht ihn näher!", "Jetzt einholen! Kniebeugen!"],
            "enemy_hit": ["Zieh!", "Weiter kurbeln!", "Noch {n}!"],
            "victory": ["Gefangen! Was für {a_enemy}!", "Petri Heil! {The_enemy} ist im Kescher!"],
            "player_hit": ["Er zieht zurück! Steh auf!", "Er reißt an der Leine! Weiter!"],
            "power_spell": ["Kraftzug!", "Mit voller Kraft!"],
            "defeat": ["Die Leine ist gerissen. Beim nächsten Mal schneller aufstehen!"],
            "stamina_low": ["Deine Kraft ist fast leer. Ein paar Kniebeugen laden sie auf!"],
        },
    },
    "en": {
        "cute": {
            "encounter": ["Oh no, {a_enemy} is in a bad mood! Stand up!"],
            "fight": ["Squats send hearts! Go!"],
            "enemy_hit": ["Heart hit!", "So sweet!", "{n} more!"],
            "victory": ["Yay! {The_enemy} is smiling again!"],
            "player_hit": ["Bonk! Stand up!"],
            "power_spell": ["Mega heart!"],
        },
        "fishing": {
            "encounter": ["Something's biting! Stand up and reel it in!"],
            "fight": ["Reel! Every squat pulls it closer!"],
            "enemy_hit": ["Pull!", "Keep reeling!", "{n} more!"],
            "victory": ["Caught it! What {a_enemy}!"],
            "player_hit": ["It's pulling back! Stand up!"],
            "power_spell": ["Power pull!"],
        },
    },
}


def set_theme(key):
    global THEME
    THEME = key


def phrases(key, lang=None, theme=None):
    lang, theme = lang or LANG, theme or THEME
    return THEME_PHRASES.get(lang, {}).get(theme, {}).get(key) or PHRASES[lang][key]


def enemy_values(kind, theme=None):
    theme = theme or THEME
    names = THEME_ENEMY_NAMES.get(LANG, {}).get(theme, {}).get(kind) or ENEMY_NAMES[LANG].get(kind, {"a": kind, "the": kind})
    cap = lambda t: t[:1].upper() + t[1:]
    return {"a_enemy": names["a"], "the_enemy": names["the"],
            "A_enemy": cap(names["a"]), "The_enemy": cap(names["the"])}


# Event -> possible sentences. {A_enemy}/{The_enemy} (capitalized), {a_enemy}/{the_enemy}, {n} are filled in.
PHRASES = {
    "de": {
        "encounter": ["Achtung! {A_enemy} greift an! Steh auf!",
                      "{A_enemy} erscheint! Hoch mit dir!"],
        "fight": ["Gut so! Jetzt Kniebeugen, gib alles!",
                  "Kampf! Jede Kniebeuge ist ein Treffer!"],
        "player_hit": ["Autsch! Steh endlich auf!", "Du wirst getroffen! Beweg dich!"],
        "enemy_hit": ["Treffer!", "Weiter so!", "Noch {n}!"],
        "victory": ["Sieg! {The_enemy} ist erledigt!", "Stark! {The_enemy} ist besiegt!"],
        "defeat": ["Du wurdest besiegt. Steh nächstes Mal schneller auf!"],
        "posture_bad": ["Au, mein dritter Lendenwirbel!",
                        "Ich bin eine Wirbelsäule, keine Banane! Setz dich gerade hin!",
                        "Hallo? Hier unten! Ich werde gerade zusammengefaltet!",
                        "Oh nein, nicht schon wieder krumm! Schultern zurück, bitte!",
                        "Meine Bandscheiben weinen. Richtig, sie weinen!"],
        "life_low": ["Deine Lebenspunkte sind fast leer! Achte auf deine Haltung!"],
        "food_low": ["Du bist dehydriert! Trink einen Schluck Wasser!",
                     "Wassertank fast leer! Zeit zu trinken!"],
        "stamina_low": ["Deine Zauberkraft ist fast leer. Ein paar Kniebeugen laden sie wieder auf!"],
        "drink": ["Sehr gut, Wasser aufgefüllt!", "Prost! Drei Tropfen Wasser mehr!"],
        "power_spell": ["Kraftzauber!", "Volle Mana-Ladung!"],
    },
    "en": {
        "encounter": ["Watch out! {A_enemy} attacks! Stand up!",
                      "{A_enemy} appears! On your feet!"],
        "fight": ["Nice! Now squat it away!", "Fight! Every squat is a hit!"],
        "player_hit": ["Ouch! Stand up already!", "You're getting hit! Move!"],
        "enemy_hit": ["Hit!", "Keep going!", "{n} more!"],
        "victory": ["Victory! {The_enemy} is done!", "Strong! {The_enemy} is defeated!"],
        "defeat": ["You were defeated. Stand up faster next time!"],
        "posture_bad": ["Ouch, my third lumbar vertebra!",
                        "I'm a spine, not a banana! Sit up straight!",
                        "Hello? Down here! I'm being folded in half!"],
        "life_low": ["Your health is almost empty! Mind your posture!"],
        "food_low": ["You're dehydrated! Take a sip of water!",
                     "Water tank almost empty! Time to drink!"],
        "stamina_low": ["Your mana is almost empty. A few squats will recharge it!"],
        "drink": ["Great, water refilled!", "Cheers! Hydration plus three!"],
        "power_spell": ["Power spell!", "Full mana blast!"],
    },
}

# Minimum gap per sentence type (seconds) – so it doesn't get annoying
COOLDOWN = {
    "encounter": 0, "fight": 0, "victory": 0, "defeat": 0,
    "player_hit": 4, "enemy_hit": 3, "posture_bad": 20,
    "life_low": 30, "food_low": 30, "stamina_low": 60, "drink": 5, "power_spell": 4,
}
IMPORTANT = {"encounter", "victory", "defeat", "fight"}   # these are never skipped
# During a fight the narrator talks much less: room to shout "Feuerball!" (mic.py) and less noise in the mic.
FIGHT_COOLDOWN = {"enemy_hit": 12, "power_spell": 10, "player_hit": 8, "posture_bad": 60,
                  "stamina_low": 120, "food_low": 60, "life_low": 60}

# ---- emotions: ElevenLabs audio tags, chosen from the game state -------------------------------
# Only eleven_v4 / eleven_v4_turbo / eleven_v3 understand tags; for other models they are stripped
# (otherwise they would be read aloud).
TAG_MODELS = ("eleven_v4", "eleven_v4_turbo", "eleven_v3")
EVENT_TAGS = {"encounter": "[whispers]", "victory": "[excited]", "defeat": "[sad]",
              "power_spell": "[shouting]", "food_low": "[tired]"}
NO_MOOD = {"enemy_hit", "drink"}           # short shouts / praise: always neutral
SPINE_TAGS = ["[sighs]", "[frustrated]", "[crying]"]   # 1st, 2nd, 3rd+ bad posture in a row
BAD_WINDOW = 600                           # s: posture BAD events counted for "getting worse"
ANNOYED_AFTER = 2                          # this many BAD events in the window -> narrator annoyed


def emotion_tag(key, speaker, bad_count, water_low):
    """The audio tag for one sentence, or ''. bad_count = posture BAD events in the last BAD_WINDOW s."""
    if speaker == "spine":
        return SPINE_TAGS[min(max(bad_count, 1), len(SPINE_TAGS)) - 1]
    if key in EVENT_TAGS:
        return EVENT_TAGS[key]
    if key in NO_MOOD:
        return ""
    if bad_count >= ANNOYED_AFTER:
        return "[annoyed]"
    if water_low:
        return "[tired]"
    return ""


def possible_tags(key, speaker):
    """Every tag emotion_tag() can return for this sentence type (for prefetch)."""
    if speaker == "spine":
        return list(SPINE_TAGS)
    if key in EVENT_TAGS:
        return [EVENT_TAGS[key]]
    if key in NO_MOOD:
        return [""]
    return ["", "[annoyed]", "[tired]"]


def with_tag(tag, text):
    return f"{tag} {text}" if tag else text


def strip_tags(text):
    return re.sub(r"\[[^\]]*\]\s*", "", text).strip()


def event_to_phrase_key(event):
    """Translates the game events into sentence types. Returns (key, values) or (None, None)."""
    name, val = event
    if name in ("encounter", "fight", "victory", "defeat"):
        return name, enemy_values(val)
    if name == "player_hit":
        return "player_hit", {}
    if name == "enemy_hit":
        return "enemy_hit", {"n": val}
    if name == "posture" and val == "BAD":
        return "posture_bad", {}
    if name in ("life", "food", "stamina") and val == "low":
        return f"{name}_low", {}
    if name == "drink":
        return "drink", {}
    if name == "power_spell":
        return "power_spell", {}
    return None, None


class Voice:
    def __init__(self, api_key=None, enabled=True):
        self.api_key = api_key or os.getenv("ELEVENLABS_API_KEY")
        self.enabled = enabled
        self._client = None
        self._last = {}
        self._bad_times = []                       # times of posture BAD events (for the mood)
        self.paused = False                        # True while the recap radio play runs
        self.in_fight = False                      # between "fight" and victory/defeat
        self.water_low = False
        self._queue = queue.Queue(maxsize=2)
        self._busy = False
        # ffplay (from ffmpeg) or mpg123 – whichever is installed
        self._player = player_cmd()
        os.makedirs(CACHE_DIR, exist_ok=True)
        if not self.api_key:
            print("[voice] no ELEVENLABS_API_KEY (neither in the environment nor in .env) -> text only")
        if not self._player:
            print("[voice] no audio player found -> sudo apt install ffmpeg")
        threading.Thread(target=self._worker, daemon=True).start()

    # --- public ---------------------------------------------------------------
    def on_event(self, event):
        name, val = event
        now = time.monotonic()
        if name == "fight":
            self.in_fight = True
        elif name in ("victory", "defeat", "encounter"):
            self.in_fight = False
        if name == "food" and val in ("low", "recovered"):
            self.water_low = val == "low"
        elif name == "posture" and val == "BAD":
            self._bad_times = [t for t in self._bad_times if now - t < BAD_WINDOW] + [now]
        key, values = event_to_phrase_key(event)
        if key:
            self.say_key(key, **values)

    def say_key(self, key, **values):
        now = time.monotonic()
        if self.paused:
            return
        cooldown = FIGHT_COOLDOWN.get(key, COOLDOWN.get(key, 5)) if self.in_fight else COOLDOWN.get(key, 5)
        if now - self._last.get(key, -1e9) < cooldown:
            return
        if self._busy and key not in IMPORTANT:
            return                                   # someone's talking -> skip the unimportant one
        speaker = speaker_for(key)
        bad = len([t for t in self._bad_times if now - t < BAD_WINDOW])
        text = with_tag(emotion_tag(key, speaker, bad, self.water_low), random.choice(phrases(key)).format(**values))
        try:
            self._queue.put_nowait((text, speaker))
            self._last[key] = now
        except queue.Full:
            pass

    # --- internals ------------------------------------------------------------
    def _cache_path(self, text, voice_id=VOICE_ID):
        h = hashlib.md5(f"{voice_id}|{MODEL_ID}|{LANG}|{text}".encode()).hexdigest()[:16]
        return os.path.join(CACHE_DIR, f"{h}.mp3")

    def _convert(self, text, model, voice_id=VOICE_ID):
        if model not in TAG_MODELS:
            text = strip_tags(text)
        kwargs = dict(voice_id=voice_id, model_id=model, text=text, output_format="mp3_44100_128")
        if FORCE_LANGUAGE:
            kwargs["language_code"] = LANG
        try:
            return b"".join(self._client.text_to_speech.convert(**kwargs))
        except Exception as e:
            # some models don't accept language_code -> try again without it
            if "language" in str(e).lower() and "language_code" in kwargs:
                kwargs.pop("language_code")
                return b"".join(self._client.text_to_speech.convert(**kwargs))
            raise

    def synthesize(self, text, speaker=None):
        """Returns the path to the mp3 (from the cache or freshly generated), or None.
        speaker: wizard / cute / fishing / spine (default: narrator of the current theme)."""
        vid = voice_id_for(speaker or THEME)
        path = self._cache_path(text, vid)
        if os.path.exists(path):
            return path
        if not self.api_key:
            return None
        if self._client is None:
            from elevenlabs.client import ElevenLabs
            self._client = ElevenLabs(api_key=self.api_key)
        global MODEL_ID
        audio = None
        while audio is None:
            try:
                audio = self._convert(text, MODEL_ID, vid)
            except Exception as e:
                msg = str(e).lower()
                fatal = any(w in msg for w in ("quota", "credit", "api key", "unauthorized", "401",
                                               "connection", "timed out", "timeout"))
                nxt = MODELS.index(MODEL_ID) + 1 if MODEL_ID in MODELS else len(MODELS)
                if fatal or nxt >= len(MODELS):
                    raise
                print(f"[voice] model {MODEL_ID} not usable ({str(e)[:80]}) -> trying {MODELS[nxt]}")
                MODEL_ID = MODELS[nxt]
                path = self._cache_path(text, vid)
                if os.path.exists(path):
                    return path
        with open(path, "wb") as f:
            f.write(audio)
        return path

    def _worker(self):
        while True:
            text, speaker = self._queue.get()
            self._busy = True
            print(f"[voice] ({speaker}) {text}")
            try:
                path = self.synthesize(text, speaker) if self.enabled else None
                if path and self._player:
                    subprocess.run(self._player + [path])
            except Exception as e:                      # no network, quota, ... -> keep running
                print(f"[voice] error: {e}")
            self._busy = False


def all_texts():
    """Every (text, speaker) the game can say (n = 0..9 for enemy_hit)."""
    items = set()
    for theme in ("wizard", "cute", "fishing"):
        for key in PHRASES[LANG]:
            speaker = speaker_for(key, theme)
            for line in phrases(key, theme=theme):
                if "_enemy}" in line:
                    texts = [line.format(**enemy_values(kind, theme)) for kind in ENEMY_NAMES[LANG]]
                elif "{n}" in line:
                    texts = [line.format(n=n) for n in range(10)]
                else:
                    texts = [line]
                items.update((with_tag(tag, t), speaker) for t in texts for tag in possible_tags(key, speaker))
    return sorted(items)


def prefetch(v, ask=True):
    """Generates ALL sentences of ALL themes once. Prints a credit estimate first."""
    items = all_texts()
    todo = [(t, s) for t, s in items if not os.path.exists(v._cache_path(t, voice_id_for(s)))]
    chars = sum(len(t) for t, _ in todo)
    print(f"[voice] {len(items)} sentences, {len(todo)} missing, {chars} characters "
          f"-> roughly {chars} credits (estimate, 1 credit per character)")
    if todo and ask:
        try:
            ok = input("Generate now? [y/N] ").strip().lower() in ("y", "j", "yes", "ja")
        except EOFError:
            ok = False
        if not ok:
            return print("[voice] cancelled.")
    count = 0
    for i, (text, speaker) in enumerate(todo, 1):
        print(f"[voice] {i}/{len(todo)} ({speaker}) {text}", flush=True)
        try:
            if v.synthesize(text, speaker):
                count += 1
        except Exception as e:
            print(f"[voice] {speaker}: {text[:40]} failed: {str(e)[-200:]}")
            break
    print(f"[voice] {count} of {len(todo)} generated, cache: {CACHE_DIR}")


if __name__ == "__main__":
    v = Voice()
    print(f"[voice] model order: {' -> '.join(MODELS)}")
    print(f"[voice] voices: {VOICES or 'voices.json missing -> Adam for everything'}")
    if "--prefetch" in sys.argv:
        prefetch(v, ask="--yes" not in sys.argv)
    elif "--test-tags" in sys.argv:
        i = sys.argv.index("--test-tags")
        if len(sys.argv) > i + 1:
            set_theme(sys.argv[i + 1])
        print(f"[voice] theme {THEME} – emotions")
        steps = [("encounter", "slime"), ("victory", "slime"), ("player_hit", 2),   # whispers, excited, neutral
                 ("food", "low"), ("player_hit", 2),                               # tired, tired
                 ("posture", "BAD"), ("posture", "BAD"), ("player_hit", 2),        # spine sighs, spine frustrated, annoyed
                 ("posture", "BAD")]                                               # spine crying
        for ev in steps:
            v._last.clear()                                                        # no cooldowns in the test
            v.on_event(ev)
            time.sleep(5.5)
    elif "--test" in sys.argv:
        i = sys.argv.index("--test")
        if len(sys.argv) > i + 1:
            set_theme(sys.argv[i + 1])
        print(f"[voice] theme {THEME}")
        for ev in [("encounter", "slime"), ("enemy_hit", 3), ("posture", "BAD"), ("victory", "slime"), ("food", "low")]:
            v.on_event(ev)
            time.sleep(4.5)
        time.sleep(2)
        print(f"[voice] used model: {MODEL_ID}")
    else:
        print(__doc__)
