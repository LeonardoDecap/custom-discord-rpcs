import hashlib
import json
import tempfile
import unittest
from pathlib import Path

import support

import paths
import storage
import updater

GOOD_URL = (
    "https://github.com/LeonardoDecap/custom-discord-rpcs/releases/download/"
    "v1.2.0/Custom-Discord-RPCs-Setup-1.2.0.exe"
)
GOOD_DIGEST = "sha256:" + "ab" * 32


def release_payload(tag="v1.2.0", name_version="1.2.0", **overrides):
    asset_name = f"Custom-Discord-RPCs-Setup-{name_version}.exe"
    payload = {
        "tag_name": tag,
        "draft": False,
        "prerelease": False,
        "body": "Release notes here.",
        "assets": [
            {
                "name": asset_name,
                "browser_download_url": (
                    "https://github.com/LeonardoDecap/custom-discord-rpcs/releases/download/"
                    f"{tag}/{asset_name}"
                ),
                "size": 1234,
                "digest": GOOD_DIGEST,
            }
        ],
    }
    payload.update(overrides)
    return payload


class FakeResponse:
    def __init__(self, body=b"", status=200, final_url=None, read_error=None):
        self.body = bytes(body)
        self.status = status
        self.final_url = final_url
        self.read_error = read_error
        self._pos = 0

    def read(self, size=-1):
        if self.read_error is not None:
            raise self.read_error
        if size is None or size < 0:
            end = len(self.body)
        else:
            end = min(len(self.body), self._pos + size)
        chunk = self.body[self._pos:end]
        self._pos = end
        return chunk

    def geturl(self):
        return self.final_url

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb):
        return False


class FakeOpener:
    def __init__(self, response=None, error=None):
        self.response = response
        self.error = error
        self.requests = []

    def __call__(self, request, timeout):
        self.requests.append((request, timeout))
        if self.error is not None:
            raise self.error
        response = self.response
        if getattr(response, "final_url", None) is None:
            response.final_url = request.full_url
        return response


def api_opener(payload, status=200):
    body = json.dumps(payload).encode("utf-8") if not isinstance(payload, bytes) else payload
    return FakeOpener(FakeResponse(body, status=status))


