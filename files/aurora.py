# language: Python 3, file: aurora.py, target: Windows 11, Pillow 13.0, Tk ImageTk
"""Aurora rendering toolkit: Pillow-drawn glass UI primitives painted onto a Tk canvas.

Everything the app shows is composed into a Scene (rounded glass panels, gradients,
text runs, vector icons, cached image tiles) and rendered into one RGB frame per
redraw. Layout code in app.py only describes what to draw where; this module owns
fonts, antialiasing, caching, and the dark/light token palettes.
"""
from __future__ import annotations

import math
import os
import re
from contextlib import contextmanager
from functools import lru_cache
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter, ImageFont

_FONT_DIR = Path(os.environ.get("WINDIR", r"C:\Windows")) / "Fonts"


def _font_file(name: str, fallback: str) -> str:
    direct = _FONT_DIR / name
    if direct.is_file():
        return str(direct)
    return str(_FONT_DIR / fallback)


_SEG_VAR = _font_file("SegUIVar.ttf", "segoeui.ttf")
_SEGOE = _font_file("segoeui.ttf", "arial.ttf")
_SEGOE_SB = _font_file("seguisb.ttf", "segoeuib.ttf")
_SEGOE_B = _font_file("segoeuib.ttf", "arialbd.ttf")
_MONO = _font_file("consola.ttf", "cour.ttf")
_MONO_B = _font_file("consolab.ttf", "courbd.ttf")
_USES_VAR = Path(_SEG_VAR).name.lower() == "seguivar.ttf"

# ---------- colour helpers ----------


def rgba(color, alpha: float | None = None):
    """Normalize '#rrggbb' / (r,g,b) / (r,g,b,a) into an (r,g,b,a) tuple.

    Alpha may be a 0.0-1.0 fraction or a 0-255 byte value (values > 1 are
    treated as bytes, matching several long-standing call sites).
    """
    def _a(value) -> int:
        if value is None:
            return 255
        return max(0, min(255, int(round(value * 255 if value <= 1 else value))))

    if isinstance(color, str):
        c = color.lstrip("#")
        if len(c) == 3:
            c = "".join(ch * 2 for ch in c)
        r, g, b = int(c[0:2], 16), int(c[2:4], 16), int(c[4:6], 16)
        return (r, g, b, _a(alpha))
    if len(color) == 4:
        if alpha is None:
            return tuple(color)
        return (color[0], color[1], color[2], _a(alpha))
    return (color[0], color[1], color[2], _a(alpha))


def mix(a, b, t: float):
    """Blend two colours in RGB space, keeping alpha."""
    ca, cb = rgba(a), rgba(b)
    return (
        int(round(ca[0] + (cb[0] - ca[0]) * t)),
        int(round(ca[1] + (cb[1] - ca[1]) * t)),
        int(round(ca[2] + (cb[2] - ca[2]) * t)),
        int(round(ca[3] + (cb[3] - ca[3]) * t)),
    )


def fade(color, alpha: float):
    c = rgba(color)
    return (c[0], c[1], c[2], int(round(alpha * 255)))


# ---------- theme tokens ----------

DARK = {
    "name": "dark",
    "bg": "#0a0c12",
    "bg2": "#06070c",
    "txt": "#eef1f8",
    "soft": "#d5dbea",
    "mut": "#8a93a8",
    "dim": "#5f6880",
    "line": "#1e2434",
    "line2": "#2a3147",
    "vio": "#8b6cf6",
    "vio2": "#6d4df2",
    "en": "#9b85ff",
    "en2": "#c3b2ff",
    "amber": "#f5b04c",
    "amber_txt": "#ffd596",
    "amber_sub": "#c9b48e",
    "red": "#f06767",
    "cyan": "#67e8f9",
    "cyan_txt": "#a5f3fc",
    "green": "#58d6a8",
    "footer": (9, 11, 18, 232),
    "side": (13, 16, 24, 140),
    "glass_top": (255, 255, 255, 17),
    "glass_bot": (255, 255, 255, 6),
    "glass_line": (255, 255, 255, 26),
    "card": "#131723",
    "card2": "#171c2b",
    "input": "#0b0e18",
    "input_border": (255, 255, 255, 28),
    "lock_chip": "#8f88c9",
    "tint": "#a78bfa",
    "discord_panel": "#232428",
    "discord_banner": ("#5865f2", "#7c5cff", "#a78bfa"),
    "shadow": True,
}

LIGHT = {
    "name": "light",
    "bg": "#eef1f8",
    "bg2": "#e8ebf5",
    "txt": "#151927",
    "soft": "#2c3245",
    "mut": "#5b6378",
    "dim": "#8a92a8",
    "line": "#d9deec",
    "line2": "#c3c9dc",
    "vio": "#6d4df2",
    "vio2": "#5a3ce0",
    "en": "#6d4df2",
    "en2": "#4c34c4",
    "amber": "#c8801a",
    "amber_txt": "#8a5208",
    "amber_sub": "#7d5a25",
    "red": "#d64a4a",
    "cyan": "#0e8fa8",
    "cyan_txt": "#0b6b80",
    "green": "#17966d",
    "footer": (238, 241, 250, 240),
    "side": (244, 246, 252, 160),
    "glass_top": (255, 255, 255, 200),
    "glass_bot": (255, 255, 255, 140),
    "glass_line": (24, 32, 64, 26),
    "card": "#ffffff",
    "card2": "#f3f5fc",
    "input": "#ffffff",
    "input_border": (24, 32, 64, 34),
    "lock_chip": "#5a45b8",
    "tint": "#7c5cff",
    "discord_panel": "#f4f5fa",
    "discord_banner": ("#5865f2", "#7c5cff", "#a78bfa"),
    "shadow": True,
}

