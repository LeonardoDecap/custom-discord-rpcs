"""Preset validation and detection rules for Custom Discord RPCs.

Rules are intentionally small and testable:
- Website rules compare parsed URL hosts and optional path prefixes.
- Desktop rules compare executable base names.
- Built-in and custom presets share the same editable rule fields.
"""
from __future__ import annotations

import os
import re
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlsplit

BUILTIN_KINDS = ("fortnite_minimal", "fortnite_lyre", "roblox_lyre")
SOURCE_TYPES = ("desktop", "website", "either")
SOURCE_LABELS = {"desktop": "Desktop app", "website": "Website", "either": "Either"}
KIND_LABELS = {
    "fortnite_minimal": "Built-in website",
    "fortnite_lyre": "Built-in website",
    "roblox_lyre": "Built-in app",
    "custom": "Custom",
}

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


def detection_values(preset: dict, list_key: str, scalar_key: str):
    scalar = str(preset.get(scalar_key, "") or "")
    values = preset.get(list_key, [scalar])
    if isinstance(values, list) and len(values) == 1 and isinstance(values[0], str) and scalar != values[0]:
        return [scalar]
    return values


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

    source_type = str(preset.get("source_type") or "desktop").strip().lower()
    app_path = str(preset.get("app_path", "") or "").strip()
    website_url = str(preset.get("website_url", "") or "").strip()
    app_paths = detection_values(preset, "app_paths", "app_path")
    website_urls = detection_values(preset, "website_urls", "website_url")
    if not isinstance(app_paths, list) or not app_paths or not all(isinstance(v, str) for v in app_paths):
        errors.append("Desktop app detections must be a nonempty list of executable names.")
        app_paths = [app_path]
    if not isinstance(website_urls, list) or not website_urls or not all(isinstance(v, str) for v in website_urls):
        errors.append("Website detections must be a nonempty list of URLs.")
        website_urls = [website_url]
    app_paths = [v.strip() for v in app_paths]
    website_urls = [v.strip() for v in website_urls]

    if detection_only:
        app_id = str(preset.get("application_id", "") or "").strip()
    else:
        app_id = collect(validate_application_id, str(preset.get("application_id", "") or ""), enabled) or ""

    if source_type not in SOURCE_TYPES:
        errors.append("Source type must be Desktop app, Website, or Either.")
    else:
        # Disabled presets are allowed to stay as incomplete drafts, but any
        # value that is present must still be valid. Enabled presets and
        # Test Detection always require the fields for the chosen source.
        strict = enabled or detection_only
        for i, value in enumerate(app_paths):
            if source_type in ("desktop", "either") and (strict or value):
                checked = collect(validate_exe_path, value)
                if checked:
                    app_paths[i] = checked
        for i, value in enumerate(website_urls):
            if source_type in ("website", "either") and (strict or value):
                checked = collect(validate_website_url, value)
                if checked:
                    website_urls[i] = checked
    app_path, website_url = app_paths[0], website_urls[0]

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
        "app_paths": app_paths,
        "website_urls": website_urls,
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
    source_type = str(preset.get("source_type") or "desktop").strip().lower()
    def first_match(values, matcher):
        results = [matcher(value) for value in values if value]
        if not results:
            return matcher("")
        return next((result for result in results if result.matched), results[0])
    apps = detection_values(preset, "app_paths", "app_path")
    sites = detection_values(preset, "website_urls", "website_url")
    desktop_matcher = lambda value: _match_desktop(str(value), running)
    website_matcher = lambda value: _match_website(str(value), tabs, browser_fresh)
    if source_type == "desktop":
        return first_match(apps, desktop_matcher)
    if source_type == "website":
        return first_match(sites, website_matcher)
    if source_type == "either":
        desktop = first_match(apps, desktop_matcher)
        website = first_match(sites, website_matcher)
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
