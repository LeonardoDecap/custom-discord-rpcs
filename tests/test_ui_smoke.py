import json
import os
import subprocess
import tempfile
import unittest
from pathlib import Path

import support

ROOT = support.ROOT
APP = ROOT / "files" / "app.py"
VENV_PYTHON = ROOT / ".venv" / "Scripts" / "python.exe"


def _clean_env(**extra):
    env = dict(os.environ)
    env.pop("CUSTOM_RPC_DATA_DIR", None)
    env.pop("CUSTOM_RPC_PORT", None)
    env.pop("CUSTOM_RPC_SMOKE_QUIT_MS", None)
    env.pop("CUSTOM_RPC_UI_PROBE", None)
    env.pop("CUSTOM_RPC_UI_PROBE_HOLD_MS", None)
    env.update(extra)
    return env


class WindowSmokeTests(unittest.TestCase):
    @unittest.skipUnless(VENV_PYTHON.is_file(), "Run Setup.bat before the window smoke test")
    def test_real_window_starts_and_quits_cleanly(self):
        with tempfile.TemporaryDirectory() as temp:
            data_dir = Path(temp) / "data"
            env = _clean_env()
            result = subprocess.run(
                [
                    str(VENV_PYTHON),
                    str(APP),
                    "--data-dir",
                    str(data_dir),
                    "--port",
                    "0",
                    "--smoke-quit-ms",
                    "900",
                ],
                cwd=str(ROOT),
                env=env,
                capture_output=True,
                text=True,
                timeout=25,
            )
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            self.assertTrue((data_dir / "presets.json").is_file())
            self.assertTrue((data_dir / "pairing.key").is_file())
            key = (data_dir / "pairing.key").read_text(encoding="utf-8").strip()
            presets_text = (data_dir / "presets.json").read_text(encoding="utf-8")
            self.assertNotIn(key, presets_text)
            self.assertNotIn(key, result.stdout + result.stderr)
            self.assertFalse((data_dir / "settings.json").exists(), "settings.json is only written when the user saves")
            self.assertEqual(sorted(p.name for p in data_dir.iterdir()), ["logs", "pairing.key", "presets.json"])
            log_text = (data_dir / "logs" / "app.log").read_text(encoding="utf-8")
            self.assertIn("Starting Custom Discord RPCs", log_text)
            self.assertIn("Application exited", log_text)
            self.assertNotIn(key, log_text)
            self.assertNotIn("Traceback", log_text)
            self.assertNotIn("Traceback", result.stderr)

    @unittest.skipUnless(VENV_PYTHON.is_file(), "Run Setup.bat before the window smoke test")
    def test_corrupt_config_self_heals_on_real_start(self):
        with tempfile.TemporaryDirectory() as temp:
            data_dir = Path(temp) / "data"
            data_dir.mkdir(parents=True)
            (data_dir / "presets.json").write_text("{broken presets", encoding="utf-8")
            (data_dir / "settings.json").write_text("[]", encoding="utf-8")
            (data_dir / "pairing.key").write_text("short", encoding="utf-8")
            env = _clean_env()
            result = subprocess.run(
                [
                    str(VENV_PYTHON),
                    str(APP),
                    "--data-dir",
                    str(data_dir),
                    "--port",
                    "0",
                    "--smoke-quit-ms",
                    "900",
                ],
                cwd=str(ROOT),
                env=env,
                capture_output=True,
                text=True,
                timeout=25,
            )
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            presets = json.loads((data_dir / "presets.json").read_text(encoding="utf-8"))
            self.assertEqual(presets["version"], support.storage.PRESETS_SCHEMA_VERSION)
            self.assertEqual(len(presets["presets"]), 4)
            settings = json.loads((data_dir / "settings.json").read_text(encoding="utf-8"))
            self.assertEqual(settings, support.storage.DEFAULT_SETTINGS)
            key = (data_dir / "pairing.key").read_text(encoding="utf-8").strip()
            self.assertEqual(len(key), 64)
            int(key, 16)
            for name in ("presets.json", "settings.json", "pairing.key"):
                backups = list(data_dir.glob(name + ".corrupt-*"))
                self.assertEqual(len(backups), 1, f"missing backup for {name}")
            preset_backup = list(data_dir.glob("presets.json.corrupt-*"))[0]
            self.assertEqual(preset_backup.read_text(encoding="utf-8"), "{broken presets")
            log_text = (data_dir / "logs" / "app.log").read_text(encoding="utf-8")
            self.assertIn("Recovered damaged", log_text)
            self.assertIn("Backed up damaged", log_text)
            self.assertNotIn(key, log_text)
            self.assertNotIn("Traceback", log_text)

    @unittest.skipUnless(VENV_PYTHON.is_file(), "Run Setup.bat before the window smoke test")
    def test_live_window_probe_all_pages_and_dialogs(self):
        with tempfile.TemporaryDirectory() as temp:
            data_dir = Path(temp) / "data"
            report = Path(temp) / "probe.json"
            env = _clean_env(
                CUSTOM_RPC_UI_PROBE=str(report),
                CUSTOM_RPC_UI_PROBE_HOLD_MS="60",
            )
            result = subprocess.run(
                [
                    str(VENV_PYTHON),
                    str(APP),
                    "--data-dir",
                    str(data_dir),
                    "--port",
                    "0",
                ],
                cwd=str(ROOT),
                env=env,
                capture_output=True,
                text=True,
                timeout=60,
            )
            self.assertNotIn("Traceback", result.stderr)
            self.assertTrue(report.is_file(), result.stdout + result.stderr)
            data = json.loads(report.read_text(encoding="utf-8"))
            self.assertEqual(sorted(data.keys()), ["checks", "errors", "ok"])
            failed = [c for c in data["checks"] if not c.get("ok")]
            self.assertEqual(data["errors"], [], failed)
            self.assertTrue(data["ok"], failed)

            checks = {c["name"]: c for c in data["checks"]}
            expected = (
                "overview_renders", "overview_text", "overview_hotspots", "overview_rows", "overview_reorder_handles",
                "titlebar_installed", "titlebar_rendered", "titlebar_height", "titlebar_title", "titlebar_centered_title",
                "titlebar_controls", "titlebar_controls_right", "titlebar_hotspots_live", "titlebar_page_shifted",
                "titlebar_maximize", "titlebar_maximized_renders", "titlebar_restore",
                "presets_renders", "presets_text", "presets_hotspots", "preset_cards",
                "entry_name", "entry_details", "entry_state", "entry_values", "locked_default_fields_hidden",
                "builtin_detection_editable",
                "preset_select", "preset_select_text",
                "add_preset_added", "add_preset_defaults", "add_preset_selected", "add_preset_entries",
                "add_preset_no_exe_entry",
                "entry_set_updates_draft", "save_invalid_message", "save_invalid_toast", "save_invalid_not_persisted",
                "save_invalid_error_banner",
                "entry_error_cleared_by_edit", "save_valid_clean", "save_valid_preset", "save_valid_persisted",
                "save_valid_toast", "service_received_presets",
                "toggle_enabled_draft", "toggle_enabled_back",
                "custom_official_integration_empty", "custom_no_integration_toggle", "custom_integration_badge",
                "custom_integration_fields", "custom_integration_note", "custom_integration_ignores_default",
                "custom_integration_forces_custom",
                "builtin_integration_toggle", "integration_default_draft", "integration_default_locked",
                "builtin_rule_editable", "builtin_rule_switch",
                "integration_default_note", "builtin_official_integration", "integration_custom_draft",
                "integration_custom_fields", "integration_custom_note", "integration_back_to_default",
                "builtin_minimal_official_integration", "integration_back_to_custom",
                "source_desktop_entries", "source_either_entries", "source_website_entries", "source_switch_keeps_draft",
                "detection_help_open", "detection_help_closed", "test_detection_toast",
                "delete_target_selected", "delete_button_hotspot", "delete_right_click_bound", "delete_dialog_open",
                "delete_dialog_content", "delete_cancel_keeps", "delete_right_click_opens", "delete_confirm_removed",
                "delete_dialog_closed", "delete_toast", "delete_selection_fallback", "delete_others_kept",
                "reset_builtin_delete_hotspot", "reset_builtin_deleted", "reset_builtin_restored",
                "reset_builtin_persisted", "reset_builtin_service", "reset_builtin_order",
                "reset_builtin_custom_kept", "reset_builtin_survivor_kept", "reset_builtin_toast",
                "reset_settings_draft_defaults", "reset_builtin_idempotent",
                "settings_renders", "settings_text", "settings_hotspots", "settings_logs_hotspot",
                "settings_category_updates", "settings_update_toggle_draft", "settings_update_available_view",
                "settings_discard_disabled_when_clean",
                "settings_toggle", "settings_discard_enabled_when_dirty", "settings_unsaved_badge",
                "settings_theme_draft", "settings_discard",
                "settings_category_discord", "settings_auto_reconnect_draft", "settings_category_appearance",
                "settings_category_advanced", "settings_category_helper",
                "settings_light_theme_applied", "settings_saved_file", "settings_saved_values",
                "settings_clean_after_save", "settings_no_registry_edit_in_probe",
                "settings_reset_draft", "settings_dark_restored", "settings_defaults_saved",
                "howto_open", "howto_content", "howto_closed",
                "helper_open", "helper_content", "helper_hides_key", "helper_copy_key", "helper_copy_toast",
                "helper_closed",
                "uninstall_open", "uninstall_content", "uninstall_no_x_close", "uninstall_cancelled",
                "uninstall_cancel_keeps_data",
                "min_size_overview", "min_size_presets", "min_size_settings",
                "overview_back", "focus_ring_render", "click_hotspot_route", "tooltip_renders",
                "report_has_no_pairing_key",
            )
            missing = [name for name in expected if name not in checks]
            self.assertEqual(missing, [])
            for name in expected:
                self.assertTrue(checks[name]["ok"], checks[name])

            key = (data_dir / "pairing.key").read_text(encoding="utf-8").strip()
            self.assertNotIn(key, report.read_text(encoding="utf-8"))
            self.assertNotIn(key, result.stdout + result.stderr)


if __name__ == "__main__":
    unittest.main()
