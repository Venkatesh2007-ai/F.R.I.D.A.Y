"""PySide6 floating HUD interface for F.R.I.D.A.Y"""

from __future__ import annotations

import threading
from typing import Optional

from PySide6.QtCore import QObject, QPoint, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QPainter, QPen
from PySide6.QtWidgets import (
    QApplication,
    QComboBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPlainTextEdit,
    QPushButton,
    QSizeGrip,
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
    """Floating always-on-top control HUD for the F.R.I.D.A.Y desktop agent."""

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
        self.setWindowTitle("F.R.I.D.A.Y")
        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint | Qt.WindowType.WindowStaysOnTopHint
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setWindowOpacity(0.97)
        self.setMinimumSize(280, 118)
        self.resize(350, 185)

        self.setStyleSheet(
            """
            QWidget#RootHUD {
                background-color: #0b1120;
                border: 1px solid #1e293b;
                border-radius: 14px;
                color: #f8fafc;
                font-family: 'Segoe UI', sans-serif;
            }
            QLabel#TitleLabel {
                font-size: 13px;
                font-weight: 700;
                letter-spacing: 1.5px;
                color: #38bdf8;
            }
            QLabel#StepBadge {
                background-color: #162032;
                border: 1px solid #26354d;
                border-radius: 10px;
                padding: 2px 10px;
                font-size: 11px;
                font-weight: 600;
                color: #94a3b8;
            }
            QFrame#Divider {
                background-color: #1e293b;
                max-height: 1px;
                min-height: 1px;
            }
            QFrame#SettingsCard {
                background-color: #111a2e;
                border: 1px solid #1e293b;
                border-radius: 10px;
            }
            QLabel#FieldLabel {
                color: #94a3b8;
                font-size: 11px;
                font-weight: 600;
            }
            QLabel#FooterHint {
                color: #64748b;
                font-size: 10px;
            }
            QLineEdit, QComboBox {
                background-color: #111a2e;
                border: 1px solid #26354d;
                border-radius: 8px;
                padding: 6px 10px;
                color: #f8fafc;
                font-size: 12px;
                min-height: 20px;
            }
            QLineEdit:focus, QComboBox:focus {
                border-color: #38bdf8;
            }
            QComboBox QAbstractItemView {
                background-color: #0f172a;
                border: 1px solid #334155;
                color: #f8fafc;
                selection-background-color: #0284c7;
            }
            QPushButton {
                background-color: #162032;
                border: 1px solid #26354d;
                border-radius: 8px;
                padding: 6px 12px;
                color: #e2e8f0;
                font-size: 12px;
                font-weight: 600;
            }
            QPushButton:hover {
                background-color: #1e293b;
                border-color: #334155;
            }
            QPushButton:disabled {
                color: #475569;
                background-color: #0f172a;
            }
            QPushButton#GhostBtn {
                background-color: transparent;
                border: 1px solid transparent;
                border-radius: 7px;
                padding: 3px 8px;
                color: #94a3b8;
                font-size: 11px;
            }
            QPushButton#GhostBtn:hover {
                background-color: #1e293b;
                color: #f8fafc;
            }
            QPushButton#GhostBtn:checked {
                background-color: #1e293b;
                border-color: #334155;
                color: #38bdf8;
            }
            QPushButton#CloseBtn {
                background-color: transparent;
                border: 1px solid transparent;
                border-radius: 7px;
                padding: 0px;
                color: #94a3b8;
                font-size: 12px;
            }
            QPushButton#CloseBtn:hover {
                background-color: #7f1d1d;
                color: #fecaca;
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
                background-color: #060b16;
                border: 1px solid #1e293b;
                border-radius: 10px;
                padding: 8px 10px;
                color: #cbd5e1;
                font-family: 'Consolas', monospace;
                font-size: 11px;
            }
            QScrollBar:vertical {
                background: transparent;
                width: 6px;
                margin: 4px 2px 4px 0px;
            }
            QScrollBar::handle:vertical {
                background: #334155;
                border-radius: 3px;
                min-height: 24px;
            }
            QScrollBar::handle:vertical:hover {
                background: #475569;
            }
            QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {
                height: 0px;
            }
            QSizeGrip {
                background: transparent;
                width: 14px;
                height: 14px;
            }
            """
        )

        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)

        container = QWidget()
        container.setObjectName("RootHUD")
        layout = QVBoxLayout(container)
        layout.setContentsMargins(12, 9, 12, 8)
        layout.setSpacing(7)
        root.addWidget(container)

        # Header bar
        header = QHBoxLayout()
        header.setSpacing(6)
        title = QLabel("F.R.I.D.A.Y")
        title.setObjectName("TitleLabel")
        self.step_badge = QLabel("Idle")
        self.step_badge.setObjectName("StepBadge")

        self.log_btn = QPushButton("Log")
        self.log_btn.setObjectName("GhostBtn")
        self.log_btn.setCheckable(True)
        self.log_btn.setChecked(True)
        self.log_btn.setFixedHeight(24)
        self.log_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.log_btn.setToolTip("Show or hide action log")
        self.log_btn.clicked.connect(self._toggle_log)

        self.settings_btn = QPushButton("Settings")
        self.settings_btn.setObjectName("GhostBtn")
        self.settings_btn.setCheckable(True)
        self.settings_btn.setFixedHeight(24)
        self.settings_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.settings_btn.clicked.connect(self._toggle_settings)

        close_btn = QPushButton("✕")
        close_btn.setObjectName("CloseBtn")
        close_btn.setFixedSize(24, 24)
        close_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        close_btn.setToolTip("Close F.R.I.D.A.Y")
        close_btn.clicked.connect(self.close)

        header.addWidget(title)
        header.addWidget(self.step_badge)
        header.addStretch()
        header.addWidget(self.log_btn)
        header.addWidget(self.settings_btn)
        header.addWidget(close_btn)
        layout.addLayout(header)

        divider = QFrame()
        divider.setObjectName("Divider")
        divider.setFrameShape(QFrame.Shape.HLine)
        layout.addWidget(divider)

        # Collapsible settings panel
        self.settings_panel = QFrame()
        self.settings_panel.setObjectName("SettingsCard")
        settings_layout = QHBoxLayout(self.settings_panel)
        settings_layout.setContentsMargins(10, 8, 10, 8)
        settings_layout.setSpacing(8)

        model_label = QLabel("Model")
        model_label.setObjectName("FieldLabel")

        self.model_combo = QComboBox()
        self.model_combo.setEditable(True)
        self.model_combo.addItems(["gemini-3.5-flash-lite", "gemini-3.5-flash", "gemini-3.5-pro"])
        self.model_combo.setCurrentText(self.config.model)

        settings_layout.addWidget(model_label)
        settings_layout.addWidget(self.model_combo, 1)
        self.settings_panel.setVisible(False)
        layout.addWidget(self.settings_panel)

        # Prompt + controls row
        prompt_row = QHBoxLayout()
        prompt_row.setSpacing(6)
        self.prompt_input = QLineEdit()
        self.prompt_input.setFixedHeight(30)
        self.prompt_input.setPlaceholderText("Tell F.R.I.D.A.Y what to do...")
        self.prompt_input.returnPressed.connect(self._start_task)

        self.run_btn = QPushButton("Run")
        self.run_btn.setObjectName("RunBtn")
        self.run_btn.setFixedHeight(30)
        self.run_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.run_btn.clicked.connect(self._start_task)

        self.mic_btn = QPushButton("Mic")
        self.mic_btn.setFixedHeight(30)
        self.mic_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.mic_btn.setToolTip("Click to speak a command, click again to run it")
        self.mic_btn.clicked.connect(self._toggle_mic)

        self.pause_btn = QPushButton("Pause")
        self.pause_btn.setFixedHeight(30)
        self.pause_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.pause_btn.setVisible(False)
        self.pause_btn.clicked.connect(self._toggle_pause)

        self.stop_btn = QPushButton("Stop")
        self.stop_btn.setObjectName("StopBtn")
        self.stop_btn.setFixedHeight(30)
        self.stop_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.stop_btn.setVisible(False)
        self.stop_btn.clicked.connect(self._stop_task)

        prompt_row.addWidget(self.prompt_input, 1)
        prompt_row.addWidget(self.mic_btn)
        prompt_row.addWidget(self.run_btn)
        prompt_row.addWidget(self.pause_btn)
        prompt_row.addWidget(self.stop_btn)
        layout.addLayout(prompt_row)

        # Live action log (resizable)
        self.log_box = QPlainTextEdit()
        self.log_box.setReadOnly(True)
        self.log_box.setMinimumHeight(44)
        self.log_box.setPlaceholderText("Ready. Enter a command or click Mic.")
        layout.addWidget(self.log_box, 1)

        footer_row = QHBoxLayout()
        footer_row.setContentsMargins(0, 0, 0, 0)
        footer = QLabel("Drag to move  •  Top-left = emergency stop  •  Corner = resize")
        footer.setObjectName("FooterHint")
        size_grip = QSizeGrip(container)
        size_grip.setToolTip("Drag to resize")
        footer_row.addWidget(footer)
        footer_row.addStretch()
        footer_row.addWidget(size_grip, 0, Qt.AlignmentFlag.AlignBottom | Qt.AlignmentFlag.AlignRight)
        layout.addLayout(footer_row)

    def _position_bottom_right(self) -> None:
        screen = QApplication.primaryScreen()
        if not screen:
            return
        avail = screen.availableGeometry()
        x = avail.right() - self.width() - 20
        y = avail.bottom() - self.height() - 20
        self.move(x, y)

    def _toggle_settings(self) -> None:
        show = not self.settings_panel.isVisible()
        self.settings_panel.setVisible(show)
        self._fit_height_preserving_width()

    def _toggle_log(self) -> None:
        show = not self.log_box.isVisible()
        self.log_box.setVisible(show)
        self._fit_height_preserving_width()

    def _fit_height_preserving_width(self) -> None:
        current_width = self.width()
        hint_height = self.sizeHint().height()
        target_height = max(self.minimumHeight(), hint_height if not self.log_box.isVisible() else max(self.height(), hint_height))
        self.resize(current_width, target_height)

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

        api_key = self.config.api_key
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
