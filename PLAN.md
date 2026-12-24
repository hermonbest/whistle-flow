# Vertical-Slice Implementation Plan

- [x] **Slice 1: Cohere Default Engine & PTT State Guard**
  - Update `config.json` and `load_config()` default `engine` to `"cohere"`.
  - Fix `PttController` / `start_recording()` so `is_recording` cannot get stuck `True` when `is_transcribing` is active.
  - Add unit tests in `tests/test_smoke.py` (testing `load_config` default and `PttController` guard without mutating real `config.json`).

- [x] **Slice 2: Low-Level `Win + H` Hook & Wake Mode Toggle**
  - Implement `WinHotKeyHook` (`WH_KEYBOARD_LL` via `ctypes`) to intercept and suppress `Win + H`.
  - Add `toggle_wake_mode()` / `set_wake_mode(enabled)` on `WisprPillApp` (and clean hook shutdown in `on_close`).
  - Unit test `WinHotKeyHook` key-matching/suppression logic and wake mode toggle state.

- [x] **Slice 3: Continuous Audio Ring Buffer & `faster-whisper` Wake Detector**
  - Add `contains_wake_phrase()` and `AudioRingBuffer` helpers.
  - Add continuous `sd.InputStream` management when wake mode is ON, with echo-guard cooldown and RMS speech gating before running `self.model` (`tiny.en`).
  - Unit test wake phrase normalization/matching and ring buffer / RMS gating.

- [x] **Slice 4: Post-Wake Dictation, Live Silence Endpointer & Auto-Paste**
  - Implement `SilenceEndpointer` (speech onset detection, 1.5s silence hangover, 8s no-speech timeout).
  - Wire wake phrase detection -> `start_recording(wake_triggered=True)` -> live endpointing -> `stop_and_paste()` using `CohereTranscribeEngine` -> return to wake listening.
  - Unit test `SilenceEndpointer` transitions and post-wake flow.

- [x] **Slice 5: 1-Minute Inactivity Timeout & Subtle Pill UI Indicator**
  - Add 60-second inactivity check in `WisprPillApp.tick()` (or timer) that auto-disables wake mode, closes stream, plays `"cancel"`, and shows `"WAKE MODE OFF"`.
  - Add subtle breathing teal/cyan idle glow when wake mode is active and `"LISTENING..."` toast on enable.
  - Unit test 60s inactivity expiration and UI signature/state updates.
