# Spec: Whistle Flow - Cross-Platform Push-To-Talk & Wake-Mode Dictation Engine

## Objective
Deliver a 100% local, sub-second voice dictation pill on **Windows and Linux** matching the fluid physics and visual polish of **Wispr Flow**:
1. **Fluid Push-To-Talk & Hands-Free Tap-To-Lock (<kbd>Ctrl + Space</kbd>):**
   - Hold <kbd>Ctrl + Space</kbd> for $> 300\text{ms}$ $\rightarrow$ speak $\rightarrow$ release to paste immediately.
   - Short tap <kbd>Ctrl + Space</kbd> ($< 300\text{ms}$) $\rightarrow$ locks into hands-free dictation mode (tap <kbd>Ctrl + Space</kbd> again to finish).
   - <kbd>F8</kbd> toggles hands-free recording; <kbd>Esc</kbd> cancels dictation at any time with a cancel sound cue.
2. **Always-Listening Wake Mode (Windows <kbd>Win + H</kbd>):**
   - Low-level keyboard hook intercepts and suppresses <kbd>Win + H</kbd>.
   - Tap to toggle wake mode (*"start dictating"* via `Cactus Whistle` with `faster-whisper` fallback); hold to push-to-talk.
   - 1-minute inactivity auto-timeout turns wake mode off cleanly.
3. **Sub-Second INT8 Transcription, Streaming Chunks & Silence Trimming:**
   - Pause-chunk streaming `faster-whisper` (`tiny.en`, `int8`, `beam_size=1`) overlaps inference with pauses during speech.
   - Leading and trailing silence trimmed via adaptive RMS energy gating (`trim_silence`).
4. **5-Minute Idle Auto-Hide:**
   - Hides transparently with empty input region on Wayland after 300s idle; wakes instantly on <kbd>Ctrl + Space</kbd> or PTT.

---

## Tech Stack
- **Language & Runtime:** Python 3.10+ (Windows 10/11 & Linux Wayland/X11)
- **STT & Wake Engines:** `faster-whisper` (CTranslate2 INT8), `cactus-compute` (Cactus Whistle wake detection)
- **Audio Capture & Muting:** `sounddevice`, `numpy` (16 kHz mono float32); `pycaw` (Windows) and `pactl` (Linux PulseAudio/PipeWire)
- **Window & Graphics:**
  - Cached 60+ FPS premultiplied BGRA compositor (`compose_bgra`) + shared `PIL` (Pillow) compositor
  - **Windows:** `tkinter` + Win32 `UpdateLayeredWindow` / GDI DIBSection (`LayeredSurface`)
  - **Linux:** `gi.repository.Gtk` (GTK 4.0) + `Gtk4LayerShell` (`Layer.OVERLAY`, `KeyboardMode.NONE`) + `cairo.ImageSurface` (`FORMAT_ARGB32`) (`GtkPillBackend`) with click-through input region and 1:1 global cursor drag tracking via Hyprland's UNIX socket (`cursorpos`)
- **Input, IPC & Paste:**
  - **Windows:** `keyboard` hook (`Ctrl+Space`, `F8`, `Esc`) + `WinHotKeyHook` (`Win+H`), fast Win32 clipboard API + `keybd_event` (`Ctrl+V`), `CreateMutexW` single-instance lock
  - **Linux:** UNIX datagram socket (`$XDG_RUNTIME_DIR/whistle_flow.sock`) + CLI flags (`--press`, `--release`, `--toggle`, `--cancel`), automatic Hyprland `CTRL+Space` (`bind`/`bindr` + Lua `hl.bind` via `hyprctl eval`), `wl-copy`/`xclip` + `wtype`/`hyprctl`/`xdotool`, `fcntl.flock` single-instance lock

---

## Commands
- **Run Application (Linux):** `.venv/bin/python whisper_flow.py`
- **Run Application (Windows):** `python whisper_flow.py` (or `wscript run_pill.vbs`)
- **Configure Permanent Autostart:** `python setup_autostart.py`
- **Run Verification Suite:** `python -m unittest discover tests`

---

## Success Criteria
1. Holding <kbd>Ctrl + Space</kbd> ($> 300\text{ms}$) records; releasing immediately stops, transcribes, and pastes.
2. Tapping <kbd>Ctrl + Space</kbd> ($< 300\text{ms}$) locks hands-free recording; tapping <kbd>Ctrl + Space</kbd> again finishes and pastes.
3. Identical per-pixel alpha visuals, soft shadow, aurora glow, and 21-bar waveform on both Windows and Linux.
4. All cross-platform smoke and wake-mode tests pass via `python -m unittest discover tests`.
