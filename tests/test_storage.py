import json
import tempfile
import unittest
from pathlib import Path

import support
import storage
from detection import ValidationError
from support import custom_preset


class StorageTests(unittest.TestCase):
    def test_first_run_seeds_defaults_and_pairing_key(self):
        with tempfile.TemporaryDirectory() as temp:
            data_dir = Path(temp)
            presets = storage.load_presets(data_dir)
            self.assertEqual(len(presets), 4)
            self.assertTrue((data_dir / "presets.json").exists())
            # Settings stay off by default; no registry is touched here.
            settings = storage.load_settings(data_dir)
            self.assertEqual(settings, storage.DEFAULT_SETTINGS)
            self.assertFalse(settings["start_with_windows"])
            self.assertEqual(settings["theme"], "dark")
            key = storage.load_or_create_pairing_key(data_dir)
            self.assertEqual(len(key), 64)
            int(key, 16)  # hex secret
            self.assertEqual(storage.load_or_create_pairing_key(data_dir), key)
            texts = [
                (data_dir / "presets.json").read_text(encoding="utf-8"),
                (data_dir / "settings.json").read_text(encoding="utf-8")
                if (data_dir / "settings.json").exists()
                else "",
            ]
            self.assertNotIn(key, "\n".join(texts))
            self.assertNotIn(key, (data_dir / "pairing.key").read_text(encoding="utf-8").replace(key, ""))

    def test_default_presets_loader_returns_fresh_builtins(self):
        first = storage.load_default_presets()
        self.assertEqual([p["kind"] for p in first],
                         ["fortnite_minimal", "fortnite_lyre", "roblox_lyre", "custom"])
        self.assertEqual([p["id"] for p in first if p.get("source_type") == "builtin"],
                         ["builtin-fortnite-minimal", "builtin-fortnite-lyre", "builtin-roblox-lyre"])
        first[0]["name"] = "Mutated"
        first[0]["buttons"].append({"label": "x", "url": "https://example.com/"})
        second = storage.load_default_presets()
        self.assertEqual(second[0]["name"], "Fortnite")
        self.assertEqual(len(second[0]["buttons"]), 0)

    def test_new_key_is_random_per_data_folder(self):
        with tempfile.TemporaryDirectory() as one, tempfile.TemporaryDirectory() as two:
            key_one = storage.load_or_create_pairing_key(Path(one))
            key_two = storage.load_or_create_pairing_key(Path(two))
            self.assertNotEqual(key_one, key_two)

    def test_save_and_reload_custom_preset(self):
        with tempfile.TemporaryDirectory() as temp:
            data_dir = Path(temp)
            presets = storage.load_presets(data_dir)
            presets.append(custom_preset(id="custom-save", name="Saved Preset"))
            cleaned = storage.save_presets(data_dir, presets)
            self.assertEqual(cleaned[-1]["name"], "Saved Preset")
            reloaded = storage.load_presets(data_dir)
            self.assertEqual(len(reloaded), 5)
            saved = reloaded[-1]
            self.assertEqual(saved["id"], "custom-save")
            self.assertEqual(saved["app_path"], "Minecraft.exe")
            self.assertEqual(saved["website_url"], "https://minecraft.net/")
            self.assertEqual(saved["application_id"], "123456789012345678")

    def test_invalid_save_does_not_overwrite_existing_file(self):
        with tempfile.TemporaryDirectory() as temp:
            data_dir = Path(temp)
            presets = storage.load_presets(data_dir)
            before = (data_dir / "presets.json").read_text(encoding="utf-8")
            presets.append(custom_preset(id="bad", enabled=True, application_id="not-an-id"))
            with self.assertRaises(ValidationError):
                storage.save_presets(data_dir, presets)
            after = (data_dir / "presets.json").read_text(encoding="utf-8")
            self.assertEqual(before, after)

    def test_disabled_draft_can_be_saved_and_reloaded(self):
        with tempfile.TemporaryDirectory() as temp:
            data_dir = Path(temp)
            presets = storage.load_presets(data_dir)
            draft = custom_preset(
                id="custom-draft",
                name="New Preset",
                enabled=False,
                website_url="",
                application_id="",
            )
            presets.append(draft)
            storage.save_presets(data_dir, presets)
            reloaded = storage.load_presets(data_dir)[-1]
            self.assertEqual(reloaded["id"], "custom-draft")
            self.assertEqual(reloaded["enabled"], False)

    def test_corrupt_or_invalid_files_raise_readable_error(self):
        with tempfile.TemporaryDirectory() as temp:
            data_dir = Path(temp)
            (data_dir / "presets.json").write_text("{not json", encoding="utf-8")
            with self.assertRaises(storage.StorageError) as ctx:
                storage.load_presets(data_dir)
            self.assertIn("Could not read", str(ctx.exception))
        with tempfile.TemporaryDirectory() as temp:
            data_dir = Path(temp)
            bad = {"version": 1, "presets": [custom_preset(name="", enabled=True)]}
            (data_dir / "presets.json").write_text(json.dumps(bad), encoding="utf-8")
            with self.assertRaises(storage.StorageError) as ctx:
                storage.load_presets(data_dir)
            self.assertIn("not valid", str(ctx.exception))

    def test_settings_round_trip(self):
        with tempfile.TemporaryDirectory() as temp:
            data_dir = Path(temp)
            self.assertFalse(storage.load_settings(data_dir)["start_with_windows"])
            storage.save_settings(data_dir, {"start_with_windows": True})
            reloaded = storage.load_settings(data_dir)
            self.assertTrue(reloaded["start_with_windows"])
            self.assertEqual(reloaded["theme"], "dark")
            self.assertEqual(reloaded["close_to_tray"], True)
            raw = json.loads((data_dir / "settings.json").read_text(encoding="utf-8"))
            self.assertEqual(raw, storage.normalize_settings({"start_with_windows": True}))
            saved = storage.save_settings(
                data_dir, {"theme": "light", "auto_reconnect": False, "launch_discord": True}
            )
            self.assertEqual(saved["theme"], "light")
            self.assertFalse(saved["auto_reconnect"])
            self.assertTrue(saved["launch_discord"])
            self.assertEqual(storage.load_settings(data_dir)["theme"], "light")
            # Unknown themes fall back to dark instead of breaking the renderer.
            self.assertEqual(storage.save_settings(data_dir, {"theme": "neon"})["theme"], "dark")

    def test_damaged_pairing_key_is_rejected(self):
        with tempfile.TemporaryDirectory() as temp:
            data_dir = Path(temp)
            (data_dir / "pairing.key").write_text("short", encoding="utf-8")
            with self.assertRaises(storage.StorageError):
                storage.load_or_create_pairing_key(data_dir)


if __name__ == "__main__":
    unittest.main()
