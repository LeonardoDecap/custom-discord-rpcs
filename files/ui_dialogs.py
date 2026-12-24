# language: Python 3, file: ui_dialogs.py, target: Windows 11, Pillow 13 + Tk
"""Aurora modal dialogs: How to connect, Browser Helper, and Uninstall confirm.

Each renderer returns a fully laid-out aurora.Scene sized to its content; the
Toplevel geometry is taken from scene.w / scene.h. Hotspots use the dlg:*
namespace and are routed by App / AuroraDialog. The pairing key is never drawn.
"""
from __future__ import annotations

from PIL import Image

from aurora import Scene, ellipsis, rgba, wrap_count
from ui_kit import button, focus_ring, icon_button, is_light, pill, tw

PORTAL_URL = "https://discord.com/developers/applications"

HOWTO_STEPS = (
    ("Create a Discord application",
     "Open the Discord Developer Portal and click New Application. The name you type is what shows on your profile."),
    ("Copy the Application ID",
     "Open General Information and copy the Application ID (17\u201322 digits). Paste it into the preset's Application ID field."),
    ("Upload your artwork",
     "Open Rich Presence \u2192 Art Assets and add an image. Use its asset key (for example my_cover) or a direct https image URL."),
    ("Keep Discord open",
     "Rich Presence connects through the local Discord desktop pipe. If the app says Connected but Discord shows nothing, open User Settings > Activity Privacy and turn on Display current activity as a status message. Your status must not be Invisible. The browser helper only adds website and cloud Fortnite detection."),
)

HELPER_STEPS = (
    ("Open your browser's extensions page",
     "In Chrome or Edge, go to chrome://extensions and turn on Developer mode."),
    ("Load the helper folder",
     "Click Load unpacked and pick the extension folder this app keeps on this PC."),
    ("Pair it with this app",
     "Open the extension popup, paste the pairing key when asked, and leave the popup open while Discord is running."),
)


# --------------------------------------------------------------------------- base

def _soft_glow(scene, cx, cy, rx, ry, color, strength):
    w, h = max(2, int(rx * 2)), max(2, int(ry * 2))
    grad = Image.radial_gradient("L").resize((w, h), Image.BILINEAR)  # 0 at center, 255 at edge
    lut = [int(round(255 * strength * (1.0 - v / 255.0) ** 1.8)) for v in range(256)]
    alpha = grad.point(lut)
    r, g, b = rgba(color)[:3]
    patch = Image.new("RGBA", (w, h), (r, g, b, 0))
    patch.putalpha(alpha)
    scene._add(int(round(cx - rx)), int(round(cy - ry)), patch)


def _dialog_frame(scene, app, w, h, accent):
    light = is_light(app)
    if light:
        grad = ((255, 255, 255, 255), (243, 246, 252, 255))
        line = rgba((24, 32, 64), 34)
        top_gloss = rgba((255, 255, 255), 0.9)
    else:
        grad = ((25, 29, 45, 255), (15, 18, 27, 255))
        line = rgba((255, 255, 255), 0.115)
        top_gloss = rgba((255, 255, 255), 0.07)
    scene.rect(0, 0, w, h, r=20, grad=grad, outline=line, ow=1.0)
    accent_hex = {"tint": "#8b6cf6", "cyan": "#22b8d9", "danger": "#f06767"}.get(accent, "#8b6cf6")
    _soft_glow(scene, 70, 4, 230, 120, accent_hex, 0.16 if not light else 0.10)
    with scene.clip(4, 1, w - 8, 2):
        scene.rect(22, 1, w - 44, 1, fill=top_gloss)


