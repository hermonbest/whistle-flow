# Active Context

## Current Status
Implemented and verified across **Windows 10/11** and **Linux (Wayland / Hyprland / X11)**:
1. Push-To-Talk and Tap-To-Lock state machine with primary hotkey <kbd>Ctrl + Space</kbd> (hold $> 300\text{ms}$ = PTT, tap $< 300\text{ms}$ = hands-free lock).
2. Single-pass atomic `faster-whisper` (`tiny.en`, `int8`, `beam_size=1`) transcription with dynamic RMS silence trimming (`~500 ms` inference latency, 100% offline).
3. Full 21-bar real-time aurora waveform animation and per-pixel alpha capsule on both Windows (`UpdateLayeredWindow`) and Linux (`GTK4 + Gtk4LayerShell Layer.OVERLAY + Cairo ARGB32`), with strict `IS_WIN` isolation ensuring zero changes to Windows behavior.

## Completed Milestones
- **2026-10-10:** Verified Python 3.11 and installed `cactus-needle` 3.1.4.
- **2026-10-10:** Implemented layered window Wispr Flow design with spring physics and 21-bar aurora visualizer.
- **2026-10-10:** Upgraded interaction to Push-To-Talk via <kbd>Ctrl + Space</kbd> and real-time streaming STT.
- **2026-10-10:** Added PTT and silence trimming tests to `tests/test_smoke.py` (all tests passing).
- **2026-10-10:** Integrated Windows named single-instance mutex (`WhistleFlowSingleInstanceMutex`) preventing duplicate colliding processes.
- **2026-10-10:** Configured ambient auto-launch on boot via Windows Startup folder (`Whistle_Flow.vbs`).
- **2026-10-10:** Successfully tested and verified live dictation by user ("it works").
- **2026-10-10:** Resolved long-speech truncation: implemented full audio tail flushing, removed premature 600ms worker join timeout, protected single-model C memory with `needle_lock`, captured uncommitted pending tail on stream completion, and added 5th automated test in `tests/test_smoke.py`.
- **2026-10-10:** Fixed 20s delay & 3-4s lag: enforced 100% offline mode by pinning local `.cact` weights and `HF_HUB_OFFLINE=1` (eliminating Hugging Face network timeouts), replaced polling queue loop with instant teardown in `chunk_generator`, added millisecond-accurate structured file logging to `whisper_flow.log`, and reduced test suite execution from 22.2s to 0.073s.
- **2026-10-10:** Ponytail simplification: diagnosed quadratic CPU streaming bottleneck and mutex deadlock from `whisper_flow.log`, eliminated complex background streaming threads, locks, queues, and timeouts. Replaced with lean, single-pass atomic `needle.transcribe` with RMS silence trimming on release.
- **2026-10-10:** Integrated `faster-whisper` INT8 vector acceleration with AVX-512 VNNI: reduced 14s speech decode latency from 7,011ms down to 518ms (~13x speedup). Updated smoke tests and requirements.
- **2026-10-10:** Integrated `pycaw` background audio muting (mutes Spotify, Discord, YouTube, Edge while recording) and synthesized subtle tactile clicks via `sounddevice` to replace harsh PC beeps.
- **2026-10-10:** Built automated 1-click startup installer (`setup_autostart.py` & `install_startup.bat`) auto-detecting `pythonw.exe` and configuring `HKCU\Run` + `shell:startup`.
- **2026-10-10:** Completed `/ponytail-audit` pruning: eliminated legacy fallback code, dropped `cactus-needle` dependency, removed stale assets, simplified startup forwarder.
- **2026-10-10:** Updated `README.md` to accurately document the streamlined, single-engine architecture and 1-click installer.
- **2026-10-10:** Repository published and synced to `https://github.com/hermonbest/whistle-flow.git`.
- **2026-10-11 (`3f462f5`):** Guarded Win32 APIs (`ctypes.windll`, `wintypes`, `LayeredSurface`, `tkinter`) behind `IS_WIN` in `whisper_flow.py`, added `sys_platform == 'win32'` markers to `requirements.txt`, and verified `faster-whisper` INT8 smoke tests on Linux (6/6 passing in 1.38s).
- **2026-10-11 (`b80d94a`):** Implemented `GtkPillBackend` (Cairo premultiplied BGRA surface) and shared `rgba_to_bgra_premul()` in `whisper_flow.py`, with click-through padding region.
- **2026-10-11 (`4c078e9`):** Added fast early CLI IPC dispatch (`--press`, `--release`, `--toggle`, `--cancel`), `AF_UNIX` datagram listener (`$XDG_RUNTIME_DIR/whistle_flow.sock`), `fcntl.flock` single-instance lock, and automatic Hyprland `CTRL+Space` (`bind`/`bindr`), `F8`, and `Escape` (`bindn`) registration.
- **2026-10-11 (`50d8458`):** Extended `AudioMuter` with Linux `pactl` per-stream mute/unmute (excluding own PID) and implemented cross-platform `paste_text()` supporting `wl-copy`/`wtype`/`hyprctl`/`xclip`/`xdotool`.
- **2026-10-11 (`9e4e6c5` & `1871359`):** Added Linux XDG autostart (`~/.config/autostart/whistle-flow.desktop`) in `setup_autostart.py`, expanded `tests/test_smoke.py` to 9 cross-platform tests, and added Hyprland 0.56 Lua `hl.bind` (`hyprctl eval`) support for <kbd>Ctrl + Space</kbd>.
- **2026-10-11 (`afc7cf9`):** Upgraded `GtkPillBackend` to **GTK4 + `Gtk4LayerShell` (`Layer.OVERLAY` + `KeyboardMode.NONE`)** via `libgtk4-layer-shell.so.0` so the pill renders on the Wayland compositor's overlay layer above fullscreen windows without ever being tiled or stealing focus.
- **2026-10-11 (`73ec02d` & `f2f6bcb`):** Eliminated Wayland drag oscillation by querying global cursor coordinates (`cursorpos`, `0.04ms`) over Hyprland's UNIX socket during drag in `tick()`, strictly gated behind `if not IS_WIN:` so the Windows execution path remains 100% untouched.
- **2026-10-12 (`f8aeef5`, `b4d184f` & Slice 3):** Diagnosed and resolved Linux PTT release lag and stuck recording state:
  - Preserved `PttController.press_time` while already recording so a single recovery tap stops immediately (`test_ptt_missed_release_recovers_on_first_tap`), and moved early CLI IPC dispatch before heavy stdlib imports (`python -S` + `os._exit(0)`, cutting CLI dispatch from `214ms` to `~40ms`).
  - Registered non-consuming Hyprland Lua release hooks for both `SPACE` and `CTRL + Control_L`/`Control_R` (`_G.wf_ptt_down`) so releasing `Ctrl` before `Space` never drops the release event.
  - Replaced character-by-character `wtype -- <text>` typing (`~2,500ms` for paragraphs) with instant clipboard shortcut paste (`Ctrl+V` / `Shift+Insert` via Hyprland `send_key_state` and `wtype -M ctrl -k v`), and added adaptive 15th-percentile noise-floor gating to `trim_silence` (`test_trim_silence_noisy_room_floor`).
