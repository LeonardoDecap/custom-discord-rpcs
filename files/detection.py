"""Preset validation and detection rules for Custom Discord RPCs.

Rules are intentionally small and testable:
- Website rules compare parsed URL hosts and optional path prefixes.
- Desktop rules compare executable base names.
- Cloud Fortnite rules keep the narrow Xbox Cloud Gaming / GeForce NOW checks.
"""
from __future__ import annotations

import os
import re
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import parse_qsl, urlsplit

GEFORCE_HOST = "play.geforcenow.com"
GEFORCE_FORTNITE_APP_ID = "46bfab06-d864-465d-9e56-2d9e45cdee0a"
GEFORCE_FORTNITE_CMS_ID = "100013311"
GEFORCE_FORTNITE_SHORT_NAME = "fortnite_gfn_pc"

LYRE_PROCESS = "lyre.exe"
ROBLOX_PROCESS = "robloxplayerbeta.exe"
BUILTIN_KINDS = ("fortnite_minimal", "fortnite_lyre", "roblox_lyre")
SOURCE_TYPES = ("desktop", "website", "either")
SOURCE_LABELS = {"desktop": "Desktop app", "website": "Website", "either": "Either"}
KIND_LABELS = {
    "fortnite_minimal": "Built-in cloud",
    "fortnite_lyre": "Built-in cloud",
    "roblox_lyre": "Built-in app",
    "custom": "Custom",
}

_FORTNITE_SPINOFF = re.compile(
    r"\bfortnite\s*(?:®|™)?\s*[:-]?\s*(?:festival|save the world)\b"
    r"|\blego\s*(?:®|™)?\s*fortnite\b",
    re.IGNORECASE,
)
_FORTNITE_WORD = re.compile(r"\bfortnite\b", re.IGNORECASE)
_GEFORCE_STREAMER_TITLE = re.compile(r"^\s*(.+?)\s+on\s+geforce\s+now\s*$", re.IGNORECASE)
_GEFORCE_DETAIL_TITLE = re.compile(
    r"^\s*play\s+(.+?)\s*\|\s*nvidia\s+geforce\s+now\s*$", re.IGNORECASE
)
_XBOX_NAMED_TITLE = re.compile(r"^\s*(.+?)\s*\|\s*Xbox Cloud Gaming\s*$", re.IGNORECASE)
_XBOX_PLAY_SEGMENT = re.compile(r"(?:^|/)play(?:/|$)", re.IGNORECASE)
_XBOX_PRODUCT_SEGMENT = re.compile(r"(?:^|/)bt5p2x999vh2(?:/|$)")
_XBOX_FORTNITE_SEGMENT = re.compile(r"(?:^|/)fortnite(?:[-/]|$)")
_XBOX_GAME_SLUG_1 = re.compile(r"^/[^/]+/play/games/([^/]+)", re.IGNORECASE)
_XBOX_GAME_SLUG_2 = re.compile(r"^/play/games/([^/]+)", re.IGNORECASE)
_ARTWORK_KEY = re.compile(r"^[A-Za-z0-9_.-]{1,256}$")
_LABEL_RE = re.compile(r"^[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?$")


class ValidationError(ValueError):
    """One or more readable validation errors."""

    def __init__(self, errors: list[str] | str):
        if isinstance(errors, str):
            errors = [errors]
        self.errors = list(errors)
        super().__init__("\n".join(self.errors))


@dataclass(frozen=True)
class WebRule:
    host: str
    path: str
    original: str

    def describe(self) -> str:
        host_note = self.host
        if not self.host.startswith("www."):
            host_note = f"{self.host} (also www.{self.host})"
        path_note = self.path if self.path != "/" else "any path"
        return f"host {host_note}, {path_note}; query and fragment ignored"


@dataclass(frozen=True)
class TriggerResult:
    matched: bool
    source_label: str
    reason: str
    sources: tuple[str, ...] = ()


