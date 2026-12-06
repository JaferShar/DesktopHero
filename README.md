# 🦴 Desktop Hero

**Your desk is the dungeon. Your body is the controller.**

<p align="center"><img src="docs/media/hero.png" width="100%"></p>

*KA:IGNITE hackathon · Companion track + ElevenLabs side track*

## 🎬 Demo

1. [▶ Desktop Hero in action (YouTube Short)](https://youtube.com/shorts/bKMgD3zulE4)

---

## 1 · The problem

We sit for hours. We slouch. We forget to drink.
Reminders get ignored. **Games don't.**

## 2 · The idea

Two cameras watch you work. A little game world runs next to your screen.

| You… | …the game |
|---|---|
| slouch | your **spine** loses life and starts whining |
| drink | the **water** bar fills up |
| sit too long | an **enemy** appears: *stand up!* |
| squat | you **cast a spell** / reel in the fish |
| shout *„Feuerball!“* | your next squat becomes a power spell |

<p align="center"><img src="docs/media/wizard_ambush.png" width="49%"> <img src="docs/media/cute_drink.png" width="49%"></p>

## 3 · Building it, step by step

Small steps, each one a running script:

```
step01 camera → 02 pose → 03 posture angle → 04 posture state → 05 gauges
      → 06 squats → 07 encounters → 08 drinking → 09 voice → the game world
```

**First, the body.** A skeleton, a posture flag, a sip of water.

<p align="center"><img src="docs/media/prototype_posture_drink.gif" width="32%"> <img src="docs/media/prototype_squats.png" width="48%"></p>
<p align="center"><sub>Left: posture GOOD/BAD from the side + drinking detected (sped up). Right: step 6 – squats counted by the knee angle.</sub></p>

**Then, a spine you can touch.** 3D-printed, it gets its own voice in the game.

<p align="center"><img src="docs/media/spine_print.jpeg" width="80%"></p>

**Then, the game** – the same events, wrapped in a story.

## 4 · Three worlds, one logic

Same body, same rules. Only the story changes (switch with one tap).

### ★ The Wizard – squats are spells
<p align="center"><img src="docs/media/wizard.gif" width="80%"></p>

### ♥ Cute – a grumpy donut and a lot of rainbows
<p align="center"><img src="docs/media/cute.gif" width="80%"></p>

### ≋ The Angler – squats reel in the catfish
<p align="center"><img src="docs/media/fishing.gif" width="80%"></p>

## 5 · How it works

```mermaid
flowchart LR
  S[Side camera] -->|MediaPipe Pose| P[Posture score 0..1]
  F[Front camera<br/>OAK-D] -->|MediaPipe Pose| Q[Squats · standing]
  F -->|YOLO11 + wrist at mouth| D[Drinking]
  P & Q & D --> C[core.py<br/>game logic + events]
  C --> G[pygame world<br/>3 themes]
  C --> V[ElevenLabs<br/>voices · sounds · recap]
  M[Microphone] -->|ElevenLabs realtime STT| C
```

`core.py` holds **all** the logic and knows nothing about graphics.
Every theme is just a different skin on the same events.

### Main libraries

| | Library | Used for |
|---|---|---|
| 👁️ | **MediaPipe** Pose Landmarker | skeleton → neck/torso angle, knee angle (squats), wrist-to-mouth |
| 📦 | **Ultralytics YOLO11** | cup / bottle near the mouth = a real sip |
| 📷 | **DepthAI** (Luxonis OAK-D) + **OpenCV** | cameras, threaded, always the newest frame |
| 🎮 | **pygame** | the game world, animations, touch buttons |
| 🔊 | **ElevenLabs** SDK | every voice and sound in the game ([chapter 6](#6--elevenlabs--the-game-has-a-voice)) |

## 6 · ElevenLabs – the game has a voice

> **Every sound in Desktop Hero comes from ElevenLabs, and every sound carries information about your body.**

All of it runs through the **ElevenLabs Python SDK** with our own API key, loaded from `.env` and never committed.

### 🎭 A cast, not a narrator
Every world has its own voice actor, plus one character in every world: **the spine**.

| Character | Voice | Listen |
|---|---|---|
| 🧙 Old wizard mentor | Voice Design | [▶ wizard](desktop_hero/assets/voice_design/wizard/chosen.mp3) |
| 🧚 Glitter fairy (Cute) | Voice Design | [▶ fairy](desktop_hero/assets/voice_design/cute/chosen.mp3) |
| 🎣 Calm old angler | Voice Design | [▶ angler](desktop_hero/assets/voice_design/fishing/chosen.mp3) |
| 🦴 The whiny spine | Voice Design | [▶ spine](desktop_hero/assets/voice_design/spine/chosen.mp3) |

**Voice Design** (`eleven_ttv_v3`): we described each character in one sentence, generated 3 previews and picked the best by ear.
We also tried voices from the **Voice Library**, and the pre-made voice *Adam* is the fallback.

### 🗣️ Text to Speech, with feelings
Game events become German sentences (`eleven_v4 → v3 → multilingual_v2` fallback).
**Audio tags** come from the game state:

| Game state | Tag |
|---|---|
| enemy sneaks up | `[whispers]` |
| victory | `[excited]` |
| water low | `[tired]` |
| you keep slouching | mentor gets `[annoyed]` · spine goes `[sighs]` → `[frustrated]` → `[crying]` |

### 🎤 Speech to Text, in real time
`python main.py --mic`: shout **„Feuerball!“** and your next squat becomes a power spell. Say **„Ich hab getrunken“** to log a drink.
Uses the realtime model `scribe_v2_realtime`. A level gate sends audio only while someone speaks.

### 💥 Sound Effects
One set per world from text prompts (`eleven_text_to_sound_v2`), plus a looping ambience:
[▶ spell](desktop_hero/assets/sfx/wizard/spell_cast.mp3) · [▶ power spell](desktop_hero/assets/sfx/wizard/power_spell.mp3) · [▶ enemy appears](desktop_hero/assets/sfx/wizard/enemy_appear.mp3) · [▶ fish bites](desktop_hero/assets/sfx/fishing/bite.mp3) · [▶ reel](desktop_hero/assets/sfx/fishing/reel.mp3) · [▶ catch](desktop_hero/assets/sfx/fishing/catch.mp3)

### 📻 Text to Dialogue: the radio play
Press `r`, or just quit: mentor and spine talk about **your** session (squats, sips, posture, enemies, fish) in a radio play under 45 seconds.

### 🎨 Images
We also used ElevenLabs image generation for some of the sprite art.

### 💾 Demo-proof
Everything except the recap is generated **once** (`--prefetch`) and cached on disk.
The live demo never waits for the network and keeps running offline.

> *„Ich bin eine Wirbelsäule, keine Banane! Setz dich gerade hin!“* – the spine

<p align="center"><img src="docs/media/fishing_victory.png" width="60%"></p>

## Run it

```bash
conda activate desktopHero
cd desktop_hero
python main.py            # game · keys: e = enemy, d = drink, 1/2/3 = world, r = recap
python main.py --mic      # + shout spells
python main_debug.py      # same game with skeleton + debug panel
```

---

## 🎬 Post-credits scene: the robot arm

<p align="center"><img src="docs/media/robot_pen_x3.gif" width="40%"></p>
<p align="center"><sub><b>×3 speed.</b> First the digital twin plans the move, then the real arm hands over the pen.</sub></p>

We also taught a **NormaCore ElRobot** arm to help at the desk. Claude picks and places objects
through an **MCP server**. Every move is checked in a **MuJoCo** simulation first, then runs on the real arm
(real → sim → real).

<p align="center"><img src="docs/media/robot_twin.png" width="60%"></p>
<p align="center"><sub>The twin in MuJoCo, next to its wrist and top cameras.</sub></p>

It worked, but it felt forced next to the game, so we cut it from the project.
The code is still here: [`desktop_hero_sim/`](desktop_hero_sim/).
