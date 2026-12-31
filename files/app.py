# language: Python 3, file: app.py, target: Windows 11, Pillow 13 + Tk
"""Custom Discord RPCs - Aurora glass desktop app.

Every frame is rendered with Pillow onto one tk.Canvas (aurora.Scene); text
inputs are real tk.Entry widgets overlaid on the canvas-drawn input boxes.
"""
from __future__ import annotations

import argparse
import copy
import ctypes
import ctypes.wintypes as wintypes
import json
import os
import queue
import shutil
import sys
import tempfile
import threading
import time
import traceback
import uuid
import webbrowser
from pathlib import Path

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

import tkinter as tk
from tkinter import filedialog

from PIL import Image, ImageTk

import applog
import aurora
import paths
import startup
import status_icon
import storage
import tray
import updater
import ui_dialogs
import ui_pages
import windowing
from detection import SOURCE_LABELS, ValidationError
from runtime import RuntimeService
from ui_pages import (
    INTEGRATION_DEFAULT_ART,
    INTEGRATION_DEFAULT_ID,
    build_overview,
    build_presets,
    build_settings,
)

# Frozen (PyInstaller) builds keep data files inside the bundle; dev runs use files/.
HERE = paths.files_dir()
log = applog.get_logger("app")

# Palette compatibility constants referenced by the pure state helpers below.
FG = "#e9edf5"
MUTED = "#98a5b9"
ACCENT_SOFT = "#b9b0ff"
SUCCESS = "#42d392"
WARN = "#f1b955"
DANGER = "#ff8585"

APP_USER_MODEL_ID = "Custom.Discord.RPCs"

# Palette
BG = "#0f1218"
SIDEBAR = "#141922"
PANEL = "#171d27"
CARD = "#1b2230"
BORDER = "#283244"
ENTRY_BG = "#0e131b"
FG = "#e9edf5"
MUTED = "#98a5b9"
ACCENT = "#6c5ce7"
ACCENT_HOVER = "#7e70f2"
ACCENT_SOFT = "#b9b0ff"
TEAL = "#22c7aa"
SUCCESS = "#42d392"
WARN = "#f1b955"
DANGER = "#ff8585"
SELECT = "#2d2a57"
CARD_SURFACE = "#202838"
CARD_SURFACE_HOVER = "#263043"
CARD_SURFACE_SELECTED = "#29264f"
CARD_BORDER = "#2c3648"
CARD_BORDER_HOVER = "#3a4760"
CARD_DISABLED_TEXT = "#808b9e"
CARD_DISABLED_MUTED = "#707b8f"

FONT = ("Segoe UI", 10)
FONT_BOLD = ("Segoe UI", 10, "bold")
FONT_SMALL = ("Segoe UI", 9)
FONT_SECTION = ("Segoe UI", 8, "bold")
FONT_TITLE = ("Segoe UI", 14, "bold")
FONT_LIVE = ("Segoe UI", 11, "bold")
FONT_QUESTION = ("Segoe UI", 9, "bold")
FONT_ANSWER = ("Segoe UI", 12, "bold")
FONT_NAV = ("Segoe UI", 10, "bold")
FONT_HERO = ("Segoe UI", 24, "bold")
FONT_LEAD = ("Segoe UI", 11)
FONT_PAGE = ("Segoe UI", 16, "bold")
FONT_CARD_TITLE = ("Segoe UI", 12, "bold")
FONT_DASH_TITLE = ("Segoe UI", 18, "bold")
FONT_ACTIVITY = ("Segoe UI", 16, "bold")
FONT_RP = ("Segoe UI", 11)
FONT_RP_BOLD = ("Segoe UI", 11, "bold")
FONT_CARD_LABEL = ("Segoe UI", 9, "bold")
NAV_BG = "#1a2130"
NAV_HOVER = "#252e40"
TONE_COLORS = {
    "success": SUCCESS,
    "warn": WARN,
    "danger": DANGER,
    "muted": MUTED,
    "accent": ACCENT_SOFT,
}

SOURCE_ORDER = ["desktop", "website", "either"]
SOURCE_DISPLAY = [SOURCE_LABELS[s] for s in SOURCE_ORDER]
TRIGGER_LABELS = {
    "desktop": "Desktop app",
    "website": "Website",
    "either": "Either",
}


def preset_trigger_key(preset: dict) -> str:
    """Map a preset to its sidebar trigger category: desktop, website, or either."""
    source_type = str(preset.get("source_type") or "desktop").strip().lower()
    if source_type in SOURCE_ORDER:
        return source_type
    return "desktop"


def preset_art_variant(preset: dict) -> str:
    """Local in-app artwork tile for a preset, or "" when only the monogram is available."""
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


def preset_card_view(preset: dict) -> dict:
    """Plain card data for one preset in the Presets sidebar."""
    enabled = bool(preset.get("enabled"))
    trigger_key = preset_trigger_key(preset)
    name = str(preset.get("name") or "").strip() or "Unnamed"
    return {
        "id": str(preset.get("id") or ""),
        "name": name,
        "enabled": enabled,
        "status_label": "Enabled" if enabled else "Disabled",
        "trigger_key": trigger_key,
        "trigger_label": TRIGGER_LABELS[trigger_key],
        "builtin": str(preset.get("kind", "custom")) != "custom",
        "art_variant": preset_art_variant(preset),
    }

HOME_QUESTIONS = {
    "discord": "Is Discord connected?",
    "browser": "Is the browser helper ready?",
    "share": "What am I sharing?",
}
NEXT_LABELS = (
    "Resume sharing",
    "Set up browser helper",
    "Open browser helper",
    "Retry Discord now",
    "Add Preset",
    "Edit Preset",
)


def _timer_text(start, now: float) -> str:
    if not start:
        return ""
    elapsed = max(0, int(float(now) - float(start)))
    return f"Timer {elapsed // 3600:02d}:{(elapsed % 3600) // 60:02d}:{elapsed % 60:02d}"


def _elapsed_clock(start, now: float) -> str:
    if not start:
        return ""
    elapsed = max(0, int(float(now) - float(start)))
    return f"{elapsed // 3600:02d}:{(elapsed % 3600) // 60:02d}:{elapsed % 60:02d}"


def browser_helper_needed(presets: list[dict]) -> bool:
    """True when an enabled preset uses a website rule (Website or Either)."""
    for preset in presets or []:
        if not preset.get("enabled"):
            continue
        source_type = str(preset.get("source_type") or "").strip().lower()
        if source_type in ("website", "either"):
            return True
    return False


def home_summary(status: dict, presets: list[dict], now: float | None = None) -> dict:
    """Plain-language answers for the beginner Home view and one next action."""
    status = status or {}
    current_time = time.time() if now is None else float(now)
    live = bool(status.get("live"))
    paused = bool(status.get("paused"))
    discord_raw = str(status.get("discord") or "Disconnected")
    bridge_error = str(status.get("bridge_error") or "")
    browser_connected = bool(status.get("browser_connected"))
    tabs = int(status.get("tabs_count") or 0)
    preset_name = str(status.get("preset") or "None")
    active = preset_name not in ("", "None")
    source = str(status.get("matched_source") or "")
    reason = str(status.get("reason") or "")
    start = status.get("timer_start")
    needed = browser_helper_needed(presets)
    enabled_presets = [p for p in (presets or []) if p.get("enabled")]

    if not live:
        discord_answer, discord_fg = "Checking...", MUTED
        discord_detail = "Reading the current app status."
    elif paused or discord_raw == "Paused":
        discord_answer, discord_fg = "Paused", WARN
        discord_detail = "Presence is cleared. Timers and detection keep running."
    elif discord_raw == "Connected":
        discord_answer, discord_fg = "Connected", SUCCESS
        discord_detail = "Discord is showing your Rich Presence."
    elif discord_raw == "Ready":
        discord_answer, discord_fg = "Ready", SUCCESS
        discord_detail = "Discord is open and ready. Sharing starts when a preset matches."
    elif discord_raw == "Waiting for Discord":
        discord_answer, discord_fg = "Waiting for Discord", WARN
        discord_detail = "Open Discord desktop and sign in. This app connects by itself when Discord is ready."
    elif discord_raw == "Reconnecting":
        discord_answer, discord_fg = "Reconnecting", WARN
        discord_detail = "Discord closed or restarted. This app reconnects by itself and keeps your preset and timer."
    else:
        discord_answer, discord_fg = "Not connected", MUTED
        discord_detail = "Discord connects by itself when a preset trigger matches."

    if not live:
        browser_answer, browser_fg = "Checking...", MUTED
        browser_detail = "Reading the current app status."
    elif bridge_error:
        browser_answer, browser_fg = "Unavailable", DANGER
        browser_detail = bridge_error
    elif browser_connected:
        browser_answer, browser_fg = f"Ready - {tabs} open tab(s) visible", SUCCESS
        browser_detail = "The browser helper is connected to this PC only."
    else:
        browser_answer, browser_fg = "Not ready", WARN
        browser_detail = "Open Browser helper to copy the pairing key and paste it into the Chrome extension."

    if not live:
        share_answer, share_fg = "Checking...", MUTED
        share_detail = "Reading the current app status."
    elif paused:
        share_answer, share_fg = "Paused - presence cleared", WARN
        share_detail = reason or "Resume to share your selected preset again."
    elif active:
        share_answer, share_fg = preset_name, ACCENT_SOFT
        parts = [part for part in (source, reason) if part]
        timer = _timer_text(start, current_time)
        if timer:
            parts.append(timer)
        share_detail = "  |  ".join(parts) or "Preset is active."
    else:
        share_answer, share_fg = "Nothing right now", FG
        share_detail = reason or "Start a game or open a supported page. Matching presets will appear here."

    # One clear next button, in order of what is missing or most urgent.
    if not live:
        next_action, next_label = "edit", "Edit Preset"
        next_hint = "Starting up. The status cards update in a moment."
    elif paused:
        next_action, next_label = "resume", "Resume sharing"
        next_hint = "Presence is paused. Resume to share again with the same timer."
    elif bridge_error:
        next_action, next_label = "browser", "Open browser helper"
        next_hint = "The browser helper is not available. Open Browser helper for details."
    elif discord_raw in ("Waiting for Discord", "Reconnecting"):
        next_action, next_label = "retry", "Retry Discord now"
        next_hint = "Open Discord desktop and sign in. This app also retries by itself."
    elif needed and not browser_connected:
        next_action, next_label = "browser", "Set up browser helper"
        next_hint = "Website presets need the browser helper. Open it and follow the three steps."
    elif not enabled_presets:
        next_action, next_label = "add", "Add Preset"
        next_hint = "No preset is enabled. Add a preset or enable an existing one."
    else:
        next_action, next_label = "edit", "Edit Preset"
        next_hint = "Everything needed is ready. Change app ID, artwork, text, or trigger here."

    return {
        "discord_answer": discord_answer,
        "discord_fg": discord_fg,
        "discord_detail": discord_detail,
        "browser_answer": browser_answer,
        "browser_fg": browser_fg,
        "browser_detail": browser_detail,
        "share_answer": share_answer,
        "share_fg": share_fg,
        "share_detail": share_detail,
        "next_action": next_action,
        "next_label": next_label,
        "next_hint": next_hint,
        "show_edit_button": next_action != "edit",
    }


def _short_match_reason(source: str) -> str:
    text = str(source or "")
    if text.startswith("Either ->"):
        return "Matched an app or website tab."
    if text.startswith("Desktop app:"):
        return "Matched a running desktop app."
    if text.startswith("Website:"):
        return "Matched a website tab."
    return "Matched your preset trigger."


def _friendly_idle_reason(reason: str) -> str:
    text = " ".join(str(reason or "").split())
    if not text:
        return "Start a game or open a supported page."
    if "No enabled preset matched" in text:
        return "Start a game or open a supported page."
    if "browser helper is not connected" in text.lower():
        return "The browser helper is not ready yet."
    return text


def overview_content(status: dict, presets: list[dict], now: float | None = None) -> dict:
    """Headline, short reason, and one next action for the Overview card."""
    status = status or {}
    current_time = time.time() if now is None else float(now)
    summary = home_summary(status, presets, current_time)
    live = bool(status.get("live"))
    paused = bool(status.get("paused")) or str(status.get("discord") or "") == "Paused"
    discord = str(status.get("discord") or "Disconnected")
    preset = str(status.get("preset") or "None")
    active = preset not in ("", "None")
    source = str(status.get("matched_source") or "")
    reason = str(status.get("reason") or "")

    headline_fg = FG
    if not live:
        headline = "Checking..."
        detail = "Reading the current app status."
    elif paused:
        headline = "Sharing is paused"
        detail = "Presence is cleared. Timers and detection keep running."
        headline_fg = WARN
    elif active:
        headline = f"{preset} detected"
        base = _short_match_reason(source)
        if discord == "Connected":
            detail = f"{base} Sharing to Discord."
            headline_fg = ACCENT_SOFT
        elif discord == "Waiting for Discord":
            detail = f"{base} Discord is not connected yet. This app retries by itself."
            headline_fg = ACCENT_SOFT
        elif discord == "Reconnecting":
            detail = f"{base} Reconnecting to Discord. Your timer is kept."
            headline_fg = ACCENT_SOFT
        else:
            detail = f"{base} Discord is not connected, so nothing is shared yet."
            headline_fg = WARN
    else:
        headline = "Nothing shared right now"
        base = _friendly_idle_reason(reason)
        if discord in ("Connected", "Ready"):
            detail = f"{base} Discord is connected and ready."
        elif discord in ("Waiting for Discord", "Reconnecting"):
            detail = f"{base} Discord is not connected yet. This app retries by itself."
        else:
            detail = f"{base} Discord is not connected."

    hint = summary["next_hint"]
    if (
        live
        and not paused
        and summary["next_action"] == "edit"
        and discord not in ("Connected", "Ready", "Waiting for Discord", "Reconnecting")
    ):
        hint = (
            "Discord is not connected yet. Open Discord desktop and sign in. "
            "This app connects by itself when a preset matches."
        )
    return {
        "headline": headline,
        "headline_fg": headline_fg,
        "detail": detail,
        "next_action": summary["next_action"],
        "next_label": summary["next_label"],
        "hint": hint,
        "summary": summary,
    }


def _preset_for_status(status: dict, presets: list[dict]) -> dict | None:
    name = str(status.get("preset") or "")
    if not name or name == "None":
        return None
    matches = [
        preset for preset in (presets or [])
        if str(preset.get("name") or "") == name
    ]
    if not matches:
        return None
    enabled = [preset for preset in matches if preset.get("enabled")]
    return (enabled or matches)[0]


def overview_dashboard(status: dict, presets: list[dict], now: float | None = None) -> dict:
    """Build the Overview dashboard from the real runtime snapshot and presets."""
    status = status or {}
    current_time = time.time() if now is None else float(now)
    live = bool(status.get("live"))
    paused = bool(status.get("paused")) or str(status.get("discord") or "") == "Paused"
    discord_raw = str(status.get("discord") or "Disconnected")
    preset_name = str(status.get("preset") or "None")
    active = preset_name not in ("", "None")
    preset = _preset_for_status(status, presets) if active else None
    source = str(status.get("matched_source") or "")
    reason = str(status.get("reason") or "")
    bridge_error = str(status.get("bridge_error") or "")
    publication_error = str(status.get("publication_error") or "")
    browser_connected = bool(status.get("browser_connected"))
    tabs = int(status.get("tabs_count") or 0)
    timer = _elapsed_clock(status.get("timer_start"), current_time) if active and not paused else ""

    # --- Current Activity ---
    if not live:
        activity = {
            "mode": "checking",
            "name": "Checking...",
            "badge": "Starting",
            "tone": "muted",
            "details": "",
            "state": "",
            "rp_empty": False,
            "description": "Reading the current app status.",
            "elapsed": "",
            "show_art": False,
            "has_artwork": False,
            "artwork_seed": "",
            "art_variant": "",
        }
    elif paused:
        activity = {
            "mode": "paused",
            "name": "Sharing paused",
            "badge": "Paused",
            "tone": "warn",
            "details": "",
            "state": "",
            "rp_empty": False,
            "description": "Presence is cleared. Timers and detection keep running.",
            "elapsed": "",
            "show_art": False,
            "has_artwork": False,
            "artwork_seed": "",
            "art_variant": "",
        }
    elif active:
        name = str((preset or {}).get("name") or preset_name)
        details = str((preset or {}).get("details") or "").strip()
        state_text = str((preset or {}).get("state") or "").strip()
        artwork = str((preset or {}).get("large_image") or "").strip()
        base = _short_match_reason(source) if source else "Preset is active."
        if discord_raw == "Connected":
            description = f"{base} Sharing to Discord."
            badge, tone = "Shared to Discord", "success"
        elif discord_raw == "Waiting for Discord":
            description = f"{base} Discord is connecting. Nothing is shared yet."
            badge, tone = "Not shared yet", "warn"
        elif discord_raw == "Reconnecting":
            description = f"{base} Reconnecting to Discord. Nothing is shared yet."
            badge, tone = "Not shared yet", "warn"
        else:
            description = f"{base} Discord is not connected, so nothing is shared yet."
            badge, tone = "Not shared yet", "warn"
        activity = {
            "mode": "active",
            "name": name,
            "badge": badge,
            "tone": tone,
            "details": details,
            "state": state_text,
            "rp_empty": not (details or state_text),
            "description": description,
            "elapsed": f"Elapsed {timer}" if timer else "",
            "show_art": True,
            "has_artwork": bool(artwork),
            "artwork_seed": name,
            "art_variant": preset_art_variant(preset) if preset else "",
        }
    else:
        activity = {
            "mode": "empty",
            "name": "No active presence",
            "badge": "Idle" if discord_raw in ("Connected", "Ready") else "Nothing shared",
            "tone": "muted",
            "details": "",
            "state": "",
            "rp_empty": False,
            "description": "Launch a supported game or open a matching browser page to get started.",
            "elapsed": "",
            "show_art": False,
            "has_artwork": False,
            "artwork_seed": "",
            "art_variant": "",
        }

    # --- Discord Connection ---
    if not live:
        discord_card = {
            "value": "Checking...",
            "detail": "Reading the current app status.",
            "tone": "muted",
        }
    elif paused:
        discord_card = {
            "value": "Paused",
            "detail": "Presence is cleared while sharing is paused.",
            "tone": "warn",
        }
    elif discord_raw == "Connected":
        discord_card = {
            "value": "Connected",
            "detail": "Discord is receiving Rich Presence." if active else "Discord is open and ready. Sharing starts when a preset matches.",
            "tone": "success",
        }
    elif discord_raw == "Ready":
        discord_card = {
            "value": "Ready",
            "detail": "Discord is open and ready. Sharing starts when a preset matches.",
            "tone": "success",
        }
    elif discord_raw == "Waiting for Discord":
        discord_card = {
            "value": "Connecting",
            "detail": "Waiting for Discord desktop. Retrying automatically.",
            "tone": "warn",
        }
    elif discord_raw == "Reconnecting":
        discord_card = {
            "value": "Reconnecting",
            "detail": "Discord closed or restarted. Retrying automatically.",
            "tone": "warn",
        }
    elif publication_error:
        discord_card = {
            "value": "Error",
            "detail": "Could not update Discord. Retrying automatically.",
            "tone": "danger",
        }
    else:
        discord_card = {
            "value": "Disconnected",
            "detail": "Open Discord desktop and sign in. The app connects when a preset matches.",
            "tone": "muted",
        }

    # --- Active Preset ---
    if not live:
        preset_card = {
            "value": "Checking...",
            "detail": "Reading the current app status.",
            "tone": "muted",
        }
    elif paused:
        preset_card = {
            "value": "Paused",
            "detail": "Detection keeps running while sharing is paused.",
            "tone": "warn",
        }
    elif active:
        preset_detail = _short_match_reason(source) if source else "Preset is detected."
        if discord_raw != "Connected":
            preset_detail = f"{preset_detail} Not shared yet."
        preset_card = {
            "value": preset_name,
            "detail": preset_detail,
            "tone": "accent",
        }
    else:
        preset_card = {
            "value": "None detected",
            "detail": _friendly_idle_reason(reason),
            "tone": "muted",
        }

    # --- Browser Helper ---
    if not live:
        browser_card = {
            "value": "Checking...",
            "detail": "Reading the current app status.",
            "tone": "muted",
        }
    elif bridge_error:
        browser_card = {
            "value": "Unavailable",
            "detail": bridge_error,
            "tone": "danger",
        }
    elif browser_connected:
        tab_word = "tab" if tabs == 1 else "tabs"
        browser_card = {
            "value": "Connected",
            "detail": f"{tabs} visible {tab_word}." if tabs else "Connected. No visible tabs.",
            "tone": "success",
        }
    else:
        browser_card = {
            "value": "Disconnected",
            "detail": "Optional helper for website presets.",
            "tone": "warn",
        }

    return {
        "activity": activity,
        "cards": {
            "discord": discord_card,
            "preset": preset_card,
            "browser": browser_card,
        },
        "paused": paused,
    }