def _header(scene, app, w, icon, accent, title, sub, *, close=True, tile=44):
    light = is_light(app)
    key = ("#f06767", "#f58a8a") if accent == "danger" else (("#8b8ff6", "#a78bfa") if accent == "tint" else ("#67e8f9", "#22b8d9"))
    if light:
        base = "#c53a3a" if accent == "danger" else ("#5236c9" if accent == "tint" else "#0e7490")
        icon_col = base
        tile_fill = rgba(base, 0.10)
        tile_line = rgba(base, 0.30)
    else:
        icon_col = "#ff9c9c" if accent == "danger" else ("#cfc3ff" if accent == "tint" else "#a5f3fc")
        tile_fill = rgba(key[0], 0.13)
        tile_line = rgba(key[0], 0.36)
    x, y = 24, 24
    scene.rect(x, y, tile, tile, r=13, fill=tile_fill, outline=tile_line, ow=1.0,
               glow=rgba(key[0], 0.45) if not light else None, glow_blur=22)
    scene.icon(icon, x + (tile - 22) / 2.0, y + (tile - 22) / 2.0, 22, icon_col, 1.85)
    tx = x + tile + 14
    scene.text(tx, y + 3, title, 17, "semibold", app.t["txt"], spacing=-0.15)
    if sub:
        scene.text(tx, y + 26, ellipsis(sub, 11.5, "regular", w - tx - 24), 11.5, "regular", app.t["mut"])
    if close:
        icon_button(scene, app, "dlg:close", w - 24 - 30, 22, 30, "close", tooltip="Close", focus=True)


def _numbered_card(scene, app, x, y, w, number, title, desc, accent="tint"):
    """One step card: numbered glyph tile + title + wrapped description. Returns height."""
    light = is_light(app)
    t = app.t
    pad = 14
    text_x = x + pad + 30 + 12
    text_w = max(80, w - (text_x - x) - pad)
    lines = wrap_count(desc, 12, "regular", text_w)
    h = pad + 19 + 4 + lines * 17.5 + pad
    if light:
        fill = (255, 255, 255, 230)
        line = rgba((24, 32, 64), 24)
    else:
        fill = (255, 255, 255, 9)
        line = rgba((255, 255, 255), 18)
    scene.rect(x, y, w, h, r=14, fill=fill, outline=line, ow=1.0)
    if light:
        num_fill, num_line, num_fg = rgba("#6d4df2", 0.09), rgba("#6d4df2", 0.26), "#5236c9"
    else:
        num_fill, num_line, num_fg = rgba("#8b6cf6", 0.16), rgba("#8b6cf6", 0.36), "#d5c9ff"
    scene.rect(x + pad, y + pad, 30, 30, r=10, fill=num_fill, outline=num_line, ow=1.0)
    scene.text(x + pad + 15, y + pad + 15, str(number), 13, "bold", num_fg, anchor="mm")
    scene.text(text_x, y + pad + 1, title, 13, "semibold", t["txt"] if light else "#eef1f8")
    scene.rich(text_x, y + pad + 23, text_w, [(desc, "regular", "#4d556c" if light else t["mut"])],
               size=12, line_h=17.5)


def _steps_height(app, w: int, steps) -> float:
    total = 0.0
    pad = 14
    for _title, desc in steps:
        text_w = max(80, w - 24 - (pad + 30 + 12) - pad)
        lines = wrap_count(desc, 12, "regular", text_w)
        total += pad + 19 + 4 + lines * 17.5 + pad
    return total + 8 * (len(steps) - 1)


def _keycap(scene, app, x, y, label):
    """Small monospace URL chip used in the how-to dialog."""
    light = is_light(app)
    w = int(round(tw(label, 11, "regular", mono=True) + 18))
    if light:
        fill, line, fg = rgba((24, 32, 64), 0.05), rgba((24, 32, 64), 0.10), "#3d4560"
    else:
        fill, line, fg = rgba((255, 255, 255), 0.05), rgba((255, 255, 255), 0.09), "#b9c0dc"
    scene.rect(x, y, w, 22, r=7, fill=fill, outline=line, ow=1.0)
    scene.text(x + 9, y + 11, label, 11, "regular", fg, anchor="lm", mono=True)
    return w


