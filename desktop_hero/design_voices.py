"""
design_voices.py – design the character voices with ElevenLabs Voice Design, pick one by ear, save the ID.

Speakers: wizard (old wise mentor), cute (bright fairy), fishing (calm old angler), spine (the whiny spine).

  python design_voices.py --design                 3 previews for every speaker (prints a credit estimate first)
  python design_voices.py --design spine           only one speaker
  python design_voices.py --play spine             listen to the 3 previews of one speaker
  python design_voices.py --pick spine 2           keep preview 2 -> creates the voice, writes voices.json
  python design_voices.py --list                   show voices.json

Previews: assets/voice_design/<speaker>/preview_<n>.mp3 (+ previews.json with the generated IDs).
Voice IDs: voices.json (read by voice.py).
"""
import base64
import json
import os
import shutil
import subprocess
import sys

import voice  # noqa: F401  (loads .env -> ELEVENLABS_API_KEY)

HERE = os.path.dirname(os.path.abspath(__file__))
DESIGN_DIR = os.path.join(HERE, "assets", "voice_design")
VOICES_JSON = os.path.join(HERE, "voices.json")
TTV_MODEL = "eleven_ttv_v3"

# speaker -> (name, description for Voice Design, German sample text 100..1000 characters)
SPEAKERS = {
    "wizard": (
        "DH Mentor",
        "Old wise wizard mentor, a German man in his seventies. Deep, warm, slightly raspy voice, calm and kind "
        "but a little strict, speaks slowly like a fairy tale storyteller. Native German speaker, studio quality.",
        "Hör mir gut zu, junger Held. Die Magie kommt nicht aus dem Zauberstab, sondern aus deinen Beinen. "
        "Steh auf, wenn ein Gegner kommt, und vergiss nicht, ab und zu einen Schluck Wasser zu trinken.",
    ),
    "cute": (
        "DH Fee",
        "Bright cheerful young fairy, a German woman's voice, high and sweet, bubbly, playful and very "
        "enthusiastic, smiles while speaking. Native German speaker, studio quality.",
        "Hallihallo! Ich bin deine kleine Glitzerfee! Wenn eine Schmollwolke kommt, machen wir einfach ein paar "
        "Kniebeugen, und schon lacht sie wieder. Und vergiss nicht zu trinken, ja? Juhu!",
    ),
    "fishing": (
        "DH Angler",
        "Calm old fisherman, a German man around sixty-five. Relaxed low voice, dry humor, slow and patient, "
        "a little gravelly, sounds like he is sitting by a quiet lake. Native German speaker, studio quality.",
        "Na, mein Junge. Angeln ist Geduld. Man sitzt, man wartet, man trinkt einen Schluck aus der Thermoskanne. "
        "Und wenn einer anbeißt, dann aufstehen und ruhig einholen. Ganz ruhig.",
    ),
    "spine": (
        "DH Wirbelsäule",
        "A whiny, dramatic, comedic cartoon character: the talking spine of an office worker. Nasal, complaining, "
        "theatrical, middle-aged man, sighs and groans a lot, over-the-top self-pity. Native German speaker, studio quality.",
        "Au, au, au! Mein dritter Lendenwirbel! Weißt du eigentlich, wie das ist, den ganzen Tag krumm zu sein? "
        "Ich bin eine Wirbelsäule, keine Banane! Setz dich bitte gerade hin, ich flehe dich an!",
    ),
}


def _client():
    key = os.getenv("ELEVENLABS_API_KEY")
    if not key:
        sys.exit("no ELEVENLABS_API_KEY (.env)")
    from elevenlabs.client import ElevenLabs
    return ElevenLabs(api_key=key)


def _err(e):
    status, body = getattr(e, "status_code", None), getattr(e, "body", None)
    msg = f"status={status} body={body if body is not None else str(e)[-300:]}"
    if "missing_permissions" in str(body):
        msg += "\n  -> elevenlabs.io: Developers -> API Keys -> edit your key -> enable 'Voices' / voice generation."
    return msg


