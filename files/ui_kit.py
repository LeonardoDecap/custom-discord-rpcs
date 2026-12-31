# language: Python 3, file: ui_kit.py, target: Windows 11, Pillow 13 + Tk
"""Small drawing helpers shared by the Aurora page and dialog renderers.

Everything here paints onto an aurora.Scene and registers its click hotspot in
the same call, so a control can never be drawn without being clickable.
"""
from __future__ import annotations

from aurora import fade, measure, rgba, tokens


def tw(text: str, size: float, weight: str = "regular", spacing: float = 0.0, mono: bool = False) -> float:
    return measure(str(text), size, weight, spacing, mono)


def is_light(app) -> bool:
    return app.theme == "light"


def focus_ring(scene, app, hid, x, y, w, h, r):
    """Keyboard focus ring drawn around the hotspot that has keyboard focus."""
    if not hid or app.kb_focus != hid:
        return
    col = "#6d4df2" if is_light(app) else "#c3b2ff"
    scene.rect(x - 3, y - 3, w + 6, h + 6, r=r + 3, outline=rgba(col, 0.98), ow=1.8, glow=fade(col, 0.42), glow_blur=9)


def click_hint(scene, app, hid, x, y, w, h, r=0.0, tooltip=None, data=None, focus=True):
    """Register a hotspot; visible focus ring is added by focus_ring() after drawing."""
    return scene.hotspot(hid, x, y, w, h, radius=r, tooltip=tooltip, focus=focus, data=data)


GLASS = {
    "dark": {"top": (255, 255, 255, 19), "bot": (255, 255, 255, 7), "line": (255, 255, 255, 27)},
    "light": {"top": (255, 255, 255, 225), "bot": (255, 255, 255, 160), "line": (24, 32, 64, 30)},
}


def glass(scene, app, x, y, w, h, r=22, *, strong: bool = False, glow=None):
    g = GLASS[app.theme]
    top, bot = g["top"], g["bot"]
    if strong:
        top = top[:3] + (min(235, top[3] + 6),)
    scene.rect(x, y, w, h, r=r, grad=(top, bot), outline=g["line"], ow=1.0, glow=glow, glow_blur=26)


def card(scene, app, x, y, w, h, r=16, *, tone: str | None = None, filled: bool = True, outline=None):
    """Inset card surface. tone: None (neutral), 'tint' (violet), 'amber', 'cyan', 'danger'."""
    t = app.t
    light = is_light(app)
    if tone == "tint":
        fill = (24, 21, 52, 120) if not light else (246, 243, 255, 225)
        line = rgba(t["en"], 0.22) if not light else rgba(t["vio"], 0.22)
    elif tone == "amber":
        fill = (60, 44, 26, 170) if not light else (255, 244, 224, 235)
        line = rgba(t["amber"], 0.26)
    elif tone == "cyan":
        fill = (14, 40, 54, 130) if not light else (232, 249, 253, 230)
        line = rgba(t["cyan"], 0.20)
    elif tone == "danger":
        fill = (54, 26, 32, 150) if not light else (255, 238, 238, 235)
        line = rgba(t["red"], 0.26)
    else:
        fill = (255, 255, 255, 9) if not light else (24, 32, 64, 9)
        line = rgba((255, 255, 255), 20/255) if not light else rgba((24, 32, 64), 20/255)
    if outline is not None:
        line = outline
    if filled:
        scene.rect(x, y, w, h, r=r, fill=fill, outline=line, ow=1.0)
    else:
        scene.rect(x, y, w, h, r=r, outline=line, ow=1.0)


def pill(scene, app, x, y, text, *, kind="enabled", h=22, size=10.5, align="left", right=None, font_weight="bold"):
    """Status pill. Returns (x_left, width)."""
    t = app.t
    light = is_light(app)
    weight = font_weight
    text_w = tw(text, size, weight, 0.15)
    dot = 5
    gap = 5
    padx = 8
    w = padx * 2 + dot + gap + text_w
    if right is not None:
        x = right - w
    w = int(round(w))
    if kind == "enabled":
        if light:
            bg, border, fg, dotc = rgba(t["vio"], 0.10), rgba(t["vio"], 0.34), "#5a3fd8", t["vio"]
        else:
            bg, border, fg, dotc = rgba(t["en"], 0.14), rgba(t["en"], 0.40), t["en2"], t["en"]
    elif kind == "custom":
        bg, border, fg, dotc = rgba(t["cyan"], 0.10), rgba(t["cyan"], 0.34), (t["cyan_txt"] if not light else "#0b6b80"), t["cyan"]
    else:
        if light:
            bg, border, fg, dotc = rgba((24, 32, 64), 0.05), rgba((24, 32, 64), 0.12), "#727a90", "#9aa1b5"
        else:
            bg, border, fg, dotc = rgba((255, 255, 255), 0.04), rgba((255, 255, 255), 0.09), "#8a8fb0", "#6b7194"
    scene.rect(x, y, w, h, r=h / 2.0, fill=bg, outline=border, ow=1.0)
    cy = y + h / 2.0
    scene.rect(x + padx, cy - dot / 2.0, dot, dot, r=dot / 2.0, fill=dotc)
    scene.text(x + padx + dot + gap, cy, text, size, weight, fg, anchor="lm")
    return x, w


