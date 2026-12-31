"""Desktop mouse and keyboard executor backed by pyautogui."""

from __future__ import annotations

import time
from typing import Callable, Optional, Tuple

import pyautogui
import pygetwindow as gw

from friday.models import ActionType, AgentAction

# Keep pyautogui's built-in corner failsafe enabled (move mouse to top-left to abort).
pyautogui.FAILSAFE = True


def normalized_to_pixel(
    nx: int,
    ny: int,
    screen_size: Optional[Tuple[int, int]] = None,
) -> Tuple[int, int]:
    """Convert normalized [0..1000] coordinates into logical screen pixels."""
    width, height = screen_size or pyautogui.size()
    clamped_x = max(0, min(1000, nx))
    clamped_y = max(0, min(1000, ny))
    px = int(round((clamped_x / 1000.0) * (width - 1)))
    py = int(round((clamped_y / 1000.0) * (height - 1)))
    return px, py


class DesktopExecutor:
    """Executes structured AgentAction commands on the local desktop."""

    def __init__(self, pause_seconds: float = 0.08) -> None:
        pyautogui.PAUSE = pause_seconds

    def execute(
        self,
        action: AgentAction,
        screen_size: Optional[Tuple[int, int]] = None,
        on_pointer: Optional[Callable[[int, int], None]] = None,
    ) -> str:
        """Execute a single AgentAction and return a human-readable status line."""
        kind = action.action

        if kind in (
            ActionType.CLICK,
            ActionType.DOUBLE_CLICK,
            ActionType.RIGHT_CLICK,
            ActionType.MOVE,
        ):
            if action.x is None or action.y is None:
                raise ValueError(f"Action '{kind.value}' requires both x and y coordinates.")
            px, py = normalized_to_pixel(action.x, action.y, screen_size)
            if on_pointer:
                on_pointer(px, py)

            if kind == ActionType.MOVE:
                pyautogui.moveTo(px, py, duration=0.12)
                return f"Moved cursor to ({px}, {py})"
            if kind == ActionType.CLICK:
                pyautogui.moveTo(px, py, duration=0.06)
                pyautogui.click(px, py)
                return f"Clicked at ({px}, {py})"
            if kind == ActionType.DOUBLE_CLICK:
                pyautogui.moveTo(px, py, duration=0.06)
                pyautogui.doubleClick(px, py)
                return f"Double-clicked at ({px}, {py})"
            pyautogui.moveTo(px, py, duration=0.06)
            pyautogui.rightClick(px, py)
            return f"Right-clicked at ({px}, {py})"

        if kind == ActionType.TYPE:
            if not action.text:
                raise ValueError("Action 'type' requires non-empty text.")
            pyautogui.write(action.text, interval=0.02)
            preview = action.text if len(action.text) <= 40 else action.text[:37] + "..."
            return f"Typed: {preview!r}"

        if kind == ActionType.PRESS_KEY:
            if not action.text:
                raise ValueError("Action 'press_key' requires a key name in 'text'.")
            pyautogui.press(action.text.lower())
            return f"Pressed key: {action.text}"

        if kind == ActionType.HOTKEY:
            if not action.keys:
                raise ValueError("Action 'hotkey' requires a non-empty list of keys.")
            normalized_keys = [k.lower() for k in action.keys]
            pyautogui.hotkey(*normalized_keys)
            return f"Pressed hotkey: {'+'.join(normalized_keys)}"

        if kind == ActionType.SCROLL:
            amount = action.scroll_amount if action.scroll_amount is not None else -3
            if action.x is not None and action.y is not None:
                px, py = normalized_to_pixel(action.x, action.y, screen_size)
                pyautogui.moveTo(px, py, duration=0.1)
            pyautogui.scroll(amount)
            return f"Scrolled by {amount}"

        if kind == ActionType.WAIT:
            duration = action.seconds if action.seconds is not None else 1.0
            time.sleep(duration)
            return f"Waited {duration:.1f}s"

        if kind == ActionType.FOCUS_WINDOW:
            if not action.text:
                raise ValueError("Action 'focus_window' requires a window title in 'text'.")
            query = action.text.lower()
            matches = [
                w for w in gw.getAllWindows() if w.title and query in w.title.lower()
            ]
            if not matches:
                raise ValueError(f"No open window matching {action.text!r} found.")
            visible_matches = [
                w
                for w in matches
                if isinstance(getattr(w, "width", None), int)
                and w.width > 0
                and isinstance(getattr(w, "height", None), int)
                and w.height > 0
            ]
            win = visible_matches[0] if visible_matches else matches[0]
            if win.isMinimized:
                win.restore()
            try:
                win.activate()
            except gw.PyGetWindowException:
                pass
            return f"Focused window: {win.title}"

        if kind == ActionType.DONE:
            return action.summary or "Task completed."

        if kind == ActionType.FAIL:
            return action.summary or "Task failed."

        raise ValueError(f"Unsupported action type: {kind}")