_THEMES = {"dark": DARK, "light": LIGHT}


def tokens(theme: str) -> dict:
    return _THEMES.get(theme, DARK)


def resolve_theme(setting: str) -> str:
    """Map the settings value (dark/light/system) to a concrete palette name."""
    if setting == "light":
        return "light"
    if setting == "system":
        try:
            import winreg

            with winreg.OpenKey(
                winreg.HKEY_CURRENT_USER,
                r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize",
            ) as key:
                value, _kind = winreg.QueryValueEx(key, "AppsUseLightTheme")
            return "light" if int(value) else "dark"
        except Exception:
            return "dark"
    return "dark"


# ---------- fonts ----------

_WEIGHT_VARS = {
    "regular": b"Regular",
    "medium": b"Semibold Text",
    "semibold": b"Semibold Text",
    "bold": b"Bold Text",
    "display": b"Semibold Display",
    "display_bold": b"Bold Display",
}


@lru_cache(maxsize=512)
def get_font(px: float, weight: str = "regular", mono: bool = False):
    size = max(6, int(math.floor(float(px) + 0.5)))
    if mono:
        return ImageFont.truetype(_MONO_B if weight in ("bold", "semibold") else _MONO, size)
    if _USES_VAR:
        try:
            font = ImageFont.truetype(_SEG_VAR, size)
            wanted = _WEIGHT_VARS.get(weight, b"Regular")
            names = font.get_variation_names()
            if wanted in names:
                font.set_variation_by_name(wanted)
            elif b"Semibold Text" in names and weight in ("semibold", "medium"):
                font.set_variation_by_name(b"Semibold Text")
            return font
        except Exception:
            pass
    if weight in ("bold", "display", "display_bold"):
        path = _SEGOE_B
    elif weight in ("medium", "semibold"):
        path = _SEGOE_SB
    else:
        path = _SEGOE
    return ImageFont.truetype(path, size)


def _advance(text: str, font, spacing: float = 0.0) -> float:
    if not text:
        return 0.0
    if not spacing:
        return float(font.getlength(text))
    return float(sum(font.getlength(ch) for ch in text) + spacing * max(0, len(text) - 1))


@lru_cache(maxsize=8192)
def measure(text: str, size: float = 13.0, weight: str = "regular", spacing: float = 0.0, mono: bool = False) -> float:
    return _advance(text, get_font(size, weight, mono), spacing)


@lru_cache(maxsize=8192)
def _text_patch(text: str, size: float, weight: str, color: tuple, spacing: float, mono: bool):
    font = get_font(size, weight, mono)
    ascent, descent = font.getmetrics()
    width = _advance(text, font, spacing)
    pad = 2
    img = Image.new(
        "RGBA",
        (int(math.ceil(width)) + pad * 2, ascent + descent + 2),
        (color[0], color[1], color[2], 0),
    )
    draw = ImageDraw.Draw(img)
    if spacing:
        x = float(pad)
        for ch in text:
            draw.text((x, 1 + ascent), ch, font=font, fill=color, anchor="ls")
            x += font.getlength(ch) + spacing
    else:
        draw.text((pad, 1 + ascent), text, font=font, fill=color, anchor="ls")
    return img, width, ascent, descent, pad


@lru_cache(maxsize=1024)
def ellipsis(text: str, size: float, weight: str, max_w: float, spacing: float = 0.0, mono: bool = False) -> str:
    text = str(text)
    if measure(text, size, weight, spacing, mono) <= max_w:
        return text
    if max_w <= measure("\u2026", size, weight, 0.0, mono):
        return ""
    lo, hi = 0, len(text)
    while lo < hi:
        mid = (lo + hi + 1) // 2
        candidate = text[:mid].rstrip() + "\u2026"
        if measure(candidate, size, weight, spacing, mono) <= max_w:
            lo = mid
        else:
            hi = mid - 1
    return text[:lo].rstrip() + "\u2026"


# ---------- rounded patches ----------


def _gradient_rows(top, bot, height: int) -> Image.Image:
    col = Image.new("RGB", (1, max(1, height)))
    pixels = col.load()
    for y in range(max(1, height)):
        t = y / max(1, height - 1)
        pixels[0, y] = (
            int(round(top[0] + (bot[0] - top[0]) * t)),
            int(round(top[1] + (bot[1] - top[1]) * t)),
            int(round(top[2] + (bot[2] - top[2]) * t)),
        )
    return col


