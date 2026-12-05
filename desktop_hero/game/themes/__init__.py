"""Theme registry. Order = order of the buttons (bottom right)."""
from game.themes.cute import CuteTheme
from game.themes.fishing import FishingTheme
from game.themes.wizard import WizardTheme

THEMES = [WizardTheme, CuteTheme, FishingTheme]
THEME_KEYS = [t.key for t in THEMES]