class SemverTests(unittest.TestCase):
    def test_strictly_newer_detection(self):
        self.assertTrue(updater.is_newer("1.1.0", "1.0.2"))
        self.assertTrue(updater.is_newer("v1.1.0", "1.0.2"))
        self.assertTrue(updater.is_newer("1.0.10", "1.0.9"))
        self.assertTrue(updater.is_newer("1.10.0", "1.9.9"))
        self.assertTrue(updater.is_newer("2.0.0", "1.99.99"))
        self.assertFalse(updater.is_newer("1.0.2", "1.0.2"))
        self.assertFalse(updater.is_newer("v1.0.2", "1.0.2"))
        self.assertFalse(updater.is_newer("1.0.1", "1.0.2"))
        self.assertFalse(updater.is_newer("0.9.9", "1.0.2"))
        self.assertFalse(updater.is_newer("1.1", "1.0.2"))
        self.assertFalse(updater.is_newer("1.0.2.0", "1.0.2"))
        self.assertFalse(updater.is_newer("not-a-version", "1.0.2"))
        self.assertFalse(updater.is_newer("", "1.0.2"))
        self.assertFalse(updater.is_newer(None, "1.0.2"))
        self.assertFalse(updater.is_newer("1.0.2", "garbage"))
        self.assertFalse(updater.is_newer("1.0.3", "garbage"), "an invalid current version never offers an update")

    def test_prerelease_ordering(self):
        order = [
            "1.0.0-alpha",
            "1.0.0-alpha.1",
            "1.0.0-alpha.beta",
            "1.0.0-beta",
            "1.0.0-beta.2",
            "1.0.0-beta.11",
            "1.0.0-rc.1",
            "1.0.0",
        ]
        for index, lower in enumerate(order):
            self.assertEqual(updater.compare_versions(lower, lower), 0, lower)
            for higher in order[index + 1:]:
                self.assertEqual(updater.compare_versions(lower, higher), -1, (lower, higher))
                self.assertEqual(updater.compare_versions(higher, lower), 1, (higher, lower))
                self.assertTrue(updater.is_newer(higher, lower))
                self.assertFalse(updater.is_newer(lower, higher))
        self.assertTrue(updater.is_newer("1.0.1-rc.1", "1.0.0"))
        self.assertTrue(updater.is_newer("1.1.0", "1.1.0-rc.1"))
        self.assertFalse(updater.is_newer("1.1.0-rc.1", "1.1.0"))

    def test_build_metadata_is_ignored(self):
        self.assertEqual(updater.parse_version("v1.2.3+build.5"), (1, 2, 3, ()))
        self.assertEqual(updater.parse_version("1.2.3-rc.1+abc"), (1, 2, 3, ((1, "rc"), (0, 1))))
        self.assertEqual(updater.compare_versions("1.2.3+build.5", "1.2.3"), 0)
        self.assertFalse(updater.is_newer("1.2.3+build.5", "1.2.3"))
        self.assertEqual(updater.normalized_version("v1.2.3-rc.1+abc"), "1.2.3")
        self.assertEqual(updater.normalized_version(" 1.2.3 "), "1.2.3")

    def test_invalid_versions_raise_for_asset_names(self):
        for bad in (
            "", "1", "1.2", "1.2.3.4", "01.2.3", "1.02.3", "1.2.03", "1.2.3-", "1.2.3-01",
            "1.2.x", "1.2.3+", "1.2.3-rc..1", "1.2.3 4", "v", "latest", None, 123,
        ):
            self.assertIsNone(updater.parse_version(bad), bad)
        with self.assertRaises(updater.UpdateError):
            updater.compare_versions("bad", "1.0.0")
        with self.assertRaises(updater.UpdateError):
            updater.compare_versions("1.0.0", "bad")
        with self.assertRaises(updater.UpdateError):
            updater.normalized_version("1.2")
        with self.assertRaises(updater.UpdateError):
            updater.expected_asset_name("bad")
        self.assertEqual(updater.expected_asset_name("v1.2.3"), "Custom-Discord-RPCs-Setup-1.2.3.exe")
        self.assertEqual(updater.expected_asset_name("1.2.3-rc.1"), "Custom-Discord-RPCs-Setup-1.2.3.exe")


class CheckScheduleTests(unittest.TestCase):
    def test_check_due_rate_limit(self):
        now = 1_700_000_000.0
        self.assertEqual(updater.CHECK_INTERVAL_SECONDS, 86400)
        self.assertTrue(updater.check_due(now, 0), "no previous check")
        self.assertTrue(updater.check_due(now, 0.0))
        self.assertFalse(updater.check_due(now, now), "just checked")
        self.assertFalse(updater.check_due(now + 1, now))
        self.assertFalse(updater.check_due(now + 3600, now))
        self.assertFalse(updater.check_due(now + 86399, now))
        self.assertTrue(updater.check_due(now + 86400, now), "one day later")
        self.assertTrue(updater.check_due(now + 200000, now))
        self.assertFalse(updater.check_due(now, 0, enabled=False), "setting is off")
        self.assertFalse(updater.check_due(now, now, enabled=False))
        self.assertTrue(updater.check_due(now, now + 5), "clock moved backwards")
        self.assertTrue(updater.check_due(now, -50), "negative stamp")
        self.assertTrue(updater.check_due(now, "garbage"))
        self.assertTrue(updater.check_due(now, None))

    def test_repository_links_are_hardcoded(self):
        self.assertEqual(updater.REPO, "LeonardoDecap/custom-discord-rpcs")
        self.assertEqual(
            updater.RELEASES_API_URL,
            "https://api.github.com/repos/LeonardoDecap/custom-discord-rpcs/releases/latest",
        )


