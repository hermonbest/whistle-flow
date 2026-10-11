# 🎙️ Whistle Flow

An ambient, lightweight, ultra-fast local voice dictation pill for **Windows and Linux** — inspired by the design and fluid physics of **Wispr Flow**, powered on-device with **INT8 Vector Acceleration** (`faster-whisper` via CTranslate2).

Speak into any application on your machine and have your words transcribed and typed into your active text box in under **half a second** after releasing <kbd>Ctrl</kbd> + <kbd>Space</kbd> — with **zero cloud dependencies** and **no focus loss**.

---

## ✨ Features

- **Ambient Per-Pixel Alpha Capsule UI:** Pixel-perfect floating capsule with soft Gaussian drop shadows and outer aurora glow — powered by Win32 `UpdateLayeredWindow` (GDI DIBSection) on Windows and GTK3 + Cairo (`cairo.FORMAT_ARGB32`) on Linux.
- **Push-To-Talk & Tap-To-Lock (<kbd>Ctrl</kbd> + <kbd>Space</kbd>):** Hold <kbd>Ctrl</kbd> + <kbd>Space</kbd> ($> 300\text{ms}$) to talk and release to paste immediately. Quick tap ($< 300\text{ms}$) locks into hands-free dictation mode; tap <kbd>Ctrl</kbd> + <kbd>Space</kbd> again to finish.
- **Background Audio Muting:** Automatically mutes other background audio streams (Spotify, YouTube, Discord, browsers) while recording via `pycaw` (Windows) or `pactl` (Linux PulseAudio/PipeWire), restoring volume the instant recording stops or is cancelled.
- **Soft Tactile Audio Clicks:** Subtle, low-volume exponential-decay tactile clicks synthesized via `sounddevice`.
- **Hardware INT8 Vector Acceleration:** Uses AVX-512 VNNI / AVX2 neural vector instructions via `faster-whisper` (CTranslate2 INT8) to decode 15 seconds of speech in **`~500 ms`**.
- **Dynamic Silence Trimming:** Energy-based RMS silence gating trims leading and trailing dead air to eliminate Whisper hallucinations and keep latency ultra-low.
- **Spring-Damper Dynamics:** Smooth, elastic animation that expands from a compact idle pill ($70 \times 26\text{px}$) to an active dictation bar ($190 \times 46\text{px}$) with natural physics.
- **21-Bar Real-Time Aurora Waveform:** Dynamic multi-harmonic audio visualizer reacting in real-time to your voice volume with aurora gradient sweeps during processing.
- **Never Steals Focus:** Click or hotkey-trigger the pill without pulling keyboard focus away from your editor, terminal, browser, Slack, or Discord (`WS_EX_NOACTIVATE` on Windows; non-focusable popup + Hyprland `nofocus` window rules on Linux).
- **100% Offline & Private:** Audio never leaves your machine.

---

## 🏗️ Architecture (Windows & Linux)

```
User Voice (16 kHz) ──→ sounddevice (InputStream)
                               │
               ┌───────────────┴───────────────┐
               ▼                               ▼
       21-Bar Aurora Wave              Audio Buffer (FIFO)
     (3x Supersampled RGBA)                    │
               │                               ▼
               ▼                     RMS Energy Silence Gating
  Premultiplied BGRA Surface                   │
  ├─ Windows: UpdateLayeredWindow              ▼
  └─ Linux:   GTK3 + Cairo ARGB32       faster-whisper (INT8)
                                     (AVX-512 VNNI Acceleration)
                                               │
                                               ▼
                                      Instant Auto-Paste
                              ├─ Windows: clip + Win32 Ctrl+V
                              └─ Linux:   wl-copy/xclip + wtype/xdotool
```

---

## ⚡ Why Is It So Fast? (How It Works)

Whistle Flow went through three generational performance evolutions to reach sub-second speeds on standard laptop CPUs:

| Evolution Phase | Sentence Latency (15s Audio) | Primary Bottleneck Solved |
| :--- | :--- | :--- |
| **Phase 1: Naive Streaming + Cloud Checks** | ~27.0 seconds | Secret Hugging Face network timeouts (15-20s) and thread mutex deadlocks |
| **Phase 2: Offline Single-Pass (Standard Whisper)** | ~7.1 seconds | Cut background queue overhead; ran 100% locally on CPU |
| **Phase 3: INT8 Vector Acceleration (Current)** | **~0.5 seconds** | **13× speedup** using Intel AVX-512 VNNI hardware integer instructions |