@lru_cache(maxsize=4096)
def _round_patch(w: int, h: int, radius: float, top: tuple, bot: tuple, outline, outline_w: float) -> Image.Image:
    if w <= 0 or h <= 0:
        return Image.new("RGBA", (1, 1), (0, 0, 0, 0))
    ss = 3 if max(w, h) <= 520 else 2
    W, H = w * ss, h * ss
    radius = max(0.0, min(radius, w / 2.0, h / 2.0))
    mask = Image.new("L", (W, H), 0)
    ImageDraw.Draw(mask).rounded_rectangle([0, 0, W - 1, H - 1], radius=radius * ss, fill=255)
    if top == bot:
        fill_rgb = Image.new("RGB", (W, H), top[:3])
    else:
        fill_rgb = _gradient_rows(top, bot, H).resize((W, H), Image.NEAREST)
    img = fill_rgb.convert("RGBA")
    img.putalpha(mask.point(lambda a: int(a * top[3] / 255)))
    if outline is not None and outline[3] > 0 and outline_w > 0:
        om = Image.new("L", (W, H), 0)
        ImageDraw.Draw(om).rounded_rectangle(
            [0, 0, W - 1, H - 1],
            radius=radius * ss,
            outline=255,
            width=max(1, int(round(outline_w * ss))),
        )
        layer = Image.new("RGBA", (W, H), (outline[0], outline[1], outline[2], 0))
        layer.putalpha(om.point(lambda a: int(a * outline[3] / 255)))
        img = Image.alpha_composite(img, layer)
    return img.resize((w, h), Image.LANCZOS)


