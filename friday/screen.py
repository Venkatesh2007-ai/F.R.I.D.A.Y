"""Fast screen capture and image preparation using mss and Pillow."""

from __future__ import annotations

import io
from dataclasses import dataclass
from typing import Tuple

import mss
from PIL import Image


@dataclass(frozen=True)
class CapturedFrame:
    """A captured screenshot along with its JPEG bytes and dimensions."""

    jpeg_bytes: bytes
    original_size: Tuple[int, int]
    encoded_size: Tuple[int, int]


def capture_screen(
    max_width: int = 1280,
    max_height: int = 720,
    jpeg_quality: int = 80,
    monitor_index: int = 1,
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

    buf = io.BytesIO()
    img.save(buf, format="JPEG", quality=jpeg_quality, optimize=True)
    return CapturedFrame(
        jpeg_bytes=buf.getvalue(),
        original_size=original_size,
        encoded_size=img.size,
    )