def _build_steps_dialog(app, w, title, sub, icon, accent, steps, footer_builder, *, note=None, url_chip=None):
    light = is_light(app)
    t = app.t
    pad = 24
    inner_w = w - pad * 2
    # height: header 44 + 18 gap + optional note + steps + footer 20 gap + 42 button row + bottom 20
    y_after_header = pad + 44
    note_h = 0.0
    if note:
        note_h = 14 + wrap_count(note, 11.5, "regular", inner_w) * 17
    steps_h = _steps_height(app, inner_w, steps)
    content_end = y_after_header + 18 + note_h + steps_h
    footer_h = 26 + 44 + 20
    h = int(round(content_end + footer_h))

    scene = Scene(w, h, app.theme, None)
    _dialog_frame(scene, app, w, h, accent)
    _header(scene, app, w, icon, accent, title, sub, close=True)

    y = y_after_header + 18
    if note:
        scene.rich(pad, y, inner_w, [(note, "regular", "#4d556c" if light else t["mut"])], size=11.5, line_h=17)
        if url_chip:
            _keycap(scene, app, pad, y + 2, url_chip)
        y += note_h
    for i, (st_title, st_desc) in enumerate(steps, 1):
        _numbered_card(scene, app, pad, y, inner_w, i, st_title, st_desc, accent)
        pad_gap = 8
        text_w = max(80, inner_w - 24 - (14 + 30 + 12) - 14)
        lines = wrap_count(st_desc, 12, "regular", text_w)
        y += 14 + 19 + 4 + lines * 17.5 + 14 + 8 if i < len(steps) else 0

    # footer row
    fy = h - 20 - 44
    scene.rect(pad, fy - 13, inner_w, 1, fill=rgba((255, 255, 255), 0.06) if not light else rgba((24, 32, 64), 0.08))
    footer_builder(scene, app, pad, fy, inner_w, h)
    return scene


# --------------------------------------------------------------------------- how to

def build_howto(app, w: int | None = None) -> Scene:
    width = int(w or 560)

    def footer(scene, app, pad, fy, inner_w, h):
        primary_w = int(round(40 + 21 + tw("Open Developer Portal", 13, "semibold")))
        button(scene, app, "dlg:portal", pad, fy, primary_w, 44, "Open Developer Portal", icon="external",
               style="primary", r=12, size=13, icon_size=15)
        done_w = int(round(40 + tw("Close", 13, "semibold")))
        button(scene, app, "dlg:close", pad + inner_w - done_w, fy, done_w, 44, "Close", style="ghost", r=12,
               size=13, glow=False)
        hint = "No bot token needed"
        hx = pad + primary_w + 12
        avail = pad + inner_w - done_w - 12 - hx
        if avail > 80:
            scene.text(hx, fy + 22, ellipsis(hint, 11.5, "regular", avail), 11.5, "regular", app.t["dim"], anchor="lm")

    return _build_steps_dialog(
        app, width, "Connect Rich Presence", "Four steps, one time only.", "help", "tint", HOWTO_STEPS, footer,
        note="You need the Discord desktop app signed in, and nothing else. Never paste a bot token or password into this app.",
    )


# --------------------------------------------------------------------------- browser helper

def _helper_status(app) -> tuple[str, str]:
    """Return (text, tone) for the detection relay status line."""
    status = getattr(app, "status", None) or {}
    live = bool(status.get("live"))
    bridge_err = ""
    try:
        bridge_err = str(status.get("bridge_error") or "")
    except Exception:
        bridge_err = ""
    if bridge_err:
        return bridge_err, "danger"
    if not live:
        return "Checking status\u2026", "muted"
    if status.get("browser_connected"):
        tabs = int(status.get("tabs_count") or 0)
        return f"Connected \u2014 {tabs} open tab{'s' if tabs != 1 else ''} visible", "success"
    return "Not connected yet \u2014 waiting for the extension", "warn"


