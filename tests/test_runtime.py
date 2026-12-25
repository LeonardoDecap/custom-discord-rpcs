import http.client
import json
import tempfile
import threading
import time
import unittest
from pathlib import Path

import support
import storage
from runtime import RuntimeService
from support import custom_preset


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


class RuntimeServiceTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.data_dir = Path(self.temp.name)
        presets = storage.load_presets(self.data_dir)
        presets.append(
            custom_preset(
                id="custom-site",
                name="Site Preset",
                source_type="website",
                website_url="https://minecraft.net/",
                application_id="123456789012345678",
            )
        )
        storage.save_presets(self.data_dir, presets)
        self.key = storage.load_or_create_pairing_key(self.data_dir)
        self.clients = []

        def factory(app_id):
            client = RecordingClient(app_id)
            self.clients.append(client)
            return client

        self.running = set()
        self.service = RuntimeService(
            self.data_dir,
            self.key,
            port=0,
            process_provider=lambda: set(self.running),
            client_factory=factory,
            discord_probe=lambda: False,
        )
        self.clients.clear()

    def tearDown(self):
        if self.service is not None:
            self.service.shutdown()
        self.temp.cleanup()

    def post_tabs(self, tabs, key=None):
        conn = http.client.HTTPConnection("127.0.0.1", self.service.port, timeout=3)
        try:
            body = json.dumps({"tabs": tabs}).encode("utf-8")
            conn.request(
                "POST",
                "/activity",
                body=body,
                headers={
                    "Content-Type": "application/json",
                    "Content-Length": str(len(body)),
                    "X-CustomRPC-Key": key or self.key,
                },
            )
            response = conn.getresponse()
            response.read()
            return response.status
        finally:
            conn.close()

    def wait_for(self, predicate, timeout=4.0):
        deadline = time.monotonic() + timeout
        last = None
        while time.monotonic() < deadline:
            last = self.service.snapshot()
            if predicate(last):
                return last
            time.sleep(0.05)
        self.fail(f"Timed out waiting for status. Last snapshot: {last}")

    def test_threaded_detection_connect_and_shutdown_clear(self):
        self.service.start()
        self.assertIsNotNone(self.service.port)
        status = self.wait_for(lambda s: s["live"])
        self.assertEqual(status["browser_connected"], False)

        # Wrong key is rejected and does not create presence.
        self.assertEqual(self.post_tabs([{"id": 1, "url": "https://minecraft.net/", "title": "Minecraft"}], key="bad"), 403)
        time.sleep(0.4)
        self.assertEqual(self.service.snapshot()["preset"], "None")

        # Valid snapshot triggers website preset and Discord connection.
        self.assertEqual(
            self.post_tabs([
                {"id": 1, "url": "https://www.minecraft.net/en-us", "title": "Minecraft"},
                {"id": 2, "url": "https://example.com/", "title": "Other"},
            ]),
            200,
        )
        status = self.wait_for(lambda s: s["preset"] == "Site Preset" and s["discord"] == "Connected")
        self.assertTrue(status["browser_connected"])
        self.assertEqual(status["tabs_count"], 2)
        self.assertIn("Website:", status["matched_source"])
        self.assertIn("minecraft.net", status["matched_source"])
        self.assertEqual(len(self.clients), 1)
        self.assertEqual(self.clients[0].client_id, "123456789012345678")
        self.assertEqual(self.clients[0].updates[0]["details"], "Testing Minecraft")
        self.assertIn("start", self.clients[0].updates[0])

        # Empty tabs clears presence and closes the client. A short dropout is
        # held for a few seconds first, so wait longer than that hold.
        self.assertEqual(self.post_tabs([]), 200)
        self.wait_for(lambda s: s["preset"] == "None" and s["discord"] == "Disconnected", timeout=8.0)
        self.assertEqual(self.clients[0].cleared, 1)
        self.assertEqual(self.clients[0].closed, 1)

        # Pause / resume works through the service.
        self.post_tabs([{"id": 1, "url": "https://minecraft.net/", "title": "Minecraft"}])
        self.wait_for(lambda s: s["discord"] == "Connected")
        self.service.set_paused(True)
        paused = self.wait_for(lambda s: s["paused"] and s["discord"] == "Paused")
        self.assertIn("Paused", paused["reason"])
        self.service.set_paused(False)
        self.wait_for(lambda s: not s["paused"] and s["discord"] == "Connected")

        # Clean shutdown clears, closes, and stops the HTTP bridge.
        port = self.service.port
        client_count = len(self.clients)
        last_client = self.clients[-1]
        self.service.shutdown()
        self.assertGreaterEqual(last_client.cleared, 1)
        self.assertGreaterEqual(last_client.closed, 1)
        self.assertIsNone(self.service._thread)
        self.assertEqual(self.service.snapshot()["discord"], "Disconnected")
        self.assertEqual(self.service.snapshot()["reason"], "Stopped.")
        conn = http.client.HTTPConnection("127.0.0.1", port, timeout=1)
        with self.assertRaises(OSError):
            conn.request("POST", "/ping", body=b"{}")
            conn.getresponse()
        conn.close()
        self.assertGreaterEqual(client_count, 1)

    def test_snapshot_shows_connecting_state_during_slow_handshake(self):
        release = threading.Event()
        entered = threading.Event()

        def slow_factory(app_id):
            entered.set()
            release.wait(6.0)
            raise ConnectionError("simulated slow handshake")

        presets = [
            custom_preset(
                id="custom-slow",
                name="Slow Preset",
                source_type="desktop",
                app_path="Minecraft.exe",
                website_url="",
                application_id="123456789012345678",
            )
        ]
        service = RuntimeService(
            self.data_dir,
            self.key,
            port=0,
            process_provider=lambda: {"Minecraft.exe"},
            client_factory=slow_factory,
            presets=presets,
        )
        try:
            service.start()
            self.assertTrue(entered.wait(3.0))
            snap = service.snapshot()
            self.assertTrue(snap["live"])
            self.assertEqual(snap["preset"], "Slow Preset")
            self.assertEqual(snap["discord"], "Waiting for Discord")
            self.assertIsNotNone(snap["timer_start"])
        finally:
            release.set()
            service.shutdown()

    def test_desktop_process_detection_and_test_detection(self):
        self.service.start()
        self.wait_for(lambda s: s["live"])
        self.running.add("minecraft.exe")
        preset = custom_preset(
            id="custom-desktop",
            name="Desktop Preset",
            source_type="desktop",
            app_path="Minecraft.exe",
            website_url="",
            application_id="123456789012345678",
        )
        result = self.service.test_detection(preset)
        self.assertTrue(result.matched)
        self.assertIn("Desktop app: Minecraft.exe", result.source_label)
        self.running.clear()
        missing = self.service.test_detection(preset)
        self.assertFalse(missing.matched)
        self.assertIn("not running", missing.reason)

    def test_waiting_for_discord_keeps_preset_and_recovers_with_same_timer(self):
        temp = tempfile.TemporaryDirectory()
        try:
            data_dir = Path(temp.name)
            presets = storage.load_presets(data_dir)
            presets.append(
                custom_preset(
                    id="wait-desktop",
                    name="Waiting Preset",
                    source_type="desktop",
                    app_path="Minecraft.exe",
                    website_url="",
                    details="Waiting",
                    state="",
                    application_id="123456789012345678",
                )
            )
            storage.save_presets(data_dir, presets)
            key = storage.load_or_create_pairing_key(data_dir)
            calls = {"count": 0}
            clients = []

            def flaky_factory(app_id):
                calls["count"] += 1
                if calls["count"] == 1:
                    raise ConnectionError("simulated Discord not ready")
                client = RecordingClient(app_id)
                clients.append(client)
                return client

            running = {"minecraft.exe"}
            service = RuntimeService(
                data_dir,
                key,
                port=0,
                process_provider=lambda: set(running),
                client_factory=flaky_factory,
                discord_probe=lambda: False,
            )

            def wait_local(predicate, timeout=5.0):
                deadline = time.monotonic() + timeout
                last = None
                while time.monotonic() < deadline:
                    last = service.snapshot()
                    if predicate(last):
                        return last
                    time.sleep(0.05)
                self.fail(f"Timed out waiting for status. Last snapshot: {last}")

            try:
                service.start()
                waiting = wait_local(
                    lambda s: s["live"]
                    and s["preset"] == "Waiting Preset"
                    and s["discord"] == "Waiting for Discord"
                )
                self.assertEqual(waiting["matched_source"], "Desktop app: Minecraft.exe")
                self.assertEqual(waiting["publication_error"], "ConnectionError")
                self.assertIsNotNone(waiting["timer_start"])
                timer_start = waiting["timer_start"]
                self.assertGreater(calls["count"], 0)

                connected = wait_local(
                    lambda s: s["preset"] == "Waiting Preset" and s["discord"] == "Connected"
                )
                self.assertEqual(connected["timer_start"], timer_start)
                self.assertEqual(connected["publication_error"], "")
                self.assertEqual(connected["retry_delay"], 0.0)
                self.assertGreaterEqual(len(clients), 1)
                self.assertEqual(clients[0].updates[0]["start"], timer_start)
                self.assertEqual(clients[0].updates[0]["details"], "Waiting")

                running.clear()
                ended = wait_local(
                    lambda s: s["preset"] == "None" and s["discord"] == "Disconnected",
                    timeout=9.0,
                )
                self.assertIsNone(ended["timer_start"])
                self.assertGreaterEqual(clients[0].cleared, 1)
                updates_at_close = len(clients[0].updates)
                time.sleep(0.7)
                self.assertEqual(len(clients[0].updates), updates_at_close)
            finally:
                service.shutdown()
        finally:
            temp.cleanup()

    def test_idle_with_discord_open_reports_ready_not_disconnected(self):
        service = RuntimeService(
            self.data_dir,
            self.key,
            port=0,
            process_provider=lambda: set(),
            client_factory=lambda app_id: RecordingClient(app_id),
            discord_probe=lambda: True,
        )
        try:
            service.start()
            deadline = time.monotonic() + 4.0
            snap = None
            while time.monotonic() < deadline:
                snap = service.snapshot()
                if snap["live"] and snap["discord"] == "Ready":
                    break
                time.sleep(0.05)
            self.assertIsNotNone(snap)
            self.assertTrue(snap["live"])
            self.assertEqual(snap["discord"], "Ready")
            self.assertEqual(snap["preset"], "None")
            self.assertEqual(self.clients, [], "no handshake while nothing matches")
        finally:
            service.shutdown()

    def test_bridge_port_conflict_reports_readable_error(self):
        other = RuntimeService(
            self.data_dir,
            self.key,
            port=self.service.port,
            process_provider=lambda: set(),
            client_factory=lambda app_id: RecordingClient(app_id),
        )
        try:
            self.assertIn("Browser bridge unavailable", other.bridge_error)
            self.assertIsNone(other.bridge)
            # App still works for desktop detection without the bridge.
            self.assertTrue(other.snapshot()["reason"])
        finally:
            other.shutdown()


if __name__ == "__main__":
    unittest.main()
