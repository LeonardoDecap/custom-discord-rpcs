"""Local preset storage, pairing secret, settings, migrations, and recovery."""
from __future__ import annotations

import json
import os
import secrets
import shutil
import tempfile
import time
from pathlib import Path

import applog
from detection import ValidationError, validate_preset
from paths import files_dir

log = applog.get_logger("storage")


class StorageError(RuntimeError):
    """Readable local configuration error."""


PRESETS_FILE = "presets.json"
PAIRING_FILE = "pairing.key"
SETTINGS_FILE = "settings.json"

PRESETS_SCHEMA_VERSION = 4
SETTINGS_SCHEMA_VERSION = 2


def default_presets_path() -> Path:
    return files_dir() / "defaults" / "presets.json"


def _atomic_write_json(path: Path, data) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, temp_name = tempfile.mkstemp(prefix=path.name + ".", suffix=".tmp", dir=str(path.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as handle:
            json.dump(data, handle, ensure_ascii=False, indent=2)
            handle.write("\n")
        os.replace(temp_name, path)
    except Exception:
        try:
            os.unlink(temp_name)
        except OSError:
            pass
        raise


def _read_default_presets() -> list[dict]:
    path = default_presets_path()
    try:
        data = json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError) as exc:
        raise StorageError(f"Could not read the default presets at {path}: {exc}") from exc
    presets = data.get("presets") if isinstance(data, dict) else None
    if not isinstance(presets, list) or not presets:
        raise StorageError("The default presets file is empty or not valid.")
    return presets


def _validate_loaded_presets(presets) -> list[dict]:
    if not isinstance(presets, list):
        raise StorageError("presets.json must contain a list of presets.")
    cleaned = []
    for index, preset in enumerate(presets, 1):
        try:
            cleaned.append(validate_preset(preset))
        except ValidationError as exc:
            name = preset.get("name", f"Preset {index}") if isinstance(preset, dict) else f"Preset {index}"
            raise StorageError(
                f"Preset '{name}' in presets.json is not valid:\n" + "\n".join(exc.errors)
            ) from exc
    return cleaned


def _backup_for_migration(path: Path, from_version) -> None:
    """Keep a best-effort copy of a pre-migration file."""
    try:
        backup = path.with_name(f"{path.name}.v{from_version}.bak")
        if not backup.exists():
            shutil.copyfile(path, backup)
            log.info("Backed up %s before schema migration (%s)", path.name, backup.name)
    except OSError as exc:
        log.warning("Could not back up %s before migration: %s", path.name, type(exc).__name__)


def _default_rule_maps() -> tuple[dict[str, dict], dict[str, dict]]:
    """Bundled detection rules keyed by preset id and by built-in kind."""
    by_id: dict[str, dict] = {}
    by_kind: dict[str, dict] = {}
    for item in _read_default_presets():
        if not isinstance(item, dict):
            continue
        source_type = str(item.get("source_type") or "").strip().lower()
        if source_type not in ("desktop", "website", "either"):
            continue
        rule = {
            "source_type": source_type,
            "app_path": str(item.get("app_path") or "").strip(),
            "website_url": str(item.get("website_url") or "").strip(),
        }
        if item.get("id"):
            by_id[str(item["id"])] = rule
        kind = str(item.get("kind") or "custom")
        if kind != "custom":
            by_kind.setdefault(kind, rule)
    return by_id, by_kind


def _upgrade_preset_rules(presets_raw: list) -> list:
    """Fill editable detection rules for schema 2 built-ins that used source_type=builtin."""
    by_id, by_kind = _default_rule_maps()
    upgraded = []
    for raw in presets_raw:
        if not isinstance(raw, dict):
            upgraded.append(raw)
            continue
        preset = dict(raw)
        source_type = str(preset.get("source_type") or "").strip().lower()
        kind = str(preset.get("kind") or "custom")
        if source_type not in ("desktop", "website", "either"):
            rule = by_id.get(str(preset.get("id") or "")) or by_kind.get(kind)
            if rule is not None:
                preset["source_type"] = rule["source_type"]
                if not str(preset.get("app_path") or "").strip():
                    preset["app_path"] = rule["app_path"]
                if not str(preset.get("website_url") or "").strip():
                    preset["website_url"] = rule["website_url"]
                preset.pop("app_paths", None)
                preset.pop("website_urls", None)
                if kind != "custom" and not str(preset.get("integration") or "").strip():
                    preset["integration"] = "default"
        upgraded.append(preset)
    return upgraded


def load_presets(data_dir: Path) -> list[dict]:
    data_dir = Path(data_dir)
    path = data_dir / PRESETS_FILE
    if not path.exists():
        presets = _validate_loaded_presets(_read_default_presets())
        _atomic_write_json(path, {"version": PRESETS_SCHEMA_VERSION, "presets": presets})
        log.info("Seeded presets.json with %d default presets", len(presets))
        return presets
    try:
        data = json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError) as exc:
        raise StorageError(f"Could not read {path}: {exc}") from exc
    presets, version = migrate_presets_payload(data)
    if version != PRESETS_SCHEMA_VERSION:
        _backup_for_migration(path, version if version is not None else 1)
        _atomic_write_json(path, {"version": PRESETS_SCHEMA_VERSION, "presets": presets})
        log.info(
            "Migrated presets.json from schema %s to %d (%d presets kept)",
            version if version is not None else "unversioned",
            PRESETS_SCHEMA_VERSION,
            len(presets),
        )
    else:
        log.info("Loaded presets.json (%d presets, schema %s)", len(presets), version)
    return presets


