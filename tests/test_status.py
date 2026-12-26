import http.client
import itertools
import json
import sys
import tempfile
import time
import unittest
from pathlib import Path

from PIL import Image

import support
import storage
from bridge import BrowserTabStore
from paths import APP_NAME, EXTENSION_TIMEOUT_SECONDS
from runtime import RuntimeService
from status_agg import StatusAggregator
from support import custom_preset
import status_icon

FILES = support.ROOT / "files"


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


class StatusAggregatorTests(unittest.TestCase):
    def test_all_eight_combinations(self):
        now = 1060.0
        for discord, bridge, extension in itertools.product((False, True), repeat=3):
            agg = StatusAggregator(extension_timeout=EXTENSION_TIMEOUT_SECONDS)
            seen = 1000.0 if extension else 0.0
            state = agg.evaluate(
                now, discord_connected=discord, bridge_ok=bridge, extension_last_seen=seen
            )
            self.assertEqual(state["discord"], discord)
            self.assertEqual(state["bridge"], bridge)
            self.assertEqual(state["extension"], extension)
            self.assertEqual(state["all_good"], discord and bridge and extension)
            if discord and bridge and extension:
                self.assertEqual(state["missing"], [])
                self.assertEqual(state["tooltip"], f"{APP_NAME} \u2014 everything connected")
            else:
                self.assertTrue(state["tooltip"].startswith(f"{APP_NAME} \u2014 waiting for "))
                expected = []
                if not discord:
                    expected.append("Discord")
                if not bridge:
                    expected.append("bridge")
                if not extension:
                    expected.append("extension")
                self.assertEqual(state["missing"], expected)
                self.assertEqual(state["tooltip"], f"{APP_NAME} \u2014 waiting for " + " / ".join(expected))

    def test_tooltip_names_only_what_is_missing(self):
        agg = StatusAggregator()
        text = lambda **kw: agg.evaluate(1000.5, **kw)["tooltip"]
        self.assertEqual(
            text(discord_connected=True, bridge_ok=True, extension_last_seen=1000.0),
            f"{APP_NAME} \u2014 everything connected",
        )
        self.assertEqual(
            text(discord_connected=True, bridge_ok=True, extension_last_seen=0.0),
            f"{APP_NAME} \u2014 waiting for extension",
        )
        self.assertEqual(
            text(discord_connected=True, bridge_ok=False, extension_last_seen=1000.0),
            f"{APP_NAME} \u2014 waiting for bridge",
        )
        self.assertEqual(
            text(discord_connected=False, bridge_ok=True, extension_last_seen=1000.0),
            f"{APP_NAME} \u2014 waiting for Discord",
        )
        self.assertEqual(
            text(discord_connected=False, bridge_ok=True, extension_last_seen=0.0),
            f"{APP_NAME} \u2014 waiting for Discord / extension",
        )
        self.assertEqual(
            text(discord_connected=False, bridge_ok=False, extension_last_seen=0.0),
            f"{APP_NAME} \u2014 waiting for Discord / bridge / extension",
        )
        self.assertEqual(
            text(discord_connected=False, bridge_ok=False, extension_last_seen=0.0, paused=True),
            f"{APP_NAME} \u2014 paused",
        )

    def test_heartbeat_timeout_is_three_minutes(self):
        self.assertEqual(EXTENSION_TIMEOUT_SECONDS, 180.0)
        agg = StatusAggregator()
        base = dict(discord_connected=True, bridge_ok=True, extension_last_seen=1000.0)
        self.assertTrue(agg.evaluate(1000.0, **base)["extension"])
        self.assertTrue(agg.evaluate(1179.9, **base)["extension"])
        self.assertFalse(agg.evaluate(1180.0, **base)["extension"])
        self.assertFalse(agg.evaluate(1500.0, **base)["extension"])
        self.assertFalse(agg.evaluate(900.0, **base)["extension"], "clock moved backwards")
        self.assertFalse(
            agg.evaluate(1000.0, discord_connected=True, bridge_ok=True, extension_last_seen=0.0)["extension"]
        )

    def test_heartbeat_keeps_state_green_until_timeout(self):
        agg = StatusAggregator()
        common = dict(discord_connected=True, bridge_ok=True)
        state, changed = agg.update(1000.0, extension_last_seen=1000.0, **common)
        self.assertTrue(state["all_good"])
        self.assertTrue(changed)
        for now in (1030.0, 1060.0, 1090.0, 1120.0, 1150.0):
            state, changed = agg.update(now, extension_last_seen=1000.0, **common)
            self.assertTrue(state["all_good"], now)
            self.assertFalse(changed, now)
        state, changed = agg.update(1180.0, extension_last_seen=1000.0, **common)
        self.assertFalse(state["all_good"])
        self.assertTrue(changed)
        self.assertIn("extension", state["missing"])
        state, changed = agg.update(1180.0, extension_last_seen=1180.0, **common)
        self.assertTrue(state["all_good"])
        self.assertTrue(changed)

    def test_switch_fires_on_transitions_not_repeatedly(self):
        agg = StatusAggregator()
        good = dict(discord_connected=True, bridge_ok=True, extension_last_seen=1000.0)
        state, changed = agg.update(1000.0, **good)
        self.assertTrue(state["all_good"] and changed)
        for _ in range(5):
            state, changed = agg.update(1000.0, **good)
            self.assertFalse(changed)
        self.assertTrue(state["changed"] is False)
        state, changed = agg.update(1000.0, discord_connected=False, bridge_ok=True, extension_last_seen=1000.0)
        self.assertFalse(state["all_good"])
        self.assertTrue(changed)
        for _ in range(5):
            state, changed = agg.update(1000.0, discord_connected=False, bridge_ok=True, extension_last_seen=1000.0)
            self.assertFalse(changed)
        state, changed = agg.update(1000.0, **good)
        self.assertTrue(changed)
        self.assertTrue(agg.last_good)
        state, changed = agg.update(1000.0, discord_connected=True, bridge_ok=False, extension_last_seen=1000.0)
        self.assertTrue(changed)
        self.assertFalse(agg.last_good)

    def test_single_signal_flip_updates_tooltip(self):
        agg = StatusAggregator()
        state, changed = agg.update(1000.0, discord_connected=True, bridge_ok=True, extension_last_seen=1000.0)
        self.assertTrue(changed)
        self.assertIn("everything connected", state["tooltip"])
        state, changed = agg.update(1000.0, discord_connected=True, bridge_ok=False, extension_last_seen=1000.0)
        self.assertTrue(changed)
        self.assertIn("waiting for bridge", state["tooltip"])


