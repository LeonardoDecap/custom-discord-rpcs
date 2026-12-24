"""Create the local .venv and install the bundled pypresence and Pillow wheels offline."""
from __future__ import annotations

import shutil
import struct
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
VENV = ROOT / ".venv"
VENV_PYTHON = VENV / "Scripts" / "python.exe"
REQUIREMENTS = ROOT / "files" / "requirements.txt"
WHEEL_DIR = ROOT / "files" / "dependencies"


def run(args: list[str], *, check: bool = True) -> subprocess.CompletedProcess:
    print(">", " ".join(str(a) for a in args), flush=True)
    return subprocess.run([str(a) for a in args], cwd=str(ROOT), check=check)


def main() -> int:
    if sys.version_info[:2] != (3, 13) or struct.calcsize("P") != 8:
        print("ERROR: 64-bit Python 3.13 is required (the bundled wheels target CPython 3.13 on Windows x64).")
        return 1
    if not REQUIREMENTS.is_file() or not WHEEL_DIR.is_dir():
        print("ERROR: files/requirements.txt or files/dependencies is missing.")
        return 1
    healthy = False
    if VENV_PYTHON.is_file():
        try:
            probe = subprocess.run(
                [str(VENV_PYTHON), "-c", "import sys, struct; assert sys.version_info[:2] == (3, 13) and struct.calcsize('P') == 8"],
                cwd=str(ROOT),
                capture_output=True,
                text=True,
                timeout=15,
                check=False,
            )
            healthy = probe.returncode == 0
        except (OSError, subprocess.TimeoutExpired):
            healthy = False
    if not healthy:
        if VENV.exists():
            print("Existing .venv cannot run 64-bit Python 3.13. Rebuilding .venv ...", flush=True)
            try:
                shutil.rmtree(VENV)
            except OSError as exc:
                print(
                    "ERROR: Could not remove the old .venv folder "
                    f"({exc}). Close any program using it, remove .venv, and run Setup.bat again."
                )
                return 1
        print("Creating local virtual environment in .venv ...", flush=True)
        created = run([sys.executable, "-m", "venv", str(VENV)], check=False)
        if created.returncode != 0 or not VENV_PYTHON.is_file():
            print("ERROR: Python venv creation did not produce .venv\\Scripts\\python.exe.")
            return 1
    print("Installing bundled pypresence and Pillow wheels offline ...", flush=True)
    install = run(
        [
            VENV_PYTHON,
            "-m",
            "pip",
            "--isolated",
            "install",
            "--no-index",
            "--find-links",
            str(WHEEL_DIR),
            "-r",
            str(REQUIREMENTS),
        ],
        check=False,
    )
    if install.returncode != 0:
        print("ERROR: Offline dependency install failed. Close any running Custom Discord RPCs window and retry.")
        return install.returncode
    verify = run(
        [
            VENV_PYTHON,
            "-c",
            "import tkinter, pypresence, PIL; print('Dependencies OK: tkinter, pypresence, Pillow', pypresence.__name__, PIL.__version__)",
        ],
        check=False,
    )
    if verify.returncode != 0:
        print("ERROR: Dependency check failed. Make sure this Python includes tkinter and the bundled wheels installed.")
        return verify.returncode
    print("Setup finished. No global packages were changed. No network download was used.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
