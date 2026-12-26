"""Safe update checker and installer downloader for Custom Discord RPCs.

Rules for a 24/7 app:
- One small HTTPS request at startup, then at most once every 24 hours. The
  last-check time lives in settings.json so restarts do not hit the API again.
- Only a strictly newer version is offered (semver comparison; releases marked
  draft or prerelease are ignored).
- Nothing downloads or installs without the user clicking "Update now".
- The installer comes from this repository's GitHub release assets only: the
  URL must use HTTPS and the exact expected asset file name.
- Failures raise UpdateError so the app can log them at debug level and try
  again on the next cycle. Nothing here touches the window or blocks it.
"""
from __future__ import annotations

import hashlib
import hmac
import json
import re
import subprocess
import urllib.parse
import urllib.request
from pathlib import Path

from paths import APP_NAME, VERSION

REPO = "LeonardoDecap/custom-discord-rpcs"
RELEASES_API_URL = f"https://api.github.com/repos/{REPO}/releases/latest"
RELEASES_PAGE_URL = f"https://github.com/{REPO}/releases"
CHECK_INTERVAL_SECONDS = 24 * 60 * 60
REQUEST_TIMEOUT = 8.0
DOWNLOAD_TIMEOUT = 120.0
MAX_API_BYTES = 1 << 20
MAX_INSTALLER_BYTES = 200 * 1024 * 1024
ASSET_PREFIX = "Custom-Discord-RPCs-Setup-"
ALLOWED_DOWNLOAD_HOSTS = (
    "github.com",
    "objects.githubusercontent.com",
    "release-assets.githubusercontent.com",
)

_SEMVER_RE = re.compile(
    r"^[vV]?(\d+)\.(\d+)\.(\d+)(?:-([0-9A-Za-z.-]+))?(?:\+[0-9A-Za-z.-]+)?$"
)
_DIGITS_RE = re.compile(r"^\d+$")


class UpdateError(RuntimeError):
    """An expected update failure: network, API response, or asset check."""


def _numeric_ok(text: str) -> bool:
    return bool(text) and (text == "0" or not text.startswith("0"))


def parse_version(text):
    """Parse semver (optional leading v) into (major, minor, patch, prerelease).

    Returns None when invalid. Build metadata (+...) is ignored for ordering.
    """
    if not isinstance(text, str):
        return None
    match = _SEMVER_RE.match(text.strip())
    if not match:
        return None
    major, minor, patch, pre = match.groups()
    if not all(_numeric_ok(part) for part in (major, minor, patch)):
        return None
    parts: list[tuple[int, object]] = []
    if pre:
        for item in pre.split("."):
            if not item:
                return None
            if _DIGITS_RE.match(item):
                if not _numeric_ok(item):
                    return None
                parts.append((0, int(item)))
            else:
                parts.append((1, item))
    return (int(major), int(minor), int(patch), tuple(parts))


def _compare_prerelease(left, right) -> int:
    if not left and not right:
        return 0
    if not left:
        return 1  # a release sorts after its prereleases
    if not right:
        return -1
    for a, b in zip(left, right):
        if a == b:
            continue
        if a[0] != b[0]:
            return -1 if a[0] < b[0] else 1  # numeric identifiers sort before text
        return -1 if a[1] < b[1] else 1
    if len(left) == len(right):
        return 0
    return -1 if len(left) < len(right) else 1


def compare_versions(left: str, right: str) -> int:
    """Return -1, 0, or 1. Raises UpdateError when either side is not valid semver."""
    a = parse_version(left)
    b = parse_version(right)
    if a is None or b is None:
        raise UpdateError("Invalid version number.")
    if a[:3] != b[:3]:
        return -1 if a[:3] < b[:3] else 1
    return _compare_prerelease(a[3], b[3])


def is_newer(candidate: str, current: str) -> bool:
    """True only when candidate is valid semver and strictly newer than current."""
    try:
        return compare_versions(candidate, current) > 0
    except UpdateError:
        return False


def normalized_version(text: str) -> str:
    """Return the major.minor.patch string for a valid semver, or raise UpdateError."""
    parsed = parse_version(text)
    if parsed is None:
        raise UpdateError("Invalid version number.")
    return f"{parsed[0]}.{parsed[1]}.{parsed[2]}"


def expected_asset_name(version: str) -> str:
    """Exact installer asset name for a version, e.g. Custom-Discord-RPCs-Setup-1.1.0.exe."""
    return f"{ASSET_PREFIX}{normalized_version(version)}.exe"


