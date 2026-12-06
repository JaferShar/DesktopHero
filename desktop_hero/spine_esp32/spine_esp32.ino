// spine_esp32 – the physical spine: one STS3215 bus servo, driven from the posture value.
//
// Wiring (Arduino Nano ESP32 -> bus-servo adapter):
//   D1 (TX) -> adapter RX,  D0 (RX) -> adapter TX,  GND <-> GND.  Servo ID 1 (see "id").
//
// The PC sends the target flex 0..1 (0 = straight, 1 = max flex) about 20x per second:
//   f 0.42
// A PID loop (50 Hz) moves the servo smoothly towards it: PID on (target - present position)
// gives a velocity, limited by vmax/amax; the setpoint follows that velocity.
//
// Commands (one per line, USB serial 115200):
//   f X            target flex 0..1 (starts the control loop, torque on)
//   off            torque off, control loop stops (servo goes limp)
//   pos            present position in ticks
//   cal straight   store the present position as "straight" (flex 0)   } stored in flash
//   cal flex       store the present position as "max flex" (flex 1)   }
//   kp X / ki X / kd X / vmax X / amax X   tuning (live)
//   save           store the tuning in flash
//   status         one status line
//   log on|off     status line every control cycle (for plots)
//   go N           move to tick N slowly (stops the control loop) – for calibrating
//   scan / id N    find / select the servo ID
//   rd A [N]       read N raw registers from address A (40 = torque enable)
// Safety: targets are clamped to [straight, flex]; with no "f" for 1 s the target becomes 0 (straight).
#include <Preferences.h>

const long BUS_BAUD = 1000000;
const uint32_t PERIOD_MS = 20;        // 50 Hz control loop
const uint32_t WATCHDOG_MS = 1000;    // no "f" for this long -> target 0
const int MAX_LEAD = 400;             // setpoint never runs further than this ahead of the servo

Preferences prefs;
uint8_t sid = 1;
int calStraight = -1, calFlex = -1;
float kp = 3.0, ki = 0.0, kd = 0.05;   // velocity [ticks/s] = kp*e + ki*int(e) + kd*de/dt
float vmax = 800, amax = 3000;        // ticks/s, ticks/s^2

bool active = false, logging = false;
float flexTarget = 0;                 // 0..1
float sp = 0, vel = 0, integ = 0;     // setpoint (ticks), velocity, integral
int lastPos = -1;
uint32_t lastF = 0, lastTick = 0;

// ---------------------------------------------------------------- bus
uint8_t lastTx[24]; uint8_t lastTxLen = 0;   // to ignore an echo of our own packet

void sendPacket(uint8_t id, uint8_t instr, const uint8_t *p, uint8_t n) {
  uint8_t len = n + 2, sum = id + len + instr;
  while (Serial1.available()) Serial1.read();
  lastTxLen = 0;
  lastTx[lastTxLen++] = 0xFF; lastTx[lastTxLen++] = 0xFF;
  lastTx[lastTxLen++] = id; lastTx[lastTxLen++] = len; lastTx[lastTxLen++] = instr;
  for (uint8_t i = 0; i < n && lastTxLen < 23; i++) lastTx[lastTxLen++] = p[i];
  Serial1.write(0xFF); Serial1.write(0xFF);
  Serial1.write(id); Serial1.write(len); Serial1.write(instr);
  for (uint8_t i = 0; i < n; i++) { Serial1.write(p[i]); sum += p[i]; }
  Serial1.write((uint8_t)~sum);
  lastTx[lastTxLen++] = (uint8_t)~sum;
  Serial1.flush();
}

// Reads a status packet from `id`; returns number of data bytes or -1.
int readReply(uint8_t id, uint8_t *data, uint8_t maxn) {
  unsigned long t0 = millis();
  uint8_t buf[64]; int n = 0;
  while (millis() - t0 < 10) {
    while (Serial1.available() && n < (int)sizeof(buf)) buf[n++] = Serial1.read();
    for (int i = 0; i + 5 < n; i++) {
      if (buf[i] != 0xFF || buf[i+1] != 0xFF || buf[i+2] != id) continue;
      uint8_t len = buf[i+3];
      if (i + 4 + len > n) break;
      if (len + 4 == lastTxLen && memcmp(buf + i, lastTx, lastTxLen) == 0) { i += lastTxLen - 1; continue; }
      uint8_t sum = id + len;
      for (int k = 0; k < len - 1; k++) sum += buf[i+4+k];
      if ((uint8_t)~sum != buf[i+3+len]) continue;
      int nd = len - 2;
      for (int k = 0; k < nd && k < maxn; k++) data[k] = buf[i+5+k];
      return nd;
    }
  }
  return -1;
}

