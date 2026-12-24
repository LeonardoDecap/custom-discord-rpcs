# language: Python 3, file: make_preset_art.py, target: Pillow 10+ (developer tool, not needed at runtime)
"""Build the in-app artwork tiles from the originals in files/assets/artwork/.

Run from the project root with Pillow available:
    .venv\\Scripts\\python.exe files/scripts/make_preset_art.py

Writes files/assets/artwork/ui/<kind>_<variant>.png for:
    tiny      16 x 16   member-list row art
    mini      34 x 34   Overview "Presets at a glance" rows
    card      38 x 38   Presets library cards
    big       82 x 82   Live preview popout art
    overview 100 x 100  large Current Activity tile

Variants: fortnite, fortnite_lyre, roblox, roblox_lyre, lyre.
The raw originals are never modified; they stay next to ui/ in assets/artwork/.
"""
from __future__ import annotations

import sys
from pathlib import Path

from PIL import Image, ImageChops, ImageDraw

HERE = Path(__file__).resolve().parent
ASSETS = HERE.parent / "assets" / "artwork"
OUT = ASSETS / "ui"

# kind -> (pixel size, corner radius, ring alpha)
KINDS = {
    "tiny": (16, 4, 20),
    "mini": (34, 10, 26),
    "card": (38, 12, 30),
    "big": (82, 13, 34),
    "overview": (100, 16, 36),
}
VARIANTS = ["fortnite", "fortnite_lyre", "roblox", "roblox_lyre", "lyre"]


def _rounded_mask(size: int, radius: float, ss: int = 4) -> Image.Image:
    s = size * ss
    mask = Image.new("L", (s, s), 0)
    draw = ImageDraw.Draw(mask)
    inset = 0.5 * ss
    draw.rounded_rectangle(
        (inset, inset, s - inset - 1, s - inset - 1),
        radius=max(0.5, radius - 0.5) * ss,
        fill=255,
    )
    return mask.resize((size, size), Image.LANCZOS)


def _outline_ring(size: int, radius: float, color: tuple[int, int, int, int], width: float = 1.0) -> Image.Image:
    ss = 4
    s = size * ss
    layer = Image.new("RGBA", (s, s), (0, 0, 0, 0))
    draw = ImageDraw.Draw(layer)
    draw.rounded_rectangle(
        (0, 0, s - 1, s - 1),
        radius=radius * ss,
        outline=color,
        width=max(1, round(width * ss)),
    )
    return layer.resize((size, size), Image.LANCZOS)


def _gradient(size: int, start: tuple[int, int, int], end: tuple[int, int, int]) -> Image.Image:
    tile = Image.new("RGBA", (size, size))
    px = tile.load()
    span = max(1, 2 * (size - 1))
    for y in range(size):
        for x in range(size):
            t = (x + y) / span
            px[x, y] = tuple(round(start[i] + (end[i] - start[i]) * t) for i in range(3)) + (255,)
    return tile


def _alpha_bbox(image: Image.Image) -> tuple[int, int, int, int]:
    alpha = image.getchannel("A").point(lambda v: 255 if v > 8 else 0)
    return alpha.getbbox() or (0, 0, image.width, image.height)


def _contain(image: Image.Image, box: float) -> Image.Image:
    box = max(1, int(round(box)))
    scale = min(box / image.width, box / image.height)
    w = max(1, round(image.width * scale))
    h = max(1, round(image.height * scale))
    return image.resize((w, h), Image.LANCZOS)


def _crop_alpha(image: Image.Image) -> Image.Image:
    return image.crop(_alpha_bbox(image))


def _finish(tile: Image.Image, radius: float, highlight: tuple[int, int, int, int]) -> Image.Image:
    size = tile.width
    tile = tile.convert("RGBA")
    mask = _rounded_mask(size, radius)
    alpha = ImageChops.multiply(tile.getchannel("A"), mask)
    tile.putalpha(alpha)
    if highlight[3] > 0:
        ring = _outline_ring(size, radius, highlight)
        ring.putalpha(ImageChops.multiply(ring.getchannel("A"), mask))
        tile = Image.alpha_composite(tile, ring)
    return tile