def check_due(
    now: float,
    last_check: float,
    enabled: bool = True,
    interval: float = CHECK_INTERVAL_SECONDS,
) -> bool:
    """True when an automatic check is allowed now (at most once per interval)."""
    if not enabled:
        return False
    try:
        now = float(now)
        last = float(last_check or 0.0)
    except (TypeError, ValueError):
        return True
    if last <= 0.0:
        return True
    if now < last:  # clock moved backwards: do not wait forever
        return True
    return now - last >= float(interval)


def validate_download_url(url: str, version: str) -> str:
    """Return the URL when it is this repo's HTTPS release asset for ``version``."""
    asset_name = expected_asset_name(version)
    tag_version = normalized_version(version)
    try:
        parts = urllib.parse.urlsplit(str(url))
    except ValueError as exc:
        raise UpdateError("The download link is not valid.") from exc
    if parts.scheme.lower() != "https":
        raise UpdateError("The download link is not HTTPS.")
    if parts.username or parts.password or parts.port not in (None, 443):
        raise UpdateError("The download link has an unexpected host.")
    if (parts.hostname or "").lower() != "github.com":
        raise UpdateError("The download link does not point to GitHub.")
    segments = [urllib.parse.unquote(part) for part in parts.path.split("/")]
    if len(segments) != 7 or segments[0] != "":
        raise UpdateError("The download link is not a release asset.")
    owner, repo, releases, download, tag, name = segments[1:]
    if f"{owner}/{repo}".lower() != REPO.lower() or releases != "releases" or download != "download":
        raise UpdateError("The download link is not from this app's repository.")
    if tag not in (f"v{tag_version}", tag_version):
        raise UpdateError("The download link tag does not match the new version.")
    if name != asset_name:
        raise UpdateError("The download link has an unexpected file name.")
    return str(url)


def _default_open(request, timeout):
    return urllib.request.urlopen(request, timeout=timeout)  # noqa: S310 - fixed HTTPS URL


def _read_json_response(opener, request, timeout, limit: int = MAX_API_BYTES) -> dict:
    with opener(request, timeout=timeout) as response:
        status = int(getattr(response, "status", 200) or 200)
        if status != 200:
            raise UpdateError(f"Update server returned HTTP {status}.")
        raw = response.read(limit + 1)
    if len(raw) > limit:
        raise UpdateError("The update response is too large.")
    try:
        data = json.loads(raw.decode("utf-8"))
    except (ValueError, UnicodeError) as exc:
        raise UpdateError("The update response is not valid JSON.") from exc
    if not isinstance(data, dict):
        raise UpdateError("The update response is not valid.")
    return data


def fetch_latest_release(
    current_version: str = VERSION, opener=None, timeout: float = REQUEST_TIMEOUT
) -> dict:
    """Ask the GitHub Releases API for the latest release and compare versions.

    Returns {"status": "up-to-date", ...} or {"status": "available", "version",
    "tag", "asset", "url", "size", "digest", "notes"}. Raises UpdateError on
    any failure; callers treat that as "try again next cycle".
    """
    opener = opener or _default_open
    request = urllib.request.Request(
        RELEASES_API_URL,
        headers={
            "Accept": "application/vnd.github+json",
            "User-Agent": f"{APP_NAME.replace(' ', '-')}/{VERSION}",
        },
    )
    try:
        data = _read_json_response(opener, request, timeout)
    except UpdateError:
        raise
    except Exception as exc:
        raise UpdateError(f"Could not reach GitHub: {type(exc).__name__}") from exc
    current = str(current_version)
    current_ok = normalized_version(current) if parse_version(current) else current
    if data.get("draft") or data.get("prerelease"):
        return {"status": "up-to-date", "version": current_ok}
    tag = data.get("tag_name")
    if not isinstance(tag, str) or parse_version(tag) is None:
        raise UpdateError("The newest release has no valid version tag.")
    if not is_newer(tag, current):
        return {"status": "up-to-date", "version": current_ok}
    version = normalized_version(tag)
    asset_name = expected_asset_name(version)
    assets = data.get("assets")
    if not isinstance(assets, list):
        raise UpdateError("The newest release has no assets.")
    chosen = None
    for asset in assets:
        if isinstance(asset, dict) and asset.get("name") == asset_name:
            chosen = asset
            break
    if chosen is None:
        raise UpdateError("The newest release has no installer for this version.")
    url = validate_download_url(str(chosen.get("browser_download_url") or ""), version)
    size = chosen.get("size")
    if not isinstance(size, int) or isinstance(size, bool) or size <= 0:
        size = 0
    digest = chosen.get("digest")
    digest = digest if isinstance(digest, str) and digest.lower().startswith("sha256:") else ""
    return {
        "status": "available",
        "version": version,
        "tag": tag,
        "asset": asset_name,
        "url": url,
        "size": size,
        "digest": digest,
        "notes": str(data.get("body") or "")[:4000],
    }


