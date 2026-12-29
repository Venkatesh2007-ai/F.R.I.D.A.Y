"""Microphone recording and Gemini audio transcription for voice commands."""

from __future__ import annotations

import io
import threading
import wave
from typing import List, Optional

import numpy as np
import sounddevice as sd
from google import genai
from google.genai import types

TRANSCRIBE_PROMPT = (
    "Transcribe the user's spoken desktop command verbatim as a single clean sentence. "
    "Do NOT include timestamps (like 00:00) or labels. "
    "If there is no clear speech, return exactly NONE."
)

MIN_AUDIO_SECONDS = 0.25
SILENCE_RMS_THRESHOLD = 40.0


def encode_pcm_to_wav(frames: np.ndarray, sample_rate: int = 16000) -> bytes:
    """Encode a 1D or 2D int16 numpy array into mono PCM WAV bytes."""
    if frames.size == 0:
        return b""
    pcm = np.asarray(frames, dtype=np.int16)
    buf = io.BytesIO()
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)  # 16-bit PCM
        wf.setframerate(sample_rate)
        wf.writeframes(pcm.tobytes())
    return buf.getvalue()


class VoiceRecorder:
    """Non-blocking microphone recorder backed by sounddevice."""

    def __init__(self, sample_rate: int = 16000) -> None:
        self.sample_rate = sample_rate
        self._lock = threading.Lock()
        self._chunks: List[np.ndarray] = []
        self._stream: Optional[sd.InputStream] = None

    @property
    def is_recording(self) -> bool:
        return self._stream is not None

    def start(self) -> None:
        """Start capturing mono audio from the default microphone."""
        with self._lock:
            self._chunks = []
        stream: Optional[sd.InputStream] = None
        try:
            try:
                stream = sd.InputStream(
                    samplerate=self.sample_rate,
                    channels=1,
                    dtype="int16",
                    callback=self._audio_callback,
                )
            except sd.PortAudioError:
                info = sd.query_devices(kind="input")
                fallback_rate = int(info.get("default_samplerate", 44100))
                self.sample_rate = fallback_rate
                stream = sd.InputStream(
                    samplerate=self.sample_rate,
                    channels=1,
                    dtype="int16",
                    callback=self._audio_callback,
                )
            stream.start()
            self._stream = stream
        except Exception:
            if stream is not None:
                stream.close()
            self._stream = None
            raise

    def _audio_callback(self, indata: np.ndarray, frames: int, time_info, status) -> None:  # noqa: ANN001, ARG002
        with self._lock:
            self._chunks.append(indata.copy())

    def stop(self) -> bytes:
        """Stop recording and return WAV-encoded audio bytes."""
        if self._stream is not None:
            self._stream.stop()
            self._stream.close()
            self._stream = None

        with self._lock:
            if not self._chunks:
                return b""
            combined = np.concatenate(self._chunks, axis=0)
            self._chunks = []

        if combined.shape[0] < int(self.sample_rate * MIN_AUDIO_SECONDS):
            return b""
        rms = float(np.sqrt(np.mean(combined.astype(np.float32) ** 2)))
        if rms < SILENCE_RMS_THRESHOLD:
            return b""

        return encode_pcm_to_wav(combined, sample_rate=self.sample_rate)


def transcribe_audio(wav_bytes: bytes, api_key: str, model: str) -> str:
    """Transcribe WAV audio bytes into a text command using Gemini."""
    if not wav_bytes:
        return ""
    if not api_key:
        raise ValueError("Missing GEMINI_API_KEY. Set it in .env or the Settings field.")

    client = genai.Client(api_key=api_key)
    response = client.models.generate_content(
        model=model,
        contents=[
            types.Part.from_bytes(data=wav_bytes, mime_type="audio/wav"),
            TRANSCRIBE_PROMPT,
        ],
        config=types.GenerateContentConfig(temperature=0.0),
    )
    text = (getattr(response, "text", None) or "").strip()
    if not text or text.upper() == "NONE" or text in {"00:00", "[silence]", "(silence)"}:
        return ""
    return text
