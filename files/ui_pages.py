# language: Python 3, file: ui_pages.py, target: Windows 11, Pillow 13 + Tk
"""Aurora page renderers: Overview, Presets, Settings, plus the shared rail, footer, toasts and tooltips.

Each build_* function takes the App (for state) and the client size and returns
an aurora.Scene. Drawing is stateless; clicks are routed by hotspot id.
"""
from __future__ import annotations

import getpass
import os
import time
from pathlib import Path

import updater
from aurora import Scene, ellipsis, fade, measure, rgba, tokens, wrap_count
from ui_kit import (art_path, badge, button, card, click_hint, divider, draw_art, focus_ring, glass, icon_button,
                    is_light, pill, preset_art_variant, switch, trigger_icon, tw)

RAIL_W = 68
FOOTER_H = 58

TRIGGER_LABELS = {
    "cloud": "Cloud gaming",
    "desktop": "Desktop app",
    "either": "Desktop or cloud",
}
TRIGGER_SHORT = {
    "cloud": "Cloud gaming",
    "desktop": "Desktop app",
    "either": "Desktop or cloud",
}
SOURCE_LABELS_LOCAL = {
    "desktop": "Desktop app",
    "website": "Website",
    "either": "Either",
}
SOURCE_ORDER = ["desktop", "website", "either"]

BUILTIN_HELP = {
    "fortnite_minimal": (
        "Fortnite stream tab on Xbox Cloud Gaming (/play) or GeForce NOW. Idle catalog pages do not match. "
        "Lyre.exe switches this preset to Fortnite with Lyre; both share one timer. Fortnite has top priority."
    ),
    "fortnite_lyre": (
        "The same cloud Fortnite tabs as Fortnite, but shown while Lyre.exe is running. Both Fortnite presets "
        "share one timer. Closing Lyre.exe switches back to Fortnite; Fortnite has top priority."
    ),
    "roblox_lyre": (
        "RobloxPlayerBeta.exe while Lyre.exe is also running. Closing Lyre.exe clears Roblox presence but keeps "
        "the timer; closing Roblox resets it. Fortnite stream tabs take priority."
    ),
}

DETECTION_HELP = (
    "Desktop app matches while a process with this executable name is running. Website matches when the browser "
    "helper reports an open tab whose address starts with this URL. Either matches whichever is found first. "
    "Detection runs continuously in the background and never changes which preset is selected here."
)


# --------------------------------------------------------------------------- shared chrome


def rail(scene, app, active: str, body_h: int, *, glassy: bool = False):
    t = app.t
    light = is_light(app)
    w, h = RAIL_W, int(body_h)
    if light:
        grad = ((255, 255, 255, 150), (255, 255, 255, 90)) if glassy else ((255, 255, 255, 110), (255, 255, 255, 70))
        line_col = rgba((24, 32, 64), 26)
    else:
        grad = ((255, 255, 255, 14), (255, 255, 255, 5)) if glassy else ((13, 16, 24, 120), (13, 16, 24, 70))
        line_col = rgba(t["line"], 1.0) if not glassy else rgba((255, 255, 255), 20)
    scene.rect(0, 0, w, h, grad=grad, fill=(0, 0, 0, 0))
    scene.rect(w - 1, 0, 1, h, fill=line_col)

    entries = [("overview", "home", "Overview"), ("presets", "presets", "Presets"), ("settings", "settings", "Settings")]
    by = 18
    for key, icon_name, title in entries:
        hid = f"nav:{key}"
        on = key == active
        bx, byy, bs = 13, by, 42
        hovered = app.hover == hid and not on
        if on:
            if glassy and not light:
                scene.rect(bx, byy, bs, bs, r=13, grad=(rgba((140, 111, 251, 140)), rgba((103, 232, 249, 36))),
                           outline=rgba((167, 139, 250, 158)), ow=1.0, glow=fade("#7c5cff", 0.65), glow_blur=16)
            else:
                scene.rect(bx, byy, bs, bs, r=12, fill=rgba(t["en"], 0.14), outline=rgba(t["en"], 0.28), ow=1.0)
            bar = "#8b6cf6" if not light else "#6d4df2"
            scene.rect(0, byy + 11, 3, bs - 22, r=1.5, fill=rgba(bar), glow=fade("#8b6cf6", 0.5), glow_blur=7)
            scene.icon(icon_name, bx + 11.5, byy + 11.5, 19, "#ffffff" if (glassy and not light) else ("#b9a6ff" if not light else "#5a3fd8"), 1.7)
        else:
            if hovered:
                scene.rect(bx, byy, bs, bs, r=12, fill=rgba((255, 255, 255), 0.045) if not light else rgba((24, 32, 64), 0.05))
            icon_col = (t["mut"] if not light else "#6c7590") if not (glassy and not light) else "#8a90b8"
            if hovered:
                icon_col = "#d7d9f5" if not light else "#2c3245"
            scene.icon(icon_name, bx + 11.5, byy + 11.5, 19, icon_col, 1.7)
        scene.hotspot(hid, bx, byy, bs, bs, radius=12, tooltip=title, focus=True)
        focus_ring(scene, app, hid, bx, byy, bs, bs, 12)
        by += 42 + 8

    # help button pinned to the bottom of the rail
    hx, hy, hs = 13, h - 18 - 42, 42
    hid = "open-howto"
    hovered = app.hover == hid
    if hovered:
        scene.rect(hx, hy, hs, hs, r=12, fill=rgba((255, 255, 255), 0.045) if not light else rgba((24, 32, 64), 0.05))
    scene.icon("help", hx + 11.5, hy + 11.5, 19, ("#d7d9f5" if not light else "#2c3245") if hovered else t["dim"], 1.7)
    scene.hotspot(hid, hx, hy, hs, hs, radius=12, tooltip="How to connect", focus=True)
    focus_ring(scene, app, hid, hx, hy, hs, hs, 12)


def footer_state(status: dict, now: float) -> tuple[str, str, str]:
    """(title, subtitle, tone) for the always-visible footer pill."""
    status = status or {}
    live = bool(status.get("live"))
    discord = str(status.get("discord") or "Disconnected")
    preset = str(status.get("preset") or "None")
    paused = bool(status.get("paused")) or discord == "Paused"
    active = preset not in ("", "None")
    start = status.get("timer_start")
    clock = ""
    if active and start and not paused:
        elapsed = max(0, int(float(now) - float(start)))
        clock = f"{elapsed // 3600:02d}:{(elapsed % 3600) // 60:02d}:{elapsed % 60:02d}"
    if not live:
        return "Starting", "Reading app status", "muted"
    if paused:
        return "Paused", "Nothing shared", "muted"
    if discord == "Connected":
        if active:
            return "Connected", f"Sharing {preset}" + (f" · {clock}" if clock else ""), "success"
        return "Connected", "Nothing shared", "success"
    if discord == "Ready":
        if active:
            return "Connecting", f"{preset} ready", "amber"
        return "Discord ready", "Nothing shared", "success"
    if discord == "Waiting for Discord":
        return "Waiting for Discord", (f"{preset} ready" if active else "Nothing shared"), "amber"
    if discord == "Reconnecting":
        return "Reconnecting", (f"{preset} ready" if active else "Nothing shared"), "amber"
    return "Discord not connected", (f"{preset} detected" if active else "Nothing shared"), "amber"


TONES = {
    "amber": {"dot": "#f5b04c", "halo": (245, 176, 76, 42), "bg": (245, 176, 76, 20), "border": (245, 176, 76, 58),
              "fg": ("#f5c47e", "#8a5208"), "glow": (245, 176, 76, 150)},
    "success": {"dot": "#58d6a8", "halo": (88, 214, 168, 38), "bg": (88, 214, 168, 20), "border": (88, 214, 168, 62),
                "fg": ("#9fe9c8", "#0c6b4c"), "glow": (88, 214, 168, 130)},
    "muted": {"dot": "#7a839b", "halo": (122, 131, 155, 30), "bg": (255, 255, 255, 11), "border": (255, 255, 255, 24),
              "fg": ("#b9c0d4", "#5b6378"), "glow": None},
    "danger": {"dot": "#f06767", "halo": (240, 103, 103, 38), "bg": (240, 103, 103, 20), "border": (240, 103, 103, 60),
               "fg": ("#ff9d9d", "#b03232"), "glow": (240, 103, 103, 130)},
}


def tone_palette(app, tone: str) -> dict:
    light = is_light(app)
    base = TONES.get(tone, TONES["muted"])
    pal = dict(base)
    pal["fg_now"] = base["fg"][1] if light else base["fg"][0]
    if light and tone == "muted":
        pal["bg"] = (24, 32, 64, 12)
        pal["border"] = (24, 32, 64, 28)
    return pal


def draw_footer(scene, app, w: int, h: int):
    t = app.t
    light = is_light(app)
    body_h = int(h) - FOOTER_H
    fy = body_h
    top_line = rgba((24, 32, 64), 30) if light else rgba((255, 255, 255), 20)
    if light:
        scene.rect(0, fy, w, FOOTER_H, fill=(247, 248, 253, 244))
    else:
        scene.rect(0, fy, w, FOOTER_H, fill=(9, 11, 18, 232))
    scene.rect(0, fy, w, 1, fill=top_line)
    cy = fy + FOOTER_H / 2.0

    title, sub, tone = footer_state(app.status, app.now)
    pal = tone_palette(app, tone)
    dot, halo = pal["dot"], pal["halo"]
    title_w = tw(title, 12.5, "semibold")
    sub_w = tw(sub, 12.5, "regular")
    sep_w = tw(" · ", 12.5, "regular")
    ph, px = 34, 14
    # measure then draw pill (left aligned at x=18)
    left = 18
    pill_w = int(round(px * 2 + 8 + 9 + title_w + sep_w + sub_w))
    retry = tone in ("amber", "danger") and bool(app.status.get("live")) and not app.status.get("paused")
    hovered = retry and app.hover == "footer-retry"
    scene.rect(left, cy - ph / 2.0, pill_w, ph, r=ph / 2.0, fill=rgba(pal["bg"]), outline=rgba(pal["border"]), ow=1.0)
    dx = left + px
    if pal.get("glow"):
        scene.rect(dx - 2, cy - 5.5, 12, 12, r=6, fill=rgba(dot, 0.20), glow=fade(dot, 0.55))
    scene.rect(dx, cy - 3.5, 7, 7, r=3.5, fill=rgba(dot))
    tx = dx + 7 + 9
    scene.text(tx, cy, title, 12.5, "semibold", pal["fg_now"], anchor="lm")
    scene.text(tx + title_w, cy, " · ", 12.5, "regular", rgba(pal["fg_now"], 0.55), anchor="lm")
    scene.text(tx + title_w + sep_w, cy, sub, 12.5, "regular", rgba(pal["fg_now"], 0.86), anchor="lm")
    if retry:
        scene.hotspot("footer-retry", left, cy - ph / 2.0, pill_w, ph, radius=ph / 2.0,
                      tooltip="Retry the Discord connection now", focus=True)
        focus_ring(scene, app, "footer-retry", left, cy - ph / 2.0, pill_w, ph, ph / 2.0)

    paused = bool(app.status.get("paused")) or str(app.status.get("discord") or "") == "Paused"
    quit_w = 64
    quit_x = w - 22 - quit_w
    b_y, b_h = cy - 17, 34
    pause_label = "Resume" if paused else "Pause"
    pause_w = max(70, int(round(tw(pause_label, 12.5, "semibold") + 30)))
    pause_x = quit_x - 10 - pause_w
    button(scene, app, "footer-quit", quit_x, b_y, quit_w, b_h, "Quit", style="danger", r=10, size=12.5, glow=False)
    button(scene, app, "footer-pause", pause_x, b_y, pause_w, b_h, pause_label, style="ghost", r=10, size=12.5, glow=False)