def _normalize_host(host: str) -> str:
    host = (host or "").strip().lower().rstrip(".")
    if not host:
        raise ValueError("The URL has no host name.")
    try:
        host = host.encode("idna").decode("ascii").lower()
    except UnicodeError as exc:
        raise ValueError("The URL host name is not valid.") from exc
    if len(host) > 253 or " " in host or "/" in host or "@" in host:
        raise ValueError("The URL host name is not valid.")
    labels = host.split(".")
    for label in labels:
        if not label or len(label) > 63 or not _LABEL_RE.fullmatch(label):
            raise ValueError("The URL host name is not valid.")
    return host


def _parse_http_url(value: str, field_name: str = "Website URL"):
    text = (value or "").strip()
    if not text:
        raise ValueError(f"{field_name} is required.")
    if any(ch.isspace() for ch in text):
        raise ValueError(f"{field_name} must not contain spaces.")
    try:
        parts = urlsplit(text)
        host = parts.hostname
        _ = parts.port
    except ValueError as exc:
        raise ValueError(f"{field_name} is not a valid URL.") from exc
    if parts.scheme.lower() not in ("http", "https"):
        raise ValueError(f"{field_name} must start with http:// or https://.")
    if parts.username is not None or parts.password is not None:
        raise ValueError(f"{field_name} must not contain a user name or password.")
    if not host:
        raise ValueError(f"{field_name} has no host name.")
    host = _normalize_host(host)
    return parts, host


def parse_website_rule(value: str) -> WebRule:
    parts, host = _parse_http_url(value, "Website URL")
    path = parts.path or "/"
    if path != "/":
        path = path.rstrip("/") or "/"
    return WebRule(host=host, path=path, original=(value or "").strip())


def _tab_url_info(url: str):
    text = (url or "").strip()
    if not text:
        return None
    try:
        parts = urlsplit(text)
        _ = parts.port
    except ValueError:
        return None
    if parts.scheme.lower() not in ("http", "https"):
        return None
    if parts.username is not None or parts.password is not None:
        return None
    try:
        host = _normalize_host(parts.hostname or "")
    except ValueError:
        return None
    path = parts.path or "/"
    return parts, host, path


def host_matches(rule_host: str, tab_host: str) -> bool:
    """Exact host match. A bare rule host also matches its www. form only."""
    if tab_host == rule_host:
        return True
    if not rule_host.startswith("www.") and tab_host == "www." + rule_host:
        return True
    return False


def path_matches(rule_path: str, tab_path: str) -> bool:
    if rule_path in ("", "/"):
        return True
    prefix = rule_path.rstrip("/")
    tab_path = tab_path or "/"
    return tab_path == prefix or tab_path.startswith(prefix + "/")


def website_match(rule: WebRule, tab_url: str) -> bool:
    info = _tab_url_info(tab_url)
    if not info:
        return False
    _parts, host, path = info
    return host_matches(rule.host, host) and path_matches(rule.path, path)


def tab_display(tab: dict) -> str:
    """Return a short, query-free tab label for local status messages."""
    info = _tab_url_info(str(tab.get("url", "")))
    if not info:
        return "browser tab"
    _parts, host, path = info
    label = host + (path if path != "/" else "")
    title = str(tab.get("title", "") or "").strip()
    if title:
        title = " ".join(title.split())
        if len(title) > 64:
            title = title[:61] + "..."
        return f"{label} - {title}"
    return label


# --- Cloud Fortnite rules (ported from the original extension's narrow checks) ---

def _all_params(parts) -> dict[str, str]:
    params: dict[str, str] = {}
    for key, value in parse_qsl(parts.query, keep_blank_values=True):
        params.setdefault(key, value)
    fragment = parts.fragment or ""
    if "?" in fragment:
        for key, value in parse_qsl(fragment.split("?", 1)[1], keep_blank_values=True):
            params.setdefault(key, value)
    return params


def _named_geforce_title(title: str) -> str:
    text = (title or "").strip()
    match = _GEFORCE_STREAMER_TITLE.fullmatch(text)
    if match:
        return match.group(1).strip()
    match = _GEFORCE_DETAIL_TITLE.fullmatch(text)
    return match.group(1).strip() if match else ""


