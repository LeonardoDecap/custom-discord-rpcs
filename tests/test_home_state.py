import types
import unittest

import support
from app import (
    HOME_QUESTIONS,
    NEXT_LABELS,
    browser_helper_needed,
    home_summary,
    overview_dashboard,
    preset_card_view,
)
from ui_pages import _overview_connection, footer_state


def status(**overrides):
    base = {
        "live": True,
        "paused": False,
        "discord": "Disconnected",
        "publication_error": "",
        "retry_delay": 0.0,
        "browser_connected": False,
        "tabs_count": 0,
        "bridge_error": "",
        "preset": "None",
        "matched_source": "",
        "reason": "No enabled preset matched the running apps or open browser tabs.",
        "timer_start": None,
    }
    base.update(overrides)
    return base


class HomeSummaryTests(unittest.TestCase):
    def setUp(self):
        self.presets = support.default_presets()

    def test_fresh_start_answers_three_questions_and_next_step_is_browser_helper(self):
        summary = home_summary(status(), self.presets, now=1000.0)
        self.assertEqual(
            set(HOME_QUESTIONS.values()),
            {"Is Discord connected?", "Is the browser helper ready?", "What am I sharing?"},
        )
        self.assertEqual(summary["discord_answer"], "Not connected")
        self.assertEqual(summary["browser_answer"], "Not ready")
        self.assertEqual(summary["share_answer"], "Nothing right now")
        self.assertIn("browser helper", summary["browser_detail"].lower())
        self.assertEqual(summary["next_action"], "browser")
        self.assertEqual(summary["next_label"], "Set up browser helper")
        self.assertIn(summary["next_label"], NEXT_LABELS)
        self.assertTrue(summary["show_edit_button"])
        self.assertTrue(browser_helper_needed(self.presets))

    def test_paused_next_button_resumes_sharing(self):
        summary = home_summary(
            status(paused=True, discord="Paused", reason="Paused. Presence is cleared; detection and timers keep running."),
            self.presets,
            now=1000.0,
        )
        self.assertEqual(summary["discord_answer"], "Paused")
        self.assertEqual(summary["share_answer"], "Paused - presence cleared")
        self.assertEqual(summary["next_action"], "resume")
        self.assertEqual(summary["next_label"], "Resume sharing")

    def test_waiting_for_discord_keeps_preset_timer_and_never_shows_timeout_as_final(self):
        summary = home_summary(
            status(
                discord="Waiting for Discord",
                publication_error="TimeoutError",
                preset="Fortnite",
                matched_source="Website: Xbox Cloud Gaming - Fortnite tab",
                reason="Lyre.exe is not running.",
                timer_start=1000,
                browser_connected=True,
                tabs_count=3,
            ),
            self.presets,
            now=1065.0,
        )
        self.assertEqual(summary["discord_answer"], "Waiting for Discord")
        self.assertIn("by itself", summary["discord_detail"])
        self.assertEqual(summary["browser_answer"], "Ready - 3 open tab(s) visible")
        self.assertEqual(summary["share_answer"], "Fortnite")
        self.assertIn("Xbox Cloud Gaming", summary["share_detail"])
        self.assertIn("Timer 00:01:05", summary["share_detail"])
        self.assertEqual(summary["next_action"], "retry")
        self.assertEqual(summary["next_label"], "Retry Discord now")
        self.assertTrue(summary["show_edit_button"])
        combined = " ".join(
            str(value) for key, value in summary.items() if key != "discord_fg" and key != "browser_fg" and key != "share_fg"
        )
        self.assertNotIn("TimeoutError", combined)
        self.assertNotIn("connect failed", combined.lower())

    def test_reconnecting_reports_auto_recovery_and_keeps_timer(self):
        summary = home_summary(
            status(
                discord="Reconnecting",
                publication_error="OSError",
                preset="Roblox with Lyre",
                matched_source="Desktop app: RobloxPlayerBeta.exe + Lyre.exe",
                timer_start=2000,
                browser_connected=True,
                tabs_count=1,
            ),
            self.presets,
            now=2010.0,
        )
        self.assertEqual(summary["discord_answer"], "Reconnecting")
        self.assertIn("reconnects by itself", summary["discord_detail"])
        self.assertEqual(summary["share_answer"], "Roblox with Lyre")
        self.assertIn("Timer 00:00:10", summary["share_detail"])
        self.assertEqual(summary["next_action"], "retry")
        self.assertEqual(summary["next_label"], "Retry Discord now")

    def test_all_ready_shares_and_next_button_is_edit_preset(self):
        summary = home_summary(
            status(
                discord="Connected",
                preset="Fortnite with Lyre",
                matched_source="Website: Xbox Cloud Gaming - Fortnite tab",
                reason="Lyre.exe is running.",
                timer_start=3000,
                browser_connected=True,
                tabs_count=4,
            ),
            self.presets,
            now=3005.0,
        )
        self.assertEqual(summary["discord_answer"], "Connected")
        self.assertEqual(summary["browser_answer"], "Ready - 4 open tab(s) visible")
        self.assertEqual(summary["share_answer"], "Fortnite with Lyre")
        self.assertIn("Timer 00:00:05", summary["share_detail"])
        self.assertEqual(summary["next_action"], "edit")
        self.assertEqual(summary["next_label"], "Edit Preset")
        self.assertFalse(summary["show_edit_button"])

    def test_desktop_only_presets_do_not_require_browser_helper(self):
        roblox_only = [p for p in self.presets if p["id"] == "builtin-roblox-lyre"]
        self.assertFalse(browser_helper_needed(roblox_only))
        summary = home_summary(
            status(discord="Disconnected", reason="No enabled preset matched the running apps."),
            roblox_only,
            now=1000.0,
        )
        self.assertEqual(summary["browser_answer"], "Not ready")
        self.assertEqual(summary["next_action"], "edit")
        self.assertEqual(summary["next_label"], "Edit Preset")

    def test_no_enabled_presets_offers_add_preset(self):
        disabled = []
        for preset in self.presets:
            copy = dict(preset)
            copy["enabled"] = False
            disabled.append(copy)
        summary = home_summary(
            status(reason="No presets are enabled."),
            disabled,
            now=1000.0,
        )
        self.assertEqual(summary["next_action"], "add")
        self.assertEqual(summary["next_label"], "Add Preset")
        self.assertIn("Add Preset", NEXT_LABELS)

    def test_bridge_error_offers_browser_helper_details(self):
        summary = home_summary(
            status(bridge_error="Browser bridge unavailable: could not listen on 127.0.0.1:18766."),
            self.presets,
            now=1000.0,
        )
        self.assertEqual(summary["browser_answer"], "Unavailable")
        self.assertIn("127.0.0.1:18766", summary["browser_detail"])
        self.assertEqual(summary["next_action"], "browser")
        self.assertEqual(summary["next_label"], "Open browser helper")

    def test_not_live_shows_checking(self):
        summary = home_summary({"live": False}, self.presets, now=1000.0)
        self.assertEqual(summary["discord_answer"], "Checking...")
        self.assertEqual(summary["browser_answer"], "Checking...")
        self.assertEqual(summary["share_answer"], "Checking...")
        self.assertEqual(summary["next_action"], "edit")

    def test_ready_when_discord_is_open_and_idle(self):
        summary = home_summary(status(discord="Ready"), self.presets, now=1000.0)
        self.assertEqual(summary["discord_answer"], "Ready")
        self.assertIn("Discord is open", summary["discord_detail"])
        self.assertNotEqual(summary["next_action"], "retry")

    def test_roblox_without_lyre_reason_is_visible_while_idle(self):
        summary = home_summary(
            status(
                preset="None",
                reason="RobloxPlayerBeta.exe is running, but Lyre.exe is not running. No custom Roblox presence is shown without Lyre.",
            ),
            self.presets,
            now=1000.0,
        )
        self.assertEqual(summary["share_answer"], "Nothing right now")
        self.assertIn("No custom Roblox presence is shown without Lyre", summary["share_detail"])