def draw_toasts(scene, app, w: int, body_h: int):
    visible = [t for t in getattr(app, "toasts", []) if t.get("expires", 0) > app.now]
    if not visible:
        return
    light = is_light(app)
    max_w = min(400, int(w) - 48)
    y_bottom = int(body_h) - 14
    for toast in reversed(visible[-4:]):
        tone = toast.get("tone", "info")
        title = str(toast.get("title", ""))
        message = str(toast.get("message", ""))
        if tone == "success":
            icon, key = "shield", "success"
        elif tone == "error":
            icon, key = "warning", "danger"
        elif tone == "warn":
            icon, key = "warning", "amber"
        else:
            icon, key = "info", "amber"
        pal = tone_palette(app, key)
        pad = 14
        icon_box = 30
        text_x = pad + icon_box + 11
        text_w = max_w - text_x - pad - 16
        lines = wrap_count(message, 12, "regular", text_w) if message else 0
        msg_h = lines * 12 * 1.5
        inner_h = 18 + (6 + msg_h if message else 0)
        th = int(round(max(52, inner_h + pad * 2)))
        y = y_bottom - th
        x = int(w) - 24 - max_w
        hovered = app.hover == f"toast:{toast.get('id')}"
        if light:
            grad = ((255, 255, 255, 252), (243, 246, 252, 252))
            border = rgba((24, 32, 64), 0.16)
        else:
            grad = ((30, 34, 50, 248), (22, 25, 38, 248))
            border = rgba((255, 255, 255), 0.14 if hovered else 0.11)
        scene.rect(x, y, max_w, th, r=14, grad=grad, outline=border, ow=1.0, glow=fade("#000000", 0.45) if not light else None,
                   glow_blur=18)
        # icon tile
        ix, iy = x + pad, y + pad
        accent = pal["dot"]
        scene.rect(ix, iy, icon_box, icon_box, r=10, fill=rgba(accent, 0.14), outline=rgba(accent, 0.34), ow=1.0)
        scene.icon(icon, ix + (icon_box - 16) / 2.0, iy + (icon_box - 16) / 2.0, 16, pal["fg_now"], 1.8)
        scene.text(x + text_x, iy + 1, title, 13, "bold", app.t["txt"] if not light else "#151927", anchor="lt", max_w=text_w + 8)
        if message:
            scene.rich(x + text_x, iy + 21, text_w, [(message, "regular", app.t["mut"])], size=12, line_h=18)
        icon_button(scene, app, f"toast-close:{toast.get('id')}", x + max_w - 34, y + 9, 24, "close", icon_size=12,
                    focus=False, ring_r=6)
        scene.hotspot(f"toast:{toast.get('id')}", x, y, max_w, th, radius=14, focus=False)
        y_bottom = y - 10


def draw_tooltip(scene, app, w: int, h: int):
    """Floating tooltip for the hovered hotspot when it carries tooltip text."""
    if app.kb_focus or getattr(app, "_dialog_depth", 0):
        return
    hid = app.hover
    if not hid or not app.scene:
        return
    hs = app.scene.hotspot_by_id(hid)
    if hs is None or not hs.tooltip:
        return
    text = str(hs.tooltip)
    size = 11.5
    tw_ = tw(text, size, "regular")
    bw, bh = int(round(tw_ + 22)), 28
    mx, my = app.mouse
    x = mx + 14
    y = my + 18
    if x + bw > w - 8:
        x = w - 8 - bw
    if y + bh > h - 8:
        y = my - 10 - bh
    x = max(8, x)
    y = max(8, y)
    light = is_light(app)
    scene.rect(x, y, bw, bh, r=8, fill=rgba("#ffffff" if light else "#141826", 0.98 if light else 0.97),
               outline=rgba((24, 32, 64), 48) if light else rgba((255, 255, 255), 0.13), ow=1.0)
    scene.text(x + 11, y + bh / 2.0, text, size, "regular", "#2c3245" if light else "#e2e6f5", anchor="lm")
    app.tooltip_visible = text


# --------------------------------------------------------------------------- custom title bar

TITLE_H = 40
TITLE_BTN_W = 46
TITLE_TEXT = "Custom Discord RPCs"


def build_titlebar(app, w: int) -> Scene:
    """Glass strip drawn at the top of the window in place of the native caption.

    The window keeps its native frame (snap, resize, taskbar, shadows); only the
    caption pixels are ours: Orbit icon on the left, title centered, window
    controls on the right. Returned scene is transparent outside the strip and
    carries title-* hotspots in window coordinates.
    """
    t = app.t
    light = is_light(app)
    h = TITLE_H
    scene = Scene(w, h, app.theme, None)
    if light:
        scene.rect(0, 0, w, h, grad=((251, 252, 255, 248), (242, 244, 251, 248)))
    else:
        scene.rect(0, 0, w, h, grad=((15, 18, 29, 250), (10, 12, 21, 250)))
    scene.rect(0, h - 1, w, 1, fill=rgba((24, 32, 64), 26) if light else rgba((255, 255, 255), 20))

    icon = Path(__file__).resolve().parent / "assets" / "icon32.png"
    if icon.is_file():
        scene.image(str(icon), 16, (h - 20) / 2.0, 20, 20, r=6)
    scene.title_center_x = w / 2.0
    scene.text(w / 2.0, h / 2.0, TITLE_TEXT, 13, "semibold", "#2c3245" if light else "#cfd3e6",
               anchor="mm", spacing=0.15)

    try:
        zoomed = str(app.root.state()) == "zoomed"
    except Exception:
        zoomed = False
    controls = (
        ("title-min", "minimize"),
        ("title-max", "restore" if zoomed else "maximize"),
        ("title-close", "close"),
    )
    x0 = w - TITLE_BTN_W * len(controls)
    for i, (hid, icon_name) in enumerate(controls):
        bx = x0 + i * TITLE_BTN_W
        hovered = app.hover == hid
        if hid == "title-close":
            if hovered:
                scene.rect(bx, 0, TITLE_BTN_W, h, fill=rgba("#e5484d", 0.97))
                col = "#ffffff"
            else:
                col = "#2c3245" if light else "#e6e9f6"
        else:
            if hovered:
                scene.rect(bx, 0, TITLE_BTN_W, h, fill=rgba((24, 32, 64), 0.07) if light else rgba((255, 255, 255), 0.085))
            col = "#3b4257" if light else "#c6cade"
        size = 12 if hid == "title-close" else 11
        scene.icon(icon_name, bx + (TITLE_BTN_W - size) / 2.0, (h - size) / 2.0, size, col, 1.75)
        scene.hotspot(hid, bx, 0, TITLE_BTN_W, h, radius=0, tooltip=None, focus=False)
    return scene


# --------------------------------------------------------------------------- overview


def _overview_preview_preset(app) -> dict | None:
    """Preset shown in the Live Preview: active preset, else the edited or first enabled one."""
    status = app.status or {}
    name = str(status.get("preset") or "None")
    if name not in ("", "None"):
        for p in app.presets:
            if str(p.get("name")) == name:
                return p
    sel = app.selected_preset()
    if sel is not None and sel.get("enabled"):
        return sel
    for p in app.presets:
        if p.get("enabled"):
            return p
    return app.presets[0] if app.presets else None


def _overview_connection(app) -> tuple[str, str, str]:
    """(title, message, tone) for the sidebar connection card."""
    status = app.status or {}
    live = bool(status.get("live"))
    discord = str(status.get("discord") or "Disconnected")
    paused = bool(status.get("paused")) or discord == "Paused"
    active = str(status.get("preset") or "None") not in ("", "None")
    if not live:
        return "Checking status", "Reading the current app status.", "muted"
    if paused:
        return "Sharing paused", "Presence is cleared. Timers and detection keep running.", "muted"
    if discord == "Connected":
        if active:
            return (
                "Discord connected",
                "Rich Presence is being shared with Discord. If it does not appear there, check Activity Privacy "
                "in Discord settings and avoid Invisible status.",
                "success",
            )
        return "Discord connected", "Discord is ready and waiting for a matching preset.", "success"
    if discord == "Ready":
        if active:
            return "Connecting to Discord", "Opening the Discord pipe so the activity can start.", "amber"
        return "Discord ready", "Discord is running. Sharing starts when a preset matches.", "success"
    if discord == "Reconnecting":
        return "Reconnecting to Discord", "Discord closed or restarted. Your preset and timer are kept while the app reconnects on its own.", "amber"
    if discord == "Waiting for Discord":
        return "Discord not connected", "The Discord desktop app isn't reachable, so the RPC pipe can't open yet. Start Discord and sharing begins on its own.", "amber"
    if active:
        return "Discord not connected", "The Discord desktop app isn't running, so nothing is shared yet. Start Discord and sharing begins on its own.", "amber"
    return "Discord not connected", "The Discord desktop app isn't running, so the RPC pipe can't open yet. Start Discord and sharing begins on its own.", "amber"


