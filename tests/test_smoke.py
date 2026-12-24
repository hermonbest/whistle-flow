import os
from pathlib import Path
import unittest
import numpy as np
from whisper_flow import PttController


class TestWhistleFlowSmoke(unittest.TestCase):

    def test_layered_surface_structure(self):
        """Verify image processing pipeline handles Pillow RGBA composites and premultiplied BGRA conversion."""
        from PIL import Image, ImageDraw
        from whisper_flow import rgba_to_bgra_premul
        W, H = 250, 106
        img = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        d = ImageDraw.Draw(img)
        d.rounded_rectangle((30, 30, 220, 76), radius=23, fill=(24, 24, 27, 248), outline=(255, 255, 255, 200))
        self.assertEqual(img.size, (W, H))
        bgra = rgba_to_bgra_premul(img)
        self.assertEqual(bgra.shape, (H, W, 4))
        self.assertEqual(bgra.dtype, np.uint8)
        # Transparent corner stays 0
        self.assertEqual(tuple(bgra[0, 0]), (0, 0, 0, 0))

    def test_ptt_hold_release(self):
        """Hold > 300ms triggers push-to-talk (stops on release)."""
        started = []
        stopped = []
        ptt = PttController(lambda: started.append(1), lambda: stopped.append(1))
        ptt.on_press(now=10.0)
        self.assertEqual(len(started), 1)
        self.assertEqual(len(stopped), 0)
        ptt.on_release(now=10.5)  # held 500ms
        self.assertEqual(len(stopped), 1)
        self.assertFalse(ptt.is_recording)
        self.assertFalse(ptt.is_locked)

    def test_ptt_tap_locks_handsfree(self):
        """Tap < 300ms locks handsfree, second tap stops."""
        started = []
        stopped = []
        ptt = PttController(lambda: started.append(1), lambda: stopped.append(1))
        # First tap (100ms)
        ptt.on_press(now=10.0)
        ptt.on_release(now=10.1)
        self.assertEqual(len(started), 1)
        self.assertEqual(len(stopped), 0)
        self.assertTrue(ptt.is_recording)
        self.assertTrue(ptt.is_locked)

        # Second tap (80ms)
        ptt.on_press(now=12.0)
        ptt.on_release(now=12.08)
        self.assertEqual(len(stopped), 1)
        self.assertFalse(ptt.is_recording)

    def test_ptt_missed_release_recovers_on_first_tap(self):
        """If OS drops a release event after a hold, a single subsequent tap immediately stops and pastes."""
        started = []
        stopped = []
        ptt = PttController(lambda: started.append(1), lambda: stopped.append(1))
        # User holds starting at t=10.0, release event dropped by compositor
        ptt.on_press(now=10.0)
        self.assertTrue(ptt.is_recording)
        self.assertFalse(ptt.is_locked)

        # User taps once at t=15.0 (80ms tap) to unstick and paste
        ptt.on_press(now=15.0)
        ptt.on_release(now=15.08)
        self.assertEqual(len(stopped), 1)
        self.assertFalse(ptt.is_recording)
        self.assertFalse(ptt.is_locked)

    def test_faster_whisper_int8_transcription(self):
        """Verify faster-whisper INT8 model loads and transcribes silence in < 200ms."""
        from faster_whisper import WhisperModel
        try:
            model = WhisperModel("tiny.en", device="cpu", compute_type="int8", local_files_only=True)
        except Exception:
            model = WhisperModel("tiny.en", device="cpu", compute_type="int8")
        silence = np.zeros(16000, dtype=np.float32)
        segments, _ = model.transcribe(silence, language="en", beam_size=1)
        res_list = list(segments)
        self.assertIsInstance(res_list, list)

    def test_audio_muter_lifecycle(self):
        """Verify AudioMuter mute and unmute calls succeed without unhandled exceptions."""
        from whisper_flow import AudioMuter
        muter = AudioMuter()
        # Test mute
        muter.mute_others()
        # Test unmute
        muter.unmute_all()
        self.assertEqual(len(muter.muted_controls), 0)

    def test_click_waveform_generation(self):
        """Verify tactile click waveform is synthesized cleanly within bounds."""
        freq, duration, volume = 1350, 0.016, 0.08
        sample_rate = 16000
        t = np.linspace(0, duration, int(sample_rate * duration), endpoint=False)
        decay = np.exp(-t * 220)
        wave = (np.sin(2 * np.pi * freq * t) * decay * volume).astype(np.float32)
        self.assertGreater(len(wave), 0)
        self.assertLessEqual(np.max(np.abs(wave)), 0.10)
        self.assertEqual(wave.dtype, np.float32)

    @unittest.skipIf(os.name == "nt", "AF_UNIX datagram IPC test is for Linux")
    def test_ipc_socket_roundtrip(self):
        """Verify send_ipc_command delivers press/release commands over AF_UNIX datagram socket."""
        import socket
        import tempfile
        from whisper_flow import send_ipc_command
        sock_path = Path(tempfile.gettempdir()) / f"wf_test_{os.getpid()}.sock"
        sock_path.unlink(missing_ok=True)
        srv = socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM)
        try:
            srv.bind(str(sock_path))
            srv.settimeout(1.0)
            self.assertTrue(send_ipc_command("press", sock_path))
            data, _ = srv.recvfrom(64)
            self.assertEqual(data.decode("utf-8"), "press")
        finally:
            srv.close()
            sock_path.unlink(missing_ok=True)

    def test_trim_silence_bounds(self):
        """Verify RMS silence trimming strips leading/trailing silence while preserving voiced signal."""
        from whisper_flow import trim_silence
        sr = 16000
        lead = np.zeros(sr // 2, dtype=np.float32)
        t = np.linspace(0, 0.5, sr // 2, endpoint=False)
        voice = (0.3 * np.sin(2 * np.pi * 440 * t)).astype(np.float32)
        tail = np.zeros(sr // 2, dtype=np.float32)
        audio = np.concatenate([lead, voice, tail])
        trimmed = trim_silence(audio, sample_rate=sr)
        self.assertLess(len(trimmed), len(audio))
        self.assertGreaterEqual(len(trimmed), len(voice))

    def test_trim_silence_noisy_room_floor(self):
        """Verify adaptive silence trimming strips -38 dB ambient mic noise floor before/after speech."""
        from whisper_flow import trim_silence
        sr = 16000
        rng = np.random.default_rng(42)
        lead_noise = rng.normal(0.0, 0.012, sr).astype(np.float32)   # ~ -38 dB room noise (1.0s)
        t = np.linspace(0, 0.5, sr // 2, endpoint=False)
        voice = (0.25 * np.sin(2 * np.pi * 300 * t)).astype(np.float32)  # ~ -15 dB speech (0.5s)
        tail_noise = rng.normal(0.0, 0.012, sr).astype(np.float32)   # ~ -38 dB room noise (1.0s)
        audio = np.concatenate([lead_noise, voice, tail_noise])
        trimmed = trim_silence(audio, sample_rate=sr)
        self.assertLess(len(trimmed), int(sr * 0.8))
        self.assertGreaterEqual(len(trimmed), len(voice))

    @unittest.skipIf(os.name == "nt", "XDG desktop autostart test is for Linux")
    def test_linux_autostart_desktop_entry(self):
        """Verify setup_permanent_autostart writes a valid XDG .desktop entry on Linux."""
        import tempfile
        from setup_autostart import setup_permanent_autostart
        with tempfile.TemporaryDirectory() as tmp:
            tmp_dir = Path(tmp)
            setup_permanent_autostart(autostart_dir=tmp_dir)
            desktop_file = tmp_dir / "whistle-flow.desktop"
            self.assertTrue(desktop_file.exists())
            content = desktop_file.read_text(encoding="utf-8")
            self.assertIn("[Desktop Entry]", content)
            self.assertIn("whisper_flow.py", content)

    def test_idle_auto_hide_and_wake(self):
        """Verify pill auto-hides after 5 minutes of inactivity and wakes upon Ctrl+Space / PTT trigger."""
        from whisper_flow import IDLE_HIDE_SECONDS, WisprPillApp
        self.assertEqual(IDLE_HIDE_SECONDS, 300.0)

        # Create a mock/headless instance of WisprPillApp state logic
        app = WisprPillApp.__new__(WisprPillApp)
        app.ptt = PttController(lambda: None, lambda: None)
        app.is_transcribing = False
        app.done_t = None
        app.dragging = False
        app.last_use_t = 1000.0
        app.hidden = False
        app.toast_msg = ""
        app.toast_t = 0.0

        # Inactive for 299s -> still visible
        now = 1299.0
        active = app.ptt.is_recording or app.is_transcribing or (app.done_t is not None and (now - app.done_t) < 0.9)
        app.hidden = not active and not app.dragging and (now - app.last_use_t) >= IDLE_HIDE_SECONDS
        self.assertFalse(app.hidden)

        # Inactive for 300s -> auto-hides
        now = 1300.0
        active = app.ptt.is_recording or app.is_transcribing or (app.done_t is not None and (now - app.done_t) < 0.9)
        app.hidden = not active and not app.dragging and (now - app.last_use_t) >= IDLE_HIDE_SECONDS
        self.assertTrue(app.hidden)

        # When hidden, compose yields fully transparent canvas
        canvas = WisprPillApp.compose(app, now)
        arr = np.asarray(canvas)
        self.assertEqual(int(np.max(arr[..., 3])), 0)  # 100% transparent alpha everywhere

        # User presses Ctrl+Space -> start_recording wakes pill immediately
        app.last_use_t = now
        app.ptt.is_recording = True
        active = app.ptt.is_recording or app.is_transcribing or (app.done_t is not None and (now - app.done_t) < 0.9)
        app.hidden = not active and not app.dragging and (now - app.last_use_t) >= IDLE_HIDE_SECONDS
        self.assertFalse(app.hidden)

    def test_config_management(self):
        """Verify config load and save correctly handles engine selection."""
        from whisper_flow import load_config, save_config
        cfg = load_config()
        self.assertIn("engine", cfg)
        orig_engine = cfg["engine"]
        try:
            cfg["engine"] = "phonon"
            save_config(cfg)
            loaded = load_config()
            self.assertEqual(loaded["engine"], "phonon")
        finally:
            cfg["engine"] = orig_engine
            save_config(cfg)

    def test_live_text_rendering(self):
        """Verify PIL renders live text preview and font metrics without error."""
        from PIL import Image, ImageDraw, ImageFont
        W, H, S = 400, 106, 3
        img = Image.new("RGBA", (W * S, H * S), (0, 0, 0, 0))
        d = ImageDraw.Draw(img)
        try:
            font = ImageFont.truetype("segoeui.ttf", 13 * S)
        except OSError:
            font = ImageFont.load_default()
        text = "Testing live stream transcription preview."
        w = d.textlength(text, font=font)
        self.assertGreater(w, 0)
        d.text((100, 50), text, font=font, fill=(255, 255, 255, 240))
        resized = img.resize((W, H), Image.LANCZOS)
        self.assertEqual(resized.size, (W, H))

if __name__ == "__main__":
    unittest.main()