bool ping(uint8_t id) {
  sendPacket(id, 0x01, nullptr, 0);
  uint8_t d[4];
  return readReply(id, d, 4) >= 0;
}

int readPos() {
  uint8_t p[2] = {56, 2};
  sendPacket(sid, 0x02, p, 2);
  uint8_t d[4];
  if (readReply(sid, d, 4) != 2) return -1;
  return d[0] | (d[1] << 8);
}

void writeReg(uint8_t addr, const uint8_t *v, uint8_t n) {
  uint8_t p[16]; p[0] = addr;
  memcpy(p + 1, v, n);
  sendPacket(sid, 0x03, p, n + 1);
  uint8_t d[4]; readReply(sid, d, 4);
}

// addr 41: acceleration, goal position (2), goal time (2), goal speed (2). Writing it turns torque on.
void writeGoal(int pos, int speed, int acc) {
  pos = constrain(pos, 0, 4095);
  uint8_t v[7] = {(uint8_t)acc, (uint8_t)(pos & 0xFF), (uint8_t)(pos >> 8), 0, 0,
                  (uint8_t)(speed & 0xFF), (uint8_t)(speed >> 8)};
  writeReg(41, v, 7);
}

void torqueOff() { uint8_t v = 0; writeReg(40, &v, 1); }

// ---------------------------------------------------------------- control
bool calibrated() { return calStraight >= 0 && calFlex >= 0 && calStraight != calFlex; }
int lo() { return min(calStraight, calFlex); }
int hi() { return max(calStraight, calFlex); }
float flexToTicks(float f) { return calStraight + constrain(f, 0.0f, 1.0f) * (calFlex - calStraight); }

// Present position unwrapped around the calibrated range, so that a straight end at 0
// reading 4095 counts as -1 (and not as "far beyond max flex"). False = no servo reply.
bool readPosU(int &p) {
  p = readPos();
  if (p < 0) return false;
  if (calibrated()) {
    int mid = (lo() + hi()) / 2;
    if (p - mid > 2048) p -= 4096;
    else if (mid - p > 2048) p += 4096;
  }
  return true;
}

void startControl() {
  int p;
  if (!readPosU(p)) { Serial.println("ERR no servo reply"); return; }
  sp = constrain(p, lo(), hi());
  vel = 0; integ = 0; lastPos = p;
  active = true;
  Serial.println("control on");
}

void stopControl() { active = false; vel = 0; integ = 0; }

void controlStep(float dt) {
  if (millis() - lastF > WATCHDOG_MS) flexTarget = 0;
  int p;
  if (!readPosU(p)) return;                    // missed reply: keep the last goal
  float target = flexToTicks(flexTarget);
  float e = target - p;
  float dmeas = (p - lastPos) / dt;            // derivative on measurement (no kick on target jumps)
  lastPos = p;

  if (ki > 0 && fabs(vel) < vmax) integ = constrain(integ + e * dt, -vmax / ki, vmax / ki);
  float v = kp * e + ki * integ - kd * dmeas;
  v = constrain(v, -vmax, vmax);
  float dv = constrain(v - vel, -amax * dt, amax * dt);   // acceleration limit
  vel += dv;

  sp += vel * dt;
  sp = constrain(sp, p - MAX_LEAD, p + MAX_LEAD);         // blocked spine: don't wind up
  sp = constrain(sp, lo(), hi());
  if ((sp == lo() && vel < 0) || (sp == hi() && vel > 0)) vel = 0;
  writeGoal((int)lround(sp), 0, 0);                       // small steps; speed 0 = servo max

  if (logging) {
    Serial.printf("L %lu %.3f %.0f %.0f %d %.0f\n", millis(), flexTarget, target, sp, p, vel);
  }
}

// ---------------------------------------------------------------- commands
void printStatus() {
  int p = lastPos;
  if (!active && !readPosU(p)) p = -9999;
  Serial.printf("status active=%d f=%.3f pos=%d sp=%.0f vel=%.0f straight=%d flex=%d "
                "kp=%.3f ki=%.3f kd=%.3f vmax=%.0f amax=%.0f id=%d\n",
                active, flexTarget, p, sp, vel, calStraight, calFlex, kp, ki, kd, vmax, amax, sid);
}