def build_overview(app, w: int, h: int) -> Scene:
    t = app.t
    light = is_light(app)
    scene = Scene(w, h, app.theme, "overview")
    app._entry_clip = None
    body_h = h - FOOTER_H
    rail(scene, app, "overview", body_h)

    col_x = RAIL_W
    col_w = 388
    cx = col_x + 20
    cw = col_w - 20 - 18
    scene.rect(col_x + col_w - 1, 0, 1, body_h, fill=rgba(t["line"], 1.0) if not light else rgba((24, 32, 64), 24))
    if not light:
        scene.rect(col_x, 0, col_w - 1, body_h, fill=(13, 16, 24, 120))
    else:
        scene.rect(col_x, 0, col_w - 1, body_h, fill=(255, 255, 255, 96))

    # eyebrow + title + subtitle
    scene.text(cx, 24, "STATUS", 11, "bold", "#8b6cf6" if not light else "#6d4df2", spacing=1.55)
    scene.text(cx, 42, "Overview", 22, "semibold", t["txt"], spacing=-0.1)
    sub_h = scene.rich(cx, 79, cw, [("What Discord is seeing right now, and everything the app will fall back to.", "regular", t["mut"])],
                       size=12.5, line_h=12.5 * 1.5)
    y = 79 + sub_h + 18

    # connection card
    title, msg, tone = _overview_connection(app)
    pal = tone_palette(app, tone)
    pad_x, pad_t, pad_b = 17, 16, 16
    msg_w = cw - pad_x * 2
    msg_h = wrap_count(msg, 12.5, "regular", msg_w) * (12.5 * 1.55)
    btn_label = "How to connect"
    btn_w = int(round(14 * 2 + 14 + 7 + tw(btn_label, 12, "semibold")))
    card_h = pad_t + 21 + 7 + msg_h + 12 + 34 + pad_b
    if light:
        grads = {
            "amber": ((255, 243, 222, 240), (255, 250, 241, 240)),
            "success": ((230, 249, 240, 240), (244, 252, 248, 240)),
            "muted": ((255, 255, 255, 230), (246, 248, 253, 230)),
        }
        outline = rgba(pal["border"]) if tone != "muted" else rgba((24, 32, 64), 30)
        msg_col = "#7d5a25" if tone == "amber" else ("#2f6b59" if tone == "success" else t["mut"])
    else:
        grads = {
            "amber": ((52, 41, 34, 238), (21, 23, 31, 238)),
            "success": ((30, 50, 46, 238), (19, 27, 31, 238)),
            "muted": ((27, 31, 46, 230), (18, 21, 32, 230)),
        }
        outline = rgba(pal["border"]) if tone != "muted" else rgba((255, 255, 255), 24)
        msg_col = "#c9b48e" if tone == "amber" else ("#98cbb9" if tone == "success" else t["mut"])
    scene.rect(cx, y, cw, card_h, r=16, grad=grads[tone], outline=outline, ow=1.0,
               glow=fade(pal["dot"], 0.16) if tone != "muted" else None, glow_blur=24)
    # pulse dot + title
    dot_x, dot_cy = cx + pad_x + 5, y + pad_t + 10
    if pal.get("glow") and tone != "muted":
        scene.rect(dot_x - 7, dot_cy - 7, 24, 24, r=12, fill=rgba(pal["dot"], 0.16), glow=fade(pal["dot"], 0.55), glow_blur=9)
    scene.rect(dot_x - 5, dot_cy - 5, 10, 10, r=5, fill=rgba(pal["dot"]))
    scene.text(cx + pad_x + 22, dot_cy, title, 15, "semibold", pal["fg_now"], anchor="lm")
    msg_y = y + pad_t + 21 + 7
    scene.rich(cx + pad_x, msg_y, msg_w, [(msg, "regular", msg_col)], size=12.5, line_h=12.5 * 1.55)
    by = msg_y + msg_h + 12
    hovered = app.hover == "open-howto-card"
    scene.rect(cx + pad_x, by, btn_w, 34, r=10,
               fill=rgba(pal["dot"], 0.16 if hovered else 0.10), outline=rgba(pal["dot"], 0.40), ow=1.0)
    scene.icon("help", cx + pad_x + 14, by + 10, 14, pal["fg_now"], 1.8)
    scene.text(cx + pad_x + 14 + 14 + 7, by + 17, btn_label, 12, "semibold", pal["fg_now"], anchor="lm")
    scene.hotspot("open-howto-card", cx + pad_x, by, btn_w, 34, radius=10, tooltip="How to connect Discord", focus=True)
    if app.kb_focus == "open-howto-card":
        focus_ring(scene, app, "open-howto-card", cx + pad_x, by, btn_w, 34, 10)
    y = y + card_h + 18

    # section header
    scene.text(cx + 4, y, "PRESETS AT A GLANCE", 10.5, "bold", t["dim"], spacing=1.45)
    enabled_count = sum(1 for p in app.presets if p.get("enabled"))
    count_text = f"{enabled_count} OF {len(app.presets)} ENABLED"
    scene.text(cx + cw - 4, y + 1, count_text, 10.5, "semibold", t["dim"], anchor="rt", spacing=0.55)
    mini_top = y + 14 + 10

    # Add Preset button at the bottom
    add_y = body_h - 18 - 40
    button(scene, app, "add-preset", cx, add_y, cw, 40, "Add Preset", icon="plus", style="violet_glass", r=12,
           size=12.5, icon_size=14)
    mini_bottom = add_y - 10
    mini_h = max(120, mini_bottom - mini_top)

    # rows geometry
    rx = cx + 12
    rw = cw - 24
    hint_text = ("Use the arrows to move a preset up or down. New presets slot in automatically and the list grows to fit.")
    hint_lines = wrap_count(hint_text, 11.5, "regular", rw - 22 - 13 - 8)
    hint_h = 12 + max(16, hint_lines * 16.5) + 10
    rows_top = mini_top + 6
    rows_bottom = mini_bottom - hint_h
    avail = max(30, rows_bottom - rows_top)
    n = len(app.presets)
    row_h = max(58.0, min(84.0, avail / max(1, n)))
    content_h = row_h * n
    max_off = max(0.0, content_h - avail)
    off = max(0.0, min(float(app.scroll.get("overview_rows", 0.0)), max_off))
    app.scroll["overview_rows"] = off
    if max_off > 0.5:
        app.scroll_areas.append({"id": "overview_rows", "x": rx, "y": rows_top, "w": rw, "h": avail,
                                 "content": content_h, "viewport": avail})

    # minicard surface
    if light:
        scene.rect(cx, mini_top, cw, mini_h, r=14, fill=(255, 255, 255, 228), outline=rgba((24, 32, 64), 26), ow=1.0)
    else:
        scene.rect(cx, mini_top, cw, mini_h, r=14, fill=(20, 24, 36, 205), outline=rgba(t["line"], 1.0), ow=1.0)

    if n == 0:
        scene.text(cx + cw / 2.0, mini_top + mini_h / 2.0, "No presets yet — add one below.", 12.5, "regular", t["mut"], anchor="mm")
    else:
        with scene.clip(rx, rows_top, rw, avail):
            for i, preset in enumerate(app.presets):
                ry = rows_top + i * row_h - off
                if ry + row_h <= rows_top - 1 or ry >= rows_bottom + 1:
                    continue
                pid = str(preset.get("id") or f"idx{i}")
                name = str(preset.get("name") or "").strip() or "Unnamed"
                enabled = bool(preset.get("enabled"))
                trigger_key = app.trigger_key(preset)
                row_hover = app.hover in (f"ov-row:{pid}", f"ov-up:{pid}", f"ov-down:{pid}")
                if row_hover:
                    scene.rect(rx, ry + 1, rw, row_h - 2, r=10, fill=rgba((255, 255, 255), 0.035) if not light else rgba((24, 32, 64), 0.035))
                cy = ry + row_h / 2.0
                art_x = rx + 4
                if not enabled:
                    draw_art(scene, app, preset, "", art_x, cy - 17, 34, kind="mini", gray=True, dim=0.55)
                else:
                    draw_art(scene, app, preset, "", art_x, cy - 17, 34, kind="mini")
                pill_text = "Enabled" if enabled else "Disabled"
                pill_w_est = int(round(16 + 10 + tw(pill_text, 10.5, "bold", 0.15)))
                pill_right = rx + rw - 6
                pill_rect = pill(scene, app, pill_right - pill_w_est, cy - 11, pill_text, kind="enabled" if enabled else "disabled",
                                 h=22, size=10.5, right=pill_right)
                arrows_x = pill_right - pill_w_est - 12 - 24
                name_x = art_x + 34 + 12
                name_max = max(40.0, arrows_x - 12 - name_x)
                name_full_w = tw(name, 13.5, "semibold")
                truncated = name_full_w > name_max
                name_top = cy - 17.5
                name_col = (t["txt"] if not light else "#1b2030") if enabled else (("#6b7390") if not light else "#8b92a6")
                scene.text(name_x, name_top, name, 13.5, "semibold", name_col, anchor="lt", max_w=name_max)
                trig_col = (t["dim"] if not light else "#7d8598") if enabled else (("#565e77") if not light else "#9aa1b3")
                scene.icon(trigger_icon(trigger_key), name_x, name_top + 22, 12, trig_col, 1.8)
                scene.text(name_x + 17, name_top + 21, TRIGGER_LABELS[trigger_key], 11.5, "regular", trig_col, anchor="lt")
                # reorder arrows
                for which, icon_name, arrow_y, arrow_enabled, tip in (
                    ("up", "chevron-up", cy - 21.5, i > 0, "Move up"),
                    ("down", "chevron-down", cy + 2.5, i < n - 1, "Move down"),
                ):
                    hid = f"ov-{which}:{pid}"
                    if arrow_enabled:
                        abg = rgba((255, 255, 255), 0.06 if app.hover == hid else 0.04) if not light else rgba((24, 32, 64), 0.05)
                        aborder = rgba((255, 255, 255), 0.09) if not light else rgba((24, 32, 64), 0.10)
                        acol = "#b9c0d4" if not light else "#454d63"
                        if app.hover == hid:
                            abg = rgba(t["en"], 0.16)
                            aborder = rgba(t["en"], 0.40)
                            acol = t["en2"] if not light else "#5236c9"
                        scene.rect(arrows_x, arrow_y, 24, 19, r=6, fill=abg, outline=aborder, ow=1.0)
                        scene.icon(icon_name, arrows_x + 6, arrow_y + 3.5, 12, acol, 2.0)
                        scene.hotspot(hid, arrows_x - 1, arrow_y - 1, 26, 21, radius=7, tooltip=tip, focus=True, data={"id": pid})
                        if app.kb_focus == hid:
                            focus_ring(scene, app, hid, arrows_x, arrow_y, 24, 19, 6)
                    else:
                        scene.rect(arrows_x, arrow_y, 24, 19, r=6, fill=rgba((255, 255, 255), 0.018) if not light else rgba((24, 32, 64), 0.02),
                                   outline=rgba((255, 255, 255), 0.03) if not light else rgba((24, 32, 64), 0.04), ow=1.0)
                        scene.icon(icon_name, arrows_x + 6, arrow_y + 3.5, 12, rgba(t["dim"], 0.30), 2.0)
                # row separator
                if i < n - 1:
                    scene.rect(rx + 2, ry + row_h - 0.5, rw - 4, 1,
                               fill=rgba((255, 255, 255), 0.045) if not light else rgba((24, 32, 64), 0.06))
                scene.hotspot(f"ov-row:{pid}", rx, ry + 1, rw, row_h - 2, radius=10, focus=False,
                              tooltip=name if truncated else None, data={"id": pid})

        # hint pinned under the rows
        hy = rows_bottom + 1
        scene.rect(rx + 4, hy, rw - 8, 1, fill=rgba((255, 255, 255), 0.055) if not light else rgba((24, 32, 64), 0.07))
        icon_y = hy + 12 + max(0, (max(16, hint_lines * 16.5) - 14) / 2.0)
        scene.icon("reorder", rx + 8, icon_y, 14, t["dim"], 1.8)
        scene.rich(rx + 8 + 13 + 8, hy + 12 + max(0, (max(16, hint_lines * 16.5) - hint_lines * 16.5) / 2.0), rw - 22 - 13 - 8,
                   [(hint_text, "regular", t["dim"])], size=11.5, line_h=16.5)

    # ---------------- main column
    mx = col_x + col_w + 30
    mw = w - mx - 30
    if mw < 200:
        return scene
    mcy = 22 + 15
    scene.text(mx, 22, "Live Preview", 22, "semibold", t["txt"], spacing=-0.15)
    title_w = tw("Live Preview", 22, "semibold")
    badge(scene, app, mx + title_w + 12, mcy, "DRAFT", tone="tint", h=24, size=10.0, spacing=1.3, px=9, r=7)
    right_txt = "Auto-detection on"
    rt_w = tw(right_txt, 12, "semibold")
    rt_x = mx + mw
    scene.text(rt_x, mcy, right_txt, 12, "semibold", "#9aa3bd" if not light else "#6a7288", anchor="rm")
    scene.rect(rt_x - rt_w - 15, mcy - 3.5, 7, 7, r=3.5, fill=rgba(t["en"]), glow=fade(t["en"], 0.55), glow_blur=10)

    foot_h = 66
    foot_top = body_h - foot_h
    p_top = 66
    p_bottom = foot_top - 12
    p_h = max(220, p_bottom - p_top)
    if light:
        scene.rect(mx, p_top, mw, p_h, r=16, grad=((255, 255, 255, 236), (246, 248, 253, 236)), outline=rgba((24, 32, 64), 22), ow=1.0)
    else:
        scene.rect(mx, p_top, mw, p_h, r=16, grad=((22, 26, 40, 226), (16, 20, 31, 226)), outline=rgba(t["line"], 1.0), ow=1.0)

    # preview card header
    scene.text(mx + 20, p_top + 17, "Discord Presence Preview", 14, "semibold", t["txt"])
    target = _overview_preview_preset(app)
    tag_text = "NO PRESET"
    if target is not None:
        tname = str(target.get("name") or "Unnamed").strip() or "Unnamed"
        custom_int = str(target.get("integration") or ("custom" if target.get("kind", "custom") == "custom" else "default")) == "custom"
        raw_tag = f"{'CUSTOM' if custom_int else 'DEFAULT'} PRESET · {tname.upper()}"
        tag_text = ellipsis(raw_tag, 10, "bold", max(120, mw - 330), 1.0)
        tag_w = int(round(tw(tag_text, 10, "bold", 1.0) + 18))
        tag_col = t["dim"] if not light else "#7d8598"
        scene.rect(mx + mw - 20 - tag_w, p_top + 17, tag_w, 24, r=6,
                   fill=rgba((255, 255, 255), 0.04) if not light else rgba((24, 32, 64), 0.04),
                   outline=rgba(t["line2"], 1.0) if not light else rgba((24, 32, 64), 0.12), ow=1.0)
        scene.text(mx + mw - 20 - tag_w + 9, p_top + 29, tag_text, 10, "bold", tag_col, anchor="lm", spacing=1.0)

    dg_x0 = mx + 20
    dg_x1 = mx + mw - 20
    dg_w = dg_x1 - dg_x0
    dg_top = p_top + 16 + 24 + 10
    dg_bottom = p_bottom - 18
    dg_h = dg_bottom - dg_top
    if dg_h > 140 and dg_w > 260:
        _draw_preview_dgrid(scene, app, target, dg_x0, dg_top, dg_w, dg_h)

    # main footer row
    divider(scene, mx, foot_top, mw, alpha=0.07 if not light else 0.05, color=(255, 255, 255) if not light else (24, 32, 64))
    bf_y = foot_top + 12
    test_label = "Test Detection"
    test_w = int(round(20 * 2 + 15 + 8 + tw(test_label, 13, "semibold")))
    button(scene, app, "test-detection", mx, bf_y, test_w, 42, test_label, icon="activity", style="primary", r=12,
           size=13, icon_size=15)
    open_label = "Open Presets"
    open_w = int(round(20 * 2 + 15 + 8 + tw(open_label, 13, "semibold")))
    button(scene, app, "open-presets", mx + test_w + 10, bf_y, open_w, 42, open_label, icon="presets", style="ghost", r=12,
           size=13, icon_size=15)
    hint = "Detection checks what is running without changing the active preset."
    avail_hint = mw - (test_w + open_w + 40)
    if avail_hint > 140:
        scene.text(mx + mw, bf_y + 21, ellipsis(hint, 11.5, "regular", avail_hint), 11.5, "regular", t["dim"], anchor="rm")

    draw_footer(scene, app, w, h)
    draw_toasts(scene, app, w, body_h)
    return scene


