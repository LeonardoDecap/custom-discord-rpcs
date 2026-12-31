import os
import tempfile
import unittest
from pathlib import Path

import support
from detection import (
    ValidationError,
    exe_basename,
    host_matches,
    match_preset,
    parse_website_rule,
    path_matches,
    validate_application_id,
    validate_artwork,
    validate_exe_path,
    validate_preset,
    validate_website_url,
    website_match,
)
from support import custom_preset, tab


class WebsiteMatchingTests(unittest.TestCase):
    def test_exact_host_and_query_strings(self):
        rule = parse_website_rule("https://youtube.com")
        self.assertTrue(website_match(rule, "https://youtube.com/watch?v=abc&t=10"))
        self.assertTrue(website_match(rule, "https://youtube.com/feed/subscriptions?x=1#top"))
        self.assertTrue(website_match(rule, "https://youtube.com"))

    def test_fake_hosts_do_not_match(self):
        rule = parse_website_rule("https://youtube.com/watch")
        bad = [
            "https://fake-youtube.com/watch",
            "https://youtube.com.example.org/watch",
            "https://notyoutube.com/watch",
            "https://youtube.com.evil.test/watch",
            "https://evil.test/?next=https://youtube.com/watch",
            "https://youtube.com@evil.test/watch",
        ]
        for url in bad:
            self.assertFalse(website_match(rule, url), url)

    def test_www_and_subdomain_behavior(self):
        bare = parse_website_rule("https://youtube.com/watch")
        self.assertTrue(website_match(bare, "https://www.youtube.com/watch?v=1"))
        self.assertFalse(website_match(bare, "https://music.youtube.com/watch?v=1"))
        self.assertFalse(website_match(bare, "https://m.youtube.com/watch?v=1"))
        www = parse_website_rule("https://www.youtube.com/watch")
        self.assertTrue(website_match(www, "https://www.youtube.com/watch?v=1"))
        self.assertFalse(website_match(www, "https://youtube.com/watch?v=1"))
        music = parse_website_rule("https://music.youtube.com/watch")
        self.assertTrue(website_match(music, "https://music.youtube.com/watch?v=1"))
        self.assertFalse(website_match(music, "https://youtube.com/watch?v=1"))

    def test_path_prefix_not_text_prefix(self):
        rule = parse_website_rule("https://youtube.com/watch")
        self.assertTrue(website_match(rule, "https://youtube.com/watch"))
        self.assertTrue(website_match(rule, "https://youtube.com/watch?v=1"))
        self.assertTrue(website_match(rule, "https://youtube.com/watch/"))
        self.assertTrue(website_match(rule, "https://youtube.com/watch/later"))
        self.assertFalse(website_match(rule, "https://youtube.com/watching"))
        self.assertFalse(website_match(rule, "https://youtube.com/watcher?next=/watch"))
        self.assertFalse(website_match(rule, "https://youtube.com/"))
        self.assertFalse(website_match(rule, "https://youtube.com/about"))

    def test_rule_query_fragment_trailing_slash_and_port_ignored(self):
        rule = parse_website_rule("https://youtube.com/watch/?feature=share#comments")
        self.assertEqual(rule.path, "/watch")
        self.assertTrue(website_match(rule, "https://youtube.com:443/watch?v=2#frag"))
        self.assertTrue(website_match(rule, "https://youtube.com:8443/watch?v=2"))

    def test_root_path_matches_any_path(self):
        rule = parse_website_rule("https://minecraft.net/")
        self.assertEqual(rule.path, "/")
        self.assertTrue(website_match(rule, "https://minecraft.net/"))
        self.assertTrue(website_match(rule, "https://www.minecraft.net/en-us"))
        self.assertFalse(website_match(rule, "https://minecraft.net.example.org/"))

    def test_host_matching_rules_direct(self):
        self.assertTrue(host_matches("youtube.com", "youtube.com"))
        self.assertTrue(host_matches("youtube.com", "www.youtube.com"))
        self.assertFalse(host_matches("youtube.com", "fake-youtube.com"))
        self.assertFalse(host_matches("www.youtube.com", "youtube.com"))
        self.assertTrue(path_matches("/watch", "/watch"))
        self.assertTrue(path_matches("/watch", "/watch/series"))
        self.assertFalse(path_matches("/watch", "/watching"))

    def test_invalid_urls_and_case_handling(self):
        for bad in [
            "",
            "youtube.com",
            "ftp://youtube.com/",
            "javascript:alert(1)",
            "https://",
            "https://user:pass@youtube.com/",
            "https://you tube.com/",
            "https://-bad.example/",
        ]:
            with self.assertRaises(ValueError, msg=bad):
                parse_website_rule(bad)
        rule = parse_website_rule("https://YouTube.COM/Watch")
        self.assertTrue(website_match(rule, "https://www.youtube.com/Watch?v=1"))
        self.assertFalse(website_match(rule, "https://www.youtube.com/watch?v=1"))

    def test_tab_scheme_must_be_http_or_https(self):
        rule = parse_website_rule("https://youtube.com/")
        self.assertFalse(website_match(rule, "file:///C:/youtube.com/watch"))
        self.assertFalse(website_match(rule, "chrome://extensions/"))
        self.assertFalse(website_match(rule, "not a url"))