void handle(String c) {
  c.trim();
  if (!c.length()) return;
  static const char *OWN[] = {"status ", "ERR", "?", "pos ", "reg ", "cal ", "torque", "control",
                              "goal ", "spine", "found", "no servo", "L ", "saved", "ID "};
  for (const char *o : OWN) if (c.startsWith(o) && !c.startsWith("cal straight") && !c.startsWith("cal flex")) return;
  if (c.startsWith("f ")) {
    if (!calibrated()) { Serial.println("ERR not calibrated (cal straight / cal flex)"); return; }
    flexTarget = constrain(c.substring(2).toFloat(), 0.0f, 1.0f);
    lastF = millis();
    if (!active) startControl();
  } else if (c == "off") {
    stopControl(); torqueOff(); Serial.println("torque off");
  } else if (c == "pos") {
    int p = lastPos;
    if (!active && !readPosU(p)) { Serial.println("ERR no servo reply"); return; }
    Serial.printf("pos %d\n", p);
  } else if (c == "cal straight" || c == "cal flex") {
    if (active) { Serial.println("ERR send off first"); return; }
    int p = readPos();
    if (p < 0) { Serial.println("ERR no servo reply"); return; }
    if (c == "cal straight") { calStraight = p; prefs.putInt("straight", p); }
    else { calFlex = p; prefs.putInt("flex", p); }
    Serial.printf("cal straight=%d flex=%d\n", calStraight, calFlex);
  } else if (c.startsWith("kp ")) { kp = c.substring(3).toFloat(); printStatus(); }
  else if (c.startsWith("ki ")) { ki = c.substring(3).toFloat(); integ = 0; printStatus(); }
  else if (c.startsWith("kd ")) { kd = c.substring(3).toFloat(); printStatus(); }
  else if (c.startsWith("vmax ")) { vmax = c.substring(5).toFloat(); printStatus(); }
  else if (c.startsWith("amax ")) { amax = c.substring(5).toFloat(); printStatus(); }
  else if (c == "save") {
    prefs.putFloat("kp", kp); prefs.putFloat("ki", ki); prefs.putFloat("kd", kd);
    prefs.putFloat("vmax", vmax); prefs.putFloat("amax", amax);
    Serial.println("saved");
  } else if (c == "status") printStatus();
  else if (c == "log on") logging = true;
  else if (c == "log off") logging = false;
  else if (c.startsWith("go ")) {
    stopControl();
    int n = constrain(c.substring(3).toInt(), 0, 4095);
    writeGoal(n, 300, 20);
    Serial.printf("goal %d\n", n);
  } else if (c.startsWith("rd ")) {            // rd ADDR [N]: raw register read (debug)
    int sp1 = c.indexOf(' ', 3);
    uint8_t addr = c.substring(3, sp1 < 0 ? c.length() : sp1).toInt();
    uint8_t n = sp1 < 0 ? 1 : constrain(c.substring(sp1 + 1).toInt(), 1, 8);
    uint8_t p[2] = {addr, n}, d[8];
    sendPacket(sid, 0x02, p, 2);
    int got = readReply(sid, d, 8);
    if (got < 0) { Serial.println("ERR no servo reply"); return; }
    Serial.printf("reg %d:", addr);
    for (int i = 0; i < got; i++) Serial.printf(" %d", d[i]);
    Serial.println();
  } else if (c == "scan") {
    bool any = false;
    for (int i = 0; i <= 20; i++) if (ping(i)) { Serial.printf("found ID %d\n", i); any = true; }
    if (!any) Serial.println("no servo found");
  } else if (c.startsWith("id ")) {
    sid = c.substring(3).toInt(); prefs.putUChar("id", sid); Serial.printf("ID %d\n", sid);
  } else Serial.println("? commands: f X | off | pos | cal straight | cal flex | kp/ki/kd/vmax/amax X | save | status | log on|off | go N | scan | id N");
}

String line;

void setup() {
  Serial.begin(115200);
  Serial1.begin(BUS_BAUD, SERIAL_8N1, D0, D1);
  prefs.begin("spine", false);
  sid = prefs.getUChar("id", 1);
  calStraight = prefs.getInt("straight", -1);
  calFlex = prefs.getInt("flex", -1);
  kp = prefs.getFloat("kp", kp); ki = prefs.getFloat("ki", ki); kd = prefs.getFloat("kd", kd);
  vmax = prefs.getFloat("vmax", vmax); amax = prefs.getFloat("amax", amax);
  delay(300);
  Serial.println("spine ready");
}

void loop() {
  while (Serial.available()) {                // non-blocking line reader (\n or \r)
    char ch = Serial.read();
    if (ch == '\n' || ch == '\r') { handle(line); line = ""; }
    else if (line.length() < 64) line += ch;
  }
  uint32_t now = millis();
  if (now - lastTick >= PERIOD_MS) {
    float dt = (now - lastTick) / 1000.0f;
    lastTick = now;
    if (active && dt < 0.2f) controlStep(dt);
  }
}
