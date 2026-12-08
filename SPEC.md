# Spec: Whistle Flow — Cohere Default & Always-Listening Wake Mode

## Objective
Add a hands-free always-listening wake mode to `whisper_flow.py` using `Cohere Transcribe 2 Nano` (`cohere`) as the main dictation model, while keeping the existing floating pill UI and push-to-talk workflow intact.

## Requirements & Acceptance Criteria
1. **Cohere Main Engine:**
   - Default engine in `config.json` and `load_config()` is `"cohere"` (`CohereLabs/cohere-transcribe-2.0-nano`, `cohere_mode: "clean"`, `cohere_int8: true`).
   - Preload `CohereTranscribeEngine` in a background thread on startup when `engine == "cohere"`.
   - Preserve existing `whisper` and `phonon` engines and cycling (`Ctrl+Shift+Space`, `F9`, double-click).
2. **`Win + H` Shortcut:**
   - Pressing `Win + H` toggles always-listening wake mode ON/OFF.
   - Intercept and suppress `Win + H` at the low-level Windows keyboard hook layer so Windows Voice Typing does not open.
   - `Esc` cancels active recording (and if in wake-dictation, returns to wake listening; or if idle in wake mode, leaves wake mode or cancels cleanly).
3. **Wake Phrase Detection (`faster-whisper` `tiny.en`):**
   - While always-listening mode is ON and not currently dictating/transcribing, capture 16 kHz mono audio into a rolling buffer (~2.5s window).
   - Skip inference on silence (RMS below speech threshold) and during click-sound cooldowns.
   - Transcribe speech windows with `faster-whisper` (`tiny.en`, INT8) and detect the wake phrase `"start dictating"` (case-insensitive, punctuation-insensitive).
4. **Post-Wake Dictation & Auto-Paste:**
   - When `"start dictating"` is detected, play `"start"` click, mute other audio, expand the pill with the live waveform, and capture dictation audio.
   - Automatically stop recording and paste when the user finishes speaking (~1.5s continuous silence after speech onset, or 8s no-speech timeout).
   - Transcribe the recorded speech with `CohereTranscribeEngine` (falling back to `faster-whisper` if Cohere fails), paste into the active window, play `"stop"` click, unmute other audio, and return to always-listening mode.
5. **1-Minute Inactivity Auto-Timeout:**
   - Track last wake activity (toggled ON, wake phrase detected, or dictation finished).
   - Automatically turn OFF always-listening mode after 60 seconds of inactivity, close the continuous mic stream, play `"cancel"` click, and show `"WAKE MODE OFF"` toast.
6. **Pill UI Preservation:**
   - Keep existing pill size, animations, PTT (`Ctrl+Space`), tap-to-lock, `F8`, and drag/click behavior unchanged.
   - Show a subtle breathing teal/cyan ring glow on the idle pill while always-listening mode is active, plus brief `"LISTENING..."` / `"WAKE MODE OFF"` toasts.

## Out of Scope
- Custom user-configurable wake phrases in UI.
- Cloud/remote wake-word or STT services.
- Changing existing PTT (`Ctrl+Space`, `F8`) or `Phonon` streaming behavior.