def live_bar_content(status: dict, now: float | None = None) -> tuple[str, str]:
    """Compact one-line live status shown on every tab."""
    status = status or {}
    current_time = time.time() if now is None else float(now)
    live = bool(status.get("live"))
    paused = bool(status.get("paused"))
    discord = str(status.get("discord") or "Disconnected")
    preset = str(status.get("preset") or "None")
    active = preset not in ("", "None")
    timer = _timer_text(status.get("timer_start"), current_time) if active and not paused else ""

    if not live:
        return "Starting...", MUTED
    if paused:
        return "Paused  \u00b7  Presence cleared", WARN
    if discord == "Connected":
        state, fg = "Connected", SUCCESS if active else MUTED
    elif discord == "Ready":
        state, fg = "Discord ready", SUCCESS if active else MUTED
    elif discord == "Waiting for Discord":
        state, fg = "Waiting for Discord", WARN
    elif discord == "Reconnecting":
        state, fg = "Reconnecting", WARN
    else:
        state, fg = "Discord not connected", WARN

    if active:
        if discord == "Connected":
            text = f"{state}  \u00b7  Sharing {preset}"
        elif discord in ("Waiting for Discord", "Reconnecting"):
            text = f"{state}  \u00b7  {preset} ready"
        else:
            text = f"{state}  \u00b7  {preset} detected"
    else:
        text = f"{state}  \u00b7  Nothing shared"
    if timer:
        text += f"  \u00b7  {timer}"
    return text, fg



# --------------------------------------------------------------------------- app controller

PAGE_BUILDERS = {"overview": build_overview, "presets": build_presets, "helper": build_settings, "settings": build_settings}
FIELD_DRAFT_KEYS = {
    "name": "name",
    "details": "details",
    "state": "state",
    "application_id": "application_id",
    "art": "large_image",
    "exe": "app_path",
    "url": "website_url",
}
FIELD_PLACEHOLDERS = {
    "name": "Preset name",
    "details": "What are you doing?",
    "state": "Where are you?",
    "application_id": "Application ID",
    "art": "Artwork key or image URL",
    "exe": "e.g. Minecraft.exe",
    "url": "https://example.com/game",
}
EDITOR_FIELDS = ("name", "details", "state", "application_id", "art", "exe", "url")


def _detection_field(field: str) -> tuple[str, int] | None:
    name, _, index = field.partition(":")
    if name not in ("exe", "url") or (index and not index.isdecimal()):
        return None
    return ("app_paths" if name == "exe" else "website_urls"), (int(index) if index else 0)


def _draft_value(draft: dict, field: str) -> str:
    detection = _detection_field(field)
    if detection:
        key, index = detection
        values = draft.get(key, [])
        return str(values[index]) if index < len(values) else ""
    return str(draft.get(FIELD_DRAFT_KEYS[field]) or "")


def _write_draft(draft: dict, field: str, value: str) -> None:
    detection = _detection_field(field)
    if detection:
        key, index = detection
        values = list(draft.get(key, []))
        while len(values) <= index:
            values.append("")
        values[index] = value
        draft[key] = values
        if index == 0:
            draft["app_path" if key == "app_paths" else "website_url"] = value
    else:
        draft[FIELD_DRAFT_KEYS[field]] = value


def _editor_field(field: str) -> bool:
    return field in FIELD_DRAFT_KEYS or (":" in field and _detection_field(field) is not None)


SCROLL_STEP = 64
DIALOG_INNER_NAMES = ("howto", "helper", "uninstall", "delete", "error", "recovery")

TITLE_H = ui_pages.TITLE_H
FRAME_SUBCLASS_ID = 0x52504331
SWP_NOSIZE = 0x0001
SWP_NOMOVE = 0x0002
SWP_NOZORDER = 0x0004
SWP_NOACTIVATE = 0x0010
SWP_FRAMECHANGED = 0x0020
SWP_NOOWNERZORDER = 0x0200
WM_NCCALCSIZE = 0x0083
WM_NCHITTEST = 0x0084
HTCLIENT = 1
HTCAPTION = 2
HTLEFT = 10
HTRIGHT = 11
HTTOP = 12
HTTOPLEFT = 13
HTTOPRIGHT = 14
HTBOTTOM = 15
HTBOTTOMLEFT = 16
HTBOTTOMRIGHT = 17
_SUBCLASSPROC = ctypes.WINFUNCTYPE(ctypes.c_ssize_t, wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM)


def _message_box(text: str, title: str = paths.APP_NAME, error: bool = False, quiet: bool = False) -> None:
    """Show a native message box, or print only when running headless."""
    if quiet:
        print(f"[{title}] {text}", file=sys.stderr)
        return
    try:
        flags = 0x10 if error else 0x40
        ctypes.windll.user32.MessageBoxW(0, str(text), str(title), flags)
    except Exception:
        print(f"[{title}] {text}", file=sys.stderr)


def _dwm_attrs(hwnd: int, theme: str) -> None:
    """Dark/light native caption and rounded corners on Windows 11."""
    if not hwnd:
        return
    try:
        dwm = ctypes.windll.dwmapi
        dwm.DwmSetWindowAttribute.argtypes = [wintypes.HWND, wintypes.DWORD, ctypes.c_void_p, wintypes.DWORD]
        dwm.DwmSetWindowAttribute.restype = ctypes.c_long
        dark = 1 if theme == "dark" else 0
        if dark:
            cap, txt, border = 0x0019110F, 0x00F8F1EE, 0x0047312A
        else:
            cap, txt, border = 0x00FCF8F7, 0x00271915, 0x00ECDED9
        values = (
            (20, ctypes.c_int(dark)),
            (35, ctypes.c_uint(cap)),
            (36, ctypes.c_uint(txt)),
            (34, ctypes.c_uint(border)),
            (33, ctypes.c_int(2)),
        )
        for attr, value in values:
            try:
                dwm.DwmSetWindowAttribute(
                    wintypes.HWND(hwnd), wintypes.DWORD(attr), ctypes.byref(value), ctypes.sizeof(value)
                )
            except Exception:
                pass
    except Exception:
        pass


def _apply_round_region(win, w: int, h: int, radius: int = 18) -> None:
    """Clip an overrideredirect Toplevel to a rounded window region."""
    try:
        hwnd = int(ctypes.windll.user32.GetParent(wintypes.HWND(win.winfo_id())) or win.winfo_id())
        gdi = ctypes.windll.gdi32
        user = ctypes.windll.user32
        gdi.CreateRoundRectRgn.restype = wintypes.HRGN
        gdi.CreateRoundRectRgn.argtypes = [ctypes.c_int] * 6
        user.SetWindowRgn.argtypes = [wintypes.HWND, wintypes.HRGN, wintypes.BOOL]
        user.SetWindowRgn.restype = ctypes.c_int
        rgn = gdi.CreateRoundRectRgn(0, 0, int(w) + 1, int(h) + 1, radius * 2, radius * 2)
        if rgn:
            user.SetWindowRgn(wintypes.HWND(hwnd), rgn, True)
    except Exception:
        pass


