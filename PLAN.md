# Vertical-Slice Plan: Linux Wake Mode (`Ctrl + Space` + Cactus Whistle + Faster-Whisper)

- [x] **Slice 1 — Install & verify `cactus-compute` on Linux**
  - Install `cactus-compute` into `.venv`.
  - Verify `CactusWhistleEngine.transcribe` passes `test_cactus_whistle_engine_smoke` on Linux.
- [x] **Slice 2 — Unify `Ctrl + Space` tap-to-wake / hold-to-PTT + `--wake` IPC**
  - Add `--wake` to early CLI IPC dispatch and `handle_ipc_command("wake")`.
  - On Linux (`not IS_WIN`), route `press`/`release` IPC through the same hold-to-PTT / tap-to-toggle-wake logic (`_pending_ptt_wake_down` / `_pending_ptt_wake_up`) while keeping Windows `Win + H` unchanged.
  - Keep `F8` as direct hands-free recording toggle and `Esc` as cancel / exit wake mode.
  - Update startup banner to display the active OS shortcut (`Ctrl + Space` on Linux, `Win + H` on Windows).
- [x] **Slice 3 — Tests, verification & git commit**
  - Add unit test covering `--wake` IPC routing and `Ctrl + Space` tap-to-wake / hold-to-PTT behavior on Linux.
  - Run full `py_compile` + `unittest discover -s tests -v`.
  - Commit verified changes on `feat/linux-wake-mode` and update `docs/active_context.md`.
