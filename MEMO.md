# MEMO: Whistle Flow (Linux Wake Mode)

1. **What it is:** Cross-platform (Windows + Linux Wayland/Hyprland) ambient local voice dictation pill with always-listening wake mode (*"start dictating"*), push-to-talk, and instant paste.
2. **Who is it for:** Hermon (daily dictation on Linux/Hyprland and Windows).
3. **What it is not:** Not a cloud dictation service. Not re-adding Cohere Nano or Phonon engines. No custom wake-word UI settings in this pass.
4. **What does done look like:** On Linux with `Ctrl + Space`:
   - Hold `Ctrl + Space` (>= 300ms): push-to-talk, release to transcribe with `faster-whisper` and paste.
   - Quick tap `Ctrl + Space` (< 300ms): toggle always-listening wake mode using `cactus-compute` (`CactusWhistleEngine`) for *"start dictating"*, auto-dictate, pause to auto-paste, and auto-timeout after 1 minute idle.
   - `F8` toggles hands-free recording; `Esc` cancels or exits wake mode.
   - All smoke and wake-mode tests pass on Linux (including `test_cactus_whistle_engine_smoke`).
5. **What's the smallest version that proves it:** Install `cactus-compute` in Linux `.venv`, route Linux `Ctrl + Space` IPC through the same tap-to-wake / hold-to-PTT timing logic, add `--wake` CLI IPC command, update the startup banner for the current OS, and verify with unit tests.
6. **What features do I want in this:**
   - `cactus-compute` Whistle for wake detection (`"start dictating"`).
   - `faster-whisper` (`tiny.en` INT8) for dictation.
   - `Ctrl + Space` as the single primary hotkey on Linux (matching the Windows `Win + H` hold/tap feel).