def build_helper(app) -> Scene:
    light = is_light(app)
    t = app.t
    w = 600
    pad = 24
    inner_w = w - pad * 2
    status_text, status_tone = _helper_status(app)
    status_col = {"danger": t["red"], "warn": t["amber"], "success": t["green"], "muted": t["dim"]}[status_tone]
    dot_col = status_col

    note = "Load the folder once per browser profile. The extension only talks to this PC over 127.0.0.1."
    note_h = 14 + wrap_count(note, 11.5, "regular", inner_w) * 17
    steps_h = _steps_height(app, inner_w, HELPER_STEPS)
    status_h = 58
    body_start = pad + 44 + 18
    relay_top = body_start + note_h + steps_h + 16
    key_note_top = relay_top + status_h + 12
    key_note_h = wrap_count("The pairing key stays on this PC. Paste it into the extension popup when asked; the app never shows it on screen.",
                            11.5, "regular", inner_w) * 17
    buttons_top = key_note_top + key_note_h + 18
    h = int(round(buttons_top + 44 + 20))

    scene = Scene(w, h, app.theme, None)
    _dialog_frame(scene, app, w, h, "cyan")
    _header(scene, app, w, "cloud", "cyan", "Browser Helper", "Adds website and cloud Fortnite detection.", close=True)

    y = body_start
    scene.rich(pad, y, inner_w, [(note, "regular", "#4d556c" if light else t["mut"])], size=11.5, line_h=17)
    y += note_h
    for i, (st_title, st_desc) in enumerate(HELPER_STEPS, 1):
        _numbered_card(scene, app, pad, y, inner_w, i, st_title, st_desc, "cyan")
        text_w = max(80, inner_w - 24 - (14 + 30 + 12) - 14)
        lines = wrap_count(st_desc, 12, "regular", text_w)
        y += 14 + 19 + 4 + lines * 17.5 + 14 + 8

    # relay status tile
    ry = relay_top
    if light:
        tile_fill, tile_line = (255, 255, 255, 235), rgba((24, 32, 64), 24)
        title_col = t["txt"]
    else:
        tile_fill, tile_line = (255, 255, 255, 8), rgba((255, 255, 255), 18)
        title_col = "#eef1f8"
    scene.rect(pad, ry, inner_w, status_h, r=14, fill=tile_fill, outline=tile_line, ow=1.0)
    scene.rect(pad + 16, ry + 17, 9, 9, r=4.5, fill=rgba(dot_col),
               glow=rgba(dot_col, 0.55) if not light else None, glow_blur=9)
    scene.text(pad + 36, ry + 11, "Detection relay", 13, "semibold", title_col)
    scene.text(pad + 36, ry + 29, ellipsis(status_text, 11.5, "regular", inner_w - 220), 11.5, "regular", status_col)
    status = getattr(app, "status", None) or {}
    connection = bool(status.get("browser_connected"))
    state_label = "Extension connected" if connection else "Waiting for extension"
    state_w = int(round(16 + 5 + 5 + tw(state_label, 10.5, "bold", 0.15)))
    pill(scene, app, pad + inner_w - 16 - state_w, ry + 18, state_label, kind="enabled" if connection else "disabled",
         h=22, size=10.5)

    # key note
    scene.rich(pad, key_note_top, inner_w, [("The pairing key stays on this PC. ", "semibold", "#4d556c" if light else t["mut"]),
                                             ("Paste it into the extension popup when asked; the app never shows it on screen.",
                                              "regular", "#4d556c" if light else t["mut"])],
               size=11.5, line_h=17)

    # footer buttons
    fy = h - 20 - 44
    scene.rect(pad, fy - 12, inner_w, 1, fill=rgba((255, 255, 255), 0.06) if not light else rgba((24, 32, 64), 0.08))
    folder_label = "Open extension folder"
    folder_w = int(round(40 + 21 + tw(folder_label, 13, "semibold")))
    button(scene, app, "dlg:folder", pad, fy, folder_w, 44, folder_label, icon="folder", style="ghost", r=12,
           size=13, icon_size=15, glow=False)
    copy_label = "Copy pairing key"
    copy_w = int(round(40 + 21 + tw(copy_label, 13, "semibold")))
    button(scene, app, "dlg:copy", pad + folder_w + 10, fy, copy_w, 44, copy_label, icon="copy", style="ghost_accent",
           r=12, size=13, icon_size=15, glow=False, tooltip="Copy the local pairing key to the clipboard")
    close_w = int(round(40 + tw("Close", 13, "semibold")))
    button(scene, app, "dlg:close", pad + inner_w - close_w, fy, close_w, 44, "Close", style="primary", r=12,
           size=13, glow=True)
    return scene