def _final_url_ok(final_url: str) -> bool:
    try:
        parts = urllib.parse.urlsplit(str(final_url))
    except ValueError:
        return False
    return (
        parts.scheme.lower() == "https"
        and (parts.hostname or "").lower() in ALLOWED_DOWNLOAD_HOSTS
        and not parts.username
        and not parts.password
    )


def _remove_quietly(path: Path) -> None:
    try:
        path.unlink(missing_ok=True)
    except OSError:
        pass


def download_installer(
    url: str,
    dest_dir: str | Path,
    version: str,
    *,
    expected_name: str | None = None,
    size: int = 0,
    digest: str = "",
    opener=None,
    timeout: float = DOWNLOAD_TIMEOUT,
) -> Path:
    """Download the release installer into ``dest_dir`` after strict checks.

    Verifies the HTTPS asset URL, the exact release file name, the maximum
    size, the release asset size when given, and the SHA-256 digest when GitHub
    publishes one. Returns the saved path, or raises UpdateError and removes
    the partial file.
    """
    url = validate_download_url(url, version)
    asset_name = expected_asset_name(version)
    if expected_name is not None and expected_name != asset_name:
        raise UpdateError("Unexpected installer name.")
    folder = Path(dest_dir)
    folder.mkdir(parents=True, exist_ok=True)
    target = folder / asset_name
    opener = opener or _default_open
    request = urllib.request.Request(url, headers={"User-Agent": f"{APP_NAME.replace(' ', '-')}/{VERSION}"})
    expected_hash = ""
    if isinstance(digest, str) and digest.lower().startswith("sha256:"):
        candidate = digest.split(":", 1)[1].strip().lower()
        if len(candidate) == 64 and all(ch in "0123456789abcdef" for ch in candidate):
            expected_hash = candidate
    hasher = hashlib.sha256()
    written = 0
    try:
        with opener(request, timeout=timeout) as response:
            status = int(getattr(response, "status", 200) or 200)
            if status != 200:
                raise UpdateError(f"Download returned HTTP {status}.")
            geturl = getattr(response, "geturl", None)
            final_url = geturl() if callable(geturl) else url
            if not _final_url_ok(final_url):
                raise UpdateError("The download was redirected to an unexpected host.")
            with open(target, "wb") as handle:
                while True:
                    chunk = response.read(65536)
                    if not chunk:
                        break
                    written += len(chunk)
                    if written > MAX_INSTALLER_BYTES:
                        raise UpdateError("The installer is larger than expected.")
                    hasher.update(chunk)
                    handle.write(chunk)
    except UpdateError:
        _remove_quietly(target)
        raise
    except Exception as exc:
        _remove_quietly(target)
        raise UpdateError(f"Download failed: {type(exc).__name__}") from exc
    if written <= 0:
        _remove_quietly(target)
        raise UpdateError("The download was empty.")
    if size and written != int(size):
        _remove_quietly(target)
        raise UpdateError("The installer size does not match the release.")
    if expected_hash and not hmac.compare_digest(hasher.hexdigest(), expected_hash):
        _remove_quietly(target)
        raise UpdateError("The installer checksum does not match the release.")
    return target


def launch_installer(path: str | Path) -> bool:
    """Start the downloaded installer. Returns True when it started."""
    try:
        subprocess.Popen([str(path)], close_fds=True)
        return True
    except Exception:
        return False


def update_status_view(state: dict) -> tuple[str, str, bool]:
    """Return (text, tone, show_update_button) for the Settings > Updates panel."""
    state = state or {}
    status = str(state.get("status") or "idle")
    current = str(state.get("current") or VERSION)
    version = str(state.get("version") or "")
    error = str(state.get("error") or "")
    if status == "checking":
        return "Checking for updates...", "muted", False
    if status == "downloading":
        return f"Downloading version {version}...", "muted", False
    if status == "installing":
        return "Closing the app to start the installer...", "muted", False
    if status == "available":
        text = error or f"Version {version} is available. You have {current}."
        return text, ("warn" if error else "accent"), True
    if status == "up-to-date":
        return f"You have the latest version ({current}).", "success", False
    if status == "error":
        return error or "Could not check for updates. It will try again later.", "warn", False
    try:
        last = float(state.get("last_check") or 0.0)
    except (TypeError, ValueError):
        last = 0.0
    if last > 0.0:
        return "Automatic checks run once a day. Nothing installs without your click.", "muted", False
    return "Not checked yet. Automatic checks run at startup and once a day.", "muted", False
