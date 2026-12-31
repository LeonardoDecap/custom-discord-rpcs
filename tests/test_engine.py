import unittest

import support
from engine import HOLD_SECONDS, Engine, preset_group
from support import custom_preset, tab

XBOX_FORTNITE = tab(
    "https://www.xbox.com/en-US/play/games/fortnite/bt5p2x999vh2",
    "Fortnite | Xbox Cloud Gaming",
    1,
)
GFN_FORTNITE = tab("https://play.geforcenow.com/fortnite", "Fortnite on GeForce NOW", 2)
MINECRAFT_TAB = tab("https://minecraft.net/", "Minecraft", 3)


class EngineTests(unittest.TestCase):
    def setUp(self):
        self.presets = support.default_presets()
        self.engine = Engine()

    def test_builtin_defaults_match_their_configured_rules(self):
        minimal = self.engine.step(1000.0, self.presets, set(), [XBOX_FORTNITE], True)
        self.assertEqual(minimal.preset["name"], "Fortnite")
        self.assertEqual(minimal.application_id, "1578202618239393863")
        self.assertEqual(minimal.start, 1000)
        self.assertIn("Website:", minimal.matched_source)
        self.assertEqual(preset_group(minimal.preset), "preset:builtin-fortnite-minimal")

        # Lyre.exe is an ordinary running process now; the first enabled preset
        # whose rule matches wins, in list order.
        with_lyre = self.engine.step(1010.0, self.presets, {"lyre.exe"}, [XBOX_FORTNITE], True)
        self.assertEqual(with_lyre.preset["name"], "Fortnite")
        self.assertEqual(with_lyre.start, 1000)

        gfn = self.engine.step(1020.0, self.presets, set(), [GFN_FORTNITE], True)
        self.assertEqual(gfn.preset["name"], "Fortnite with Lyre")
        self.assertEqual(gfn.application_id, "1578510299869216919")
        self.assertEqual(gfn.start, 1020, "a different preset starts its own timer")

        roblox = self.engine.step(1030.0, self.presets, {"robloxplayerbeta.exe"}, [], True)
        self.assertEqual(roblox.preset["name"], "Roblox with Lyre")
        self.assertEqual(roblox.start, 1030)
        self.assertIn("RobloxPlayerBeta.exe", roblox.matched_source)

        no_lyre = self.engine.step(1040.0, self.presets, {"robloxplayerbeta.exe"}, [], True)
        self.assertEqual(no_lyre.preset["name"], "Roblox with Lyre")
        self.assertEqual(no_lyre.start, 1030)

    def test_edited_builtin_rule_changes_matching(self):
        presets = support.default_presets()
        minimal = next(p for p in presets if p["id"] == "builtin-fortnite-minimal")
        minimal["website_url"] = "https://example.com/fortnite"
        self.assertIsNone(self.engine.step(1000.0, presets, set(), [XBOX_FORTNITE], True).preset)
        matched = self.engine.step(
            1010.0,
            presets,
            set(),
            [tab("https://example.com/fortnite/play", "Play")],
            True,
        )
        self.assertEqual(matched.preset["id"], "builtin-fortnite-minimal")
        self.assertEqual(matched.start, 1010)

    def test_idle_catalog_pages_do_not_select_fortnite(self):
        idle = [
            tab("https://play.geforcenow.com/games", "NVIDIA GeForce NOW", 1),
            tab("https://www.xbox.com/en-US/play", "Xbox Cloud Gaming", 2),
        ]
        result = self.engine.step(1000.0, self.presets, set(), idle, True)
        self.assertIsNone(result.preset)
        self.assertIsNone(result.application_id)
        self.assertEqual(result.group_starts, {})

    def test_short_dropout_holds_presence_and_timer_then_clears(self):
        first = self.engine.step(1000.0, self.presets, set(), [XBOX_FORTNITE], True)
        self.assertEqual(first.start, 1000)
        # One browser-helper report without the tab must not clear the presence.
        gap = self.engine.step(1001.5, self.presets, set(), [], True)
        self.assertEqual(gap.preset["name"], "Fortnite")
        self.assertEqual(gap.start, 1000)
        back = self.engine.step(1002.5, self.presets, set(), [XBOX_FORTNITE], True)
        self.assertEqual(back.start, 1000)
        # Continuous empty reports still clear once the hold time is over.
        held = self.engine.step(1002.5 + HOLD_SECONDS - 0.5, self.presets, set(), [], True)
        self.assertEqual(held.preset["name"], "Fortnite")
        self.assertEqual(held.start, 1000)
        gone = self.engine.step(1002.5 + HOLD_SECONDS + 0.1, self.presets, set(), [], True)
        self.assertIsNone(gone.preset)
        self.assertNotIn("preset:builtin-fortnite-minimal", gone.group_starts)
        self.assertIn("No enabled preset matched", gone.reason)
        reopened = self.engine.step(1030.0, self.presets, set(), [XBOX_FORTNITE], True)
        self.assertEqual(reopened.start, 1030, "new session gets a new timer")

    def test_hold_uses_current_preset_version_and_drops_removed_preset(self):
        self.engine.step(1000.0, self.presets, set(), [XBOX_FORTNITE], True)
        presets = support.default_presets()
        minimal = presets[0]
        minimal["name"] = "Renamed While Held"
        minimal["website_url"] = "https://example.com/other"
        held = self.engine.step(1001.0, presets, set(), [], True)
        self.assertEqual(held.preset["name"], "Renamed While Held")
        self.assertEqual(held.game, "Renamed While Held")
        disabled = [dict(p, enabled=False) for p in presets]
        gone = self.engine.step(1002.0, disabled, set(), [], True)
        self.assertIsNone(gone.preset)
        self.assertEqual(gone.reason, "No presets are enabled.")

    def test_list_order_first_enabled_matching_preset_wins(self):
        first = custom_preset(
            id="first", name="First Preset", source_type="desktop", app_path="Minecraft.exe"
        )
        second = custom_preset(
            id="second",
            name="Second Preset",
            source_type="website",
            website_url="https://minecraft.net/",
            app_path="",
        )
        presets = [first, second]
        result = self.engine.step(2000.0, presets, {"minecraft.exe"}, [MINECRAFT_TAB], True)
        self.assertEqual(result.preset["name"], "First Preset")
        self.assertIn("Desktop app: Minecraft.exe", result.matched_source)
        self.assertEqual(result.group_starts, {"preset:first": 2000})

        reordered = self.engine.step(
            2010.0, [second, first], {"minecraft.exe"}, [MINECRAFT_TAB], True
        )
        self.assertEqual(reordered.preset["name"], "Second Preset")
        self.assertEqual(reordered.start, 2010)
        self.assertNotIn("preset:first", reordered.group_starts)
        self.assertIn("Website:", reordered.matched_source)

        first_off = dict(first, enabled=False)
        disabled_first = self.engine.step(
            2020.0, [first_off, second], {"minecraft.exe"}, [MINECRAFT_TAB], True
        )
        self.assertEqual(disabled_first.preset["name"], "Second Preset")
        self.assertEqual(disabled_first.start, 2010)

    def test_only_the_selected_preset_keeps_a_timer(self):
        first = custom_preset(id="first", name="First", source_type="desktop", app_path="Minecraft.exe")
        second = custom_preset(id="second", name="Second", source_type="desktop", app_path="Minecraft.exe")
        result = self.engine.step(3000.0, [first, second], {"minecraft.exe"}, [], True)
        self.assertEqual(result.preset["name"], "First")
        self.assertEqual(result.group_starts, {"preset:first": 3000})

    def test_either_preset_reports_matching_source_and_keeps_timer(self):
        preset = custom_preset(id="minecraft-either", name="Minecraft (Either)")
        by_site = self.engine.step(7000.0, [preset], set(), [MINECRAFT_TAB], True)
        self.assertEqual(by_site.preset["name"], "Minecraft (Either)")
        self.assertIn("Website:", by_site.matched_source)
        by_app = self.engine.step(7010.0, [preset], {"minecraft.exe"}, [MINECRAFT_TAB], True)
        self.assertIn("Desktop app:", by_app.matched_source)
        self.assertIn("Website:", by_app.matched_source)
        self.assertEqual(by_app.start, 7000, "same preset keeps its timer")
        self.assertEqual(by_app.group_starts, {"preset:minecraft-either": 7000})

    def test_website_preset_without_browser_helper_does_not_match(self):
        preset = custom_preset(
            id="site-only", name="Site Only", source_type="website", website_url="https://minecraft.net/"
        )
        result = self.engine.step(8000.0, [preset], set(), [MINECRAFT_TAB], False)
        self.assertIsNone(result.preset)
        self.assertIn("browser helper is not connected", result.reason.lower())

    def test_empty_state_only_mentions_browser_helper_for_website_rules(self):
        desktop_only = custom_preset(id="desk-only", source_type="desktop", app_path="Minecraft.exe")
        result = self.engine.step(8100.0, [desktop_only], set(), [], False)
        self.assertIsNone(result.preset)
        self.assertNotIn("browser helper", result.reason.lower())
        self.assertIn("No enabled preset matched", result.reason)

    def test_paused_clears_selection_but_keeps_timer(self):
        active = self.engine.step(9000.0, self.presets, set(), [XBOX_FORTNITE], True, False)
        self.assertEqual(active.start, 9000)
        paused = self.engine.step(9010.0, self.presets, set(), [XBOX_FORTNITE], True, True)
        self.assertIsNone(paused.preset)
        self.assertTrue(paused.paused)
        self.assertIn("Paused", paused.reason)
        self.assertEqual(paused.group_starts.get("preset:builtin-fortnite-minimal"), 9000)
        resumed = self.engine.step(9020.0, self.presets, set(), [XBOX_FORTNITE], True, False)
        self.assertEqual(resumed.preset["name"], "Fortnite")
        self.assertEqual(resumed.start, 9000)
        # Trigger closes while paused: timer resets.
        self.engine.step(9030.0, self.presets, set(), [], True, True)
        self.assertNotIn("preset:builtin-fortnite-minimal", self.engine.group_starts)

    def test_minecraft_test_preset_disabled_by_default(self):
        minecraft = next(p for p in self.presets if p["id"] == "minecraft-test")
        self.assertFalse(minecraft["enabled"])
        result = self.engine.step(
            5000.0, self.presets, {"minecraft.exe"}, [MINECRAFT_TAB], True
        )
        self.assertIsNone(result.preset)


if __name__ == "__main__":
    unittest.main()
