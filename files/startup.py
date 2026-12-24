"""Windows startup registration and single-instance helpers."""
from __future__ import annotations

import ctypes
import hashlib
import os
import sys
from pathlib import Path

import applog

log = applog.get_logger("startup")
RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
RUN_VALUE_NAME = "Custom Discord RPCs"
LAUNCHER_NAME = "Run.vbs"


class StartupError(RuntimeError):
    """Readable error for a failed sign-in entry read, write, or delete."""


def launcher_path() -> Path:
    """Executable that sign-in should start: the exe when frozen, else Run.vbs."""
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve()
    return Path(__file__).resolve().parent.parent / LAUNCHER_NAME


def expected_startup_command() -> str:
    if getattr(sys, "frozen", False):
        return f'"{Path(sys.executable).resolve()}" --startup'
    return f'wscript.exe "{launcher_path()}" --startup'


def startup_command() -> str:
    import winreg

    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as key:
            value, _kind = winreg.QueryValueEx(key, RUN_VALUE_NAME)
            return str(value)
    except FileNotFoundError:
        return ""
    except OSError as exc:
        raise StartupError(f"Could not read the Windows sign-in setting ({exc})") from exc


def startup_is_enabled() -> bool:
    return bool(startup_command())


def set_startup(enabled: bool) -> None:
    """Write or delete the per-user sign-in entry. Raises StartupError on failure."""
    import winreg

    try:
        with winreg.CreateKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as key:
            if enabled:
                winreg.SetValueEx(key, RUN_VALUE_NAME, 0, winreg.REG_SZ, expected_startup_command())
            else:
                try:
                    winreg.DeleteValue(key, RUN_VALUE_NAME)
                except FileNotFoundError:
                    pass
    except OSError as exc:
        log.warning("Could not update the sign-in entry (%s)", type(exc).__name__)
        raise StartupError(f"Could not change the Windows sign-in setting ({exc})") from exc
    log.info("Launch on Windows sign-in %s", "enabled" if enabled else "disabled")


def acquire_single_instance(data_dir: Path):
    """Return a mutex handle, or None if this data folder already has an instance."""
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.CreateMutexW.argtypes = [ctypes.c_void_p, ctypes.c_bool, ctypes.c_wchar_p]
    kernel.CreateMutexW.restype = ctypes.c_void_p
    kernel.CloseHandle.argtypes = [ctypes.c_void_p]
    digest = hashlib.sha256(os.path.abspath(str(data_dir)).encode("utf-8")).hexdigest()[:16]
    name = f"Local\\CustomDiscordRPCs-{digest}"
    handle = kernel.CreateMutexW(None, False, name)
    if not handle:
        raise ctypes.WinError(ctypes.get_last_error())
    if ctypes.get_last_error() == 183:
        kernel.CloseHandle(handle)
        return None
    return kernel, handle


def release_single_instance(token) -> None:
    if not token:
        return
    kernel, handle = token
    try:
        kernel.CloseHandle(handle)
    except Exception:
        pass