# --------------------------------------------------------------------------- uninstall

UNINSTALL_ITEMS = (
    "All presets you created, plus any edits to built-in ones",
    "Settings and the startup entry",
    "The app folder, tray icon, and saved login data",
)


def build_uninstall(app) -> Scene:
    light = is_light(app)
    t = app.t
    w = 452
    pad = 24
    inner_w = w - pad * 2

    body = "Everything the app installed for your Windows account will be deleted, including:"
    body_h = wrap_count(body, 12.5, "regular", inner_w) * 20
    item_h = 19
    list_h = 11 + 11 + len(UNINSTALL_ITEMS) * item_h + 7 * (len(UNINSTALL_ITEMS) - 1) + 2
    note = "Already-shared presence stops as soon as the app exits. If you added the browser extension, remove it from your browser separately."
    note_h = wrap_count(note, 11, "regular", inner_w) * 16.5

    top_y = pad
    body_y = top_y + 44 + 16
    list_y = body_y + body_h + 12
    note_y = list_y + list_h + 11
    act_y = note_y + note_h + 18
    h = int(round(act_y + 40 + 20))

    scene = Scene(w, h, app.theme, None)
    _dialog_frame(scene, app, w, h, "danger")
    _header(scene, app, w, "warning", "danger", "Uninstall Custom Discord RPCs?", "This removes the app from this PC.", close=False)

    body_col = "#3d4560" if light else "#b6bdd2"
    item_col = "#2c3245" if light else "#c7cde0"
    note_col = "#6b7388" if light else t["dim"]
    scene.rich(pad, body_y, inner_w, [(body, "regular", body_col)], size=12.5, line_h=20)

    # bullet list panel
    if light:
        list_fill, list_line = rgba((214, 74, 74), 0.035), rgba((24, 32, 64), 20)
        dot_col = rgba("#d64a4a", 0.85)
    else:
        list_fill, list_line = (255, 255, 255, 7), rgba((255, 255, 255), 18)
        dot_col = rgba("#f07a7a", 0.95)
    scene.rect(pad, list_y, inner_w, list_h, r=12, fill=list_fill, outline=list_line, ow=1.0)
    iy = list_y + 12
    for item in UNINSTALL_ITEMS:
        scene.rect(pad + 13, iy + 7, 5, 5, r=2.5, fill=dot_col, glow=rgba("#f07a7a", 0.55) if not light else None, glow_blur=7)
        scene.text(pad + 27, iy, ellipsis(item, 12, "regular", inner_w - 42), 12, "regular", item_col)
        iy += item_h + 7

    scene.rich(pad, note_y, inner_w, [(note, "regular", note_col)], size=11, line_h=16.5)

    # action row
    fy = h - 20 - 40
    keep = "Your config is kept only if you cancel."
    keep_w = tw(keep, 11, "regular")
    scene.text(pad, fy + 20, keep, 11, "regular", note_col, anchor="lm", max_w=max(40, inner_w - 210))

    un_label = "Uninstall"
    un_w = int(round(40 + 21 + tw(un_label, 12.5, "semibold")))
    cancel_w = int(round(40 + tw("Cancel", 12.5, "semibold")))
    un_x = pad + inner_w - un_w
    cancel_x = un_x - 10 - cancel_w
    button(scene, app, "dlg:cancel", cancel_x, fy, cancel_w, 40, "Cancel", style="ghost", r=11, size=12.5, glow=False)
    button(scene, app, "dlg:uninstall", un_x, fy, un_w, 40, un_label, icon="trash", style="destructive", r=11,
           size=12.5, icon_size=14)
    return scene


# --------------------------------------------------------------------------- delete preset

