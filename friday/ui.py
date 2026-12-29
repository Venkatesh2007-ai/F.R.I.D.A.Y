"""PySide6 floating HUD interface for F.R.I.D.A.Y."""

from __future__ import annotations

import threading
from typing import Optional

from PySide6.QtCore import QObject, QPoint, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QPainter, QPen
from PySide6.QtWidgets import (
    QApplication,
    QComboBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPlainTextEdit,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from friday.agent import FridayAgent
from friday.config import FridayConfig
from friday.voice import VoiceRecorder, transcribe_audio


class AgentSignals(QObject):
    """Qt signals bridging background agent threads to the UI thread."""

    log = Signal(str)
    step = Signal(int, int)
    pointer = Signal(int, int)
    finished = Signal(bool, str)
    voice_ready = Signal(str)
    voice_error = Signal(str)


class PointerRingOverlay(QWidget):
    """Brief translucent ring shown at the target screen coordinates."""

    def __init__(self) -> None:
        super().__init__(
            None,
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool
            | Qt.WindowType.WindowTransparentForInput,
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setFixedSize(48, 48)
        self._hide_timer = QTimer(self)
        self._hide_timer.setSingleShot(True)
        self._hide_timer.timeout.connect(self.hide)

    def flash_at(self, px: int, py: int) -> None:
        """Show the target ring centered at logical pixel (px, py)."""
        self.move(px - self.width() // 2, py - self.height() // 2)
        self.show()
        self.raise_()
        self._hide_timer.start(450)

    def paintEvent(self, event) -> None:  # noqa: N802, ANN001
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        pen = QPen(QColor("#38bdf8"), 3)
        painter.setPen(pen)
        painter.setBrush(QColor(56, 189, 248, 45))
        painter.drawEllipse(6, 6, 36, 36)


class FridayHUD(QWidget):
    """Floating always-on-top control HUD for the F.R.I.D.A.Y. desktop agent."""

    def __init__(self, config: Optional[FridayConfig] = None) -> None:
        super().__init__()
        self.config = config or FridayConfig()
        self._agent: Optional[FridayAgent] = None
        self._worker_thread: Optional[threading.Thread] = None
        self._is_paused = False
        self._drag_pos: Optional[QPoint] = None
        self._recorder = VoiceRecorder()

        self._signals = AgentSignals()
        self._signals.log.connect(self._append_log)
        self._signals.step.connect(self._update_step)
        self._signals.pointer.connect(self._flash_pointer)
        self._signals.finished.connect(self._on_agent_finished)
        self._signals.voice_ready.connect(self._on_voice_ready)
        self._signals.voice_error.connect(self._on_voice_error)

        self._pointer_overlay = PointerRingOverlay()
        self._setup_ui()
        self._position_bottom_right()

    def _setup_ui(self) -> None:
        self.setWindowTitle("F.R.I.D.A.Y.")
        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint | Qt.WindowType.WindowStaysOnTopHint
        )
        self.setWindowOpacity(0.95)
        self.setFixedWidth(430)

        self.setStyleSheet(
            """
            QWidget#RootHUD {
                background-color: #0f172a;
                border: 1px solid #334155;
                border-radius: 12px;
                color: #f8fafc;
                font-family: 'Segoe UI', sans-serif;
            }
            QLabel#TitleLabel {
                font-size: 13px;
                font-weight: 700;
                letter-spacing: 1px;
                color: #38bdf8;
            }
            QLabel#StepBadge {
                background-color: #1e293b;
                border: 1px solid #334155;
                border-radius: 6px;
                padding: 2px 8px;
                font-size: 11px;
                color: #cbd5e1;
            }
            QLineEdit, QComboBox {
                background-color: #1e293b;
                border: 1px solid #334155;
                border-radius: 8px;
                padding: 6px 10px;
                color: #f8fafc;
                font-size: 12px;
            }
            QLineEdit:focus, QComboBox:focus {
                border-color: #38bdf8;
            }
            QPushButton {
                background-color: #1e293b;
                border: 1px solid #334155;
                border-radius: 8px;
                padding: 6px 12px;
                color: #e2e8f0;
                font-size: 12px;
                font-weight: 600;
            }
            QPushButton:hover {
                background-color: #334155;
            }
            QPushButton#RunBtn {
                background-color: #0284c7;
                border-color: #0ea5e9;
                color: #ffffff;
            }
            QPushButton#RunBtn:hover {
                background-color: #0ea5e9;
            }
            QPushButton#StopBtn {
                background-color: #b91c1c;
                border-color: #ef4444;
                color: #ffffff;
            }
            QPushButton#StopBtn:hover {
                background-color: #dc2626;
            }
            QPlainTextEdit {
                background-color: #020617;
                border: 1px solid #1e293b;
                border-radius: 8px;
                padding: 6px;
                color: #cbd5e1;
                font-family: 'Consolas', monospace;
                font-size: 11px;
            }
            """
        )

        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)

        container = QWidget()
        container.setObjectName("RootHUD")
        layout = QVBoxLayout(container)
        layout.setContentsMargins(12, 10, 12, 12)
        layout.setSpacing(8)
        root.addWidget(container)

        # Header bar
        header = QHBoxLayout()
        title = QLabel("F.R.I.D.A.Y.")
        title.setObjectName("TitleLabel")
        self.step_badge = QLabel("Idle")
        self.step_badge.setObjectName("StepBadge")

        self.settings_btn = QPushButton("Settings")
        self.settings_btn.setFixedHeight(26)
        self.settings_btn.clicked.connect(self._toggle_settings)

        close_btn = QPushButton("✕")
        close_btn.setFixedSize(26, 26)
        close_btn.clicked.connect(self.close)

        header.addWidget(title)
        header.addWidget(self.step_badge)
        header.addStretch()
        header.addWidget(self.settings_btn)
        header.addWidget(close_btn)
        layout.addLayout(header)

        # Collapsible settings panel
        self.settings_panel = QWidget()
        settings_layout = QVBoxLayout(self.settings_panel)
        settings_layout.setContentsMargins(0, 2, 0, 2)
        settings_layout.setSpacing(6)

        self.api_key_input = QLineEdit(self.config.api_key)
        self.api_key_input.setPlaceholderText("GEMINI_API_KEY")
        self.api_key_input.setEchoMode(QLineEdit.EchoMode.Password)

        self.model_combo = QComboBox()
        self.model_combo.setEditable(True)
        self.model_combo.addItems(["gemini-3.5-flash-lite", "gemini-3.5-flash", "gemini-3.5-pro"])
        self.model_combo.setCurrentText(self.config.model)

        settings_layout.addWidget(self.api_key_input)
        settings_layout.addWidget(self.model_combo)
        self.settings_panel.setVisible(not bool(self.config.api_key))
        layout.addWidget(self.settings_panel)

        # Prompt + controls row
        prompt_row = QHBoxLayout()
        self.prompt_input = QLineEdit()
        self.prompt_input.setPlaceholderText("Tell F.R.I.D.A.Y. what to do on your screen...")
        self.prompt_input.returnPressed.connect(self._start_task)

        self.run_btn = QPushButton("Run")
        self.run_btn.setObjectName("RunBtn")
        self.run_btn.clicked.connect(self._start_task)

        self.mic_btn = QPushButton("Mic")
        self.mic_btn.setToolTip("Click to speak a command, click again to run it")
        self.mic_btn.clicked.connect(self._toggle_mic)

        self.pause_btn = QPushButton("Pause")
        self.pause_btn.setVisible(False)
        self.pause_btn.clicked.connect(self._toggle_pause)

        self.stop_btn = QPushButton("Stop")
        self.stop_btn.setObjectName("StopBtn")
        self.stop_btn.setVisible(False)
        self.stop_btn.clicked.connect(self._stop_task)

        prompt_row.addWidget(self.prompt_input, 1)
        prompt_row.addWidget(self.mic_btn)
        prompt_row.addWidget(self.run_btn)
        prompt_row.addWidget(self.pause_btn)
        prompt_row.addWidget(self.stop_btn)
        layout.addLayout(prompt_row)

        # Live action log
        self.log_box = QPlainTextEdit()
        self.log_box.setReadOnly(True)
        self.log_box.setFixedHeight(150)
        self.log_box.setPlaceholderText(
            "Action log will appear here.\nTip: Move mouse to top-left corner anytime for emergency failsafe."
        )
        layout.addWidget(self.log_box)

    def _position_bottom_right(self) -> None:
        screen = QApplication.primaryScreen()
        if not screen:
            return
        avail = screen.availableGeometry()
        self.adjustSize()
        x = avail.right() - self.width() - 20
        y = avail.bottom() - self.height() - 20
        self.move(x, y)

    def _toggle_settings(self) -> None:
        self.settings_panel.setVisible(not self.settings_panel.isVisible())
        self.adjustSize()

    def _set_running_state(self, running: bool) -> None:
        self.prompt_input.setEnabled(not running)
        self.mic_btn.setVisible(not running)
        self.run_btn.setVisible(not running)
        self.pause_btn.setVisible(running)
        self.stop_btn.setVisible(running)
        self._is_paused = False
        self.pause_btn.setText("Pause")

    def _toggle_mic(self) -> None:
        if not self._recorder.is_recording:
            try:
                self._recorder.start()
            except Exception as exc:  # noqa: BLE001
                self._append_log(f"Microphone error: {exc}")
                return
            self.mic_btn.setObjectName("StopBtn")
            self.mic_btn.style().unpolish(self.mic_btn)
            self.mic_btn.style().polish(self.mic_btn)
            self.mic_btn.setText("Stop Mic")
            self.run_btn.setEnabled(False)
            self.step_badge.setText("Listening...")
            self._append_log("Listening... Click 'Stop Mic' when done speaking.")
            return

        wav_bytes = self._recorder.stop()
        self.mic_btn.setObjectName("")
        self.mic_btn.style().unpolish(self.mic_btn)
        self.mic_btn.style().polish(self.mic_btn)
        self.mic_btn.setText("Mic")
        if not wav_bytes:
            self.run_btn.setEnabled(True)
            self.step_badge.setText("Idle")
            self._append_log("No speech detected (too quiet or too short).")
            return
        self.mic_btn.setEnabled(False)
        self.step_badge.setText("Transcribing...")

        api_key = self.api_key_input.text().strip() or self.config.api_key
        model = self.model_combo.currentText().strip() or self.config.model

        def _worker() -> None:
            try:
                text = transcribe_audio(wav_bytes, api_key=api_key, model=model)
                self._signals.voice_ready.emit(text)
            except Exception as exc:  # noqa: BLE001
                self._signals.voice_error.emit(str(exc))

        threading.Thread(target=_worker, daemon=True).start()

    def _on_voice_ready(self, text: str) -> None:
        self.mic_btn.setEnabled(True)
        self.run_btn.setEnabled(True)
        if not text:
            self.step_badge.setText("Idle")
            self._append_log("No speech detected.")
            return
        self.prompt_input.setText(text)
        self._start_task()

    def _on_voice_error(self, error: str) -> None:
        self.mic_btn.setEnabled(True)
        self.run_btn.setEnabled(True)
        self.step_badge.setText("Idle")
        self._append_log(f"Voice error: {error}")

    def _start_task(self) -> None:
        goal = self.prompt_input.text().strip()
        if not goal:
            return

        self.config.api_key = self.api_key_input.text().strip()
        self.config.model = self.model_combo.currentText().strip() or "gemini-3.5-flash-lite"

        self.log_box.clear()
        self._append_log(f"Goal: {goal}")
        self._set_running_state(True)
        self.step_badge.setText(f"0/{self.config.max_steps}")

        self._agent = FridayAgent(self.config)
        self._worker_thread = threading.Thread(
            target=self._agent.run,
            kwargs={
                "goal": goal,
                "on_log": self._signals.log.emit,
                "on_step": self._signals.step.emit,
                "on_pointer": self._signals.pointer.emit,
                "on_finished": self._signals.finished.emit,
            },
            daemon=True,
        )
        self._worker_thread.start()

    def _toggle_pause(self) -> None:
        if not self._agent:
            return
        self._is_paused = not self._is_paused
        self._agent.set_paused(self._is_paused)
        self.pause_btn.setText("Resume" if self._is_paused else "Pause")
        self.step_badge.setText("Paused" if self._is_paused else "Running")

    def _stop_task(self) -> None:
        if self._agent:
            self._agent.request_stop()
            self._append_log("Stopping...")

    def _append_log(self, text: str) -> None:
        self.log_box.appendPlainText(text)

    def _update_step(self, current: int, total: int) -> None:
        self.step_badge.setText(f"Step {current}/{total}")

    def _flash_pointer(self, px: int, py: int) -> None:
        self._pointer_overlay.flash_at(px, py)

    def _on_agent_finished(self, success: bool, summary: str) -> None:
        self._set_running_state(False)
        self.step_badge.setText("Done" if success else "Stopped")
        self._append_log(f"Finished ({'OK' if success else 'Stopped'}): {summary}")

    def closeEvent(self, event) -> None:  # noqa: N802, ANN001
        if self._recorder.is_recording:
            self._recorder.stop()
        if self._agent:
            self._agent.request_stop()
        event.accept()

    def mousePressEvent(self, event) -> None:  # noqa: N802, ANN001
        if event.button() == Qt.MouseButton.LeftButton:
            self._drag_pos = event.globalPosition().toPoint() - self.frameGeometry().topLeft()
            event.accept()

    def mouseMoveEvent(self, event) -> None:  # noqa: N802, ANN001
        if self._drag_pos is not None and event.buttons() & Qt.MouseButton.LeftButton:
            self.move(event.globalPosition().toPoint() - self._drag_pos)
            event.accept()

    def mouseReleaseEvent(self, event) -> None:  # noqa: N802, ANN001
        self._drag_pos = None
        event.accept()
