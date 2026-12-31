"""Filesystem paths and app constants for Discord RPCs."""
from __future__ import annotations

import os
import sys
from pathlib import Path

APP_NAME = "Discord RPCs"
LEGACY_DATA_DIR_NAME = "Custom Discord RPCs"
VERSION = "1.3.1"
DEFAULT_PORT = 18766
BRIDGE_TIMEOUT_SECONDS = 75.0
EXTENSION_TIMEOUT_SECONDS = 180.0


def is_frozen() -> bool:
    """True when running from a PyInstaller build (bundled interpreter)."""
    return bool(getattr(sys, "frozen", False))


def app_root() -> Path:
    """Return the app folder: source tree in dev, the exe folder when frozen."""
    if is_frozen():
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent.parent


def bundle_root() -> Path:
    """Folder that holds assets/, defaults/, and extension/ at runtime."""
    if is_frozen():
        return Path(getattr(sys, "_MEIPASS", Path(sys.executable).resolve().parent))
    return Path(__file__).resolve().parent


def files_dir() -> Path:
    """Return the runtime resource folder (files/ in dev, the bundle when frozen)."""
    return bundle_root()


def default_data_dir() -> Path:
    base = os.environ.get("LOCALAPPDATA") or str(Path.home() / "AppData" / "Local")
    return Path(base) / LEGACY_DATA_DIR_NAME


def resolve_data_dir(override: str | os.PathLike[str] | None = None) -> Path:
    if override:
        return Path(os.path.abspath(os.fspath(override)))
    env = os.environ.get("CUSTOM_RPC_DATA_DIR")
    if env:
        return Path(os.path.abspath(env))
    return Path(os.path.abspath(default_data_dir()))


def default_port(override: int | None = None) -> int:
    if override is not None:
        return int(override)
    env = os.environ.get("CUSTOM_RPC_PORT")
    if env:
        try:
            return int(env)
        except ValueError as exc:
            raise ValueError("CUSTOM_RPC_PORT must be a number between 0 and 65535.") from exc
    return DEFAULT_PORT
