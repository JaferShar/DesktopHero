"""
mic.py – shout spells: microphone -> ElevenLabs realtime speech to text -> game commands.

  "Feuerball!" (or Kraftzauber / Glitzerherz / Kraftzug) during a fight -> power spell loaded for 3 s
  "Ich hab getrunken" / "Prost"                                         -> drink (like key d)

  python mic.py --level     show the microphone level (free, no API) – to tune DH_MIC_GATE
  python mic.py --test      live: prints what is understood + the recognized commands (Ctrl+C = stop)
  python main.py --mic      in the game (keyboard still works: p = Feuerball, d = drunk)

Audio comes from `arecord` (16 kHz mono). A simple level gate sends audio only while someone speaks
(saves money: realtime transcription is billed by audio time). Any error -> message, game keeps running.
"""
import array
import asyncio
import base64
import math
import os
import queue
import re
import shutil
import subprocess
import sys
import threading
import time

import voice  # noqa: F401  (loads .env -> ELEVENLABS_API_KEY)

STT_MODEL = os.environ.get("DH_STT_MODEL", "scribe_v2_realtime")
RATE = 16000
CHUNK = 3200                                     # 100 ms of 16-bit mono
GATE = int(os.environ.get("DH_MIC_GATE", "1500"))  # RMS level (0..32767) that counts as speech
HANGOVER = 1.0                                   # s to keep sending after the last loud chunk
PREROLL = 3                                      # chunks kept before the gate opens (catches the first syllable)
COMMANDS = {
    "power": ("feuerball", "kraftzauber", "glitzerherz", "kraftzug"),
    "drink": ("getrunken", "prost"),
}
KEYTERMS = ["Feuerball", "Kraftzauber", "Glitzerherz", "Kraftzug", "getrunken", "Prost"]


def find_commands(text):
    """text -> {command: how often it occurs}"""
    t = re.sub(r"[^a-zäöüß ]", " ", text.lower())
    return {cmd: sum(t.count(w) for w in words) for cmd, words in COMMANDS.items()}


def rms(chunk):
    a = array.array("h", chunk[: len(chunk) // 2 * 2])
    return math.sqrt(sum(x * x for x in a) / len(a)) if a else 0.0


def record_cmd():
    if os.environ.get("DH_MIC_CMD"):
        return os.environ["DH_MIC_CMD"].split()
    if shutil.which("arecord"):
        return ["arecord", "-q", "-f", "S16_LE", "-r", str(RATE), "-c", "1", "-t", "raw"]
    if shutil.which("pw-record"):
        return ["pw-record", "--rate", str(RATE), "--channels", "1", "--format", "s16", "-"]
    return None


class Mic:
    """Background listener. drain() -> list of commands ("power" / "drink") since the last call."""

    def __init__(self, verbose=False):
        self.verbose = verbose
        self.status = "starting"
        self.last_text = ""
        self._cmds = queue.Queue()
        self._seen = {}
        self._proc = None
        self._stop = False
        threading.Thread(target=self._thread, daemon=True).start()

    def drain(self):
        out = []
        while True:
            try:
                out.append(self._cmds.get_nowait())
            except queue.Empty:
                return out

    def close(self):
        self._stop = True
        if self._proc and self._proc.poll() is None:
            self._proc.terminate()

    # ---------------------------------------------------------------- internals
    def _on_text(self, data, committed):
        text = data.get("text") or data.get("transcript") or ""
        if text:
            self.last_text = text
            if self.verbose:
                print(f"[mic] {'FINAL ' if committed else '      '}{text}")
        for cmd, n in find_commands(text).items():
            if n > self._seen.get(cmd, 0):
                self._seen[cmd] = n
                self._cmds.put(cmd)
                print(f"[mic] command: {cmd}  ({text!r})")
        if committed:
            self._seen = {}                       # next segment starts counting from zero

    def _on_error(self, data):
        print(f"[mic] error: {data}")
        if any(w in str(data).lower() for w in ("auth", "permission", "quota", "unaccepted")):
            self.status = "error"
            self._stop = True

    def _thread(self):
        try:
            asyncio.run(self._main())
        except Exception as e:
            print(f"[mic] not available: {str(e)[:200]}  -> keyboard: p = Feuerball, d = getrunken")
            self.status = "error"
        finally:
            self.close()

    async def _main(self):
        key = os.getenv("ELEVENLABS_API_KEY")
        cmd = record_cmd()
        if not key or not cmd:
            raise RuntimeError("no ELEVENLABS_API_KEY" if not key else "no recorder (arecord / pw-record)")
        from elevenlabs.client import ElevenLabs
        from elevenlabs.realtime.connection import RealtimeEvents
        from elevenlabs.realtime.scribe import AudioFormat, CommitStrategy

        client = ElevenLabs(api_key=key)
        conn = await client.speech_to_text.realtime.connect({
            "model_id": STT_MODEL, "audio_format": AudioFormat.PCM_16000, "sample_rate": RATE,
            "commit_strategy": CommitStrategy.VAD, "vad_silence_threshold_secs": 0.5,
            "language_code": "de", "keyterms": KEYTERMS,
        })
        conn.on(RealtimeEvents.PARTIAL_TRANSCRIPT, lambda d: self._on_text(d, False))
        conn.on(RealtimeEvents.COMMITTED_TRANSCRIPT, lambda d: self._on_text(d, True))
        conn.on(RealtimeEvents.ERROR, self._on_error)
        self._proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
        self.status = "listening"
        print(f"[mic] listening ({STT_MODEL}, gate {GATE}) – say 'Feuerball!' in a fight or 'Ich hab getrunken'")
        loop = asyncio.get_running_loop()
        pre, open_until, silence = [], 0.0, b"\0" * CHUNK
        try:
            while not self._stop:
                chunk = await loop.run_in_executor(None, self._proc.stdout.read, CHUNK)
                if not chunk:
                    raise RuntimeError("microphone stream ended")
                now = time.monotonic()
                if rms(chunk) >= GATE:
                    if now >= open_until:                    # gate opens: send the pre-roll first
                        for c in pre:
                            await conn.send({"audio_base_64": base64.b64encode(c).decode()})
                    open_until = now + HANGOVER
                if now < open_until:
                    await conn.send({"audio_base_64": base64.b64encode(chunk).decode()})
                    pre = []
                    if now + 0.1 >= open_until:              # gate closes: a bit of silence lets VAD commit
                        for _ in range(6):
                            await conn.send({"audio_base_64": base64.b64encode(silence).decode()})
                else:
                    pre = (pre + [chunk])[-PREROLL:]
        finally:
            await conn.close()


def show_level():
    cmd = record_cmd()
    if not cmd:
        sys.exit("no recorder found (arecord / pw-record)")
    proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
    print(f"Speak / stay quiet. Gate = {GATE} (set with DH_MIC_GATE=...). Ctrl+C = stop")
    try:
        while True:
            chunk = proc.stdout.read(CHUNK)
            if not chunk:
                sys.exit("microphone stream ended")
            r = rms(chunk)
            print(f"\r{int(r):6d} {'#' * min(60, int(r / 100)):60s} {'SPEECH' if r >= GATE else '      '}", end="", flush=True)
    except KeyboardInterrupt:
        print()
    finally:
        proc.terminate()


if __name__ == "__main__":
    if "--level" in sys.argv:
        show_level()
    elif "--test" in sys.argv:
        m = Mic(verbose=True)
        try:
            while m.status != "error":
                time.sleep(0.2)
                m.drain()
        except KeyboardInterrupt:
            pass
        m.close()
    else:
        print(__doc__)