class DownloadUrlTests(unittest.TestCase):
    def test_valid_release_asset_urls_pass(self):
        self.assertEqual(updater.validate_download_url(GOOD_URL, "1.2.0"), GOOD_URL)
        self.assertEqual(updater.validate_download_url(GOOD_URL, "v1.2.0"), GOOD_URL)
        no_v = GOOD_URL.replace("/download/v1.2.0/", "/download/1.2.0/")
        self.assertEqual(updater.validate_download_url(no_v, "1.2.0"), no_v)

    def test_unsafe_or_foreign_urls_are_rejected(self):
        bad_urls = (
            GOOD_URL.replace("https://", "http://"),
            GOOD_URL.replace("github.com", "evil.example"),
            GOOD_URL.replace("LeonardoDecap/", "SomeoneElse/"),
            GOOD_URL.replace("custom-discord-rpcs/", "other-repo/"),
            GOOD_URL.replace("/download/v1.2.0/", "/download/v1.2.1/"),
            GOOD_URL.replace("Setup-1.2.0.exe", "Setup-1.2.1.exe"),
            GOOD_URL.replace("Setup-1.2.0.exe", "Setup-1.2.0.exe.exe"),
            GOOD_URL.replace("Setup-1.2.0.exe", "notes.txt"),
            GOOD_URL.replace("https://github.com", "https://user@github.com"),
            GOOD_URL.replace("https://github.com", "https://user:pw@github.com"),
            GOOD_URL.replace("https://github.com", "https://github.com:8443"),
            GOOD_URL.replace("/releases/download/", "/releases/tag/"),
            "https://github.com/LeonardoDecap/custom-discord-rpcs/releases/download/v1.2.0/extra/file.exe",
            "file:///C:/Windows/System32/calc.exe",
            "",
            None,
        )
        for bad in bad_urls:
            with self.subTest(url=bad):
                with self.assertRaises(updater.UpdateError):
                    updater.validate_download_url(bad, "1.2.0")


class FetchReleaseTests(unittest.TestCase):
    def test_fetch_offers_a_newer_release(self):
        opener = api_opener(release_payload())
        result = updater.fetch_latest_release("1.1.0", opener=opener)
        self.assertEqual(result["status"], "available")
        self.assertEqual(result["version"], "1.2.0")
        self.assertEqual(result["tag"], "v1.2.0")
        self.assertEqual(result["asset"], "Custom-Discord-RPCs-Setup-1.2.0.exe")
        self.assertEqual(result["url"], GOOD_URL)
        self.assertEqual(result["size"], 1234)
        self.assertEqual(result["digest"], GOOD_DIGEST)
        self.assertEqual(result["notes"], "Release notes here.")
        request, timeout = opener.requests[0]
        self.assertEqual(request.full_url, updater.RELEASES_API_URL)
        self.assertEqual(request.get_method(), "GET")
        self.assertEqual(timeout, updater.REQUEST_TIMEOUT)
        self.assertTrue(request.full_url.startswith("https://api.github.com/"))

    def test_same_or_older_release_is_up_to_date(self):
        for tag in ("v1.1.0", "v1.0.2", "v1.1.0+build.7"):
            opener = api_opener(release_payload(tag=tag, name_version="1.2.0"))
            result = updater.fetch_latest_release("1.1.0", opener=opener)
            self.assertEqual(result["status"], "up-to-date", tag)
            self.assertNotIn("url", result, tag)

    def test_draft_prerelease_and_missing_assets_are_not_offered(self):
        draft = api_opener(release_payload(tag="v2.0.0", name_version="2.0.0", draft=True))
        self.assertEqual(updater.fetch_latest_release("1.1.0", opener=draft)["status"], "up-to-date")
        pre = api_opener(release_payload(tag="v2.0.0-rc.1", name_version="2.0.0", prerelease=True))
        self.assertEqual(updater.fetch_latest_release("1.1.0", opener=pre)["status"], "up-to-date")
        no_assets = api_opener(release_payload(assets=[]))
        with self.assertRaises(updater.UpdateError):
            updater.fetch_latest_release("1.1.0", opener=no_assets)
        no_match = api_opener(release_payload(name_version="1.2.1"))
        with self.assertRaises(updater.UpdateError):
            updater.fetch_latest_release("1.1.0", opener=no_match)
        not_a_list = api_opener(release_payload(assets={"name": "x"}))
        with self.assertRaises(updater.UpdateError):
            updater.fetch_latest_release("1.1.0", opener=not_a_list)

    def test_insecure_asset_links_are_not_offered(self):
        for bad_link in (
            GOOD_URL.replace("https://", "http://"),
            GOOD_URL.replace("github.com", "evil.example"),
            GOOD_URL.replace("Setup-1.2.0.exe", "Setup-9.9.9.exe"),
        ):
            payload = release_payload()
            payload["assets"][0]["browser_download_url"] = bad_link
            with self.subTest(url=bad_link):
                with self.assertRaises(updater.UpdateError):
                    updater.fetch_latest_release("1.1.0", opener=api_opener(payload))

    def test_unreachable_or_broken_api_raises_update_error(self):
        cases = {
            "offline": FakeOpener(error=OSError("network unreachable")),
            "timeout": FakeOpener(error=TimeoutError("timed out")),
            "http 500": FakeOpener(FakeResponse(b"oops", status=500)),
            "http 403": FakeOpener(FakeResponse(b"{}", status=403)),
            "not json": FakeOpener(FakeResponse(b"<html>nope</html>")),
            "not utf8": FakeOpener(FakeResponse(b"\xff\xfe\x00")),
            "json list": FakeOpener(FakeResponse(b"[]")),
            "json string": FakeOpener(FakeResponse(b'"hello"')),
            "too large": FakeOpener(FakeResponse(b" " * (updater.MAX_API_BYTES + 1))),
            "read error": FakeOpener(FakeResponse(b"", read_error=ConnectionResetError("reset"))),
        }
        for label, opener in cases.items():
            with self.subTest(case=label):
                with self.assertRaises(updater.UpdateError):
                    updater.fetch_latest_release("1.1.0", opener=opener)

    def test_missing_or_invalid_tags_raise_update_error(self):
        for tag in (None, "", "latest", "v1.0", "v1.2.3.4", 12):
            with self.subTest(tag=tag):
                opener = api_opener(release_payload(tag=tag, name_version="1.2.0"))
                with self.assertRaises(updater.UpdateError):
                    updater.fetch_latest_release("1.1.0", opener=opener)

    def test_dev_current_version_does_not_crash(self):
        opener = api_opener(release_payload())
        result = updater.fetch_latest_release("dev", opener=opener)
        self.assertEqual(result, {"status": "up-to-date", "version": "dev"})

    def test_bad_digest_and_size_fields_are_tolerated(self):
        payload = release_payload()
        payload["assets"][0]["digest"] = "md5:1234"
        payload["assets"][0]["size"] = "huge"
        result = updater.fetch_latest_release("1.1.0", opener=api_opener(payload))
        self.assertEqual(result["status"], "available")
        self.assertEqual(result["digest"], "")
        self.assertEqual(result["size"], 0)

    def test_default_current_version_is_app_version(self):
        self.assertEqual(paths.VERSION, "1.1.0")