def load_voices():
    try:
        with open(VOICES_JSON) as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


def design(speakers):
    chars = sum(len(SPEAKERS[s][2]) for s in speakers)
    print(f"[design] {len(speakers)} speaker(s) x 3 previews, {chars} characters of sample text "
          f"-> roughly {chars * 3} credits (estimate)")
    try:
        if input("Design now? [y/N] ").strip().lower() not in ("y", "j", "yes", "ja"):
            return print("[design] cancelled.")
    except EOFError:
        return print("[design] cancelled.")
    client = _client()
    for s in speakers:
        name, desc, text = SPEAKERS[s]
        try:
            res = client.text_to_voice.design(voice_description=desc, text=text, model_id=TTV_MODEL,
                                              output_format="mp3_44100_128")
        except Exception as e:
            print(f"[design] {s} failed: {_err(e)}")
            if getattr(e, "status_code", None) in (401, 402, 403):
                return
            continue
        folder = os.path.join(DESIGN_DIR, s)
        os.makedirs(folder, exist_ok=True)
        ids = []
        for i, p in enumerate(res.previews, 1):
            with open(os.path.join(folder, f"preview_{i}.mp3"), "wb") as f:
                f.write(base64.b64decode(p.audio_base_64))
            ids.append(p.generated_voice_id)
        with open(os.path.join(folder, "previews.json"), "w") as f:
            json.dump({"generated_voice_ids": ids, "description": desc}, f, indent=2)
        print(f"[design] {s}: {len(ids)} previews -> {folder}")
    print("Next: python design_voices.py --play <speaker>   then   --pick <speaker> <n>")


def play(speaker):
    folder = os.path.join(DESIGN_DIR, speaker)
    player = ["ffplay", "-nodisp", "-autoexit", "-loglevel", "quiet"] if shutil.which("ffplay") else ["mpg123", "-q"]
    files = sorted(f for f in os.listdir(folder) if f.startswith("preview_")) if os.path.isdir(folder) else []
    if not files:
        sys.exit(f"no previews for {speaker} -> python design_voices.py --design {speaker}")
    for f in files:
        print(f"[play] {speaker} {f[:-4].replace('_', ' ')}")
        subprocess.run(player + [os.path.join(folder, f)])


def pick(speaker, n):
    folder = os.path.join(DESIGN_DIR, speaker)
    with open(os.path.join(folder, "previews.json")) as f:
        ids = json.load(f)["generated_voice_ids"]
    gid = ids[n - 1]
    name, desc, _ = SPEAKERS[speaker]
    try:
        v = _client().text_to_voice.create(voice_name=name, voice_description=desc, generated_voice_id=gid,
                                           labels={"project": "desktop_hero", "speaker": speaker})
    except Exception as e:
        sys.exit(f"[pick] failed: {_err(e)}\n(previews expire after a while -> design again)")
    voices = load_voices()
    voices[speaker] = v.voice_id
    with open(VOICES_JSON, "w") as f:
        json.dump(voices, f, indent=2)
    shutil.copy2(os.path.join(folder, f"preview_{n}.mp3"), os.path.join(folder, "chosen.mp3"))
    print(f"[pick] {speaker} -> {v.voice_id} (saved in voices.json)")


if __name__ == "__main__":
    a = sys.argv[1:]
    if a[:1] == ["--design"]:
        names = a[1:] or list(SPEAKERS)
        bad = [s for s in names if s not in SPEAKERS]
        if bad:
            sys.exit(f"unknown speaker {bad}, choose from {list(SPEAKERS)}")
        design(names)
    elif a[:1] == ["--play"] and len(a) == 2 and a[1] in SPEAKERS:
        play(a[1])
    elif a[:1] == ["--pick"] and len(a) == 3 and a[1] in SPEAKERS and a[2] in ("1", "2", "3"):
        pick(a[1], int(a[2]))
    elif a[:1] == ["--list"]:
        print(json.dumps(load_voices(), indent=2) or "{}")
    else:
        print(__doc__)
