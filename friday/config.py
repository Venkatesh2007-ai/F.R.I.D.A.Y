"""Application configuration for F.R.I.D.A.Y."""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from dotenv import load_dotenv

load_dotenv()


@dataclass
class FridayConfig:
    """Runtime configuration for the F.R.I.D.A.Y. desktop agent."""

    api_key: str = field(default_factory=lambda: os.getenv("GEMINI_API_KEY", ""))
    model: str = field(
        default_factory=lambda: os.getenv("FRIDAY_MODEL")
        or os.getenv("JARVIS_MODEL")
        or os.getenv("SKYDIVE_MODEL", "gemini-3.5-flash-lite")
    )
    max_steps: int = 12
    step_delay_seconds: float = 1.5
    max_requests_per_minute: int = 12
    capture_max_width: int = 1024
    capture_max_height: int = 576
    jpeg_quality: int = 70
    action_pause_seconds: float = 0.08
