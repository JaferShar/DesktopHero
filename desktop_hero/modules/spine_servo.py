"""
modules/spine_servo.py – the physical spine (STS3215 on the Nano ESP32, firmware spine_esp32/).

Sends the target flex 0..1 to the ESP32 about 20x per second; the PID loop on the ESP32 moves
the servo smoothly. 0 = straight, 1 = max flex (the ends are calibrated on the ESP32).

    spine = SpineServo()           # finds the ESP32 by USB id; without it: warning, does nothing
    spine.set_score(posture.score) # posture score 1 = good -> flex 0; None (nobody seen) -> flex 0
    spine.close()                  # sends flex 0 once more

Quick test without camera:
    python modules/spine_servo.py 0.3        hold flex 0.3 (Ctrl-C: back to 0)
    python modules/spine_servo.py sweep      0 -> 1 -> 0 slowly
"""
import threading
import time

ESP32_VID_PID = (0x2341, 0x0070)    # Arduino Nano ESP32 (its USB name changes after a reset)


def find_port():
    """The Nano ESP32's serial port, found by USB vendor/product id; None if not plugged in."""
    from serial.tools import list_ports
    for p in sorted(list_ports.comports(), key=lambda p: p.device):
        if (p.vid, p.pid) == ESP32_VID_PID:
            return p.device
    return None


class SpineServo:
    def __init__(self, port=None, rate=20.0, verbose=False):
        self.flex = 0.0
        self.rate = rate
        self.verbose = verbose
        self.ser = None
        self._stop = threading.Event()
        try:
            import serial
        except ImportError:
            print("[spine] pyserial missing -> physical spine off")
            return
        if port is None:
            port = find_port()
        if port is None:
            print("[spine] ESP32 not found -> physical spine off")
            return
        try:
            self.ser = serial.Serial(port, 115200, timeout=0.1, write_timeout=0.2)
        except Exception as e:                      # busy / permission
            print(f"[spine] cannot open {port}: {e} -> physical spine off")
            return
        print(f"[spine] connected: {port}")
        threading.Thread(target=self._send_loop, daemon=True).start()
        threading.Thread(target=self._read_loop, daemon=True).start()

    @property
    def connected(self):
        return self.ser is not None

    def set_flex(self, flex):
        """flex 0..1 (0 = straight); None = straight."""
        self.flex = 0.0 if flex is None else max(0.0, min(1.0, float(flex)))

    def set_score(self, score):
        """posture score (1 = good posture) -> flex = 1 - score."""
        self.set_flex(None if score is None else 1.0 - score)

    def send(self, line):
        if self.ser:
            try:
                self.ser.write((line + "\n").encode())
            except Exception as e:
                print(f"[spine] write failed: {e}")

    def _send_loop(self):
        while not self._stop.is_set():
            self.send(f"f {self.flex:.3f}")
            time.sleep(1.0 / self.rate)

    def _read_loop(self):
        while not self._stop.is_set() and self.ser:
            try:
                line = self.ser.readline().decode(errors="replace").strip()
            except Exception:
                break
            if line and (self.verbose or line.startswith("ERR")):
                print(f"[spine] {line}")

    def close(self):
        if not self.ser:
            return
        self._stop.set()
        time.sleep(0.1)
        self.send("f 0")
        time.sleep(0.1)
        self.ser.close()
        self.ser = None


if __name__ == "__main__":
    import sys
    arg = sys.argv[1] if len(sys.argv) > 1 else "sweep"
    spine = SpineServo(verbose=True)
    if not spine.connected:
        sys.exit(1)
    try:
        if arg == "sweep":
            for k in list(range(0, 21)) + list(range(20, -1, -1)):
                spine.set_flex(k / 20)
                print(f"flex {k / 20:.2f}")
                time.sleep(0.25)
            time.sleep(2)
        else:
            spine.set_flex(float(arg))
            print(f"flex {spine.flex:.2f} – Ctrl-C to go back to 0")
            while True:
                time.sleep(1)
    except KeyboardInterrupt:
        pass
    finally:
        spine.close()
