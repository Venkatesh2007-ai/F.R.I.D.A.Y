"""Gemini vision-action loop for the F.R.I.D.A.Y desktop agent."""

from __future__ import annotations

from collections import deque
import threading
import time
from typing import Callable, Deque, List, Optional

from google import genai
from google.genai import types
import pyautogui
import pygetwindow as gw

from friday.config import FridayConfig
from friday.executor import DesktopExecutor
from friday.models import ActionType, AgentAction
from friday.screen import CapturedFrame, capture_screen

SYSTEM_PROMPT = """You are F.R.I.D.A.Y, a fast and precise desktop computer-use agent.
You receive a screenshot of the user's desktop, the user's goal, and a brief log of recent actions.
Your job is to output the SINGLE next action to progress toward the user's goal.

Coordinate system:
- All x and y coordinates are normalized integers from 0 to 1000.
- (0, 0) is the top-left corner of the screen; (1000, 1000) is the bottom-right corner.
- A faint cyan coordinate grid is drawn on the screenshot every 100 units (100..900) with labels along the top and left edges. Use these gridlines to pinpoint exact (x, y) coordinates.
- Always aim for the exact visual center of buttons, links, icons, and input fields.

Rules:
1. Take one clear, precise action per step.
2. ALWAYS reuse already-open or minimized apps! Check 'Active window', 'Open windows', and the taskbar first. If the target app (e.g., Chrome, Notepad) is already open, use 'focus_window' with its title (e.g., text='Chrome') or click its taskbar icon instead of launching a new instance.
3. Continue working in the existing window/tab unless the user explicitly asks to open a new tab or new window.
4. Before typing into an input field, verify it has focus (click its center first if unsure).
5. Verify the result of your previous action in the current screenshot. If a click missed or had no effect, adjust your (x, y) coordinates or use a keyboard shortcut ('hotkey' / 'press_key') instead of repeating the exact same missed coordinates.
6. Use 'hotkey' for reliable shortcuts like ['ctrl', 'l'], ['ctrl', 'a'], ['alt', 'tab'], or ['win'].
7. If a page or app is still loading, use 'wait' for 1-2 seconds.
8. When the goal is clearly achieved on screen, return action 'done' with a concise summary.
9. If the task is impossible or blocked by login/CAPTCHA/missing permissions, return action 'fail' with a clear explanation.
"""