class OverviewDashboardTests(unittest.TestCase):
    def setUp(self):
        self.presets = support.default_presets()

    def test_connected_active_preset_shows_real_fields_and_shared_state(self):
        content = overview_dashboard(
            status(
                discord="Connected",
                preset="Fortnite with Lyre",
                matched_source="Cloud tab: Xbox Cloud Gaming - Fortnite",
                timer_start=1000,
                browser_connected=True,
                tabs_count=3,
            ),
            self.presets,
            now=1065.0,
        )
        activity = content["activity"]
        self.assertEqual(activity["mode"], "active")
        self.assertEqual(activity["name"], "Fortnite with Lyre")
        self.assertEqual(activity["badge"], "Shared to Discord")
        self.assertEqual(activity["tone"], "success")
        self.assertEqual(activity["details"], "Clipping Fortnite")
        self.assertEqual(activity["state"], "with Lyre")
        self.assertFalse(activity["rp_empty"])
        self.assertEqual(activity["elapsed"], "Elapsed 00:01:05")
        self.assertIn("Sharing to Discord", activity["description"])
        self.assertTrue(activity["show_art"] and activity["has_artwork"])
        cards = content["cards"]
        self.assertEqual(cards["discord"]["value"], "Connected")
        self.assertEqual(cards["discord"]["tone"], "success")
        self.assertEqual(cards["preset"]["value"], "Fortnite with Lyre")
        self.assertEqual(cards["browser"]["value"], "Connected")
        self.assertEqual(cards["browser"]["detail"], "3 visible tabs.")

    def test_disconnected_detected_preset_is_never_presented_as_shared(self):
        content = overview_dashboard(
            status(
                discord="Disconnected",
                preset="Fortnite",
                matched_source="Cloud tab: GeForce NOW - Fortnite on GeForce NOW",
                timer_start=1000,
                browser_connected=True,
                tabs_count=2,
            ),
            self.presets,
            now=1010.0,
        )
        activity = content["activity"]
        self.assertEqual(activity["name"], "Fortnite")
        self.assertEqual(activity["badge"], "Not shared yet")
        self.assertEqual(activity["tone"], "warn")
        self.assertNotIn("Sharing to Discord", activity["description"])
        self.assertIn("nothing is shared yet", activity["description"])
        self.assertEqual(activity["elapsed"], "Elapsed 00:00:10")
        self.assertTrue(activity["show_art"])
        self.assertTrue(activity["has_artwork"])
        self.assertTrue(activity["rp_empty"])
        cards = content["cards"]
        self.assertEqual(cards["discord"]["value"], "Disconnected")
        self.assertEqual(cards["preset"]["value"], "Fortnite")
        self.assertIn("Not shared yet", cards["preset"]["detail"])
        self.assertEqual(cards["browser"]["detail"], "2 visible tabs.")

    def test_disconnected_no_preset_shows_intentional_empty_state(self):
        content = overview_dashboard(status(), self.presets, now=1000.0)
        activity = content["activity"]
        self.assertEqual(activity["mode"], "empty")
        self.assertEqual(activity["name"], "No active presence")
        self.assertEqual(
            activity["description"],
            "Launch a supported game or open a matching browser page to get started.",
        )
        self.assertEqual(activity["badge"], "Nothing shared")
        self.assertEqual(activity["elapsed"], "")
        self.assertFalse(activity["show_art"])
        cards = content["cards"]
        self.assertEqual(cards["discord"]["value"], "Disconnected")
        self.assertEqual(cards["preset"]["value"], "None detected")
        self.assertEqual(cards["browser"]["value"], "Disconnected")

    def test_connected_no_activity_is_idle_not_sharing(self):
        content = overview_dashboard(
            status(discord="Connected"), self.presets, now=1000.0
        )
        self.assertEqual(content["activity"]["name"], "No active presence")
        self.assertEqual(content["activity"]["badge"], "Idle")
        self.assertEqual(content["cards"]["discord"]["value"], "Connected")
        self.assertEqual(content["cards"]["preset"]["value"], "None detected")
        self.assertNotIn("Sharing", content["activity"]["description"])

    def test_ready_no_preset_shows_idle_and_ready_card(self):
        content = overview_dashboard(status(discord="Ready"), self.presets, now=1000.0)
        self.assertEqual(content["activity"]["name"], "No active presence")
        self.assertEqual(content["activity"]["badge"], "Idle")
        self.assertEqual(content["cards"]["discord"]["value"], "Ready")
        self.assertEqual(content["cards"]["discord"]["tone"], "success")
        self.assertIn("Discord is open", content["cards"]["discord"]["detail"])

    def test_paused_state_uses_same_pause_state_everywhere(self):
        content = overview_dashboard(
            status(
                paused=True,
                discord="Paused",
                reason="Paused. Presence is cleared; detection and timers keep running.",
            ),
            self.presets,
            now=1000.0,
        )
        activity = content["activity"]
        self.assertEqual(activity["mode"], "paused")
        self.assertEqual(activity["name"], "Sharing paused")
        self.assertEqual(activity["badge"], "Paused")
        self.assertEqual(activity["tone"], "warn")
        self.assertEqual(activity["elapsed"], "")
        self.assertFalse(activity["show_art"])
        self.assertNotIn("quick_actions", content)
        self.assertEqual(content["cards"]["discord"]["value"], "Paused")
        self.assertEqual(content["cards"]["preset"]["value"], "Paused")

    def test_browser_helper_unavailable_keeps_real_error_detail(self):
        error = "Browser bridge unavailable: could not listen on 127.0.0.1:18766."
        content = overview_dashboard(
            status(bridge_error=error), self.presets, now=1000.0
        )
        browser = content["cards"]["browser"]
        self.assertEqual(browser["value"], "Unavailable")
        self.assertEqual(browser["tone"], "danger")
        self.assertEqual(browser["detail"], error)

    def test_transient_discord_states_do_not_claim_sharing(self):
        for discord_raw, expected_card in (
            ("Waiting for Discord", "Connecting"),
            ("Reconnecting", "Reconnecting"),
        ):
            content = overview_dashboard(
                status(
                    discord=discord_raw,
                    preset="Fortnite",
                    matched_source="Cloud tab: GeForce NOW - Fortnite",
                    publication_error="TimeoutError",
                ),
                self.presets,
                now=1000.0,
            )
            self.assertEqual(content["activity"]["badge"], "Not shared yet")
            self.assertNotIn("Sharing to Discord", content["activity"]["description"])
            self.assertEqual(content["cards"]["discord"]["value"], expected_card)
            self.assertEqual(content["cards"]["discord"]["tone"], "warn")

    def test_missing_artwork_uses_neutral_monogram_flags(self):
        custom = support.custom_preset(large_image="")
        content = overview_dashboard(
            status(
                discord="Connected",
                preset=custom["name"],
                matched_source="Desktop app: Minecraft.exe",
                timer_start=1000,
            ),
            [custom],
            now=1005.0,
        )
        activity = content["activity"]
        self.assertTrue(activity["show_art"])
        self.assertFalse(activity["has_artwork"])
        self.assertEqual(activity["artwork_seed"], custom["name"])
        self.assertEqual(activity["details"], custom["details"])
        self.assertEqual(activity["state"], custom["state"])