def _geforce_url(parts) -> bool:
    if parts.scheme.lower() != "https":
        return False
    if (parts.hostname or "").lower() != GEFORCE_HOST:
        return False
    return parts.port in (None, 443)


def _matches_geforce_fortnite(tab: dict, parts) -> bool:
    title = str(tab.get("title", "") or "").strip()
    if _FORTNITE_SPINOFF.search(title):
        return False
    game_name = _named_geforce_title(title)
    if game_name:
        return bool(_FORTNITE_WORD.search(game_name))
    if _FORTNITE_WORD.search(title):
        return True
    params = _all_params(parts)
    if params.get("cmsId", "").strip() == GEFORCE_FORTNITE_CMS_ID:
        return True
    if params.get("game-id", "").strip().lower() == GEFORCE_FORTNITE_APP_ID:
        return True
    if params.get("shortName", "").strip().lower() == GEFORCE_FORTNITE_SHORT_NAME:
        return True
    return bool(re.search(r"(?:^|/)fortnite(?:/|$)", parts.path or "", re.IGNORECASE))


def _clearly_other_geforce(tab: dict, parts) -> bool:
    title = str(tab.get("title", "") or "").strip()
    if _FORTNITE_SPINOFF.search(title):
        return True
    game_name = _named_geforce_title(title)
    if game_name and not _FORTNITE_WORD.search(game_name):
        return True
    params = _all_params(parts)
    cms_id = params.get("cmsId", "").strip()
    game_id = params.get("game-id", "").strip().lower()
    short_name = params.get("shortName", "").strip().lower()
    if cms_id and cms_id != GEFORCE_FORTNITE_CMS_ID:
        return True
    if game_id and game_id != GEFORCE_FORTNITE_APP_ID:
        return True
    if short_name and short_name != GEFORCE_FORTNITE_SHORT_NAME:
        return True
    return False


def _xbox_url(parts) -> bool:
    if parts.scheme.lower() != "https":
        return False
    host = (parts.hostname or "").lower()
    return host == "xbox.com" or host.endswith(".xbox.com")


def _is_xbox_gaming(parts) -> bool:
    host = (parts.hostname or "").lower()
    return host == "play.xbox.com" or bool(_XBOX_PLAY_SEGMENT.search(parts.path or ""))


def _matches_xbox_fortnite(tab: dict, parts) -> bool:
    if not _is_xbox_gaming(parts):
        return False
    path = (parts.path or "").lower()
    if _XBOX_PRODUCT_SEGMENT.search(path) or _XBOX_FORTNITE_SEGMENT.search(path):
        return True
    title = str(tab.get("title", "") or "").strip()
    if _FORTNITE_SPINOFF.search(title):
        return False
    return bool(_FORTNITE_WORD.search(title))


def _clearly_other_xbox(tab: dict, parts) -> bool:
    title = str(tab.get("title", "") or "").strip()
    if _FORTNITE_SPINOFF.search(title):
        return True
    match = _XBOX_NAMED_TITLE.fullmatch(title)
    if match and not _FORTNITE_WORD.search(match.group(1)):
        return True
    path = parts.path or ""
    slug = _XBOX_GAME_SLUG_1.match(path) or _XBOX_GAME_SLUG_2.match(path)
    if slug and slug.group(1).lower() != "fortnite" and not _FORTNITE_WORD.search(title):
        return True
    return False


def cloud_fortnite_service(tab: dict) -> str | None:
    """Return the cloud service name if this tab is a Fortnite stream tab."""
    info = _tab_url_info(str(tab.get("url", "")))
    if not info:
        return None
    parts = info[0]
    if _xbox_url(parts):
        if _matches_xbox_fortnite(tab, parts):
            return "Xbox Cloud Gaming"
        return None
    if _geforce_url(parts):
        if _matches_geforce_fortnite(tab, parts):
            return "GeForce NOW"
        if _clearly_other_geforce(tab, parts):
            return None
    return None


