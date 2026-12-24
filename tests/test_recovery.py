import json
import tempfile
import unittest
from pathlib import Path

import support
import storage
from support import custom_preset


def _corrupt_backups(data_dir: Path, name: str) -> list[Path]:
    return sorted(data_dir.glob(name + ".corrupt-*"))


class PresetCorruptionTests(unittest.TestCase):
    def _assert_recovers(self, original):
        with tempfile.TemporaryDirectory() as temp:
            data_dir = Path(temp)
            path = data_dir / "presets.json"
            if isinstance(original, bytes):
                path.write_bytes(original)
            else:
                path.write_text(original, encoding="utf-8")
            presets, event = storage.load_or_recover_presets(data_dir)
            self.assertEqual(len(presets), 4)
            self.assertEqual(
                [p["id"] for p in presets if p.get("source_type") == "builtin"],
                ["builtin-fortnite-minimal", "builtin-fortnite-lyre", "builtin-roblox-lyre"],
            )
            self.assertIsNotNone(event)
            self.assertEqual(event["file"], "presets.json")
            self.assertEqual(event["kind"], "presets")
            backups = _corrupt_backups(data_dir, "presets.json")
            self.assertEqual(len(backups), 1, "damaged file must be renamed aside")
            self.assertIn(backups[0].name, event["backup"])
            self.assertTrue(event["message"])
            # The app keeps working with the regenerated defaults.
            reloaded = storage.load_presets(data_dir)
            self.assertEqual(reloaded, presets)
            self.assertIsNone(storage.load_or_recover_presets(data_dir)[1])

    def test_empty_file_recovers(self):
        self._assert_recovers("")

    def test_whitespace_only_file_recovers(self):
        self._assert_recovers("   \n\t ")

    def test_invalid_json_recovers(self):
        self._assert_recovers("{not json")

    def test_truncated_file_recovers(self):
        self._assert_recovers('{"version": 2, "presets": [{"id": "x", "name": "Cut')

    def test_wrong_top_level_type_recovers(self):
        self._assert_recovers(json.dumps(["not", "an", "object"]))

    def test_presets_not_a_list_recovers(self):
        self._assert_recovers(json.dumps({"version": 2, "presets": {"id": "x"}}))

    def test_invalid_preset_field_types_recover(self):
        bad = {"version": 2, "presets": [custom_preset(id="bad", enabled=True, name="")]}
        self._assert_recovers(json.dumps(bad))

    def test_non_utf8_bytes_recover(self):
        self._assert_recovers(b'{"version": 2, "presets": [\xff\xfe\x00]}')

    def test_missing_file_seeds_defaults_without_a_recovery_event(self):
        with tempfile.TemporaryDirectory() as temp:
            data_dir = Path(temp)
            presets, event = storage.load_or_recover_presets(data_dir)
            self.assertIsNone(event)
            self.assertEqual(len(presets), 4)
            self.assertEqual(_corrupt_backups(data_dir, "presets.json"), [])


class PairingKeyCorruptionTests(unittest.TestCase):
    def _assert_recovers(self, original):
        with tempfile.TemporaryDirectory() as temp:
            data_dir = Path(temp)
            path = data_dir / "pairing.key"
            if isinstance(original, bytes):
                path.write_bytes(original)
            else:
                path.write_text(original, encoding="utf-8")
            key, event = storage.load_or_recover_pairing_key(data_dir)
            self.assertEqual(len(key), 64)
            int(key, 16)
            self.assertIsNotNone(event)
            self.assertEqual(event["file"], "pairing.key")
            self.assertEqual(event["kind"], "pairing")
            backups = _corrupt_backups(data_dir, "pairing.key")
            self.assertEqual(len(backups), 1)
            self.assertEqual(backups[0].name, event["backup"])
            self.assertEqual(path.read_text(encoding="utf-8").strip(), key)
            # Next start uses the new key with no further recovery.
            again, second_event = storage.load_or_recover_pairing_key(data_dir)
            self.assertEqual(again, key)
            self.assertIsNone(second_event)

    def test_short_key_recovers(self):
        self._assert_recovers("abc123\n")

    def test_empty_key_file_recovers(self):
        self._assert_recovers("")

    def test_non_hex_key_recovers(self):
        self._assert_recovers("z" * 64)

    def test_bad_encoding_key_recovers(self):
        self._assert_recovers(b"\xff\xfe\x80\x81" * 20)

    def test_new_key_differs_from_damaged_key(self):
        with tempfile.TemporaryDirectory() as temp:
            data_dir = Path(temp)
            damaged = "g" * 64  # not hex
            (data_dir / "pairing.key").write_text(damaged, encoding="utf-8")
            key, event = storage.load_or_recover_pairing_key(data_dir)
            self.assertIsNotNone(event)
            self.assertNotEqual(key, damaged)
            backup = _corrupt_backups(data_dir, "pairing.key")[0]
            self.assertEqual(backup.read_text(encoding="utf-8"), damaged)


