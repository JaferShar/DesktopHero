"""
make_asset_templates.py – writes all placeholder sprites as PNG templates into assets_templates/<theme>/
plus a README per theme: file name, frames, purpose, prompt idea for the image AI.

  python make_asset_templates.py

Then: make a better sprite with the same name and frame count and save it to assets/<theme>/  -> done.
(assets/ = used by the game, assets_templates/ = only templates for you.)
"""
import os

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
import pygame  # noqa: E402

from game.assets import OPTIONAL, SPRITE_SPECS, _placeholder  # noqa: E402
from game.themes.cute import CUTE_SPECS, _cute_placeholder  # noqa: E402
from game.themes.fishing import FISHING_SPECS  # noqa: E402

THEMES = {
    "wizard": (SPRITE_SPECS, _placeholder, "pixel art game sprite, transparent background, limited palette, clean dark outline, "
                                           "no anti-aliasing, cozy magic-academy fantasy style, no text"),
    "cute": (CUTE_SPECS, _cute_placeholder, "cute kawaii pixel art sprite, pastel colors, transparent background, "
                                            "soft dark outline, no anti-aliasing, no text"),
    "fishing": (FISHING_SPECS, lambda n: None, "realistic painted 2D game art, soft lighting, transparent background "
                                               "(except the background image), no text"),
}

root = os.path.join(os.path.dirname(os.path.abspath(__file__)), "assets_templates")
pygame.init()
pygame.display.set_mode((1, 1))
for theme, (specs, placeholder, style) in THEMES.items():
    out_dir = os.path.join(root, theme)
    os.makedirs(out_dir, exist_ok=True)
    lines = [f"# Desktop Hero – Sprites für das Theme '{theme}'", "",
             f"Eigene Bilder als PNG nach `assets/{theme}/<name>.png` legen. Animationen: alle Frames",
             "**nebeneinander in einer Reihe**, gleich breit, transparenter Hintergrund.", "",
             f"Stil-Vorlage für jeden Prompt: `{style}`", "",
             "| Datei | Frames | Wofür | Prompt-Idee |", "|---|---|---|---|"]
    for name, spec in specs.items():
        frames = placeholder(name)
        if frames:
            w = max(f.get_width() for f in frames)
            h = max(f.get_height() for f in frames)
            sheet = pygame.Surface((w * len(frames), h), pygame.SRCALPHA)
            for i, f in enumerate(frames):
                sheet.blit(f, (i * w, 0))
            sheet = pygame.transform.scale(sheet, (sheet.get_width() * 4, sheet.get_height() * 4))
            pygame.image.save(sheet, os.path.join(out_dir, f"{name}.png"))
        opt = " (optional)" if (name in OPTIONAL or "OPTIONAL" in spec["desc"]) else ""
        lines.append(f"| `{name}.png`{opt} | {spec['frames']} | {spec['desc']} | {spec['prompt']} |")
    with open(os.path.join(out_dir, "README.md"), "w") as f:
        f.write("\n".join(lines) + "\n")
    print(f"{theme}: Vorlagen + README in {out_dir}")
