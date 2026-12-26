"""Build the green "all connected" tray icon from the app icon with Pillow.

No new artwork is hand drawn: the existing icon's brightness is mapped to a
green gradient and its alpha channel is kept. The result is written as a
multi-size .ico file the tray can load from disk.
"""
from __future__ import annotations

from pathlib import Path

from PIL import Image, ImageOps

ICO_SIZES = [(16, 16), (20, 20), (24, 24), (32, 32), (40, 40), (48, 48), (64, 64), (128, 128), (256, 256)]
DARK_GREEN = (6, 92, 46)
LIGHT_GREEN = (186, 255, 210)


def _source_image(source: Path) -> Image.Image:
    with Image.open(source) as img:
        ico = getattr(img, "ico", None)
        if ico is not None:
            sizes = sorted(ico.sizes())
            if sizes:
                return ico.getimage(sizes[-1]).convert("RGBA")
        img.load()
        return img.convert("RGBA")


def tint_green(image: Image.Image) -> Image.Image:
    """Keep the icon's shape, shading, and alpha; map its brightness to green."""
    rgba_img = image.convert("RGBA")
    gray = ImageOps.grayscale(rgba_img.convert("RGB"))
    alpha = rgba_img.getchannel("A")
    tinted = ImageOps.colorize(gray, black=DARK_GREEN, white=LIGHT_GREEN)
    tinted.putalpha(alpha)
    return tinted


def build_green_icon(source: str | Path, dest: str | Path, sizes=None) -> Path:
    """Write a green-tinted multi-size .ico built from ``source``. Returns ``dest``."""
    source_path = Path(source)
    dest_path = Path(dest)
    green = tint_green(_source_image(source_path))
    dest_path.parent.mkdir(parents=True, exist_ok=True)
    green.save(dest_path, format="ICO", sizes=list(sizes or ICO_SIZES))
    return dest_path
