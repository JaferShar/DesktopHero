"""
modules/encounters.py – random enemy encounters.

Flow:
  IDLE     -> random encounter (or trigger())
  AMBUSH   -> enemy appears: "Stand up!" countdown (STAND_UP_TIME)
              countdown over and still seated -> enemy hits you every AMBUSH_HIT_EVERY seconds
  FIGHT    -> you're standing: every rep of the enemy's exercise = 1 damage to the enemy
              no rep for IDLE_HIT_AFTER seconds -> enemy hits you
  VICTORY  -> enemy HP 0: reward, short display, then back to IDLE

update(...) returns events for voice/log, e.g.
  ("encounter", "slime"), ("player_hit", 2), ("enemy_hit", 1), ("victory", "slime"), ("defeat", None)
"""
import random

from modules.exercises.squat import Squat

# --- tuning for the demo -----------------------------------------------------
ENCOUNTER_GAP = (45.0, 90.0)   # seconds between encounters (random)
STAND_UP_TIME = 5.0            # time to stand up
AMBUSH_HIT_EVERY = 2.0         # seated after the countdown: hit every 2 s
IDLE_HIT_AFTER = 6.0           # in the fight: no rep for this long -> hit
HIT_DAMAGE = 2                 # 2 points = 1 heart
VICTORY_SHOW = 3.0             # how long "Victory!" stays on screen
REWARD_STAMINA = 4
REWARD_LIFE = 2
# Mana (the "stamina" gauge): squats OUTSIDE fights charge it.
# In a fight, a squat with enough mana becomes a POWER SPELL: double damage, costs mana.
POWER_COST = 4                 # 4 points = 2 icons
POWER_DAMAGE = 2
# Shout spell (mic.py, or key p): "Feuerball!" in a fight loads a power spell for SHOUT_WINDOW seconds;
# the next squat becomes a power spell for only SHOUT_COST mana (voice + body together).
SHOUT_WINDOW = 3.0
SHOUT_COST = POWER_COST // 2
NORMAL_DAMAGE = 1
# ---------------------------------------------------------------------------

# Enemy types: name -> (HP, exercise class). Push-ups later: ("golem", 6, Pushup)
ENEMY_TYPES = {
    "slime": {"hp": 5, "exercise": Squat, "title": "Schleim"},
    "bat": {"hp": 7, "exercise": Squat, "title": "Fledermaus"},
    "golem": {"hp": 9, "exercise": Squat, "title": "Golem"},       # later: Pushup
}


class Enemy:
    def __init__(self, kind):
        spec = ENEMY_TYPES[kind]
        self.kind = kind
        self.title = spec["title"]
        self.max_hp = spec["hp"]
        self.hp = spec["hp"]
        self.exercise = spec["exercise"]()
        self.hit_flash_until = 0.0


class EncounterManager:
    def __init__(self, now, gauges):
        self.gauges = gauges
        self.state = "IDLE"
        self.enemy = None
        self.state_since = now
        self.next_encounter = now + random.uniform(*ENCOUNTER_GAP)
        self.last_player_hit = 0.0
        self.player_hit_flash_until = 0.0
        self.last_rep_time = now
        self.wins = 0
        self.last_hit_power = False     # was the last hit a power spell? (for the animation)
        self.shout_until = -1.0         # "Feuerball!" shouted -> power spell loaded until then

    # --- control ----------------------------------------------------------
    def trigger(self, now, kind=None):
        """Start an encounter right away (key 'e', or later via voice/Claude)."""
        if self.state in ("AMBUSH", "FIGHT"):
            return []
        kind = kind or random.choice(list(ENEMY_TYPES))
        self.enemy = Enemy(kind)
        self._set_state("AMBUSH", now)
        return [("encounter", kind)]

    def shout(self, now):
        """'Feuerball!' -> load a power spell for the next squat. Only in a fight. Returns True if loaded."""
        if self.state != "FIGHT":
            return False
        self.shout_until = now + SHOUT_WINDOW
        return True

    def shout_loaded(self, now):
        return self.state == "FIGHT" and now < self.shout_until

    def _set_state(self, state, now):
        self.state = state
        self.state_since = now

    def _hit_player(self, now):
        self.gauges.life.add(-HIT_DAMAGE)
        self.last_player_hit = now
        self.player_hit_flash_until = now + 0.25
        events = [("player_hit", HIT_DAMAGE)]
        if self.gauges.life.value <= 0:
            events.append(("defeat", self.enemy.kind))
            self.enemy = None
            self._set_state("IDLE", now)
            self.gauges.life.add(10)          # respawn with half life
            self.next_encounter = now + random.uniform(*ENCOUNTER_GAP)
        return events

    # --- per frame ----------------------------------------------------------
    def update(self, now, kps, standing):
        events = []

        if self.state == "IDLE":
            if now >= self.next_encounter:
                events += self.trigger(now)

        elif self.state == "AMBUSH":
            if standing:
                self._set_state("FIGHT", now)
                self.last_rep_time = now
                events.append(("fight", self.enemy.kind))
            elif now - self.state_since > STAND_UP_TIME and now - self.last_player_hit > AMBUSH_HIT_EVERY:
                events += self._hit_player(now)

        elif self.state == "FIGHT":
            if self.enemy.exercise.update(kps, now):
                shouted = now < self.shout_until
                cost = SHOUT_COST if shouted else POWER_COST
                power = self.gauges.stamina.value >= cost
                self.shout_until = -1.0
                if power:
                    self.gauges.stamina.add(-cost)
                    events.append(("power_spell", self.enemy.kind))
                self.last_hit_power = power
                self.enemy.hp -= POWER_DAMAGE if power else NORMAL_DAMAGE
                self.enemy.hit_flash_until = now + 0.2
                self.last_rep_time = now
                events.append(("enemy_hit", max(self.enemy.hp, 0)))
                if self.enemy.hp <= 0:
                    self.wins += 1
                    self.gauges.stamina.add(REWARD_STAMINA)
                    self.gauges.life.add(REWARD_LIFE)
                    events.append(("victory", self.enemy.kind))
                    self._set_state("VICTORY", now)
            elif now - self.last_rep_time > IDLE_HIT_AFTER:
                self.last_rep_time = now
                events += self._hit_player(now)

        elif self.state == "VICTORY":
            if now - self.state_since > VICTORY_SHOW:
                self.enemy = None
                self._set_state("IDLE", now)
                self.next_encounter = now + random.uniform(*ENCOUNTER_GAP)

        return events
