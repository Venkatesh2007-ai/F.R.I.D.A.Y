"""Unit tests for F.R.I.D.A.Y schemas, coordinate mapping, and mocked agent loop."""

from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import numpy as np

from friday.agent import FridayAgent
from friday.config import FridayConfig
from friday.executor import DesktopExecutor, normalized_to_pixel
from friday.models import ActionType, AgentAction
from friday.screen import CapturedFrame, _draw_coordinate_grid
from friday.voice import encode_pcm_to_wav, transcribe_audio


def test_normalized_to_pixel_corners_and_center() -> None:
    size = (1920, 1080)
    assert normalized_to_pixel(0, 0, size) == (0, 0)
    assert normalized_to_pixel(1000, 1000, size) == (1919, 1079)
    assert normalized_to_pixel(500, 500, size) == (960, 540)


def test_normalized_to_pixel_clamps_out_of_bounds() -> None:
    size = (1000, 500)
    assert normalized_to_pixel(-10, 1200, size) == (0, 499)


def test_executor_click_and_type_with_mocked_pyautogui() -> None:
    executor = DesktopExecutor(pause_seconds=0.0)
    pointer_calls: list[tuple[int, int]] = []

    with patch("friday.executor.pyautogui") as mock_pag:
        click_action = AgentAction(
            thought="Click the search box",
            action=ActionType.CLICK,
            x=500,
            y=250,
        )
        msg = executor.execute(
            click_action,
            screen_size=(1000, 1000),
            on_pointer=lambda x, y: pointer_calls.append((x, y)),
        )
        assert "Clicked at (500, 250)" in msg
        assert pointer_calls == [(500, 250)]
        mock_pag.click.assert_called_once_with(500, 250)

        type_action = AgentAction(
            thought="Type query",
            action=ActionType.TYPE,
            text="hello friday",
        )
        msg2 = executor.execute(type_action)
        assert "hello friday" in msg2
        mock_pag.write.assert_called_once_with("hello friday", interval=0.02)


def test_agent_loop_completes_with_mocked_gemini() -> None:
    config = FridayConfig(api_key="test-key", max_steps=3, step_delay_seconds=0.0)
    dummy_frame = CapturedFrame(
        jpeg_bytes=b"\xff\xd8\xff\xd9",
        original_size=(1920, 1080),
        encoded_size=(1280, 720),
    )

    done_action = AgentAction(
        thought="The task is already complete.",
        action=ActionType.DONE,
        summary="Completed successfully.",
    )
    mock_client = MagicMock()
    mock_client.models.generate_content.return_value = SimpleNamespace(parsed=done_action)

    finished_results: list[tuple[bool, str]] = []
    with patch("friday.agent.genai.Client", return_value=mock_client):
        agent = FridayAgent(config=config, capture_fn=lambda **_: dummy_frame)
        agent.run(
            goal="Check screen",
            on_finished=lambda ok, summary: finished_results.append((ok, summary)),
        )

    assert finished_results == [(True, "Completed successfully.")]


def test_encode_pcm_to_wav_and_transcribe_audio() -> None:
    samples = np.zeros((1600, 1), dtype=np.int16)
    wav_bytes = encode_pcm_to_wav(samples, sample_rate=16000)
    assert wav_bytes[:4] == b"RIFF"
    assert b"WAVE" in wav_bytes[:16]

    mock_client = MagicMock()
    mock_client.models.generate_content.return_value = SimpleNamespace(
        text="Open Notepad and type hello"
    )
    with patch("friday.voice.genai.Client", return_value=mock_client):
        result = transcribe_audio(wav_bytes, api_key="test-key", model="gemini-3.5-flash-lite")

    assert result == "Open Notepad and type hello"

    mock_client.models.generate_content.return_value = SimpleNamespace(text="00:00")
    with patch("friday.voice.genai.Client", return_value=mock_client):
        assert transcribe_audio(wav_bytes, api_key="test-key", model="gemini-3.5-flash-lite") == ""


def test_executor_focus_window_restores_minimized_window() -> None:
    executor = DesktopExecutor(pause_seconds=0.0)
    fake_win = MagicMock()
    fake_win.title = "Google Chrome"
    fake_win.isMinimized = True

    with patch("friday.executor.gw.getAllWindows", return_value=[fake_win]):
        msg = executor.execute(
            AgentAction(
                thought="Restore minimized Chrome window",
                action=ActionType.FOCUS_WINDOW,
                text="Chrome",
            )
        )

    assert msg == "Focused window: Google Chrome"
    fake_win.restore.assert_called_once()
    fake_win.activate.assert_called_once()


def test_config_token_and_rate_limit_defaults() -> None:
    cfg = FridayConfig()
    assert cfg.max_steps == 12
    assert cfg.max_requests_per_minute == 12
    assert cfg.capture_max_width == 1024
    assert cfg.capture_max_height == 576


def test_coordinate_grid_overlay_preserves_size_and_mode() -> None:
    from PIL import Image

    img = Image.new("RGB", (640, 360), color=(20, 20, 20))
    gridded = _draw_coordinate_grid(img)
    assert gridded.size == (640, 360)
    assert gridded.mode == "RGB"
    assert gridded.tobytes() != img.tobytes()