### The 3 Core Engineering Breakthroughs

#### 1. Hardware INT8 Quantization (AVX-512 VNNI / AVX2)
- **The Problem:** Standard neural speech engines run math in 32-bit floating point (`float32`). On a laptop CPU, multiplying billions of 32-bit floating point numbers sequentially takes ~140ms per word.
- **The Fix:** Using `faster-whisper` (backed by CTranslate2), the neural weights are quantized to **8-bit integers (INT8)**, slashing decode time on a 15-second speech from 7,000ms down to **~500ms**.

#### 2. The "Ponytail" Single-Pass Pipeline
- **The Problem:** Processing speech in streaming chunks on CPU requires the transformer attention layers to re-evaluate all previous words on every single chunk ($O(N^2)$ quadratic complexity).
- **The Fix:** While you talk, Whistle Flow uses virtually **0% CPU** — it captures raw audio into a memory queue and drives the 21-bar live waveform visualizer. The instant you release <kbd>Ctrl</kbd> + <kbd>Space</kbd>, it runs **a single atomic decode pass** with energy-based silence trimming.

#### 3. Local-First Model Caching
- **The Problem:** Checking remote model metadata over HTTPS before inference stalls startup when offline or throttled.
- **The Fix:** `WhisperModel("tiny.en", compute_type="int8", local_files_only=True)` loads directly from disk cache in ~150ms (downloading only once on initial setup if not yet cached).

---

## 🚀 Quick Start Guide

### 🐧 Linux Guide (Wayland / Hyprland / X11)

#### 1. Prerequisites
- Python 3.10+ with system GTK3 & Cairo bindings (`python-gobject`, `python-cairo`, `portaudio` — pre-installed on most Arch/Omarchy, Ubuntu, and Fedora desktops)
- Recommended clipboard/typing utilities:
  - **Wayland / Hyprland:** `wl-clipboard` (`wl-copy`) and `wtype`
  - **X11:** `xclip` (or `xsel`) and `xdotool`
  - **Audio muting:** `pactl` (`libpulse` / `pipewire-pulse`)

```bash
# Arch Linux / Omarchy
sudo pacman -S --needed python-gobject python-cairo portaudio wl-clipboard wtype libpulse

# Ubuntu / Debian
sudo apt install -y python3-gi python3-gi-cairo gir1.2-gtk-3.0 libportaudio2 wl-clipboard wtype pulseaudio-utils
```

#### 2. Install
Create a virtual environment with `--system-site-packages` (so it can access system `gi` / `cairo`) and install the Python dependencies:

```bash
git clone https://github.com/hermonbest/whistle-flow.git
cd whistle-flow
python3 -m venv --system-site-packages .venv
.venv/bin/pip install -r requirements.txt
```

#### 3. Run
```bash
.venv/bin/python whisper_flow.py
```
- **On Hyprland:** Whistle Flow automatically registers <kbd>Ctrl</kbd> + <kbd>Space</kbd> (press & release) and <kbd>F8</kbd> at startup via `hyprctl` — no root access required.
- **On GNOME / KDE / Sway / i3 / Custom WMs:** You can bind your desktop shortcut to communicate over the built-in sub-millisecond UNIX socket:
  - **Press (`Ctrl+Space` down):** `/path/to/.venv/bin/python /path/to/whisper_flow.py --press`
  - **Release (`Ctrl+Space` up):** `/path/to/.venv/bin/python /path/to/whisper_flow.py --release`
  - **Toggle (`Ctrl+Space` or `F8`):** `/path/to/.venv/bin/python /path/to/whisper_flow.py --toggle`
  - **Cancel (`Esc`):** `/path/to/.venv/bin/python /path/to/whisper_flow.py --cancel`

#### 4. Start on Boot (Linux Autostart)
```bash
.venv/bin/python setup_autostart.py
```
This generates `~/.config/autostart/whistle-flow.desktop`. An `fcntl.flock` lock on `$XDG_RUNTIME_DIR/whistle_flow.lock` ensures only one instance runs at a time.

---

### 🪟 Windows Guide (Windows 10 / 11)

#### 1. Prerequisites
- Windows 10 or Windows 11
- Python 3.10+
- Working microphone

#### 2. Install
```powershell
git clone https://github.com/hermonbest/whistle-flow.git
cd whistle-flow
pip install -r requirements.txt
```

