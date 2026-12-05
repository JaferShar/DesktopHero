"""
main_debug.py – Desktop Hero, Debug-Version: GENAU dieselbe Logik wie main.py.
Zusätzlich: Skelett + YOLO-Kästen in den Kamerabildern, Debug-Panel unten
(Haltungs-Score und Winkel, Hand-Mund-Wert, Kniewinkel, steht/sitzt, Werte, FPS, Ereignisse).

Gleiche Parameter wie main.py, z. B.:  python main_debug.py --side-cam 2
"""
from app_game import run

if __name__ == "__main__":
    run(debug=True)
