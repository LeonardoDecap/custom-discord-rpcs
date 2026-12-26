"""Build a clean local test ZIP from an explicit file list.

Output: dist/Custom-Discord-RPCs-v1.1.0-test.zip (never uploaded or published).
Run: .venv\\Scripts\\python.exe files\\scripts\\build_test_zip.py
"""
from __future__ import annotations

import hashlib
import re
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
DIST = ROOT / "dist"
ZIP_PATH = DIST / "Custom-Discord-RPCs-v1.1.0-test.zip"
PREFIX = "Custom-Discord-RPCs"

INCLUDE = [
    "Setup.bat",
    "Run.vbs",
    "README.md",
    "CHANGELOG.md",
    "BUGS_FIXED.md",
    "LICENSE",
    "THIRD_PARTY_NOTICES.md",
    "scripts/VERIFY_LIVE.md",
    "docs/CLEAN_VM_CHECKLIST.md",
    "files/__init__.py",
    "files/app.py",
    "files/applog.py",
    "files/aurora.py",
    "files/bridge.py",
    "files/detection.py",
    "files/diag.py",
    "files/engine.py",
    "files/paths.py",
    "files/presence.py",
    "files/processes.py",
    "files/runtime.py",
    "files/storage.py",
    "files/startup.py",
    "files/status_agg.py",
    "files/status_icon.py",
    "files/ui_dialogs.py",
    "files/ui_kit.py",
    "files/ui_pages.py",
    "files/updater.py",
    "files/windowing.py",
    "files/requirements.txt",
    "files/defaults/presets.json",
    "files/dependencies/pypresence-4.6.2-py3-none-any.whl",
    "files/dependencies/pillow-13.0.0-cp313-cp313-win_amd64.whl",
    "files/extension/manifest.json",
    "files/extension/popup.html",
    "files/extension/popup.js",
    "files/extension/worker.js",
    "files/extension/icon16.png",
    "files/extension/icon32.png",
    "files/extension/icon48.png",
    "files/extension/icon128.png",
    "files/extension/icon256.png",
    "files/scripts/setup.py",
    "files/scripts/make_placeholder_art.py",
    "files/scripts/make_preset_art.py",
    "files/assets/NOTICE.txt",
    "files/assets/app.manifest",
    "files/assets/icon.png",
    "files/assets/icon.ico",
    "files/assets/icon16.png",
    "files/assets/icon32.png",
    "files/assets/icon48.png",
    "files/assets/icon128.png",
    "files/assets/icon256.png",
    "files/assets/placeholder_cover.png",
    "files/assets/artwork/fortnite_cover.png",
    "files/assets/artwork/fortnite.png",
    "files/assets/artwork/fortnite.ico",
    "files/assets/artwork/lyre_icon.png",
    "files/assets/artwork/lyre.ico",
    "files/assets/artwork/roblox_cover.png",
    "files/assets/artwork/ui/tiles.json",
    "files/assets/artwork/ui/big_fortnite.png",
    "files/assets/artwork/ui/big_fortnite_lyre.png",
    "files/assets/artwork/ui/big_lyre.png",
    "files/assets/artwork/ui/big_roblox.png",
    "files/assets/artwork/ui/big_roblox_lyre.png",
    "files/assets/artwork/ui/card_fortnite.png",
    "files/assets/artwork/ui/card_fortnite_lyre.png",
    "files/assets/artwork/ui/card_lyre.png",
    "files/assets/artwork/ui/card_roblox.png",
    "files/assets/artwork/ui/card_roblox_lyre.png",
    "files/assets/artwork/ui/mini_fortnite.png",
    "files/assets/artwork/ui/mini_fortnite_lyre.png",
    "files/assets/artwork/ui/mini_lyre.png",
    "files/assets/artwork/ui/mini_roblox.png",
    "files/assets/artwork/ui/mini_roblox_lyre.png",
    "files/assets/artwork/ui/overview_fortnite.png",
    "files/assets/artwork/ui/overview_fortnite_lyre.png",
    "files/assets/artwork/ui/overview_lyre.png",
    "files/assets/artwork/ui/overview_roblox.png",
    "files/assets/artwork/ui/overview_roblox_lyre.png",
    "files/assets/artwork/ui/tiny_fortnite.png",
    "files/assets/artwork/ui/tiny_fortnite_lyre.png",
    "files/assets/artwork/ui/tiny_lyre.png",
    "files/assets/artwork/ui/tiny_roblox.png",
    "files/assets/artwork/ui/tiny_roblox_lyre.png",
]

FORBIDDEN_PARTS = ("/.venv", "__pycache__", "/logs", "/tests", "/dist", ".git", "/recovery")
FORBIDDEN_TEXT = [
    re.compile(r"discord\.gg/", re.I),
    re.compile(r"D:[\\/]RPC", re.I),
    re.compile(r"X-GamePresence-Key", re.I),
    re.compile(r"18765"),
    re.compile(r"[A-Za-z]:\\Users\\", re.I),
]


def main() -> int:
    missing = [rel for rel in INCLUDE if not (ROOT / rel).is_file()]
    if missing:
        print("ERROR: missing files:")
        for rel in missing:
            print("  ", rel)
        return 1
    DIST.mkdir(exist_ok=True)
    with zipfile.ZipFile(ZIP_PATH, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=9) as archive:
        for rel in INCLUDE:
            path = ROOT / rel
            archive.write(path, f"{PREFIX}/{rel}")
    # Verify the archive contents, exclusions, and text patterns.
    with zipfile.ZipFile(ZIP_PATH, "r") as archive:
        names = archive.namelist()
        for name in names:
            normalized = "/" + name.replace("\\", "/")
            if any(part in normalized for part in FORBIDDEN_PARTS):
                raise SystemExit(f"ERROR: forbidden path in ZIP: {name}")
            if name.endswith((".pyc", ".pyo", ".log")) or name.endswith("pairing.key"):
                raise SystemExit(f"ERROR: forbidden file type in ZIP: {name}")
            if name.lower().endswith((".txt", ".md", ".py", ".json", ".js", ".html", ".bat", ".vbs")):
                text = archive.read(name).decode("utf-8", errors="replace")
                for pattern in FORBIDDEN_TEXT:
                    if pattern.search(text):
                        raise SystemExit(f"ERROR: forbidden text {pattern.pattern!r} in {name}")
                if "discord" in name.lower() and "private" in text.lower():
                    pass
        print(f"ZIP OK: {ZIP_PATH} ({ZIP_PATH.stat().st_size} bytes, {len(names)} files)")
        print(f"SHA256: {hashlib.sha256(ZIP_PATH.read_bytes()).hexdigest()}")
        for name in sorted(names):
            info = archive.getinfo(name)
            print(f"  {info.file_size:>9}  {name}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