#### 3. Run
Launch the interactive floating pill immediately:
```powershell
python whisper_flow.py
```
Or run silently in the background (no console window):
```cmd
wscript run_pill.vbs
```

#### 4. Start on Boot (Windows Autostart)
```powershell
python setup_autostart.py
```
*(Or double-click `install_startup.bat` in the project folder.)*

This automatically detects `pythonw.exe`, generates `run_pill.vbs` with absolute paths, and registers it in both the Windows Registry (`HKCU\Software\Microsoft\Windows\CurrentVersion\Run`) and the Windows Startup folder. A named mutex (`WhistleFlowSingleInstanceMutex`) prevents duplicate instances.

---

## ⌨️ Controls & Hotkeys

| Action | Control | Description |
| :--- | :--- | :--- |
| **Push-To-Talk** | Hold <kbd>Ctrl</kbd> + <kbd>Space</kbd> ($> 300\text{ms}$) | Speak while holding; release to immediately stop and paste |
| **Hands-Free Lock** | Tap <kbd>Ctrl</kbd> + <kbd>Space</kbd> ($< 300\text{ms}$) | Quick tap locks recording on; tap <kbd>Ctrl</kbd> + <kbd>Space</kbd> again when finished |
| **Fallback Toggle** | <kbd>F8</kbd> | Classic toggle shortcut |
| **Click / Drag** | Mouse Left-Click & Drag | Click pill to toggle; drag anywhere on screen to reposition |
| **Cancel** | <kbd>Esc</kbd> | Immediately discard current recording without pasting |
| **Close** | Right-click on pill | Clean exit |

---

## 🧪 How to Test It

### A. Live Interactive Test
1. **Launch the pill:**
   - **Linux:** `.venv/bin/python whisper_flow.py`
   - **Windows:** `python whisper_flow.py`
   You will see the compact dark pill floating near the bottom center of your screen.
2. **Test Push-To-Talk (Hold <kbd>Ctrl</kbd> + <kbd>Space</kbd>):**
   - Click into any text editor, terminal, browser input, or chat box.
   - **Press and hold** <kbd>Ctrl</kbd> + <kbd>Space</kbd>.
   - The pill springs open, turns white, mutes background music, and the 21 waveform bars react to your voice.
   - Say: *"This is a test of Whistle Flow push to talk."*
   - **Release** <kbd>Ctrl</kbd> + <kbd>Space</kbd>.
   - The pill pulses green and types your words directly into the focused window.
3. **Test Hands-Free Mode (Tap <kbd>Ctrl</kbd> + <kbd>Space</kbd>):**
   - Quickly **tap** <kbd>Ctrl</kbd> + <kbd>Space</kbd> ($< 300\text{ms}$) and release.
   - The pill stays open in hands-free recording mode. Speak your sentence, then tap <kbd>Ctrl</kbd> + <kbd>Space</kbd> again to finish and paste.

### B. Automated Smoke Test Suite
```bash
# Linux
.venv/bin/python -m unittest discover tests

# Windows
python -m unittest discover tests
```

Tests verify:
- `faster-whisper` INT8 transcription load & inference speed.
- Premultiplied BGRA surface conversion (`rgba_to_bgra_premul`) for Win32 GDI and Linux Cairo.
- Push-To-Talk ($> 300\text{ms}$) vs Tap-To-Lock ($< 300\text{ms}$) state transitions.
- Leading/trailing RMS silence trimming (`trim_silence`).
- Background audio muter (`AudioMuter`) lifecycle.
- Linux `AF_UNIX` datagram IPC roundtrip and XDG `.desktop` autostart generation.

---

## 📦 File Structure

```text
├── .gitignore          # Git ignore rules
├── LICENSE             # MIT License
├── README.md           # Linux & Windows user guide
├── SPEC.md             # Technical design specification
├── install_startup.bat # 1-click Windows startup installer forwarder
├── requirements.txt    # Cross-platform production dependencies
├── run_pill.vbs        # Background Windows script host launcher
├── setup_autostart.py  # Cross-platform autostart configurator (Windows Registry/VBS & Linux XDG)
├── whisper_flow.py     # Main application engine (Win32 LayeredSurface + Linux GTK3/Cairo)
├── docs/
│   └── active_context.md # Development history and milestones
└── tests/
    └── test_smoke.py   # Cross-platform automated smoke test suite
```

---

## 📄 License

This project is licensed under the [MIT License](LICENSE).

