# Spec: Whistle Flow - Cross-Platform Push-To-Talk Dictation Engine

## Objective
Deliver a 100% local, sub-second voice dictation pill on **Windows and Linux** matching the fluid physics and visual polish of **Wispr Flow**:
1. **Fluid Push-To-Talk & Hands-Free Tap-To-Lock (<kbd>Ctrl + Space</kbd>):**
   - Hold <kbd>Ctrl + Space</kbd> for $> 300\text{ms}$ $\rightarrow$ speak $\rightarrow$ release to paste immediately.
   - Short tap <kbd>Ctrl + Space</kbd> ($< 300\text{ms}$) $\rightarrow$ locks into hands-free dictation mode (tap <kbd>Ctrl + Space</kbd> again to finish).
   - <kbd>F8</kbd> toggles hands-free recording; <kbd>Esc</kbd> cancels dictation at any time with a cancel sound cue.
2. **Sub-Second INT8 Transcription & Silence Trimming:**
   - Single-pass atomic `faster-whisper` (`tiny.en`, `int8`, `beam_size=1`) decoding on release.
   - Leading and trailing silence trimmed via dynamic RMS energy gating (`trim_silence`) to eliminate Whisper hallucinations and wasted compute.

---

## Tech Stack
- **Language & Runtime:** Python 3.10+ (Windows 10/11 & Linux Wayland/X11)
- **STT Engine:** `faster-whisper` (CTranslate2 INT8 vector quantization)
- **Audio Capture & Muting:** `sounddevice`, `numpy` (16 kHz mono float32); `pycaw` (Windows) and `pactl` (Linux PulseAudio/PipeWire) for muting background audio streams
- **Window & Graphics:**
  - Shared `PIL` (Pillow) 3x supersampled compositor + `rgba_to_bgra_premul()` premultiplied BGRA buffer
  - **Windows:** `tkinter` + Win32 `UpdateLayeredWindow` / GDI DIBSection (`LayeredSurface`)
  - **Linux:** `gi.repository.Gtk` (GTK 4.0) + `Gtk4LayerShell` (`Layer.OVERLAY`, `KeyboardMode.NONE`) + `cairo.ImageSurface` (`FORMAT_ARGB32`) (`GtkPillBackend`) with click-through input region and 1:1 global cursor drag tracking via Hyprland's UNIX socket (`cursorpos`)
- **Input, IPC & Paste:**
  - **Windows:** `keyboard` hook (`Ctrl+Space`, `F8`, `Esc`), `clip` + Win32 `keybd_event` (`Ctrl+V`), `CreateMutexW` single-instance lock
  - **Linux:** UNIX datagram socket (`$XDG_RUNTIME_DIR/whistle_flow.sock`) + CLI flags (`--press`, `--release`, `--toggle`, `--cancel`), automatic Hyprland `CTRL+Space` (`bind`/`bindr` + Lua `hl.bind` via `hyprctl eval`), `wl-copy`/`xclip` + `wtype`/`hyprctl`/`xdotool` text injection, `fcntl.flock` single-instance lock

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
4. All cross-platform smoke tests pass via `python -m unittest discover tests`.