def _builtin(preset_id: str) -> dict:
    return next(p for p in support.default_presets() if p["id"] == preset_id)


class MultipleDetectionTests(unittest.TestCase):
    def test_any_app_matches_and_first_match_is_reported(self):
        preset = custom_preset(source_type="desktop", app_path="First.exe")
        preset["app_paths"] = ["First.exe", "Second.exe"]
        checked = validate_preset(preset)
        self.assertEqual(checked["app_paths"], ["First.exe", "Second.exe"])
        self.assertFalse(match_preset(checked, {"other.exe"}, [], True).matched)
        result = match_preset(checked, {"second.exe"}, [], True)
        self.assertTrue(result.matched)
        self.assertIn("Second.exe", result.source_label)

    def test_any_site_matches_and_invalid_second_site_is_rejected(self):
        preset = custom_preset(source_type="website", website_url="https://example.com/first")
        preset["website_urls"] = ["https://example.com/first", "https://another.example/game"]
        checked = validate_preset(preset)
        self.assertTrue(match_preset(checked, set(), [tab("https://another.example/game/play")], True).matched)
        self.assertFalse(match_preset(checked, set(), [tab("https://another.example/game/play")], False).matched)
        preset["website_urls"][1] = "not a URL"
        with self.assertRaises(ValidationError):
            validate_preset(preset)

    def test_either_matches_any_app_or_site(self):
        preset = custom_preset(source_type="either", app_path="First.exe", website_url="https://first.example")
        preset["app_paths"] = ["First.exe", "Second.exe"]
        preset["website_urls"] = ["https://first.example", "https://second.example"]
        checked = validate_preset(preset)
        self.assertTrue(match_preset(checked, {"second.exe"}, [], False).matched)
        self.assertTrue(match_preset(checked, set(), [tab("https://second.example")], True).matched)
        self.assertFalse(match_preset(checked, set(), [], True).matched)


class BuiltinRuleTests(unittest.TestCase):
    def test_fortnite_builtin_matches_only_its_configured_url(self):
        preset = _builtin("builtin-fortnite-minimal")
        matching = [
            tab("https://www.xbox.com/en-US/play/games/fortnite/bt5p2x999vh2", "Fortnite | Xbox Cloud Gaming"),
            tab("https://www.xbox.com/en-US/play/games/fortnite/bt5p2x999vh2?x=1", "Fortnite | Xbox Cloud Gaming"),
        ]
        for item in matching:
            self.assertTrue(match_preset(preset, set(), [item], True).matched, item)
        non_matching = [
            tab("https://www.xbox.com/en-US/play", "Xbox Cloud Gaming"),
            tab("https://www.xbox.com/en-US/play/games/fortnite", "Fortnite catalog"),
            tab("https://www.xbox.com/en-US/play/games/apex-legends/abc", "Apex Legends | Xbox Cloud Gaming"),
            tab("https://play.geforcenow.com/fortnite", "Fortnite on GeForce NOW"),
            tab("https://xbox.com.example.org/en-US/play/games/fortnite/bt5p2x999vh2", "Fortnite"),
        ]
        for item in non_matching:
            self.assertFalse(match_preset(preset, set(), [item], True).matched, item)

    def test_fortnite_lyre_builtin_matches_only_its_configured_url(self):
        preset = _builtin("builtin-fortnite-lyre")
        matching = [
            tab("https://play.geforcenow.com/fortnite", "Fortnite on GeForce NOW"),
            tab("https://play.geforcenow.com/fortnite/play", "Fortnite on GeForce NOW"),
        ]
        for item in matching:
            self.assertTrue(match_preset(preset, set(), [item], True).matched, item)
        non_matching = [
            tab("https://play.geforcenow.com/games?cmsId=100013311", "NVIDIA GeForce NOW"),
            tab("https://play.geforcenow.com/games", "Play Fortnite | NVIDIA GeForce NOW"),
            tab("https://play.geforcenow.com/fortnite-festival", "Fortnite Festival"),
            tab("https://play.geforcenow.com.example.org/fortnite", "Fortnite on GeForce NOW"),
            tab("https://www.xbox.com/en-US/play/games/fortnite/bt5p2x999vh2", "Xbox Cloud Gaming"),
        ]
        for item in non_matching:
            self.assertFalse(match_preset(preset, set(), [item], True).matched, item)

    def test_roblox_builtin_matches_desktop_process_without_lyre(self):
        preset = _builtin("builtin-roblox-lyre")
        self.assertTrue(match_preset(preset, {"robloxplayerbeta.exe"}, [], True).matched)
        self.assertTrue(match_preset(preset, {"robloxplayerbeta.exe", "lyre.exe"}, [], True).matched)
        self.assertFalse(match_preset(preset, {"lyre.exe"}, [], True).matched)

    def test_builtin_rules_are_editable(self):
        preset = _builtin("builtin-fortnite-minimal")
        edited = dict(preset, source_type="website", website_url="https://example.com/my-game")
        self.assertTrue(validate_preset(edited))
        self.assertTrue(
            match_preset(edited, set(), [tab("https://example.com/my-game/play", "My Game")], True).matched
        )
        self.assertFalse(
            match_preset(
                edited,
                set(),
                [tab("https://www.xbox.com/en-US/play/games/fortnite/bt5p2x999vh2", "Fortnite")],
                True,
            ).matched
        )
        desktop = dict(preset, source_type="desktop", app_path="MyGame.exe", website_url="")
        self.assertTrue(match_preset(desktop, {"mygame.exe"}, [], True).matched)
        both = dict(
            preset,
            source_type="either",
            app_path="MyGame.exe",
            website_url="https://example.com/my-game",
        )
        self.assertTrue(match_preset(both, {"mygame.exe"}, [], True).matched)
        self.assertTrue(match_preset(both, set(), [tab("https://example.com/my-game", "My Game")], True).matched)
        disabled_draft = dict(preset, enabled=False, source_type="website", website_url="")
        self.assertEqual(validate_preset(disabled_draft)["website_url"], "")
        with self.assertRaises(ValidationError):
            validate_preset(dict(preset, source_type="website", website_url=""))
        with self.assertRaises(ValidationError):
            validate_preset(dict(preset, source_type="builtin"))


