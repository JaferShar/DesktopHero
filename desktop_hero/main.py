"""
main.py – Desktop Hero, Spielwelt (normale Version für die Demo).

Beispiele:
  python main.py                              # OAK für alles; Seiten- und Frontansicht zeigen beide die OAK
  python main.py --side-cam 2                 # Haltung über Kamera 2 (später die Reachy)
  python main.py --side-cam off               # ohne Haltung
  python main.py --drink-cam 0                # Trinken über eine andere Kamera
  python main.py --lang en --fullscreen
  python main.py --portrait --display 1 --fullscreen   # Hochformat auf dem kleinen Zweitbildschirm
                                              # (--layout auto erkennt Hochkant-Bildschirme von selbst)
  python main.py --rotate 90 --display 1 --fullscreen  # Bildschirm nur physisch gedreht (sonst --rotate 270)
  python main.py --help

Tasten: e=Gegner  d=getrunken  c=Haltung kalibrieren  m=stumm  f/F11=Vollbild  q/Esc=Ende
Die alte Kamera-Ansicht (OpenCV) gibt es weiter als main_cv.py.
"""
from app_game import run

if __name__ == "__main__":
    run(debug=False)
