import os
import tempfile
import unittest
from pathlib import Path

import support
from detection import (
    ValidationError,
    cloud_fortnite_service,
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


class CloudFortniteTests(unittest.TestCase):
    def test_geforce_fortnite_matches(self):
        cases = [
            tab("https://play.geforcenow.com/", "Fortnite on GeForce NOW"),
            tab("https://play.geforcenow.com/games", "Play Fortnite | NVIDIA GeForce NOW"),
            tab("https://play.geforcenow.com/games?cmsId=100013311", "NVIDIA GeForce NOW"),
            tab("https://play.geforcenow.com/games?game-id=46bfab06-d864-465d-9e56-2d9e45cdee0a", "NVIDIA GeForce NOW"),
            tab("https://play.geforcenow.com/games?shortName=fortnite_gfn_pc", "NVIDIA GeForce NOW"),
            tab("https://play.geforcenow.com/fortnite", "NVIDIA GeForce NOW"),
        ]
        for item in cases:
            self.assertEqual(cloud_fortnite_service(item), "GeForce NOW", item)

    def test_geforce_idle_catalog_and_other_games_do_not_match(self):
        cases = [
            tab("https://play.geforcenow.com/", "NVIDIA GeForce NOW"),
            tab("https://play.geforcenow.com/games", "NVIDIA GeForce NOW"),
            tab("https://play.geforcenow.com/mall", "NVIDIA GeForce NOW"),
            tab("https://play.geforcenow.com/games?cmsId=999", "NVIDIA GeForce NOW"),
            tab("https://play.geforcenow.com/", "Apex Legends on GeForce NOW"),
            tab("https://play.geforcenow.com/", "Fortnite Festival on GeForce NOW"),
            tab("https://play.geforcenow.com/", "LEGO Fortnite on GeForce NOW"),
            tab("https://play.geforcenow.com.example.org/fortnite", "Fortnite on GeForce NOW"),
            tab("http://play.geforcenow.com/fortnite", "Fortnite on GeForce NOW"),
        ]
        for item in cases:
            self.assertIsNone(cloud_fortnite_service(item), item)

    def test_xbox_fortnite_matches(self):
        cases = [
            tab("https://www.xbox.com/en-US/play/games/fortnite/bt5p2x999vh2", "Xbox Cloud Gaming"),
            tab("https://www.xbox.com/en-US/play/games/fortnite/anything", "Xbox Cloud Gaming"),
            tab("https://www.xbox.com/en-US/play", "Fortnite | Xbox Cloud Gaming"),
            tab("https://play.xbox.com/play/fortnite", "Fortnite"),
        ]
        for item in cases:
            self.assertEqual(cloud_fortnite_service(item), "Xbox Cloud Gaming", item)

    def test_xbox_idle_and_other_games_do_not_match(self):
        cases = [
            tab("https://www.xbox.com/en-US/play", "Xbox Cloud Gaming"),
            tab("https://www.xbox.com/en-US/", "Fortnite | Xbox Cloud Gaming"),
            tab("https://www.xbox.com/en-US/play/games/apex-legends/abc", "Apex Legends | Xbox Cloud Gaming"),
            tab("https://www.xbox.com/en-US/play", "Fortnite Festival | Xbox Cloud Gaming"),
            tab("https://www.xbox.com/en-US/play", "LEGO Fortnite | Xbox Cloud Gaming"),
            tab("https://xbox.com.example.org/play", "Fortnite | Xbox Cloud Gaming"),
        ]
        for item in cases:
            self.assertIsNone(cloud_fortnite_service(item), item)


class ValidationTests(unittest.TestCase):
    def test_default_presets_are_valid_and_safe(self):
        presets = support.default_presets()
        cleaned = validate_preset(presets[0])
        self.assertEqual(cleaned["kind"], "fortnite_minimal")
        for preset in presets:
            validate_preset(preset)
        self.assertEqual(len(presets), 4)
        minecraft = next(p for p in presets if p["id"] == "minecraft-test")
        self.assertFalse(minecraft["enabled"])
        self.assertEqual(minecraft["source_type"], "either")
        self.assertEqual(minecraft["website_url"], "https://minecraft.net/")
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

    def test_cloud_idle_pages_do_not_activate(self):
        presets = support.default_presets()
        tabs = [
            tab("https://play.geforcenow.com/games", "NVIDIA GeForce NOW", 1),
            tab("https://play.geforcenow.com/mall", "NVIDIA GeForce NOW", 2),
            tab("https://www.xbox.com/en-US/play", "Xbox Cloud Gaming", 3),
        ]
        for preset in presets[:2]:
            result = match_preset(preset, set(), tabs, True)
            self.assertFalse(result.matched)
            self.assertIn("Idle catalog pages do not match", result.reason)

    def test_roblox_requires_lyre_for_match_text(self):
        roblox = next(p for p in support.default_presets() if p["kind"] == "roblox_lyre")
        with_lyre = match_preset(
            roblox, {"robloxplayerbeta.exe", "lyre.exe"}, [], True
        )
        self.assertTrue(with_lyre.matched)
        self.assertIn("Lyre.exe", with_lyre.source_label)
        without = match_preset(roblox, {"robloxplayerbeta.exe"}, [], True)
        self.assertFalse(without.matched)
        self.assertIn("No custom Roblox presence", without.reason)


if __name__ == "__main__":
    unittest.main()