def _draw_preview_dgrid(scene, app, target: dict | None, x: float, top: float, w: float, h: float):
    """Discord popout + two explainer side cards, vertically centered in the area."""
    t = app.t
    light = is_light(app)
    user = _username()
    gap = 16
    pop_w = int(min(374, max(292, w * 0.47 if w < 860 else 374)))
    sides_w = w - pop_w - gap
    if sides_w < 200:
        pop_w = max(260, w)
        sides_w = 0
    # --- popout geometry (fixed Discord-dark chrome)
    pad_x = 18
    banner_h = 78
    avatar = 76
    pop_h = banner_h - 34 + avatar + 8 + 24 + 2 + 17 + 13 + 1 + 12 + 82 + 15 + 38 + 17
    # --- side card heights (measured first so the whole group centers together)
    side_x = x + pop_w + gap
    note_default = ("Stock presets leave Details and State empty, so Discord shows just the game name and timer. "
                    "Add either field in Presets to show extra lines.")
    name = str(target.get("name") or "Unnamed") if target else "No preset"
    details = str(target.get("details") or "").strip() if target else ""
    state = str(target.get("state") or "").strip() if target else ""
    is_builtin = bool(target) and str(target.get("kind", "custom")) != "custom"
    if is_builtin:
        note = note_default
    elif target and not details and not state:
        note = ("This preset leaves Details and State empty, so Discord shows just the display name and timer. "
                "Set either field in Presets to show extra lines.")
    else:
        note = ("Discord shows Details and State under the game name in the activity card. "
                "Elapsed updates on its own while the preset is active.")
    side_pad = 18
    inner_side = sides_w - side_pad * 2
    note_h = wrap_count(note, 12, "regular", inner_side) * (12 * 1.55) if sides_w > 0 else 0
    sc1_h = 17 + 14 + 12 + 64 + 17
    sc2_h = 17 + 14 + 12 + (4 * 19 + 3 * 11) + 12 + 12 + note_h + 17
    group_h = pop_h if sides_w < 200 else max(pop_h, sc1_h + 14 + sc2_h)
    group_top = top + max(0.0, (h - group_h) / 2.0)

    # ---------------- Discord popout
    px, py = x, group_top + max(0.0, (group_h - pop_h) / 2.0)
    scene.rect(px, py, pop_w, pop_h, r=15, fill=rgba("#232428"), outline=rgba("#111214"), ow=1.0,
               glow=fade("#000000", 0.55), glow_blur=30)
    # banner
    scene.rect(px, py, pop_w, banner_h + 4, r=15, grad=(rgba("#5865f2"), rgba("#a78bfa")), outline=None)
    scene.rect(px + 1, py + banner_h - 2, pop_w - 2, 6, fill=rgba("#232428"))
    for fx, fy, fr in ((0.16, 0.30, 1.8), (0.42, 0.72, 1.4), (0.62, 0.24, 2.0), (0.80, 0.66, 1.5), (0.90, 0.34, 1.3),
                       (0.30, 0.18, 1.3), (0.53, 0.45, 1.1)):
        scene.rect(px + fx * pop_w - fr, py + fy * banner_h - fr, fr * 2, fr * 2, r=fr, fill=(255, 255, 255, 62))
    scene.rect(px, py, pop_w, pop_h, r=15, outline=rgba("#111214"), ow=1.0)

    pbody = py + banner_h - 34
    ax, ay = px + pad_x, pbody
    scene.rect(ax - 6, ay - 6, avatar + 12, avatar + 12, r=(avatar + 12) / 2.0, fill=rgba("#232428"))
    scene.rect(ax, ay, avatar, avatar, r=avatar / 2.0, grad=(rgba("#4d5363"), rgba("#2b2f3a")))
    scene.icon("user", ax + (avatar - 38) / 2.0, ay + (avatar - 38) / 2.0 + 1, 38, "#aeb4c2", 1.0)
    sdx, sdy = ax + avatar - 13, ay + avatar - 13
    scene.rect(sdx, sdy, 21, 21, r=10.5, fill=rgba("#232428"))
    scene.rect(sdx + 4, sdy + 4, 13, 13, r=6.5, fill=rgba("#9b85ff"), glow=fade("#9b85ff", 0.7), glow_blur=8)

    name_y = ay + avatar + 8
    scene.text(px + pad_x, name_y, ellipsis(user, 18, "bold", pop_w - pad_x * 2), 18, "bold", "#f2f3f5", spacing=-0.1)
    scene.text(px + pad_x, name_y + 26, "Playing a game", 12.5, "regular", "#949ba4")
    div_y = name_y + 26 + 17 + 13
    scene.rect(px + pad_x, div_y, pop_w - pad_x * 2, 1, fill=rgba("#35373c"))
    act_y = div_y + 1 + 12
    art_x = px + pad_x
    if target is not None:
        draw_art(scene, app, target, "", art_x, act_y, 82, kind="big", radius=13)
    else:
        scene.rect(art_x, act_y, 82, 82, r=13, fill=rgba("#2b2f3a"), outline=rgba("#3a3e4a"), ow=1.0)
    tx = art_x + 82 + 14
    tmw = px + pop_w - pad_x - tx
    scene.text(tx, act_y + 4, "PLAYING A GAME", 10.5, "bold", "#c4c9d4", spacing=0.95)
    main_line = (details or name) if target is not None else "No preset selected"
    ty = act_y + 4 + 14 + 3
    scene.text(tx, ty, ellipsis(main_line, 18, "bold", tmw), 18, "bold", "#f2f3f5", spacing=-0.1)
    cy = ty + 25
    if state:
        scene.text(tx, cy, ellipsis(state, 12.5, "regular", tmw), 12.5, "regular", "#b5bac1")
        cy += 19
    cy += 6
    status = app.status or {}
    active_now = target is not None and str(status.get("preset") or "None") == str(target.get("name") or "")
    start = status.get("timer_start")
    clock = "00:00"
    if active_now and start and not status.get("paused"):
        elapsed = max(0, int(app.now - float(start)))
        clock = f"{elapsed // 3600:02d}:{(elapsed % 3600) // 60:02d}:{elapsed % 60:02d}"
    scene.icon("clock", tx, cy, 13, "#b5bac1", 1.8)
    scene.text(tx + 18, cy + 6.5, f"{clock} elapsed", 13, "regular", "#b5bac1", anchor="lm")
    msg_y = act_y + 82 + 15
    scene.rect(px + pad_x, msg_y, pop_w - pad_x * 2, 38, r=8, fill=rgba("#1e1f22"))
    scene.text(px + pad_x + 12, msg_y + 19, ellipsis(f"Message @{user}", 13, "regular", pop_w - pad_x * 2 - 24), 13, "regular",
               "#70757f", anchor="lm")

    if sides_w < 200:
        return

    # ---------------- side card 1: member list
    sy = group_top + max(0.0, (group_h - (sc1_h + 14 + sc2_h)) / 2.0)
    if light:
        scene.rect(side_x, sy, sides_w, sc1_h, r=14, fill=(255, 255, 255, 190), outline=rgba((24, 32, 64), 22), ow=1.0)
    else:
        scene.rect(side_x, sy, sides_w, sc1_h, r=14, fill=(255, 255, 255, 7), outline=rgba(t["line"], 1.0), ow=1.0)
    scene.text(side_x + side_pad, sy + 17, "HOW IT SHOWS IN THE MEMBER LIST", 10.5, "bold", t["dim"], spacing=1.3)
    my = sy + 17 + 14 + 12
    scene.rect(side_x + side_pad, my, sides_w - side_pad * 2, 64, r=11, fill=rgba("#232428"), outline=rgba("#17181c"), ow=1.0)
    mvx, mvy = side_x + side_pad + 14, my + 12
    scene.rect(mvx, mvy, 40, 40, r=20, grad=(rgba("#4d5363"), rgba("#2b2f3a")))
    scene.icon("user", mvx + 9, mvy + 9, 22, "#aeb4c2", 1.0)
    scene.rect(mvx + 27, mvy + 27, 14, 14, r=7, fill=rgba("#232428"))
    scene.rect(mvx + 30, mvy + 30, 8, 8, r=4, fill=rgba("#9b85ff"))
    mnx = mvx + 40 + 12
    scene.text(mnx, mvy + 3, ellipsis(user, 14.5, "semibold", sides_w - side_pad * 2 - 14 - 40 - 12 - 12), 14.5, "semibold", "#f2f3f5")
    if target is not None:
        tiny = art_path(app, preset_art_variant(target), "tiny")
        if tiny:
            scene.image(tiny, mnx, mvy + 26, 16, 16, r=4)
        else:
            scene.monogram(str(target.get("name") or "?"), mnx, mvy + 26, 16, 16, r=4, seed=str(target.get("id", "")))
    scene.text(mnx + 21, mvy + 34, ellipsis(name, 12.5, "regular", sides_w - side_pad * 2 - 14 - 40 - 12 - 12 - 21),
               12.5, "regular", "#949ba4", anchor="lm")

    # ---------------- side card 2: stock fields
    sy2 = sy + sc1_h + 14
    if light:
        scene.rect(side_x, sy2, sides_w, sc2_h, r=14, fill=(255, 255, 255, 190), outline=rgba((24, 32, 64), 22), ow=1.0)
    else:
        scene.rect(side_x, sy2, sides_w, sc2_h, r=14, fill=(255, 255, 255, 7), outline=rgba(t["line"], 1.0), ow=1.0)
    scene.text(side_x + side_pad, sy2 + 17, "STOCK FIELDS — WHAT FRIENDS SEE", 10.5, "bold", t["dim"], spacing=1.3)
    ry = sy2 + 17 + 14 + 12
    label_col = "#cfd5e6" if not light else "#2c3245"
    value_col = "#8a93a8" if not light else "#5b6378"
    strong_col = "#c3b2ff" if not light else "#5236c9"
    rows = [
        ("Display name", [(ellipsis(name, 13, "semibold", max(60, inner_side - 112)), "semibold", strong_col),
                          (" · always shown", "regular", value_col)], "#5c6582"),
        ("Details", [((ellipsis(details, 13, "regular", max(60, inner_side - 112)) + " · shown") if details else "Not set · line hidden", "regular", value_col)], "#5c6582"),
        ("State", [((ellipsis(state, 13, "regular", max(60, inner_side - 112)) + " · shown") if state else "Not set · line hidden", "regular", value_col)], "#5c6582"),
        ("Elapsed", [("Shown automatically" if not active_now else f"{clock} · updates live", "regular", value_col)], "#9b85ff"),
    ]
    for sl, segs, dotc in rows:
        scene.rect(side_x + side_pad, ry + 6.5, 6, 6, r=3, fill=rgba(dotc))
        scene.text(side_x + side_pad + 15, ry, sl, 13, "semibold", label_col)
        scene.rich(side_x + side_pad + 106, ry, inner_side - 106, segs, size=13, line_h=18)
        ry += 19 + 11
    ny = ry + 1
    scene.rect(side_x + side_pad, ny, inner_side, 1, fill=rgba((255, 255, 255), 0.05) if not light else rgba((24, 32, 64), 0.07))
    scene.rich(side_x + side_pad, ny + 12, inner_side, [(note, "regular", t["dim"])], size=12, line_h=12 * 1.55)


def _username() -> str:
    try:
        name = getpass.getuser()
    except Exception:
        name = ""
    name = (name or os.environ.get("USERNAME") or os.environ.get("USER") or "user").strip()
    return name or "user"

# --------------------------------------------------------------------------- shared form pieces

EDITOR_HEAD_H = 68
EDITOR_FOOT_H = 76
INTEGRATION_DEFAULT_ID = "1578202618239393863"
INTEGRATION_DEFAULT_ART = "https://cdn.discordapp.com/app-assets/1578510299869216919/1578513143263527174.png"


def _panel(scene, app, x, y, w, h, r=16, *, tone="dark"):
    """Glass inset panel used by editor sections and settings cards."""
    light = is_light(app)
    if light:
        grad = ((255, 255, 255, 238), (248, 250, 254, 238))
        line = rgba((24, 32, 64), 24)
    elif tone == "settings":
        grad = ((22, 26, 40, 214), (16, 20, 31, 214))
        line = rgba((255, 255, 255), 0.075)
    else:
        grad = ((255, 255, 255, 10), (255, 255, 255, 4))
        line = rgba((255, 255, 255), 0.075)
    scene.rect(x, y, w, h, r=r, grad=grad, outline=line, ow=1.0)


def _section_header(scene, app, x, y, w, title, sub="", *, sub_max=None):
    t = app.t
    title_w = tw(title, 13.5, "semibold", 0.1)
    scene.text(x, y, title, 13.5, "semibold", t["txt"], spacing=0.1)
    if sub:
        avail = (sub_max if sub_max is not None else (w - title_w - 14))
        if avail > 60:
            scene.text(x + title_w + 12, y + 2, ellipsis(sub, 12, "regular", avail), 12, "regular", t["dim"])
    return title_w


def _field_label(scene, app, x, y, label, hint=""):
    light = is_light(app)
    col = "#3b4257" if light else "#b3b7d8"
    lw = scene.text(x, y, label, 11.5, "semibold", col)
    if hint:
        scene.text(x + lw + 5, y, hint, 11.5, "regular", app.t["dim"])


