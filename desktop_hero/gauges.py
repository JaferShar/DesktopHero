"""
gauges.py – the three displays: Life (posture), Food (water), Stamina (exercise).

Each gauge has 0..20 points (= 10 icons, every icon is 2 points).
All rates are set FOR THE DEMO (fast). Turn them down for real use.
"""
MAX_POINTS = 20

# --- tuning (points per second) ---------------------------------------------
LIFE_DAMAGE_PER_S = 1.0      # bad posture: lose 1 point per second
LIFE_REGEN_PER_S = 0.5       # good posture: slowly regenerate
FOOD_DECAY_PER_S = 20 / 180  # empty after 3 minutes (demo)
STAMINA_DECAY_PER_S = 20 / 600  # empty after 10 minutes without exercise
DRINK_POINTS = 6             # one sip/drink
REP_POINTS = 2               # one squat = 1 full bolt (2 points)
LOW_THRESHOLD = 6            # below this -> "low" warning (3 icons)
# ---------------------------------------------------------------------------


class Gauge:
    def __init__(self, name, value=MAX_POINTS):
        self.name = name
        self.value = float(value)
        self._was_low = self.value < LOW_THRESHOLD

    def add(self, delta):
        self.value = max(0.0, min(MAX_POINTS, self.value + delta))

    def check_low(self):
        """Returns 'low', 'recovered' or None – only when the state changes."""
        low = self.value < LOW_THRESHOLD
        if low and not self._was_low:
            self._was_low = True
            return "low"
        if not low and self._was_low:
            self._was_low = False
            return "recovered"
        return None


class Gauges:
    def __init__(self):
        self.life = Gauge("life")
        self.food = Gauge("food")
        self.stamina = Gauge("stamina", value=MAX_POINTS / 2)

    def update(self, dt, posture_state=None, posture_score=None):
        """
        dt = seconds since the last call. Returns a list of events, e.g. [('food', 'low')].

        posture_score (0..1) is a GRADIENT:
          1.0 -> full regeneration, 0.5 -> neutral, 0.0 -> full damage, linear in between.
        Without a score the old GOOD/BAD logic applies (step 5).
        """
        if posture_score is not None:
            rate = (posture_score - 0.5) * 2.0           # -1 .. +1
            if rate < 0:
                self.life.add(rate * LIFE_DAMAGE_PER_S * dt)
            else:
                self.life.add(rate * LIFE_REGEN_PER_S * dt)
        elif posture_state == "BAD":
            self.life.add(-LIFE_DAMAGE_PER_S * dt)
        elif posture_state == "GOOD":
            self.life.add(LIFE_REGEN_PER_S * dt)
        self.food.add(-FOOD_DECAY_PER_S * dt)
        self.stamina.add(-STAMINA_DECAY_PER_S * dt)

        events = []
        for g in (self.life, self.food, self.stamina):
            ev = g.check_low()
            if ev:
                events.append((g.name, ev))
        return events

    def drink(self):
        self.food.add(DRINK_POINTS)

    def rep(self):
        self.stamina.add(REP_POINTS)
