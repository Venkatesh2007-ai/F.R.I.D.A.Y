# F.R.I.D.A.Y (Desktop Computer-Use Agent)

A lightweight, real-time desktop computer-use agent built with **PySide6-Essentials**, **mss**, **pyautogui**, **sounddevice**, and the **Google Gemini API (`google-genai`)**.

## Features
- **Screen Vision (`mss` + `Pillow`)**: Captures your primary monitor into an in-memory JPEG buffer with a subtle `[0..1000]` coordinate grid overlay for accurate UI targeting.
- **Voice Commanding (`sounddevice` + `numpy` + Gemini)**: Click **Mic** to speak a command (with automatic device sample-rate fallback and silence/noise filtering) and click **Stop Mic** to transcribe via Gemini and run automatically.
- **Structured Desktop Actions (`pydantic` + `pyautogui`)**: Executes `click`, `double_click`, `right_click`, `move`, `type`, `press_key`, `hotkey`, `scroll`, `wait`, and `focus_window` using resolution-independent normalized `[0..1000]` coordinates.
- **Resilient Agent Loop**: Uses `gemini-3.5-flash-lite` by default (configurable in `.env` or Settings) with automatic exponential-backoff retries on transient `503` / `429` API errors.
- **Portable Floating HUD (`PySide6-Essentials`)**: Compact, draggable, resizable always-on-top dark HUD with a corner resize grip, collapsible **Log** and **Settings** panels, step counter, visual click-target ring overlay, and **Pause / Resume / Stop** controls.
- **Safety & Privacy**:
  - Move your mouse to the **top-left corner** of the screen at any time to trigger `pyautogui`'s emergency failsafe.
  - Screenshots, audio recordings, and logs are held **only in RAM** and never written to disk; only `GEMINI_API_KEY` and `FRIDAY_MODEL` are stored in `.env`.

## Project Structure
```text
F.R.I.D.A.Y/
├── main.py                  # Entry point launching FridayHUD
├── run_friday.bat           # Double-click launcher
├── requirements.txt         # Python dependencies
├── .env.example             # Environment variable template
├── friday/
│   ├── config.py            # FridayConfig (API key, model, capture & retry settings)
│   ├── models.py            # Pydantic ActionType & AgentAction schemas
│   ├── screen.py            # mss screen capture, coordinate grid & JPEG encoding
│   ├── executor.py          # pyautogui mouse/keyboard execution & coordinate mapping
│   ├── voice.py             # VoiceRecorder & Gemini audio transcription
│   ├── agent.py             # FridayAgent vision-action loop with 503/429 retry
│   └── ui.py                # FridayHUD & PointerRingOverlay
└── tests/
    └── test_models_and_executor.py
```

## Setup
1. Create and activate a virtual environment (if not already set up):
   ```powershell
   python -m venv .venv
   .\.venv\Scripts\Activate.ps1
   ```
2. Install dependencies:
   ```powershell
   pip install -r requirements.txt
   ```
3. **Add your Gemini API key**:
   - Get a Gemini API key from [Google AI Studio](https://aistudio.google.com/apikey).
   - Copy `.env.example` to `.env` and paste your key into `GEMINI_API_KEY` (never commit `.env` to Git):
   ```powershell
   Copy-Item .env.example .env
   ```
   ```env
   GEMINI_API_KEY=your_gemini_api_key_here
   FRIDAY_MODEL=gemini-3.5-flash-lite
   ```

## How to Run
### Option 1: Double-click launcher (easiest)
Double-click `run_friday.bat` in the project folder.

### Option 2: Quick Launch from PowerShell (using `.venv`)
From the `F.R.I.D.A.Y` project folder in PowerShell:
```powershell
.\.venv\Scripts\python.exe main.py
```

Or activate the virtual environment first:
```powershell
.\.venv\Scripts\Activate.ps1
python main.py
```

### Using the Floating HUD
1. **Configure API Key & Model**:
   - Add `GEMINI_API_KEY` in `.env` before launching, and optionally click **Settings** in the HUD to pick a model (`gemini-3.5-flash-lite`, `gemini-3.5-flash`, or `gemini-3.5-pro`).
2. **Give a Command**:
   - **Text mode**: Type a goal in the prompt bar and press `Enter` or click **Run**.
   - **Voice mode**: Click **Mic** (badge shows `Listening...`), speak your command, then click **Stop Mic** to transcribe and run it automatically.
3. **Resize, Control & Abort**:
   - Drag the header to move the HUD, drag the bottom-right corner grip to resize it, or click **Log** / **Settings** to collapse or expand panels.
   - Click **Pause** / **Resume** or **Stop** in the HUD at any time.
   - Emergency failsafe: move your mouse to the **top-left corner** of the screen.

## Running Tests
```powershell
.\.venv\Scripts\python.exe -m pytest -v
```