class DownloadInstallerTests(unittest.TestCase):
    def _download(self, opener, version="1.2.0", url=GOOD_URL, **kwargs):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        path = updater.download_installer(url, temp.name, version, opener=opener, **kwargs)
        return path, Path(temp.name)

    def test_download_verifies_name_size_and_digest(self):
        body = b"MZ fake installer bytes"
        digest = "sha256:" + hashlib.sha256(body).hexdigest()
        opener = FakeOpener(FakeResponse(body, final_url="https://objects.githubusercontent.com/asset-1"))
        path, folder = self._download(opener, size=len(body), digest=digest)
        self.assertEqual(path, folder / "Custom-Discord-RPCs-Setup-1.2.0.exe")
        self.assertEqual(path.read_bytes(), body)
        request, timeout = opener.requests[0]
        self.assertEqual(request.full_url, GOOD_URL)
        self.assertEqual(request.get_method(), "GET")
        self.assertEqual(timeout, updater.DOWNLOAD_TIMEOUT)

    def test_download_accepts_release_assets_host_redirect(self):
        body = b"installer"
        for host in ("https://objects.githubusercontent.com/x", "https://release-assets.githubusercontent.com/x",
                     "https://github.com/LeonardoDecap/custom-discord-rpcs/releases/download/v1.2.0/"
                     "Custom-Discord-RPCs-Setup-1.2.0.exe"):
            opener = FakeOpener(FakeResponse(body, final_url=host))
            path, _folder = self._download(opener)
            self.assertEqual(path.read_bytes(), body)

    def test_download_rejects_unsafe_url_before_any_request(self):
        opener = FakeOpener(FakeResponse(b"x"))
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        bad = GOOD_URL.replace("https://", "http://")
        with self.assertRaises(updater.UpdateError):
            updater.download_installer(bad, temp.name, "1.2.0", opener=opener)
        self.assertEqual(opener.requests, [])
        self.assertEqual(list(Path(temp.name).iterdir()), [])

    def test_download_rejects_expected_name_mismatch(self):
        opener = FakeOpener(FakeResponse(b"x"))
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        with self.assertRaises(updater.UpdateError):
            updater.download_installer(GOOD_URL, temp.name, "1.2.0", expected_name="Other.exe", opener=opener)
        self.assertEqual(opener.requests, [])
        self.assertEqual(list(Path(temp.name).iterdir()), [])

    def test_checksum_and_size_mismatch_leave_no_file(self):
        body = b"installer bytes"
        good = "sha256:" + hashlib.sha256(body).hexdigest()
        for kwargs in (
            {"digest": "sha256:" + "0" * 64},
            {"size": len(body) + 1},
            {"digest": good, "size": len(body) + 5},
        ):
            temp = tempfile.TemporaryDirectory()
            self.addCleanup(temp.cleanup)
            opener = FakeOpener(FakeResponse(body))
            with self.subTest(**{k: str(v) for k, v in kwargs.items()}):
                with self.assertRaises(updater.UpdateError):
                    updater.download_installer(GOOD_URL, temp.name, "1.2.0", opener=opener, **kwargs)
                self.assertEqual(list(Path(temp.name).iterdir()), [])

    def test_redirect_to_unexpected_host_is_refused(self):
        for final_url in (
            "https://evil.example/Custom-Discord-RPCs-Setup-1.2.0.exe",
            "http://objects.githubusercontent.com/x",
            "https://github.com.evil.example/x",
            "file:///C:/Windows/System32/calc.exe",
        ):
            temp = tempfile.TemporaryDirectory()
            self.addCleanup(temp.cleanup)
            opener = FakeOpener(FakeResponse(b"evil", final_url=final_url))
            with self.subTest(final=final_url):
                with self.assertRaises(updater.UpdateError):
                    updater.download_installer(GOOD_URL, temp.name, "1.2.0", opener=opener)
                self.assertEqual(list(Path(temp.name).iterdir()), [])

    def test_http_error_network_error_and_empty_body_fail_quietly(self):
        cases = {
            "http 404": FakeOpener(FakeResponse(b"missing", status=404)),
            "http 500": FakeOpener(FakeResponse(b"oops", status=500)),
            "offline": FakeOpener(error=OSError("network unreachable")),
            "timeout": FakeOpener(error=TimeoutError("timed out")),
            "empty": FakeOpener(FakeResponse(b"")),
            "read error": FakeOpener(FakeResponse(b"partial-bytes", read_error=ConnectionResetError("reset"))),
        }
        for label, opener in cases.items():
            temp = tempfile.TemporaryDirectory()
            self.addCleanup(temp.cleanup)
            with self.subTest(case=label):
                with self.assertRaises(updater.UpdateError):
                    updater.download_installer(GOOD_URL, temp.name, "1.2.0", opener=opener)
                self.assertEqual(list(Path(temp.name).iterdir()), [], "no partial file left behind")

    def test_oversized_download_is_stopped_and_removed(self):
        original = updater.MAX_INSTALLER_BYTES
        updater.MAX_INSTALLER_BYTES = 16
        self.addCleanup(setattr, updater, "MAX_INSTALLER_BYTES", original)
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        opener = FakeOpener(FakeResponse(b"x" * 64))
        with self.assertRaises(updater.UpdateError):
            updater.download_installer(GOOD_URL, temp.name, "1.2.0", opener=opener)
        self.assertEqual(list(Path(temp.name).iterdir()), [])

    def test_launch_installer_failure_is_quiet(self):
        with tempfile.TemporaryDirectory() as temp:
            missing = Path(temp) / "no-such-installer.exe"
            self.assertIs(updater.launch_installer(missing), False)


