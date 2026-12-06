# 🦴 Desktop Hero

**Your desk is the dungeon. Your body is the controller.**

<p align="center"><img src="docs/media/hero.png" width="100%"></p>

*KA:IGNITE hackathon · Companion track + ElevenLabs side track*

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
| 🔊 | **ElevenLabs** | every sound in the game (below) |

### ElevenLabs – every sound reacts to your body

| API | In the game |
|---|---|
| **Voice Design** | one narrator per world + a whiny voice for the **spine** |
| **Text to Speech** (v3 audio tags) | emotions from the game state: `[whispers]` on ambush, `[excited]` on victory, the spine goes `[sighs]` → `[frustrated]` → `[crying]` |
| **Sound Effects** | spells, hits, splashes, ambience – per world |
| **Text to Dialogue** | end of session: a short **radio play** where mentor and spine recap your day |
| **Realtime Speech to Text** | shout *„Feuerball!“* to charge a power spell |

> *„Ich bin eine Wirbelsäule, keine Banane! Setz dich gerade hin!“* – the spine

Everything is generated once and cached, so the live demo never waits for the network.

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

<p align="center"><img src="docs/media/robot_twin.png" width="70%"></p>
<p align="center"><sub>Digital twin of the arm in MuJoCo, next to its wrist and top cameras.</sub></p>

We also taught a **NormaCore ElRobot** arm to work on the desk: Claude picks and places objects
through an **MCP server**, every move is checked in a **MuJoCo** simulation first, then runs on the real arm
(real → sim → real).

It worked – but it felt forced next to the game, so we cut it from the project.
The code is still here: [`desktop_hero_sim/`](desktop_hero_sim/).