# --- Validation ---

def exe_display_name(app_path: str) -> str:
    text = (app_path or "").strip().strip('"').strip("'")
    if not text:
        return ""
    return re.split(r"[\\/]", text)[-1].strip()


def exe_basename(app_path: str) -> str:
    return exe_display_name(app_path).lower()


def validate_exe_path(value: str) -> str:
    text = (value or "").strip().strip('"').strip("'")
    if not text:
        raise ValueError("Executable path is required for Desktop app detection.")
    expanded = os.path.expandvars(os.path.expanduser(text))
    basename = re.split(r"[\\/]", expanded)[-1].strip()
    if not basename or not basename.lower().endswith(".exe") or len(basename) <= 4:
        raise ValueError("Executable path must end with .exe (for example Minecraft.exe or C:\\Games\\Game.exe).")
    if any(ch in basename for ch in '<>:"|?*'):
        raise ValueError("Executable file name contains characters that are not allowed.")
    if "/" in expanded or "\\" in expanded:
        candidate = Path(expanded)
        if not candidate.is_file():
            raise ValueError(f"Executable file was not found: {expanded}")
    return expanded


def validate_website_url(value: str) -> str:
    text = (value or "").strip()
    parse_website_rule(text)
    return text


def validate_application_id(value: str, required: bool = True) -> str:
    text = (value or "").strip()
    if not text:
        if required:
            raise ValueError(
                "Application ID is required. Copy the 17-22 digit Application ID from the Discord Developer Portal."
            )
        return ""
    if not re.fullmatch(r"[0-9]{17,22}", text):
        raise ValueError("Application ID must contain only 17 to 22 digits. Copy it from Discord Developer Portal > General Information.")
    return text


def validate_artwork(value: str, field_name: str = "Artwork key") -> str:
    text = (value or "").strip()
    if not text:
        return ""
    if len(text) > 512:
        raise ValueError(f"{field_name} is too long (maximum 512 characters).")
    if text.lower().startswith(("http://", "https://")):
        try:
            _parse_http_url(text, field_name)
        except ValueError as exc:
            raise ValueError(f"{field_name} image URL is not valid: {exc}") from exc
        return text
    if not _ARTWORK_KEY.fullmatch(text):
        raise ValueError(
            f"{field_name} must be an uploaded asset key (letters, numbers, underscore, hyphen, dot) "
            "or an http(s) image URL."
        )
    return text


def _validate_text(value: str, field_name: str, limit: int = 128) -> str:
    text = (value or "").strip()
    if len(text) > limit:
        raise ValueError(f"{field_name} must be {limit} characters or fewer.")
    if any(ord(ch) < 32 for ch in text):
        raise ValueError(f"{field_name} must not contain line breaks or control characters.")
    return text


def _validate_buttons(buttons) -> list[dict]:
    if buttons is None:
        return []
    if not isinstance(buttons, list) or len(buttons) > 2:
        raise ValueError("Buttons must be a list with at most two entries.")
    cleaned = []
    for index, button in enumerate(buttons, 1):
        if not isinstance(button, dict):
            raise ValueError(f"Button {index} is not valid.")
        label = str(button.get("label", "")).strip()
        url = str(button.get("url", "")).strip()
        if not (1 <= len(label) <= 32):
            raise ValueError(f"Button {index} label must be 1 to 32 characters.")
        try:
            _parse_http_url(url, f"Button {index} URL")
        except ValueError as exc:
            raise ValueError(str(exc)) from exc
        if len(url) > 512:
            raise ValueError(f"Button {index} URL is too long.")
        cleaned.append({"label": label, "url": url})
    return cleaned


