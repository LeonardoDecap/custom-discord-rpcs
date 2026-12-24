import asyncio
import http.client
import json
import sys
import tempfile
import threading
import time
import types
import unittest
from pathlib import Path
from unittest import mock

import support
import applog
import paths
import presence
import startup
import storage
from runtime import RuntimeService
from support import custom_preset
from windowing import Monitor, centered_rect, clamp_rect, is_rect_visible


class RecordingClient:
    def __init__(self, application_id):
        self.client_id = str(application_id)
        self.updates = []
        self.cleared = 0
        self.closed = 0

    def update(self, fields):
        self.updates.append(dict(fields))
        return {"application_id": self.client_id}

    def clear(self):
        self.cleared += 1

    def close(self):
        self.closed += 1


class WindowingTests(unittest.TestCase):
    def setUp(self):
        # Primary on the right, a secondary monitor at negative x.
        self.primary = Monitor(0, 0, 1920, 1040, True)
        self.left = Monitor(-1280, 0, 0, 984, False)
        self.monitors = [self.primary, self.left]

    def test_centered_rect_uses_primary_work_area(self):
        x, y, w, h = centered_rect(1500, 860, self.monitors, y_offset=-18)
        self.assertEqual((w, h), (1500, 860))
        self.assertEqual(x, 210)
        self.assertEqual(y, 72)

    def test_off_screen_rect_is_clamped_into_a_visible_monitor(self):
        x, y, w, h = clamp_rect(9000, -500, 800, 600, self.monitors)
        self.assertEqual((x, y, w, h), (1120, 0, 800, 600))
        self.assertTrue(is_rect_visible(x, y, w, h, self.monitors))

    def test_rect_on_secondary_monitor_stays_there(self):
        x, y, w, h = clamp_rect(-1200, 50, 800, 600, self.monitors)
        self.assertEqual((x, y, w, h), (-1200, 50, 800, 600))
        self.assertTrue(is_rect_visible(x, y, w, h, self.monitors))

    def test_rect_between_monitors_snaps_to_the_one_with_more_overlap(self):
        x, y, w, h = clamp_rect(-100, 50, 800, 600, self.monitors)
        self.assertEqual((x, y, w, h), (0, 50, 800, 600))

    def test_window_larger_than_monitor_is_shrunk_to_fit(self):
        small = [Monitor(0, 0, 1024, 728, True)]
        x, y, w, h = centered_rect(1500, 860, small)
        self.assertEqual((x, y, w, h), (0, 0, 1024, 728))

    def test_no_monitors_keeps_the_requested_rectangle(self):
        self.assertEqual(clamp_rect(10, 20, 300, 400, []), (10, 20, 300, 400))
        self.assertTrue(is_rect_visible(10, 20, 300, 400, []))

    def test_visibility_needs_enough_pixels_on_a_monitor(self):
        self.assertFalse(is_rect_visible(5000, 5000, 800, 600, self.monitors))
        self.assertTrue(is_rect_visible(1900, 0, 800, 600, self.monitors))