class SettingsCorruptionTests(unittest.TestCase):
    def _assert_recovers(self, original):
        with tempfile.TemporaryDirectory() as temp:
            data_dir = Path(temp)
            path = data_dir / "settings.json"
            if isinstance(original, bytes):
                path.write_bytes(original)
            else:
                path.write_text(original, encoding="utf-8")
            settings, event = storage.load_or_recover_settings(data_dir)
            self.assertEqual(settings, storage.DEFAULT_SETTINGS)
            self.assertIsNotNone(event)
            self.assertEqual(event["file"], "settings.json")
            self.assertEqual(event["kind"], "settings")
            backups = _corrupt_backups(data_dir, "settings.json")
            self.assertEqual(len(backups), 1)
            self.assertEqual(backups[0].name, event["backup"])
            self.assertEqual(json.loads(path.read_text(encoding="utf-8")), storage.DEFAULT_SETTINGS)
            self.assertEqual(storage.load_settings(data_dir), storage.DEFAULT_SETTINGS)
            self.assertIsNone(storage.load_or_recover_settings(data_dir)[1])

    def test_empty_file_recovers(self):
        self._assert_recovers("")

    def test_invalid_json_recovers(self):
        self._assert_recovers("{settings")

    def test_truncated_file_recovers(self):
        self._assert_recovers('{"start_with_windows": tru')

    def test_wrong_type_recovers(self):
        self._assert_recovers(json.dumps(["start_with_windows"]))

    def test_non_utf8_bytes_recover(self):
        self._assert_recovers(b"\xff\xfe\x00\x01")

    def test_valid_settings_are_not_reset(self):
        with tempfile.TemporaryDirectory() as temp:
            data_dir = Path(temp)
            storage.save_settings(data_dir, {"theme": "light", "start_with_windows": True})
            settings, event = storage.load_or_recover_settings(data_dir)
            self.assertIsNone(event)
            self.assertEqual(settings["theme"], "light")
            self.assertTrue(settings["start_with_windows"])


class MigrationTests(unittest.TestCase):
    def test_upgrade_from_0_1_0_data_keeps_settings_and_presets(self):
        """A 0.1.0 data folder (flat settings, presets schema 1) upgrades in place."""
        with tempfile.TemporaryDirectory() as temp:
            data_dir = Path(temp)
            old_settings = {
                "start_with_windows": True,
                "start_minimized": False,
                "close_to_tray": True,
                "notify_on_activate": True,
                "auto_reconnect": False,
                "launch_discord": True,
                "theme": "light",
            }
            (data_dir / "settings.json").write_text(json.dumps(old_settings), encoding="utf-8")
            old_presets = storage.load_default_presets()
            old_presets.append(custom_preset(id="custom-old", name="Old Custom"))
            (data_dir / "presets.json").write_text(
                json.dumps({"version": 1, "presets": old_presets}), encoding="utf-8"
            )
            (data_dir / "pairing.key").write_text("c" * 64 + "\n", encoding="utf-8")

            settings, settings_event = storage.load_or_recover_settings(data_dir)
            self.assertIsNone(settings_event)
            self.assertEqual(settings, storage.normalize_settings(old_settings))
            self.assertTrue(settings["start_with_windows"])
            self.assertTrue(settings["notify_on_activate"])
            self.assertFalse(settings["auto_reconnect"])
            self.assertTrue(settings["launch_discord"])
            self.assertEqual(settings["theme"], "light")
            self.assertEqual(settings["schema_version"], storage.SETTINGS_SCHEMA_VERSION)
            self.assertTrue((data_dir / "settings.json.v0.1.bak").is_file())

            presets, presets_event = storage.load_or_recover_presets(data_dir)
            self.assertIsNone(presets_event)
            self.assertEqual(len(presets), 5)
            self.assertEqual(presets[-1]["id"], "custom-old")
            self.assertTrue((data_dir / "presets.json.v1.bak").is_file())
            migrated = json.loads((data_dir / "presets.json").read_text(encoding="utf-8"))
            self.assertEqual(migrated["version"], storage.PRESETS_SCHEMA_VERSION)

            key, key_event = storage.load_or_recover_pairing_key(data_dir)
            self.assertIsNone(key_event)
            self.assertEqual(key, "c" * 64)

            # A second start does not migrate or back up again.
            self.assertIsNone(storage.load_or_recover_settings(data_dir)[1])
            self.assertIsNone(storage.load_or_recover_presets(data_dir)[1])

    def test_unknown_settings_keys_are_dropped_and_bad_theme_falls_back(self):
        with tempfile.TemporaryDirectory() as temp:
            data_dir = Path(temp)
            payload = {
                "schema_version": storage.SETTINGS_SCHEMA_VERSION,
                "theme": "neon",
                "start_with_windows": 1,
                "legacy_option": True,
            }
            (data_dir / "settings.json").write_text(json.dumps(payload), encoding="utf-8")
            settings, event = storage.load_or_recover_settings(data_dir)
            self.assertIsNone(event)
            self.assertEqual(settings["theme"], "dark")
            self.assertIs(settings["start_with_windows"], True)
            self.assertNotIn("legacy_option", settings)


class CheckConfigTests(unittest.TestCase):
    def test_check_config_reports_problems_without_modifying_files(self):
        with tempfile.TemporaryDirectory() as temp:
            data_dir = Path(temp)
            (data_dir / "pairing.key").write_text("short", encoding="utf-8")
            (data_dir / "presets.json").write_text("{broken", encoding="utf-8")
            (data_dir / "settings.json").write_text("[]", encoding="utf-8")
            before = {p.name: p.read_bytes() for p in data_dir.iterdir()}
            problems = storage.check_config(data_dir)
            self.assertEqual(len(problems), 3)
            self.assertTrue(any("pairing.key" in p for p in problems))
            self.assertTrue(any("presets.json" in p for p in problems))
            self.assertTrue(any("settings.json" in p for p in problems))
            after = {p.name: p.read_bytes() for p in data_dir.iterdir()}
            self.assertEqual(before, after)

    def test_check_config_is_clean_for_a_fresh_folder(self):
        with tempfile.TemporaryDirectory() as temp:
            data_dir = Path(temp)
            storage.load_presets(data_dir)
            storage.load_or_create_pairing_key(data_dir)
            self.assertEqual(storage.check_config(data_dir), [])


if __name__ == "__main__":
    unittest.main()