class App:
    POLL_MS = 350
    TRAY_POLL_MS = 120

    def __init__(
        self,
        root: tk.Tk,
        data_dir: Path,
        pairing_key: str,
        settings: dict,
        service: RuntimeService,
        tray_enabled: bool = True,
        headless: bool = False,
        start_hidden: bool = False,
        recovery_events: list[dict] | None = None,
    ):
        self.root = root
        self.data_dir = Path(data_dir)
        self.pairing_key = pairing_key
        self.service = service
        self.headless = bool(headless)
        self._tray_enabled = bool(tray_enabled) and not self.headless
        self._start_hidden = bool(start_hidden)
        self.recovery_events = [dict(ev) for ev in (recovery_events or [])]
        self.last_crash: dict = {}
        self._unhandled_queue: queue.Queue = queue.Queue()
        self._handling_error = False

        self._quitting = False
        self._closed = False
        self._probe_ok = None
        self._redraw_pending = None
        self._poll_after = None
        self._tray_after = None
        self._tray = None
        self._tray_menu = None
        self._tray_menu_open = False
        self._tray_good = None
        self._tray_icon_dir = None
        self._update_timer_after = None
        self._bg_results: queue.Queue = queue.Queue()
        self._update_check_inflight = False
        self._update_download_inflight = False
        self._update_notified = ""

        self.settings = storage.normalize_settings(settings)
        self.settings_draft = dict(self.settings)
        self.settings_category = "general"
        self.theme = aurora.resolve_theme(self.settings.get("theme", "dark"))
        self.t = aurora.tokens(self.theme)
        self.update_state = {
            "status": "idle",
            "current": paths.VERSION,
            "version": "",
            "asset": "",
            "url": "",
            "size": 0,
            "digest": "",
            "error": "",
            "last_check": float(self.settings.get("last_update_check") or 0),
        }
        self._reconcile_startup()

        self.hover = None
        self.kb_focus = None
        self.entry_focus = None
        self.tooltip_visible = None
        self.mouse = (0, 0)
        self.scroll: dict = {}
        self.scroll_areas: list = []
        self._entry_rects: dict = {}
        self._entry_clip = None
        self._entry_widgets: dict = {}
        self._placeholder_active: dict = {}
        self._entry_syncing = False
        self.editor_error = ""
        self._detection_help_open = False
        self.current_view = "overview"
        self._dialog_depth = 0
        self.dialogs: dict = {}
        self.pending_delete = None
        self._frame_installed = False
        self._frame_cb = None
        self._frame_hwnd = 0
        self._user32 = None
        self._comctl32 = None
        self._title_scene = None

        self.presets = [copy.deepcopy(p) for p in service.presets()]
        self.selected_id = None
        self.draft: dict = {}
        self._draft_base: dict = {}
        self.status = service.snapshot() or {}
        self.now = time.time()
        self.toasts: list = []
        self._toast_seq = 0
        self._active_notify_name = None
        self._official_defaults = None
        self.art_dir = HERE / "assets" / "artwork" / "ui"
        self.scene = None
        self._canvas_image = None
        self._photo = None
        self._last_img = None
        self._scene_size = (0, 0)

        if self.presets:
            self._select_preset(str(self.presets[0]["id"]), initial=True)

        self._build_window()
        self._tk_exception_handler = applog.install_tk_exception_hook(self.root, self.post_unhandled)
        self._init_tray()
        try:
            self.root.update_idletasks()
        except Exception:
            pass
        self._install_frame_hook()
        self._redraw_now()
        self._schedule_poll()
        self._sync_update_timer()
        try:
            self.root.after(80, self._apply_dwm)
        except tk.TclError:
            pass
        if self._start_hidden and self._tray is not None:
            try:
                self.root.withdraw()
            except Exception:
                pass
        if self.recovery_events:
            self._announce_recovery()

    def _reconcile_startup(self) -> None:
        """Keep the sign-in entry on the current launcher command without touching it in tests."""
        if self.headless or not bool(self.settings.get("start_with_windows")):
            return
        try:
            if startup.startup_command() != startup.expected_startup_command():
                startup.set_startup(True)
        except Exception as exc:
            log.warning("Could not reconcile the Windows startup entry: %s", type(exc).__name__)

    def _announce_recovery(self) -> None:
        for event in self.recovery_events:
            log.warning(
                "Recovered damaged %s (backup: %s)",
                event.get("file", "config file"),
                event.get("backup") or "not available",
            )
        titles = {str(ev.get("kind")) for ev in self.recovery_events}
        title = "Settings recovered"
        if titles == {"presets"}:
            title = "Presets recovered"
        self.add_toast(
            "warn",
            title,
            "Damaged files were backed up and reset. See the recovery notice for details.",
        )
        if self.headless or self._quitting:
            return
        try:
            self.root.after(150, self._open_recovery_dialog)
        except tk.TclError:
            pass

    def _open_recovery_dialog(self) -> None:
        if self._quitting or self._closed or not self.recovery_events or self.dialogs:
            return
        self.open_dialog("recovery")

    # ------------------------------------------------------------------ unhandled errors

    def post_unhandled(self, source, exc_type, exc_value, exc_tb, text: str = "") -> None:
        """Thread-safe sink for logged unhandled exceptions (Tk calls, threads, main)."""
        self._unhandled_queue.put((source, exc_type, exc_value, exc_tb))

    def _drain_unhandled(self) -> None:
        while True:
            try:
                item = self._unhandled_queue.get_nowait()
            except queue.Empty:
                break
            source, exc_type, exc_value, exc_tb = item
            try:
                self._handle_unhandled(source, exc_type, exc_value, exc_tb)
            except Exception:
                log.exception("Could not surface an unhandled error")

    def _handle_unhandled(self, source, exc_type, exc_value, exc_tb) -> None:
        if self._closed or self._quitting:
            return
        type_name = getattr(exc_type, "__name__", str(exc_type))
        self.last_crash = {
            "source": str(source),
            "type": type_name,
            "log": str(applog.current_log_path() or ""),
        }
        log.error("Unhandled error surfaced (%s: %s)", source, type_name)
        try:
            self.add_toast("error", "Something went wrong", "Details were saved to the log.")
        except Exception:
            log.exception("Could not add the error toast")
        if self._tray is not None:
            try:
                self._tray.notify(paths.APP_NAME, "Something went wrong. Details were saved to the log.")
            except Exception:
                pass
        if not self.headless and not self._handling_error:
            self._handling_error = True
            try:
                self.open_dialog("error")
            except Exception:
                log.exception("Could not open the error dialog")
            finally:
                self._handling_error = False

    # ------------------------------------------------------------------ window

    def _build_window(self) -> None:
        root = self.root
        root.title(paths.APP_NAME)
        icon = HERE / "assets" / "icon.ico"
        if icon.is_file():
            try:
                root.iconbitmap(default=str(icon))
            except Exception:
                try:
                    root.iconbitmap(str(icon))
                except Exception:
                    pass
        root.configure(bg="#0a0c12")
        root.minsize(1180, 740)
        w, h = 1500, 860
        try:
            monitors = windowing.list_monitors()
            if not monitors:
                sw, sh = root.winfo_screenwidth(), root.winfo_screenheight()
                monitors = [windowing.Monitor(0, 0, sw, sh, True)]
            x, y, cw, ch = windowing.centered_rect(w, h, monitors, y_offset=-18)
            root.geometry(f"{cw}x{ch}+{x}+{y}")
        except Exception:
            root.geometry(f"{w}x{h}")
        self._apply_dwm()

        self.canvas = tk.Canvas(root, bd=0, highlightthickness=0, bg="#0a0c12", takefocus=1)
        self.canvas.pack(fill="both", expand=True)
        self.canvas.bind("<Configure>", self._on_configure)
        self.canvas.bind("<Motion>", self._on_motion)
        self.canvas.bind("<Button-1>", self._on_click)
        self.canvas.bind("<Button-3>", self._on_right_click)
        self.canvas.bind("<MouseWheel>", self._on_wheel)
        self.canvas.bind("<Leave>", self._on_leave)
        root.bind("<Key>", self._on_key)
        root.protocol("WM_DELETE_WINDOW", self.on_close)
        root.bind("<Unmap>", self._on_root_unmap)
        root.bind("<Map>", self._on_root_map)

    def _root_hwnd(self) -> int:
        try:
            user = ctypes.windll.user32
            user.GetParent.argtypes = [wintypes.HWND]
            user.GetParent.restype = wintypes.HWND
            hwnd = int(self.root.winfo_id())
            parent = int(user.GetParent(wintypes.HWND(hwnd)) or 0)
            return parent or hwnd
        except Exception:
            return 0

    def _on_root_map(self, event) -> None:
        if event.widget is not self.root or self._closed or self._quitting:
            return
        self._apply_dwm()
        try:
            self.root.after_idle(self._apply_dwm)
        except tk.TclError:
            pass

    def _apply_dwm(self) -> None:
        _dwm_attrs(self._root_hwnd(), self.theme)

    # ------------------------------------------------------------------ custom title bar frame hook

    def title_bar_height(self) -> int:
        return TITLE_H if self._frame_installed else 0

    def _install_frame_hook(self) -> None:
        """Remove the native caption while keeping WS_THICKFRAME for snap, shadow and resize."""
        self._frame_installed = False
        self._frame_cb = None
        self._frame_hwnd = 0
        if os.name != "nt":
            return
        try:
            hwnd = self._root_hwnd()
            if not hwnd:
                return
            user = ctypes.windll.user32
            comctl = ctypes.windll.comctl32
            user.IsZoomed.argtypes = [wintypes.HWND]
            user.IsZoomed.restype = wintypes.BOOL
            user.GetWindowRect.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.RECT)]
            user.GetWindowRect.restype = wintypes.BOOL
            user.GetSystemMetrics.argtypes = [ctypes.c_int]
            user.GetSystemMetrics.restype = ctypes.c_int
            user.SetWindowPos.argtypes = [wintypes.HWND, wintypes.HWND, ctypes.c_int, ctypes.c_int,
                                          ctypes.c_int, ctypes.c_int, wintypes.UINT]
            user.SetWindowPos.restype = wintypes.BOOL
            comctl.DefSubclassProc.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
            comctl.DefSubclassProc.restype = ctypes.c_ssize_t
            comctl.SetWindowSubclass.argtypes = [wintypes.HWND, _SUBCLASSPROC, ctypes.c_size_t, ctypes.c_size_t]
            comctl.SetWindowSubclass.restype = wintypes.BOOL
            comctl.RemoveWindowSubclass.argtypes = [wintypes.HWND, _SUBCLASSPROC, ctypes.c_size_t]
            comctl.RemoveWindowSubclass.restype = wintypes.BOOL
            self._user32 = user
            self._comctl32 = comctl
            app_ref = self

            def proc(h, m, wp, lp):
                return app_ref._frame_wndproc(h, m, wp, lp)

            cb = _SUBCLASSPROC(proc)
            ok = comctl.SetWindowSubclass(wintypes.HWND(hwnd), cb, ctypes.c_size_t(FRAME_SUBCLASS_ID), 0)
            if not ok:
                return
            self._frame_cb = cb
            self._frame_hwnd = hwnd
            self._frame_installed = True
            user.SetWindowPos(wintypes.HWND(hwnd), None, 0, 0, 0, 0,
                              SWP_FRAMECHANGED | SWP_NOMOVE | SWP_NOSIZE | SWP_NOZORDER | SWP_NOACTIVATE | SWP_NOOWNERZORDER)
        except Exception:
            self._frame_installed = False
            self._frame_cb = None

    def _uninstall_frame_hook(self) -> None:
        if not getattr(self, "_frame_installed", False):
            return
        try:
            self._comctl32.RemoveWindowSubclass(
                wintypes.HWND(self._frame_hwnd), self._frame_cb, ctypes.c_size_t(FRAME_SUBCLASS_ID)
            )
        except Exception:
            pass
        self._frame_installed = False
        self._frame_cb = None
        self._frame_hwnd = 0

    def _frame_wndproc(self, hwnd, msg, wparam, lparam):
        """WM_NCCALCSIZE claims the whole window as client; WM_NCHITTEST makes the strip draggable."""
        try:
            if msg == WM_NCCALCSIZE and wparam:
                if self._user32.IsZoomed(hwnd):
                    rc = ctypes.cast(lparam, ctypes.POINTER(wintypes.RECT)).contents
                    fx = self._user32.GetSystemMetrics(32) + self._user32.GetSystemMetrics(92)
                    fy = self._user32.GetSystemMetrics(33) + self._user32.GetSystemMetrics(92)
                    rc.left += fx
                    rc.right -= fx
                    rc.top += fy
                    rc.bottom -= fy
                return 0
            if msg == WM_NCHITTEST:
                x = ctypes.c_short(lparam & 0xFFFF).value
                y = ctypes.c_short((lparam >> 16) & 0xFFFF).value
                rc = wintypes.RECT()
                self._user32.GetWindowRect(hwnd, ctypes.byref(rc))
                if rc.left <= x < rc.right and rc.top <= y < rc.bottom:
                    if not self._user32.IsZoomed(hwnd):
                        fx = self._user32.GetSystemMetrics(32) + self._user32.GetSystemMetrics(92)
                        fy = self._user32.GetSystemMetrics(33) + self._user32.GetSystemMetrics(92)
                        on_left = x < rc.left + fx
                        on_right = x >= rc.right - fx
                        on_top = y < rc.top + fy
                        on_bottom = y >= rc.bottom - fy
                        if on_top and on_left:
                            return HTTOPLEFT
                        if on_top and on_right:
                            return HTTOPRIGHT
                        if on_bottom and on_left:
                            return HTBOTTOMLEFT
                        if on_bottom and on_right:
                            return HTBOTTOMRIGHT
                        if on_left:
                            return HTLEFT
                        if on_right:
                            return HTRIGHT
                        if on_top:
                            return HTTOP
                        if on_bottom:
                            return HTBOTTOM
                    th = self.title_bar_height()
                    if th > 0 and rc.top <= y < rc.top + th:
                        btn_x = rc.right - ui_pages.TITLE_BTN_W * 3
                        if x >= btn_x:
                            return HTCLIENT
                        return HTCAPTION
                    return HTCLIENT
                return HTCLIENT
        except Exception:
            pass
        try:
            return self._comctl32.DefSubclassProc(hwnd, msg, wparam, lparam)
        except Exception:
            return 0

    # ------------------------------------------------------------------ selection / drafts

    def _find_preset(self, pid) -> dict | None:
        for preset in self.presets:
            if str(preset.get("id")) == str(pid):
                return preset
        return None

    def selected_preset(self) -> dict | None:
        return self._find_preset(self.selected_id) if self.selected_id is not None else None

    def trigger_key(self, preset: dict) -> str:
        return preset_trigger_key(preset)

    def _select_preset(self, pid, *, initial: bool = False, keep_scroll: bool = False) -> None:
        preset = self._find_preset(pid)
        if preset is None:
            return
        same = str(self.selected_id) == str(preset.get("id"))
        kind = str(preset.get("kind", "custom"))
        self.selected_id = str(preset.get("id"))
        is_builtin = kind != "custom"
        integration = str(preset.get("integration") or ("default" if is_builtin else "custom")).strip().lower()
        if not is_builtin:
            integration = "custom"
        elif integration not in ("default", "custom"):
            integration = "default"
        source_type = str(preset.get("source_type") or "desktop").strip().lower()
        if source_type not in SOURCE_ORDER:
            source_type = "desktop"
        draft = {
            "name": str(preset.get("name") or ""),
            "details": str(preset.get("details") or ""),
            "state": str(preset.get("state") or ""),
            "application_id": str(preset.get("application_id") or ""),
            "large_image": str(preset.get("large_image") or ""),
            "app_path": str(preset.get("app_path") or ""),
            "website_url": str(preset.get("website_url") or ""),
            "app_paths": list(preset.get("app_paths") or [str(preset.get("app_path") or "")]),
            "website_urls": list(preset.get("website_urls") or [str(preset.get("website_url") or "")]),
            "enabled": bool(preset.get("enabled")),
            "source_type": source_type,
            "integration": integration,
        }
        self.draft = draft
        self._draft_base = copy.deepcopy(preset)
        self.editor_error = ""
        if not keep_scroll and not same and not initial:
            self.scroll["editor"] = 0.0
        if not initial:
            self.request_redraw()

    def official_integration(self, preset: dict | None) -> tuple[str, str]:
        """Official Application ID + artwork for built-in presets only; custom presets always use their own app."""
        kind = str((preset or {}).get("kind", "custom"))
        if kind == "custom":
            return "", ""
        if self._official_defaults is None:
            mapping: dict = {}
            try:
                raw = json.loads((HERE / "defaults" / "presets.json").read_text(encoding="utf-8-sig"))
                for item in raw.get("presets", []):
                    k = str(item.get("kind", ""))
                    if k and k != "custom" and k not in mapping:
                        mapping[k] = (str(item.get("application_id") or ""), str(item.get("large_image") or ""))
            except Exception:
                mapping = {}
            self._official_defaults = mapping
        return self._official_defaults.get(kind, ("", ""))

    def settings_dirty(self) -> bool:
        return dict(self.settings_draft) != dict(self.settings)

    # ------------------------------------------------------------------ toasts

    def add_toast(self, tone: str, title: str, message: str = "", ttl: float = 5.5) -> dict:
        self._toast_seq += 1
        now = time.time()
        self.toasts = [t for t in self.toasts if t.get("expires", 0) > now][-4:]
        toast = {"id": f"t{self._toast_seq}", "tone": tone, "title": title, "message": message, "expires": now + ttl}
        self.toasts.append(toast)
        self.request_redraw()
        return toast

    # ------------------------------------------------------------------ drawing

    def request_redraw(self) -> None:
        if self._closed or self._quitting:
            return
        if self._redraw_pending is not None:
            return
        try:
            self._redraw_pending = self.root.after_idle(self._redraw_now)
        except tk.TclError:
            self._redraw_pending = None

    def _on_configure(self, event) -> None:
        if event.widget is self.canvas and (int(event.width), int(event.height)) != self._scene_size:
            self.request_redraw()

    def _redraw_now(self) -> None:
        self._redraw_pending = None
        if self._closed or self._quitting:
            return
        try:
            w = int(self.canvas.winfo_width())
            h = int(self.canvas.winfo_height())
        except tk.TclError:
            return
        if w < 80 or h < 80:
            try:
                self._redraw_pending = self.root.after(20, self._redraw_now)
            except tk.TclError:
                self._redraw_pending = None
            return

        self._scene_size = (w, h)
        self.now = time.time()
        self.toasts = [t for t in self.toasts if t.get("expires", 0) > self.now]
        self._entry_rects = {}
        self._entry_clip = None
        self.scroll_areas = []
        self.tooltip_visible = None

        title_h = self.title_bar_height()
        page_h = max(60, h - title_h)
        saved_mouse = self.mouse
        self.scene = None
        self._title_scene = None
        try:
            builder = PAGE_BUILDERS.get(self.current_view, build_overview)
            if title_h:
                self.mouse = (saved_mouse[0], saved_mouse[1] - title_h)
            try:
                scene = builder(self, w, page_h)
                self.scene = scene
                if not self._dialog_depth:
                    ui_pages.draw_tooltip(scene, self, w, page_h)
            finally:
                self.mouse = saved_mouse
            img = scene.render()
            if img.mode != "RGB":
                img = img.convert("RGB")
            if title_h:
                self._merge_titlebar(scene, w, title_h)
                full = Image.new("RGB", (w, h), (10, 12, 20) if self.theme == "dark" else (242, 244, 251))
                full.paste(img, (0, title_h))
                tb = self._title_scene
                if tb is not None:
                    t_img = tb.render()
                    if t_img.mode != "RGBA":
                        t_img = t_img.convert("RGBA")
                    full.paste(t_img, (0, 0), t_img)
                    scene.hotspots.extend(tb.hotspots)
                img = full
            if self._dialog_depth:
                img = Image.blend(img, Image.new("RGB", img.size, (0, 0, 0)), 0.42)
            self._last_img = img
            self._photo = ImageTk.PhotoImage(img)
            if self._canvas_image is None:
                self._canvas_image = self.canvas.create_image(0, 0, anchor="nw", image=self._photo)
            else:
                self.canvas.itemconfig(self._canvas_image, image=self._photo)
        except Exception as exc:
            log.exception("Frame redraw failed")
            self.post_unhandled("redraw", type(exc), exc, exc.__traceback__)
        self._sync_entries()

    def _merge_titlebar(self, scene, w: int, title_h: int) -> None:
        """Shift page geometry into window coordinates and record the title bar scene."""
        for hs in scene.hotspots:
            hs.y += title_h
        for area in self.scroll_areas:
            area["y"] = area.get("y", 0) + title_h
        for key, rect in list(self._entry_rects.items()):
            self._entry_rects[key] = (rect[0], rect[1] + title_h, rect[2], rect[3], rect[4])
        if self._entry_clip is not None:
            cx, cy, cw, ch = self._entry_clip
            self._entry_clip = (cx, cy + title_h, cw, ch)
        self._title_scene = ui_pages.build_titlebar(self, w)

    # ------------------------------------------------------------------ entries

    def _entry_colors(self) -> dict:
        if self.theme == "light":
            return {"bg": "#ffffff", "fg": "#151927", "ph": "#8a90a6", "insert": "#5a3ce0",
                    "sel_bg": "#c9c0ff", "sel_fg": "#151927"}
        t = self.t
        return {"bg": t["input"], "fg": t["txt"], "ph": "#5c6182", "insert": t["en2"],
                "sel_bg": "#4b3cae", "sel_fg": "#ffffff"}

    def _set_entry_var(self, ent, text: str) -> None:
        self._entry_syncing = True
        try:
            if ent._var.get() != text:
                ent._var.set(text)
        finally:
            self._entry_syncing = False

    def _create_entry(self, field: str, rect) -> tk.Entry:
        c = self._entry_colors()
        _x, _y, _w, _h, mono = rect
        var = tk.StringVar(master=self.root)
        ent = tk.Entry(
            self.canvas,
            textvariable=var,
            relief="flat",
            bd=0,
            highlightthickness=0,
            bg=c["bg"],
            fg=c["fg"],
            insertbackground=c["insert"],
            insertwidth=2,
            selectbackground=c["sel_bg"],
            selectforeground=c["sel_fg"],
            font=(("Consolas", -15) if mono else ("Segoe UI", -16)),
            exportselection=False,
        )
        ent._var = var
        ent._field = field
        ent._mono = bool(mono)
        var.trace_add("write", lambda *_a, f=field: self._on_entry_write(f))
        ent.bind("<FocusIn>", lambda _e, f=field: self._on_entry_focus_in(f))
        ent.bind("<FocusOut>", lambda _e, f=field: self._on_entry_focus_out(f))
        return ent

    def _set_entry_display(self, field: str, text: str) -> None:
        ent = self._entry_widgets.get(field)
        if ent is None:
            return
        c = self._entry_colors()
        if text == "" and self.entry_focus != field:
            self._placeholder_active[field] = True
            self._set_entry_var(ent, FIELD_PLACEHOLDERS.get(field.split(":")[0], ""))
            ent.configure(fg=c["ph"])
        else:
            self._placeholder_active[field] = False
            self._set_entry_var(ent, text)
            ent.configure(fg=c["fg"])

    def _sync_entries(self) -> None:
        clip = self._entry_clip
        desired: dict = {}
        for field, rect in self._entry_rects.items():
            if not _editor_field(field):
                continue
            x, y, w, h, _mono = rect
            if clip is not None:
                cx, cy, cw, ch = clip
                if x < cx - 1 or y < cy - 1 or x + w > cx + cw + 1 or y + h > cy + ch + 1:
                    continue
            desired[field] = rect

        for field, ent in list(self._entry_widgets.items()):
            if field in desired:
                continue
            if self.entry_focus == field:
                self.entry_focus = None
                try:
                    self.canvas.focus_set()
                except tk.TclError:
                    pass
            try:
                ent.destroy()
            except tk.TclError:
                pass
            self._entry_widgets.pop(field, None)
            self._placeholder_active.pop(field, None)

        colors = self._entry_colors()
        for field, rect in desired.items():
            x, y, w, h, mono = rect
            ent = self._entry_widgets.get(field)
            if ent is None:
                ent = self._create_entry(field, rect)
                self._entry_widgets[field] = ent
            try:
                ent.configure(bg=colors["bg"], insertbackground=colors["insert"],
                              selectbackground=colors["sel_bg"], selectforeground=colors["sel_fg"])
                ent.place(x=int(x) + 12, y=int(y) + 3, width=max(24, int(w) - 24), height=max(20, int(h) - 6))
                ent.lift()
            except tk.TclError:
                continue
            val = _draft_value(self.draft, field)
            if self.entry_focus == field:
                if self._placeholder_active.get(field):
                    self._placeholder_active[field] = False
                    self._set_entry_var(ent, "")
                ent.configure(fg=colors["fg"])
            else:
                self._set_entry_display(field, val)

    def set_entry_value(self, field: str, text) -> bool:
        """Programmatically set an editor field (used by the UI probe and tests)."""
        if not _editor_field(field):
            return False
        value = "" if text is None else str(text)
        _write_draft(self.draft, field, value)
        ent = self._entry_widgets.get(field)
        if ent is not None:
            self._set_entry_display(field, value)
        if self.editor_error:
            self.editor_error = ""
        self.request_redraw()
        return True

    def _on_entry_write(self, field: str) -> None:
        if self._entry_syncing or self._placeholder_active.get(field):
            return
        ent = self._entry_widgets.get(field)
        if ent is None or not _editor_field(field):
            return
        val = ent._var.get()
        if _draft_value(self.draft, field) == val:
            return
        _write_draft(self.draft, field, val)
        if self.editor_error:
            self.editor_error = ""
        self.request_redraw()

    def _on_entry_focus_in(self, field: str) -> None:
        ent = self._entry_widgets.get(field)
        if ent is None:
            return
        self.entry_focus = field
        self.kb_focus = None
        if self._placeholder_active.get(field):
            self._placeholder_active[field] = False
            self._set_entry_var(ent, "")
        try:
            ent.configure(fg=self._entry_colors()["fg"])
        except tk.TclError:
            pass
        self.request_redraw()

    def _on_entry_focus_out(self, field: str) -> None:
        if self.entry_focus == field:
            self.entry_focus = None
        ent = self._entry_widgets.get(field)
        if ent is None:
            return
        try:
            if ent._var.get() == "":
                self._placeholder_active[field] = True
                self._set_entry_var(ent, FIELD_PLACEHOLDERS.get(field.split(":")[0], ""))
                ent.configure(fg=self._entry_colors()["ph"])
            else:
                ent.configure(fg=self._entry_colors()["fg"])
        except tk.TclError:
            pass
        self.request_redraw()

    # ------------------------------------------------------------------ pointer events

    def _on_motion(self, event) -> None:
        self.mouse = (int(event.x), int(event.y))
        if self._dialog_depth:
            return
        self._update_hover(self.mouse[0], self.mouse[1])

    def _update_hover(self, x: int, y: int) -> None:
        if self._dialog_depth or self.scene is None:
            return
        hs = self.scene.hit(x, y)
        hid = hs.id if hs is not None else None
        tip = hs.tooltip if (hs is not None and hs.tooltip) else None
        changed = False
        if hid != self.hover:
            self.hover = hid
            changed = True
            try:
                is_title_btn = hid in ("title-min", "title-max", "title-close")
                self.canvas.configure(cursor="hand2" if hs is not None and not is_title_btn else "")
            except tk.TclError:
                pass
        if tip or self.tooltip_visible:
            changed = True
        if changed:
            self.request_redraw()

    def _on_leave(self, _event=None) -> None:
        self.mouse = (0, 0)
        if self._dialog_depth:
            return
        if self.hover is not None or self.tooltip_visible:
            self.hover = None
            try:
                self.canvas.configure(cursor="")
            except tk.TclError:
                pass
            self.request_redraw()

    def _on_click(self, event) -> None:
        if self._dialog_depth:
            return
        try:
            self.canvas.focus_set()
        except tk.TclError:
            pass
        self._on_click_xy(event.x, event.y)

    def _on_click_xy(self, x: int, y: int) -> bool:
        if self._dialog_depth or self.scene is None:
            return False
        hs = self.scene.hit(x, y)
        if hs is None:
            return False
        self.perform(hs.id, hs.data)
        return True

    def _on_right_click(self, event) -> None:
        if self._dialog_depth:
            return
        try:
            self.canvas.focus_set()
        except tk.TclError:
            pass
        self._on_right_click_xy(event.x, event.y)

    def _on_right_click_xy(self, x: int, y: int) -> bool:
        if self._dialog_depth or self.scene is None:
            return False
        hs = self.scene.hit(x, y)
        if hs is None:
            return False
        hid = hs.id
        if hid.startswith(("preset-card:", "ov-row:", "preset-delete:")):
            pid = hs.data.get("id") if isinstance(hs.data, dict) and hs.data.get("id") else hid.split(":", 1)[1]
            self._request_delete_preset(pid)
            return True
        return False

    def click_hotspot(self, hid: str) -> bool:
        if self.scene is None:
            return False
        hs = self.scene.hotspot_by_id(hid)
        if hs is None:
            return False
        self.perform(hs.id, hs.data)
        return True

    def _on_wheel(self, event):
        if self._dialog_depth:
            return "break"
        if not event.delta:
            return "break"
        x, y = self.mouse
        direction = 1 if event.delta > 0 else -1
        for area in self.scroll_areas:
            ax, ay, aw, ah = area.get("x", 0), area.get("y", 0), area.get("w", 0), area.get("h", 0)
            if ax <= x <= ax + aw and ay <= y <= ay + ah:
                cur = float(self.scroll.get(area["id"], 0.0))
                max_off = area.get("max_off")
                if max_off is None:
                    max_off = max(0.0, float(area.get("content", 0.0)) - float(area.get("viewport", 0.0)))
                new = max(0.0, min(float(max_off), cur - direction * SCROLL_STEP))
                if abs(new - cur) > 0.01:
                    self.scroll[area["id"]] = new
                    self.request_redraw()
                break
        return "break"

    # ------------------------------------------------------------------ keyboard

    def _focus_tokens(self) -> list:
        tokens = []
        if self.scene is not None:
            for hs in self.scene.hotspots:
                if hs.focus:
                    tokens.append(("hs", hs.id))
        for field in EDITOR_FIELDS:
            if field in self._entry_widgets:
                tokens.append(("entry", field))
        return tokens

    def _focus_canvas(self) -> None:
        try:
            self.canvas.focus_set()
        except tk.TclError:
            pass

    def _cycle_focus(self, back: bool = False) -> None:
        tokens = self._focus_tokens()
        if not tokens:
            return
        cur = ("hs", self.kb_focus) if self.kb_focus else (("entry", self.entry_focus) if self.entry_focus else None)
        try:
            idx = tokens.index(cur)
        except ValueError:
            idx = -1
        idx = (idx - 1) if back else (idx + 1)
        idx %= len(tokens)
        kind, key = tokens[idx]
        if kind == "hs":
            self._focus_canvas()
            self.kb_focus = key
            self.entry_focus = None
            self.request_redraw()
        else:
            self.kb_focus = None
            self.entry_focus = key
            ent = self._entry_widgets.get(key)
            if ent is not None:
                try:
                    ent.focus_set()
                    ent.icursor("end")
                except tk.TclError:
                    pass
            self.request_redraw()

    def _on_key(self, event):
        if self._closed or self._quitting or self._dialog_depth:
            return None
        widget = event.widget
        is_entry = widget in self._entry_widgets.values()
        if is_entry:
            if event.keysym == "Return":
                if self.current_view == "presets":
                    self.perform("save-preset")
                    return "break"
                self._focus_canvas()
                return "break"
            if event.keysym == "Escape":
                self._focus_canvas()
                return "break"
            if event.keysym in ("Tab", "ISO_Left_Tab"):
                self._cycle_focus(back=event.keysym == "ISO_Left_Tab" or bool(event.state & 0x0001))
                return "break"
            return None
        if event.keysym == "Tab":
            self._cycle_focus(back=bool(event.state & 0x0001))
            return "break"
        if event.keysym in ("Return", "space") and self.kb_focus:
            hs = self.scene.hotspot_by_id(self.kb_focus) if self.scene is not None else None
            if hs is not None and hs.focus:
                self.perform(hs.id, hs.data)
                return "break"
        if event.keysym == "Escape":
            if self.kb_focus:
                self.kb_focus = None
                self.request_redraw()
            return "break"
        return None

    # ------------------------------------------------------------------ actions

    def _draft_to_preset(self, sel: dict) -> dict:
        kind = str(sel.get("kind", "custom"))
        is_builtin = kind != "custom"
        draft = self.draft
        integration = str(draft.get("integration") or ("default" if is_builtin else "custom")).strip().lower()
        if not is_builtin:
            integration = "custom"
        elif integration not in ("default", "custom"):
            integration = "default"
        if integration == "default":
            app_id, art = self.official_integration(sel)
        else:
            app_id = str(draft.get("application_id") or "").strip()
            art = str(draft.get("large_image") or "").strip()
        preset = copy.deepcopy(sel)
        preset.update({
            "name": str(draft.get("name") or "").strip(),
            "details": str(draft.get("details") or ""),
            "state": str(draft.get("state") or ""),
            "enabled": bool(draft.get("enabled")),
            "application_id": app_id,
            "large_image": art,
            "source_type": str(draft.get("source_type") or "desktop").strip().lower(),
            "app_path": str(draft.get("app_path") or "").strip(),
            "website_url": str(draft.get("website_url") or "").strip(),
            "app_paths": [str(value).strip() for value in draft.get("app_paths", [draft.get("app_path", "")])],
            "website_urls": [str(value).strip() for value in draft.get("website_urls", [draft.get("website_url", "")])],
            "integration": integration if is_builtin else "custom",
        })
        if not is_builtin:
            preset["kind"] = "custom"
        return preset

    def _move_preset(self, pid: str, delta: int) -> None:
        idx = next((i for i, p in enumerate(self.presets) if str(p.get("id")) == str(pid)), None)
        if idx is None:
            return
        other = idx + delta
        if other < 0 or other >= len(self.presets):
            return
        items = [copy.deepcopy(p) for p in self.presets]
        items[idx], items[other] = items[other], items[idx]
        try:
            cleaned = storage.save_presets(self.data_dir, items)
        except ValidationError as exc:
            self.add_toast("error", "Could not reorder presets", str(exc).split("\n")[0])
            self.request_redraw()
            return
        except Exception as exc:
            self.add_toast("error", "Could not reorder presets", str(exc))
            self.request_redraw()
            return
        self.presets = cleaned
        self.service.set_presets(cleaned)
        moved = next((p for p in cleaned if str(p.get("id")) == str(pid)), None)
        name = str((moved or {}).get("name") or "Preset")
        self.add_toast("info", "Order updated", f"{name} moved {'up' if delta < 0 else 'down'}.")
        self.request_redraw()

    def _request_delete_preset(self, pid) -> None:
        preset = self._find_preset(pid)
        if preset is None:
            return
        self.pending_delete = {
            "id": str(preset.get("id")),
            "name": str(preset.get("name") or "Preset"),
            "builtin": str(preset.get("kind", "custom")) != "custom",
        }
        self.hover = None
        self.kb_focus = None
        self.tooltip_visible = None
        self.open_dialog("delete")

    def _confirm_delete_preset(self) -> None:
        pending = dict(self.pending_delete or {})
        pid = str(pending.get("id") or "")
        self.close_dialog(redraw=False)
        if not pid:
            self.request_redraw()
            return
        preset = self._find_preset(pid)
        if preset is None:
            self.request_redraw()
            return
        before = list(self.presets)
        idx = next((i for i, p in enumerate(before) if str(p.get("id")) == pid), 0)
        remaining = [copy.deepcopy(p) for p in before if str(p.get("id")) != pid]
        try:
            cleaned = storage.save_presets(self.data_dir, remaining)
        except ValidationError as exc:
            self.add_toast("error", "Could not delete preset", str(exc).split("\n")[0])
            self.request_redraw()
            return
        except Exception as exc:
            self.add_toast("error", "Could not delete preset", str(exc))
            self.request_redraw()
            return
        was_selected = str(self.selected_id) == pid
        self.presets = cleaned
        try:
            self.service.set_presets(cleaned)
        except Exception:
            pass
        if was_selected:
            if cleaned:
                pick = cleaned[min(max(idx, 0), len(cleaned) - 1)]
                self.selected_id = None
                self._select_preset(str(pick.get("id")), initial=True)
            else:
                self.selected_id = None
                self.draft = {}
                self._draft_base = {}
            self.scroll["editor"] = 0.0
        name = str(preset.get("name") or "Preset")
        self.add_toast("success", "Preset deleted", f"{name} was removed from your presets.")
        self.request_redraw()

    def _restore_default_presets(self) -> list[str]:
        """Put missing bundled built-in presets back, keeping surviving presets and edits.

        Returns the names of the presets that were restored (empty when none were missing).
        """
        defaults = [p for p in storage.load_default_presets() if str(p.get("kind", "custom")) != "custom"]
        if not defaults:
            return []
        builtin_kinds = {str(d.get("kind")) for d in defaults}
        existing = [copy.deepcopy(p) for p in self.presets]
        matched: set[int] = set()
        restored: list[str] = []
        ordered: list[dict] = []
        for default in defaults:
            dkind = str(default.get("kind"))
            did = str(default.get("id"))
            found_idx = None
            for idx, preset in enumerate(existing):
                if idx in matched:
                    continue
                if str(preset.get("id")) == did or str(preset.get("kind")) == dkind:
                    found_idx = idx
                    break
            if found_idx is not None:
                matched.add(found_idx)
                ordered.append(existing[found_idx])
            else:
                restored.append(str(default.get("name") or did))
                ordered.append(copy.deepcopy(default))
        if not restored:
            return []
        survivors = [
            preset for idx, preset in enumerate(existing)
            if idx not in matched and str(preset.get("kind")) not in builtin_kinds
        ]
        candidates = ordered + survivors
        cleaned = storage.save_presets(self.data_dir, candidates)
        self.presets = cleaned
        try:
            self.service.set_presets(cleaned)
        except Exception:
            pass
        if self.selected_id is None and cleaned:
            self.selected_id = None
            self._select_preset(str(cleaned[0].get("id")), initial=True)
        return restored

    def _toggle_maximize(self) -> None:
        try:
            zoomed = str(self.root.state()) == "zoomed"
            self.root.state("normal" if zoomed else "zoomed")
        except tk.TclError:
            return
        self.hover = None
        self.request_redraw()

    def _paste_key(self) -> None:
        """Copy the pairing key to the clipboard. The key is never displayed or logged."""
        try:
            self.root.clipboard_clear()
            self.root.clipboard_append(self.pairing_key)
            self.root.update_idletasks()
        except Exception:
            self.add_toast("error", "Could not copy pairing key", "Try again from the Browser Helper dialog.")
            return
        self.add_toast("success", "Pairing key copied", "Paste it into the browser extension popup.")

    def _open_folder(self, path: Path) -> None:
        if self.headless:
            return
        try:
            if Path(path).exists():
                os.startfile(str(path))  # noqa: S606 - local folder
            else:
                self.add_toast("warn", "Folder not found", str(path))
        except Exception as exc:
            log.warning("Could not open folder %s: %s", Path(path).name, type(exc).__name__)
            self.add_toast("error", "Could not open folder", str(exc))

    def _open_logs_folder(self) -> None:
        """Open the local diagnostic logs folder, creating it if needed."""
        folder = applog.logs_dir(self.data_dir)
        try:
            folder.mkdir(parents=True, exist_ok=True)
        except OSError as exc:
            log.warning("Could not create logs folder: %s", type(exc).__name__)
        log.info("Opening logs folder")
        self._open_folder(folder)

    def _uninstall_for_real(self) -> None:
        """Disable startup, remove this app's local data files, then quit (never the program folder)."""
        log.info("In-app uninstall requested")
        try:
            startup.set_startup(False)
        except Exception as exc:
            log.warning("Could not remove startup entry during uninstall: %s", type(exc).__name__)
        removed = 0
        try:
            if self.data_dir.is_dir():
                for child in list(self.data_dir.iterdir()):
                    try:
                        if child.is_dir() and not child.is_symlink():
                            shutil.rmtree(child, ignore_errors=True)
                        else:
                            child.unlink(missing_ok=True)
                        removed += 1
                    except OSError:
                        pass
        except OSError:
            pass
        self.quit_app()

    def _discard_then_redraw(self) -> None:
        self.settings_draft = dict(self.settings)
        self.request_redraw()

    def perform(self, action, data=None) -> None:
        if not action:
            return
        if action.startswith("nav:"):
            view = action.split(":", 1)[1]
            if view in PAGE_BUILDERS:
                self.current_view = view
                if view == "helper":
                    self.settings_category = "helper"
                elif view == "settings" and self.settings_category == "helper":
                    self.settings_category = "general"
                self.hover = None
                self.kb_focus = None
                self.tooltip_visible = None
                self._focus_canvas()
                self.request_redraw()
            return

        if action in ("open-howto", "open-howto-card"):
            self.open_dialog("howto")
            return
        if action == "open-helper":
            self.open_dialog("helper")
            return
        if action == "open-uninstall":
            self.open_dialog("uninstall")
            return
        if action == "title-min":
            try:
                self.root.iconify()
            except tk.TclError:
                pass
            return
        if action == "title-max":
            self._toggle_maximize()
            return
        if action == "title-close":
            self.on_close()
            return

        if action == "add-preset":
            new_id = "custom-" + uuid.uuid4().hex[:12]
            while self._find_preset(new_id) is not None:
                new_id = "custom-" + uuid.uuid4().hex[:12]
            preset = {
                "id": new_id,
                "name": "New Preset",
                "kind": "custom",
                "enabled": False,
                "source_type": "website",
                "app_path": "",
                "website_url": "",
                "details": "",
                "state": "",
                "application_id": "",
                "large_image": "",
                "small_image": "",
                "buttons": [],
                "integration": "custom",
            }
            self.presets.append(preset)
            self.current_view = "presets"
            self.hover = None
            self.kb_focus = None
            self._select_preset(new_id, keep_scroll=False)
            self.scroll["editor"] = 0.0
            self.add_toast("info", "Preset added", "Fill in the fields, then click Save.")
            self.request_redraw()
            return

        if action == "open-presets":
            self.current_view = "presets"
            self.hover = None
            self.kb_focus = None
            self.request_redraw()
            return

        if action.startswith("preset-card:") or action.startswith("ov-row:"):
            pid = data.get("id") if isinstance(data, dict) and data.get("id") else action.split(":", 1)[1]
            if action.startswith("ov-row:"):
                self.current_view = "presets"
                self.hover = None
                self.kb_focus = None
            self._select_preset(pid)
            return

        if action.startswith("ov-up:") or action.startswith("ov-down:"):
            pid = data.get("id") if isinstance(data, dict) and data.get("id") else action.split(":", 1)[1]
            self._move_preset(pid, -1 if action.startswith("ov-up:") else 1)
            return

        if action.startswith("preset-delete:"):
            pid = data.get("id") if isinstance(data, dict) and data.get("id") else action.split(":", 1)[1]
            self._request_delete_preset(pid)
            return

        if action == "toggle-enabled":
            self.draft["enabled"] = not bool(self.draft.get("enabled"))
            self.request_redraw()
            return

        if action.startswith("integration:"):
            value = action.split(":", 1)[1].lower()
            sel = self.selected_preset()
            is_builtin = sel is not None and str(sel.get("kind", "custom")) != "custom"
            if value in ("default", "custom") and is_builtin:
                self.draft["integration"] = value
                self.request_redraw()
            return

        if action.startswith("source:"):
            value = action.split(":", 1)[1].lower()
            if value in ("desktop", "website", "either"):
                self.draft["source_type"] = value
                self.request_redraw()
            return

        if action.startswith("add-detection:"):
            key = {"exe": "app_paths", "url": "website_urls"}.get(action.split(":", 1)[1])
            if key and len(self.draft.get(key, [])) < 12:
                self.draft[key] = list(self.draft.get(key, [""])) + [""]
                self.request_redraw()
            return

        if action.startswith("remove-detection:"):
            parts = action.split(":")
            if len(parts) == 3 and parts[2].isdecimal():
                key = {"exe": "app_paths", "url": "website_urls"}.get(parts[1])
                if key:
                    values = list(self.draft.get(key, [""]))
                    index = int(parts[2])
                    if len(values) > 1 and index < len(values):
                        values.pop(index)
                        self.draft[key] = values
                        self.draft["app_path" if key == "app_paths" else "website_url"] = values[0]
                        self.entry_focus = None
                        self.request_redraw()
            return

        if action == "browse-exe" or action.startswith("browse-exe:"):
            if self.headless:
                return
            try:
                chosen = filedialog.askopenfilename(
                    parent=self.root,
                    title="Choose the application executable",
                    filetypes=[("Applications", "*.exe"), ("All files", "*.*")],
                )
            except Exception:
                chosen = ""
            if chosen:
                path = str(chosen)
                field = "exe" if action == "browse-exe" else "exe:" + action.split(":", 1)[1]
                if not _editor_field(field):
                    return
                _write_draft(self.draft, field, path)
                ent = self._entry_widgets.get(field)
                if ent is not None:
                    self._set_entry_display(field, path)
                self.request_redraw()
            return

        if action == "toggle-detection-help":
            self._detection_help_open = not self._detection_help_open
            self.request_redraw()
            return

        if action == "save-preset":
            sel = self.selected_preset()
            if sel is None:
                return
            updated = self._draft_to_preset(sel)
            candidates = [updated if str(p.get("id")) == str(sel.get("id")) else p for p in self.presets]
            try:
                cleaned = storage.save_presets(self.data_dir, candidates)
            except ValidationError as exc:
                self.editor_error = str(exc)
                self.add_toast("error", "Preset not saved", "Fix the highlighted fields and save again.")
                self.request_redraw()
                return
            except Exception as exc:
                self.editor_error = f"Could not save presets: {exc}"
                self.add_toast("error", "Preset not saved", "The presets file could not be written.")
                self.request_redraw()
                return
            self.presets = cleaned
            try:
                self.service.set_presets(cleaned)
            except Exception:
                pass
            self.editor_error = ""
            self._select_preset(str(updated.get("id")), keep_scroll=True, initial=True)
            saved = self.selected_preset()
            name = str((saved or {}).get("name") or updated.get("name") or "Preset")
            self.add_toast("success", "Preset saved", f"{name} is ready.")
            self.request_redraw()
            return

        if action == "test-detection":
            selected = self.selected_preset()
            if self.current_view == "presets" and selected is not None:
                preset = self._draft_to_preset(selected)
            else:
                target = None
                active = str((self.status or {}).get("preset") or "None")
                if active not in ("", "None"):
                    target = next((p for p in self.presets if str(p.get("name")) == active), None)
                if target is None:
                    target = selected or (self.presets[0] if self.presets else None)
                if target is None:
                    self.add_toast("warn", "Nothing to test", "Add a preset first.")
                    return
                preset = copy.deepcopy(target)
            try:
                result = self.service.test_detection(preset)
            except ValidationError as exc:
                if self.current_view == "presets":
                    self.editor_error = str(exc)
                self.add_toast("error", "Detection test failed", "Check the highlighted fields and try again.")
                self.request_redraw()
                return
            except Exception as exc:
                self.add_toast("error", "Detection test failed", str(exc))
                self.request_redraw()
                return
            name = str(preset.get("name") or "Preset")
            if getattr(result, "matched", False):
                info = str(getattr(result, "source_label", "") or getattr(result, "reason", "") or "")
                message = f"{name}: {info}" if info else f"{name} matches right now."
                self.add_toast("success", "Detection matched", message)
            else:
                reason = str(getattr(result, "reason", "") or "")
                self.add_toast("warn", "No match right now", f"{name}: {reason}" if reason else f"{name} isn't active right now.")
            self.request_redraw()
            return

        if action == "footer-pause":
            try:
                paused = bool(self.service.paused())
                self.service.set_paused(not paused)
                if paused:
                    self.add_toast("info", "Sharing resumed", "Presence resumes with the next tick.")
                else:
                    self.add_toast("info", "Sharing paused", "Presence is cleared. Detection keeps running.")
            except Exception as exc:
                self.add_toast("error", "Could not change pause state", str(exc))
            self._refresh_status()
            self.request_redraw()
            return

        if action == "footer-retry":
            try:
                self.service.retry_discord_now()
                self.add_toast("info", "Retrying Discord", "The connection is tried again now.")
            except Exception as exc:
                self.add_toast("error", "Could not retry Discord", str(exc))
            self.request_redraw()
            return

        if action == "footer-quit":
            self.quit_app()
            return

        if action.startswith("toast-close:"):
            tid = action.split(":", 1)[1]
            self.toasts = [t for t in self.toasts if str(t.get("id")) != tid]
            self.request_redraw()
            return
        if action.startswith("toast:"):
            return

        if action.startswith("set:theme:"):
            value = action.split(":", 2)[2].lower()
            if value in storage.THEMES:
                self.settings_draft["theme"] = value
                self.request_redraw()
            return
        if action.startswith("set:"):
            key = action.split(":", 1)[1]
            if key in storage.BOOL_SETTINGS:
                self.settings_draft[key] = not bool(self.settings_draft.get(key))
                self.request_redraw()
            return
        if action.startswith("cat:"):
            key = action.split(":", 1)[1]
            if key in ui_pages.CATEGORY_SECTIONS:
                self.settings_category = key
                self.scroll["settings"] = 0.0
                self.request_redraw()
            return
        if action == "reset-settings":
            self.settings_draft = dict(storage.DEFAULT_SETTINGS)
            try:
                restored = self._restore_default_presets()
            except Exception as exc:
                first = str(exc).split("\n")[0]
                self.add_toast("error", "Default presets not restored", first)
            else:
                if restored:
                    noun = "preset" if len(restored) == 1 else "presets"
                    self.add_toast(
                        "info",
                        "Defaults restored in the draft",
                        f"Press Save Settings to apply them. Restored {noun}: {', '.join(restored)}.",
                    )
                else:
                    self.add_toast("info", "Defaults restored in the draft", "Press Save Settings to apply them.")
            self.request_redraw()
            return
        if action == "discard-settings":
            self._discard_then_redraw()
            return
        if action == "save-settings":
            prev_startup = bool(self.settings.get("start_with_windows"))
            try:
                cleaned = storage.save_settings(self.data_dir, self.settings_draft)
            except Exception as exc:
                self.add_toast("error", "Settings not saved", str(exc))
                self.request_redraw()
                return
            startup_error = ""
            if bool(cleaned["start_with_windows"]) != prev_startup and not self.headless:
                try:
                    startup.set_startup(bool(cleaned["start_with_windows"]))
                except Exception as exc:
                    startup_error = str(exc)
                    log.warning("Could not update the Windows startup entry: %s", type(exc).__name__)
            self.settings = cleaned
            self.settings_draft = dict(cleaned)
            try:
                self.service.set_settings(cleaned)
            except Exception:
                pass
            self._sync_update_timer()
            new_theme = aurora.resolve_theme(cleaned.get("theme", "dark"))
            if new_theme != self.theme:
                self.theme = new_theme
                self.t = aurora.tokens(new_theme)
                self._apply_dwm()
                try:
                    self.canvas.configure(bg="#0a0c12" if new_theme == "dark" else "#eef1f8")
                except tk.TclError:
                    pass
            if startup_error:
                self.add_toast("warn", "Settings saved; startup not changed", startup_error)
            else:
                self.add_toast("success", "Settings saved", "Changes are active now.")
            self.request_redraw()
            return
        if action == "check-updates":
            self.check_updates(manual=True)
            return
        if action == "update-now":
            self.start_update_download()
            return
        if action == "open-folder":
            self._open_folder(self.data_dir)
            return
        if action == "open-logs":
            self._open_logs_folder()
            return

        if action in ("dlg:close", "dlg:cancel"):
            self.close_dialog()
            return
        if action == "dlg:delete-confirm":
            self._confirm_delete_preset()
            return
        if action == "dlg:folder":
            self._open_folder(HERE / "extension")
            return
        if action == "dlg:logs":
            self._open_logs_folder()
            return
        if action == "dlg:data":
            self._open_folder(self.data_dir)
            return
        if action == "dlg:copy":
            self._paste_key()
            return
        if action == "dlg:portal":
            if not self.headless:
                try:
                    webbrowser.open(ui_dialogs.PORTAL_URL)
                except Exception:
                    pass
            return
        if action == "dlg:uninstall":
            if self.headless:
                self.close_dialog()
                return
            self.close_dialog(redraw=False)
            self._uninstall_for_real()
            return

    # ------------------------------------------------------------------ dialogs

    def open_dialog(self, name: str) -> "AuroraDialog | None":
        if self._quitting or name not in ui_dialogs.DIALOG_BUILDERS:
            return None
        pending = self.pending_delete if name == "delete" else None
        self.close_dialog(redraw=False)
        self.pending_delete = pending
        try:
            dlg = AuroraDialog(self, name)
        except Exception as exc:
            log.exception("Could not open dialog %s", name)
            self.pending_delete = None
            self.post_unhandled("dialog-open", type(exc), exc, exc.__traceback__)
            return None
        self.dialogs[name] = dlg
        self._dialog_depth = len(self.dialogs)
        try:
            dlg.refresh()
        except Exception as exc:
            log.exception("Could not refresh dialog %s", name)
            self.post_unhandled("dialog-refresh", type(exc), exc, exc.__traceback__)
        self.request_redraw()
        return dlg

    def close_dialog(self, name: str | None = None, *, redraw: bool = True) -> None:
        if not self.dialogs:
            self.pending_delete = None
            return
        if name is None:
            items = list(self.dialogs.items())
        else:
            items = [(name, self.dialogs[name])] if name in self.dialogs else []
        for key, dlg in items:
            try:
                dlg.close(notify=False)
            except Exception:
                pass
            self.dialogs.pop(key, None)
        self._dialog_depth = len(self.dialogs)
        self.pending_delete = None
        self.hover = None
        self.kb_focus = None
        self.tooltip_visible = None
        if redraw and not self._quitting:
            try:
                self.canvas.focus_set()
            except Exception:
                pass
            self.request_redraw()

    def _dialog_hover(self, hid: str | None) -> None:
        if self.hover != hid:
            self.hover = hid
            for dlg in self.dialogs.values():
                dlg.schedule_refresh()

    # ------------------------------------------------------------------ status / poll

    def _refresh_status(self):
        try:
            self.status = self.service.snapshot() or {}
        except Exception:
            pass
        self.now = time.time()
        return self.status

    def _status_signature(self):
        s = self.status or {}
        live = bool(s.get("live"))
        paused = bool(s.get("paused")) or str(s.get("discord") or "") == "Paused"
        active = str(s.get("preset") or "None") not in ("", "None")
        tick = int(self.now) if (live and active and not paused and s.get("timer_start")) else 0
        return (
            live, paused, str(s.get("discord") or ""), str(s.get("preset") or "None"), tick,
            str(s.get("matched_source") or ""), str(s.get("reason") or ""), str(s.get("bridge_error") or ""),
            bool(s.get("browser_connected")), int(s.get("tabs_count") or 0), str(s.get("publication_error") or ""),
        )

    def _schedule_poll(self) -> None:
        if self._quitting or self._closed:
            return
        try:
            self._poll_after = self.root.after(self.POLL_MS, self._poll)
        except tk.TclError:
            self._poll_after = None

    def _poll(self) -> None:
        self._poll_after = None
        if self._quitting or self._closed:
            return
        self._drain_unhandled()
        if self._quitting or self._closed:
            return
        self._drain_background()
        if self._quitting or self._closed:
            return
        before_sig = self._status_signature()
        before_toasts = [(t.get("id"), t.get("expires")) for t in self.toasts]
        before_theme_setting = self.settings.get("theme", "dark")
        self._refresh_status()
        status = self.status or {}

        # activation notification
        name = str(status.get("preset") or "None")
        live = bool(status.get("live"))
        paused = bool(status.get("paused")) or str(status.get("discord") or "") == "Paused"
        if live and not paused and name not in ("", "None"):
            if name != self._active_notify_name:
                if self.settings.get("notify_on_activate") and self._tray is not None:
                    try:
                        self._tray.notify(paths.APP_NAME, f"{name} is now active")
                    except Exception:
                        pass
                self._active_notify_name = name
        else:
            self._active_notify_name = None

        if self._tray is not None:
            try:
                good = bool(status.get("all_good"))
                if good != self._tray_good:
                    self._tray_good = good
                    self._tray.set_ready(good)
                self._tray.set_tooltip(str(status.get("tray_tooltip") or f"{paths.APP_NAME} - running"))
            except Exception:
                pass

        after_sig = self._status_signature()
        after_toasts = [(t.get("id"), t.get("expires")) for t in self.toasts if t.get("expires", 0) > self.now]
        if before_sig != after_sig or len(after_toasts) != len(before_toasts) or before_theme_setting != self.settings.get("theme", "dark"):
            if self.scene is not None:
                new_scene = None
                try:
                    new_scene = PAGE_BUILDERS.get(self.current_view, build_overview)(self, self.scene.w, self.scene.h)
                except Exception:
                    new_scene = None
                # Compare text content cheaply; redraw when visible status changed.
                old_texts = getattr(self.scene, "texts", [])
                if new_scene is None or new_scene.texts != old_texts or after_sig != before_sig and _sig_affects_visible(after_sig, before_sig):
                    self.request_redraw()
            else:
                self.request_redraw()

        for dlg in list(self.dialogs.values()):
            if dlg.name == "helper" and before_sig != after_sig:
                dlg.schedule_refresh()
        self._schedule_poll()

    # ------------------------------------------------------------------ updates

    def _sync_update_timer(self) -> None:
        """Arm one shot Tk timer for the next daily update check (no polling loop)."""
        if self._update_timer_after is not None:
            try:
                self.root.after_cancel(self._update_timer_after)
            except Exception:
                pass
            self._update_timer_after = None
        if self.headless or self._quitting or self._closed:
            return
        if not bool(self.settings.get("check_for_updates", True)):
            return
        if self._update_check_inflight:
            return
        now = time.time()
        last = float(self.settings.get("last_update_check") or 0)
        if updater.check_due(now, last, True):
            wait = 1.5
        else:
            wait = max(1.5, (last + updater.CHECK_INTERVAL_SECONDS) - now)
        delay_ms = int(min(wait * 1000.0, float(updater.CHECK_INTERVAL_SECONDS) * 1000.0))
        try:
            self._update_timer_after = self.root.after(max(1, delay_ms), self._auto_check_updates)
        except tk.TclError:
            self._update_timer_after = None

    def _auto_check_updates(self) -> None:
        self._update_timer_after = None
        if self.headless or self._quitting or self._closed:
            return
        if not bool(self.settings.get("check_for_updates", True)):
            return
        if self._update_check_inflight:
            return
        now = time.time()
        last = float(self.settings.get("last_update_check") or 0)
        if updater.check_due(now, last, True):
            self.check_updates(manual=False)
        else:
            self._sync_update_timer()

    def check_updates(self, manual: bool = False) -> None:
        """Check GitHub Releases in a short background thread. Never blocks the window."""
        if self._quitting or self._closed or self._update_check_inflight:
            return
        self._update_check_inflight = True
        self.update_state.update(status="checking", error="")
        log.debug("Checking for updates (%s)", "manual" if manual else "automatic")
        thread = threading.Thread(
            target=self._update_check_worker, args=(bool(manual),), name="update-check", daemon=True
        )
        thread.start()
        self.request_redraw()

    def _update_check_worker(self, manual: bool) -> None:
        result = None
        error = ""
        try:
            result = updater.fetch_latest_release(paths.VERSION)
        except Exception as exc:
            error = str(exc)[:160] or type(exc).__name__
            log.debug("Update check failed: %s: %s", type(exc).__name__, error)
        self._bg_results.put(("update-check", {"manual": bool(manual), "result": result, "error": error}))

    def _save_update_timestamp(self, now: float) -> None:
        stamp = int(now)
        self.settings["last_update_check"] = stamp
        self.settings_draft["last_update_check"] = stamp
        self.update_state["last_check"] = float(stamp)
        try:
            storage.save_settings(self.data_dir, self.settings)
        except Exception as exc:
            log.debug("Could not save the update check time: %s", type(exc).__name__)

    def _handle_update_check(self, payload: dict) -> None:
        self._update_check_inflight = False
        manual = bool(payload.get("manual"))
        self._save_update_timestamp(time.time())
        result = payload.get("result") or {}
        error = str(payload.get("error") or "")
        if error or not isinstance(result, dict):
            self.update_state.update(status="error", error="Could not check for updates. It will try again later.")
            self._sync_update_timer()
            self.request_redraw()
            return
        status = str(result.get("status") or "")
        if status == "available":
            version = str(result.get("version") or "")
            self.update_state.update(
                status="available",
                version=version,
                asset=str(result.get("asset") or ""),
                url=str(result.get("url") or ""),
                size=int(result.get("size") or 0),
                digest=str(result.get("digest") or ""),
                error="",
            )
            log.debug("Update available: %s", version)
            if version and version != self._update_notified:
                self._update_notified = version
                if self._tray is not None:
                    try:
                        self._tray.notify(paths.APP_NAME, f"Update {version} is available. Open Settings to install it.")
                    except Exception:
                        pass
                self.add_toast("info", "Update available", f"Custom Discord RPCs {version} is ready. Open Settings to update.")
        elif status == "up-to-date":
            self.update_state.update(status="up-to-date", version=paths.VERSION, error="")
            if manual:
                self.add_toast("success", "You're up to date", f"Custom Discord RPCs {paths.VERSION} is the latest version.")
        else:
            self.update_state.update(status="error", error="Could not check for updates. It will try again later.")
        self._sync_update_timer()
        self.request_redraw()

    def start_update_download(self) -> None:
        """Download and verify the installer for the offered update, then close and run it."""
        if self._quitting or self._closed or self._update_download_inflight:
            return
        state = self.update_state
        if state.get("status") != "available" or not state.get("url") or not state.get("version"):
            return
        try:
            updater.validate_download_url(str(state.get("url")), str(state.get("version")))
        except Exception as exc:
            log.debug("Refused update download: %s", str(exc)[:160])
            state.update(status="error", error="The update link did not pass its check. Nothing was installed.")
            self.request_redraw()
            return
        self._update_download_inflight = True
        state.update(status="downloading", error="")
        log.debug("Downloading update %s", state.get("version"))
        thread = threading.Thread(
            target=self._update_download_worker,
            args=(str(state.get("version")), str(state.get("url")), str(state.get("asset")),
                  int(state.get("size") or 0), str(state.get("digest") or "")),
            name="update-download",
            daemon=True,
        )
        thread.start()
        self.request_redraw()

    def _update_download_worker(self, version: str, url: str, asset: str, size: int, digest: str) -> None:
        folder = None
        try:
            folder = Path(tempfile.mkdtemp(prefix="CustomDiscordRPCs-update-"))
            path = updater.download_installer(
                url, folder, version, expected_name=asset or None, size=size, digest=digest
            )
            self._bg_results.put(("update-download", {"ok": True, "path": str(path), "folder": str(folder)}))
        except Exception as exc:
            if folder is not None:
                shutil.rmtree(folder, ignore_errors=True)
            message = str(exc)[:160] or type(exc).__name__
            log.debug("Update download failed: %s: %s", type(exc).__name__, message)
            self._bg_results.put(("update-download", {"ok": False, "error": message}))

    def _handle_update_download(self, payload: dict) -> None:
        self._update_download_inflight = False
        if payload.get("ok"):
            path = str(payload.get("path") or "")
            self.update_state.update(status="installing", error="")
            log.info("Update downloaded; closing to start the installer")
            self.quit_app(launch_after=path)
            return
        self.update_state.update(status="available", error="Update download failed. Nothing was installed. You can try again.")
        self.add_toast("warn", "Update failed", "Nothing was installed. You can try again.")
        self.request_redraw()

    def _drain_background(self) -> None:
        while True:
            try:
                kind, payload = self._bg_results.get_nowait()
            except queue.Empty:
                break
            try:
                if kind == "update-check":
                    self._handle_update_check(payload)
                elif kind == "update-download":
                    self._handle_update_download(payload)
            except Exception:
                log.exception("Could not handle a background result")

    # ------------------------------------------------------------------ tray

    def _init_tray(self) -> None:
        if not self._tray_enabled:
            return
        icon_path = HERE / "assets" / "icon.ico"
        ready_path = None
        try:
            self._tray_icon_dir = Path(tempfile.mkdtemp(prefix="custom-rpc-tray-"))
            ready_path = status_icon.build_green_icon(icon_path, self._tray_icon_dir / "icon-ready.ico")
        except Exception as exc:
            log.debug("Could not build the green tray icon: %s", type(exc).__name__)
            ready_path = None
        try:
            self._tray = tray.TrayIcon(
                icon_path=icon_path,
                tooltip=f"{paths.APP_NAME} \u2014 starting",
                ready_icon_path=ready_path,
            )
        except Exception:
            self._tray = None
            self._cleanup_tray_icon_dir()
            return
        self._schedule_tray_poll()

    def _cleanup_tray_icon_dir(self) -> None:
        folder = self._tray_icon_dir
        self._tray_icon_dir = None
        if folder:
            shutil.rmtree(folder, ignore_errors=True)

    def _schedule_tray_poll(self) -> None:
        if self._quitting or self._tray is None or self._tray_after is not None:
            return
        try:
            self._tray_after = self.root.after(self.TRAY_POLL_MS, self._tray_poll)
        except tk.TclError:
            self._tray_after = None

    def _tray_poll(self) -> None:
        self._tray_after = None
        if self._quitting or self._tray is None:
            return
        try:
            events = self._tray.poll()
        except Exception:
            events = []
        for event in events:
            kind, x, y = (list(event) + [0, 0, 0])[:3]
            if kind == "activate":
                log.info("Tray icon activated")
                self.restore_from_tray()
            elif kind == "menu":
                log.info("Tray menu opened")
                self._show_tray_menu(int(x), int(y))
        self._schedule_tray_poll()

    def _show_tray_menu(self, x: int, y: int) -> None:
        if self._tray_menu_open or self._quitting:
            return
        if self._tray_menu is None:
            t = self.t
            menu = tk.Menu(
                self.root, tearoff=0, bg="#141826" if self.theme == "dark" else "#ffffff",
                fg=t["txt"], activebackground=t["en"], activeforeground="#ffffff",
                disabledforeground=t["dim"], bd=0, relief="flat", font=("Segoe UI", 10),
            )
            menu.add_command(label=f"Open {paths.APP_NAME}", command=self.restore_from_tray)
            menu.add_command(label="Pause", command=self.perform_pause)
            menu.add_separator()
            menu.add_command(label="Quit", command=self.quit_app)
            self._tray_menu = menu
        try:
            paused = bool(self.service.paused())
        except Exception:
            paused = bool((self.status or {}).get("paused"))
        try:
            self._tray_menu.entryconfigure(1, label="Resume" if paused else "Pause")
        except tk.TclError:
            pass
        self._tray_menu_open = True
        try:
            self._tray_menu.tk_popup(int(x), int(y))
        except tk.TclError:
            pass
        finally:
            self._tray_menu_open = False
            try:
                self._tray_menu.grab_release()
            except tk.TclError:
                pass

    def perform_pause(self) -> None:
        self.perform("footer-pause")

    def _stop_tray(self) -> None:
        if self._tray_after is not None:
            try:
                self.root.after_cancel(self._tray_after)
            except Exception:
                pass
            self._tray_after = None
        if self._tray is not None:
            try:
                self._tray.stop()
            except Exception:
                pass
            self._tray = None
        self._cleanup_tray_icon_dir()

    def _on_root_unmap(self, event) -> None:
        if event.widget is not self.root or self._quitting or self._tray is None:
            return
        try:
            if self.root.state() == "iconic":
                self.root.after(15, self._finish_minimize_to_tray)
        except tk.TclError:
            pass

    def _finish_minimize_to_tray(self) -> None:
        if self._quitting or self._tray is None:
            return
        try:
            if self.root.state() == "iconic":
                self.root.withdraw()
        except tk.TclError:
            pass

    def hide_to_tray(self) -> None:
        if self._quitting:
            return
        if self._tray is None:
            self.quit_app()
            return
        self.close_dialog(redraw=False)
        try:
            self.root.withdraw()
        except tk.TclError:
            pass

    def restore_from_tray(self) -> None:
        if self._quitting:
            return
        try:
            self.root.deiconify()
            self.root.lift()
            self.root.focus_force()
        except tk.TclError:
            pass
        self.request_redraw()

    def on_close(self) -> None:
        if self._quitting:
            return
        close_to_tray = bool(self.settings.get("close_to_tray", True))
        if close_to_tray and self._tray is not None:
            self.hide_to_tray()
        else:
            self.quit_app()

    def quit_app(self, launch_after: str | None = None) -> None:
        if self._quitting:
            return
        self._quitting = True
        log.info("Application shutting down")
        self._closed = True
        self._stop_tray()
        self._uninstall_frame_hook()
        for dlg in list(self.dialogs.values()):
            try:
                dlg.close(notify=False)
            except Exception:
                pass
        self.dialogs.clear()
        self._dialog_depth = 0
        for after_id in (self._redraw_pending, self._poll_after, self._tray_after, self._update_timer_after):
            if after_id is not None:
                try:
                    self.root.after_cancel(after_id)
                except Exception:
                    pass
        self._redraw_pending = self._poll_after = self._tray_after = self._update_timer_after = None
        try:
            self.service.shutdown()
        except Exception:
            pass
        if launch_after:
            if updater.launch_installer(launch_after):
                log.info("Update installer started")
            else:
                log.warning("Could not start the update installer")
        try:
            self.root.quit()
        except Exception:
            pass
        try:
            self.root.destroy()
        except Exception:
            pass
        self._closed = True


