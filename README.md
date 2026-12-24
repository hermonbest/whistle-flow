# 🎙️ Whistle Flow

[![Platform](https://img.shields.io/badge/platform-Windows%2010%2F11%20%7C%20Linux%20(Wayland%20%26%20X11)-0078D4?style=flat-square)](#)
[![Engine](https://img.shields.io/badge/STT-faster--whisper%20INT8-10B981?style=flat-square)](#)
[![Latency](https://img.shields.io/badge/latency-~500ms%20(100%25%20Offline)-F59E0B?style=flat-square)](#)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg?style=flat-square)](LICENSE)

An ambient, lightweight, ultra-fast local voice dictation pill for **Windows and Linux** — inspired by the design and fluid physics of **Wispr Flow**, powered 100% on-device with **INT8 Vector Acceleration** (`faster-whisper` via CTranslate2).

Speak into any application on your machine and have your words transcribed and pasted into your active text box in **under half a second** after releasing <kbd>Ctrl</kbd> + <kbd>Space</kbd> — with **zero cloud dependencies**, **zero subscription fees**, and **zero focus loss**.

---

## ✨ Key Features

- **Ambient Per-Pixel Alpha Capsule UI:** Floating capsule with soft Gaussian drop shadows and outer aurora glow — rendered via Win32 `UpdateLayeredWindow` (GDI DIBSection) on Windows and **GTK4 + `Gtk4LayerShell` (`Layer.OVERLAY`) + Cairo (`FORMAT_ARGB32`)** on Linux Wayland.
- **Always On Top, Never Steals Focus:**
  - **Windows:** Uses `WS_EX_LAYERED | WS_EX_TOOLWINDOW | WS_EX_NOACTIVATE` with periodic `HWND_TOPMOST` enforcement.
  - **Linux (Wayland / Hyprland):** Runs directly on the compositor's `wlr-layer-shell` **`OVERLAY` layer** with `KeyboardMode.NONE` — floating above fullscreen apps without ever being tiled or pulling keyboard focus away from your editor, terminal, or browser.
- **Push-To-Talk, Tap-To-Lock & Wake Mode:**
  - **Hold** <kbd>Ctrl</kbd> + <kbd>Space</kbd> ($> 300\text{ms}$) to talk; release to transcribe and paste immediately.
  - **Quick Tap** <kbd>Ctrl</kbd> + <kbd>Space</kbd> ($< 300\text{ms}$) to lock into hands-free dictation mode; tap <kbd>Ctrl</kbd> + <kbd>Space</kbd> again to finish.
  - **Wake Mode (Windows <kbd>Win</kbd> + <kbd>H</kbd>):** Tap <kbd>Win</kbd> + <kbd>H</kbd> and say *"start dictating"* (uses Cactus Whistle 16.9 MB for wake detection), or hold <kbd>Win</kbd> + <kbd>H</kbd> to push-to-talk.
- **60+ FPS Cached BGRA Renderer & 5-Minute Auto-Hide:** Pre-allocated numpy compositing with cached pill/glow masks, lazy STT loading, pause-chunk streaming transcription, and transparent idle auto-hide after 5 minutes.
- **1:1 Smooth Cursor Dragging:** Reposition the pill anywhere on screen. On Windows it tracks global Win32 `GetCursorPos`; on Wayland/Hyprland it queries global compositor cursor coordinates (`cursorpos` in `~0.04 ms`) to eliminate surface-relative feedback jitter.
- **Automatic Background Audio Muting:** Automatically mutes background music and media streams (Spotify, YouTube, Discord, browsers) while recording via `pycaw` (Windows) or `pactl` (Linux PulseAudio/PipeWire), restoring volume the instant recording stops or is cancelled.
- **Hardware INT8 Vector Acceleration:** Uses AVX-512 VNNI / AVX2 integer instructions via `faster-whisper` (`tiny.en`, `int8`) to decode speech in **`~500 ms`** on standard laptop CPUs.
- **Dynamic RMS Silence Trimming:** Adaptive energy-based silence gating trims leading and trailing dead air before inference to prevent Whisper hallucinations and keep latency ultra-low.
- **Spring-Damper Physics & 21-Bar Aurora Waveform:** Smoothly expands from a compact idle pill ($70 \times 26\text{px}$) to an active dictation bar ($190 \times 46\text{px}$) with a 21-bar multi-harmonic waveform and processing aurora sweep.
- **Subtle Tactile Audio Cues:** Soft, low-volume exponential-decay tactile clicks synthesized in memory (`winsound` on Windows).
- **100% Offline & Private:** Voice audio never leaves your RAM.

---

## 🖥️ Cross-Platform Subsystem Matrix

| Subsystem | Windows 10 / 11 (`IS_WIN = True`) | Linux Wayland / X11 (`IS_WIN = False`) |
| :--- | :--- | :--- |
| **Overlay Window** | Win32 `UpdateLayeredWindow` (`LayeredSurface`) | GTK4 + `Gtk4LayerShell` (`Layer.OVERLAY`) + Cairo (`GtkPillBackend`) |
| **Fullscreen Z-Order** | `SetWindowPos(..., HWND_TOPMOST, SWP_NOACTIVATE)` | Wayland `zwlr_layer_shell_v1` `Layer.OVERLAY` + `KeyboardMode.NONE` |
| **1:1 Drag Tracking** | Win32 `GetCursorPos` | Hyprland UNIX socket `cursorpos` (`0.04ms`) with surface fallback |
| **Global Hotkeys** | `keyboard` hook (<kbd>Ctrl+Space</kbd>, <kbd>F8</kbd>, <kbd>Esc</kbd>) + low-level <kbd>Win+H</kbd> wake hook | `AF_UNIX` datagram IPC (`whistle_flow.sock`) + auto Hyprland `bind`/`bindr` |
| **Background Audio Mute** | `pycaw` (`ISimpleAudioVolume` per session) | `pactl` (`list sink-inputs` / `set-sink-input-mute` per stream) |
| **Clipboard & Auto-Paste** | Fast Win32 clipboard API (`clip` fallback) + `keybd_event` (<kbd>Ctrl+V</kbd>) | `wl-copy` / `xclip` / `xsel` + `wtype` / `hyprctl send_key_state` / `xdotool` |
| **Single-Instance Lock** | Named Win32 Mutex (`WhistleFlowSingleInstanceMutex`) | `fcntl.flock` on `$XDG_RUNTIME_DIR/whistle_flow.lock` |
| **Boot Autostart** | `HKCU\...\Run` Registry + `shell:startup` VBS | XDG Desktop Entry (`~/.config/autostart/whistle-flow.desktop`) |

---

## 🏗️ Architecture

```text
User Voice (16 kHz) ──→ sounddevice (InputStream)
                               │
               ┌───────────────┴───────────────┐
               ▼                               ▼
       21-Bar Aurora Wave              Audio Buffer (FIFO)
     (3x Supersampled RGBA)                    │
               │                               ▼
               ▼                     RMS Energy Silence Gating
  Premultiplied BGRA Surface                   │
  ├─ Windows: Win32 UpdateLayeredWindow        ▼
  └─ Linux:   GTK4 LayerShell + Cairo   faster-whisper (INT8)
              (Wayland Layer.OVERLAY)  (AVX-512 VNNI / AVX2)
                                               │
                                               ▼
                                      Instant Auto-Paste
                              ├─ Windows: clip + Win32 Ctrl+V
                              └─ Linux:   wl-copy/xclip + wtype/hyprctl/xdotool
```

---

## ⚡ Why Is It So Fast?

Whistle Flow went through three generational performance evolutions to reach sub-second speeds on standard laptop CPUs:

| Evolution Phase | Sentence Latency (15s Audio) | Primary Bottleneck Solved |
| :--- | :--- | :--- |
| **Phase 1: Naive Streaming + Cloud Checks** | ~27.0 seconds | Hugging Face network metadata checks (15–20s) and thread mutex contention |
| **Phase 2: Offline Single-Pass (FP32 Whisper)** | ~7.1 seconds | Cut background queue overhead; ran 100% locally on CPU |
| **Phase 3: INT8 Vector Acceleration (Current)** | **~0.5 seconds** | **13× speedup** using AVX-512 VNNI / AVX2 8-bit integer instructions |

1. **Hardware INT8 Quantization:** Using `faster-whisper` (CTranslate2), neural weights are quantized to 8-bit integers (`int8`), slashing decode time on a 15-second utterance from ~7,000ms down to **~500ms**.
2. **Single-Pass Atomic Decode:** Streaming speech in small chunks on a CPU forces transformer attention layers to re-evaluate prior tokens repeatedly ($O(N^2)$ work). Instead, Whistle Flow uses nearly **0% CPU** while you speak — buffering raw audio and driving the 60 FPS visualizer — and executes a single atomic pass with RMS silence trimming the moment you release <kbd>Ctrl</kbd> + <kbd>Space</kbd>.
3. **Local-First Model Caching:** `WhisperModel("tiny.en", compute_type="int8", local_files_only=True)` loads directly from local disk cache in ~150ms without making network requests (downloading automatically only once on first install).

---

## 🚀 Quick Start Guide

### 🐧 Linux Installation (Wayland / Hyprland / X11)

#### 1. System Prerequisites
Install Python 3.10+, GTK4, `gtk4-layer-shell`, Cairo bindings, PortAudio, and Wayland/X11 clipboard + typing utilities:

```bash
# Arch Linux / Omarchy
sudo pacman -S --needed python-gobject python-cairo gtk4 gtk4-layer-shell portaudio wl-clipboard wtype libpulse

# Ubuntu / Debian
sudo apt install -y python3-gi python3-gi-cairo gir1.2-gtk-4.0 libgtk4-layer-shell0 libportaudio2 wl-clipboard wtype pulseaudio-utils

# Fedora
sudo dnf install -y python3-gobject python3-cairo gtk4 gtk4-layer-shell portaudio wl-clipboard wtype pulseaudio-utils
```

#### 2. Clone & Install Python Dependencies
Create a virtual environment with `--system-site-packages` (so Python can access system `gi` / GTK4 / Cairo bindings) and install the requirements:

```bash
git clone https://github.com/hermonbest/whistle-flow.git
cd whistle-flow
python3 -m venv --system-site-packages .venv
.venv/bin/pip install -r requirements.txt
```

#### 3. Launch Whistle Flow
```bash
.venv/bin/python whisper_flow.py
```

- **Hyprland Users (Automatic Setup):** Whistle Flow automatically registers <kbd>Ctrl</kbd> + <kbd>Space</kbd> (press & release) and <kbd>F8</kbd> at startup (supporting both standard `hyprctl keyword` and Hyprland 0.56+ Lua `hl.bind` via `hyprctl eval`).
- **GNOME / KDE / Sway / i3 / Custom WMs:** Bind your desktop shortcuts to signal the running pill over its sub-millisecond UNIX datagram socket (`$XDG_RUNTIME_DIR/whistle_flow.sock`):
  - **Press (<kbd>Ctrl+Space</kbd> down):** `/path/to/.venv/bin/python /path/to/whisper_flow.py --press`
  - **Release (<kbd>Ctrl+Space</kbd> up):** `/path/to/.venv/bin/python /path/to/whisper_flow.py --release`
  - **Toggle (<kbd>Ctrl+Space</kbd> or <kbd>F8</kbd>):** `/path/to/.venv/bin/python /path/to/whisper_flow.py --toggle`
  - **Cancel (<kbd>Esc</kbd>):** `/path/to/.venv/bin/python /path/to/whisper_flow.py --cancel`

#### 4. Enable Autostart on Login (Linux)
```bash
.venv/bin/python setup_autostart.py
```
Creates `~/.config/autostart/whistle-flow.desktop`. An `fcntl.flock` lock on `$XDG_RUNTIME_DIR/whistle_flow.lock` ensures only one instance ever runs.

---

### 🪟 Windows Installation (Windows 10 / 11)

#### 1. Prerequisites
- Windows 10 or Windows 11
- Python 3.10+
- Working microphone

#### 2. Clone & Install Python Dependencies
```powershell
git clone https://github.com/hermonbest/whistle-flow.git
cd whistle-flow
pip install -r requirements.txt
```
*(Note: Windows-specific packages `keyboard` and `pycaw` are installed automatically via environment markers in `requirements.txt`.)*

#### 3. Launch Whistle Flow
Run interactively from a terminal:
```powershell
python whisper_flow.py
```
Or launch silently in the background (no console window):
```cmd
wscript run_pill.vbs
```

#### 4. Enable Autostart on Boot (Windows)
```powershell
python setup_autostart.py
```
*(Or double-click `install_startup.bat` in File Explorer.)*

This automatically locates `pythonw.exe`, updates `run_pill.vbs` with your exact paths, and registers Whistle Flow in both `HKCU\Software\Microsoft\Windows\CurrentVersion\Run` and the Windows `shell:startup` folder.

---

## ⌨️ Controls & Shortcuts

| Action | Shortcut / Gesture | Behavior |
| :--- | :--- | :--- |
| **Push-To-Talk** | Hold <kbd>Ctrl</kbd> + <kbd>Space</kbd> ($> 300\text{ms}$) | Speak while holding; release to immediately transcribe and paste |
| **Hands-Free Lock** | Tap <kbd>Ctrl</kbd> + <kbd>Space</kbd> ($< 300\text{ms}$) | Quick tap locks recording on; tap <kbd>Ctrl</kbd> + <kbd>Space</kbd> again to finish and paste |
| **Wake Mode (Windows)** | <kbd>Win</kbd> + <kbd>H</kbd> | Tap to toggle always-listening wake mode (*"start dictating"*); hold to push-to-talk |
| **Fallback Toggle** | <kbd>F8</kbd> | Toggle hands-free recording on or off |
| **Click / Reposition** | Left-Click / Drag Pill | Click pill to toggle recording; drag anywhere on screen to reposition |
| **Cancel Recording** | <kbd>Esc</kbd> | Discard current recording immediately without pasting (or exit wake mode if idle) |
| **Exit Application** | Right-Click on Pill | Cleanly shut down the floating pill |

---

## 🧪 Verification & Testing

### 1. Live Dictation Walkthrough
1. Start Whistle Flow (`.venv/bin/python whisper_flow.py` on Linux or `python whisper_flow.py` on Windows). The compact dark capsule appears near the bottom center of your display.
2. Focus any text input (code editor, terminal, browser, Slack, or Discord).
3. **Hold <kbd>Ctrl</kbd> + <kbd>Space</kbd>**, speak a sentence (*"Testing Whistle Flow local dictation"*), and **release <kbd>Ctrl</kbd> + <kbd>Space</kbd>**.
4. The pill flashes green and pastes the transcribed sentence into your active window in `~0.5s`.

### 2. Automated Smoke Test Suite
Run the cross-platform unit and integration test suite:

```bash
# Linux
.venv/bin/python -m unittest discover tests

# Windows
python -m unittest discover tests
```

The 9-test verification suite covers:
- `faster-whisper` (`tiny.en`, `int8`) model load and sub-second inference latency.
- Premultiplied BGRA surface conversion (`rgba_to_bgra_premul`) shared by Win32 GDI and Linux Cairo.
- Push-To-Talk ($> 300\text{ms}$) vs Tap-To-Lock ($< 300\text{ms}$) state transitions.
- Dynamic RMS leading/trailing silence trimming (`trim_silence`) and full tail preservation.
- Background audio muter (`AudioMuter`) mute/unmute lifecycle.
- Linux `AF_UNIX` datagram IPC roundtrip (`--press`, `--release`, `--toggle`, `--cancel`) and XDG `.desktop` autostart generation.

---

## 🛠️ Troubleshooting

- **Linux: `ModuleNotFoundError: No module named 'gi'`**
  Ensure your virtual environment was created with `--system-site-packages` (`python3 -m venv --system-site-packages .venv`) and `python-gobject` + `python-cairo` are installed via your system package manager.
- **Linux (Wayland): Pill gets tiled or covered by fullscreen windows**
  Ensure `gtk4-layer-shell` (`libgtk4-layer-shell.so.0`) is installed. Whistle Flow uses `Gtk4LayerShell` on `Layer.OVERLAY` so the pill floats above fullscreen surfaces without tiling.
- **Linux: Text is copied to clipboard but not automatically pasted**
  Install `wtype` and `wl-clipboard` on Wayland (`sudo pacman -S wtype wl-clipboard` or `sudo apt install wtype wl-clipboard`), or `xdotool` and `xclip` on X11.
- **First launch takes a few seconds**
  On the very first run, `faster-whisper` downloads the ~75 MB `tiny.en` model into your local Hugging Face cache. Every subsequent launch loads strictly offline from disk in `~150 ms`.

---

## 📦 Repository Structure

```text
├── .gitignore            # Git ignore rules (excludes .venv, logs, runtime caches)
├── LICENSE               # MIT License
├── README.md             # Project documentation & cross-platform user guide
├── SPEC.md               # Technical architecture & subsystem specification
├── config.json           # Persistent engine configuration
├── install_startup.bat   # 1-click Windows startup installer launcher
├── requirements.txt      # Cross-platform Python dependencies with OS markers
├── run_pill.vbs          # Windowless Windows Script Host background launcher
├── setup_autostart.py    # Cross-platform boot autostart installer (Windows & Linux)
├── whisper_flow.py       # Core engine (Win32 LayeredSurface + Linux GTK4 LayerShell)
├── docs/
│   └── active_context.md # Engineering log & chronological milestone history
└── tests/
    └── test_smoke.py     # Automated cross-platform smoke & latency test suite
```

---

## 📄 License

Licensed under the [MIT License](LICENSE).