def _compose(size: int, radius: float, start, end, subject: Image.Image, box: float, highlight) -> Image.Image:
    tile = _gradient(size, start, end)
    fitted = _contain(subject, box)
    layer = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    layer.alpha_composite(fitted, ((size - fitted.width) // 2, (size - fitted.height) // 2))
    tile.alpha_composite(layer)
    return _finish(tile, radius, highlight)


def _cover_subject(cover: Image.Image, size: int) -> Image.Image:
    side = min(cover.width, cover.height)
    left = (cover.width - side) // 2
    top = (cover.height - side) // 2
    return cover.crop((left, top, left + side, top + side)).resize((size, size), Image.LANCZOS)


def build_variants(assets: Path) -> dict[str, Image.Image]:
    source = {
        "fortnite_tile": Image.open(assets / "fortnite.png").convert("RGBA"),
        "fortnite_cover": Image.open(assets / "fortnite_cover.png").convert("RGBA"),
        "roblox": _crop_alpha(Image.open(assets / "roblox_cover.png").convert("RGBA")),
        "lyre": Image.open(assets / "lyre_icon.png").convert("RGBA"),
    }
    return source


def render_variant(kind: str, variant: str, source: dict[str, Image.Image], assets: Path) -> Image.Image:
    size, radius, ring = KINDS[kind]
    hi = (255, 255, 255, ring)
    fortnite_tile = source["fortnite_tile"]
    lyre = source["lyre"]
    if variant == "fortnite":
        if kind == "overview":
            return _finish(_cover_subject(source["fortnite_cover"], size), radius, (255, 255, 255, 36))
        layer = Image.new("RGBA", (size, size), (0, 0, 0, 0))
        fitted = _contain(fortnite_tile, size * (1.0 if kind in ("big", "card") else 0.94))
        layer.alpha_composite(fitted, ((size - fitted.width) // 2, (size - fitted.height) // 2))
        return _finish(layer, radius, hi)
    if variant == "fortnite_lyre":
        return _compose(size, radius, (48, 44, 92), (23, 26, 46), lyre, size * 0.82, hi)
    if variant == "roblox":
        return _compose(size, radius, (44, 38, 88), (21, 24, 48), source["roblox"], size * 0.70, hi)
    if variant == "roblox_lyre":
        return _compose(size, radius, (44, 38, 88), (21, 24, 48), source["roblox"], size * 0.70, hi)
    if variant == "lyre":
        return _compose(size, radius, (48, 44, 92), (20, 24, 44), lyre, size * 0.84, hi)
    raise ValueError(variant)


def main() -> int:
    OUT.mkdir(parents=True, exist_ok=True)
    source = build_variants(ASSETS)
    written = 0
    for kind in KINDS:
        for variant in VARIANTS:
            image = render_variant(kind, variant, source, ASSETS)
            name = f"{kind}_{variant}.png"
            image.save(OUT / name, optimize=True)
            print(f"{name:<30} {image.width}x{image.height} {image.mode}")
            written += 1
    # Remove the superseded 34px card_* files from the previous generator run.
    old_meta = OUT / "tiles.json"
    old_names = []
    if old_meta.is_file():
        import json

        try:
            old_names = json.loads(old_meta.read_text(encoding="utf-8")).get("files", [])
        except Exception:
            old_names = []
    current = {f"{k}_{v}.png" for k in KINDS for v in VARIANTS}
    for stale in old_names:
        if stale not in current and (OUT / stale).is_file():
            (OUT / stale).unlink()
    import json

    old_meta.write_text(
        json.dumps({"files": sorted(current), "kinds": {k: v[0] for k, v in KINDS.items()}}, indent=2) + "\n",
        encoding="utf-8",
    )
    print(f"wrote {written} tiles to {OUT}")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except ModuleNotFoundError:
        print("Pillow is required to regenerate artwork tiles: pip install Pillow", file=sys.stderr)
        raise SystemExit(1)