def _sig_affects_visible(after, before) -> bool:
    """True when a status change can alter pixels (footer, cards, footer pill, helper dialog)."""
    return after != before


class AuroraDialog:
    """Borderless rounded Toplevel rendering a ui_dialogs scene with real hotspots."""

    def __init__(self, app: App, name: str):
        self.app = app
        self.name = name
        self.scene = None
        self.w = 0
        self.h = 0
        self.photo = None
        self._img_item = None
        self._closed = False
        self._pending = None

        self.win = tk.Toplevel(app.root)
        self.win.withdraw()
        self.win.overrideredirect(True)
        self.win.transient(app.root)
        self.win.configure(bg=self._bg_hex())
        if (HERE / "assets" / "icon.ico").is_file():
            try:
                self.win.iconbitmap(str(HERE / "assets" / "icon.ico"))
            except Exception:
                pass
        self.canvas = tk.Canvas(self.win, bd=0, highlightthickness=0, bg=self._bg_hex(), takefocus=1)
        self.canvas.pack(fill="both", expand=True)
        self.canvas.bind("<Button-1>", self._on_click)
        self.canvas.bind("<Motion>", self._on_motion)
        self.canvas.bind("<Leave>", self._on_leave)
        self.win.bind("<Key>", self._on_key)
        self.win.protocol("WM_DELETE_WINDOW", self.close)
        self.refresh()
        self._place()
        try:
            self.win.deiconify()
            self.win.update_idletasks()
            _apply_round_region(self.win, self.w, self.h, 20)
            self.win.grab_set()
            self.win.focus_force()
            self.canvas.focus_set()
        except Exception:
            pass
        app._dialog_depth = len(app.dialogs) + 1

    def _bg_hex(self) -> str:
        return "#0d1018" if self.app.theme == "dark" else "#f4f6fb"

    def _bg_rgb(self):
        return (13, 16, 24) if self.app.theme == "dark" else (244, 246, 251)

    def _place(self) -> None:
        try:
            root = self.app.root
            sw, sh = root.winfo_screenwidth(), root.winfo_screenheight()
            rx, ry = root.winfo_rootx(), root.winfo_rooty()
            rw, rh = root.winfo_width(), root.winfo_height()
            if rw < 100 or rh < 100 or root.state() == "withdrawn":
                rw, rh, rx, ry = 1500, 860, 0, 0
                x = (sw - self.w) // 2
                y = (sh - self.h) // 2
            else:
                x = rx + (rw - self.w) // 2
                y = ry + (rh - self.h) // 2
            monitors = windowing.list_monitors()
            if not monitors:
                monitors = [windowing.Monitor(0, 0, sw, sh, True)]
            x, y, cw, ch = windowing.clamp_rect(x, y, self.w, self.h, monitors)
            self.win.geometry(f"{cw}x{ch}+{x}+{y}")
        except Exception:
            self.win.geometry(f"{self.w}x{self.h}")

    def refresh(self) -> None:
        if self._closed:
            return
        scene = ui_dialogs.build_dialog(self.app, self.name)
        self.scene = scene
        self.w, self.h = int(scene.w), int(scene.h)
        img = scene.render()
        if img.mode == "RGBA":
            base = Image.new("RGBA", img.size, self._bg_rgb() + (255,))
            base.alpha_composite(img)
            img = base.convert("RGB")
        else:
            img = img.convert("RGB")
        self.photo = ImageTk.PhotoImage(img)
        if self._img_item is None:
            self._img_item = self.canvas.create_image(0, 0, anchor="nw", image=self.photo)
        else:
            self.canvas.itemconfigure(self._img_item, image=self.photo)
        self.canvas.configure(width=self.w, height=self.h)
        if self.win.winfo_ismapped():
            _apply_round_region(self.win, self.w, self.h, 20)

    def schedule_refresh(self) -> None:
        if self._closed or self._pending is not None:
            return
        try:
            self._pending = self.win.after_idle(self._refresh_now)
        except tk.TclError:
            self._pending = None

    def _refresh_now(self) -> None:
        self._pending = None
        if self._closed:
            return
        try:
            self.refresh()
        except Exception:
            pass

    def _hotspot_at(self, x: int, y: int):
        return self.scene.hit(x, y) if self.scene is not None else None

    def _on_motion(self, event) -> None:
        if self._closed:
            return
        hs = self._hotspot_at(int(event.x), int(event.y))
        hid = hs.id if hs is not None else None
        try:
            self.canvas.configure(cursor="hand2" if hs is not None else "")
        except tk.TclError:
            pass
        if self.app.hover != hid:
            self.app.hover = hid
            self.schedule_refresh()

    def _on_leave(self, _event=None) -> None:
        if self._closed:
            return
        if self.app.hover is not None:
            self.app.hover = None
            self.schedule_refresh()

    def _on_click(self, event) -> None:
        if self._closed or self.scene is None:
            return
        try:
            self.canvas.focus_set()
        except tk.TclError:
            pass
        hs = self._hotspot_at(int(event.x), int(event.y))
        if hs is not None:
            self.app.perform(hs.id, hs.data)

    def _focusable(self) -> list:
        if self.scene is None:
            return []
        return [hs.id for hs in self.scene.hotspots if hs.focus]

    def _on_key(self, event):
        if self._closed:
            return None
        if event.keysym == "Escape":
            self.close()
            return "break"
        if event.keysym == "Tab":
            ids = self._focusable()
            if not ids:
                return "break"
            back = bool(event.state & 0x0001)
            cur = self.app.kb_focus
            if cur in ids:
                idx = ids.index(cur)
                idx = (idx - 1 if back else idx + 1) % len(ids)
            else:
                idx = len(ids) - 1 if back else 0
            self.app.kb_focus = ids[idx]
            self.refresh()
            return "break"
        if event.keysym in ("Return", "space") and self.app.kb_focus and self.scene is not None:
            hs = self.scene.hotspot_by_id(self.app.kb_focus)
            if hs is not None and hs.focus:
                self.app.perform(hs.id, hs.data)
                return "break"
        return None

    def close(self, notify: bool = True) -> None:
        if self._closed:
            return
        self._closed = True
        if self._pending is not None:
            try:
                self.win.after_cancel(self._pending)
            except Exception:
                pass
            self._pending = None
        try:
            self.win.grab_release()
        except Exception:
            pass
        try:
            self.win.destroy()
        except Exception:
            pass
        if notify:
            self.app.dialogs.pop(self.name, None)
            self.app._dialog_depth = len(self.app.dialogs)
            self.app.hover = None
            self.app.kb_focus = None
            self.app.tooltip_visible = None
            try:
                self.app.canvas.focus_set()
            except Exception:
                pass
            if not self.app._quitting:
                self.app.request_redraw()