class ValidationTests(unittest.TestCase):
    def test_default_presets_are_valid_and_safe(self):
        presets = support.default_presets()
        cleaned = validate_preset(presets[0])
        self.assertEqual(cleaned["kind"], "fortnite_minimal")
        self.assertEqual(cleaned["source_type"], "website")
        for preset in presets:
            validate_preset(preset)
            self.assertIn(preset["source_type"], ("desktop", "website", "either"))
        self.assertEqual(len(presets), 4)
        self.assertTrue(all(p["source_type"] != "builtin" for p in presets))
        minecraft = next(p for p in presets if p["id"] == "minecraft-test")
        self.assertFalse(minecraft["enabled"])
        self.assertEqual(minecraft["source_type"], "either")
        self.assertEqual(minecraft["website_url"], "https://minecraft.net/")
        roblox = next(p for p in presets if p["id"] == "builtin-roblox-lyre")
        self.assertEqual(roblox["source_type"], "desktop")
        self.assertEqual(roblox["app_path"], "RobloxPlayerBeta.exe")
        joined = str(presets).lower()
        self.assertNotIn("discord.gg", joined)
        self.assertNotIn("d:/rpc", joined)

    def test_application_id_validation(self):
        self.assertEqual(validate_application_id("123456789012345678"), "123456789012345678")
        self.assertEqual(validate_application_id("", required=False), "")
        for bad in ("123", "12345678901234567a", "12345678901234567890123"):
            with self.assertRaises(ValueError):
                validate_application_id(bad)
        with self.assertRaises(ValueError):
            validate_application_id("")

    def test_artwork_validation(self):
        self.assertEqual(validate_artwork("my_cover-1.png"), "my_cover-1.png")
        self.assertEqual(
            validate_artwork("https://cdn.discordapp.com/app-assets/123/456.png"),
            "https://cdn.discordapp.com/app-assets/123/456.png",
        )
        for bad in ("bad key!", "https://", "x" * 600):
            with self.assertRaises(ValueError):
                validate_artwork(bad)

    def test_exe_validation(self):
        self.assertEqual(validate_exe_path("Minecraft.exe"), "Minecraft.exe")
        self.assertEqual(exe_basename("C:\\Games\\Game.EXE"), "game.exe")
        for bad in ("", "game.txt", "C:\\missing\\game.exe", "bad?.exe"):
            with self.assertRaises(ValueError):
                validate_exe_path(bad)
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "Game.exe"
            path.write_bytes(b"MZ")
            self.assertEqual(validate_exe_path(str(path)), str(path))
            self.assertEqual(validate_exe_path(f'"{path}"'), str(path))

    def test_preset_validation(self):
        with self.assertRaises(ValidationError) as ctx:
            validate_preset(custom_preset(name="", website_url="ftp://bad"))
        errors = "\n".join(ctx.exception.errors)
        self.assertIn("Display name", errors)
        self.assertIn("http:// or https://", errors)

        enabled_no_id = custom_preset(application_id="")
        with self.assertRaises(ValidationError):
            validate_preset(enabled_no_id)

        draft = custom_preset(enabled=False, application_id="", website_url="")
        cleaned = validate_preset(draft)
        self.assertFalse(cleaned["enabled"])
        self.assertEqual(cleaned["website_url"], "")

        with self.assertRaises(ValidationError):
            validate_preset(custom_preset(details="x" * 129))

        one_source = custom_preset(source_type="desktop", website_url="")
        self.assertEqual(validate_preset(one_source)["source_type"], "desktop")

        valid_url = validate_website_url("https://minecraft.net/")
        self.assertEqual(valid_url, "https://minecraft.net/")


