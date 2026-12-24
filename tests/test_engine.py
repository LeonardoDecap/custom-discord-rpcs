import unittest

import support
from engine import HOLD_SECONDS, Engine
from support import custom_preset, tab


FORTNITE_XBOX = tab(
    "https://www.xbox.com/en-US/play/games/fortnite/bt5p2x999vh2",
    "Fortnite | Xbox Cloud Gaming",
    1,
)
FORTNITE_GFN = tab(
    "https://play.geforcenow.com/games?cmsId=100013311",
    "Fortnite on GeForce NOW",
    2,
)


class EngineTests(unittest.TestCase):
    def setUp(self):
        self.presets = support.default_presets()
        self.engine = Engine()

    def test_fortnite_minimal_switch_to_lyre_keeps_timer(self):
        minimal = self.engine.step(1000.0, self.presets, set(), [FORTNITE_XBOX], True)
        self.assertEqual(minimal.preset["name"], "Fortnite")
        self.assertEqual(minimal.application_id, "1578202618239393863")
        self.assertEqual(minimal.start, 1000)
        self.assertIn("Xbox Cloud Gaming", minimal.matched_source)
        self.assertIn("not running", minimal.reason)

        with_lyre = self.engine.step(1010.0, self.presets, {"lyre.exe"}, [FORTNITE_XBOX], True)
        self.assertEqual(with_lyre.preset["name"], "Fortnite with Lyre")
        self.assertEqual(with_lyre.application_id, "1578510299869216919")
        self.assertEqual(with_lyre.start, 1000, "timer must stay when Lyre starts")
        self.assertIn("Lyre.exe is running", with_lyre.reason)

        back = self.engine.step(1020.0, self.presets, set(), [FORTNITE_XBOX], True)
        self.assertEqual(back.preset["name"], "Fortnite")
        self.assertEqual(back.start, 1000, "timer must stay when Lyre closes")

        # GeForce NOW tab also matches the same Fortnite group.
        gfn = self.engine.step(1025.0, self.presets, set(), [FORTNITE_GFN], True)
        self.assertEqual(gfn.preset["name"], "Fortnite")
        self.assertEqual(gfn.start, 1000)
        self.assertIn("GeForce NOW", gfn.matched_source)

    def test_short_dropout_keeps_fortnite_presence_and_timer(self):
        first = self.engine.step(1000.0, self.presets, set(), [FORTNITE_XBOX], True)
        self.assertEqual(first.start, 1000)
        # One browser-helper report without the tab must not clear the presence.
        gap = self.engine.step(1001.5, self.presets, set(), [], True)
        self.assertEqual(gap.preset["name"], "Fortnite")
        self.assertEqual(gap.start, 1000)
        back = self.engine.step(1002.5, self.presets, set(), [FORTNITE_XBOX], True)
        self.assertEqual(back.start, 1000)
        # Continuous empty reports still clear once the hold time is over.
        held = self.engine.step(1002.5 + HOLD_SECONDS - 0.5, self.presets, set(), [], True)
        self.assertEqual(held.preset["name"], "Fortnite")
        gone = self.engine.step(1002.5 + HOLD_SECONDS + 0.1, self.presets, set(), [], True)
        self.assertIsNone(gone.preset)
        self.assertNotIn("fortnite", gone.group_starts)

    def test_roblox_without_lyre_clears_without_holding(self):
        self.engine.step(2000.0, self.presets, {"robloxplayerbeta.exe", "lyre.exe"}, [], True)
        no_lyre = self.engine.step(2001.0, self.presets, {"robloxplayerbeta.exe"}, [], True)
        self.assertIsNone(no_lyre.preset)
        self.assertEqual(no_lyre.group_starts.get("roblox"), 2000)

    def test_fortnite_clears_and_resets_timer_when_tab_closes(self):
        first = self.engine.step(1000.0, self.presets, set(), [FORTNITE_XBOX], True)
        self.assertEqual(first.start, 1000)
        closed = self.engine.step(1005.0, self.presets, set(), [], True)
        self.assertIsNone(closed.preset)
        self.assertIsNone(closed.application_id)
        self.assertNotIn("fortnite", closed.group_starts)
        self.assertIn("No enabled preset matched", closed.reason)
        reopened = self.engine.step(1030.0, self.presets, set(), [FORTNITE_XBOX], True)
        self.assertEqual(reopened.start, 1030, "new session gets a new timer")

    def test_idle_catalog_pages_do_not_select_fortnite(self):
        idle = [
            tab("https://play.geforcenow.com/games", "NVIDIA GeForce NOW", 1),
            tab("https://www.xbox.com/en-US/play", "Xbox Cloud Gaming", 2),
        ]
        result = self.engine.step(1000.0, self.presets, set(), idle, True)
        self.assertIsNone(result.preset)
        self.assertIsNone(result.application_id)
        self.assertNotIn("fortnite", result.group_starts)

    def test_roblox_with_lyre_and_no_presence_without_lyre(self):
        result = self.engine.step(
            2000.0, self.presets, {"robloxplayerbeta.exe", "lyre.exe"}, [], True
        )
        self.assertEqual(result.preset["name"], "Roblox with Lyre")
        self.assertEqual(result.application_id, "1579294702530728066")
        self.assertEqual(result.start, 2000)
        self.assertIn("RobloxPlayerBeta.exe + Lyre.exe", result.matched_source)

        # Lyre closes: presence is cleared, but the Roblox timer is kept.
        no_lyre = self.engine.step(2010.0, self.presets, {"robloxplayerbeta.exe"}, [], True)
        self.assertIsNone(no_lyre.preset)
        self.assertEqual(no_lyre.game, "None")
        self.assertEqual(no_lyre.group_starts.get("roblox"), 2000)
        self.assertIn("No custom Roblox presence", no_lyre.reason)

        # Lyre returns: same timer.
        back = self.engine.step(
            2020.0, self.presets, {"robloxplayerbeta.exe", "lyre.exe"}, [], True
        )
        self.assertEqual(back.preset["name"], "Roblox with Lyre")
        self.assertEqual(back.start, 2000)

        # Lyre closes again, then Roblox closes: timer resets.
        self.engine.step(2025.0, self.presets, {"robloxplayerbeta.exe"}, [], True)
        closed = self.engine.step(2030.0, self.presets, set(), [], True)
        self.assertIsNone(closed.preset)
        self.assertNotIn("roblox", closed.group_starts)
        reopened = self.engine.step(
            2040.0, self.presets, {"robloxplayerbeta.exe", "lyre.exe"}, [], True
        )
        self.assertEqual(reopened.start, 2040)

    def test_fortnite_has_priority_over_roblox(self):
        result = self.engine.step(
            3000.0,
            self.presets,
            {"robloxplayerbeta.exe", "lyre.exe"},
            [FORTNITE_XBOX],
            True,
        )
        self.assertEqual(result.preset["name"], "Fortnite with Lyre")
        self.assertEqual(result.start, 3000)

        # Roblox timer starts while Roblox is running, independent of Fortnite.
        self.engine.step(
            3010.0, self.presets, {"robloxplayerbeta.exe", "lyre.exe"}, [FORTNITE_XBOX], True
        )
        # Closing Fortnite reveals Roblox with its own timer.
        after = self.engine.step(
            3020.0, self.presets, {"robloxplayerbeta.exe", "lyre.exe"}, [], True
        )
        self.assertEqual(after.preset["name"], "Roblox with Lyre")
        self.assertEqual(after.start, 3020)

    def test_roblox_without_lyre_does_not_block_custom_or_show_roblox(self):
        presets = self.presets + [custom_preset()]
        result = self.engine.step(4000.0, presets, {"robloxplayerbeta.exe"}, [], True)
        self.assertIsNone(result.preset)
        self.assertIn("No custom Roblox presence", result.reason)
        with_minecraft = self.engine.step(
            4010.0, presets, {"robloxplayerbeta.exe", "minecraft.exe"}, [], True
        )
        self.assertEqual(with_minecraft.preset["name"], "Minecraft Test")
        self.assertNotEqual(with_minecraft.preset["name"], "Roblox with Lyre")

    def test_minecraft_test_preset_disabled_by_default(self):
        minecraft = next(p for p in self.presets if p["id"] == "minecraft-test")
        self.assertFalse(minecraft["enabled"])
        result = self.engine.step(
            5000.0,
            self.presets,
            {"minecraft.exe"},
            [tab("https://minecraft.net/", "Minecraft", 1)],
            True,
        )
        self.assertIsNone(result.preset)

    def test_custom_priority_order_and_clearing(self):
        first = custom_preset(id="first", name="First Preset", source_type="desktop", app_path="Minecraft.exe")
        second = custom_preset(id="second", name="Second Preset", source_type="website", website_url="https://minecraft.net/")
        presets = self.presets + [first, second]
        result = self.engine.step(
            6000.0,
            presets,
            {"minecraft.exe"},
            [tab("https://minecraft.net/", "Minecraft", 1)],
            True,
        )
        self.assertEqual(result.preset["name"], "First Preset")
        self.assertEqual(result.start, 6000)
        self.assertIn("Desktop app: Minecraft.exe", result.matched_source)

        # First closes; second matches and starts its own timer.
        second_only = self.engine.step(
            6005.0,
            presets,
            set(),
            [tab("https://minecraft.net/", "Minecraft", 1)],
            True,
        )
        self.assertEqual(second_only.preset["name"], "Second Preset")
        self.assertEqual(second_only.start, 6005)

        # Second closes: no presence, timer resets.
        cleared = self.engine.step(6010.0, presets, set(), [], True)
        self.assertIsNone(cleared.preset)
        self.assertNotIn("custom:second", cleared.group_starts)

    def test_custom_either_reports_matching_source(self):
        preset = custom_preset(id="minecraft-either", name="Minecraft (Either)")
        presets = self.presets + [preset]
        by_site = self.engine.step(
            7000.0,
            presets,
            set(),
            [tab("https://minecraft.net/en-us/", "Minecraft", 1)],
            True,
        )
        self.assertEqual(by_site.preset["name"], "Minecraft (Either)")
        self.assertIn("Website:", by_site.matched_source)
        by_app = self.engine.step(
            7010.0,
            presets,
            {"minecraft.exe"},
            [tab("https://minecraft.net/en-us/", "Minecraft", 1)],
            True,
        )
        self.assertIn("Desktop app:", by_app.matched_source)
        self.assertIn("Website:", by_app.matched_source)
        self.assertEqual(by_app.start, 7000, "same custom preset keeps its timer")

    def test_website_preset_without_browser_helper_does_not_match(self):
        preset = custom_preset(id="site-only", name="Site Only", source_type="website", website_url="https://minecraft.net/")
        presets = self.presets + [preset]
        result = self.engine.step(8000.0, presets, set(), [], False)
        self.assertIsNone(result.preset)
        self.assertIn("browser helper is not connected", result.reason.lower())

    def test_paused_clears_selection_but_keeps_timer(self):
        active = self.engine.step(9000.0, self.presets, set(), [FORTNITE_XBOX], True, False)
        self.assertEqual(active.start, 9000)
        paused = self.engine.step(9010.0, self.presets, set(), [FORTNITE_XBOX], True, True)
        self.assertIsNone(paused.preset)
        self.assertTrue(paused.paused)
        self.assertIn("Paused", paused.reason)
        self.assertEqual(paused.group_starts.get("fortnite"), 9000)
        resumed = self.engine.step(9020.0, self.presets, set(), [FORTNITE_XBOX], True, False)
        self.assertEqual(resumed.preset["name"], "Fortnite")
        self.assertEqual(resumed.start, 9000)
        # Trigger closes while paused: timer resets.
        self.engine.step(9030.0, self.presets, set(), [], True, True)
        self.assertNotIn("fortnite", self.engine.group_starts)


if __name__ == "__main__":
    unittest.main()
