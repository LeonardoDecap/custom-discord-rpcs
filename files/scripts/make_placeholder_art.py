"""Generate the original placeholder artwork for Custom Discord RPCs.

The artwork is simple geometric bars on a purple-to-teal gradient.
It is created for this project and contains no third-party logos.
Run: python files/scripts/make_placeholder_art.py
"""
from __future__ import annotations

import math
import struct
import zlib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
ASSETS = ROOT / "files" / "assets"
EXTENSION = ROOT / "files" / "extension"


def _chunk(kind: bytes, data: bytes) -> bytes:
    return (
        struct.pack(">I", len(data))
        + kind
        + data
        + struct.pack(">I", zlib.crc32(kind + data) & 0xFFFFFFFF)
    )


def write_png(path: Path, width: int, height: int, pixels: list[list[tuple[int, int, int, int]]]) -> None:
    raw = bytearray()
    for row in pixels:
        raw.append(0)
        for r, g, b, a in row:
            raw.extend((r, g, b, a))
    data = b"\x89PNG\r\n\x1a\n"
    data += _chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 6, 0, 0, 0))
    data += _chunk(b"IDAT", zlib.compress(bytes(raw), 9))
    data += _chunk(b"IEND", b"")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)


def _lerp(a: float, b: float, t: float) -> float:
    return a + (b - a) * t


def _clamp(value: float, low: float = 0.0, high: float = 1.0) -> float:
    return max(low, min(high, value))


def _inside_rounded_box(x: float, y: float, x0: float, y0: float, x1: float, y1: float, radius: float) -> bool:
    cx, cy = (x0 + x1) / 2.0, (y0 + y1) / 2.0
    hw, hh = (x1 - x0) / 2.0, (y1 - y0) / 2.0
    dx = abs(x - cx) - hw + radius
    dy = abs(y - cy) - hh + radius
    dx = max(dx, 0.0)
    dy = max(dy, 0.0)
    return dx * dx + dy * dy <= radius * radius


def _sample_icon(u: float, v: float) -> tuple[float, float, float, float]:
    """Return RGBA (0..1) for normalized coordinates u,v in 0..1."""
    # Rounded square background with a small transparent margin.
    if not _inside_rounded_box(u, v, 0.04, 0.04, 0.96, 0.96, 0.21):
        return 0.0, 0.0, 0.0, 0.0
    t = _clamp((u + v) / 2.0)
    # Purple (#625df5) to teal (#00c2a8) gradient with a soft diagonal glow.
    r = _lerp(98.0, 0.0, t)
    g = _lerp(93.0, 194.0, t)
    b = _lerp(245.0, 168.0, t)
    glow = max(0.0, 1.0 - math.hypot(u - 0.26, v - 0.22) / 0.55) * 0.12
    r = _lerp(r, 255.0, glow)
    g = _lerp(g, 255.0, glow)
    b = _lerp(b, 255.0, glow)

    # Three white vertical bars (presence waveform).
    bars = [
        (0.31, 0.43, 0.40, 0.57, 0.038),
        (0.45, 0.30, 0.55, 0.70, 0.038),
        (0.59, 0.39, 0.69, 0.61, 0.038),
    ]
    for x0, y0, x1, y1, radius in bars:
        if _inside_rounded_box(u, v, x0 - 0.04, y0, x1 + 0.04, y1, radius):
            r, g, b = 255.0, 255.0, 255.0
            break
    return r / 255.0, g / 255.0, b / 255.0, 1.0


def render_icon(size: int, supersample: int = 3) -> list[list[tuple[int, int, int, int]]]:
    rows = []
    for y in range(size):
        row = []
        for x in range(size):
            r = g = b = a = 0.0
            for sy in range(supersample):
                for sx in range(supersample):
                    u = (x + (sx + 0.5) / supersample) / size
                    v = (y + (sy + 0.5) / supersample) / size
                    pr, pg, pb, pa = _sample_icon(u, v)
                    r += pr * pa
                    g += pg * pa
                    b += pb * pa
                    a += pa
            n = float(supersample * supersample)
            if a > 0:
                row.append(
                    (
                        int(round(255 * _clamp(r / a))),
                        int(round(255 * _clamp(g / a))),
                        int(round(255 * _clamp(b / a))),
                        int(round(255 * _clamp(a / n))),
                    )
                )
            else:
                row.append((0, 0, 0, 0))
        rows.append(row)
    return rows