class FridayAgent:
    """Runs the observe -> think -> act loop using Gemini and DesktopExecutor."""

    def __init__(
        self,
        config: FridayConfig,
        executor: Optional[DesktopExecutor] = None,
        capture_fn: Callable[..., CapturedFrame] = capture_screen,
    ) -> None:
        self.config = config
        self.executor = executor or DesktopExecutor(pause_seconds=config.action_pause_seconds)
        self.capture_fn = capture_fn
        self._stop_event = threading.Event()
        self._pause_event = threading.Event()

    def request_stop(self) -> None:
        """Signal the running loop to stop after the current step."""
        self._stop_event.set()
        self._pause_event.clear()

    def set_paused(self, paused: bool) -> None:
        """Pause or resume execution between steps."""
        if paused:
            self._pause_event.set()
        else:
            self._pause_event.clear()

    def run(
        self,
        goal: str,
        on_log: Optional[Callable[[str], None]] = None,
        on_step: Optional[Callable[[int, int], None]] = None,
        on_pointer: Optional[Callable[[int, int], None]] = None,
        on_finished: Optional[Callable[[bool, str], None]] = None,
    ) -> None:
        """Execute the vision-action loop until done, failed, stopped, or max_steps."""
        self._stop_event.clear()
        self._pause_event.clear()

        def log(msg: str) -> None:
            if on_log:
                on_log(msg)

        if not self.config.api_key:
            msg = "Missing GEMINI_API_KEY. Set it in .env or the Settings field."
            log(msg)
            if on_finished:
                on_finished(False, msg)
            return

        client = genai.Client(api_key=self.config.api_key)
        history: List[str] = []
        request_times: Deque[float] = deque()

        try:
            for step in range(1, self.config.max_steps + 1):
                if self._stop_event.is_set():
                    log("Stopped by user.")
                    if on_finished:
                        on_finished(False, "Stopped by user.")
                    return

                while self._pause_event.is_set():
                    if self._stop_event.is_set():
                        log("Stopped by user while paused.")
                        if on_finished:
                            on_finished(False, "Stopped by user.")
                        return
                    time.sleep(0.15)

                if on_step:
                    on_step(step, self.config.max_steps)

                frame = self.capture_fn(
                    max_width=self.config.capture_max_width,
                    max_height=self.config.capture_max_height,
                    jpeg_quality=self.config.jpeg_quality,
                )

                history_text = "\n".join(history[-8:]) if history else "None yet."
                open_windows = self._list_open_windows()
                windows_text = ", ".join(open_windows) if open_windows else "Unknown"
                active_window = self._get_active_window_title()
                cursor_norm = self._get_normalized_cursor(frame.original_size)
                prompt = (
                    f"Goal: {goal}\n"
                    f"Step: {step}/{self.config.max_steps}\n"
                    f"Screen: {frame.original_size[0]}x{frame.original_size[1]} | Cursor: {cursor_norm}\n"
                    f"Active window: {active_window}\n"
                    f"Open windows: {windows_text}\n"
                    f"Recent actions:\n{history_text}\n\n"
                    "Inspect the attached screenshot (with 100-unit coordinate grid) and choose the next action."
                )

                if not self._wait_for_rate_limit(request_times, log):
                    if on_finished:
                        on_finished(False, "Stopped by user.")
                    return

                request_times.append(time.monotonic())
                response = self._generate_with_retry(
                    client=client,
                    frame=frame,
                    prompt=prompt,
                    log=log,
                )
                if response is None:
                    if on_finished:
                        on_finished(False, "Stopped by user.")
                    return

                if self._stop_event.is_set():
                    log("Stopped by user.")
                    if on_finished:
                        on_finished(False, "Stopped by user.")
                    return

                action = self._parse_action(response)
                log(f"[{step}] {action.thought}")

                result_text = self.executor.execute(action, on_pointer=on_pointer)
                log(f"[{step}] -> {result_text}")
                coord_info = (
                    f"({action.x}, {action.y})"
                    if action.x is not None and action.y is not None
                    else ""
                )
                history.append(
                    f"Step {step}: {action.action.value}{coord_info} -> {result_text}"
                )

                if action.action == ActionType.DONE:
                    if on_finished:
                        on_finished(True, result_text)
                    return

                if action.action == ActionType.FAIL:
                    if on_finished:
                        on_finished(False, result_text)
                    return

                time.sleep(self.config.step_delay_seconds)

            msg = f"Reached max steps ({self.config.max_steps}) without completion."
            log(msg)
            if on_finished:
                on_finished(False, msg)

        except Exception as exc:  # noqa: BLE001
            err = f"Agent error: {exc}"
            log(err)
            if on_finished:
                on_finished(False, err)

    def _wait_for_rate_limit(
        self,
        request_times: Deque[float],
        log: Callable[[str], None],
    ) -> bool:
        """Throttle requests to config.max_requests_per_minute. Returns False if stopped."""
        rpm = self.config.max_requests_per_minute
        if rpm <= 0:
            return True

        now = time.monotonic()
        while request_times and now - request_times[0] >= 60.0:
            request_times.popleft()

        if len(request_times) >= rpm:
            wait_seconds = 60.0 - (now - request_times[0]) + 0.1
            if wait_seconds > 0:
                log(f"Rate limit guard ({rpm} RPM): waiting {wait_seconds:.1f}s...")
                if self._stop_event.wait(wait_seconds):
                    return False
                now = time.monotonic()
                while request_times and now - request_times[0] >= 60.0:
                    request_times.popleft()
        return True

    def _generate_with_retry(
        self,
        client: genai.Client,
        frame: CapturedFrame,
        prompt: str,
        log: Callable[[str], None],
        max_retries: int = 3,
    ) -> Optional[object]:
        """Call Gemini with exponential backoff on transient 503/429 errors."""
        for attempt in range(max_retries + 1):
            if self._stop_event.is_set():
                return None
            try:
                return client.models.generate_content(
                    model=self.config.model,
                    contents=[
                        types.Part.from_bytes(data=frame.jpeg_bytes, mime_type="image/jpeg"),
                        prompt,
                    ],
                    config=types.GenerateContentConfig(
                        system_instruction=SYSTEM_PROMPT,
                        response_mime_type="application/json",
                        response_schema=AgentAction,
                        temperature=0.0,
                    ),
                )
            except Exception as exc:  # noqa: BLE001
                err_str = str(exc)
                is_transient = "503" in err_str or "UNAVAILABLE" in err_str or "429" in err_str
                if not is_transient or attempt == max_retries:
                    raise
                delay = 1.5 * (2**attempt)
                log(f"Model busy, retrying in {delay:.1f}s ({attempt + 1}/{max_retries})...")
                if self._stop_event.wait(delay):
                    return None
        return None

    @staticmethod
    def _get_active_window_title() -> str:
        """Return the currently focused window title, or 'Unknown'."""
        try:
            win = gw.getActiveWindow()
            if win and win.title and win.title.strip():
                return win.title.strip()
        except Exception:  # noqa: BLE001
            pass
        return "Unknown"

    @staticmethod
    def _get_normalized_cursor(screen_size: tuple[int, int]) -> str:
        """Return the current mouse cursor in normalized [0..1000] coordinates."""
        try:
            width, height = screen_size
            if width <= 1 or height <= 1:
                return "Unknown"
            pos = pyautogui.position()
            nx = max(0, min(1000, int(round((pos.x / (width - 1)) * 1000))))
            ny = max(0, min(1000, int(round((pos.y / (height - 1)) * 1000))))
            return f"({nx}, {ny})"
        except Exception:  # noqa: BLE001
            return "Unknown"

    @staticmethod
    def _list_open_windows() -> List[str]:
        """Return up to 12 non-empty open window titles, excluding the F.R.I.D.A.Y HUD."""
        try:
            titles = [
                t.strip()
                for t in gw.getAllTitles()
                if t and t.strip() and t.strip().lower() not in {"f.r.i.d.a.y", "f.r.i.d.a.y.", "jarvis"}
            ]
            # Preserve order while deduplicating.
            return list(dict.fromkeys(titles))[:12]
        except Exception:  # noqa: BLE001
            return []

    @staticmethod
    def _parse_action(response: object) -> AgentAction:
        """Extract an AgentAction from a google-genai response."""
        parsed = getattr(response, "parsed", None)
        if isinstance(parsed, AgentAction):
            return parsed
        text = getattr(response, "text", None)
        if text:
            return AgentAction.model_validate_json(text)
        raise RuntimeError("Gemini returned an empty or unparseable action response.")