def _input_box(scene, app, x, y, w, h, *, key=None, value="", mono=False, locked=False, chip=None, icon=None,
               placeholder="", radius=12):
    """Rounded input. Editable keys get a real tk.Entry overlay registered in app._entry_rects."""
    t = app.t
    light = is_light(app)
    focused = key is not None and getattr(app, "entry_focus", None) == key
    if locked:
        bg = rgba((255, 255, 255), 0.022) if not light else rgba((24, 32, 64), 0.035)
        border = rgba((255, 255, 255), 0.075) if not light else rgba((24, 32, 64), 0.10)
    else:
        bg = rgba(t["input"]) if not light else (255, 255, 255, 255)
        if focused:
            border = rgba(t["en"], 0.82)
        else:
            border = rgba((255, 255, 255), 0.11) if not light else rgba((24, 32, 64), 0.16)
    scene.rect(x, y, w, h, r=radius, fill=bg, outline=border, ow=1.4 if focused else 1.0,
               glow=fade(t["en"], 0.50) if focused else None, glow_blur=14)
    cy = y + h / 2.0
    ix = x + 13
    if locked and icon:
        scene.icon(icon, ix, cy - 6.5, 13, "#6c7299" if not light else "#7d86a0", 1.7)
        ix += 13 + 9
    right_limit = x + w - 12
    if chip:
        cw = int(round(tw(chip, 10, "bold", 0.8) + 14))
        cx0 = right_limit - cw
        scene.rect(cx0, cy - 10, cw, 20, r=6, fill=rgba(t["en"], 0.12), outline=rgba(t["en"], 0.26), ow=1.0)
        scene.text(cx0 + cw / 2.0, cy, chip, 10, "bold", t["lock_chip"], anchor="mm", spacing=0.8)
        right_limit = cx0 - 8
    if locked or key is None:
        vmax = max(10.0, right_limit - ix)
        shown = value or placeholder
        if not shown:
            return ix
        if value:
            col = "#989ec2" if locked and not light else ("#4d556c" if locked else t["txt"])
        else:
            col = "#555a7d" if not light else "#9aa1b3"
        size = 12.5 if mono else 13
        scene.text(ix, cy, ellipsis(shown, size, "regular", vmax, mono=mono), size, "regular", col, anchor="lm", mono=mono)
    else:
        app._entry_rects[key] = (int(round(x)), int(round(y)), int(round(w)), int(round(h)), bool(mono))
    return ix


def _seg(scene, app, items, x, y, h=36):
    """Segmented control. items: (hid, icon, label, active, tooltip). Returns total width."""
    light = is_light(app)
    pad = 3
    widths = [int(round(30 + (19 if icon else 0) + tw(label, 12, "bold"))) for _hid, icon, label, _a, _t in items]
    total = pad * 2 + sum(widths) + 3 * (len(items) - 1)
    bg = rgba((5, 6, 14), 0.55) if not light else rgba((24, 32, 64), 0.05)
    border = rgba((255, 255, 255), 0.11) if not light else rgba((24, 32, 64), 0.14)
    scene.rect(x, y, total, h, r=12, fill=bg, outline=border, ow=1.0)
    cx = x + pad
    for (hid, icon, label, active, tooltip), cw in zip(items, widths):
        hovered = app.hover == hid
        if active:
            scene.rect(cx, y + pad, cw, h - pad * 2, r=9,
                       grad=(rgba("#8c6ffb") if not light else rgba("#7c5cff"), rgba("#6a4cf0") if not light else rgba("#5a3ce0")),
                       outline=rgba((255, 255, 255), 0.25), ow=1.0, glow=fade("#7c5cff", 0.55), glow_blur=10)
        elif hovered:
            scene.rect(cx, y + pad, cw, h - pad * 2, r=9, fill=rgba((255, 255, 255), 0.05) if not light else rgba((24, 32, 64), 0.05))
        col = "#ffffff" if active else ("#8a8fb2" if not light else "#5b6378")
        content_w = (19 if icon else 0) + tw(label, 12, "bold")
        sx = cx + (cw - content_w) / 2.0
        cy = y + h / 2.0
        if icon:
            scene.icon(icon, sx, cy - 6.5, 13, col, 1.8)
            sx += 19
        scene.text(sx, cy, label, 12, "bold", col, anchor="lm")
        scene.hotspot(hid, cx, y + pad, cw, h - pad * 2, radius=9, tooltip=tooltip, focus=True)
        focus_ring(scene, app, hid, cx, y + pad, cw, h - pad * 2, 9)
        cx += cw + 3
    return total


def _seg_width(items):
    return 3 * 2 + sum(int(round(30 + (19 if icon else 0) + tw(label, 12, "bold"))) for _h, icon, label, _a, _t in items) + 3 * (len(items) - 1)


# --------------------------------------------------------------------------- presets

def _draw_preset_card(scene, app, preset, i, x, y, w, h, selected):
    t = app.t
    light = is_light(app)
    pid = str(preset.get("id") or f"idx{i}")
    enabled = bool(preset.get("enabled"))
    name = str(preset.get("name") or "").strip() or "Unnamed"
    trigger_key = app.trigger_key(preset)
    hid = f"preset-card:{pid}"
    del_hid = f"preset-delete:{pid}"
    hovered = app.hover in (hid, del_hid)
    if selected:
        scene.rect(x, y, w, h, r=14,
                   grad=((167, 139, 250, 58), (103, 232, 249, 14)) if not light else ((124, 92, 255, 28), (124, 92, 255, 8)),
                   outline=rgba("#a78bfa" if not light else "#7c5cff", 0.55), ow=1.0,
                   glow=fade("#7c5cff", 0.30), glow_blur=18)
    else:
        bg = rgba((24, 29, 44), 0.85 if hovered else 0.55) if not light else rgba((24, 32, 64), 0.07 if hovered else 0.04)
        line = rgba((255, 255, 255), 0.05) if not light else rgba((24, 32, 64), 0.07)
        scene.rect(x, y, w, h, r=14, fill=bg, outline=line, ow=1.0)
    art = 36
    art_x = x + 12
    art_y = y + (h - art) / 2.0
    if enabled:
        draw_art(scene, app, preset, "", art_x, art_y, art, kind="card")
    else:
        draw_art(scene, app, preset, "", art_x, art_y, art, kind="card", gray=True, dim=0.55)
    del_x, del_y, del_s = x + w - 10 - 24, y + (h - 24) / 2.0, 24
    pill_text = "Enabled" if enabled else "Disabled"
    pill_right = del_x - 8
    pill_w = int(round(16 + 10 + tw(pill_text, 10.5, "bold", 0.15)))
    pill_x = pill_right - pill_w
    pill(scene, app, pill_x, y + h / 2.0 - 11, pill_text, kind="enabled" if enabled else "disabled", h=22, size=10.5)
    name_x = art_x + art + 12
    name_w = max(30.0, pill_x - 8 - name_x)
    name_truncated = tw(name, 13.5, "semibold") > name_w
    name_col = (t["txt"] if not light else "#1b2030") if enabled else (
        ("#c6cbe2" if selected else "#6b7390") if not light else ("#4d556c" if selected else "#8b92a6"))
    ny = y + h / 2.0 - 18.5
    scene.text(name_x, ny, name, 13.5, "semibold", name_col, max_w=name_w)
    src_col = (t["mut"] if not light else "#5b6378") if enabled else (
        ("#9aa0bf" if selected else "#565e77") if not light else ("#5b6378" if selected else "#9aa1b3"))
    scene.icon(trigger_icon(trigger_key), name_x, ny + 23.5, 12, src_col, 1.8)
    scene.text(name_x + 17, ny + 23, TRIGGER_LABELS[trigger_key], 11.5, "regular", src_col)
    scene.hotspot(hid, x, y, w, h, radius=14, tooltip=name if name_truncated else None, focus=True, data={"id": pid})
    focus_ring(scene, app, hid, x, y, w, h, 14)
    # delete button: added last so it wins the hit test over the card click
    del_hover = app.hover == del_hid
    if del_hover:
        dbg, dline = rgba((240, 103, 103), 0.20), rgba((240, 103, 103), 0.48)
        dcol = "#b03232" if light else "#ff9d9d"
    else:
        dbg = rgba((255, 255, 255), 0.045) if not light else rgba((24, 32, 64), 0.05)
        dline = rgba((255, 255, 255), 0.075) if not light else rgba((24, 32, 64), 0.08)
        dcol = ("#545c78" if selected else "#8b92a6") if light else ("#8a90b2" if selected else "#6b7390")
    scene.rect(del_x, del_y, del_s, del_s, r=7, fill=dbg, outline=dline, ow=1.0)
    scene.icon("close", del_x + 6.5, del_y + 6.5, 11, dcol, 1.8)
    scene.hotspot(del_hid, del_x, del_y, del_s, del_s, radius=7, tooltip="Delete preset", focus=True, data={"id": pid})
    focus_ring(scene, app, del_hid, del_x, del_y, del_s, del_s, 7)


def build_presets(app, w: int, h: int) -> Scene:
    t = app.t
    light = is_light(app)
    scene = Scene(w, h, app.theme, "presets")
    app._entry_clip = None
    body_h = h - FOOTER_H
    rail(scene, app, "presets", body_h)
    sel = app.selected_preset()
    sel_id = str(sel.get("id")) if sel is not None else None

    # ---------------- sidebar (same chrome as Overview / Settings)
    side_x, side_w = RAIL_W, 388
    if light:
        scene.rect(side_x, 0, side_w, body_h, grad=((255, 255, 255, 176), (246, 248, 253, 150)))
        scene.rect(side_x + side_w - 1, 0, 1, body_h, fill=rgba((24, 32, 64), 26))
    else:
        scene.rect(side_x, 0, side_w, body_h, grad=((13, 16, 24, 140), (13, 16, 24, 76)))
        scene.rect(side_x + side_w - 1, 0, 1, body_h, fill=rgba(t["line"], 1.0))
    px = side_x + 20
    pw = side_w - 38
    scene.text(px, 24, "LIBRARY", 10.5, "bold", "#8b6cf6" if not light else "#6d4df2", spacing=1.9)
    scene.text(px, 42, "Presets", 23, "semibold", t["txt"], spacing=-0.3)
    sub = "Pick a preset to edit it here. Changes stay a draft until you hit Save."
    sub_h = scene.rich(px, 76, pw, [(sub, "regular", t["mut"])], size=12, line_h=18.6)
    cards_top = 76 + sub_h + 16

    add_h = 38
    add_y = body_h - 20 - add_h
    tip_body = ("Right-click a preset or click \u00d7 to delete it. Priority runs Fortnite, then Roblox with Lyre, "
                "then custom presets in list order.")
    tip_h = 12 + wrap_count("Tip \u2014 " + tip_body, 11.5, "regular", pw - 24) * 17.8 + 12
    tip_y = add_y - 10 - tip_h
    cards_bottom = tip_y - 12
    avail = max(40, cards_bottom - cards_top)
    n = len(app.presets)
    ch, cg = 62, 8
    content_h = max(0, n * (ch + cg) - cg)
    max_off = max(0.0, content_h - avail)
    off = max(0.0, min(float(app.scroll.get("preset_list", 0.0)), max_off))
    app.scroll["preset_list"] = off
    if max_off > 0.5:
        app.scroll_areas.append({"id": "preset_list", "x": px, "y": cards_top, "w": pw, "h": avail,
                                 "content": content_h, "viewport": avail})
    with scene.clip(px - 2, cards_top, pw + 4, avail):
        for i, preset in enumerate(app.presets):
            cy0 = cards_top + i * (ch + cg) - off
            if cy0 + ch <= cards_top - 1 or cy0 >= cards_bottom + 1:
                continue
            _draw_preset_card(scene, app, preset, i, px, cy0, pw, ch, str(preset.get("id")) == sel_id)
    if n == 0:
        scene.text(px + pw / 2.0, cards_top + 40, "No presets yet.", 12.5, "regular", t["mut"], anchor="mm")

    scene.rect(px, tip_y, pw, tip_h, r=12, fill=rgba((255, 255, 255), 0.03) if not light else rgba((24, 32, 64), 0.035),
               outline=rgba((255, 255, 255), 0.07) if not light else rgba((24, 32, 64), 0.09), ow=1.0)
    scene.rich(px + 12, tip_y + 12, pw - 24,
               [("Tip", "bold", "#d9d2ff" if not light else "#5236c9"),
                (" \u2014 " + tip_body, "regular", t["mut"])],
               size=11.5, line_h=17.8)
    button(scene, app, "add-preset", px, add_y, pw, add_h, "Add Preset", icon="plus",
           style="violet_glass", r=11, size=12.5, icon_size=14)

    # ---------------- main column (same layout rhythm as Settings)
    mx = side_x + side_w + 30
    mw = w - mx - 30
    if mw < 260:
        draw_footer(scene, app, w, h)
        draw_toasts(scene, app, w, body_h)
        return scene
    foot_h = 70
    foot_y = body_h - foot_h
    if sel is None:
        scene.text(mx, 26, "Presets", 22, "semibold", t["txt"], spacing=-0.25)
        p_y = 74
        p_h = max(120, foot_y - 8 - p_y)
        _panel(scene, app, mx, p_y, mw, p_h, r=16, tone="settings")
        scene.text(mx + mw / 2.0, p_y + p_h / 2.0 - 11, "No preset selected", 14, "semibold", t["txt"], anchor="mm")
        scene.text(mx + mw / 2.0, p_y + p_h / 2.0 + 13, "Pick one from the library or add a new preset to start.",
                   12.5, "regular", t["mut"], anchor="mm")
        draw_footer(scene, app, w, h)
        draw_toasts(scene, app, w, body_h)
        return scene

    draft = app.draft
    kind = str(sel.get("kind", "custom"))
    is_builtin = kind != "custom"
    integration = str(draft.get("integration") or ("default" if is_builtin else "custom")).strip().lower()
    if not is_builtin:
        integration = "custom"
    elif integration not in ("default", "custom"):
        integration = "default"

    # ---------------- header
    scene.text(mx, 26, "Edit Preset", 22, "semibold", t["txt"], spacing=-0.25)
    title_w = tw("Edit Preset", 22, "semibold", -0.25)
    cy = 26 + 15
    bx, bw = badge(scene, app, mx + title_w + 12, cy, "BUILT-IN" if is_builtin else "CUSTOM", tone="tint",
                   h=24, size=10.0, spacing=1.4, px=9, r=8)
    enable_w = tw("Enabled", 13, "semibold")
    label_right = mx + mw
    label_x = label_right - enable_w
    sw_x = label_x - 12 - 44
    ex_sub = bx + bw + 14
    sub_avail = sw_x - 12 - ex_sub
    if sub_avail > 90:
        scene.text(ex_sub, cy + 1, ellipsis("Customize how this activity appears on Discord.", 12, "regular", sub_avail),
                   12, "regular", t["mut"], anchor="lm")
    enable = bool(draft.get("enabled"))
    switch(scene, app, sw_x, cy - 12.5, enable, w=44, h=25, knob=19)
    scene.text(label_x, cy, "Enabled", 13, "semibold", "#d7d9f2" if not light else "#2c3245", anchor="lm")
    hid = "toggle-enabled"
    scene.hotspot(hid, sw_x - 4, cy - 16, label_right - sw_x + 8, 32, radius=10,
                  tooltip="Enable or disable this preset", focus=True)
    focus_ring(scene, app, hid, sw_x - 4, cy - 12.5, 44, 25, 13)

    # ---------------- scrollable editor body
    body_top = 68
    ctop = body_top + 6
    cbottom = foot_y - 8
    viewport = max(40, cbottom - ctop)
    off = max(0.0, float(app.scroll.get("editor", 0.0)))
    sx, sw = mx, mw
    clip_box = (mx - 8, body_top, mw + 16, max(10, foot_y - body_top))
    app._entry_clip = clip_box
    with scene.clip(*clip_box):
        content_h = _presets_editor_content(scene, app, sel, draft, sx, sw, ctop - off, kind, is_builtin, integration)
    app._entry_clip = None
    max_off = max(0.0, content_h - viewport)
    app.scroll["editor"] = min(off, max_off)
    app.scroll_areas.append({"id": "editor", "x": mx - 8, "y": body_top, "w": mw + 16, "h": viewport + 6,
                             "content": content_h, "viewport": viewport, "max_off": max_off})

    # ---------------- footer
    scene.rect(mx, foot_y, mw, 1, fill=rgba((255, 255, 255), 0.07) if not light else rgba((24, 32, 64), 0.08))
    bfy = foot_y + 14
    save_label = "Save"
    save_w = int(round(40 + 32 + tw(save_label, 13, "semibold")))
    button(scene, app, "save-preset", mx, bfy, save_w, 44, save_label, icon="save", style="primary", r=12,
           size=13, icon_size=15)
    test_label = "Test Detection"
    test_w = int(round(40 + 32 + tw(test_label, 13, "semibold")))
    button(scene, app, "test-detection", mx + save_w + 10, bfy, test_w, 44, test_label, icon="activity", style="ghost",
           r=12, size=13, icon_size=15)
    hint = "Draft is not saved until you click Save."
    hint_avail = mw - save_w - test_w - 40
    if hint_avail > 120:
        scene.text(mx + mw, bfy + 22, ellipsis(hint, 11.5, "regular", hint_avail), 11.5, "regular", t["dim"], anchor="rm")

    draw_footer(scene, app, w, h)
    draw_toasts(scene, app, w, body_h)
    return scene