# --------------------------------------------------------------------------- live UI probe

def _start_live_probe(app: App, report_path: Path, hold_ms: int) -> None:
    """Drive the real App through every page and dialog against a temp data folder, then report."""
    checks: list = []
    errors: list = []
    key = app.pairing_key or ""
    temp_root = tempfile.mkdtemp(prefix="rpc-ui-probe-")

    def check(name: str, condition: bool, detail: str = "") -> bool:
        ok = bool(condition)
        entry = {"name": name, "ok": ok}
        if detail and not ok:
            entry["detail"] = str(detail)[:400]
        checks.append(entry)
        if not ok:
            errors.append(f"{name}: {detail or 'failed'}")
        return ok

    def pump() -> None:
        for _ in range(3):
            try:
                app.root.update_idletasks()
                app.root.update()
            except tk.TclError:
                break
        app._redraw_now()

    def scene_text() -> str:
        return "\n".join(getattr(app.scene, "texts", []) or [])

    def step(name, fn):
        try:
            fn()
        except Exception as exc:
            tb = traceback.format_exc()
            check(name, False, f"{type(exc).__name__}: {exc}")
            errors.append("traceback: " + tb.splitlines()[-1])

    try:
        # isolate from the real data folder
        probe_data = Path(temp_root) / "data"
        probe_data.mkdir(parents=True, exist_ok=True)
        try:
            presets = storage.save_presets(probe_data, [copy.deepcopy(p) for p in app.presets])
        except Exception:
            presets = storage.load_presets(probe_data)
        app.data_dir = probe_data
        app.presets = [copy.deepcopy(p) for p in presets]
        try:
            app.service.set_presets(app.presets)
        except Exception:
            pass
        app.settings = storage.normalize_settings(storage.DEFAULT_SETTINGS)
        app.settings_draft = dict(app.settings)
        app.theme = "dark"
        app.t = aurora.tokens("dark")
        app._apply_dwm()
        app.current_view = "overview"
        app.toasts = []
        app._detection_help_open = False
        if app.presets:
            app._select_preset(str(app.presets[0]["id"]), initial=True)
        pump()

        # 1. overview
        def t_overview():
            app.perform("nav:overview")
            pump()
            text = scene_text()
            hids = {hs.id for hs in app.scene.hotspots}
            check("overview_renders", app._photo is not None and app._last_img is not None and app._last_img.size[0] >= 1000)
            check("overview_text", "Overview" in text and "PRESETS AT A GLANCE" in text)
            check("overview_hotspots", {"nav:presets", "nav:settings", "add-preset", "open-howto-card"} <= hids)
            row_hids = [h for h in hids if h.startswith("ov-row:")]
            check("overview_rows", len(row_hids) == len(app.presets) and len(row_hids) > 0)
            up_hids = [h for h in hids if h.startswith("ov-up:") or h.startswith("ov-down:")]
            check("overview_reorder_handles", len(up_hids) >= 1)
        step("overview", t_overview)

        # 1b. custom title bar: centered title, window controls, maximize/restore
        def t_titlebar():
            app.perform("nav:overview")
            pump()
            tb = getattr(app, "_title_scene", None)
            check("titlebar_installed", bool(getattr(app, "_frame_installed", False)))
            cw, ch = app.canvas.winfo_width(), app.canvas.winfo_height()
            check("titlebar_rendered", tb is not None and app._last_img is not None and app._last_img.size == (cw, ch),
                  f"img={getattr(app._last_img, 'size', None)} canvas={cw}x{ch}")
            th = app.title_bar_height()
            check("titlebar_height", th == ui_pages.TITLE_H and th > 0 and app.scene is not None and app.scene.h == ch - th,
                  f"th={th} scene_h={getattr(app.scene, 'h', None)} canvas_h={ch}")
            if tb is not None:
                check("titlebar_title", ui_pages.TITLE_TEXT in tb.texts and "Custom Discord RPCs" in tb.texts)
                center_x = getattr(tb, "title_center_x", None)
                check("titlebar_centered_title", center_x is not None and abs(float(center_x) - tb.w / 2.0) <= 0.5,
                      f"center={center_x} w={tb.w}")
                ths = {hs.id: hs for hs in tb.hotspots}
                check("titlebar_controls", {"title-min", "title-max", "title-close"} <= set(ths))
                if "title-close" in ths:
                    close_hs = ths["title-close"]
                    check("titlebar_controls_right", close_hs.x + close_hs.w == tb.w and close_hs.y == 0 and close_hs.h == th)
                live = {hs.id: hs for hs in app.scene.hotspots}
                check("titlebar_hotspots_live", {"title-min", "title-max", "title-close"} <= set(live)
                      and live["title-close"].y == 0 and live["title-close"].x + live["title-close"].w == tb.w)
                nav = live.get("nav:overview")
                check("titlebar_page_shifted", nav is not None and nav.y >= th)
            app.perform("title-max")
            for _ in range(5):
                try:
                    app.root.update_idletasks()
                    app.root.update()
                except tk.TclError:
                    break
            pump()
            check("titlebar_maximize", str(app.root.state()) == "zoomed")
            check("titlebar_maximized_renders", getattr(app, "_title_scene", None) is not None and app._last_img is not None
                  and app._last_img.size == (app.canvas.winfo_width(), app.canvas.winfo_height()))
            app.perform("title-max")
            for _ in range(5):
                try:
                    app.root.update_idletasks()
                    app.root.update()
                except tk.TclError:
                    break
            pump()
            check("titlebar_restore", str(app.root.state()) == "normal" and app._last_img is not None
                  and app._last_img.size == (app.canvas.winfo_width(), app.canvas.winfo_height()))
        step("titlebar", t_titlebar)

        # 2. presets page
        def t_presets():
            app.perform("nav:presets")
            pump()
            text = scene_text()
            hids = {hs.id for hs in app.scene.hotspots}
            check("presets_renders", app._photo is not None and app.scene is not None and app.scene.w >= 1000)
            check("presets_text", "Presets" in text and "Edit Preset" in text and "Discord Integration" in text)
            check("presets_hotspots", {"add-preset", "save-preset", "test-detection", "toggle-enabled", "integration:default",
                                       "integration:custom"} <= hids)
            card_hids = [h for h in hids if h.startswith("preset-card:")]
            check("preset_cards", len(card_hids) == len(app.presets) or len(card_hids) > 0,
                  f"cards={len(card_hids)} presets={len(app.presets)}")
            for field in ("name", "details", "state"):
                check(f"entry_{field}", field in app._entry_widgets and field in app._entry_rects)
            check("entry_values", app._entry_widgets["name"]._var.get() == app.draft.get("name") if "name" in app._entry_widgets else False)
            check("locked_default_fields_hidden", "application_id" not in app._entry_widgets and "art" not in app._entry_widgets)
            check("builtin_detection_editable", "url" in app._entry_widgets
                  and {"source:desktop", "source:website", "source:either"} <= hids)
        step("presets", t_presets)

        # 3. select another preset card
        def t_select():
            target = next((p for p in app.presets if p.get("kind") == "roblox_lyre"), None)
            if target is None:
                target = next((p for p in app.presets if str(p.get("id")) != str(app.selected_id)), app.presets[0])
            app.perform(f"preset-card:{target['id']}", {"id": target["id"]})
            pump()
            check("preset_select", str(app.selected_id) == str(target["id"]) and app.draft.get("name") == target.get("name"))
            check("preset_select_text", str(target.get("name")) in scene_text())
        step("preset_select", t_select)

        # 4. add preset
        new_id = {"value": None}

        def t_add():
            before = {str(p.get("id")) for p in app.presets}
            app.perform("add-preset")
            pump()
            added = [p for p in app.presets if str(p.get("id")) not in before]
            check("add_preset_added", len(added) == 1 and str(added[0].get("id", "")).startswith("custom-"))
            if added:
                new_id["value"] = str(added[0]["id"])
                check("add_preset_defaults", added[0].get("enabled") is False and added[0].get("kind") == "custom"
                      and added[0].get("source_type") == "website" and added[0].get("integration") == "custom")
                check("add_preset_selected", str(app.selected_id) == str(added[0]["id"]) and app.current_view == "presets")
            check("add_preset_entries", {"name", "details", "state", "url"} <= set(app._entry_widgets.keys()))
            check("add_preset_no_exe_entry", "exe" not in app._entry_widgets)
        step("add_preset", t_add)

        # 5. invalid save
        def t_save_invalid():
            app.set_entry_value("name", "")
            app.set_entry_value("url", "not a website")
            pump()
            check("entry_set_updates_draft", app.draft.get("name") == "" and app.draft.get("website_url") == "not a website")
            app.perform("save-preset")
            pump()
            check("save_invalid_message", bool(app.editor_error) and "Display name" in app.editor_error)
            check("save_invalid_toast", any(t.get("tone") == "error" for t in app.toasts))
            persisted = storage.load_presets(app.data_dir)
            check("save_invalid_not_persisted", all(str(p.get("id")) != new_id["value"] for p in persisted))
            check("save_invalid_error_banner", "Display name is required" in scene_text())
        step("save_invalid", t_save_invalid)

        # 6. valid save
        def t_save_valid():
            app.set_entry_value("name", "Probe Saved Preset")
            app.set_entry_value("url", "https://example.com/probe")
            app.set_entry_value("details", "Testing the probe")
            pump()
            check("entry_error_cleared_by_edit", app.editor_error == "")
            app.perform("save-preset")
            pump()
            check("save_valid_clean", app.editor_error == "")
            saved = app._find_preset(new_id["value"])
            check("save_valid_preset", saved is not None and saved.get("name") == "Probe Saved Preset"
                  and saved.get("website_url") == "https://example.com/probe" and saved.get("details") == "Testing the probe")
            persisted = storage.load_presets(app.data_dir)
            match = next((p for p in persisted if str(p.get("id")) == new_id["value"]), None)
            check("save_valid_persisted", match is not None and match.get("name") == "Probe Saved Preset")
            check("save_valid_toast", any(t.get("tone") == "success" and "saved" in str(t.get("title", "")).lower() for t in app.toasts))
            check("service_received_presets", any(str(p.get("id")) == new_id["value"] for p in app.service.presets()))
        step("save_valid", t_save_valid)

        # 7. toggle enabled
        def t_toggle_enabled():
            before = bool(app.draft.get("enabled"))
            app.perform("toggle-enabled")
            pump()
            check("toggle_enabled_draft", bool(app.draft.get("enabled")) == (not before))
            app.perform("toggle-enabled")
            pump()
            check("toggle_enabled_back", bool(app.draft.get("enabled")) == before)
        step("toggle_enabled", t_toggle_enabled)

        # 8. integration: built-in presets may use Default or Custom; custom presets always use their own app
        def t_integration():
            sel = app.selected_preset()
            official = app.official_integration(sel)
            check("custom_official_integration_empty", official == ("", ""), str(official))
            hids = {hs.id for hs in app.scene.hotspots}
            check("custom_no_integration_toggle", "integration:default" not in hids and "integration:custom" not in hids)
            check("custom_integration_badge", "CUSTOM APP" in scene_text())
            check("custom_integration_fields", "application_id" in app._entry_widgets and "art" in app._entry_widgets)
            check("custom_integration_note", "Custom uses your own Discord application." in scene_text())
            app.perform("integration:default")
            pump()
            check("custom_integration_ignores_default", app.draft.get("integration") == "custom")
            forced = app._draft_to_preset(sel)
            check("custom_integration_forces_custom", forced.get("integration") == "custom")
            builtin = next((p for p in app.presets if p.get("kind") == "fortnite_lyre"), None)
            if builtin is not None:
                app.perform(f"preset-card:{builtin['id']}", {"id": builtin["id"]})
                pump()
                bhids = {hs.id for hs in app.scene.hotspots}
                check("builtin_integration_toggle", {"integration:default", "integration:custom"} <= bhids)
                check("integration_default_draft", app.draft.get("integration") == "default")
                check("integration_default_locked", "application_id" not in app._entry_widgets and "art" not in app._entry_widgets)
                check("builtin_rule_editable", app.draft.get("source_type") == "website" and "url" in app._entry_widgets
                      and {"source:desktop", "source:website", "source:either"} <= bhids)
                app.perform("source:desktop")
                pump()
                check("builtin_rule_switch", app.draft.get("source_type") == "desktop" and "exe" in app._entry_widgets
                      and "url" not in app._entry_widgets)
                app.perform("source:website")
                pump()
                check("integration_default_note", "Default uses the built-in" in scene_text())
                b = app.official_integration(builtin)
                check("builtin_official_integration", b[0] == "1578510299869216919" and b[1] == "fortnite_cover", str(b))
                app.perform("integration:custom")
                pump()
                check("integration_custom_draft", app.draft.get("integration") == "custom")
                check("integration_custom_fields", "application_id" in app._entry_widgets and "art" in app._entry_widgets)
                check("integration_custom_note", "Custom uses your own Discord application." in scene_text())
                app.perform("integration:default")
                pump()
                check("integration_back_to_default", app.draft.get("integration") == "default"
                      and "application_id" not in app._entry_widgets)
                minimal = next((p for p in app.presets if p.get("kind") == "fortnite_minimal"), None)
                if minimal is not None:
                    m = app.official_integration(minimal)
                    check("builtin_minimal_official_integration", m == (INTEGRATION_DEFAULT_ID, INTEGRATION_DEFAULT_ART), str(m))
            if new_id["value"]:
                app.perform(f"preset-card:{new_id['value']}", {"id": new_id["value"]})
                pump()
                check("integration_back_to_custom", app.draft.get("integration") == "custom"
                      and "application_id" in app._entry_widgets)
        step("integration", t_integration)

        # 9. source switch
        def t_source():
            app.perform("source:desktop")
            pump()
            check("source_desktop_entries", "exe" in app._entry_widgets and "url" not in app._entry_widgets)
            app.perform("add-detection:exe")
            pump()
            check("multiple_apps_added", len(app.draft["app_paths"]) == 2 and "exe:1" in app._entry_rects)
            app.set_entry_value("exe:1", "Another.exe")
            pump()
            check("multiple_apps_draft", app.draft["app_paths"][1] == "Another.exe")
            app.perform("remove-detection:exe:0")
            pump()
            check("multiple_apps_removed", app.draft["app_paths"] == ["Another.exe"]
                  and app.draft["app_path"] == "Another.exe")
            app.perform("source:either")
            pump()
            check("source_either_entries", "exe" in app._entry_widgets and "url" in app._entry_widgets,
                  f"entries={sorted(app._entry_widgets)}")
            app.perform("source:website")
            pump()
            check("source_website_entries", "url" in app._entry_widgets and "exe" not in app._entry_widgets)
            app.perform("add-detection:url")
            pump()
            check("multiple_sites_added", len(app.draft["website_urls"]) == 2 and "url:1" in app._entry_rects)
            app.set_entry_value("url:1", "https://second.example/game")
            pump()
            check("multiple_sites_draft", app._draft_to_preset(app.selected_preset())["website_urls"][1]
                  == "https://second.example/game")
            app.perform("remove-detection:url:1")
            pump()
            check("multiple_sites_removed", len(app.draft["website_urls"]) == 1)
            check("source_switch_keeps_draft", app.draft.get("source_type") == "website")
        step("source", t_source)

        # 10. detection help + test detection
        def t_detection():
            app.perform("toggle-detection-help")
            pump()
            check("detection_help_open", app._detection_help_open is True and "Desktop app matches while" in scene_text())
            app.perform("toggle-detection-help")
            pump()
            check("detection_help_closed", app._detection_help_open is False and "Desktop app matches while" not in scene_text())
            before_seq = app._toast_seq
            app.perform("test-detection")
            pump()
            check("test_detection_toast", app._toast_seq > before_seq,
                  f"seq={app._toast_seq} before={before_seq} toasts={len(app.toasts)}")
        step("detection", t_detection)

        # 10b. delete preset: X button and right-click, cancel keeps, confirm removes + persists
        def t_delete():
            pid = str(new_id["value"] or "")
            before_count = len(app.presets)
            app.perform("nav:presets")
            pump()
            check("delete_target_selected", bool(pid) and str(app.selected_id) == pid)
            hids = {hs.id for hs in app.scene.hotspots}
            check("delete_button_hotspot", f"preset-delete:{pid}" in hids)
            check("delete_right_click_bound", bool(app.canvas.bind("<Button-3>")))
            app.click_hotspot(f"preset-delete:{pid}")
            pump()
            dlg = app.dialogs.get("delete")
            check("delete_dialog_open", dlg is not None and app._dialog_depth == 1 and isinstance(app.pending_delete, dict))
            if dlg is not None:
                dh = {hs.id for hs in dlg.scene.hotspots}
                dtxt = "\n".join(dlg.scene.texts)
                check("delete_dialog_content", "Delete preset?" in dtxt and "Probe Saved Preset" in dtxt
                      and {"dlg:cancel", "dlg:delete-confirm"} <= dh)
            app.perform("dlg:cancel")
            pump()
            check("delete_cancel_keeps", not app.dialogs and app._dialog_depth == 0 and app.pending_delete is None
                  and app._find_preset(pid) is not None)
            card = app.scene.hotspot_by_id(f"preset-card:{pid}") if app.scene is not None else None
            rc_ok = False
            if card is not None:
                rc_ok = app._on_right_click_xy(card.x + 60, card.y + card.h // 2)
            pump()
            check("delete_right_click_opens", rc_ok and "delete" in app.dialogs and app.pending_delete is not None)
            app.perform("dlg:delete-confirm")
            pump()
            persisted = storage.load_presets(app.data_dir)
            service_ids = {str(p.get("id")) for p in app.service.presets()}
            check("delete_confirm_removed", app._find_preset(pid) is None
                  and not any(str(p.get("id")) == pid for p in persisted) and pid not in service_ids)
            check("delete_dialog_closed", not app.dialogs and app._dialog_depth == 0 and app.pending_delete is None)
            check("delete_toast", any("Preset deleted" in str(t.get("title", "")) for t in app.toasts))
            check("delete_selection_fallback", app.selected_id is not None and app._find_preset(app.selected_id) is not None
                  and str(app.selected_id) != pid)
            check("delete_others_kept", len(app.presets) == before_count - 1)
        step("delete", t_delete)

        # 10c. reset settings also restores deleted default built-in presets
        def t_reset_presets():
            rid = "builtin-roblox-lyre"
            app.perform("nav:presets")
            pump()
            hids = {hs.id for hs in app.scene.hotspots}
            check("reset_builtin_delete_hotspot", f"preset-delete:{rid}" in hids)
            app.perform(f"preset-delete:{rid}")
            pump()
            app.perform("dlg:delete-confirm")
            pump()
            persisted_before = storage.load_presets(app.data_dir)
            check("reset_builtin_deleted",
                  app._find_preset(rid) is None
                  and not any(str(p.get("id")) == rid for p in persisted_before)
                  and any(str(p.get("id")) == "minecraft-test" for p in persisted_before))
            app.perform("reset-settings")
            pump()
            persisted = storage.load_presets(app.data_dir)
            service_ids = [str(p.get("id")) for p in app.service.presets()]
            restored = app._find_preset(rid)
            check("reset_builtin_restored", restored is not None and str(restored.get("kind")) == "roblox_lyre"
                  and restored.get("source_type") == "desktop" and restored.get("app_path") == "RobloxPlayerBeta.exe")
            check("reset_builtin_persisted", any(str(p.get("id")) == rid for p in persisted))
            check("reset_builtin_service", rid in service_ids)
            top_kinds = [str(p.get("kind")) for p in app.presets[:3]]
            check("reset_builtin_order", top_kinds == ["fortnite_minimal", "fortnite_lyre", "roblox_lyre"]
                  and all(str(p.get("id")) != rid for p in app.presets[3:]))
            check("reset_builtin_custom_kept", app._find_preset("minecraft-test") is not None
                  and any(str(p.get("id")) == "minecraft-test" for p in persisted))
            check("reset_builtin_survivor_kept", app._find_preset("builtin-fortnite-minimal") is not None
                  and app._find_preset("builtin-fortnite-lyre") is not None)
            check("reset_builtin_toast", any("Roblox with Lyre" in str(t.get("message", "")) for t in app.toasts))
            check("reset_settings_draft_defaults", app.settings_draft == storage.DEFAULT_SETTINGS)
            count_before = len(app.presets)
            app.perform("reset-settings")
            pump()
            check("reset_builtin_idempotent", len(app.presets) == count_before
                  and len(storage.load_presets(app.data_dir)) == count_before)
        step("reset_presets", t_reset_presets)

        # 11. settings
        def t_settings():
            app.perform("nav:settings")
            pump()
            text = scene_text()
            hids = {hs.id for hs in app.scene.hotspots}
            check("settings_renders", app._photo is not None and app.scene is not None)
            check("settings_text", "Settings" in text and "Startup & Tray" in text)
            check("general_no_theme_controls", not any(hid.startswith("set:theme:") for hid in hids))
            check("settings_rail_browser", {"nav:helper", "nav:settings"} <= hids)
            app.perform("nav:helper")
            pump()
            check("browser_rail_page", app.current_view == "helper" and app.settings_category == "helper"
                  and "open-helper" in {hs.id for hs in app.scene.hotspots})
            app.perform("nav:settings")
            pump()
            check("browser_rail_back", app.current_view == "settings" and app.settings_category == "general")
            check("settings_hotspots", {"cat:general", "cat:discord", "cat:appearance", "cat:helper", "cat:advanced",
                                        "save-settings", "reset-settings", "open-uninstall"} <= hids)
            check("settings_discard_disabled_when_clean", "discard-settings" not in hids)
            before = bool(app.settings_draft.get("notify_on_activate"))
            app.perform("set:notify_on_activate")
            pump()
            check("settings_toggle", bool(app.settings_draft.get("notify_on_activate")) == (not before) and app.settings_dirty())
            after_ids = {hs.id for hs in app.scene.hotspots}
            check("settings_discard_enabled_when_dirty", "discard-settings" in after_ids)
            check("settings_unsaved_badge", "UNSAVED" in scene_text())
            app.perform("set:theme:light")
            pump()
            check("settings_theme_draft", app.settings_draft.get("theme") == "light" and app.theme == "dark")
            app.perform("discard-settings")
            pump()
            check("settings_discard", app.settings_draft == app.settings and not app.settings_dirty())

            # discord + appearance categories
            app.perform("cat:discord")
            pump()
            check("settings_category_discord", app.settings_category == "discord" and "Discord Connection" in scene_text())
            app.perform("set:auto_reconnect")
            pump()
            check("settings_auto_reconnect_draft", app.settings_draft.get("auto_reconnect") is False)
            app.perform("cat:appearance")
            pump()
            check("settings_category_appearance", "Theme" in scene_text() and "Theme sets the palette" not in scene_text())
            app.perform("cat:advanced")
            pump()
            adv_hids = {hs.id for hs in app.scene.hotspots}
            check("settings_category_advanced", "Storage" in scene_text() and "open-helper" not in adv_hids
                  and "Optional extension for website detection." not in scene_text())
            check("settings_logs_hotspot", "open-logs" in adv_hids and "Logs folder" in scene_text())
            app.perform("cat:helper")
            pump()
            helper_hids = {hs.id for hs in app.scene.hotspots}
            check("settings_category_helper", app.settings_category == "helper" and "open-helper" in helper_hids
                  and "Optional extension for website detection." in scene_text() and "open-logs" not in helper_hids)

            # updates category: toggle, status text, and the Update now button
            app.perform("cat:updates")
            pump()
            up_text = scene_text()
            up_hids = {hs.id for hs in app.scene.hotspots}
            check("settings_category_updates",
                  app.settings_category == "updates" and "Check for updates" in up_text
                  and "Update status" in up_text and {"set:check_for_updates", "check-updates"} <= up_hids
                  and "update-now" not in up_hids)
            app.perform("set:check_for_updates")
            pump()
            check("settings_update_toggle_draft", app.settings_draft.get("check_for_updates") is False
                  and app.settings.get("check_for_updates") is True)
            app.update_state.update(status="available", version="9.9.9", current=paths.VERSION, error="")
            pump()
            up_hids = {hs.id for hs in app.scene.hotspots}
            check("settings_update_available_view",
                  "update-now" in up_hids and "Version 9.9.9 is available" in scene_text())
            app.update_state.update(status="idle", version="", current=paths.VERSION, error="")
            app.perform("discard-settings")
            pump()
            app.perform("cat:general")
            pump()

            # save: theme light + notify toggle + start_with_windows without touching HKCU
            try:
                reg_before = bool(startup.startup_is_enabled())
            except Exception:
                reg_before = None
            app.perform("set:theme:light")
            app.perform("set:notify_on_activate")
            app.perform("set:start_with_windows")
            pump()
            app.perform("save-settings")
            pump()
            check("settings_light_theme_applied", app.theme == "light" and app.t.get("name") == "light")
            check("settings_saved_file", (app.data_dir / "settings.json").is_file())
            check("settings_saved_values", bool(app.settings.get("notify_on_activate")) and app.settings.get("theme") == "light"
                  and bool(app.settings.get("start_with_windows")))
            check("settings_clean_after_save", not app.settings_dirty())
            if reg_before is not None:
                try:
                    reg_after = bool(startup.startup_is_enabled())
                except Exception:
                    reg_after = None
                check("settings_no_registry_edit_in_probe", reg_before == reg_after)
            app.perform("set:auto_reconnect") if False else None
            app.perform("discard-settings")
            pump()

            # reset to defaults (draft only)
            app.perform("reset-settings")
            pump()
            check("settings_reset_draft", app.settings_draft == storage.DEFAULT_SETTINGS and app.settings_dirty())
            app.perform("discard-settings")
            pump()
            # back to a clean dark theme
            app.perform("set:theme:dark")
            app.perform("save-settings")
            pump()
            check("settings_dark_restored", app.theme == "dark" and app.settings.get("theme") == "dark")
            app.perform("reset-settings")
            pump()
            app.perform("save-settings")
            pump()
            check("settings_defaults_saved", not app.settings_dirty() and app.settings == storage.DEFAULT_SETTINGS)
        step("settings", t_settings)

        # 12. dialogs
        def t_howto():
            app.perform("open-howto")
            pump()
            dlg = app.dialogs.get("howto")
            check("howto_open", dlg is not None and app._dialog_depth == 1)
            if dlg is not None:
                hids = {hs.id for hs in dlg.scene.hotspots}
                txt = "\n".join(dlg.scene.texts)
                check("howto_content", "Connect Rich Presence" in txt and {"dlg:portal", "dlg:close"} <= hids)
            app.perform("dlg:close")
            pump()
            check("howto_closed", not app.dialogs and app._dialog_depth == 0)
        step("howto", t_howto)

        def t_helper():
            app.perform("open-helper")
            pump()
            dlg = app.dialogs.get("helper")
            check("helper_open", dlg is not None and app._dialog_depth == 1)
            if dlg is not None:
                hids = {hs.id for hs in dlg.scene.hotspots}
                txt = "\n".join(dlg.scene.texts)
                check("helper_content", "Browser Helper" in txt and "Detection relay" in txt and {"dlg:folder", "dlg:copy", "dlg:close"} <= hids)
                check("helper_hides_key", bool(key) and key not in txt)
            app.perform("dlg:copy")
            pump()
            try:
                clip_ok = bool(key) and app.root.clipboard_get() == key
            except Exception:
                clip_ok = False
            check("helper_copy_key", clip_ok)
            check("helper_copy_toast", any("Pairing key copied" in str(t.get("title", "")) for t in app.toasts))
            app.perform("dlg:close")
            pump()
            check("helper_closed", not app.dialogs)
        step("helper", t_helper)

        def t_uninstall():
            app.perform("open-uninstall")
            pump()
            dlg = app.dialogs.get("uninstall")
            check("uninstall_open", dlg is not None)
            if dlg is not None:
                hids = {hs.id for hs in dlg.scene.hotspots}
                txt = "\n".join(dlg.scene.texts)
                check("uninstall_content", "Uninstall Custom Discord RPCs?" in txt and "Everything the app installed" in txt
                      and {"dlg:cancel", "dlg:uninstall"} <= hids)
                check("uninstall_no_x_close", "dlg:close" not in hids)
            app.perform("dlg:cancel")
            pump()
            check("uninstall_cancelled", not app.dialogs and app._dialog_depth == 0)
            check("uninstall_cancel_keeps_data", (app.data_dir / "presets.json").is_file())
        step("uninstall", t_uninstall)

        # 13. min size layout
        def t_min_size():
            try:
                app.root.geometry("1180x740")
            except tk.TclError:
                return
            for _ in range(4):
                app.root.update_idletasks()
                app.root.update()
            w, h = app.canvas.winfo_width(), app.canvas.winfo_height()
            for view in ("overview", "presets", "settings"):
                app.perform(f"nav:{view}")
                app._redraw_now()
                check(f"min_size_{view}", app.scene is not None and app.scene.w == w and app.scene.h == h - app.title_bar_height()
                      and app._photo is not None, f"canvas={w}x{h} th={app.title_bar_height()}")
            try:
                app.root.geometry("1500x860")
                for _ in range(3):
                    app.root.update_idletasks()
                    app.root.update()
            except tk.TclError:
                pass
        step("min_size", t_min_size)

        # 14. overview + tooltip + keyboard focus hooks
        def t_misc():
            app.perform("nav:overview")
            pump()
            check("overview_back", app.current_view == "overview" and "Overview" in scene_text())
            app.kb_focus = "nav:settings"
            app._redraw_now()
            check("focus_ring_render", app._photo is not None)
            app.kb_focus = None
            app.click_hotspot("nav:presets")
            pump()
            check("click_hotspot_route", app.current_view == "presets")
            app.click_hotspot("nav:overview")
            pump()
            # tooltip state does not crash when hovering a hotspot with a tooltip
            app.hover = "nav:settings"
            app.mouse = (40, 60)
            app._redraw_now()
            check("tooltip_renders", app.tooltip_visible == "Settings")
            app.hover = None
            app.mouse = (0, 0)
            app._redraw_now()
        step("misc", t_misc)

        # final: no key leaks anywhere in the report
        leak = bool(key) and any(key in c.get("detail", "") for c in checks)
        check("report_has_no_pairing_key", not leak)
    except Exception as exc:
        errors.append(f"probe crashed: {type(exc).__name__}: {exc}")
        errors.append(traceback.format_exc().splitlines()[-1])
    finally:
        ok = bool(checks) and all(c.get("ok") for c in checks) and not errors and not key_in_text(key, checks)
        report = {"ok": ok, "errors": list(errors), "checks": checks}
        try:
            report_path.parent.mkdir(parents=True, exist_ok=True)
            report_path.write_text(json.dumps(report, indent=2), encoding="utf-8")
        except Exception as exc:
            print(f"Could not write probe report: {exc}", file=sys.stderr)
        app._probe_ok = ok
        try:
            # leave the window in a friendly state for the hold period
            app.current_view = "overview"
            app.hover = None
            app.kb_focus = None
            app.request_redraw()
        except Exception:
            pass
        try:
            app.root.after(max(0, int(hold_ms)), app.quit_app)
        except Exception:
            app.quit_app()


def key_in_text(key: str, checks: list) -> bool:
    if not key:
        return False
    try:
        blob = json.dumps(checks)
    except Exception:
        return True
    return key in blob


# --------------------------------------------------------------------------- main

def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=paths.APP_NAME)
    parser.add_argument("--data-dir", default=None, help="Override local data folder (tests).")
    parser.add_argument("--port", type=int, default=None, help="Override loopback browser bridge port.")
    parser.add_argument("--no-bridge", action="store_true", help="Disable the browser bridge (tests).")
    parser.add_argument("--no-tray", action="store_true", help=argparse.SUPPRESS)
    parser.add_argument("--diag", action="store_true", help="Run local self-checks, print PASS/FAIL, and exit.")
    parser.add_argument("--smoke-quit-ms", type=int, default=None, help=argparse.SUPPRESS)
    parser.add_argument("--ui-probe", default=None, help=argparse.SUPPRESS)
    parser.add_argument("--ui-probe-hold-ms", type=int, default=None, help=argparse.SUPPRESS)
    parser.add_argument("--startup", action="store_true", help=argparse.SUPPRESS)
    parser.add_argument("--minimized", action="store_true", help=argparse.SUPPRESS)
    args = parser.parse_args(argv)

    smoke_ms = args.smoke_quit_ms
    if smoke_ms is None and os.environ.get("CUSTOM_RPC_SMOKE_QUIT_MS"):
        try:
            smoke_ms = int(os.environ["CUSTOM_RPC_SMOKE_QUIT_MS"])
        except ValueError:
            smoke_ms = None
    probe_path = args.ui_probe or os.environ.get("CUSTOM_RPC_UI_PROBE")
    probe_hold_ms = args.ui_probe_hold_ms
    if probe_hold_ms is None and os.environ.get("CUSTOM_RPC_UI_PROBE_HOLD_MS"):
        try:
            probe_hold_ms = int(os.environ["CUSTOM_RPC_UI_PROBE_HOLD_MS"])
        except ValueError:
            probe_hold_ms = None
    if probe_hold_ms is None:
        probe_hold_ms = 2500

    headless = bool(probe_path) or smoke_ms is not None or args.diag
    tray_enabled = not args.no_tray and smoke_ms is None and not probe_path and not args.diag

    # DPI awareness and taskbar identity must be set before any Tk window exists.
    dpi_mode = windowing.enable_dpi_awareness()
    try:
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(APP_USER_MODEL_ID)
    except Exception:
        pass

    try:
        data_dir = paths.resolve_data_dir(args.data_dir)
        port = paths.default_port(args.port)
        if not 0 <= port <= 65535:
            raise ValueError("Port must be between 0 and 65535.")
    except Exception as exc:
        _message_box(str(exc), title=paths.APP_NAME, error=True, quiet=headless)
        return 1

    if args.diag:
        import diag

        return diag.run_diag(data_dir, port)

    try:
        data_dir.mkdir(parents=True, exist_ok=True)
    except Exception as exc:
        _message_box(str(exc), title=paths.APP_NAME, error=True, quiet=headless)
        return 1

    # Logging and crash hooks start before anything else can fail silently.
    applog.configure_logging(data_dir)
    previous_hooks = applog.install_exception_hooks()
    log.info("Starting %s %s", paths.APP_NAME, paths.VERSION)
    log.info("Data folder: %s", data_dir)
    log.info("Display scaling mode: %s", dpi_mode)
    if applog.current_log_path() is None:
        log.warning("File logging is unavailable: %s", applog.setup_error() or "unknown error")

    recovery_events: list[dict] = []
    try:
        pairing_key, event = storage.load_or_recover_pairing_key(data_dir)
        if event:
            recovery_events.append(event)
        applog.register_sensitive(pairing_key)
        settings, event = storage.load_or_recover_settings(data_dir)
        if event:
            recovery_events.append(event)
        presets, event = storage.load_or_recover_presets(data_dir)
        if event:
            recovery_events.append(event)
    except Exception as exc:
        log.exception("Could not load local configuration")
        _message_box(str(exc), title=paths.APP_NAME, error=True, quiet=headless)
        applog.restore_exception_hooks(previous_hooks)
        log.info("Application exited after a configuration error")
        applog.close_logging()
        return 1

    mutex_token = None
    root = None
    service = None
    app = None
    exit_code = 1
    try:
        try:
            mutex_token = startup.acquire_single_instance(data_dir)
        except Exception as exc:
            log.exception("Single-instance check failed")
            _message_box(f"Could not start the app: {exc}", title=paths.APP_NAME, error=True, quiet=headless)
            return 1
        if mutex_token is None:
            log.info("Another instance is already running for this data folder")
            _message_box(
                "Custom Discord RPCs is already running for this data folder. Use its open window.",
                title=paths.APP_NAME, error=False, quiet=headless,
            )
            return 0
        try:
            root = tk.Tk()
            service = RuntimeService(
                data_dir=data_dir,
                pairing_key=pairing_key,
                port=port,
                bridge_enabled=not args.no_bridge,
                settings=settings,
                presets=presets,
            )
            start_hidden = bool(args.minimized or (args.startup and settings.get("start_minimized")))
            app = App(
                root, data_dir, pairing_key, settings, service,
                tray_enabled=tray_enabled, headless=headless, start_hidden=start_hidden,
                recovery_events=recovery_events,
            )
            # Route later main-thread and worker-thread crashes to the window.
            applog.install_exception_hooks(app.post_unhandled)
            service.start()
            if probe_path:
                root.after(700, lambda: _start_live_probe(app, Path(probe_path), probe_hold_ms))
            elif smoke_ms is not None and smoke_ms >= 0:
                root.after(smoke_ms, app.quit_app)
            root.mainloop()
            exit_code = 0
            if probe_path and not getattr(app, "_probe_ok", False):
                exit_code = 1
            return exit_code
        except Exception as exc:
            log.exception("Custom Discord RPCs could not start")
            _message_box(f"Custom Discord RPCs could not start:\n{type(exc).__name__}: {exc}",
                         title=paths.APP_NAME, error=True, quiet=headless)
            if app is not None:
                try:
                    app.quit_app()
                except Exception:
                    pass
            else:
                if service is not None:
                    try:
                        service.shutdown()
                    except Exception:
                        pass
                if root is not None:
                    try:
                        root.destroy()
                    except Exception:
                        pass
            return 1
    finally:
        startup.release_single_instance(mutex_token)
        applog.restore_exception_hooks(previous_hooks)
        log.info("Application exited")
        applog.close_logging()


if __name__ == "__main__":
    raise SystemExit(main())