class ConnectionCardTests(unittest.TestCase):
    def app(self, **status_overrides):
        status = {"live": True, "discord": "Disconnected", "preset": "None", "paused": False}
        status.update(status_overrides)
        return types.SimpleNamespace(status=status)

    def test_idle_with_discord_open_shows_ready_not_not_connected(self):
        app = self.app(discord="Ready")
        title, message, tone = _overview_connection(app)
        self.assertEqual(title, "Discord ready")
        self.assertIn("Discord is running", message)
        self.assertEqual(tone, "success")
        self.assertEqual(
            footer_state(app.status, 1000.0),
            ("Discord ready", "Nothing shared", "success"),
        )

    def test_idle_with_discord_closed_still_says_not_connected(self):
        app = self.app(discord="Disconnected")
        title, message, tone = _overview_connection(app)
        self.assertEqual(title, "Discord not connected")
        self.assertIn("isn't running", message)
        self.assertEqual(tone, "amber")
        self.assertEqual(
            footer_state(app.status, 1000.0),
            ("Discord not connected", "Nothing shared", "amber"),
        )

    def test_ready_with_active_preset_does_not_claim_sharing(self):
        app = self.app(discord="Ready", preset="Fortnite")
        title, _message, tone = _overview_connection(app)
        self.assertEqual(title, "Connecting to Discord")
        self.assertEqual(tone, "amber")
        footer_title, footer_sub, _tone = footer_state(app.status, 1000.0)
        self.assertEqual(footer_title, "Connecting")
        self.assertEqual(footer_sub, "Fortnite ready")