- **2026-10-13:** Implemented 5-minute auto-hide and <kbd>Ctrl + Space</kbd> wake:
  - Added `IDLE_HIDE_SECONDS = 300.0` with `self.last_use_t` tracking in `whisper_flow.py`.
  - When idle for 5 minutes, pill transitions to transparent with zero input capture (empty input region on Wayland via `GtkPillBackend.set_input_active(False)` and alpha `0` on Windows `UpdateLayeredWindow`), dropping tick polling to 100ms for near-zero idle CPU usage.
  - Triggering <kbd>Ctrl + Space</kbd> (or PTT) immediately wakes and expands the pill.
  - Added `test_idle_auto_hide_and_wake` in `tests/test_smoke.py`.
- **2026-10-16:** Integrated Fermion Research **Phonon-2** dual engine, live WebSocket streaming preview, <kbd>F9</kbd> engine switch, and persistent `config.json`.
- **2026-10-17:** Added Windows <kbd>Win + H</kbd> wake mode (`Cactus Whistle` + `faster-whisper`), terminal startup banner, dual-stream logging, 60+ FPS cached BGRA pill renderer, lazy STT loading, and streaming pause-chunk transcription (`tests/test_wake_mode.py`).
- **2026-12-24:** Enabled full Linux wake mode on `feat/linux-wake-mode`:
  - Installed `cactus-compute 4.4.1` (`whistle.cact` 16.9 MB + `cactus_runtime-4.2.2` Linux `x86_64`) in `.venv` and verified `test_cactus_whistle_engine_smoke` passes.
  - Added `--wake` early CLI IPC dispatch and routed Linux `Ctrl + Space` `press`/`release` through the unified hold-to-PTT / tap-to-wake state machine (`F8` remains direct hands-free toggle).
  - Updated startup banner to display `Ctrl + Space` on Linux and `Win + H` on Windows, and added boundary logging + `test_ipc_wake_and_ptt_routing` (25/25 passing, 2 Windows-only skipped).

## Status
- Fully operational on both Windows and Linux with Cactus Whistle wake detection (`"start dictating"`), streaming `faster-whisper` INT8 dictation, 60+ FPS cached BGRA rendering, Wayland `Layer.OVERLAY` fullscreen persistence, smooth 1:1 cursor dragging, background audio muting, and 5-minute idle auto-hide.