def validate_preset(preset: dict, detection_only: bool = False) -> dict:
    """Validate and normalize a preset. Raises ValidationError with readable text."""
    if not isinstance(preset, dict):
        raise ValidationError("Preset data is not valid.")
    errors: list[str] = []

    def collect(func, *args, **kwargs):
        try:
            return func(*args, **kwargs)
        except ValueError as exc:
            errors.append(str(exc))
            return None

    name = str(preset.get("name", "") or "").strip()
    if not name:
        errors.append("Display name is required.")
    elif len(name) > 64:
        errors.append("Display name must be 64 characters or fewer.")

    kind = str(preset.get("kind", "custom"))
    if kind not in BUILTIN_KINDS and kind != "custom":
        errors.append("Preset type is not supported.")

    enabled = bool(preset.get("enabled", True))
    details = collect(_validate_text, str(preset.get("details", "") or ""), "Details") or ""
    state = collect(_validate_text, str(preset.get("state", "") or ""), "State") or ""
    large_image = collect(validate_artwork, str(preset.get("large_image", "") or ""), "Artwork key") or ""
    small_image = collect(validate_artwork, str(preset.get("small_image", "") or ""), "Small artwork key") or ""
    buttons = collect(_validate_buttons, preset.get("buttons", [])) or []

    source_type = "builtin" if kind in BUILTIN_KINDS else str(preset.get("source_type", "desktop"))
    app_path = str(preset.get("app_path", "") or "").strip()
    website_url = str(preset.get("website_url", "") or "").strip()

    if detection_only:
        app_id = str(preset.get("application_id", "") or "").strip()
    else:
        app_id_required = enabled or kind in BUILTIN_KINDS
        app_id = collect(validate_application_id, str(preset.get("application_id", "") or ""), app_id_required) or ""

    if kind == "custom":
        if source_type not in SOURCE_TYPES:
            errors.append("Source type must be Desktop app, Website, or Either.")
        else:
            # Disabled presets are allowed to stay as incomplete drafts, but any
            # value that is present must still be valid. Enabled presets and
            # Test Detection always require the fields for the chosen source.
            strict = enabled or detection_only
            if source_type in ("desktop", "either") and (strict or app_path):
                checked = collect(validate_exe_path, app_path)
                if checked:
                    app_path = checked
            if source_type in ("website", "either") and (strict or website_url):
                checked = collect(validate_website_url, website_url)
                if checked:
                    website_url = checked
    else:
        source_type = "builtin"
        app_path = ""
        website_url = ""

    if errors:
        raise ValidationError(errors)

    integration = str(preset.get("integration", "") or "").strip().lower()
    if kind == "custom" or integration == "custom":
        integration = "custom"
    else:
        integration = "default"

    cleaned = {
        "id": str(preset.get("id") or "").strip(),
        "name": name,
        "kind": kind,
        "enabled": enabled,
        "source_type": source_type,
        "app_path": app_path,
        "website_url": website_url,
        "details": details,
        "state": state,
        "application_id": app_id,
        "large_image": large_image,
        "small_image": small_image,
        "buttons": buttons,
        "integration": integration,
    }
    return cleaned


def validate_preset_for_detection(preset: dict) -> dict:
    return validate_preset(preset, detection_only=True)


# --- Preset matching ---

def _match_cloud_fortnite(tabs, browser_fresh: bool) -> TriggerResult:
    if not browser_fresh:
        return TriggerResult(
            False,
            "",
            "Browser helper is not connected. Load the optional extension and paste the pairing key to detect cloud Fortnite tabs.",
        )
    if not tabs:
        return TriggerResult(False, "", "No open browser tabs were received from the browser helper.")
    for tab in tabs:
        service = cloud_fortnite_service(tab)
        if service:
            return TriggerResult(
                True,
                f"Cloud tab: {service} - {tab_display(tab)}",
                "",
                (f"Cloud tab: {service} - {tab_display(tab)}",),
            )
    return TriggerResult(
        False,
        "",
        "No open tab is a Fortnite stream on Xbox Cloud Gaming or GeForce NOW. Idle catalog pages do not match.",
    )


def _match_desktop(app_path: str, running_processes: set[str]) -> TriggerResult:
    basename = exe_basename(app_path)
    display = exe_display_name(app_path)
    if not basename:
        return TriggerResult(False, "", "Executable path is required for Desktop app detection.")
    if basename in running_processes:
        label = f"Desktop app: {display}"
        return TriggerResult(True, label, "", (label,))
    return TriggerResult(False, "", f"{display} is not running.")