def load_default_presets() -> list[dict]:
    """Return validated copies of the bundled default presets without touching user data."""
    return _validate_loaded_presets(_read_default_presets())


def save_presets(data_dir: Path, presets: list[dict]) -> list[dict]:
    if not isinstance(presets, list):
        raise ValidationError("presets.json must contain a list of presets.")
    cleaned = []
    for index, preset in enumerate(presets, 1):
        try:
            cleaned.append(validate_preset(preset))
        except ValidationError as exc:
            name = preset.get("name", f"Preset {index}") if isinstance(preset, dict) else f"Preset {index}"
            raise ValidationError(f"Preset '{name}':\n" + "\n".join(exc.errors)) from exc
    _atomic_write_json(Path(data_dir) / PRESETS_FILE, {"version": PRESETS_SCHEMA_VERSION, "presets": cleaned})
    log.info("Saved presets.json (%d presets, schema %d)", len(cleaned), PRESETS_SCHEMA_VERSION)
    return cleaned


def _pairing_key_problem(path: Path, key: str) -> str:
    if len(key) < 32 or any(ch not in "0123456789abcdefABCDEF" for ch in key):
        return (
            f"The local pairing key file {path} is damaged. Delete it to create a new key, "
            "then paste the new key into the browser helper."
        )
    return ""


