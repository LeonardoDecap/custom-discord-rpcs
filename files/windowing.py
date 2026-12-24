# language: Python 3, file: windowing.py, target: Windows 10/11
"""High-DPI awareness and multi-monitor window placement helpers.

Placement is pure and testable: callers pass monitor work areas and get back a
rectangle that fits inside one visible monitor. The Win32 calls only gather the
monitor list and switch on DPI awareness before Tk creates a window.
"""
from __future__ import annotations

import ctypes
import os
from dataclasses import dataclass


@dataclass(frozen=True)
class Monitor:
    """One monitor's usable work area (excludes the taskbar) in virtual-screen pixels."""

    left: int
    top: int
    right: int
    bottom: int
    primary: bool = False

    @property
    def width(self) -> int:
        return self.right - self.left

    @property
    def height(self) -> int:
        return self.bottom - self.top


def _current_dpi_mode() -> str:
    try:
        shcore = ctypes.WinDLL("shcore")
        value = ctypes.c_int(-1)
        shcore.GetProcessDpiAwareness.argtypes = [ctypes.c_void_p, ctypes.POINTER(ctypes.c_int)]
        shcore.GetProcessDpiAwareness.restype = ctypes.c_long
        if shcore.GetProcessDpiAwareness(None, ctypes.byref(value)) == 0:
            return {0: "unaware", 1: "system", 2: "per-monitor"}.get(value.value, "unknown")
    except Exception:
        pass
    return "already set"


def enable_dpi_awareness() -> str:
    """Turn on DPI awareness before any Tk window exists. Returns the mode used."""
    if os.name != "nt":
        return "unsupported"
    try:
        user32 = ctypes.WinDLL("user32", use_last_error=True)
        user32.SetProcessDpiAwarenessContext.argtypes = [ctypes.c_void_p]
        user32.SetProcessDpiAwarenessContext.restype = ctypes.c_int
        ctypes.set_last_error(0)
        if user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4)):  # PER_MONITOR_AWARE_V2
            return "per-monitor-v2"
        if ctypes.get_last_error() == 5:  # ERROR_ACCESS_DENIED: the manifest already set it
            return f"{_current_dpi_mode()} (from manifest)"
    except Exception:
        pass
    try:
        if ctypes.WinDLL("shcore").SetProcessDpiAwareness(2) == 0:  # PROCESS_PER_MONITOR_DPI_AWARE
            return "per-monitor"
    except Exception:
        pass
    try:
        if ctypes.WinDLL("shcore").SetProcessDpiAwareness(1) == 0:
            return "system"
    except Exception:
        pass
    try:
        ctypes.WinDLL("user32").SetProcessDPIAware()
        return "system"
    except Exception:
        pass
    return "unavailable"


def list_monitors() -> list[Monitor]:
    """Return work areas for all monitors, or an empty list when unavailable."""
    if os.name != "nt":
        return []
    monitors: list[Monitor] = []
    try:
        from ctypes import wintypes

        user32 = ctypes.WinDLL("user32", use_last_error=True)

        class MONITORINFOEXW(ctypes.Structure):
            _fields_ = [
                ("cbSize", wintypes.DWORD),
                ("rcMonitor", wintypes.RECT),
                ("rcWork", wintypes.RECT),
                ("dwFlags", wintypes.DWORD),
                ("szDevice", wintypes.WCHAR * 32),
            ]

        monitor_proc = ctypes.WINFUNCTYPE(
            ctypes.c_int, wintypes.HMONITOR, wintypes.HDC,
            ctypes.POINTER(wintypes.RECT), ctypes.c_void_p,
        )
        user32.GetMonitorInfoW.argtypes = [wintypes.HMONITOR, ctypes.c_void_p]
        user32.GetMonitorInfoW.restype = wintypes.BOOL
        user32.EnumDisplayMonitors.argtypes = [
            wintypes.HDC, ctypes.c_void_p, monitor_proc, wintypes.LPARAM,
        ]
        user32.EnumDisplayMonitors.restype = wintypes.BOOL

        def _each(hmonitor, _hdc, _rect, _lparam):
            info = MONITORINFOEXW()
            info.cbSize = ctypes.sizeof(MONITORINFOEXW)
            if user32.GetMonitorInfoW(hmonitor, ctypes.byref(info)):
                work = info.rcWork
                monitors.append(
                    Monitor(
                        int(work.left), int(work.top), int(work.right), int(work.bottom),
                        bool(info.dwFlags & 1),  # MONITORINFOF_PRIMARY
                    )
                )
            return 1

        callback = monitor_proc(_each)
        user32.EnumDisplayMonitors(None, None, callback, 0)
    except Exception:
        return monitors
    return monitors


def clamp_rect(x: int, y: int, w: int, h: int, monitors: list[Monitor]) -> tuple[int, int, int, int]:
    """Return (x, y, w, h) fully inside one monitor work area, shrinking if needed.

    The monitor with the largest overlap with the requested rectangle wins; when
    there is no overlap, the first monitor is used.
    """
    w = max(1, int(w))
    h = max(1, int(h))
    if not monitors:
        return int(x), int(y), w, h
    best = monitors[0]
    best_overlap = -1
    for monitor in monitors:
        overlap_x = max(0, min(int(x) + w, monitor.right) - max(int(x), monitor.left))
        overlap_y = max(0, min(int(y) + h, monitor.bottom) - max(int(y), monitor.top))
        overlap = overlap_x * overlap_y
        if overlap > best_overlap:
            best = monitor
            best_overlap = overlap
    width = min(w, best.width)
    height = min(h, best.height)
    cx = min(max(int(x), best.left), best.right - width)
    cy = min(max(int(y), best.top), best.bottom - height)
    return int(cx), int(cy), int(width), int(height)


def centered_rect(w: int, h: int, monitors: list[Monitor], y_offset: int = 0) -> tuple[int, int, int, int]:
    """Center a window on the primary monitor (or the first one) and clamp it."""
    if not monitors:
        return clamp_rect(int(w), int(h), w, h, [])
    primary = next((m for m in monitors if m.primary), monitors[0])
    width = min(max(1, int(w)), primary.width)
    height = min(max(1, int(h)), primary.height)
    x = primary.left + (primary.width - width) // 2
    y = primary.top + (primary.height - height) // 2 + int(y_offset)
    return clamp_rect(x, y, width, height, monitors)


def is_rect_visible(x: int, y: int, w: int, h: int, monitors: list[Monitor], min_visible: int = 64) -> bool:
    """True when at least ``min_visible`` square pixels of the rectangle are on a monitor."""
    if not monitors:
        return True
    visible = 0
    for monitor in monitors:
        overlap_x = max(0, min(int(x) + int(w), monitor.right) - max(int(x), monitor.left))
        overlap_y = max(0, min(int(y) + int(h), monitor.bottom) - max(int(y), monitor.top))
        visible += overlap_x * overlap_y
    return visible >= int(min_visible) * int(min_visible)
