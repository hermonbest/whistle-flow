# PROJECT: Whistle Flow

## Goal
100% offline, sub-second floating dictation pill for **Windows 10/11** and **Linux (Wayland / Hyprland / X11)** using **Cactus Whistle** for wake detection (*"start dictating"*) and **`faster-whisper` (`tiny.en` INT8)** for dictation.

## Tech Stack
- **Runtime:** Python 3.10+ (Linux `.venv` with `--system-site-packages`, Windows `.venv`)
- **Wake Engine:** `cactus-compute` (Cactus Whistle, ~16.9 MB, keyword biasing)
- **Dictation Engine:** `faster-whisper` (`tiny.en` INT8, AVX2/VNNI, streaming pause-chunks)
- **UI:** Cached 60+ FPS premultiplied BGRA renderer on Win32 `UpdateLayeredWindow` (Windows) and GTK4 + `Gtk4LayerShell` (`Layer.OVERLAY`) + Cairo (Linux)
- **Audio / Mute / Paste:** `sounddevice`, `numpy`, `pycaw` (Windows) / `pactl` (Linux), Win32 clipboard / `wl-copy` + `hyprctl` / `wtype`

## Commands
- **Run (Linux):** `.venv/bin/python whisper_flow.py`
- **Run (Windows):** `python whisper_flow.py` (or `wscript run_pill.vbs`)
- **Syntax check:** `.venv/bin/python -m py_compile whisper_flow.py setup_autostart.py tests/test_smoke.py tests/test_wake_mode.py`
- **Test suite:** `.venv/bin/python -m unittest discover -s tests -v`
- **Autostart installer:** `.venv/bin/python setup_autostart.py`

## Repo
- **GitHub:** `https://github.com/hermonbest/whistle-flow.git`
- **Active branch:** `feat/linux-wake-mode`