def _presets_editor_content(scene, app, sel, draft, sx, sw, top_y, kind, is_builtin, integration) -> float:
    """Editor scroll body. Registers input rects; returns the content height."""
    t = app.t
    light = is_light(app)
    y = top_y
    gap = 14
    pad_x = 20
    ix = sx + pad_x
    iw = sw - pad_x * 2
    label_col_h = 20
    col_gap = 14

    # ---------- Basic Information
    basic_fields = (("name", "Display name", "", "Fortnite", False),
                    ("details", "Details", "(optional)", "What are you doing?", False),
                    ("state", "State", "(optional)", "Where are you?", False))
    if iw >= 430:
        basic_h = 16 + label_col_h + 14 + 22 + 44 + 18
    else:
        basic_h = 16 + label_col_h + 14 + 3 * 66 + 2 * 12 + 18
    _panel(scene, app, sx, y, sw, basic_h, tone="settings")
    by = y + 16
    _section_header(scene, app, ix, by, iw, "Basic Information", "Name, details, and state shown on your profile.")
    fy = by + label_col_h + 14
    if iw >= 430:
        usable = iw - col_gap * 2
        widths = [usable * 1.05 / 3.3, usable * 1.25 / 3.3, usable * 1.0 / 3.3]
        fx = ix
        for (key, label, hint, ph, mono), fw in zip(basic_fields, widths):
            _field_label(scene, app, fx, fy, label, hint)
            _input_box(scene, app, fx, fy + 22, fw, 44, key=key, value=str(draft.get(key) or ""), placeholder=ph, mono=mono)
            fx += fw + col_gap
    else:
        fy_cur = fy
        for key, label, hint, ph, mono in basic_fields:
            _field_label(scene, app, ix, fy_cur, label, hint)
            _input_box(scene, app, ix, fy_cur + 22, iw, 44, key=key, value=str(draft.get(key) or ""), placeholder=ph, mono=mono)
            fy_cur += 22 + 44 + 12
    y += basic_h + gap

    # ---------- Discord Integration
    # Built-in presets can use the official app or their own; custom presets always use their own app.
    if not is_builtin:
        integration = "custom"
    elif integration not in ("default", "custom"):
        integration = "default"
    has_choice = is_builtin
    seg_items = [("integration:default", "shield", "Default", integration == "default", "Use the built-in app and official artwork"),
                 ("integration:custom", "pencil", "Custom", integration == "custom", "Use your own Discord application")]
    seg_w = _seg_width(seg_items) if has_choice else 0
    title_w = tw("Discord Integration", 13.5, "semibold", 0.1)
    sub_text = ("Application ID identifies your Discord application. It is not a bot token." if has_choice
                else "Your own Discord application. The Application ID is not a bot token.")
    sub_max = (iw - title_w - 12 - seg_w - 14) if has_choice else None
    row_top = y + 16 + label_col_h + 14
    howto_w = 70
    locked = has_choice and integration == "default"
    if locked:
        app_id_val, art_val = app.official_integration(sel)
    else:
        app_id_val, art_val = str(draft.get("application_id") or ""), str(draft.get("large_image") or "")
    if iw >= 470:
        usable = iw - howto_w - 14 * 2
        appid_w = usable / 2.4
        art_w = usable - appid_w
    else:
        appid_w = (iw - 14) / 2.0
        art_w = appid_w
    note_segs = _integration_note(integration, light)
    note_plain = "".join(s for s, _w, _c in note_segs)
    note_w = iw - 22
    note_h = wrap_count(note_plain, 11.5, "semibold", note_w) * 17.8
    integ_h = 16 + label_col_h + 14 + 22 + 44 + 13 + note_h + 18
    _panel(scene, app, sx, y, sw, integ_h, tone="settings")
    _section_header(scene, app, ix, y + 16, iw, "Discord Integration", sub_text, sub_max=sub_max)
    if has_choice:
        _seg(scene, app, seg_items, ix + iw - seg_w, y + 10, h=36)
    else:
        badge(scene, app, ix + iw - int(round(tw("CUSTOM APP", 10.0, "bold", 1.4) + 18)), y + 28, "CUSTOM APP",
              tone="tint", h=24, size=10.0, spacing=1.4, px=9, r=8)
    _field_label(scene, app, ix, row_top, "Application ID")
    if locked:
        _input_box(scene, app, ix, row_top + 22, appid_w, 44, value=app_id_val, mono=True, locked=True,
                   chip="BUILT-IN" if iw >= 360 else None, icon="lock")
    else:
        _input_box(scene, app, ix, row_top + 22, appid_w, 44, key="application_id", value=app_id_val, mono=True)
    ax = ix + appid_w + 14
    _field_label(scene, app, ax, row_top, "Artwork key or image URL")
    if locked:
        _input_box(scene, app, ax, row_top + 22, art_w, 44, value=art_val, mono=True, locked=True, icon="lock")
    else:
        _input_box(scene, app, ax, row_top + 22, art_w, 44, key="art", value=art_val, mono=True)
    if iw >= 470:
        button(scene, app, "open-howto", ix + iw - howto_w, row_top + 22, howto_w, 44, "How to", style="ghost", r=12,
               size=12.5, glow=False)
    ny = row_top + 22 + 44 + 13
    icon_col = ("#8f88c9" if not light else "#6d4df2") if locked else (t["cyan"] if not light else "#0e8fa8")
    scene.icon("lock" if locked else "info", ix, ny + 2, 13, icon_col, 1.7)
    scene.rich(ix + 21, ny, note_w, note_segs, size=11.5, line_h=17.8)
    y += integ_h + gap

    # ---------- Detection Information
    if is_builtin:
        help_text = BUILTIN_HELP.get(kind, "Built-in detection is handled by the app.")
        info_w = iw - 30
        info_lines = wrap_count("Built-in: " + help_text, 12.5, "semibold", info_w)
        box_h = 24 + info_lines * 20 + 2
        det_h = 16 + label_col_h + 14 + box_h + 18
        _panel(scene, app, sx, y, sw, det_h, tone="settings")
        _section_header(scene, app, ix, y + 16, iw, "Detection Information", "Built-in triggers are fixed.")
        iy = y + 16 + label_col_h + 14
        if light:
            grad = ((224, 242, 254, 170), (243, 240, 255, 170))
            line = rgba(t["cyan"], 0.28)
            body_col, bold_col = "#3d4560", "#1c2238"
        else:
            grad = ((103, 232, 249, 16), (167, 139, 250, 13))
            line = rgba(t["cyan"], 0.20)
            body_col, bold_col = "#9fa4c9", "#d4d8f7"
        scene.rect(ix, iy, iw, box_h, r=14, grad=grad, outline=line, ow=1.0)
        scene.rich(ix + 15, iy + 12, info_w, [("Built-in: ", "bold", bold_col), (help_text, "regular", body_col)],
                   size=12.5, line_h=20)
        y += det_h + gap
    else:
        source = str(draft.get("source_type") or "desktop").lower()
        if source not in ("desktop", "website", "either"):
            source = "desktop"
        show_exe = source in ("desktop", "either")
        show_url = source in ("website", "either")
        src_items = [("source:desktop", "monitor", "Desktop app", source == "desktop", "Match a running desktop executable"),
                     ("source:website", "cloud", "Website", source == "website", "Match an open browser tab on a website"),
                     ("source:either", "activity", "Either", source == "either", "Match either the desktop app or the website")]
        src_w = _seg_width(src_items)
        title_w = tw("Detection Information", 13.5, "semibold", 0.1)
        sub_max = iw - title_w - 12 - src_w - 14
        fields_top = y + 16 + label_col_h + 14
        side_by_side = show_exe and show_url and iw >= 520
        fg = 14
        if side_by_side:
            fw = (iw - fg) / 2.0
            exe_w, url_w = fw, fw
            rows_h = 22 + 44
        elif show_exe and show_url:
            exe_w = url_w = iw
            rows_h = (22 + 44) * 2 + 12
        elif show_exe:
            exe_w, url_w = iw, 0
            rows_h = 22 + 44
        else:
            exe_w, url_w = 0, iw
            rows_h = 22 + 44
        exp_y = fields_top + rows_h + 16
        help_lines = wrap_count(DETECTION_HELP, 11.5, "regular", iw) if app._detection_help_open else 0
        help_h = (help_lines * 17.6 + 10) if app._detection_help_open else 0
        det_h = 16 + label_col_h + 14 + rows_h + 16 + 18 + help_h + 16
        _panel(scene, app, sx, y, sw, det_h, tone="settings")
        _section_header(scene, app, ix, y + 16, iw, "Detection Information", "Pick how this preset is matched.", sub_max=sub_max)
        _seg(scene, app, src_items, ix + iw - src_w, y + 10, h=36)
        fy2 = fields_top
        if show_exe:
            brow_w = 78 if exe_w > 240 else 0
            inp_w = (exe_w - brow_w - 8) if brow_w else exe_w
            _field_label(scene, app, ix, fy2, "Application executable")
            _input_box(scene, app, ix, fy2 + 22, inp_w, 44, key="exe", value=str(draft.get("app_path") or ""),
                       placeholder="e.g. Minecraft.exe")
            if brow_w:
                button(scene, app, "browse-exe", ix + inp_w + 8, fy2 + 22, brow_w, 44, "Browse", style="ghost", r=12,
                       size=12.5, glow=False)
        if show_url:
            ux = ix + exe_w + fg if side_by_side else ix
            uy = fy2 if side_by_side else fy2 + ((22 + 44 + 12) if show_exe else 0)
            _field_label(scene, app, ux, uy, "Website URL")
            _input_box(scene, app, ux, uy + 22, url_w, 44, key="url", value=str(draft.get("website_url") or ""),
                       placeholder="https://example.com/game")
        hid = "toggle-detection-help"
        label = "How detection works"
        scene.icon("chevron-up" if app._detection_help_open else "chevron-down", ix, exp_y + 4, 12, t["mut"], 1.9)
        scene.text(ix + 18, exp_y, label, 12, "semibold", "#b3b7d8" if not light else "#3b4257")
        hw = tw(label, 12, "semibold") + 30
        scene.hotspot(hid, ix - 4, exp_y - 5, hw, 24, radius=7, tooltip="Show or hide how detection works", focus=True)
        focus_ring(scene, app, hid, ix - 2, exp_y - 3, hw - 4, 20, 6)
        if app._detection_help_open:
            scene.rich(ix, exp_y + 24, iw, [(DETECTION_HELP, "regular", t["mut"])], size=11.5, line_h=17.6)
        y += det_h + gap

    if getattr(app, "editor_error", ""):
        err = str(app.editor_error)
        err_w = iw - 46
        err_lines = sum(wrap_count(line, 12, "regular", err_w) for line in err.split("\n"))
        eh = 24 + err_lines * 18 + 4
        if light:
            scene.rect(sx, y, sw, eh, r=14, fill=(255, 238, 238, 235), outline=rgba(t["red"], 0.42), ow=1.0)
            icol, tcol = "#c53a3a", "#7a2222"
        else:
            scene.rect(sx, y, sw, eh, r=14, fill=(54, 26, 32, 170), outline=rgba(t["red"], 0.42), ow=1.0,
                       glow=fade(t["red"], 0.18), glow_blur=18)
            icol, tcol = "#ff9d9d", "#ffc9c9"
        scene.icon("warning", ix, y + 14, 15, icol, 1.8)
        scene.rich(ix + 23, y + 12, err_w, [(err, "regular", tcol)], size=12, line_h=18)
        y += eh + gap

    return (y - gap) - top_y + 20