def build_delete(app) -> Scene:
    light = is_light(app)
    t = app.t
    w = 452
    pad = 24
    inner_w = w - pad * 2
    pending = getattr(app, "pending_delete", None) or {}
    name = str(pending.get("name") or "Preset")
    builtin = bool(pending.get("builtin"))

    body = f'Remove "{name}" from your preset list?'
    body_h = wrap_count(body, 12.5, "regular", inner_w) * 20
    if builtin:
        note = ("Built-in preset: deleting removes it from this PC's preset list. "
                "The bundled defaults file in the app folder is not changed.")
    else:
        note = ("This removes the preset and its settings from this PC. Saved games and Discord are not touched. "
                "This cannot be undone.")
    note_w = inner_w - 24
    note_h = wrap_count(note, 11.5, "regular", note_w) * 17
    box_h = note_h + 22

    top_y = pad
    body_y = top_y + 44 + 16
    box_y = body_y + body_h + 12
    act_y = box_y + box_h + 18
    h = int(round(act_y + 40 + 20))

    scene = Scene(w, h, app.theme, None)
    _dialog_frame(scene, app, w, h, "danger")
    _header(scene, app, w, "trash", "danger", "Delete preset?", name, close=False)

    body_col = "#3d4560" if light else "#b6bdd2"
    note_col = "#6b7388" if light else t["dim"]
    scene.rich(pad, body_y, inner_w, [(body, "regular", body_col)], size=12.5, line_h=20)

    if light:
        box_fill, box_line = rgba((214, 74, 74), 0.045), rgba((214, 74, 74), 0.28)
    else:
        box_fill, box_line = (54, 26, 32, 150), rgba(t["red"], 0.34)
    scene.rect(pad, box_y, inner_w, box_h, r=12, fill=box_fill, outline=box_line, ow=1.0)
    scene.rich(pad + 12, box_y + 11, note_w, [(note, "regular", note_col)], size=11.5, line_h=17)

    fy = h - 20 - 40
    del_label = "Delete preset"
    del_w = int(round(40 + 21 + tw(del_label, 12.5, "semibold")))
    cancel_w = int(round(40 + tw("Cancel", 12.5, "semibold")))
    del_x = pad + inner_w - del_w
    cancel_x = del_x - 10 - cancel_w
    button(scene, app, "dlg:cancel", cancel_x, fy, cancel_w, 40, "Cancel", style="ghost", r=11, size=12.5, glow=False)
    button(scene, app, "dlg:delete-confirm", del_x, fy, del_w, 40, del_label, icon="trash", style="destructive", r=11,
           size=12.5, icon_size=14)
    return scene


# --------------------------------------------------------------------------- error / recovery notices

def _notice_rows(rows, width: int) -> list[tuple[str, str, int, int]]:
    """Return (text, detail, text_lines, detail_lines) with wrapped line counts."""
    measured = []
    for text, detail in rows:
        text_lines = wrap_count(str(text), 12.5, "regular", width - 28)
        detail_lines = wrap_count(str(detail), 11.5, "regular", width - 28) if detail else 0
        measured.append((str(text), str(detail or ""), text_lines, detail_lines))
    return measured


def _notice_row_height(text_lines: int, detail_lines: int) -> float:
    return 12 + text_lines * 18.5 + ((7 + detail_lines * 17) if detail_lines else 0) + 12


