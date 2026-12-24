# Research Summary: Always-Listening Wake Mode

## Existing Codebase (`C:\dev\whistle-flow`)
- **`whisper_flow.py`** (1,227 lines):
  - `CohereTranscribeEngine` (lines 328–379): Lazy-loaded offline Hugging Face `CohereLabs/cohere-transcribe-2.0-nano` (`AutoModelForSpeechSeq2Seq`, dynamic INT8 quantization). Takes ~9.7s to load and ~500 ms for 3s speech (`benchmark_results.json`), ~1.9 GB RSS.
  - `faster-whisper` `tiny.en` INT8 (`self.model`): Already loaded at startup in `WisprPillApp.warmup()` (~0.35s load, ~80 MB RSS, ~430 ms per 1s audio).
  - `WisprPillApp` (lines 635–1209): Per-pixel-alpha Win32 layered floating pill (`70x26` idle, `190x46` active), `PttController` (`Ctrl+Space` hold/tap), `F8` toggle, `Esc` cancel, `Ctrl+Shift+Space`/`F9` engine cycle, `AudioMuter` (`pycaw`), clipboard + `Ctrl+V` paste.
  - `config.json`: Currently sets `"engine": "phonon"`.
- **`tests/test_smoke.py`** (183 lines): `unittest` suite (`python -m unittest discover tests`). Note: `test_config_management` mutates real `config.json`, and `PttController` was duplicated in the test file.

## Technical Risks & Mitigations
1. **`Win + H` Windows 11 Conflict:** Windows 10/11 reserves `Win + H` for built-in Voice Typing. Standard hotkeys can let Windows steal the chord.
   - *Mitigation:* Use a low-level Windows keyboard hook (`WH_KEYBOARD_LL` via `ctypes` `user32.SetWindowsHookExW` or `keyboard` hook suppression) to swallow `Win + H` before the OS shell processes it, with `ctypes` requiring zero new dependencies.
2. **Echo / Self-Triggering:** `play_click()` plays synthesized chimes via `sounddevice.play()`.
   - *Mitigation:* Record a short mute/cooldown timestamp (`_echo_guard_until`) whenever `play_click()` runs so the wake detector ignores ~350 ms of playback echo.
3. **Hands-Free End-of-Speech Detection:** Currently only offline `trim_silence()` exists.
   - *Mitigation:* Implement a live RMS energy endpointer (`SilenceEndpointer`) that waits for speech onset, then triggers stop-and-paste after ~1.5s of continuous silence (or stops after an 8s no-speech timeout).
4. **CPU Usage During Always-Listening:** Running `faster-whisper` continuously on silence wastes CPU.
   - *Mitigation:* Gate wake inference behind an RMS energy check on the rolling audio buffer so `tiny.en` only runs when speech-level audio is present.