def load_or_create_pairing_key(data_dir: Path) -> str:
    data_dir = Path(data_dir)
    data_dir.mkdir(parents=True, exist_ok=True)
    path = data_dir / PAIRING_FILE
    if path.exists():
        try:
            key = path.read_text(encoding="utf-8-sig").strip()
        except (OSError, ValueError) as exc:
            raise StorageError(
                f"The local pairing key file {path} is damaged and could not be read. "
                "Delete it to create a new key, then paste the new key into the browser helper."
            ) from exc
        problem = _pairing_key_problem(path, key)
        if problem:
            log.warning("Pairing key file is damaged (length=%d)", len(key))
            raise StorageError(problem)
        log.debug("Loaded local pairing key")
        return key
    key = secrets.token_hex(32)
    try:
        fd = os.open(str(path), os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    except FileExistsError:
        return load_or_create_pairing_key(data_dir)
    with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as handle:
        handle.write(key + "\n")
    log.info("Created a new local pairing key")
    return key


DEFAULT_SETTINGS = {
    "schema_version": SETTINGS_SCHEMA_VERSION,
    "start_with_windows": False,
    "start_minimized": True,
    "close_to_tray": True,
    "notify_on_activate": False,
    "auto_reconnect": True,
    "launch_discord": False,
    "check_for_updates": True,
    "last_update_check": 0,
    "theme": "dark",
}
BOOL_SETTINGS = (
    "start_with_windows",
    "start_minimized",
    "close_to_tray",
    "notify_on_activate",
    "auto_reconnect",
    "launch_discord",
    "check_for_updates",
)
THEMES = ("dark", "light", "system")


def _clean_timestamp(value) -> int:
    """Return a non-negative whole-seconds timestamp, or 0 when unusable."""
    try:
        stamp = float(value)
    except (TypeError, ValueError):
        return 0
    if stamp != stamp or stamp in (float("inf"), float("-inf")) or stamp < 0:
        return 0
    return int(stamp)


def normalize_settings(settings: dict) -> dict:
    settings = settings if isinstance(settings, dict) else {}
    cleaned = {"schema_version": SETTINGS_SCHEMA_VERSION}
    for key in BOOL_SETTINGS:
        cleaned[key] = bool(settings.get(key, DEFAULT_SETTINGS[key]))
    cleaned["last_update_check"] = _clean_timestamp(settings.get("last_update_check", 0))
    theme = str(settings.get("theme", DEFAULT_SETTINGS["theme"]) or "dark").strip().lower()
    cleaned["theme"] = theme if theme in THEMES else "dark"
    return cleaned


def migrate_settings(settings) -> dict:
    """Migrate any older settings payload (flat 0.1.0 format or v1) to current."""
    return normalize_settings(settings)


def migrate_presets_payload(data) -> tuple[list[dict], int | None]:
    """Return validated presets and the source schema version from a presets file."""
    if not isinstance(data, dict):
        raise StorageError("presets.json must contain a list of presets.")
    version = data.get("version")
    raw = data.get("presets")
    if (not isinstance(version, int) or version < PRESETS_SCHEMA_VERSION) and isinstance(raw, list):
        raw = _upgrade_preset_rules(raw)
    presets = _validate_loaded_presets(raw)
    return presets, version if isinstance(version, int) else None


def load_settings(data_dir: Path) -> dict:
    path = Path(data_dir) / SETTINGS_FILE
    if not path.exists():
        log.info("No settings.json yet; using defaults")
        return dict(DEFAULT_SETTINGS)
    try:
        raw = json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError) as exc:
        raise StorageError(f"Could not read {path}: {exc}") from exc
    if not isinstance(raw, dict):
        raise StorageError(f"{path} is not a valid settings file.")
    source_version = raw.get("schema_version")
    cleaned = migrate_settings(raw)
    if source_version != SETTINGS_SCHEMA_VERSION:
        _backup_for_migration(path, source_version if source_version is not None else "0.1")
        _atomic_write_json(path, cleaned)
        log.info(
            "Migrated settings.json from schema %s to %d",
            source_version if source_version is not None else "0.1.0",
            SETTINGS_SCHEMA_VERSION,
        )
    else:
        log.info("Loaded settings.json (theme=%s)", cleaned["theme"])
    return cleaned


def save_settings(data_dir: Path, settings: dict) -> dict:
    cleaned = normalize_settings(settings)
    _atomic_write_json(Path(data_dir) / SETTINGS_FILE, cleaned)
    log.info("Saved settings.json (schema %d, theme=%s)", SETTINGS_SCHEMA_VERSION, cleaned["theme"])
    return cleaned


# ------------------------------------------------------------------ corrupt config recovery

def _timestamp() -> str:
    return time.strftime("%Y%m%d-%H%M%S")


def _backup_corrupt_file(path: Path) -> Path | None:
    """Rename a damaged config file to <name>.corrupt-<timestamp>."""
    stamp = _timestamp()
    candidate = path.with_name(f"{path.name}.corrupt-{stamp}")
    counter = 1
    while candidate.exists():
        candidate = path.with_name(f"{path.name}.corrupt-{stamp}-{counter}")
        counter += 1
    try:
        path.replace(candidate)
    except OSError as exc:
        log.error("Could not back up damaged %s: %s", path.name, type(exc).__name__)
        return None
    log.warning("Backed up damaged %s as %s", path.name, candidate.name)
    return candidate