def _integration_note(integration: str, light: bool = False):
    if light:
        strong, soft = "#4a30c4", "#4d556c"
    else:
        strong, soft = "#d5c9ff", "#a7acce"
    if integration == "default":
        return [("Default uses the built-in Custom Discord RPCs app", "bold", strong),
                (" with its own Application ID and official game artwork. Switch to ", "regular", soft),
                ("Custom", "bold", strong),
                (" to unlock both fields and use your own Discord application instead.", "regular", soft)]
    return [("Custom uses your own Discord application.", "bold", strong),
            (" The Application ID is a public number from the Developer Portal, never a bot token. Artwork takes an uploaded "
             "asset key such as my_cover or a direct https image URL.", "regular", soft)]


# --------------------------------------------------------------------------- settings

SETTINGS_CATEGORIES = (
    ("general", "General", "Startup, tray, and behavior", "sliders", "STARTUP & TRAY", "Applies to your Windows account"),
    ("discord", "Discord", "Connection and reconnects", "activity", "DISCORD CONNECTION", "How the worker joins Discord"),
    ("appearance", "Appearance", "Theme and contrast", "palette", "APPEARANCE", "Stored locally in settings.json"),
    ("advanced", "Advanced", "Config file and helper", "flask", "ADVANCED", "Local data folder and browser helper"),
    ("updates", "Updates", "Version and installer", "info", "UPDATES", "Stays in your control"),
)

SETTINGS_SECTIONS = {
    "startup": {
        "title": "Startup & Tray",
        "sub": "How the app starts with Windows and behaves when you close it.",
        "rows": (
            ("start_with_windows", "Launch on Windows sign-in", "Starts quietly in the tray so presets are detected from boot."),
            ("start_minimized", "Start minimized to tray", "Open the window only when you click the tray icon."),
            ("close_to_tray", "Close button minimizes to tray", "Use Quit in the footer to actually exit the app."),
            ("notify_on_activate", "Notify when a preset activates", "Shows a tray notification with the matched preset name."),
        ),
    },
    "discord": {
        "title": "Discord Connection",
        "sub": "Keep sharing working without you having to think about it.",
        "rows": (
            ("auto_reconnect", "Reconnect automatically if Discord restarts", "Re-opens the connection and restores the active preset on its own."),
            ("launch_discord", "Open Discord when it isn't running", "Launches the Discord desktop app in the background if it's closed."),
        ),
    },
    "appearance": {
        "title": "Appearance",
        "sub": "Keep the app out of the way or make matches easy to spot.",
        "rows": (),
        "theme": ("theme", "Theme", "System follows your Windows dark-mode setting."),
    },
}
CATEGORY_SECTIONS = {
    "general": ("startup", "discord", "appearance"),
    "discord": ("discord",),
    "appearance": ("appearance",),
    "advanced": ("storage", "helper"),
    "updates": ("updates",),
}
THEME_OPTIONS = (("dark", "Dark", "half"), ("light", "Light", "spark"), ("system", "System", "monitor"))


def build_settings(app, w: int, h: int) -> Scene:
    t = app.t
    light = is_light(app)
    scene = Scene(w, h, app.theme, "settings")
    app._entry_clip = None
    body_h = h - FOOTER_H
    rail(scene, app, "settings", body_h)
    cat = app.settings_category if app.settings_category in CATEGORY_SECTIONS else "general"

    # ---------------- sidebar
    side_x, side_w = RAIL_W, 352
    if light:
        scene.rect(side_x, 0, side_w, body_h, grad=((255, 255, 255, 176), (246, 248, 253, 150)))
        scene.rect(side_x + side_w - 1, 0, 1, body_h, fill=rgba((24, 32, 64), 26))
    else:
        scene.rect(side_x, 0, side_w, body_h, grad=((13, 16, 24, 140), (13, 16, 24, 76)))
        scene.rect(side_x + side_w - 1, 0, 1, body_h, fill=rgba(t["line"], 1.0))
    px = side_x + 20
    pw = side_w - 38
    scene.text(px, 24, "CONFIGURATION", 10.5, "bold", "#8b6cf6" if not light else "#6d4df2", spacing=1.9)
    scene.text(px, 42, "Settings", 23, "semibold", t["txt"], spacing=-0.3)
    sub_h = scene.rich(px, 76, pw, [("App-wide behavior. Edits stay as a draft until you hit Save.", "regular", t["mut"])],
                       size=12, line_h=18.6)
    cy = 76 + sub_h + 18
    for key, name, desc, icon, _badge, _right in SETTINGS_CATEGORIES:
        hid = f"cat:{key}"
        on = key == cat
        hovered = app.hover == hid
        ch = 58
        cx0 = px
        if on:
            scene.rect(cx0, cy, pw, ch, r=14, grad=((167, 139, 250, 58), (103, 232, 249, 14)) if not light else ((124, 92, 255, 28), (124, 92, 255, 8)),
                       outline=rgba("#a78bfa" if not light else "#7c5cff", 0.55), ow=1.0, glow=fade("#7c5cff", 0.30), glow_blur=18)
        else:
            bg = rgba((24, 29, 44), 0.85) if hovered else rgba((20, 24, 36), 0.55)
            if light:
                bg = rgba((24, 32, 64), 0.07 if hovered else 0.04)
            scene.rect(cx0, cy, pw, ch, r=14, fill=bg, outline=rgba((255, 255, 255), 0.05) if not light else rgba((24, 32, 64), 0.07), ow=1.0)
        it = 34
        itx, ity = cx0 + 12, cy + (ch - it) / 2.0
        scene.rect(itx, ity, it, it, r=10, fill=rgba(t["en"], 0.18) if on else (rgba((255, 255, 255), 0.05) if not light else rgba((24, 32, 64), 0.06)),
                   outline=rgba(t["en"], 0.30) if on else (rgba((255, 255, 255), 0.06) if not light else rgba((24, 32, 64), 0.08)), ow=1.0)
        scene.icon(icon, itx + 8.5, ity + 8.5, 17, (t["en2"] if not light else "#5236c9") if on else t["mut"], 1.7)
        tx = itx + it + 12
        scene.text(tx, cy + 12, name, 13, "semibold", t["txt"] if on else (t["soft"] if light else "#cfd4e6"))
        scene.text(tx, cy + 31, ellipsis(desc, 11, "regular", pw - (tx - cx0) - 30), 11, "regular", t["mut"])
        scene.icon("chevron-down" if on else "chevron-right", cx0 + pw - 25, cy + ch / 2.0 - 6, 12,
                   (t["en2"] if not light else "#5236c9") if on else t["dim"], 1.9)
        scene.hotspot(hid, cx0, cy, pw, ch, radius=14, focus=True)
        focus_ring(scene, app, hid, cx0, cy, pw, ch, 14)
        cy += ch + 8

    # bottom: config box + reset + uninstall
    un_y = body_h - 20 - 38
    reset_y = un_y - 8 - 38
    cfg_path = str(app.data_dir / "settings.json")
    cfg_h = 50
    cfg_y = reset_y - 12 - cfg_h
    scene.rect(px, cfg_y, pw, cfg_h, r=12, fill=rgba((255, 255, 255), 0.03) if not light else rgba((24, 32, 64), 0.035),
               outline=rgba((255, 255, 255), 0.07) if not light else rgba((24, 32, 64), 0.09), ow=1.0)
    scene.text(px + 12, cfg_y + 8, "Config file", 11.5, "semibold", "#d9d2ff" if not light else "#3b4257")
    scene.text(px + 12, cfg_y + 27, ellipsis(cfg_path, 10.5, "regular", pw - 24, mono=True), 10.5, "regular", t["mut"], mono=True)
    button(scene, app, "reset-settings", px, reset_y, pw, 38, "Reset all settings", icon="reset", style="ghost", r=11,
           size=12.5, icon_size=14, glow=False)
    button(scene, app, "open-uninstall", px, un_y, pw, 38, "Uninstall app", icon="trash", style="danger_soft", r=11,
           size=12.5, icon_size=14, glow=False)

    # ---------------- main column
    mx = side_x + side_w + 30
    mw = w - mx - 30
    if mw < 260:
        draw_footer(scene, app, w, h)
        draw_toasts(scene, app, w, body_h)
        return scene
    meta = next(c for c in SETTINGS_CATEGORIES if c[0] == cat)
    _key, cat_name, _desc, _icon, badge_txt, right_txt = meta
    dirty = app.settings_dirty()
    scene.text(mx, 26, cat_name, 22, "semibold", t["txt"], spacing=-0.25)
    cw_title = tw(cat_name, 22, "semibold", -0.25)
    b_x, b_w = badge(scene, app, mx + cw_title + 12, 26 + 15, badge_txt, tone="tint", h=24, size=10.0, spacing=1.4, px=9, r=8)
    if dirty:
        badge(scene, app, b_x + b_w + 8, 26 + 15, "UNSAVED", tone="amber", h=24, size=10.0, spacing=1.4, px=9, r=8)
    scene.text(mx + mw, 26 + 15, ellipsis(right_txt, 12, "regular", max(60, mw - cw_title - 260)), 12, "regular",
               t["dim"], anchor="rm")

    foot_h = 70
    foot_y = body_h - foot_h
    body_top = 26 + 30 + 12
    ctop = body_top + 6
    cbottom = foot_y - 8
    viewport = max(60, cbottom - ctop)
    off = max(0.0, float(app.scroll.get("settings", 0.0)))
    s_pad = 20
    y = ctop - off
    with scene.clip(mx - 8, body_top, mw + 16, viewport + 12):
        for sec_key in CATEGORY_SECTIONS[cat]:
            y = _settings_section(scene, app, sec_key, mx, y, mw, s_pad)
            y += 14
    content_h = (y - 14) - ctop + 12
    max_off = max(0.0, content_h - viewport)
    app.scroll["settings"] = min(off, max_off)
    app.scroll_areas.append({"id": "settings", "x": mx - 8, "y": body_top, "w": mw + 16, "h": viewport + 12,
                             "content": content_h, "viewport": viewport + 12, "max_off": max_off})

    # main footer
    scene.rect(mx, foot_y, mw, 1, fill=rgba((255, 255, 255), 0.07) if not light else rgba((24, 32, 64), 0.08))
    bfy = foot_y + 14
    save_label = "Save Settings"
    save_w = int(round(40 + 32 + tw(save_label, 13, "semibold")))
    button(scene, app, "save-settings", mx, bfy, save_w, 44, save_label, icon="save", style="primary", r=12,
           size=13, icon_size=15)
    discard_w = int(round(40 + tw("Discard", 13, "semibold")))
    button(scene, app, "discard-settings", mx + save_w + 10, bfy, discard_w, 44, "Discard", style="ghost", r=12,
           size=13, enabled=dirty, glow=False)
    hint = "Changes apply the moment you save \u2014 stored locally in settings.json."
    h_avail = mw - save_w - discard_w - 32
    if h_avail > 140:
        scene.text(mx + mw, bfy + 22, ellipsis(hint, 11.5, "regular", h_avail), 11.5, "regular",
                   "#f5c47e" if dirty and not light else t["dim"], anchor="rm")

    draw_footer(scene, app, w, h)
    draw_toasts(scene, app, w, body_h)
    return scene