class ExtensionHeartbeatTests(unittest.TestCase):
    def test_tab_store_tracks_heartbeat_and_timeout(self):
        store = BrowserTabStore()
        self.assertFalse(store.extension_connected(now=100.0))
        self.assertEqual(store.last_seen(), 0.0)
        store.touch(now=100.0)
        self.assertEqual(store.last_seen(), 100.0)
        self.assertTrue(store.extension_connected(now=100.0))
        self.assertTrue(store.extension_connected(now=279.9))
        self.assertFalse(store.extension_connected(now=280.0))
        self.assertEqual(store.snapshot(now=101.0)[0], [], "a ping does not invent tabs")
        store.update([{"id": 1, "url": "https://example.com/", "title": "x"}], now=300.0)
        self.assertEqual(store.last_seen(), 300.0)
        self.assertTrue(store.extension_connected(now=301.0))
        store.clear()
        self.assertEqual(store.last_seen(), 0.0)
        self.assertFalse(store.extension_connected(now=301.0))


class GreenIconTests(unittest.TestCase):
    def test_build_green_icon_from_existing_icon(self):
        source = FILES / "assets" / "icon.ico"
        before = source.read_bytes()
        with tempfile.TemporaryDirectory() as temp:
            dest = Path(temp) / "icon-ready.ico"
            result = status_icon.build_green_icon(source, dest)
            self.assertEqual(result, dest)
            self.assertTrue(dest.is_file())
            with Image.open(dest) as img:
                sizes = set(img.ico.sizes())
                self.assertIn((16, 16), sizes)
                self.assertIn((256, 256), sizes)
                frame = img.ico.getimage((32, 32)).convert("RGBA")
            # Opaque middle of the icon is green-dominant.
            r, g, b, a = frame.getpixel((16, 16))
            self.assertGreater(a, 200)
            self.assertGreater(g, r)
            self.assertGreater(g, b)
            # Transparent corners stay transparent.
            self.assertEqual(frame.getpixel((0, 0))[3], 0)
        self.assertEqual(source.read_bytes(), before, "the source icon must not change")

    def test_tint_keeps_alpha(self):
        img = Image.new("RGBA", (4, 4), (120, 60, 220, 100))
        out = status_icon.tint_green(img)
        r, g, b, a = out.getpixel((0, 0))
        self.assertEqual(a, 100)
        self.assertGreater(g, r)
        self.assertGreater(g, b)


class RuntimeStatusIntegrationTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.data_dir = Path(self.temp.name)
        presets = storage.load_presets(self.data_dir)
        presets.append(
            custom_preset(
                id="custom-desktop-status",
                name="Status Preset",
                source_type="desktop",
                app_path="Minecraft.exe",
                website_url="",
                application_id="123456789012345678",
            )
        )
        storage.save_presets(self.data_dir, presets)
        self.key = storage.load_or_create_pairing_key(self.data_dir)
        self.running = {"minecraft.exe"}
        self.service = RuntimeService(
            self.data_dir,
            self.key,
            port=0,
            process_provider=lambda: set(self.running),
            client_factory=lambda app_id: RecordingClient(app_id),
            discord_probe=lambda: False,
            status_aggregator=StatusAggregator(extension_timeout=1.2),
        )

    def tearDown(self):
        self.service.shutdown()
        self.temp.cleanup()

    def ping(self):
        conn = http.client.HTTPConnection("127.0.0.1", self.service.port, timeout=3)
        try:
            body = b"{}"
            conn.request(
                "POST",
                "/ping",
                body=body,
                headers={
                    "Content-Type": "application/json",
                    "Content-Length": str(len(body)),
                    "X-CustomRPC-Key": self.key,
                },
            )
            response = conn.getresponse()
            response.read()
            return response.status
        finally:
            conn.close()

    def wait_for(self, predicate, timeout=5.0):
        deadline = time.monotonic() + timeout
        last = None
        while time.monotonic() < deadline:
            last = self.service.snapshot()
            if predicate(last):
                return last
            time.sleep(0.05)
        self.fail(f"Timed out waiting for status. Last snapshot: {last}")

    def test_all_good_needs_discord_bridge_and_heartbeat(self):
        self.service.start()
        status = self.wait_for(lambda s: s["live"] and s["discord"] == "Connected")
        self.assertTrue(status["discord_connected"])
        self.assertTrue(status["bridge_ok"])
        self.assertFalse(status["extension_connected"])
        self.assertFalse(status["all_good"], "no extension message yet")
        self.assertIn("waiting for extension", status["tray_tooltip"])

        self.assertEqual(self.ping(), 200)
        status = self.wait_for(lambda s: s["all_good"])
        self.assertTrue(status["extension_connected"])
        self.assertIn("everything connected", status["tray_tooltip"])

        # A second ping while already green changes nothing.
        self.assertEqual(self.ping(), 200)
        again = self.wait_for(lambda s: s["all_good"])
        self.assertTrue(again["all_good"])

        # No new heartbeat: the 1.2 s test timeout drops the status back.
        dropped = self.wait_for(lambda s: not s["all_good"], timeout=4.0)
        self.assertTrue(dropped["extension_connected"] is False and dropped["discord_connected"])

        # A fresh heartbeat turns it green again.
        self.assertEqual(self.ping(), 200)
        self.wait_for(lambda s: s["all_good"])

        # Pausing disconnects Discord IPC, so the icon goes back to normal.
        self.service.set_paused(True)
        paused = self.wait_for(lambda s: s["paused"] and not s["all_good"])
        self.assertFalse(paused["discord_connected"])
        self.assertIn("paused", paused["tray_tooltip"])


if __name__ == "__main__":
    unittest.main()
