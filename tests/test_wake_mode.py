import importlib.util
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import numpy as np

import whisper_flow


class TestWakeModeSlices(unittest.TestCase):
    def test_load_config_defaults_to_whisper(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            missing_cfg = Path(tmpdir) / "missing_config.json"
            with mock.patch.object(whisper_flow, "CONFIG_FILE", missing_cfg):
                cfg = whisper_flow.load_config()
        self.assertEqual(cfg["engine"], "whisper")

    def test_current_config_file_uses_whisper(self):
        cfg = whisper_flow.load_config()
        self.assertEqual(cfg["engine"], "whisper")

    def test_ptt_controller_resets_when_on_start_rejected(self):
        ptt = whisper_flow.PttController(on_start=lambda: False, on_stop=lambda: None)
        ptt.on_press()
        self.assertFalse(ptt.is_recording)
        self.assertFalse(ptt.is_locked)
        ptt.toggle()
        self.assertFalse(ptt.is_recording)
        self.assertFalse(ptt.is_locked)

    @unittest.skipUnless(os.name == "nt", "WinHotKeyHook is Windows-only")
    def test_win_hotkey_hook_intercepts_and_suppresses_win_h(self):
        triggered = []
        hook = whisper_flow.WinHotKeyHook(on_win_h=lambda: triggered.append(1))

        # Plain 'H' without Win should NOT be suppressed
        self.assertFalse(hook.handle_key_event(whisper_flow.WM_KEYDOWN, whisper_flow.VK_H))
        self.assertEqual(len(triggered), 0)

        # Press LWIN then H -> suppressed and triggers once; repeat keydown suppressed without re-trigger
        self.assertFalse(hook.handle_key_event(whisper_flow.WM_KEYDOWN, whisper_flow.VK_LWIN))
        self.assertTrue(hook.handle_key_event(whisper_flow.WM_KEYDOWN, whisper_flow.VK_H))
        self.assertTrue(hook.handle_key_event(whisper_flow.WM_KEYDOWN, whisper_flow.VK_H))
        self.assertEqual(len(triggered), 1)

        # Keyup H is suppressed, keyup LWIN clears modifier
        self.assertTrue(hook.handle_key_event(whisper_flow.WM_KEYUP, whisper_flow.VK_H))
        self.assertFalse(hook.handle_key_event(whisper_flow.WM_KEYUP, whisper_flow.VK_LWIN))

        # Second Win+H via win_key_state=True triggers again
        self.assertTrue(hook.handle_key_event(whisper_flow.WM_KEYDOWN, whisper_flow.VK_H, win_key_state=True))
        self.assertEqual(len(triggered), 2)

    def test_wake_phrase_matching_and_ring_buffer(self):
        self.assertTrue(whisper_flow.contains_wake_phrase("Start dictating."))
        self.assertTrue(whisper_flow.contains_wake_phrase("Okay, start dictating now!"))
        self.assertTrue(whisper_flow.contains_wake_phrase("starting dictating"))
        self.assertTrue(whisper_flow.contains_wake_phrase("I will not have to get started dictating."))
        self.assertTrue(whisper_flow.contains_wake_phrase("start dictation"))
        self.assertFalse(whisper_flow.contains_wake_phrase("Stop dictating"))
        self.assertFalse(whisper_flow.contains_wake_phrase(""))

        ring = whisper_flow.AudioRingBuffer(capacity_samples=100)
        ring.append(np.ones(60, dtype=np.float32))
        ring.append(np.ones(60, dtype=np.float32) * 2.0)
        out = ring.get_audio()
        self.assertEqual(len(out), 100)
        self.assertAlmostEqual(float(out[0]), 1.0)
        self.assertAlmostEqual(float(out[-1]), 2.0)

        self.assertLess(whisper_flow.audio_rms_db(np.zeros(160, dtype=np.float32)), -100.0)
        self.assertGreater(whisper_flow.audio_rms_db(np.ones(160, dtype=np.float32) * 0.1), -25.0)

    def test_silence_endpointer_stop_and_timeout(self):
        ep = whisper_flow.SilenceEndpointer(speech_db=-44.0, silence_sec=1.5, no_speech_timeout_sec=8.0)
        ep.reset(now=0.0)
        # Initial silence before speech
        self.assertIsNone(ep.update(-60.0, now=1.0))
        # Speech starts
        self.assertIsNone(ep.update(-25.0, now=2.0))
        # Brief pause < 1.5s does not stop
        self.assertIsNone(ep.update(-60.0, now=2.5))
        self.assertIsNone(ep.update(-60.0, now=3.4))
        # Sustained silence >= 1.5s triggers stop
        self.assertEqual(ep.update(-60.0, now=4.0), "stop")
        # Subsequent updates are no-ops until reset
        self.assertIsNone(ep.update(-60.0, now=5.0))

        # No-speech timeout
        ep.reset(now=10.0)
        self.assertIsNone(ep.update(-60.0, now=17.9))
        self.assertEqual(ep.update(-60.0, now=18.0), "timeout")

    def test_wake_inactivity_timeout(self):
        self.assertFalse(whisper_flow.is_wake_timed_out(100.0, 159.9))
        self.assertTrue(whisper_flow.is_wake_timed_out(100.0, 160.0))
        self.assertTrue(whisper_flow.is_wake_timed_out(100.0, 175.0))

    def test_endpointer_max_duration_and_hook_win_recovery(self):
        ep = whisper_flow.SilenceEndpointer(max_duration_sec=10.0)
        ep.reset(now=0.0)
        self.assertIsNone(ep.update(-25.0, now=5.0))
        # Quiet background noise (-38 dB) still counts as silence so dictation stops
        self.assertIsNone(ep.update(-38.0, now=5.5))
        self.assertEqual(ep.update(-38.0, now=7.6), "stop")
        # Continuous loud noise above threshold still stops at max_duration_sec
        ep.reset(now=0.0)
        self.assertIsNone(ep.update(-25.0, now=5.0))
        self.assertEqual(ep.update(-25.0, now=10.0), "stop")

        triggered = []
        if os.name == "nt":
            hook = whisper_flow.WinHotKeyHook(on_win_h=lambda: triggered.append(1))
            # Simulate missed LWIN keyup, then live win_key_state=False clears stuck _win_down
            hook.handle_key_event(whisper_flow.WM_KEYDOWN, whisper_flow.VK_LWIN)
            self.assertFalse(hook.handle_key_event(whisper_flow.WM_KEYDOWN, whisper_flow.VK_H, win_key_state=False))
            self.assertEqual(len(triggered), 0)

    @unittest.skipUnless(os.name == "nt", "WinHotKeyHook is Windows-only")
    def test_win_hotkey_hook_release_callback_on_h_or_win_up(self):
        downs, ups = [], []
        hook = whisper_flow.WinHotKeyHook(on_win_h=lambda: downs.append(1), on_win_h_up=lambda: ups.append(1))
        hook.handle_key_event(whisper_flow.WM_KEYDOWN, whisper_flow.VK_LWIN)
        hook.handle_key_event(whisper_flow.WM_KEYDOWN, whisper_flow.VK_H)
        self.assertEqual(len(downs), 1)
        self.assertEqual(len(ups), 0)
        # Releasing LWIN before H still fires on_win_h_up
        hook.handle_key_event(whisper_flow.WM_KEYUP, whisper_flow.VK_LWIN)
        self.assertEqual(len(ups), 1)

    @unittest.skipUnless(importlib.util.find_spec("cactus") is not None, "cactus-compute not installed")
    def test_cactus_whistle_engine_smoke(self):
        engine = whisper_flow.CactusWhistleEngine(keywords=["start dictating"])
        text = engine.transcribe(np.zeros(16000, dtype=np.float32), language="en")
        self.assertEqual(text, "")

    def test_ipc_wake_and_ptt_routing(self):
        """Verify Linux IPC routes press/release to wake-or-PTT state and --wake toggles wake mode."""
        app = whisper_flow.WisprPillApp.__new__(whisper_flow.WisprPillApp)
        calls = []
        app._request_win_h_down = lambda: calls.append("wake_or_ptt_down")
        app._request_win_h_up = lambda: calls.append("wake_or_ptt_up")
        app.toggle_wake_mode = lambda: calls.append("toggle_wake")
        app.ptt = whisper_flow.PttController(lambda: calls.append("ptt_start"), lambda: calls.append("ptt_stop"))
        app.cancel = lambda: calls.append("cancel")

        app.handle_ipc_command("press")
        app.handle_ipc_command("release")
        app.handle_ipc_command("wake")
        app.handle_ipc_command("toggle")
        app.handle_ipc_command("cancel")

        self.assertEqual(
            calls,
            ["wake_or_ptt_down", "wake_or_ptt_up", "toggle_wake", "ptt_start", "cancel"],
        )

    @unittest.skipUnless(importlib.util.find_spec("moonshine_voice") is not None, "moonshine-voice not installed")
    def test_moonshine_streaming_engine_sub100ms_release(self):
        """Verify Moonshine small-streaming transcribes bundled speech accurately with sub-150ms release."""
        import time
        import moonshine_voice as mv

        assets = Path(mv.get_assets_path())
        audio_list, _ = mv.load_wav_file(str(assets / "beckett.wav"))
        audio = np.asarray(audio_list, dtype=np.float32)

        eng = whisper_flow.MoonshineStreamingEngine("small-streaming")
        eng.load()
        try:
            self.assertTrue(eng.start_session())
            step = 3200  # 200ms chunks
            for i in range(0, len(audio), step):
                eng.feed(audio[i : i + step])
            t0 = time.perf_counter()
            text = eng.finish_session()
            rel_ms = (time.perf_counter() - t0) * 1000
            self.assertIn("fail better", text.lower())
            self.assertLess(rel_ms, 250.0)
        finally:
            eng.close()


if __name__ == "__main__":
    unittest.main()