class StartupRegistryTests(unittest.TestCase):
    def _fake_winreg(self, *, create_error=None, query_error=None, set_error=None,
                     delete_error=None, values=None):
        module = types.ModuleType("winreg")
        module.HKEY_CURRENT_USER = object()
        module.REG_SZ = 1
        store = dict(values or {})
        module.store = store

        class _Key:
            def __enter__(self):
                return self

            def __exit__(self, *exc_info):
                return False

        def OpenKey(root, path):
            if query_error is not None:
                raise query_error
            return _Key()

        def CreateKey(root, path):
            if create_error is not None:
                raise create_error
            return _Key()

        def QueryValueEx(key, name):
            if name in store:
                return store[name], 1
            raise FileNotFoundError(name)

        def SetValueEx(key, name, reserved, kind, value):
            if set_error is not None:
                raise set_error
            store[name] = value

        def DeleteValue(key, name):
            if delete_error is not None:
                raise delete_error
            if name not in store:
                raise FileNotFoundError(name)
            del store[name]

        module.OpenKey = OpenKey
        module.CreateKey = CreateKey
        module.QueryValueEx = QueryValueEx
        module.SetValueEx = SetValueEx
        module.DeleteValue = DeleteValue
        return module

    def _with_winreg(self, module):
        return mock.patch.dict(sys.modules, {"winreg": module})

    def test_enable_and_disable_write_and_remove_the_current_command(self):
        fake = self._fake_winreg()
        with self._with_winreg(fake):
            startup.set_startup(True)
            self.assertEqual(fake.store[startup.RUN_VALUE_NAME], startup.expected_startup_command())
            self.assertTrue(startup.startup_is_enabled())
            startup.set_startup(False)
            self.assertNotIn(startup.RUN_VALUE_NAME, fake.store)
            self.assertFalse(startup.startup_is_enabled())
            # Disabling when the value is already gone is not an error.
            startup.set_startup(False)

    def test_registry_write_failure_raises_readable_error(self):
        fake = self._fake_winreg(set_error=PermissionError("access denied"))
        with self._with_winreg(fake):
            with self.assertRaises(startup.StartupError) as ctx:
                startup.set_startup(True)
        self.assertIn("Windows sign-in setting", str(ctx.exception))
        self.assertIn("access denied", str(ctx.exception))

    def test_registry_create_key_failure_raises_readable_error(self):
        fake = self._fake_winreg(create_error=OSError("registry is locked"))
        with self._with_winreg(fake):
            with self.assertRaises(startup.StartupError):
                startup.set_startup(False)

    def test_registry_delete_failure_raises_readable_error(self):
        fake = self._fake_winreg(delete_error=PermissionError("denied"))
        with self._with_winreg(fake):
            with self.assertRaises(startup.StartupError):
                startup.set_startup(False)

    def test_registry_read_failure_raises_readable_error(self):
        fake = self._fake_winreg(query_error=PermissionError("denied"))
        with self._with_winreg(fake):
            with self.assertRaises(startup.StartupError):
                startup.startup_command()

    def test_missing_value_reads_as_empty(self):
        fake = self._fake_winreg()
        with self._with_winreg(fake):
            self.assertEqual(startup.startup_command(), "")

    def test_frozen_build_registers_the_exe_not_run_vbs(self):
        exe = r"C:\Apps\Custom Discord RPCs\Custom Discord RPCs.exe"
        with mock.patch.object(sys, "frozen", True, create=True), \
                mock.patch.object(sys, "executable", exe):
            self.assertEqual(startup.launcher_path(), Path(exe))
            self.assertEqual(startup.expected_startup_command(), f'"{exe}" --startup')


class FrozenPathTests(unittest.TestCase):
    def test_frozen_paths_use_the_bundle_folder(self):
        fake_meipass = r"C:\Apps\Custom Discord RPCs\_internal"
        exe = r"C:\Apps\Custom Discord RPCs\Custom Discord RPCs.exe"
        with mock.patch.object(sys, "frozen", True, create=True), \
                mock.patch.object(sys, "_MEIPASS", fake_meipass, create=True), \
                mock.patch.object(sys, "executable", exe):
            self.assertEqual(paths.files_dir(), Path(fake_meipass))
            self.assertEqual(paths.app_root(), Path(exe).parent)
            self.assertTrue(paths.is_frozen())

    def test_dev_paths_point_at_the_source_tree(self):
        self.assertFalse(paths.is_frozen())
        self.assertEqual(paths.files_dir(), support.FILES)
        self.assertEqual(paths.app_root(), support.ROOT)


