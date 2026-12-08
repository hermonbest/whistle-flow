# Architecture & Decisions

- **Language / Runtime:** Python 3.10+ on Windows 10/11 (`.venv\Scripts\python.exe`).
- **Verification Command:** `.venv\Scripts\python.exe -m unittest discover tests`
- **Main File:** `c:\dev\whistle-flow\whisper_flow.py` (keep all core app logic self-contained here, matching existing repo style).
- **Low-Level `Win + H` Hook:** Use a dedicated `WinHotKeyHook` class backed by `ctypes` `user32.SetWindowsHookExW(WH_KEYBOARD_LL=13, ...)` on a daemon message-pump thread. This avoids adding `pynput` as a new dependency and reliably swallows `Win + H` (`VK_LWIN`/`VK_RWIN` + `VK_H = 0x48`) before Windows Voice Typing launches.
- **Wake Detection (`WakeDetector` / helper functions):**
  - `normalize_wake_text(text)` + `contains_wake_phrase(text, phrase="start dictating")`.
  - Rolling 2.5s `np.float32` ring buffer at `SAMPLE_RATE = 16000`.
  - RMS speech gate (`-44.0 dB` default) + `_echo_guard_until` (`0.35s` after `play_click`).
- **Live Endpointing (`SilenceEndpointer`):**
  - Pure-Python/NumPy state machine tested independently of audio hardware.
  - States: `waiting_for_speech` (timeout `8.0s`) -> `speaking` -> `silence_hangover` (`1.5s` below `-44.0 dB` RMS -> triggers stop).
- **Thread Safety:**
  - Audio callbacks and worker threads communicate with `WisprPillApp` state via thread-safe flags/locks and `root.after(0, ...)` for any Tk/UI-thread actions if needed.
