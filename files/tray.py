"""System tray icon for Custom Discord RPCs.

Pure ctypes wrapper around Shell_NotifyIconW, stdlib only. A hidden top-level
Win32 window on the Tk thread receives the tray callback messages (and the
TaskbarCreated broadcast when Explorer restarts) and queues small events for
the Tk app to poll with root.after().
"""
from __future__ import annotations

import os
import threading
from collections import deque
from pathlib import Path

import applog

log = applog.get_logger("tray")

if os.name != "nt":  # pragma: no cover - Windows only feature
    class TrayIcon:
        def __init__(self, *args, **kwargs):
            raise OSError("System tray support requires Windows.")

else:
    import ctypes
    from ctypes import wintypes

    WM_USER = 0x0400
    WM_TRAY = WM_USER + 20
    WM_DESTROY = 0x0002
    WM_LBUTTONUP = 0x0202
    WM_LBUTTONDBLCLK = 0x0203
    WM_RBUTTONUP = 0x0205
    WM_CONTEXTMENU = 0x007B

    NIM_ADD = 0x00000000
    NIM_MODIFY = 0x00000001
    NIM_DELETE = 0x00000002

    NIF_MESSAGE = 0x00000001
    NIF_ICON = 0x00000002
    NIF_TIP = 0x00000004
    NIF_INFO = 0x00000010
    NIIF_INFO = 0x00000001

    IMAGE_ICON = 1
    LR_LOADFROMFILE = 0x00000010
    SM_CXSMICON = 49
    SM_CYSMICON = 50
    IDI_APPLICATION = 32512
    WS_POPUP = 0x80000000

    LRESULT = ctypes.c_ssize_t
    WNDPROC = ctypes.WINFUNCTYPE(
        LRESULT, wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM
    )

    class GUID(ctypes.Structure):
        _fields_ = [
            ("Data1", wintypes.DWORD),
            ("Data2", wintypes.WORD),
            ("Data3", wintypes.WORD),
            ("Data4", ctypes.c_ubyte * 8),
        ]

    class NOTIFYICONDATAW(ctypes.Structure):
        _fields_ = [
            ("cbSize", wintypes.DWORD),
            ("hWnd", wintypes.HWND),
            ("uID", wintypes.UINT),
            ("uFlags", wintypes.UINT),
            ("uCallbackMessage", wintypes.UINT),
            ("hIcon", wintypes.HICON),
            ("szTip", wintypes.WCHAR * 128),
            ("dwState", wintypes.DWORD),
            ("dwStateMask", wintypes.DWORD),
            ("szInfo", wintypes.WCHAR * 256),
            ("uVersion", wintypes.UINT),
            ("szInfoTitle", wintypes.WCHAR * 64),
            ("dwInfoFlags", wintypes.DWORD),
            ("guidItem", GUID),
            ("hBalloonIcon", wintypes.HICON),
        ]

    class WNDCLASSW(ctypes.Structure):
        _fields_ = [
            ("style", wintypes.UINT),
            ("lpfnWndProc", WNDPROC),
            ("cbClsExtra", ctypes.c_int),
            ("cbWndExtra", ctypes.c_int),
            ("hInstance", wintypes.HINSTANCE),
            ("hIcon", wintypes.HICON),
            ("hCursor", wintypes.HANDLE),
            ("hbrBackground", wintypes.HANDLE),
            ("lpszMenuName", wintypes.LPCWSTR),
            ("lpszClassName", wintypes.LPCWSTR),
        ]

    class TrayIcon:
        """One notification-area icon with a hidden message window.

        Events are delivered through poll() as (kind, x, y) tuples:
          - "activate": left click on the icon
          - "menu": right click on the icon
        """

        def __init__(self, icon_path: str | Path | None = None, tooltip: str = "Custom Discord RPCs",
                     ready_icon_path: str | Path | None = None):
            self._events: deque[tuple[str, int, int]] = deque()
            self._lock = threading.Lock()
            self._hwnd = None
            self._hicon = None
            self._normal_hicon = None
            self._ready_hicon = None
            self._icon_owned = False
            self._ready_owned = False
            self._ready = False
            self._added = False
            self._stopped = False
            self._add_failure_logged = False
            self._tooltip = str(tooltip)[:127]
            self._icon_path = str(icon_path) if icon_path else None
            self._ready_icon_path = str(ready_icon_path) if ready_icon_path else None
            self._class_name = f"CustomDiscordRpcTray_{os.getpid()}_{id(self)}"

            self._user32 = ctypes.WinDLL("user32", use_last_error=True)
            self._shell32 = ctypes.WinDLL("shell32", use_last_error=True)
            self._kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
            self._set_prototypes()

            self._hinstance = self._kernel32.GetModuleHandleW(None)
            self._taskbar_created = self._user32.RegisterWindowMessageW("TaskbarCreated")
            self._wndproc_ref = WNDPROC(self._wnd_proc)

            self._register_class()
            try:
                self._create_window()
                self._load_icon()
                self._add_icon()
            except Exception:
                self.stop()
                raise

        # ---------- Win32 prototypes ----------

        def _set_prototypes(self):
            user32 = self._user32
            user32.RegisterClassW.argtypes = [ctypes.POINTER(WNDCLASSW)]
            user32.RegisterClassW.restype = wintypes.ATOM
            user32.UnregisterClassW.argtypes = [wintypes.LPCWSTR, wintypes.HINSTANCE]
            user32.UnregisterClassW.restype = wintypes.BOOL
            user32.CreateWindowExW.argtypes = [
                wintypes.DWORD, wintypes.LPCWSTR, wintypes.LPCWSTR, wintypes.DWORD,
                ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int,
                wintypes.HWND, wintypes.HMENU, wintypes.HINSTANCE, wintypes.LPVOID,
            ]
            user32.CreateWindowExW.restype = wintypes.HWND
            user32.DestroyWindow.argtypes = [wintypes.HWND]
            user32.DestroyWindow.restype = wintypes.BOOL
            user32.DefWindowProcW.argtypes = [
                wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM,
            ]
            user32.DefWindowProcW.restype = LRESULT
            user32.LoadImageW.argtypes = [
                wintypes.HINSTANCE, wintypes.LPCWSTR, wintypes.UINT,
                ctypes.c_int, ctypes.c_int, wintypes.UINT,
            ]
            user32.LoadImageW.restype = wintypes.HANDLE
            user32.LoadIconW.argtypes = [wintypes.HINSTANCE, ctypes.c_void_p]
            user32.LoadIconW.restype = wintypes.HICON
            user32.DestroyIcon.argtypes = [wintypes.HICON]
            user32.DestroyIcon.restype = wintypes.BOOL
            user32.GetSystemMetrics.argtypes = [ctypes.c_int]
            user32.GetSystemMetrics.restype = ctypes.c_int
            user32.GetCursorPos.argtypes = [ctypes.POINTER(wintypes.POINT)]
            user32.GetCursorPos.restype = wintypes.BOOL
            user32.RegisterWindowMessageW.argtypes = [wintypes.LPCWSTR]
            user32.RegisterWindowMessageW.restype = wintypes.UINT

            self._shell32.Shell_NotifyIconW.argtypes = [
                wintypes.DWORD, ctypes.POINTER(NOTIFYICONDATAW),
            ]
            self._shell32.Shell_NotifyIconW.restype = wintypes.BOOL

            self._kernel32.GetModuleHandleW.argtypes = [wintypes.LPCWSTR]
            self._kernel32.GetModuleHandleW.restype = wintypes.HMODULE

        # ---------- construction ----------

        def _register_class(self):
            wc = WNDCLASSW()
            wc.style = 0
            wc.lpfnWndProc = self._wndproc_ref
            wc.hInstance = self._hinstance
            wc.lpszClassName = self._class_name
            atom = self._user32.RegisterClassW(ctypes.byref(wc))
            if not atom:
                raise ctypes.WinError(ctypes.get_last_error())

        def _create_window(self):
            # A hidden top-level window (not message-only) so the Explorer
            # TaskbarCreated broadcast reaches us after a shell restart.
            hwnd = self._user32.CreateWindowExW(
                0,
                self._class_name,
                self._class_name,
                WS_POPUP,
                0, 0, 0, 0,
                None, None, self._hinstance, None,
            )
            if not hwnd:
                raise ctypes.WinError(ctypes.get_last_error())
            self._hwnd = hwnd

        def _load_icon(self):
            cx = self._user32.GetSystemMetrics(SM_CXSMICON) or 16
            cy = self._user32.GetSystemMetrics(SM_CYSMICON) or 16
            handle = None
            if self._icon_path:
                handle = self._user32.LoadImageW(
                    None, self._icon_path, IMAGE_ICON, cx, cy, LR_LOADFROMFILE
                )
                if handle:
                    self._icon_owned = True
            if not handle:
                handle = self._user32.LoadIconW(None, ctypes.c_void_p(IDI_APPLICATION))
                self._icon_owned = False
            if not handle:
                raise ctypes.WinError(ctypes.get_last_error())
            self._normal_hicon = handle
            self._hicon = handle
            if self._ready_icon_path:
                ready = self._user32.LoadImageW(
                    None, self._ready_icon_path, IMAGE_ICON, cx, cy, LR_LOADFROMFILE
                )
                if ready:
                    self._ready_hicon = ready
                    self._ready_owned = True

        @property
        def ready(self) -> bool:
            return self._ready

        def set_ready(self, ready: bool) -> bool:
            """Switch between the normal and green icon.

            Calls the shell only when the state changes, so repeated ticks or
            heartbeats do not touch the tray icon. Returns the active state.
            """
            ready = bool(ready) and self._ready_hicon is not None
            if self._stopped or ready == self._ready:
                return self._ready
            self._ready = ready
            self._hicon = self._ready_hicon if ready else self._normal_hicon
            if self._added and self._hwnd and self._hicon:
                try:
                    nid = self._make_nid(NIF_ICON)
                    self._shell32.Shell_NotifyIconW(NIM_MODIFY, ctypes.byref(nid))
                except Exception:
                    pass
            return self._ready

        # ---------- icon ----------

        def _make_nid(self, flags: int) -> NOTIFYICONDATAW:
            nid = NOTIFYICONDATAW()
            nid.cbSize = ctypes.sizeof(NOTIFYICONDATAW)
            nid.hWnd = self._hwnd
            nid.uID = 1
            nid.uFlags = flags
            nid.uCallbackMessage = WM_TRAY
            if flags & NIF_ICON:
                nid.hIcon = self._hicon
            if flags & NIF_TIP:
                nid.szTip = self._tooltip
            return nid

        def _add_icon(self):
            if self._stopped or not self._hwnd or not self._hicon:
                return False
            nid = self._make_nid(NIF_MESSAGE | NIF_ICON | NIF_TIP)
            ok = self._shell32.Shell_NotifyIconW(NIM_ADD, ctypes.byref(nid))
            was_added = self._added
            self._added = bool(ok)
            if self._added and not was_added:
                log.info("Tray icon added")
                self._add_failure_logged = False
            elif not self._added and not self._add_failure_logged:
                log.warning("Could not add the tray icon yet; will retry")
                self._add_failure_logged = True
            return self._added

        @property
        def added(self) -> bool:
            return self._added

        def poll(self) -> list[tuple[str, int, int]]:
            if not self._stopped and not self._added:
                # Explorer may not have been ready at sign-in; keep trying
                # until the icon lands or TaskbarCreated re-adds it.
                self._add_icon()
            with self._lock:
                if not self._events:
                    return []
                events = list(self._events)
                self._events.clear()
            return events

        def set_tooltip(self, text: str):
            if self._stopped:
                return
            text = str(text)[:127]
            if text == self._tooltip and self._added:
                return
            self._tooltip = text
            if self._added:
                nid = self._make_nid(NIF_TIP)
                self._shell32.Shell_NotifyIconW(NIM_MODIFY, ctypes.byref(nid))

        def notify(self, title: str, message: str) -> bool:
            """Show a tray balloon/toast. Returns True when the shell accepted it."""
            if self._stopped or not self._added:
                return False
            try:
                nid = self._make_nid(NIF_INFO)
                nid.szInfoTitle = str(title)[:63]
                nid.szInfo = str(message)[:255]
                nid.dwInfoFlags = NIIF_INFO
                return bool(self._shell32.Shell_NotifyIconW(NIM_MODIFY, ctypes.byref(nid)))
            except Exception:
                return False

        def stop(self):
            if not self._stopped:
                log.info("Tray icon removed")
            self._stopped = True
            if self._added and self._hwnd:
                try:
                    nid = self._make_nid(0)
                    self._shell32.Shell_NotifyIconW(NIM_DELETE, ctypes.byref(nid))
                except Exception:
                    pass
                self._added = False
            if self._hwnd:
                try:
                    self._user32.DestroyWindow(self._hwnd)
                except Exception:
                    pass
                self._hwnd = None
            for handle, owned in (
                (self._normal_hicon, self._icon_owned),
                (self._ready_hicon, self._ready_owned),
            ):
                if handle and owned:
                    try:
                        self._user32.DestroyIcon(handle)
                    except Exception:
                        pass
            self._hicon = None
            self._normal_hicon = None
            self._ready_hicon = None
            self._icon_owned = False
            self._ready_owned = False
            self._ready = False
            try:
                self._user32.UnregisterClassW(self._class_name, self._hinstance)
            except Exception:
                pass

        # ---------- window procedure ----------

        def _queue(self, kind: str):
            pos = wintypes.POINT()
            x = y = 0
            if self._user32.GetCursorPos(ctypes.byref(pos)):
                x, y = int(pos.x), int(pos.y)
            with self._lock:
                self._events.append((kind, x, y))

        def _wnd_proc(self, hwnd, msg, wparam, lparam):
            try:
                if msg == self._taskbar_created:
                    # Explorer restarted: the old icon is gone, add it again.
                    log.info("Taskbar recreated; restoring the tray icon")
                    self._added = False
                    self._add_icon()
                    return 0
                if msg == WM_TRAY:
                    event = int(lparam) & 0xFFFF
                    if event in (WM_LBUTTONUP, WM_LBUTTONDBLCLK):
                        self._queue("activate")
                    elif event in (WM_RBUTTONUP, WM_CONTEXTMENU):
                        self._queue("menu")
                    return 0
                if msg == WM_DESTROY:
                    self._added = False
                    return 0
            except Exception:
                pass
            return self._user32.DefWindowProcW(hwnd, msg, wparam, lparam)
