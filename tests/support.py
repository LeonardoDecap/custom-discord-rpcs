"""Shared helpers for the Custom Discord RPCs test suite."""
from __future__ import annotations

import copy
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FILES = ROOT / "files"
if str(FILES) not in sys.path:
    sys.path.insert(0, str(FILES))

import storage  # noqa: E402


def default_presets() -> list[dict]:
    data = json.loads((FILES / "defaults" / "presets.json").read_text(encoding="utf-8"))
    return copy.deepcopy(data["presets"])


def custom_preset(**overrides) -> dict:
    preset = {
        "id": "custom-test",
        "name": "Minecraft Test",
        "kind": "custom",
        "enabled": True,
        "source_type": "either",
        "app_path": "Minecraft.exe",
        "website_url": "https://minecraft.net/",
        "details": "Testing Minecraft",
        "state": "via Custom Discord RPCs",
        "application_id": "123456789012345678",
        "large_image": "minecraft_cover",
        "small_image": "",
        "buttons": [],
    }
    preset.update(overrides)
    return preset


def tab(url: str, title: str = "", tab_id: int = 1) -> dict:
    return {"id": tab_id, "url": url, "title": title}
