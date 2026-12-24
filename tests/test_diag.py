import tempfile
import unittest
from pathlib import Path

import support
import diag
from bridge import BrowserTabStore, LocalBridge


class FakeClient:
    seen_ids = []

    def __init__(self, application_id):
        self.client_id = str(application_id)
        self.closed = 0
        self.clear_calls = 0

    def close(self, clear=True):
        self.closed += 1
        if clear:
            self.clear_calls += 1


class FailingClient:
    def __init__(self, application_id):
        raise ConnectionError("simulated: Discord IPC is not reachable")


class DiagTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.data_dir = Path(self.temp.name) / "data"
        self.data_dir.mkdir()
        self.lines = []
        FakeClient.seen_ids = []

    def tearDown(self):
        self.temp.cleanup()

    def run_checks(self, **overrides):
        params = dict(
            out=self.lines.append,
            client_factory=FakeClient,
            pipe_probe=lambda: r"\\.\pipe\discord-ipc-0",
        )
        params.update(overrides)
        port = params.pop("port", 0)
        code = diag.run_diag(self.data_dir, port, **params)
        return code, "\n".join(self.lines)

    def test_all_steps_pass_with_fake_discord_and_real_bridge(self):
        code, text = self.run_checks()
        self.assertEqual(code, 0, text)
        for step in ("config", "discord-pipe", "discord-ipc", "bridge", "extension"):
            self.assertIn(f"[PASS] {step}", text)
        self.assertIn("5 passed, 0 failed", text)
        self.assertEqual(FakeClient.seen_ids, [])
        report = self.data_dir / "diag-report.txt"
        self.assertTrue(report.is_file())
        self.assertEqual(report.read_text(encoding="utf-8").splitlines(), self.lines)
        # Diagnostics must not create or seed configuration files.
        self.assertFalse((self.data_dir / "presets.json").exists())
        self.assertFalse((self.data_dir / "pairing.key").exists())

    def test_missing_discord_reports_fail_with_actionable_fix(self):
        code, text = self.run_checks(pipe_probe=lambda: None, client_factory=FailingClient)
        self.assertEqual(code, 1)
        self.assertIn("[FAIL] discord-pipe", text)
        self.assertIn("Open the Discord desktop app and sign in", text)
        self.assertIn("[FAIL] discord-ipc", text)
        self.assertIn("ConnectionError", text)
        self.assertIn("fix: Open the Discord desktop app", text)
        self.assertIn("[PASS] bridge", text)
        self.assertIn("[PASS] extension", text)
        self.assertIn("3 passed, 2 failed", text)

    def test_handshake_uses_preset_application_id_without_creating_files(self):
        presets = support.default_presets()
        presets[0]["application_id"] = "111111111111111111"
        (self.data_dir / "presets.json").write_text(
            support.json.dumps({"version": 2, "presets": presets}), encoding="utf-8"
        )
        seen = []

        class Recorder(FakeClient):
            def __init__(self, application_id):
                super().__init__(application_id)
                seen.append((self.client_id, self.closed))

        code, text = self.run_checks(client_factory=Recorder)
        self.assertEqual(code, 0, text)
        self.assertEqual(seen, [("111111111111111111", 0)])
        self.assertIn("handshake succeeded with application 111111111111111111", text)

    def test_damaged_config_fails_without_touching_the_file(self):
        bad = self.data_dir / "presets.json"
        bad.write_text("{broken", encoding="utf-8")
        before = bad.read_bytes()
        code, text = self.run_checks()
        self.assertEqual(code, 1)
        self.assertIn("[FAIL] config", text)
        self.assertIn("presets.json", text)
        self.assertIn("fix: Start Custom Discord RPCs once", text)
        self.assertEqual(bad.read_bytes(), before)
        self.assertEqual(sorted(p.name for p in self.data_dir.iterdir() if p.name != "diag-report.txt"),
                         ["presets.json"])

    def test_existing_pairing_key_is_reused(self):
        key = "d" * 64
        (self.data_dir / "pairing.key").write_text(key + "\n", encoding="utf-8")
        code, text = self.run_checks()
        self.assertEqual(code, 0, text)
        self.assertIn("[PASS] extension", text)
        self.assertNotIn("temporary key", text)
        self.assertNotIn(key, text + (self.data_dir / "diag-report.txt").read_text(encoding="utf-8"))
        self.assertEqual((self.data_dir / "pairing.key").read_text(encoding="utf-8"), key + "\n")

    def test_existing_bridge_on_port_is_probed_without_changing_its_tabs(self):
        key = "e" * 64
        store = BrowserTabStore()
        bridge = LocalBridge(key, 0, store)
        bridge.start()
        try:
            code, text = self.run_checks(port=bridge.port, pairing_key=key)
            self.assertEqual(code, 0, text)
            self.assertIn(f"existing bridge on 127.0.0.1:{bridge.port} answered /ping", text)
            self.assertIn("[PASS] extension", text)
            tabs, fresh, _stamp = store.snapshot()
            self.assertEqual(tabs, [], "diagnostics must not write tabs into a running bridge")
            self.assertFalse(fresh)
        finally:
            bridge.stop()

    def test_listener_with_wrong_key_on_port_is_reported(self):
        store = BrowserTabStore()
        bridge = LocalBridge("f" * 64, 0, store)
        bridge.start()
        try:
            code, text = self.run_checks(port=bridge.port, pairing_key="a" * 64)
            self.assertEqual(code, 1)
            self.assertIn("[FAIL] bridge", text)
            self.assertIn("HTTP 403", text)
            self.assertIn("Another program is using the port", text)
            # Pairing protocol is still checked on a temporary ephemeral port.
            self.assertIn("[PASS] extension", text)
        finally:
            bridge.stop()

    def test_missing_extension_files_are_reported(self):
        code, text = self.run_checks(extension_dir=Path(self.temp.name) / "no-extension")
        self.assertEqual(code, 1)
        self.assertIn("[FAIL] extension", text)
        self.assertIn("extension files are missing", text)
        self.assertIn("manifest.json", text)
        self.assertIn("fix: Reinstall the app", text)


if __name__ == "__main__":
    unittest.main()