def _settings_section(scene, app, sec_key: str, x: float, y: float, w: float, pad_x: float) -> float:
    """Draw one settings card at y; returns the y just below it."""
    t = app.t
    light = is_light(app)
    draft = app.settings_draft
    label_col_h = 20
    ix = x + pad_x
    iw = w - pad_x * 2
    desc_col = t["mut"]
    title_col = t["txt"]
    sep_col = rgba((255, 255, 255), 0.055) if not light else rgba((24, 32, 64), 0.07)

    if sec_key == "updates":
        view = getattr(app, "update_state", None) or {}
        state_text, tone, show_update = updater.update_status_view(view)
        state_col = {
            "success": t["green"],
            "warn": t["amber"],
            "accent": t["en2"] if not light else "#4a30c4",
            "muted": t["dim"],
        }.get(tone, t["mut"])
        key, title, desc = (
            "check_for_updates",
            "Check for updates automatically",
            "One small request to GitHub at startup and once every 24 hours. Nothing downloads or installs without your click.",
        )
        lines = wrap_count(desc, 11.5, "regular", max(120, iw - 110))
        row_h = max(54, 12 + 18 + 3 + lines * 16 + 12)
        box_h = 58
        btn_h = 38
        sec_h = 16 + label_col_h + 10 + row_h + 14 + box_h + 12 + btn_h + 14
        _panel(scene, app, x, y, w, sec_h, tone="settings")
        _section_header(scene, app, ix, y + 16, iw, "Updates", "Nothing installs without you.")
        ry = y + 16 + label_col_h + 10
        on = bool(draft.get(key))
        hid = f"set:{key}"
        hovered = app.hover == hid
        if hovered:
            scene.rect(ix - 8, ry + 1, iw + 16, row_h - 2, r=10,
                       fill=rgba((255, 255, 255), 0.035) if not light else rgba((24, 32, 64), 0.035))
        ty = ry + max(8.0, (row_h - (18 + 3 + lines * 16)) / 2.0)
        scene.text(ix, ty, title, 13, "semibold", title_col)
        scene.rich(ix, ty + 19, max(120, iw - 110), [(desc, "regular", desc_col)], size=11.5, line_h=16)
        sw_w, sw_h, sw_k = 40, 23, 17
        sx0 = ix + iw - sw_w - 2
        sy0 = ry + (row_h - sw_h) / 2.0
        switch(scene, app, sx0, sy0, on, w=sw_w, h=sw_h, knob=sw_k)
        scene.hotspot(hid, ix - 8, ry, iw + 16, row_h, radius=10,
                      tooltip=("Turn off " if on else "Turn on ") + title.lower(), focus=True)
        focus_ring(scene, app, hid, ix - 8, ry, iw + 16, row_h, 10)
        ry += row_h
        scene.rect(ix, ry - 0.5, iw, 1, fill=sep_col)
        sb_y = ry + 12
        scene.rect(ix, sb_y, iw, box_h, r=12, fill=rgba((255, 255, 255), 0.025) if not light else rgba((24, 32, 64), 0.03),
                   outline=rgba((255, 255, 255), 0.07) if not light else rgba((24, 32, 64), 0.09), ow=1.0)
        scene.rect(ix + 16, sb_y + 25, 8, 8, r=4, fill=rgba(state_col), glow=fade(state_col, 0.55), glow_blur=8)
        scene.text(ix + 34, sb_y + 12, "Update status", 13, "semibold", title_col)
        scene.text(ix + 34, sb_y + 31, ellipsis(state_text, 11.5, "regular", max(80, iw - 34 - 24)), 11.5,
                   "regular", state_col)
        by = sb_y + box_h + 12
        busy = str(view.get("status") or "") in ("checking", "downloading", "installing")
        check_label = "Checking..." if busy else "Check for updates"
        check_w = int(round(34 + 15 + 8 + tw(check_label, 12.5, "semibold")))
        button(scene, app, "check-updates", ix, by, check_w, btn_h, check_label, icon="reset",
               style="ghost", enabled=not busy, r=11, size=12.5, icon_size=14, glow=False)
        if show_update and not busy:
            up_label = "Update now"
            up_w = int(round(34 + 15 + 8 + tw(up_label, 12.5, "semibold")))
            button(scene, app, "update-now", ix + iw - up_w, by, up_w, btn_h, up_label, icon="spark",
                   style="primary", r=11, size=12.5, icon_size=14)
        return y + sec_h

    if sec_key in SETTINGS_SECTIONS:
        spec = SETTINGS_SECTIONS[sec_key]
        rows = spec["rows"]
        row_layout = []
        for key, title, desc in rows:
            lines = wrap_count(desc, 11.5, "regular", max(120, iw - 110))
            rh = max(54, 12 + 18 + 3 + lines * 16 + 12)
            row_layout.append((key, title, desc, rh, lines))
        theme = spec.get("theme")
        theme_h = 58 if theme else 0
        sec_h = 16 + label_col_h + 10 + sum(r[3] for r in row_layout) + theme_h + 8
        _panel(scene, app, x, y, w, sec_h, tone="settings")
        _section_header(scene, app, ix, y + 16, iw, spec["title"], spec["sub"])
        ry = y + 16 + label_col_h + 10
        for index, (key, title, desc, rh, lines) in enumerate(row_layout):
            on = bool(draft.get(key))
            hid = f"set:{key}"
            hovered = app.hover == hid
            if hovered:
                scene.rect(ix - 8, ry + 1, iw + 16, rh - 2, r=10,
                           fill=rgba((255, 255, 255), 0.035) if not light else rgba((24, 32, 64), 0.035))
            ty = ry + max(8.0, (rh - (18 + 3 + lines * 16)) / 2.0)
            scene.text(ix, ty, title, 13, "semibold", title_col)
            scene.rich(ix, ty + 19, max(120, iw - 110), [(desc, "regular", desc_col)], size=11.5, line_h=16)
            sw_w, sw_h, sw_k = 40, 23, 17
            sx0 = ix + iw - sw_w - 2
            sy0 = ry + (rh - sw_h) / 2.0
            switch(scene, app, sx0, sy0, on, w=sw_w, h=sw_h, knob=sw_k)
            scene.hotspot(hid, ix - 8, ry, iw + 16, rh, radius=10,
                          tooltip=("Turn off " if on else "Turn on ") + title.lower(), focus=True)
            focus_ring(scene, app, hid, ix - 8, ry, iw + 16, rh, 10)
            ry += rh
            if index < len(row_layout) - 1 or theme:
                scene.rect(ix, ry - 0.5, iw, 1, fill=sep_col)
        if theme:
            _key, title, desc = theme
            current = str(draft.get("theme") or "dark").lower()
            items = [(f"set:theme:{name}", icon, label, current == name, f"Use the {label.lower()} theme")
                     for name, label, icon in THEME_OPTIONS]
            seg_w = _seg_width(items)
            rh = 58
            ty = ry + (rh - (18 + 3 + 16)) / 2.0
            scene.text(ix, ty, title, 13, "semibold", title_col)
            scene.text(ix, ty + 19, desc, 11.5, "regular", desc_col)
            _seg(scene, app, items, ix + iw - seg_w, ry + (rh - 36) / 2.0, h=36)
            ry += rh
        return y + sec_h

    if sec_key == "storage":
        sec_h = 16 + label_col_h + 10 + 46 + 12 + 46 + 6 + 46 + 14
        _panel(scene, app, x, y, w, sec_h, tone="settings")
        _section_header(scene, app, ix, y + 16, iw, "Storage", "Presets, settings, and the local pairing key live here.")
        by = y + 16 + label_col_h + 10
        folder = str(app.data_dir)
        scene.rect(ix, by, iw, 46, r=12, fill=rgba(t["input"]) if not light else (255, 255, 255, 255),
                   outline=rgba((255, 255, 255), 0.11) if not light else rgba((24, 32, 64), 0.16), ow=1.0)
        scene.icon("folder", ix + 13, by + 15, 16, t["mut"], 1.7)
        scene.text(ix + 39, by + 23, ellipsis(folder, 12, "regular", iw - 52, mono=True), 12, "regular",
                   t["soft"] if not light else "#2c3245", anchor="lm", mono=True)
        ry = by + 46 + 12
        scene.text(ix, ry, "Data folder", 13, "semibold", title_col)
        scene.text(ix, ry + 20, ellipsis("Open it in Explorer to back up or inspect presets.json and settings.json.", 11.5,
                                         "regular", max(120, iw - 130)), 11.5, "regular", desc_col)
        ow_btn = int(round(30 + 15 + 8 + tw("Open folder", 12.5, "semibold")))
        button(scene, app, "open-folder", ix + iw - ow_btn, ry - 2, ow_btn, 38, "Open folder", icon="folder",
               style="ghost", r=11, size=12.5, icon_size=14, glow=False)
        ly = ry + 46 + 6
        logs_folder = str(app.data_dir / "logs")
        scene.rect(ix, ly, iw, 46, r=12, fill=rgba(t["input"]) if not light else (255, 255, 255, 255),
                   outline=rgba((255, 255, 255), 0.11) if not light else rgba((24, 32, 64), 0.16), ow=1.0)
        scene.icon("folder", ix + 13, ly + 15, 16, t["mut"], 1.7)
        scene.text(ix + 39, ly + 23, ellipsis(logs_folder, 12, "regular", iw - 52, mono=True), 12, "regular",
                   t["soft"] if not light else "#2c3245", anchor="lm", mono=True)
        ry2 = ly + 46 + 6
        scene.text(ix, ry2, "Logs folder", 13, "semibold", title_col)
        scene.text(ix, ry2 + 20, ellipsis("Open app.log when you need to report a problem. Keys, tab titles, and URLs are never logged.", 11.5,
                                         "regular", max(120, iw - 160)), 11.5, "regular", desc_col)
        lw_btn = int(round(30 + 15 + 8 + tw("Open logs folder", 12.5, "semibold")))
        button(scene, app, "open-logs", ix + iw - lw_btn, ry2 - 2, lw_btn, 38, "Open logs folder", icon="folder",
               style="ghost", r=11, size=12.5, icon_size=14, glow=False)
        return y + sec_h

    # helper
    status = app.status or {}
    live = bool(status.get("live"))
    bridge_err = str(status.get("bridge_error") or "")
    connected = bool(status.get("browser_connected"))
    tabs = int(status.get("tabs_count") or 0)
    if bridge_err:
        st_text, st_col = bridge_err, t["red"]
    elif not live:
        st_text, st_col = "Checking status...", t["dim"]
    elif connected:
        st_text, st_col = f"Connected \u2014 {tabs} open tab{'s' if tabs != 1 else ''} visible", t["green"]
    else:
        st_text, st_col = "Not connected", t["amber"]
    sec_h = 16 + label_col_h + 10 + 58 + 10
    _panel(scene, app, x, y, w, sec_h, tone="settings")
    _section_header(scene, app, ix, y + 16, iw, "Browser Helper", "Optional extension for website and cloud Fortnite detection.")
    ry = y + 16 + label_col_h + 10
    bh = 58
    scene.rect(ix, ry, iw, bh, r=12, fill=rgba((255, 255, 255), 0.025) if not light else rgba((24, 32, 64), 0.03),
               outline=rgba((255, 255, 255), 0.07) if not light else rgba((24, 32, 64), 0.09), ow=1.0)
    scene.rect(ix + 16, ry + 24, 8, 8, r=4, fill=rgba(st_col), glow=fade(st_col, 0.55), glow_blur=8)
    scene.text(ix + 34, ry + 13, "Detection relay", 13, "semibold", title_col)
    hb_w = int(round(30 + 15 + 8 + tw("Open Browser Helper", 12.5, "semibold")))
    scene.text(ix + 34, ry + 32, ellipsis(st_text, 11.5, "regular", max(80, iw - 34 - hb_w - 12 - 24)), 11.5, "regular", st_col)
    button(scene, app, "open-helper", ix + iw - hb_w - 12, ry + 10, hb_w, 38, "Open Browser Helper", icon="external",
           style="ghost_accent", r=11, size=12.5, icon_size=14, glow=False)
    return y + sec_h