def render_cover(width: int = 640, height: int = 360, supersample: int = 2):
    """Wide placeholder cover with the same original waveform mark."""
    rows = []
    for y in range(height):
        row = []
        for x in range(width):
            r = g = b = a = 0.0
            for sy in range(supersample):
                for sx in range(supersample):
                    u = (x + (sx + 0.5) / supersample) / width
                    v = (y + (sy + 0.5) / supersample) / height
                    t = _clamp((u * 0.7 + v * 0.3))
                    pr = _lerp(22.0, 12.0, t)
                    pg = _lerp(20.0, 66.0, t)
                    pb = _lerp(48.0, 78.0, t)
                    # Soft purple/teal corner glows.
                    gp = max(0.0, 1.0 - math.hypot((u - 0.15) * 1.8, v - 0.1) / 0.8) * 0.55
                    gt = max(0.0, 1.0 - math.hypot((u - 0.92) * 1.8, (v - 0.95) * 1.6) / 0.8) * 0.6
                    cr = _lerp(pr, 108.0, gp)
                    cg = _lerp(pg, 92.0, gp)
                    cb = _lerp(pb, 231.0, gp)
                    cr = _lerp(cr, 0.0, gt)
                    cg = _lerp(cg, 194.0, gt)
                    cb = _lerp(cb, 168.0, gt)
                    # Center waveform bars scaled relative to height.
                    bars = [
                        (0.385, 0.42, 0.43, 0.58, 0.018),
                        (0.465, 0.30, 0.51, 0.70, 0.018),
                        (0.545, 0.38, 0.59, 0.62, 0.018),
                    ]
                    for x0, y0, x1, y1, radius in bars:
                        # Convert normalized horizontal positions to cover coordinates.
                        if _inside_rounded_box(u, v, x0, y0, x1, y1, radius):
                            cr = cg = cb = 245.0
                            break
                    r += cr / 255.0
                    g += cg / 255.0
                    b += cb / 255.0
                    a += 1.0
            n = float(supersample * supersample)
            row.append(
                (
                    int(round(255 * _clamp(r / n))),
                    int(round(255 * _clamp(g / n))),
                    int(round(255 * _clamp(b / n))),
                    255,
                )
            )
        rows.append(row)
    return rows


def write_ico(path: Path, pngs: list[tuple[int, bytes]]) -> None:
    """Write a Windows ICO containing PNG-compressed images."""
    header = struct.pack("<HHH", 0, 1, len(pngs))
    entries = bytearray()
    blob = bytearray()
    offset = 6 + 16 * len(pngs)
    for size, data in pngs:
        width = 0 if size >= 256 else size
        height = 0 if size >= 256 else size
        entries.extend(struct.pack("<BBBBHHII", width, height, 0, 0, 1, 32, len(data), offset))
        blob.extend(data)
        offset += len(data)
    path.write_bytes(header + bytes(entries) + bytes(blob))


def main() -> None:
    ASSETS.mkdir(parents=True, exist_ok=True)
    EXTENSION.mkdir(parents=True, exist_ok=True)
    icon_pngs: dict[int, bytes] = {}
    for size in (16, 32, 48, 128, 256):
        pixels = render_icon(size, supersample=4 if size <= 48 else 3)
        temp = ASSETS / f"icon{size}.png"
        write_png(temp, size, size, pixels)
        icon_pngs[size] = temp.read_bytes()
        if size in (16, 32, 48, 128, 256):
            (EXTENSION / f"icon{size}.png").write_bytes(icon_pngs[size])
    (ASSETS / "icon.png").write_bytes(icon_pngs[256])
    write_ico(ASSETS / "icon.ico", [(s, icon_pngs[s]) for s in (16, 32, 48, 128, 256)])
    for size in (16, 32, 48, 128, 256):
        if size in icon_pngs:
            (EXTENSION / f"icon{size}.png").write_bytes(icon_pngs[size])
    cover = render_cover()
    write_png(ASSETS / "placeholder_cover.png", 640, 360, cover)
    (ASSETS / "NOTICE.txt").write_text(
        "Placeholder artwork for Custom Discord RPCs.\n"
        "Created for this project from simple geometric shapes.\n"
        "No third-party logos or game artwork are included.\n",
        encoding="utf-8",
        newline="\n",
    )
    print("Generated placeholder art in", ASSETS)


if __name__ == "__main__":
    main()