def badge(scene, app, x, cy, text, *, icon=None, tone="tint", h=24, size=10.0, spacing=1.15, px=9, r=7):
    """Uppercase eyebrow badge. Returns (x, width)."""
    t = app.t
    light = is_light(app)
    if tone == "amber":
        bg, border, fg = rgba(t["amber"], 0.14), rgba(t["amber"], 0.38), (t["amber_txt"] if not light else "#8a5208")
    elif tone == "success":
        bg, border, fg = rgba(t["green"], 0.13), rgba(t["green"], 0.38), ("#a8f0d2" if not light else "#0c6b4c")
    elif tone == "plain":
        bg, border, fg = rgba((255, 255, 255), 0.05), rgba(t["line2"], 0.9), t["mut"]
    else:
        bg, border, fg = rgba(t["en"], 0.14), rgba(t["en"], 0.38), ("#d5c9ff" if not light else "#5236c9")
    text_w = tw(text, size, "bold", spacing)
    icon_w = (13 + 5) if icon else 0
    w = int(round(px * 2 + text_w + icon_w))
    scene.rect(x, cy - h / 2.0, w, h, r=r, fill=bg, outline=border, ow=1.0)
    tx = x + px
    if icon:
        scene.icon(icon, tx, cy - 6.5, 13, fg, 1.8)
        tx += 18
    scene.text(tx, cy, text, size, "bold", fg, anchor="lm", spacing=spacing)
    return x, w


def switch(scene, app, x, y, on, *, w=44, h=25, knob=19, glow=True):
    """Draw an iOS-style toggle; (x, y) is the top-left of the track."""
    t = app.t
    light = is_light(app)
    r = h / 2.0
    if on:
        if light:
            top, bot, gcol = "#7c5cff", "#5a3ce0", fade("#7c5cff", 0.55)
        else:
            top, bot, gcol = "#8b6cff", "#a78bfa", fade("#7c5cff", 0.70)
        scene.rect(x, y, w, h, r=r, grad=(rgba(top), rgba(bot)), outline=rgba((255, 255, 255), 0.22), ow=1.0,
                   glow=gcol if glow else None, glow_blur=11)
        kx = x + w - 3 - knob
        scene.rect(kx, y + h - 3 - knob, knob, knob, r=knob / 2.0, fill=(0, 0, 0, 60))
        scene.rect(kx, y + 3, knob, knob, r=knob / 2.0, fill=rgba("#ffffff"))
    else:
        track = "#0e111b" if not light else "#dfe3f0"
        border = rgba(t["line2"], 0.95) if not light else rgba((24, 32, 64), 0.18)
        knob_c = "#66708a" if not light else "#ffffff"
        scene.rect(x, y, w, h, r=r, fill=rgba(track), outline=border, ow=1.0)
        kx = x + 3
        if light:
            scene.rect(kx, y + 3, knob, knob, r=knob / 2.0, fill=rgba(knob_c), outline=rgba((24, 32, 64), 0.14), ow=1.0)
        else:
            scene.rect(kx, y + 3, knob, knob, r=knob / 2.0, fill=rgba(knob_c))