class UpdateStatusViewTests(unittest.TestCase):
    def test_status_texts_and_button_visibility(self):
        self.assertEqual(
            updater.update_status_view({}),
            ("Not checked yet. Automatic checks run at startup and once a day.", "muted", False),
        )
        self.assertEqual(
            updater.update_status_view({"status": "idle", "last_check": 123.0}),
            ("Automatic checks run once a day. Nothing installs without your click.", "muted", False),
        )
        self.assertEqual(updater.update_status_view({"status": "checking"}),
                         ("Checking for updates...", "muted", False))
        self.assertEqual(updater.update_status_view({"status": "downloading", "version": "1.2.0"}),
                         ("Downloading version 1.2.0...", "muted", False))
        self.assertEqual(updater.update_status_view({"status": "installing"}),
                         ("Closing the app to start the installer...", "muted", False))
        self.assertEqual(
            updater.update_status_view({"status": "available", "version": "1.2.0", "current": "1.1.0"}),
            ("Version 1.2.0 is available. You have 1.1.0.", "accent", True),
        )
        self.assertEqual(
            updater.update_status_view(
                {"status": "available", "version": "1.2.0", "current": "1.1.0",
                 "error": "Update download failed. Nothing was installed."}
            ),
            ("Update download failed. Nothing was installed.", "warn", True),
        )
        self.assertEqual(
            updater.update_status_view({"status": "up-to-date", "current": "1.1.0"}),
            ("You have the latest version (1.1.0).", "success", False),
        )
        self.assertEqual(
            updater.update_status_view({"status": "error", "error": "Could not check for updates."}),
            ("Could not check for updates.", "warn", False),
        )
        self.assertEqual(
            updater.update_status_view({"status": "error"}),
            ("Could not check for updates. It will try again later.", "warn", False),
        )
        self.assertEqual(
            updater.update_status_view({"status": "available", "version": "1.2.0"}),
            (f"Version 1.2.0 is available. You have {paths.VERSION}.", "accent", True),
        )
        self.assertEqual(updater.update_status_view(None)[2], False)