def _build_notice(app, *, title: str, sub: str, icon: str, accent: str, intro: str,
                  rows: list[tuple[str, str]], primary_label: str = "Close", extra_buttons=()) -> Scene:
    light = is_light(app)
    t = app.t
    w = 580
    pad = 24
    inner_w = w - pad * 2
    measured = _notice_rows(rows, inner_w)
    intro_h = wrap_count(intro, 12.5, "regular", inner_w) * 20
    rows_h = sum(_notice_row_height(tl, dl) for _tx, _dt, tl, dl in measured) + 8 * max(0, len(measured) - 1)
    top = pad + 44 + 16
    rows_top = top + intro_h + 12
    footer_top = rows_top + rows_h + 18
    h = int(round(footer_top + 42 + 20))

    scene = Scene(w, h, app.theme, None)
    _dialog_frame(scene, app, w, h, accent)
    _header(scene, app, w, icon, accent, title, sub, close=True)

    body_col = "#3d4560" if light else "#c3c9dc"
    scene.rich(pad, top, inner_w, [(intro, "regular", body_col)], size=12.5, line_h=20)

    y = rows_top
    for text, detail, text_lines, detail_lines in measured:
        rh = _notice_row_height(text_lines, detail_lines)
        if light:
            fill, line = (255, 255, 255, 232), rgba((24, 32, 64), 22)
            title_col, detail_col = "#242a3d", "#596180"
        else:
            fill, line = (255, 255, 255, 8), rgba((255, 255, 255), 18)
            title_col, detail_col = "#eef1f8", t["mut"]
        scene.rect(pad, y, inner_w, rh, r=12, fill=fill, outline=line, ow=1.0)
        scene.rich(pad + 14, y + 11, inner_w - 28, [(text, "regular", title_col)], size=12.5, line_h=18.5)
        if detail_lines:
            scene.rich(pad + 14, y + 11 + text_lines * 18.5 + 5, inner_w - 28,
                       [(detail, "regular", detail_col)], size=11.5, line_h=17)
        y += rh + 8

    fy = h - 20 - 42
    # right-aligned button row: primary on the far right, extras to its left
    px = pad + inner_w
    close_w = int(round(40 + tw(primary_label, 12.5, "semibold")))
    px -= close_w
    button(scene, app, "dlg:close", px, fy, close_w, 42, primary_label, style="primary", r=11, size=12.5, glow=True)
    for hid, label, icon_name in reversed(list(extra_buttons)):
        bw = int(round(40 + (21 if icon_name else 0) + tw(label, 12.5, "semibold")))
        px -= 10 + bw
        button(scene, app, hid, px, fy, bw, 42, label, icon=icon_name, style="ghost", r=11, size=12.5,
               icon_size=14, glow=False)
    return scene


def build_error(app) -> Scene:
    crash = getattr(app, "last_crash", None) or {}
    source = str(crash.get("source") or "app")
    err_type = str(crash.get("type") or "Error")
    log_file = str(crash.get("log") or "unavailable")
    rows = [
        ("What happened", f"{err_type} while running {source.replace('_', ' ')}. That action stopped so the app could keep running."),
        ("Log file", log_file),
    ]
    return _build_notice(
        app,
        title="Something went wrong",
        sub="Details were saved to the log.",
        icon="warning",
        accent="danger",
        intro="Custom Discord RPCs hit an unexpected error. Your presets and settings were not changed. "
              "If this keeps happening, open the logs folder and share the latest entries.",
        rows=rows,
        primary_label="Close",
        extra_buttons=(("dlg:logs", "Open logs folder", "folder"),),
    )


def build_recovery(app) -> Scene:
    events = list(getattr(app, "recovery_events", None) or [])
    log_file = ""
    try:
        import applog
        log_file = str(applog.current_log_path() or "")
    except Exception:
        log_file = ""
    rows: list[tuple[str, str]] = []
    for event in events:
        message = str(event.get("message") or "A damaged file was reset to safe defaults.")
        backup = str(event.get("backup") or "")
        detail = f"Backup saved as {backup}" if backup else "No backup file could be saved before the reset."
        rows.append((message, detail))
    if log_file:
        rows.append(("Log file", log_file))
    if not rows:
        rows.append(("Result", "Safe defaults are active."))
    return _build_notice(
        app,
        title="Damaged files were reset",
        sub="The app repaired its local files and kept running.",
        icon="shield",
        accent="tint",
        intro="A local settings file was damaged and has been reset to safe defaults. "
              "Your app kept running, and the damaged file was moved aside as a backup.",
        rows=rows,
        primary_label="Continue",
        extra_buttons=(
            ("dlg:data", "Open data folder", "folder"),
            ("dlg:logs", "Open logs folder", "folder"),
        ),
    )


# --------------------------------------------------------------------------- dispatch

DIALOG_BUILDERS = {
    "howto": lambda app: build_howto(app),
    "helper": lambda app: build_helper(app),
    "uninstall": lambda app: build_uninstall(app),
    "delete": lambda app: build_delete(app),
    "error": lambda app: build_error(app),
    "recovery": lambda app: build_recovery(app),
}


def build_dialog(app, name: str) -> Scene:
    builder = DIALOG_BUILDERS.get(name)
    if builder is None:
        raise KeyError(f"Unknown dialog: {name}")
    return builder(app)