BUTTON_STYLES = {
    "primary": {
        "dark": {"grad": ("#9478ff", "#6a4cf0"), "hover": ("#a58cff", "#7a5cf8"), "fg": "#ffffff", "outline": (255, 255, 255, 38),
                 "glow": (124, 92, 255, 150)},
        "light": {"grad": ("#7c5cff", "#5a3ce0"), "hover": ("#8a6dff", "#6848ec"), "fg": "#ffffff", "outline": (255, 255, 255, 50),
                  "glow": (124, 92, 255, 120)},
    },
    "ghost": {
        "dark": {"grad": ((255, 255, 255, 15), (255, 255, 255, 8)), "hover": ((255, 255, 255, 27), (255, 255, 255, 15)),
                 "fg": "#d6dbf0", "outline": (46, 53, 76, 255)},
        "light": {"grad": ((255, 255, 255, 235), (244, 246, 253, 235)), "hover": ((255, 255, 255, 255), (236, 240, 251, 255)),
                  "fg": "#2c3245", "outline": (24, 32, 64, 46)},
    },
    "violet_glass": {
        "dark": {"grad": ((167, 139, 250, 54), (124, 92, 255, 24)), "hover": ((167, 139, 250, 78), (124, 92, 255, 38)),
                 "fg": "#e6ddff", "outline": (167, 139, 250, 110)},
        "light": {"grad": ((124, 92, 255, 34), (124, 92, 255, 16)), "hover": ((124, 92, 255, 52), (124, 92, 255, 26)),
                  "fg": "#4a30c4", "outline": (124, 92, 255, 100)},
    },
    "ghost_accent": {
        "dark": {"grad": ((139, 108, 246, 40), (109, 77, 242, 18)), "hover": ((139, 108, 246, 62), (109, 77, 242, 30)),
                 "fg": "#d9cfff", "outline": (139, 108, 246, 92)},
        "light": {"grad": ((124, 92, 255, 26), (124, 92, 255, 12)), "hover": ((124, 92, 255, 40), (124, 92, 255, 20)),
                  "fg": "#4a30c4", "outline": (124, 92, 255, 84)},
    },
    "amber": {
        "dark": {"grad": ((245, 176, 76, 26), (245, 176, 76, 16)), "hover": ((245, 176, 76, 44), (245, 176, 76, 26)),
                 "fg": "#ffd596", "outline": (245, 176, 76, 90)},
        "light": {"grad": ((200, 128, 26, 26), (200, 128, 26, 14)), "hover": ((200, 128, 26, 42), (200, 128, 26, 22)),
                  "fg": "#8a5208", "outline": (200, 128, 26, 84)},
    },
    "danger": {
        "dark": {"grad": ((240, 103, 103, 26), (240, 103, 103, 10)), "hover": ((240, 103, 103, 44), (240, 103, 103, 20)),
                 "fg": "#ff9494", "outline": (240, 103, 103, 76)},
        "light": {"grad": ((214, 74, 74, 18), (214, 74, 74, 8)), "hover": ((214, 74, 74, 32), (214, 74, 74, 16)),
                  "fg": "#c53a3a", "outline": (214, 74, 74, 70)},
    },
    "danger_soft": {
        "dark": {"grad": ((240, 103, 103, 24), (240, 103, 103, 12)), "hover": ((240, 103, 103, 40), (240, 103, 103, 22)),
                 "fg": "#ff9d9d", "outline": (240, 103, 103, 66)},
        "light": {"grad": ((214, 74, 74, 16), (214, 74, 74, 8)), "hover": ((214, 74, 74, 28), (214, 74, 74, 14)),
                  "fg": "#c53a3a", "outline": (214, 74, 74, 58)},
    },
    "destructive": {
        "dark": {"grad": ("#f58a8a", "#d9515f"), "hover": ("#ff9c9c", "#e65c6a"), "fg": "#ffffff", "outline": (255, 170, 170, 96),
                 "glow": (240, 103, 103, 140)},
        "light": {"grad": ("#ec6a6a", "#d24552"), "hover": ("#f47c7c", "#dc5260"), "fg": "#ffffff", "outline": (255, 180, 180, 90),
                  "glow": (214, 74, 74, 110)},
    },
}


