import ctypes
import sys
import tempfile
import time
import unittest
from ctypes import wintypes
from pathlib import Path

import support

ROOT = support.ROOT
FILES = ROOT / "files"
if str(FILES) not in sys.path:
    sys.path.insert(0, str(FILES))

import tray
import status_icon


@unittest.skipUnless(sys.platform == "win32", "system tray is Windows-only")
class TrayIconTests(unittest.TestCase):
    def _pump(self, handle, ms=250):
        user32 = ctypes.windll.user32
        msg = wintypes.MSG()
        deadline = time.time() + ms / 1000.0
        while time.time() < deadline:
            while user32.PeekMessageW(ctypes.byref(msg), None, 0, 0, 1):
                user32.TranslateMessage(ctypes.byref(msg))
                user32.DispatchMessageW(ctypes.byref(msg))
            time.sleep(0.01)

    def test_icon_lifecycle_clicks_and_tooltip(self):
        icon_path = FILES / "assets" / "icon.ico"
        icon = tray.TrayIcon(icon_path=icon_path, tooltip="Tray test")
        try:
            self.assertTrue(icon.added)
            self.assertEqual(icon.poll(), [])
            user32 = ctypes.windll.user32
            user32.PostMessageW.argtypes = [
                wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM
            ]
            user32.PostMessageW(icon._hwnd, tray.WM_TRAY, 0, tray.WM_LBUTTONUP)
            user32.PostMessageW(icon._hwnd, tray.WM_TRAY, 0, tray.WM_RBUTTONUP)
            events = []
            deadline = time.time() + 1.0
            while time.time() < deadline and len(events) < 2:
                self._pump(icon._hwnd, 50)
                events.extend(icon.poll())
            self.assertEqual([e[0] for e in events], ["activate", "menu"])
            icon.set_tooltip("Tray test - paused")
            self.assertEqual(icon._tooltip, "Tray test - paused")
            self.assertTrue(icon.added)
        finally:
            icon.stop()
        self.assertFalse(icon.added)
        self.assertIsNone(icon._hwnd)

    def test_missing_icon_file_falls_back_to_stock_icon(self):
        icon = tray.TrayIcon(icon_path=FILES / "assets" / "does-not-exist.ico", tooltip="Fallback")
        try:
            self.assertTrue(icon.added)
            self.assertFalse(icon._icon_owned)
        finally:
            icon.stop()

    def test_ready_icon_switches_once_per_transition(self):
        with tempfile.TemporaryDirectory() as temp:
            ready = status_icon.build_green_icon(FILES / "assets" / "icon.ico", Path(temp) / "icon-ready.ico")
            icon = tray.TrayIcon(
                icon_path=FILES / "assets" / "icon.ico",
                tooltip="Tray test",
                ready_icon_path=ready,
            )
            try:
                calls = []

                class FakeShell:
                    def Shell_NotifyIconW(self, action, ref):
                        calls.append(int(action))
                        return True

                icon._shell32 = FakeShell()
                normal = icon._hicon
                self.assertTrue(icon.set_ready(True))
                self.assertTrue(icon.ready)
                self.assertNotEqual(icon._hicon, normal)
                self.assertEqual(calls, [tray.NIM_MODIFY])
                for _ in range(4):
                    icon.set_ready(True)
                self.assertEqual(calls, [tray.NIM_MODIFY], "no repeated shell calls while already green")
                self.assertFalse(icon.set_ready(False))
                self.assertFalse(icon.ready)
                self.assertEqual(icon._hicon, normal)
                self.assertEqual(calls, [tray.NIM_MODIFY, tray.NIM_MODIFY])
                for _ in range(4):
                    icon.set_ready(False)
                self.assertEqual(len(calls), 2)
            finally:
                icon.stop()
            self.assertFalse(icon.ready)

    def test_ready_switch_is_ignored_without_green_icon(self):
        icon = tray.TrayIcon(icon_path=FILES / "assets" / "icon.ico", tooltip="No green")
        try:
            normal = icon._hicon
            self.assertFalse(icon.set_ready(True))
            self.assertEqual(icon._hicon, normal)
        finally:
            icon.stop()


if __name__ == "__main__":
    unittest.main()