class PresetMatchTests(unittest.TestCase):
    def test_desktop_only_match(self):
        preset = custom_preset(source_type="desktop", app_path="Minecraft.exe")
        result = match_preset(preset, {"minecraft.exe"}, [], True)
        self.assertTrue(result.matched)
        self.assertEqual(result.source_label, "Desktop app: Minecraft.exe")
        missing = match_preset(preset, set(), [], True)
        self.assertFalse(missing.matched)
        self.assertIn("Minecraft.exe is not running", missing.reason)

    def test_website_only_match_and_unavailable_browser_reason(self):
        preset = custom_preset(source_type="website", website_url="https://minecraft.net/")
        result = match_preset(
            preset,
            set(),
            [tab("https://www.minecraft.net/en-us/article", "Minecraft")],
            True,
        )
        self.assertTrue(result.matched)
        self.assertIn("Website:", result.source_label)
        self.assertIn("www.minecraft.net/en-us/article", result.source_label)
        offline = match_preset(preset, set(), [], False)
        self.assertFalse(offline.matched)
        self.assertIn("Browser helper is not connected", offline.reason)

    def test_either_source_reports_exact_match(self):
        preset = custom_preset(source_type="either")
        via_app = match_preset(preset, {"minecraft.exe"}, [], True)
        self.assertTrue(via_app.matched)
        self.assertTrue(via_app.source_label.startswith("Either -> Desktop app:"))
        via_site = match_preset(
            preset, set(), [tab("https://minecraft.net/", "Minecraft")], True
        )
        self.assertTrue(via_site.matched)
        self.assertIn("Website:", via_site.source_label)
        both = match_preset(
            preset,
            {"minecraft.exe"},
            [tab("https://minecraft.net/", "Minecraft")],
            True,
        )
        self.assertIn("Desktop app:", both.source_label)
        self.assertIn("Website:", both.source_label)
        none = match_preset(preset, set(), [tab("https://example.com/", "Other")], True)
        self.assertFalse(none.matched)
        self.assertIn("Neither source matched", none.reason)

    def test_idle_catalog_pages_do_not_activate_default_presets(self):
        presets = support.default_presets()
        tabs = [
            tab("https://play.geforcenow.com/games", "NVIDIA GeForce NOW", 1),
            tab("https://play.geforcenow.com/mall", "NVIDIA GeForce NOW", 2),
            tab("https://www.xbox.com/en-US/play", "Xbox Cloud Gaming", 3),
        ]
        for preset in presets[:2]:
            result = match_preset(preset, set(), tabs, True)
            self.assertFalse(result.matched)
            self.assertIn("No open tab matches", result.reason)
            self.assertIn("Checked 3 tab(s)", result.reason)

    def test_roblox_builtin_matches_with_or_without_lyre(self):
        roblox = next(p for p in support.default_presets() if p["kind"] == "roblox_lyre")
        with_lyre = match_preset(
            roblox, {"robloxplayerbeta.exe", "lyre.exe"}, [], True
        )
        self.assertTrue(with_lyre.matched)
        self.assertEqual(with_lyre.source_label, "Desktop app: RobloxPlayerBeta.exe")
        without = match_preset(roblox, {"robloxplayerbeta.exe"}, [], True)
        self.assertTrue(without.matched)
        self.assertEqual(without.source_label, "Desktop app: RobloxPlayerBeta.exe")
        missing = match_preset(roblox, {"lyre.exe"}, [], True)
        self.assertFalse(missing.matched)
        self.assertIn("RobloxPlayerBeta.exe is not running", missing.reason)


if __name__ == "__main__":
    unittest.main()
