import unittest
from unittest import mock

import support

import startup


class StartupCommandTests(unittest.TestCase):
    def test_expected_command_targets_run_vbs_with_startup_flag(self):
        launcher = startup.launcher_path()
        self.assertEqual(launcher.name, "Run.vbs")
        self.assertEqual(launcher.parent, support.ROOT)
        command = startup.expected_startup_command()
        self.assertEqual(command, f'wscript.exe "{launcher}" --startup')

    def test_startup_is_enabled_checks_for_a_stored_command(self):
        with mock.patch.object(startup, "startup_command", return_value=""):
            self.assertFalse(startup.startup_is_enabled())
        with mock.patch.object(startup, "startup_command", return_value="wscript.exe Run.vbs --startup"):
            self.assertTrue(startup.startup_is_enabled())

    def test_old_command_is_upgraded_in_place(self):
        old = f'wscript.exe "{startup.launcher_path()}"'
        new = startup.expected_startup_command()
        written = []
        with mock.patch.object(startup, "startup_command", return_value=old), \
                mock.patch.object(startup, "set_startup", side_effect=written.append):
            from app import App

            fake = type("Fake", (), {})()
            fake.headless = False
            fake.settings = {"start_with_windows": True}
            App._reconcile_startup(fake)
        self.assertEqual(written, [True])
        self.assertNotEqual(old, new)

    def test_reconcile_is_noop_when_headless_or_disabled_or_current(self):
        from app import App

        for headless, value, current in (
            (True, True, "old"),
            (False, False, "old"),
            (False, True, startup.expected_startup_command()),
        ):
            fake = type("Fake", (), {})()
            fake.headless = headless
            fake.settings = {"start_with_windows": value}
            written = []
            with mock.patch.object(startup, "startup_command", return_value=current), \
                    mock.patch.object(startup, "set_startup", side_effect=written.append):
                App._reconcile_startup(fake)
            self.assertEqual(written, [], (headless, value, current))


if __name__ == "__main__":
    unittest.main()