class IpcLookupTests(unittest.TestCase):
    def test_find_ipc_pipe_returns_first_existing_pipe(self):
        with mock.patch.object(presence, "_pipe_exists", side_effect=lambda path: path.endswith("discord-ipc-3")):
            self.assertEqual(presence.find_ipc_pipe(), r"\\.\pipe\discord-ipc-3")
            self.assertEqual(presence.find_ipc_pipe("3"), r"\\.\pipe\discord-ipc-3")
            self.assertIsNone(presence.find_ipc_pipe("7"))

    def test_find_ipc_pipe_returns_none_when_discord_is_not_running(self):
        with mock.patch.object(presence, "_pipe_exists", return_value=False):
            self.assertIsNone(presence.find_ipc_pipe())

    def test_pypresence_handshake_uses_the_app_pipe_lookup(self):
        import pypresence.baseclient as baseclient

        presence._use_own_ipc_lookup()
        self.assertIs(baseclient.get_ipc_path, presence.find_ipc_pipe)
        presence._use_own_ipc_lookup()  # idempotent
        self.assertIs(baseclient.get_ipc_path, presence.find_ipc_pipe)

    def test_ipc_pipe_candidates_keep_index_order(self):
        wanted = ("discord-ipc-0", "discord-ipc-2")
        with mock.patch.object(presence, "_pipe_exists", side_effect=lambda path: path.endswith(wanted)):
            self.assertEqual(
                presence.ipc_pipe_candidates(),
                [(0, r"\\.\pipe\discord-ipc-0"), (2, r"\\.\pipe\discord-ipc-2")],
            )
            self.assertEqual(presence.find_ipc_pipe(), r"\\.\pipe\discord-ipc-0")

    def test_client_tries_every_pipe_when_the_first_handshake_fails(self):
        tried = []

        class FakeRpc:
            def __init__(self, client_id, **kwargs):
                self.client_id = client_id
                self.pipe = kwargs.get("pipe")
                self.loop = kwargs.get("loop")
                self.sock_writer = None

            async def handshake(self):
                tried.append(self.pipe)
                if self.pipe == "0":
                    raise TimeoutError("simulated slow pipe")
                return None

            def send_data(self, *args):
                return None

        with mock.patch.object(
            presence, "ipc_pipe_candidates", return_value=[(0, "pipe-0"), (2, "pipe-2")]
        ), mock.patch("pypresence.Presence", FakeRpc):
            client = presence.PypresenceClient("1578202618239393863")
            try:
                self.assertEqual(tried, ["0", "2"])
                self.assertEqual(client.pipe, 2)
                self.assertEqual(client.client_id, "1578202618239393863")
            finally:
                client.close(clear=False)

    def test_client_reports_discord_not_found_when_no_pipe_exists(self):
        with mock.patch.object(presence, "ipc_pipe_candidates", return_value=[]):
            with self.assertRaises(Exception) as ctx:
                presence.PypresenceClient("1578202618239393863")
        self.assertEqual(type(ctx.exception).__name__, "DiscordNotFound")
        self.assertGreaterEqual(presence.PypresenceClient.HANDSHAKE_TIMEOUT, 31.0)

    def test_cancel_handshake_returns_at_once_and_skips_other_pipes(self):
        started = threading.Event()

        class SlowRpc:
            def __init__(self, client_id, **kwargs):
                self.loop = kwargs.get("loop")
                self.sock_writer = None

            async def handshake(self):
                started.set()
                await asyncio.sleep(30)

        def cancel_soon():
            started.wait(5.0)
            presence.cancel_handshakes()

        with mock.patch.object(
            presence, "ipc_pipe_candidates", return_value=[(0, "pipe-0"), (1, "pipe-1")]
        ), mock.patch("pypresence.Presence", SlowRpc):
            canceller = threading.Thread(target=cancel_soon, daemon=True)
            canceller.start()
            began = time.monotonic()
            with self.assertRaises(ConnectionAbortedError):
                presence.PypresenceClient("1578202618239393863")
            elapsed = time.monotonic() - began
            canceller.join(timeout=2.0)
        self.assertTrue(started.is_set())
        self.assertLess(elapsed, 5.0)


class ResumeTests(unittest.TestCase):
    def test_clock_jump_after_sleep_restarts_bridge_and_reconnects_discord(self):
        with tempfile.TemporaryDirectory() as temp:
            data_dir = Path(temp)
            presets = storage.load_presets(data_dir)
            presets.append(
                custom_preset(
                    id="resume-desktop",
                    name="Resume Preset",
                    source_type="desktop",
                    app_path="Minecraft.exe",
                    website_url="",
                    application_id="123456789012345678",
                )
            )
            storage.save_presets(data_dir, presets)
            key = storage.load_or_create_pairing_key(data_dir)
            clients = []

            def factory(app_id):
                client = RecordingClient(app_id)
                clients.append(client)
                return client

            service = RuntimeService(
                data_dir, key, port=0,
                process_provider=lambda: {"minecraft.exe"},
                client_factory=factory,
            )
            try:
                # Simulate the bridge losing its listener and the worker missing its retry.
                service.bridge.stop()
                service.runtime.retry_at = float("inf")
                service.runtime.retry_delay = 3.0
                service._last_tick = time.time() - 30.0
                service._tick(time.time())
                self.assertIsNotNone(service.bridge)
                self.assertTrue(service.bridge.is_alive(), "the bridge must be re-created after resume")
                self.assertEqual(service.runtime.retry_at, 0.0)
                self.assertEqual(service.runtime.discord, "Connected")
                self.assertEqual(len(clients), 1)
                # The restarted bridge is reachable with the pairing key.
                conn = http.client.HTTPConnection("127.0.0.1", service.port, timeout=3)
                try:
                    body = b"{}"
                    conn.request(
                        "POST", "/ping", body=body,
                        headers={"Content-Type": "application/json",
                                 "Content-Length": str(len(body)),
                                 "X-CustomRPC-Key": key},
                    )
                    response = conn.getresponse()
                    payload = json.loads(response.read())
                    self.assertEqual(response.status, 200)
                    self.assertTrue(payload["ok"])
                finally:
                    conn.close()
            finally:
                service.shutdown()

    def test_on_resume_recreates_a_stopped_bridge(self):
        with tempfile.TemporaryDirectory() as temp:
            data_dir = Path(temp)
            key = storage.load_or_create_pairing_key(data_dir)
            service = RuntimeService(
                data_dir, key, port=0,
                process_provider=lambda: set(),
                client_factory=lambda app_id: RecordingClient(app_id),
            )
            try:
                service.bridge.stop()
                service.on_resume()
                self.assertTrue(service.bridge.is_alive())
                self.assertEqual(service.snapshot()["bridge_error"], "")
            finally:
                service.shutdown()


if __name__ == "__main__":
    unittest.main()
