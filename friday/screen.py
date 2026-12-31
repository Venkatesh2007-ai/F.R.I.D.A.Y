"""Fast screen capture and image preparation using mss and Pillow."""

from __future__ import annotations

import io
from dataclasses import dataclass
from typing import Tuple

import mss
from PIL import Image, ImageDraw, ImageFont


@dataclass(frozen=True)
class CapturedFrame:
    """A captured screenshot along with its JPEG bytes and dimensions."""

    jpeg_bytes: bytes
    original_size: Tuple[int, int]
    encoded_size: Tuple[int, int]


def _draw_coordinate_grid(img: Image.Image) -> Image.Image:
    """Overlay a subtle [0..1000] normalized coordinate grid and edge labels."""
    overlay = Image.new("RGBA", img.size, (0, 0, 0, 0))
    draw = ImageDraw.Draw(overlay)
    font = ImageFont.load_default()
    width, height = img.size

    for norm in range(100, 1000, 100):
        x = int(round((norm / 1000.0) * (width - 1)))
        y = int(round((norm / 1000.0) * (height - 1)))
        draw.line([(x, 0), (x, height - 1)], fill=(0, 210, 255, 38), width=1)
        draw.line([(0, y), (width - 1, y)], fill=(0, 210, 255, 38), width=1)

        label = str(norm)
        draw.rectangle([(x + 2, 2), (x + 26, 14)], fill=(15, 20, 30, 150))
        draw.text((x + 4, 2), label, fill=(140, 235, 255, 220), font=font)

        draw.rectangle([(2, y + 2), (26, y + 14)], fill=(15, 20, 30, 150))
        draw.text((4, y + 2), label, fill=(140, 235, 255, 220), font=font)

    composited = Image.alpha_composite(img.convert("RGBA"), overlay)
    return composited.convert("RGB")


def capture_screen(
    max_width: int = 1280,
    max_height: int = 720,
    jpeg_quality: int = 85,
    monitor_index: int = 1,
    draw_grid: bool = True,
) -> CapturedFrame:
    """Capture the primary monitor and return a downscaled JPEG frame."""
    with mss.mss() as sct:
        monitors = sct.monitors
        idx = monitor_index if monitor_index < len(monitors) else 0
        raw = sct.grab(monitors[idx])
        img = Image.frombytes("RGB", raw.size, raw.bgra, "raw", "BGRX")

    original_size = img.size
    if img.width > max_width or img.height > max_height:
        img.thumbnail((max_width, max_height), Image.Resampling.LANCZOS)

    if draw_grid:
        img = _draw_coordinate_grid(img)

    buf = io.BytesIO()
    img.save(buf, format="JPEG", quality=jpeg_quality, optimize=True)
    return CapturedFrame(
        jpeg_bytes=buf.getvalue(),
        original_size=original_size,
        encoded_size=img.size,
    )