def _recovery_event(file_name: str, kind: str, backup: Path | None, message: str) -> dict:
    return {
        "file": file_name,
        "kind": kind,
        "backup": backup.name if backup is not None else "",
        "message": message,
    }


def load_or_recover_presets(data_dir: Path) -> tuple[list[dict], dict | None]:
    """Load presets; on corruption back up the file, reset to defaults, and continue."""
    data_dir = Path(data_dir)
    try:
        return load_presets(data_dir), None
    except StorageError as exc:
        path = data_dir / PRESETS_FILE
        if not path.exists():
            raise
        log.warning("presets.json is damaged and will be reset: %s", str(exc).split("\n")[0])
        backup = _backup_corrupt_file(path)
        if backup is None:
            try:
                path.unlink()
            except OSError:
                pass
        defaults = _validate_loaded_presets(_read_default_presets())
        cleaned = save_presets(data_dir, defaults)
        event = _recovery_event(
            PRESETS_FILE, "presets", backup,
            "Your presets file was damaged and has been reset to the built-in presets.",
        )
        return cleaned, event


def load_or_recover_pairing_key(data_dir: Path) -> tuple[str, dict | None]:
    """Load or create the pairing key; a damaged key is backed up and regenerated."""
    data_dir = Path(data_dir)
    try:
        return load_or_create_pairing_key(data_dir), None
    except StorageError as exc:
        path = data_dir / PAIRING_FILE
        if not path.exists():
            raise
        log.warning("Pairing key is damaged and will be regenerated")
        backup = _backup_corrupt_file(path)
        if backup is None:
            try:
                path.unlink()
            except OSError:
                pass
        key = load_or_create_pairing_key(data_dir)
        event = _recovery_event(
            PAIRING_FILE, "pairing", backup,
            "Your pairing key was damaged and has been reset. Copy the new key into the browser helper again.",
        )
        return key, event


def load_or_recover_settings(data_dir: Path) -> tuple[dict, dict | None]:
    """Load settings; a damaged settings file is backed up and reset to defaults."""
    data_dir = Path(data_dir)
    try:
        return load_settings(data_dir), None
    except StorageError as exc:
        path = data_dir / SETTINGS_FILE
        if not path.exists():
            raise
        log.warning("settings.json is damaged and will be reset: %s", str(exc).split("\n")[0])
        backup = _backup_corrupt_file(path)
        if backup is None:
            try:
                path.unlink()
            except OSError:
                pass
        cleaned = save_settings(data_dir, dict(DEFAULT_SETTINGS))
        event = _recovery_event(
            SETTINGS_FILE, "settings", backup,
            "Your settings file was damaged and has been reset to the defaults.",
        )
        return cleaned, event


def check_config(data_dir: Path) -> list[str]:
    """Validate existing config files without creating, modifying, or logging their contents."""
    data_dir = Path(data_dir)
    problems: list[str] = []
    key_path = data_dir / PAIRING_FILE
    if key_path.exists():
        try:
            key = key_path.read_text(encoding="utf-8-sig").strip()
            if _pairing_key_problem(key_path, key):
                problems.append("pairing.key is damaged")
        except (OSError, ValueError):
            problems.append("pairing.key cannot be read")
    presets_path = data_dir / PRESETS_FILE
    if presets_path.exists():
        try:
            data = json.loads(presets_path.read_text(encoding="utf-8-sig"))
            migrate_presets_payload(data)
        except StorageError as exc:
            problems.append("presets.json is damaged: " + str(exc).split("\n")[0])
        except (OSError, ValueError) as exc:
            problems.append(f"presets.json cannot be read: {type(exc).__name__}")
    settings_path = data_dir / SETTINGS_FILE
    if settings_path.exists():
        try:
            raw = json.loads(settings_path.read_text(encoding="utf-8-sig"))
            if not isinstance(raw, dict):
                problems.append("settings.json is not a valid settings object")
        except (OSError, ValueError) as exc:
            problems.append(f"settings.json cannot be read: {type(exc).__name__}")
    return problems