def button(scene, app, hid, x, y, w, h, label, *, icon=None, style="primary", r=12, size=13.0, weight="semibold",
           icon_size=15, data=None, enabled=True, tooltip=None, focus=True, glow=True, align="center", pad=18,
           plain_color=None):
    """Draw a pill/rounded button and register its hotspot. Returns the hotspot."""
    hovered = app.hover == hid and enabled
    spec = BUTTON_STYLES.get(style, BUTTON_STYLES["ghost"])[app.theme]
    if not enabled:
        if app.theme == "light":
            grad = ((24, 32, 64, 10), (24, 32, 64, 5))
            fg, outline = rgba(app.t["dim"]), rgba((24, 32, 64), 16)
        else:
            grad = ((255, 255, 255, 9), (255, 255, 255, 5))
            fg, outline = rgba(app.t["dim"]), rgba((255, 255, 255), 14)
        scene.rect(x, y, w, h, r=r, grad=grad, outline=outline, ow=1.0)
    else:
        grad = spec["hover"] if hovered else spec["grad"]
        g = tuple(rgba(c) for c in grad)
        outline = rgba(spec["outline"]) if len(spec["outline"]) == 4 else rgba(spec["outline"])
        glow_col = spec.get("glow") if glow else None
        scene.rect(x, y, w, h, r=r, grad=(g[0], g[1]), outline=outline, ow=1.0,
                   glow=(glow_col if glow_col else None), glow_blur=15)
        fg = rgba(plain_color) if plain_color is not None else rgba(spec["fg"])
    label_w = tw(label, size, weight)
    icon_w = (icon_size + 7) if icon else 0
    total = icon_w + label_w
    if align == "center":
        start = x + (w - total) / 2.0
    else:
        start = x + pad
    cy = y + h / 2.0
    tx = start
    if icon:
        col = fg if enabled else rgba(app.t["dim"])
        scene.icon(icon, tx, cy - icon_size / 2.0, icon_size, col, 1.75)
        tx += icon_w
    if label:
        scene.text(tx, cy, label, size, weight, fg, anchor="lm")
    if enabled:
        hs = click_hint(scene, app, hid, x, y, w, h, r=r, tooltip=tooltip, data=data, focus=focus)
        focus_ring(scene, app, hid, x, y, w, h, r)
        return hs
    return None


def icon_button(scene, app, hid, x, y, size, icon, *, tooltip=None, data=None, icon_size=None, color=None, weight=1.7,
                focus=True, ring_r=8):
    """Invisible hit area around a canvas-drawn icon, with focus ring and hover brightening."""
    if color is None:
        color = app.t["en2"] if app.hover == hid else app.t["mut"]
    px = icon_size or int(size * 0.6)
    col = rgba(color) if not isinstance(color, tuple) else color
    scene.icon(icon, x + (size - px) / 2.0, y + (size - px) / 2.0, px, col, weight)
    hs = scene.hotspot(hid, x, y, size, size, radius=ring_r, tooltip=tooltip, focus=focus, data=data)
    if app.kb_focus == hid:
        focus_ring(scene, app, hid, x + 2, y + 2, size - 4, size - 4, max(4, ring_r - 2))
    return hs


def divider(scene, x, y, w, color=None, alpha=0.06):
    col = color or (255, 255, 255)
    scene.rect(x, y, w, 1, fill=rgba(col, alpha))


def art_path(app, variant: str, kind: str = "mini") -> str:
    """Resolve a bundled artwork tile path, or '' when the variant has no tile."""
    if not variant:
        return ""
    base = app.art_dir
    for k in (kind, "card", "mini", "tiny"):
        p = base / f"{k}_{variant}.png"
        if p.is_file():
            return str(p)
    return ""


def draw_art(scene, app, preset, variant_or_kind: str, x, y, size, *, kind="mini", radius=None, gray=False, dim=1.0):
    """Draw the preset artwork tile (bundled tile or monogram fallback)."""
    variant = preset_art_variant(preset) if isinstance(preset, dict) else ""
    path = art_path(app, variant, kind)
    r = {16: 4, 34: 10, 38: 12, 82: 13}.get(size, radius if radius is not None else size * 0.27)
    if path:
        scene.image(path, x, y, size, size, r=r, gray=gray, dim=dim)
    else:
        name = str(preset.get("name", "?")) if isinstance(preset, dict) else "?"
        scene.monogram(name, x, y, size, size, r=r, seed=str(preset.get("id", "")) if isinstance(preset, dict) else "")


def preset_art_variant(preset: dict) -> str:
    """Local in-app artwork tile for a preset, or '' when only the monogram is available."""
    kind = str(preset.get("kind", "custom"))
    if kind == "fortnite_minimal":
        return "fortnite"
    if kind == "fortnite_lyre":
        return "fortnite_lyre"
    if kind == "roblox_lyre":
        return "roblox_lyre"
    large = str(preset.get("large_image") or "").strip().lower()
    small = str(preset.get("small_image") or "").strip().lower()
    if not large:
        return ""
    if large == "fortnite_cover" or "1578513143263527174" in large or "1578510299869216919" in large:
        return "fortnite_lyre" if small == "lyre_icon" else "fortnite"
    if large == "roblox_cover":
        return "roblox_lyre" if small == "lyre_icon" else "roblox"
    if large == "lyre_icon":
        return "lyre"
    return ""


def trigger_icon(trigger_key: str) -> str:
    return {"cloud": "globe", "website": "globe", "desktop": "monitor", "either": "activity"}.get(trigger_key, "activity")
