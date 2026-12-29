"""Structured action schemas for the F.R.I.D.A.Y. computer-use agent."""

from __future__ import annotations

from enum import Enum
from typing import Optional
from pydantic import BaseModel, Field


class ActionType(str, Enum):
    """Supported desktop automation actions."""

    CLICK = "click"
    DOUBLE_CLICK = "double_click"
    RIGHT_CLICK = "right_click"
    MOVE = "move"
    TYPE = "type"
    PRESS_KEY = "press_key"
    HOTKEY = "hotkey"
    SCROLL = "scroll"
    WAIT = "wait"
    FOCUS_WINDOW = "focus_window"
    DONE = "done"
    FAIL = "fail"


class AgentAction(BaseModel):
    """Single structured step returned by the Gemini vision model."""

    thought: str = Field(
        description="Brief reasoning about what is visible on screen and why this action is next."
    )
    action: ActionType = Field(description="The action type to execute.")
    x: Optional[int] = Field(
        default=None,
        ge=0,
        le=1000,
        description="Normalized X coordinate (0 = left edge, 1000 = right edge).",
    )
    y: Optional[int] = Field(
        default=None,
        ge=0,
        le=1000,
        description="Normalized Y coordinate (0 = top edge, 1000 = bottom edge).",
    )
    text: Optional[str] = Field(
        default=None,
        description="Text to type for 'type', key name for 'press_key', or window title substring for 'focus_window'.",
    )
    keys: Optional[list[str]] = Field(
        default=None,
        description="List of keys for 'hotkey' action (e.g. ['ctrl', 'c'] or ['alt', 'tab']).",
    )
    scroll_amount: Optional[int] = Field(
        default=None,
        description="Scroll clicks for 'scroll' action (positive = up, negative = down).",
    )
    seconds: Optional[float] = Field(
        default=None,
        ge=0.1,
        le=10.0,
        description="Duration in seconds for 'wait' action.",
    )
    summary: Optional[str] = Field(
        default=None,
        description="Final status message when action is 'done' or 'fail'.",
    )