@lru_cache(maxsize=256)
def _glow_patch(w: int, h: int, radius: float, color: tuple, blur: float):
    pad = int(math.ceil(blur * 2))
    small = max(1, (w + pad * 2) // 2), max(1, (h + pad * 2) // 2)
    layer = Image.new("RGBA", (small[0], small[1]), (0, 0, 0, 0))
    draw = ImageDraw.Draw(layer)
    r = max(0.0, radius / 2.0)
    inset = pad // 2
    draw.rounded_rectangle(
        [inset, inset, small[0] - 1 - inset, small[1] - 1 - inset],
        radius=r,
        fill=(color[0], color[1], color[2], color[3]),
    )
    layer = layer.filter(ImageFilter.GaussianBlur(max(0.5, blur / 2.0)))
    return layer, pad


# ---------- radial background helpers ----------

_RADIAL = Image.radial_gradient("L")


@lru_cache(maxsize=64)
def _radial_mask(alpha: float, power: float = 2.0) -> Image.Image:
    lut = [int(round(255 * alpha * (1.0 - i / 255.0) ** power)) for i in range(256)]
    return _RADIAL.point(lut)


def _radial(base: Image.Image, cx: float, cy: float, rx: float, ry: float, color, strength: float, power: float = 2.0):
    w, h = base.size
    box = (int(cx - rx), int(cy - ry), int(cx + rx), int(cy + ry))
    x0, y0, x1, y1 = box
    cw, ch = x1 - x0, y1 - y0
    if cw <= 0 or ch <= 0:
        return
    mask = _radial_mask(float(strength), float(power)).resize((cw, ch), Image.BILINEAR)
    c = rgba(color)
    src = Image.new("RGB", (cw, ch), c[:3])
    # clip the box against the canvas
    sx0 = max(0, -x0)
    sy0 = max(0, -y0)
    dx0 = max(0, x0)
    dy0 = max(0, y0)
    dx1 = min(w, x1)
    dy1 = min(h, y1)
    if dx1 <= dx0 or dy1 <= dy0:
        return
    base.paste(
        src.crop((sx0, sy0, sx0 + (dx1 - dx0), sy0 + (dy1 - dy0))),
        (dx0, dy0),
        mask.crop((sx0, sy0, sx0 + (dx1 - dx0), sy0 + (dy1 - dy0))),
    )


@lru_cache(maxsize=8)
def _noise_tile(theme: str, alpha: int) -> Image.Image:
    import random

    rng = random.Random(1337)
    size = 160
    tile = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    pixels = tile.load()
    white = theme == "dark"
    for y in range(size):
        for x in range(size):
            v = rng.randint(0, 255)
            if white:
                pixels[x, y] = (255, 255, 255, int(v * alpha / 255))
            else:
                pixels[x, y] = (20, 26, 52, int(v * alpha / 255))
    return tile


@lru_cache(maxsize=64)
def background(view: str, w: int, h: int, theme: str) -> Image.Image:
    """Aurora backdrop shared by every view: radial colour washes and a fading grid."""
    t = tokens(theme)
    light = theme == "light"
    base = Image.new("RGB", (w, h), t["bg"])
    _radial(base, w * 0.78, -h * 0.10, 900, 520, "#7c5cff", 0.20 if not light else 0.20)
    _radial(base, 0, h, 700, 420, "#3aa0ff", 0.08 if not light else 0.10)
    _radial(base, w * 0.45, h * 0.55, 520, 300, t["vio"], 0.05 if not light else 0.06)

    # bottom fading grid, as in the Aurora mockups
    grid_h = min(360, h)
    if grid_h > 8:
        overlay = Image.new("RGBA", (w, grid_h), (0, 0, 0, 0))
        draw = ImageDraw.Draw(overlay)
        line_col = (255, 255, 255, 26) if not light else (24, 32, 64, 16)
        step = 46
        for gx in range(0, w, step):
            draw.line([(gx, 0), (gx, grid_h)], fill=line_col, width=1)
        for gy in range(0, grid_h, step):
            draw.line([(0, gy), (w, gy)], fill=line_col, width=1)
        grad = Image.new("L", (1, grid_h), 0)
        gp = grad.load()
        for gy in range(grid_h):
            gp[0, gy] = int(255 * (gy / grid_h) ** 2.2)
        alpha = overlay.getchannel("A")
        from PIL import ImageChops

        overlay.putalpha(ImageChops.multiply(alpha, grad.resize((w, grid_h), Image.NEAREST)))
        base.paste(overlay, (0, h - grid_h), overlay)
    return base


# ---------- icons ----------

_ICON_CACHE: dict = {}


def _icon_ops(name: str):
    """Return a function(pen) drawing the icon in a 24x24 box."""

    def poly(pen, pts, close=False, fill=False):
        pen.line(list(pts) + ([pts[0]] if close else []), fill=fill)

    def cloud(pen):
        pen.dot(7.6, 13.2, 3.5)
        pen.dot(11.6, 10.8, 4.7)
        pen.dot(16.0, 13.4, 3.3)
        pen.rect_fill(7.4, 12.8, 9.2, 3.9)

    def home(pen):
        poly(pen, [(4, 11), (12, 4), (20, 11), (20, 19.8), (15, 19.8), (15, 14), (9, 14), (9, 19.8), (4, 19.8)], close=True)

    def presets(pen):
        pen.rrect(3.5, 4, 17, 5, 1.6)
        pen.rrect(3.5, 11.5, 17, 8.5, 1.6)

    def settings(pen):
        points = []
        for i in range(32):
            angle = 2 * math.pi * i / 32 - math.pi / 2
            radius = 10 if i % 4 in (0, 1) else 7.4
            points.append((12 + radius * math.cos(angle), 12 + radius * math.sin(angle)))
        pen.line(points + [points[0]])
        pen.circle(12, 12, 3.2)

    def help_(pen):
        pen.circle(12, 12, 8.5)
        pts = [(9.5, 10.0), (10.0, 8.6), (12.0, 7.8), (14.0, 8.6), (14.5, 10.0), (13.5, 11.4), (12.0, 12.2), (12.0, 13.5)]
        pen.line(pts)
        pen.dot(12, 16.6, 0.9)

    def chev_r(pen):
        pen.line([(9, 6), (15, 12), (9, 18)])

    def chev_u(pen):
        pen.line([(6, 15), (12, 9), (18, 15)])

    def chev_d(pen):
        pen.line([(6, 9), (12, 15), (18, 9)])

    def plus(pen):
        pen.line([(12, 5), (12, 19)])
        pen.line([(5, 12), (19, 12)])

    def monitor(pen):
        pen.rrect(3, 4, 18, 12, 2)
        pen.line([(8, 20), (16, 20)])
        pen.line([(12, 16), (12, 20)])

    def activity(pen):
        pen.line([(3, 12), (7, 12), (9.5, 5.5), (13.5, 18.5), (16, 12), (21, 12)])

    def save(pen):
        poly(pen, [(5, 4), (16, 4), (19, 7), (19, 20), (5, 20)], close=True)
        pen.line([(8, 4), (8, 9), (15, 9), (15, 4)])
        pen.line([(8, 20), (8, 14), (16, 14), (16, 20)])

    def reset(pen):
        pen.d.arc(pen.box(4.5, 4.5, 19.5, 19.5), start=285, end=200 + 360, fill=pen.color, width=pen.w)
        pen.line([(4.5, 4.2), (4.5, 8.7), (9, 8.7)])

    def trash(pen):
        pen.line([(4, 7), (20, 7)])
        pen.line([(9, 7), (9, 4.5), (15, 4.5), (15, 7)])
        pen.line([(6.5, 7), (7.5, 19.5), (16.5, 19.5), (17.5, 7)])
        pen.line([(10, 11), (10, 16.2)])
        pen.line([(14, 11), (14, 16.2)])

    def info(pen):
        pen.circle(12, 12, 8.5)
        pen.line([(12, 11), (12, 16.2)])
        pen.dot(12, 7.8, 0.9)

    def lock(pen):
        pen.rrect(5, 10.5, 14, 9.5, 2)
        pen.d.arc(pen.box(8, 3.8, 16, 11.8), start=180, end=360, fill=pen.color, width=pen.w)
        pen.line([(8, 7.6), (8, 10.5)])
        pen.line([(16, 7.6), (16, 10.5)])

    def shield(pen):
        poly(pen, [(12, 3.5), (19.5, 6.5), (19.5, 11.7), (18.2, 15.5), (15.8, 18.2), (12, 20.3), (8.2, 18.2), (5.8, 15.5), (4.5, 11.7), (4.5, 6.5)], close=True)
        pen.line([(8.8, 12), (11, 14.2), (15.2, 9.8)])

    def sliders(pen):
        pen.line([(4, 7), (13, 7)])
        pen.line([(17, 7), (20, 7)])
        pen.circle(15, 7, 2)
        pen.line([(4, 17), (7, 17)])
        pen.line([(11, 17), (20, 17)])
        pen.circle(9, 17, 2)

    def palette(pen):
        pen.circle(12, 12, 8.2)
        pen.dot(8.5, 11.0, 0.95)
        pen.dot(12.0, 8.2, 0.95)
        pen.dot(15.5, 11.0, 0.95)

    def half(pen):
        pen.circle(12, 12, 8.5)
        pen.d.pieslice(pen.box(7.2, 7.2, 16.8, 16.8), start=-90, end=90, fill=pen.color)

    def flask(pen):
        pen.line([(9, 4), (15, 4)])
        pen.line([(10, 4), (10, 9), (5.5, 17), (5.8, 18.8), (7.5, 20), (16.5, 20), (18.2, 18.8), (18.5, 17), (14, 9), (14, 4)])
        pen.line([(8, 15), (16, 15)])

    def globe(pen):
        pen.circle(12, 12, 8.5)
        pen.line([(3.5, 12), (20.5, 12)])
        pen.d.ellipse(pen.box(7.8, 3.5, 16.2, 20.5), outline=pen.color, width=pen.w)

    def folder(pen):
        poly(pen, [(3.5, 17.2), (3.5, 6.2), (4.7, 5), (8.3, 5), (10.3, 7.2), (18.3, 7.2), (19.5, 8.4), (19.5, 17.2), (18.3, 18.4), (4.7, 18.4)], close=True)

    def copy(pen):
        pen.rrect(8.5, 8.5, 11, 11, 2)
        poly(pen, [(15.5, 8.5), (15.5, 6.7), (14.3, 5.5), (6.7, 5.5), (5.5, 6.7), (5.5, 14.3), (6.7, 15.5), (8.5, 15.5)])

    def external(pen):
        pen.line([(13, 5), (19, 5), (19, 11)])
        pen.line([(19, 5), (11, 13)])
        poly(pen, [(11, 5), (6, 5), (5, 6), (5, 18), (6, 19), (18, 19), (19, 18), (19, 13)])

    def close(pen):
        pen.line([(6, 6), (18, 18)])
        pen.line([(18, 6), (6, 18)])

    def minimize(pen):
        pen.line([(6, 12.5), (18, 12.5)])

    def maximize(pen):
        pen.rrect(6, 6, 12, 12, 1.8)

    def restore(pen):
        pen.rrect(8.6, 5.4, 9.8, 9.8, 1.8)
        pen.rrect(5.4, 8.6, 9.8, 9.8, 1.8)

    def warning(pen):
        poly(pen, [(12, 4.2), (20.6, 19.2), (3.4, 19.2)], close=True)
        pen.line([(12, 10), (12, 14.4)])
        pen.dot(12, 16.9, 0.9)

    def clock(pen):
        pen.circle(12, 12, 8.5)
        pen.line([(12, 7.5), (12, 12), (15, 14)])

    def user_fill(pen):
        pen.d.ellipse(pen.box(7.9, 4.1, 16.1, 12.3), fill=pen.color)
        pen.d.pieslice(pen.box(4.2, 13.6, 19.8, 27.0), start=180, end=360, fill=pen.color)

    def pencil(pen):
        poly(pen, [(16.5, 4.5), (19.5, 7.5), (8.5, 18.5), (4.5, 19.5), (5.5, 15.5)], close=True)
        pen.line([(14.5, 6.5), (17.5, 9.5)])

    def pause(pen):
        pen.d.rounded_rectangle(pen.box(6.8, 5, 10.8, 19), radius=1.2 * pen.k, fill=pen.color)
        pen.d.rounded_rectangle(pen.box(13.2, 5, 17.2, 19), radius=1.2 * pen.k, fill=pen.color)

    def play(pen):
        pen.d.polygon(pen.pts([(8, 5), (19, 12), (8, 19)]), fill=pen.color)

    def reorder(pen):
        pen.line([(9, 5), (9, 19)])
        pen.line([(6, 8), (9, 5), (12, 8)])
        pen.line([(15, 5), (15, 19)])
        pen.line([(12, 16), (15, 19), (18, 16)])

    def spark(pen):
        pen.line([(12, 3.5), (13.6, 9.2), (19.5, 11), (13.6, 12.8), (12, 18.5), (10.4, 12.8), (4.5, 11), (10.4, 9.2), (12, 3.5)])

    table = {
        "home": home,
        "presets": presets,
        "settings": settings,
        "help": help_,
        "chevron-right": chev_r,
        "chevron-up": chev_u,
        "chevron-down": chev_d,
        "plus": plus,
        "cloud": cloud,
        "monitor": monitor,
        "activity": activity,
        "save": save,
        "reset": reset,
        "trash": trash,
        "info": info,
        "lock": lock,
        "shield": shield,
        "sliders": sliders,
        "palette": palette,
        "half": half,
        "flask": flask,
        "globe": globe,
        "folder": folder,
        "copy": copy,
        "external": external,
        "close": close,
        "minimize": minimize,
        "maximize": maximize,
        "restore": restore,
        "warning": warning,
        "clock": clock,
        "user": user_fill,
        "pencil": pencil,
        "pause": pause,
        "play": play,
        "reorder": reorder,
        "spark": spark,
    }
    return table.get(name)


class _Pen:
    def __init__(self, name: str, px: int, color: tuple, weight: float):
        self.ss = 4
        self.px = max(4, int(px))
        self.S = self.px * self.ss
        self.k = self.S / 24.0
        self.color = color
        self.w = max(1, int(round(weight * self.k)))
        self.img = Image.new("RGBA", (self.S, self.S), (color[0], color[1], color[2], 0))
        self.d = ImageDraw.Draw(self.img)
        self._name = name

    def box(self, x0, y0, x1, y1):
        return [x0 * self.k, y0 * self.k, x1 * self.k, y1 * self.k]

    def pts(self, pts):
        return [(x * self.k, y * self.k) for x, y in pts]

    def line(self, pts, fill=False):
        p = self.pts(pts)
        if fill:
            self.d.line(p, fill=self.color, width=self.w, joint="curve")
            rr = self.w / 2.0
            for x, y in (p[0], p[-1]):
                self.d.ellipse([x - rr, y - rr, x + rr, y + rr], fill=self.color)
            return
        self.d.line(p, fill=self.color, width=self.w, joint="curve")
        rr = self.w / 2.0
        for x, y in (p[0], p[-1]):
            self.d.ellipse([x - rr, y - rr, x + rr, y + rr], fill=self.color)

    def circle(self, cx, cy, r, fill=False):
        b = self.box(cx - r, cy - r, cx + r, cy + r)
        if fill:
            self.d.ellipse(b, fill=self.color)
        else:
            self.d.ellipse(b, outline=self.color, width=self.w)

    def dot(self, cx, cy, r, fill=True):
        self.circle(cx, cy, r, fill=True)

    def rrect(self, x, y, w, h, r, fill=False):
        b = self.box(x, y, x + w, y + h)
        if fill:
            self.d.rounded_rectangle(b, radius=r * self.k, fill=self.color)
        else:
            self.d.rounded_rectangle(b, radius=r * self.k, outline=self.color, width=self.w)

    def rect_fill(self, x, y, w, h):
        self.d.rectangle(self.box(x, y, x + w, y + h), fill=self.color)


@lru_cache(maxsize=1024)
def _icon_cached(name: str, px: int, color: tuple, weight: float) -> Image.Image:
    fn = _icon_ops(name)
    if fn is None:
        return Image.new("RGBA", (px, px), (0, 0, 0, 0))
    pen = _Pen(name, px, color, weight)
    fn(pen)
    return pen.img.resize((pen.px, pen.px), Image.LANCZOS)


def icon_patch(name: str, px: int, color, weight: float = 1.65) -> Image.Image:
    col = rgba(color) if not (isinstance(color, tuple) and len(color) == 4) else color
    return _icon_cached(name, int(px), col, float(weight))


# ---------- image tiles ----------

_IMG_CACHE: dict = {}


def image_patch(path: str, w: int, h: int, radius: float = 0.0, gray: bool = False, dim: float = 1.0) -> Image.Image:
    key = (str(path), int(w), int(h), round(float(radius), 2), bool(gray), round(float(dim), 2))
    cached = _IMG_CACHE.get(key)
    if cached is not None:
        return cached
    src = Image.open(path).convert("RGBA")
    sw, sh = src.size
    scale = max(w / sw, h / sh)
    nw, nh = max(w, int(round(sw * scale))), max(h, int(round(sh * scale)))
    src = src.resize((nw, nh), Image.LANCZOS)
    left, top = (nw - w) // 2, (nh - h) // 2
    src = src.crop((left, top, left + w, top + h))
    if gray or dim != 1.0:
        if gray:
            g = src.convert("L").convert("RGBA")
            src = g
        if dim != 1.0:
            a = src.getchannel("A").point(lambda v: int(v * dim))
            src.putalpha(a)
    r = max(0.0, min(float(radius), w / 2.0, h / 2.0))
    if r > 0:
        ss = 3
        mask = Image.new("L", (w * ss, h * ss), 0)
        ImageDraw.Draw(mask).rounded_rectangle([0, 0, w * ss - 1, h * ss - 1], radius=r * ss, fill=255)
        mask = mask.resize((w, h), Image.LANCZOS)
        alpha = src.getchannel("A")
        from PIL import ImageChops

        src.putalpha(ImageChops.multiply(alpha, mask))
    if len(_IMG_CACHE) > 512:
        _IMG_CACHE.clear()
    _IMG_CACHE[key] = src
    return src


def monogram_patch(text: str, w: int, h: int, radius: float, seed: str = "", dark: bool = True) -> Image.Image:
    """Gradient monogram tile for presets without bundled artwork."""
    key = ("mono", text, int(w), int(h), round(float(radius), 2), seed, dark)
    cached = _IMG_CACHE.get(key)
    if cached is not None:
        return cached
    palettes = [
        ("#7a5433", "#4d7a3f", "#9ad86b"),
        ("#4a8dff", "#6a4df5", "#c7b8ff"),
        ("#ff7b7b", "#e0374f", "#ffd0d6"),
        ("#b07bff", "#ef5fb4", "#ffe1f4"),
        ("#22b8a6", "#0f766e", "#c8fff4"),
        ("#f59e0b", "#d97706", "#ffe9b8"),
    ]
    idx = sum(ord(ch) for ch in (seed or text)) % len(palettes)
    top, bottom, ink = palettes[idx]
    base = _round_patch(int(w), int(h), float(radius), rgba(top), rgba(bottom), None, 0.0).copy()
    draw = ImageDraw.Draw(base)
    letter = (str(text).strip()[:1] or "?").upper()
    font = get_font(int(h * 0.5), "bold")
    draw.text((w / 2.0, h / 2.0 - 1), letter, font=font, fill=rgba(ink), anchor="mm")
    _IMG_CACHE[key] = base
    return base


# ---------- scene ----------


class Hotspot:
    __slots__ = ("id", "x", "y", "w", "h", "radius", "tooltip", "focus", "data")

    def __init__(self, hid, x, y, w, h, radius=0.0, tooltip=None, focus=False, data=None):
        self.id = hid
        self.x, self.y, self.w, self.h = int(x), int(y), int(w), int(h)
        self.radius = radius
        self.tooltip = tooltip
        self.focus = focus
        self.data = data

    def contains(self, px, py) -> bool:
        return self.x <= px < self.x + self.w and self.y <= py < self.y + self.h

    def center(self):
        return self.x + self.w / 2.0, self.y + self.h / 2.0


class Scene:
    """One frame description: draw calls land in ops, clickable regions in hotspots."""

    def __init__(self, width: int, height: int, theme: str = "dark", bg_view: str | None = None):
        self.w = int(width)
        self.h = int(height)
        self.theme = theme
        self.t = tokens(theme)
        self._background = background(bg_view, self.w, self.h, theme) if bg_view else None
        self.ops: list[tuple[int, int, Image.Image]] = []
        self.hotspots: list[Hotspot] = []
        self.texts: list[str] = []
        self._clip: tuple[int, int, int, int] | None = None

    # ----- clipping -----

    @contextmanager
    def clip(self, x, y, w, h):
        prev = self._clip
        box = (int(round(x)), int(round(y)), int(round(x + w)), int(round(y + h)))
        if prev is not None:
            box = (max(prev[0], box[0]), max(prev[1], box[1]), min(prev[2], box[2]), min(prev[3], box[3]))
        self._clip = box
        try:
            yield
        finally:
            self._clip = prev

    # ----- low level -----

    def _add(self, x, y, patch: Image.Image) -> bool:
        x = int(round(x))
        y = int(round(y))
        w, h = patch.size
        clip = self._clip
        if clip is not None:
            cx0, cy0, cx1, cy1 = clip
            if x >= cx1 or y >= cy1 or x + w <= cx0 or y + h <= cy0:
                return False
            if x < cx0 or y < cy0 or x + w > cx1 or y + h > cy1:
                left = max(0, cx0 - x)
                top = max(0, cy0 - y)
                right = min(w, cx1 - x)
                bottom = min(h, cy1 - y)
                if right <= left or bottom <= top:
                    return False
                patch = patch.crop((left, top, right, bottom))
                x += left
                y += top
        self.ops.append((x, y, patch))
        return True

    # ----- shapes -----

    def rect(
        self,
        x,
        y,
        w,
        h,
        *,
        r: float = 0.0,
        fill=None,
        grad=None,
        outline=None,
        ow: float = 1.0,
        glow=None,
        glow_blur: float = 16.0,
    ):
        w = int(round(w))
        h = int(round(h))
        if w <= 0 or h <= 0:
            return
        if glow is not None:
            g = rgba(glow) if len(rgba(glow)) == 4 else rgba(glow)
            if g[3] > 0:
                patch, pad = _glow_patch(w, h, float(round(r, 2)), g, float(glow_blur))
                self._add(x - pad, y - pad, patch)
        if fill is None and grad is None and outline is None:
            return
        if grad is not None:
            top, bot = rgba(grad[0]), rgba(grad[1])
        else:
            top = bot = rgba(fill) if fill is not None else (0, 0, 0, 0)
        outline_c = rgba(outline) if outline is not None else None
        patch = _round_patch(w, h, float(round(r, 2)), top, bot, outline_c, float(ow))
        self._add(x, y, patch)

    def icon(self, name: str, x, y, size: int, color, weight: float = 1.65):
        patch = icon_patch(name, int(size), rgba(color), float(weight))
        self._add(x, y, patch)

    def image(self, path, x, y, w, h, *, r: float = 0.0, gray: bool = False, dim: float = 1.0):
        if not path or not Path(path).is_file():
            return
        patch = image_patch(str(path), int(w), int(h), r, gray, dim)
        self._add(x, y, patch)

    def monogram(self, text: str, x, y, w, h, r: float = 0.0, seed: str = ""):
        patch = monogram_patch(text, int(w), int(h), r, seed, self.theme != "light")
        self._add(x, y, patch)

    # ----- text -----

    def text(
        self,
        x,
        y,
        text,
        size: float = 13.0,
        weight: str = "regular",
        color="#eef1f8",
        anchor: str = "lt",
        spacing: float = 0.0,
        mono: bool = False,
        max_w: float | None = None,
        record: bool = True,
    ) -> float:
        """Draw a single line. (x, y) is the top/center/bottom of the line box per anchor."""
        text = str(text)
        if not text:
            return 0.0
        if max_w is not None:
            text = ellipsis(text, size, weight, max_w, spacing, mono)
            if not text:
                return 0.0
        col = rgba(color)
        patch, width, ascent, descent, pad = _text_patch(text, float(size), weight, col, float(spacing), bool(mono))
        line_h = size * 1.34
        ha, va = anchor[0], anchor[1] if len(anchor) > 1 else "t"
        if ha in ("c", "m"):
            left = x - width / 2.0
        elif ha == "r":
            left = x - width
        else:
            left = x
        if va == "m":
            top = y - line_h / 2.0
        elif va == "b":
            top = y - line_h
        else:
            top = y
        glyph_y = top + (line_h - (ascent + descent)) / 2.0
        if self._add(left - pad, glyph_y - 1, patch) and record:
            self.texts.append(text)
        return width

    def rich(
        self,
        x,
        y,
        max_w: float,
        segments,
        *,
        size: float = 12.0,
        line_h: float | None = None,
        color="#8a93a8",
        weight: str = "regular",
        mono: bool = False,
        max_lines: int | None = None,
        record: bool = True,
    ) -> float:
        """Wrapped rich text: segments are (text, weight[, color]) tuples. Returns height."""
        lh = line_h if line_h is not None else size * 1.55
        runs = []
        for seg in segments:
            seg_text = str(seg[0])
            seg_weight = seg[1] if len(seg) > 1 and seg[1] else weight
            seg_color = seg[2] if len(seg) > 2 and seg[2] is not None else color
            runs.append((seg_text, seg_weight, seg_color))
        lines = _wrap_runs(runs, size, max_w, mono)
        if max_lines is not None and len(lines) > max_lines:
            lines = lines[:max_lines]
        font = get_font(size, weight, mono)
        ascent, descent = font.getmetrics()
        total = 0.0
        for line in lines:
            cx = x
            plain = []
            for text, rweight, rcolor in line:
                patch, width, asc, desc, pad = _text_patch(text, float(size), rweight, rgba(rcolor), 0.0, bool(mono))
                glyph_y = y + total + (lh - (asc + desc)) / 2.0
                self._add(cx - pad, glyph_y - 1, patch)
                cx += width
                plain.append(text)
            if record:
                joined = "".join(plain).strip()
                if joined:
                    self.texts.append(joined)
            total += lh
        return total

    # ----- hotspots -----

    def hotspot(self, hid, x, y, w, h, *, radius: float = 0.0, tooltip=None, focus: bool = False, data=None):
        x = int(round(x))
        y = int(round(y))
        w = int(round(w))
        h = int(round(h))
        if w <= 0 or h <= 0:
            return None
        clip = self._clip
        if clip is not None:
            x0, y0 = max(x, clip[0]), max(y, clip[1])
            x1, y1 = min(x + w, clip[2]), min(y + h, clip[3])
            if x1 <= x0 or y1 <= y0:
                return None
            x, y, w, h = x0, y0, x1 - x0, y1 - y0
        hs = Hotspot(hid, x, y, w, h, radius, tooltip, focus, data)
        self.hotspots.append(hs)
        return hs

    def hit(self, px: float, py: float) -> Hotspot | None:
        for hs in reversed(self.hotspots):
            if hs.contains(px, py):
                return hs
        return None

    def hotspot_by_id(self, hid: str) -> Hotspot | None:
        for hs in self.hotspots:
            if hs.id == hid:
                return hs
        return None

    # ----- output -----

    def render(self) -> Image.Image:
        if self._background is not None:
            base = self._background.copy()
            for x, y, patch in self.ops:
                base.paste(patch, (x, y), patch)
            return base
        base = Image.new("RGBA", (self.w, self.h), (0, 0, 0, 0))
        for x, y, patch in self.ops:
            base.alpha_composite(patch, (min(max(0, x), self.w), min(max(0, y), self.h)))
        return base


_WORD_RE = re.compile(r"\s*\S+\s*|\s+")


def wrap_count(text: str, size: float, weight: str, max_w: float, mono: bool = False) -> int:
    """Number of lines scene.rich() would use for a single regular-colored run."""
    return max(1, len(_wrap_runs([(str(text), weight, "#ffffff")], float(size), float(max_w), mono)))


def _wrap_runs(runs, size: float, max_w: float, mono: bool = False):
    """Greedy word wrap across styled runs. Returns list of lines, each a list of (text, weight, color)."""
    lines = []
    current = []
    cur_w = 0.0
    for text, weight, color in runs:
        for piece in _WORD_RE.findall(text):
            wlen = measure(piece, size, weight, 0.0, mono)
            trimmed = measure(piece.rstrip(), size, weight, 0.0, mono)
            if current and cur_w + trimmed > max_w + 0.01:
                # drop trailing spaces from the finished line
                lines.append(_trim_line(current))
                current = []
                cur_w = 0.0
                if not piece.strip():
                    continue
            current.append((piece, weight, color))
            cur_w += wlen
    if current:
        lines.append(_trim_line(current))
    return lines or [[]]


def _trim_line(line):
    out = list(line)
    while out and not out[-1][0].strip():
        out.pop()
    if out:
        t, w, c = out[-1]
        out[-1] = (t.rstrip(), w, c)
    return out