class UpdateSettingsTests(unittest.TestCase):
    def test_defaults_enable_daily_checks(self):
        self.assertIs(storage.DEFAULT_SETTINGS["check_for_updates"], True)
        self.assertEqual(storage.DEFAULT_SETTINGS["last_update_check"], 0)

    def test_normalize_cleans_timestamp_and_keeps_toggle(self):
        cleaned = storage.normalize_settings(
            {"check_for_updates": False, "last_update_check": 1700000000.9}
        )
        self.assertIs(cleaned["check_for_updates"], False)
        self.assertEqual(cleaned["last_update_check"], 1700000000)
        self.assertIs(storage.normalize_settings({})["check_for_updates"], True)
        self.assertIs(storage.normalize_settings({"check_for_updates": 0})["check_for_updates"], False)
        self.assertIs(storage.normalize_settings({"check_for_updates": "yes"})["check_for_updates"], True)
        for bad in (-5, "not a number", None, float("inf"), float("-inf"), float("nan"), [], {}):
            self.assertEqual(storage.normalize_settings({"last_update_check": bad})["last_update_check"], 0, bad)

    def test_old_settings_file_gets_update_defaults(self):
        with tempfile.TemporaryDirectory() as temp:
            data_dir = Path(temp)
            legacy = {key: value for key, value in storage.DEFAULT_SETTINGS.items()
                      if key not in ("check_for_updates", "last_update_check")}
            legacy["schema_version"] = storage.SETTINGS_SCHEMA_VERSION
            (data_dir / "settings.json").write_text(json.dumps(legacy), encoding="utf-8")
            loaded = storage.load_settings(data_dir)
            self.assertEqual(loaded, storage.DEFAULT_SETTINGS)
            self.assertIs(loaded["check_for_updates"], True)
            self.assertEqual(loaded["last_update_check"], 0)

    def test_round_trip_keeps_update_fields(self):
        with tempfile.TemporaryDirectory() as temp:
            data_dir = Path(temp)
            saved = storage.save_settings(
                data_dir, {"check_for_updates": False, "last_update_check": 1234567890}
            )
            loaded = storage.load_settings(data_dir)
            self.assertEqual(loaded, saved)
            self.assertIs(loaded["check_for_updates"], False)
            self.assertEqual(loaded["last_update_check"], 1234567890)
            stamp = loaded["last_update_check"]
            now = float(stamp) + 3600.0
            self.assertFalse(updater.check_due(now, stamp, loaded["check_for_updates"]))
            self.assertFalse(updater.check_due(now, stamp, True))
            self.assertTrue(updater.check_due(float(stamp) + 86400.0, stamp, True))


if __name__ == "__main__":
    unittest.main()