class PresetCardViewTests(unittest.TestCase):
    def setUp(self):
        self.presets = support.default_presets()

    def test_builtin_cards_use_actual_names_and_trigger_labels(self):
        fortnite = next(p for p in self.presets if p["id"] == "builtin-fortnite-minimal")
        roblox = next(p for p in self.presets if p["id"] == "builtin-roblox-lyre")
        fortnite_card = preset_card_view(fortnite)
        roblox_card = preset_card_view(roblox)
        self.assertEqual(fortnite_card["name"], "Fortnite")
        self.assertEqual(fortnite_card["status_label"], "Enabled")
        self.assertEqual(fortnite_card["trigger_label"], "Cloud gaming")
        self.assertEqual(roblox_card["name"], "Roblox with Lyre")
        self.assertEqual(roblox_card["trigger_label"], "Desktop app")

    def test_custom_cards_map_source_types_and_disabled_state(self):
        cases = (
            ("desktop", "Desktop app", "Enabled"),
            ("website", "Cloud gaming", "Enabled"),
            ("either", "Desktop or cloud", "Disabled"),
        )
        for source_type, trigger_label, status_label in cases:
            preset = support.custom_preset(
                name="My Long Custom Preset Name",
                source_type=source_type,
                enabled=status_label == "Enabled",
            )
            card = preset_card_view(preset)
            self.assertEqual(card["trigger_label"], trigger_label)
            self.assertEqual(card["status_label"], status_label)
            self.assertEqual(card["name"], "My Long Custom Preset Name")
            self.assertEqual(card["enabled"], status_label == "Enabled")
            self.assertEqual(card["builtin"], False)

    def test_default_cards_follow_saved_preset_order(self):
        cards = [preset_card_view(preset) for preset in self.presets]
        self.assertEqual(
            [card["id"] for card in cards],
            [preset["id"] for preset in self.presets],
        )
        self.assertEqual(cards[-1]["status_label"], "Disabled")
        self.assertEqual(cards[-1]["trigger_label"], "Desktop or cloud")


if __name__ == "__main__":
    unittest.main()