def _match_website(website_url: str, tabs, browser_fresh: bool) -> TriggerResult:
    try:
        rule = parse_website_rule(website_url)
    except ValueError as exc:
        return TriggerResult(False, "", str(exc))
    if not browser_fresh:
        return TriggerResult(
            False,
            "",
            "Browser helper is not connected. Load the optional extension and paste the pairing key to detect website presets.",
        )
    if not tabs:
        return TriggerResult(False, "", "No open browser tabs were received from the browser helper.")
    for tab in tabs:
        if website_match(rule, str(tab.get("url", ""))):
            label = f"Website: {tab_display(tab)} (rule {rule.host}{rule.path if rule.path != '/' else ''})"
            return TriggerResult(True, label, "", (label,))
    return TriggerResult(
        False,
        "",
        f"No open tab matches {rule.original} ({rule.describe()}). Checked {len(tabs)} tab(s).",
    )


def match_preset(
    preset: dict,
    running_processes: set[str] | list[str],
    tabs: list[dict],
    browser_fresh: bool = True,
) -> TriggerResult:
    """Return the detection result for one preset at the current snapshot."""
    running = {str(name).casefold() for name in (running_processes or set())}
    tabs = list(tabs or [])
    kind = preset.get("kind", "custom")

    if kind in ("fortnite_minimal", "fortnite_lyre"):
        return _match_cloud_fortnite(tabs, browser_fresh)

    if kind == "roblox_lyre":
        if ROBLOX_PROCESS in running:
            lyre_running = LYRE_PROCESS in running
            label = "Desktop app: RobloxPlayerBeta.exe" + (" + Lyre.exe" if lyre_running else "")
            if lyre_running:
                return TriggerResult(True, label, "", (label,))
            return TriggerResult(
                False,
                "Desktop app: RobloxPlayerBeta.exe (Lyre.exe is not running)",
                "RobloxPlayerBeta.exe is running, but Lyre.exe is not running. No custom Roblox presence is shown without Lyre.",
                ("Desktop app: RobloxPlayerBeta.exe",),
            )
        return TriggerResult(False, "", "RobloxPlayerBeta.exe is not running.")

    source_type = preset.get("source_type", "desktop")
    if source_type == "desktop":
        return _match_desktop(str(preset.get("app_path", "") or ""), running)
    if source_type == "website":
        return _match_website(str(preset.get("website_url", "") or ""), tabs, browser_fresh)
    if source_type == "either":
        desktop = _match_desktop(str(preset.get("app_path", "") or ""), running)
        website = _match_website(str(preset.get("website_url", "") or ""), tabs, browser_fresh)
        labels = []
        sources = []
        if desktop.matched:
            labels.append(desktop.source_label)
            sources.append(desktop.source_label)
        if website.matched:
            labels.append(website.source_label)
            sources.append(website.source_label)
        if labels:
            label = "Either -> " + "; ".join(labels)
            return TriggerResult(True, label, "", tuple(sources))
        return TriggerResult(
            False,
            "",
            f"Neither source matched. {desktop.reason} {website.reason}".strip(),
        )
    return TriggerResult(False, "", "Source type is not supported.")


def activity_fields(preset: dict, start: int) -> dict:
    """Build the public Discord activity fields for a preset and session start."""
    fields: dict = {"start": int(start)}
    details = str(preset.get("details", "") or "").strip()
    state = str(preset.get("state", "") or "").strip()
    large_image = str(preset.get("large_image", "") or "").strip()
    small_image = str(preset.get("small_image", "") or "").strip()
    buttons = preset.get("buttons") or []
    if details:
        fields["details"] = details
    if state:
        fields["state"] = state
    if large_image:
        fields["large_image"] = large_image
    if small_image:
        fields["small_image"] = small_image
    if buttons:
        fields["buttons"] = [{"label": b["label"], "url": b["url"]} for b in buttons[:2]]
    return fields
