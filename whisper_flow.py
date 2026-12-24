import os
import sys
import socket

IS_WIN = sys.platform == "win32"
_RUNTIME_DIR_STR = os.environ.get("XDG_RUNTIME_DIR") or "/tmp"

if not IS_WIN and __name__ == "__main__" and len(sys.argv) > 1 and sys.argv[1] in ("--press", "--release", "--toggle", "--cancel"):
    try:
        socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM).sendto(
            sys.argv[1].lstrip("-").encode("utf-8"), f"{_RUNTIME_DIR_STR}/whistle_flow.sock"
        )
    except Exception:
        pass
    os._exit(0)

import math
import time
import queue
import logging
import threading
import subprocess
import ctypes
from pathlib import Path

RUNTIME_DIR = Path(_RUNTIME_DIR_STR)
SOCK_PATH = RUNTIME_DIR / "whistle_flow.sock"
LOCK_PATH = RUNTIME_DIR / "whistle_flow.lock"


def send_ipc_command(cmd: str, sock_path: Path = SOCK_PATH) -> bool:
    """Sends a PTT command ('press', 'release', 'toggle', 'cancel') to the running Linux instance."""
    try:
        with socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM) as s:
            s.sendto(cmd.encode("utf-8"), str(sock_path))
        return True
    except Exception:
        return False

LOG_FILE = Path(__file__).resolve().parent / "whisper_flow.log"
logging.basicConfig(
    filename=str(LOG_FILE),
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S"
)
logger = logging.getLogger("whistle_flow")
logger.info("Whistle Flow engine initialized.")

import numpy as np
import sounddevice as sd
from PIL import Image, ImageDraw, ImageFilter
from faster_whisper import WhisperModel

try:
    import keyboard
except ImportError:
    keyboard = None

def rgba_to_bgra_premul(img: Image.Image) -> np.ndarray:
    """Converts an RGBA PIL Image to a premultiplied BGRA uint8 array for Win32 GDI / Linux Cairo."""
    arr = np.asarray(img, dtype=np.uint8)
    a = arr[..., 3:4].astype(np.uint16)
    rgb_pre = (arr[..., :3].astype(np.uint16) * a + 127) // 255
    out = np.empty(arr.shape, dtype=np.uint8)
    out[..., 0] = rgb_pre[..., 2]
    out[..., 1] = rgb_pre[..., 1]
    out[..., 2] = rgb_pre[..., 0]
    out[..., 3] = arr[..., 3]
    return out


# ---------------------------------------------------------------------------
# Windows & Linux window plumbing (per-pixel-alpha layered window)
# ---------------------------------------------------------------------------
if IS_WIN:
    import tkinter as tk
    from ctypes import wintypes

    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(2)  # crisp on high-DPI screens
    except Exception:
        try:
            ctypes.windll.user32.SetProcessDPIAware()
        except Exception:
            pass

    user32 = ctypes.windll.user32
    gdi32 = ctypes.windll.gdi32

    user32.GetDC.argtypes = [ctypes.c_void_p]
    user32.GetDC.restype = ctypes.c_void_p
    user32.GetParent.argtypes = [ctypes.c_void_p]
    user32.GetParent.restype = ctypes.c_void_p
    user32.GetForegroundWindow.restype = ctypes.c_void_p
    user32.IsWindow.argtypes = [ctypes.c_void_p]
    user32.SetForegroundWindow.argtypes = [ctypes.c_void_p]
    user32.GetWindowLongPtrW.argtypes = [ctypes.c_void_p, ctypes.c_int]
    user32.GetWindowLongPtrW.restype = ctypes.c_ssize_t
    user32.SetWindowLongPtrW.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_ssize_t]
    user32.SetWindowLongPtrW.restype = ctypes.c_ssize_t
    user32.SetWindowPos.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_int, ctypes.c_int,
                                    ctypes.c_int, ctypes.c_int, ctypes.c_uint]
    gdi32.CreateCompatibleDC.argtypes = [ctypes.c_void_p]
    gdi32.CreateCompatibleDC.restype = ctypes.c_void_p
    gdi32.SelectObject.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
    gdi32.SelectObject.restype = ctypes.c_void_p


    class BITMAPINFOHEADER(ctypes.Structure):
        _fields_ = [("biSize", wintypes.DWORD), ("biWidth", wintypes.LONG), ("biHeight", wintypes.LONG),
                    ("biPlanes", wintypes.WORD), ("biBitCount", wintypes.WORD),
                    ("biCompression", wintypes.DWORD), ("biSizeImage", wintypes.DWORD),
                    ("biXPelsPerMeter", wintypes.LONG), ("biYPelsPerMeter", wintypes.LONG),
                    ("biClrUsed", wintypes.DWORD), ("biClrImportant", wintypes.DWORD)]


    class BITMAPINFO(ctypes.Structure):
        _fields_ = [("bmiHeader", BITMAPINFOHEADER), ("bmiColors", wintypes.DWORD * 3)]


    class BLENDFUNCTION(ctypes.Structure):
        _fields_ = [("BlendOp", ctypes.c_ubyte), ("BlendFlags", ctypes.c_ubyte),
                    ("SourceConstantAlpha", ctypes.c_ubyte), ("AlphaFormat", ctypes.c_ubyte)]


    gdi32.CreateDIBSection.argtypes = [ctypes.c_void_p, ctypes.POINTER(BITMAPINFO), ctypes.c_uint,
                                       ctypes.POINTER(ctypes.c_void_p), ctypes.c_void_p, wintypes.DWORD]
    gdi32.CreateDIBSection.restype = ctypes.c_void_p
    user32.UpdateLayeredWindow.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.POINTER(wintypes.POINT),
                                           ctypes.POINTER(wintypes.SIZE), ctypes.c_void_p,
                                           ctypes.POINTER(wintypes.POINT), wintypes.DWORD,
                                           ctypes.POINTER(BLENDFUNCTION), wintypes.DWORD]
    user32.UpdateLayeredWindow.restype = wintypes.BOOL

    GWL_EXSTYLE = -20
    WS_EX_TOPMOST = 0x00000008
    WS_EX_TOOLWINDOW = 0x00000080
    WS_EX_LAYERED = 0x00080000
    WS_EX_NOACTIVATE = 0x08000000
    HWND_TOPMOST = -1
    SWP_NOSIZE, SWP_NOMOVE, SWP_NOACTIVATE = 0x0001, 0x0002, 0x0010


    class LayeredSurface:
        """Pushes RGBA PIL images to a window with true per-pixel alpha (smooth edges, soft shadow)."""

        def __init__(self, hwnd, w, h):
            self.hwnd, self.w, self.h = hwnd, w, h
            self.hdc_screen = user32.GetDC(None)
            self.hdc_mem = gdi32.CreateCompatibleDC(self.hdc_screen)
            bmi = BITMAPINFO()
            bmi.bmiHeader.biSize = ctypes.sizeof(BITMAPINFOHEADER)
            bmi.bmiHeader.biWidth = w
            bmi.bmiHeader.biHeight = -h  # top-down
            bmi.bmiHeader.biPlanes = 1
            bmi.bmiHeader.biBitCount = 32
            bmi.bmiHeader.biCompression = 0
            self.bits = ctypes.c_void_p()
            self.hbmp = gdi32.CreateDIBSection(self.hdc_screen, ctypes.byref(bmi), 0,
                                               ctypes.byref(self.bits), None, 0)
            gdi32.SelectObject(self.hdc_mem, self.hbmp)
            self.blend = BLENDFUNCTION(0, 0, 255, 1)  # AC_SRC_OVER + AC_SRC_ALPHA
            self.size = wintypes.SIZE(w, h)
            self.src = wintypes.POINT(0, 0)

        def update(self, img, x, y):
            out = rgba_to_bgra_premul(img)
            ctypes.memmove(self.bits, out.ctypes.data, out.nbytes)
            pt = wintypes.POINT(int(x), int(y))
            user32.UpdateLayeredWindow(self.hwnd, self.hdc_screen, ctypes.byref(pt), ctypes.byref(self.size),
                                       self.hdc_mem, ctypes.byref(self.src), 0, ctypes.byref(self.blend), 2)
else:
    import shutil

    class GtkPillBackend:
        """Linux Wayland Layer-Shell (OVERLAY) + Cairo per-pixel-alpha surface matching Win32 LayeredSurface."""

        _inited = False

        @classmethod
        def _ensure_init(cls):
            if not cls._inited:
                ctypes.CDLL("libgtk4-layer-shell.so.0")
                import gi
                gi.require_version("Gtk", "4.0")
                gi.require_version("Gdk", "4.0")
                gi.require_version("Gtk4LayerShell", "1.0")
                from gi.repository import Gtk
                Gtk.init()
                cls._inited = True

        def __init__(self, w, h, x, y):
            self._ensure_init()
            import cairo
            from gi.repository import Gtk, Gdk, GLib, Gtk4LayerShell

            self._cairo = cairo
            self._Gtk, self._Gdk, self._GLib, self._LS = Gtk, Gdk, GLib, Gtk4LayerShell
            self.w, self.h = w, h
            self._pos = (int(x), int(y))
            self._ptr = (-1000, -1000)
            self._btn1 = False
            self._cbs = {}
            self._surf = None
            self._buf = None
            self._loop = GLib.MainLoop()
            sig = os.environ.get("HYPRLAND_INSTANCE_SIGNATURE")
            self._hypr_sock = f"{os.environ.get('XDG_RUNTIME_DIR')}/hypr/{sig}/.socket.sock" if sig else None

            css = Gtk.CssProvider()
            css.load_from_data(b"window, drawingarea { background: transparent; border: none; box-shadow: none; }")
            Gtk.StyleContext.add_provider_for_display(
                Gdk.Display.get_default(), css, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION
            )

            self.win = Gtk.Window()
            Gtk4LayerShell.init_for_window(self.win)
            Gtk4LayerShell.set_namespace(self.win, "whistle-flow")
            Gtk4LayerShell.set_layer(self.win, Gtk4LayerShell.Layer.OVERLAY)
            Gtk4LayerShell.set_keyboard_mode(self.win, Gtk4LayerShell.KeyboardMode.NONE)
            Gtk4LayerShell.set_exclusive_zone(self.win, -1)
            Gtk4LayerShell.set_anchor(self.win, Gtk4LayerShell.Edge.TOP, True)
            Gtk4LayerShell.set_anchor(self.win, Gtk4LayerShell.Edge.LEFT, True)
            Gtk4LayerShell.set_margin(self.win, Gtk4LayerShell.Edge.LEFT, int(x))
            Gtk4LayerShell.set_margin(self.win, Gtk4LayerShell.Edge.TOP, int(y))

            self.area = Gtk.DrawingArea()
            self.area.set_content_width(w)
            self.area.set_content_height(h)
            self.area.set_draw_func(self._on_draw)
            self.win.set_child(self.area)

            click1 = Gtk.GestureClick(button=1)
            click1.connect("pressed", self._on_b1_press)
            click1.connect("released", self._on_b1_release)
            self.area.add_controller(click1)

            click3 = Gtk.GestureClick(button=3)
            click3.connect("pressed", self._on_b3_press)
            self.area.add_controller(click3)

            motion = Gtk.EventControllerMotion()
            motion.connect("enter", self._on_motion)
            motion.connect("motion", self._on_motion)
            motion.connect("leave", self._on_leave)
            self.area.add_controller(motion)

            self.win.present()
            self._apply_input_region(True)

        def _apply_input_region(self, clickable: bool = True):
            try:
                surf = self.win.get_surface()
                if surf:
                    if clickable:
                        rect = self._cairo.RectangleInt(PAD, PAD, self.w - PAD * 2, self.h - PAD * 2)
                        surf.set_input_region(self._cairo.Region(rect))
                    else:
                        surf.set_input_region(self._cairo.Region())
            except Exception:
                pass

        def set_input_active(self, active: bool = True):
            self._apply_input_region(active)

        @classmethod
        def screen_size(cls):
            cls._ensure_init()
            from gi.repository import Gdk
            disp = Gdk.Display.get_default()
            mons = disp.get_monitors() if disp else None
            if mons and mons.get_n_items() > 0:
                geo = mons.get_item(0).get_geometry()
                return geo.width, geo.height
            return 1920, 1080

        def _on_draw(self, _area, cr, _w, _h):
            cr.set_operator(self._cairo.OPERATOR_SOURCE)
            cr.set_source_rgba(0, 0, 0, 0)
            cr.paint()
            if self._surf is not None:
                cr.set_operator(self._cairo.OPERATOR_OVER)
                cr.set_source_surface(self._surf, 0, 0)
                cr.paint()

        def _hypr_cursor(self):
            if self._hypr_sock:
                try:
                    with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as s:
                        s.connect(self._hypr_sock)
                        s.sendall(b"cursorpos")
                        x_s, y_s = s.recv(64).decode().split(",")
                        return int(x_s), int(y_s)
                except Exception:
                    pass
            return None

        def _ev(self, wx, wy):
            hc = self._hypr_cursor()
            rx, ry = hc if hc else (int(self._pos[0] + wx), int(self._pos[1] + wy))
            self._ptr = (rx, ry)
            return type("Ev", (), {"x_root": rx, "y_root": ry})()

        def _on_b1_press(self, _g, _n, wx, wy):
            self._btn1 = True
            if "<Button-1>" in self._cbs:
                self._cbs["<Button-1>"](self._ev(wx, wy))

        def _on_b1_release(self, _g, _n, wx, wy):
            if not self._btn1:
                return
            self._btn1 = False
            if "<ButtonRelease-1>" in self._cbs:
                self._cbs["<ButtonRelease-1>"](self._ev(wx, wy))

        def _on_b3_press(self, _g, _n, wx, wy):
            if "<Button-3>" in self._cbs:
                self._cbs["<Button-3>"](self._ev(wx, wy))

        def _on_motion(self, c, wx, wy):
            if self._btn1:
                state = c.get_current_event_state()
                if not (state & self._Gdk.ModifierType.BUTTON1_MASK):
                    self._on_b1_release(None, 0, wx, wy)
                    return
            ev = self._ev(wx, wy)
            if self._btn1 and "<B1-Motion>" in self._cbs:
                self._cbs["<B1-Motion>"](ev)

        def _on_leave(self, _c):
            if not self._btn1:
                self._ptr = (-1000, -1000)

        def bind(self, seq, fn):
            self._cbs[seq] = fn

        def after(self, ms, fn):
            self._GLib.timeout_add(ms, lambda: (fn(), False)[1])

        def winfo_pointerxy(self):
            hc = self._hypr_cursor()
            return hc if hc else self._ptr

        def update(self, img, x, y):
            nx, ny = int(x), int(y)
            if (nx, ny) != self._pos:
                self._pos = (nx, ny)
                self._LS.set_margin(self.win, self._LS.Edge.LEFT, nx)
                self._LS.set_margin(self.win, self._LS.Edge.TOP, ny)
            self._buf = rgba_to_bgra_premul(img)
            self._surf = self._cairo.ImageSurface.create_for_data(
                memoryview(self._buf), self._cairo.FORMAT_ARGB32, self.w, self.h, self.w * 4
            )
            self.area.queue_draw()

        def destroy(self):
            self.win.destroy()
            if self._loop.is_running():
                self._loop.quit()

        def mainloop(self):
            self._loop.run()




# ---------------------------------------------------------------------------
# VAD & Audio Utilities
# ---------------------------------------------------------------------------
SAMPLE_RATE = 16000

class AudioMuter:
    """Mutes background application audio sessions while recording and restores them on finish."""

    def __init__(self):
        self.muted_controls = []
        self._lock = threading.Lock()

    def mute_others(self):
        with self._lock:
            # If already muted, avoid double muting or losing tracking
            if self.muted_controls:
                return
            try:
                my_pid = os.getpid()
                if IS_WIN:
                    import comtypes
                    from pycaw.pycaw import AudioUtilities, ISimpleAudioVolume
                    comtypes.CoInitialize()
                    sessions = AudioUtilities.GetAllSessions()
                    for session in sessions:
                        try:
                            proc = session.Process
                            if proc and proc.pid == my_pid:
                                continue
                            vol = session._ctl.QueryInterface(ISimpleAudioVolume)
                            if vol.GetMute() == 0:
                                vol.SetMute(1, None)
                                self.muted_controls.append(vol)
                        except Exception:
                            pass
                elif shutil.which("pactl"):
                    import json
                    raw = subprocess.check_output(["pactl", "-f", "json", "list", "sink-inputs"], timeout=1.0)
                    for item in json.loads(raw):
                        props = item.get("properties") or {}
                        if item.get("mute") or props.get("application.process.id") == str(my_pid):
                            continue
                        if "python" in (props.get("node.name") or "").lower():
                            continue
                        idx = str(item["index"])
                        subprocess.run(["pactl", "set-sink-input-mute", idx, "1"], check=False)
                        self.muted_controls.append(idx)
                logger.info(f"Muted {len(self.muted_controls)} background audio session(s).")
            except Exception as e:
                logger.warning(f"AudioMuter mute error: {e}")

    def unmute_all(self):
        with self._lock:
            if not self.muted_controls:
                return
            count = 0
            for ctrl in self.muted_controls:
                try:
                    if IS_WIN:
                        ctrl.SetMute(0, None)
                    else:
                        subprocess.run(["pactl", "set-sink-input-mute", str(ctrl), "0"], check=False)
                    count += 1
                except Exception:
                    pass
            self.muted_controls.clear()
            logger.info(f"Restored/unmuted {count} background audio session(s).")


def play_click(kind: str = "start"):
    """Plays a soft, pleasant tactile click via sounddevice instead of harsh winsound motherboard beeps."""
    def _run():
        try:
            if kind == "start":
                freq, duration, volume = 1350, 0.016, 0.08
            elif kind == "stop":
                freq, duration, volume = 850, 0.018, 0.07
            else:  # cancel / error
                freq, duration, volume = 480, 0.022, 0.06

            t = np.linspace(0, duration, int(SAMPLE_RATE * duration), endpoint=False)
            decay = np.exp(-t * 220)
            wave = (np.sin(2 * np.pi * freq * t) * decay * volume).astype(np.float32)
            sd.play(wave, samplerate=SAMPLE_RATE)
            sd.wait()
        except Exception:
            pass

    threading.Thread(target=_run, daemon=True).start()


def paste_text(text: str, target: int = 0):
    """Copies text to clipboard and injects it into the active window on Windows or Linux."""
    if IS_WIN:
        subprocess.run(["clip"], input=text.encode("utf-16le"), check=True)
        if target and user32.IsWindow(target):
            try:
                user32.SetForegroundWindow(target)
            except Exception:
                pass
        time.sleep(0.04)
        user32.keybd_event(0x11, 0, 0, 0)
        user32.keybd_event(0x56, 0, 0, 0)
        user32.keybd_event(0x56, 0, 0x0002, 0)
        user32.keybd_event(0x11, 0, 0x0002, 0)
    else:
        data = text.encode("utf-8")
        for clip_cmd in (["wl-copy"], ["xclip", "-selection", "clipboard"], ["xsel", "-b", "-i"]):
            if shutil.which(clip_cmd[0]):
                subprocess.run(clip_cmd, input=data, check=False, timeout=1.0)
                break
        if shutil.which("wl-copy"):
            subprocess.run(["wl-copy", "--primary"], input=data, check=False, timeout=1.0)
        time.sleep(0.02)
        if shutil.which("hyprctl"):
            lua_paste = (
                "local w = hl.get_active_window(); local term = false; "
                "if w and w.tags then for _, t in ipairs(w.tags) do "
                'if t:gsub("%*$", "") == "terminal" then term = true break end end end; '
                'local m = term and "SHIFT" or "CTRL"; local k = term and "Insert" or "V"; '
                'hl.dispatch(hl.dsp.send_key_state({ mods = m, key = k, state = "down" })); '
                'hl.timer(function() hl.dispatch(hl.dsp.send_key_state({ mods = m, key = k, state = "up" })) end, { timeout = 40, type = "oneshot" })'
            )
            res = subprocess.run(["hyprctl", "eval", lua_paste], capture_output=True, text=True)
            if res.returncode == 0 and "ok" in (res.stdout or "").lower():
                return
            if subprocess.run(
                ["hyprctl", "dispatch", "sendshortcut", "CTRL, V, activewindow"],
                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=False
            ).returncode == 0:
                return
        if shutil.which("wtype") and subprocess.run(
            ["wtype", "-M", "ctrl", "-k", "v", "-m", "ctrl"], check=False
        ).returncode == 0:
            return
        if shutil.which("xdotool"):
            subprocess.run(["xdotool", "key", "--clearmodifiers", "ctrl+v"], check=False)


def trim_silence(audio: np.ndarray, sample_rate: int = 16000, threshold_db: float = -46.0) -> np.ndarray:
    """Trims leading and trailing silence using adaptive RMS energy gating."""
    if len(audio) == 0:
        return audio
    frame_len = int(sample_rate * 0.02)  # 20ms frames
    num_frames = len(audio) // frame_len
    if num_frames == 0:
        return audio
    frames = audio[:num_frames * frame_len].reshape(num_frames, frame_len)
    rms = np.sqrt(np.mean(frames ** 2, axis=1) + 1e-9)
    db = 20.0 * np.log10(rms)
    noise_floor_db = float(np.percentile(db, 15))
    eff_threshold_db = max(threshold_db, min(-28.0, noise_floor_db + 8.0))
    voiced = np.where(db > eff_threshold_db)[0]
    if len(voiced) == 0:
        return audio
    pad = int(sample_rate * 0.08)  # 80ms padding
    start_idx = max(0, voiced[0] * frame_len - pad)
    end_idx = min(len(audio), (voiced[-1] + 1) * frame_len + pad)
    return audio[start_idx:end_idx]


# ---------------------------------------------------------------------------
# Push-to-Talk State Controller
# ---------------------------------------------------------------------------
class PttController:
    """Manages Push-To-Talk (hold > 300ms) vs Tap-To-Lock (short tap < 300ms)."""
    HOLD_THRESHOLD = 0.30

    def __init__(self, on_start, on_stop):
        self.on_start = on_start
        self.on_stop = on_stop
        self.is_recording = False
        self.is_locked = False
        self.press_time = 0.0
        self.lock = threading.Lock()

    def on_press(self, now: float = None):
        with self.lock:
            if not self.is_recording:
                self.press_time = time.perf_counter() if now is None else now
                self.is_recording = True
                self.is_locked = False
                self.on_start()

    def on_release(self, now: float = None):
        with self.lock:
            if not self.is_recording:
                return
            t = time.perf_counter() if now is None else now
            duration = t - self.press_time
            if self.is_locked or duration >= self.HOLD_THRESHOLD:
                # Held PTT or stopping locked hands-free -> finish and paste
                self.is_recording = False
                self.is_locked = False
                self.on_stop()
            else:
                # Quick initial tap (< 300ms) -> lock into hands-free mode
                self.is_locked = True

    def toggle(self):
        with self.lock:
            if not self.is_recording:
                self.is_recording = True
                self.is_locked = True
                self.on_start()
            else:
                self.is_recording = False
                self.is_locked = False
                self.on_stop()

    def cancel(self):
        with self.lock:
            self.is_recording = False
            self.is_locked = False


# ---------------------------------------------------------------------------
# Look & feel
# ---------------------------------------------------------------------------
SS = 3                       # supersampling factor for anti-aliasing

PAD = 30                     # room around the pill for shadow / glow / spring overshoot
IDLE_W, IDLE_H = 70, 26
ACT_W, ACT_H = 190, 46
IDLE_HIDE_SECONDS = 300.0    # hide pill after 5 minutes of no use
WIN_W, WIN_H = ACT_W + PAD * 2, ACT_H + PAD * 2

NUM_BARS = 21
BAR_SPACING = 7.5
BAR_W = 3.4
MAX_BAR_H = ACT_H - 14

BG = (24, 24, 27)
IDLE_COL = (150, 156, 168)
WHITE = (255, 255, 255)
CYAN = (56, 189, 248)
VIOLET = (167, 139, 250)
PINK = (244, 114, 182)
GREEN = (74, 222, 128)
AURORA = [CYAN, VIOLET, PINK]

SPRING_K, SPRING_C = 260.0, 21.0   # slightly under-damped = a little bounce


def lerp(a, b, t):
    return a + (b - a) * t


def clamp(x, lo=0.0, hi=1.0):
    return lo if x < lo else hi if x > hi else x


def lerp_color(c1, c2, t):
    return tuple(lerp(a, b, t) for a, b in zip(c1, c2))


def aurora(p):
    p %= 1.0
    x = p * 3
    i = int(x)
    f = x - i
    f = f * f * (3 - 2 * f)
    return lerp_color(AURORA[i % 3], AURORA[(i + 1) % 3], f)


def rgb(c):
    return tuple(int(clamp(v, 0, 255)) for v in c)


class WisprPillApp:
    def __init__(self):
        if IS_WIN:
            self.root = tk.Tk()
            self.root.title("Wispr Flow")

            sw = self.root.winfo_screenwidth()
            sh = self.root.winfo_screenheight()
            self.x = (sw - WIN_W) // 2
            self.y = sh - WIN_H - 70

            self.root.geometry(f"{WIN_W}x{WIN_H}+{self.x}+{self.y}")
            self.root.overrideredirect(True)
            self.root.attributes("-topmost", True)
            self.root.update()

            # Turn the Tk window into a click-through-where-transparent, never-steals-focus layered window
            self.hwnd = user32.GetParent(self.root.winfo_id()) or self.root.winfo_id()
            ex = user32.GetWindowLongPtrW(self.hwnd, GWL_EXSTYLE)
            ex |= WS_EX_LAYERED | WS_EX_TOOLWINDOW | WS_EX_NOACTIVATE | WS_EX_TOPMOST
            user32.SetWindowLongPtrW(self.hwnd, GWL_EXSTYLE, ex)
            self.surface = LayeredSurface(self.hwnd, WIN_W, WIN_H)
        else:
            sw, sh = GtkPillBackend.screen_size()
            self.x = (sw - WIN_W) // 2
            self.y = sh - WIN_H - 70
            self.hwnd = 0
            self.root = self.surface = GtkPillBackend(WIN_W, WIN_H, self.x, self.y)

        # Audio / app state
        self.is_transcribing = False
        self.audio_queue = queue.Queue()
        self.stream = None
        self.last_target_hwnd = 0
        self.level_raw = 0.0
        self.done_t = None  # perf_counter timestamp of last successful paste
        self.model = None
        self.audio_muter = AudioMuter()

        # PTT Controller (<kbd>Ctrl + Space</kbd>)
        self.ptt = PttController(on_start=self.start_recording, on_stop=self.stop_and_paste)

        # Animation state
        self.expand, self.vel = 0.0, 0.0
        self.hover = 0.0
        self.level = 0.0
        self.bar_h = [BAR_W] * NUM_BARS
        self.col = IDLE_COL
        self.glow = 0.0
        self.glow_col = WHITE
        self.last_t = time.perf_counter()
        self.last_use_t = self.last_t
        self.hidden = False
        self.last_sig = None

        # Mouse state
        self.drag_off = (0, 0)
        self.press_xy = (0, 0)
        self.dragging = False
        self.dragged = False

        self.setup_controls()
        threading.Thread(target=self.warmup, daemon=True).start()

        if IS_WIN:
            self.track_focus()
        self.tick()

    # ------------------------------------------------------------------ input
    def handle_ipc_command(self, cmd: str):
        if cmd == "press":
            self.ptt.on_press()
        elif cmd == "release":
            self.ptt.on_release()
        elif cmd == "toggle":
            self.ptt.toggle()
        elif cmd == "cancel":
            self.cancel()

    def setup_controls(self):
        self.root.bind("<Button-1>", self.on_press)
        self.root.bind("<B1-Motion>", self.on_drag)
        self.root.bind("<ButtonRelease-1>", self.on_release)
        self.root.bind("<Button-3>", lambda e: (self.root.destroy(), sys.exit(0)))

        # Primary Push-To-Talk: Ctrl + Space
        # When space is pressed while ctrl is down:
        self.space_down = False

        if keyboard is not None:
            def on_key_event(e):
                if e.name == "space":
                    if e.event_type == "down":
                        if keyboard.is_pressed("ctrl") and not self.space_down:
                            self.space_down = True
                            self.ptt.on_press()
                    elif e.event_type == "up":
                        if self.space_down:
                            self.space_down = False
                            self.ptt.on_release()
                elif self.space_down and e.event_type == "up" and ("ctrl" in e.name or "control" in e.name):
                    # Also trigger release if Ctrl is released before Space during PTT
                    self.space_down = False
                    self.ptt.on_release()

            try:
                keyboard.hook(on_key_event)
                keyboard.add_hotkey("f8", self.ptt.toggle, suppress=False)
                keyboard.add_hotkey("esc", self.cancel, suppress=False)
            except Exception as e:
                logger.warning(f"Direct keyboard hook unavailable ({e}); using desktop/IPC binds.")

        if not IS_WIN:
            self._start_ipc_listener()
            if shutil.which("hyprctl"):
                py = sys.executable
                script = Path(__file__).resolve()
                lua_cmd = (
                    "if not _G.wf_binds_registered then "
                    "_G.wf_binds_registered = true; _G.wf_ptt_down = false; "
                    f'local p = function() _G.wf_ptt_down = true; hl.exec_cmd("{py} -S {script} --press") end; '
                    f'local r = function() if _G.wf_ptt_down then _G.wf_ptt_down = false; hl.exec_cmd("{py} -S {script} --release") end end; '
                    'hl.unbind("CTRL + SPACE"); '
                    'hl.bind("CTRL + SPACE", p, { description = "Whistle Flow (push-to-talk)" }); '
                    'hl.bind("CTRL + SPACE", r, { description = "Whistle Flow stop (push-to-talk)", release = true }); '
                    'hl.bind("SPACE", r, { release = true, non_consuming = true }); '
                    'hl.bind("CTRL + Control_L", r, { release = true, non_consuming = true }); '
                    'hl.bind("CTRL + Control_R", r, { release = true, non_consuming = true }); '
                    'hl.unbind("F8"); '
                    f'o.bind("F8", "Whistle Flow toggle", "{py} -S {script} --toggle"); '
                    "end"
                )
                res = subprocess.run(["hyprctl", "eval", lua_cmd], capture_output=True, text=True)
                if res.returncode != 0 or "ok" not in (res.stdout or "").lower():
                    binds = "; ".join([
                        "keyword unbind CTRL, SPACE",
                        f"keyword bind CTRL, SPACE, exec, \"{py}\" -S \"{script}\" --press",
                        f"keyword bindr CTRL, SPACE, exec, \"{py}\" -S \"{script}\" --release",
                        f"keyword bind , F8, exec, \"{py}\" -S \"{script}\" --toggle",
                        f"keyword bindn , Escape, exec, \"{py}\" -S \"{script}\" --cancel",
                    ])
                    subprocess.run(["hyprctl", "--batch", binds], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                logger.info("Registered Hyprland hotkeys (Ctrl+Space PTT/Tap-to-Lock, F8).")

    def _start_ipc_listener(self, sock_path: Path = SOCK_PATH):
        try:
            sock_path.unlink(missing_ok=True)
            srv = socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM)
            srv.bind(str(sock_path))

            def _listen():
                while True:
                    try:
                        data, _ = srv.recvfrom(64)
                        cmd = data.decode("utf-8", errors="ignore").strip()
                        self.handle_ipc_command(cmd)
                    except Exception:
                        break

            threading.Thread(target=_listen, daemon=True).start()
        except Exception as e:
            logger.warning(f"IPC socket setup error: {e}")

    def on_press(self, e):
        if self.hidden:
            return
        self.last_use_t = time.perf_counter()
        self.press_xy = (e.x_root, e.y_root)
        self.drag_off = (e.x_root - self.x, e.y_root - self.y)
        self.dragging = True
        self.dragged = False

    def on_drag(self, e):
        if self.hidden:
            return
        self.last_use_t = time.perf_counter()
        if abs(e.x_root - self.press_xy[0]) + abs(e.y_root - self.press_xy[1]) > 4:
            self.dragged = True
        if self.dragged:
            self.x = e.x_root - self.drag_off[0]
            self.y = e.y_root - self.drag_off[1]

    def on_release(self, e):
        if self.hidden:
            return
        self.last_use_t = time.perf_counter()
        self.dragging = False
        if not self.dragged:
            self.ptt.toggle()

    # ------------------------------------------------------------------ STT / audio
    def warmup(self):
        try:
            t0 = time.perf_counter()
            self.model = WhisperModel("tiny.en", device="cpu", compute_type="int8", local_files_only=True)
            segments, _ = self.model.transcribe(np.zeros(SAMPLE_RATE, dtype=np.float32), language="en", beam_size=1)
            list(segments)
            logger.info(f"Faster-Whisper INT8 model loaded and warmed up in {(time.perf_counter() - t0)*1000:.1f}ms.")
        except Exception as e:
            logger.warning(f"Faster-Whisper local load notice: {e}. Trying default loader...")
            try:
                self.model = WhisperModel("tiny.en", device="cpu", compute_type="int8")
                segments, _ = self.model.transcribe(np.zeros(SAMPLE_RATE, dtype=np.float32), language="en", beam_size=1)
                list(segments)
                logger.info("Faster-Whisper INT8 model loaded successfully.")
            except Exception as e2:
                logger.error(f"Faster-Whisper load error: {e2}")

    def track_focus(self):
        fg = user32.GetForegroundWindow()
        if fg and fg != self.hwnd and fg != self.root.winfo_id():
            self.last_target_hwnd = fg
        # Keep above everything without grabbing focus
        user32.SetWindowPos(self.hwnd, HWND_TOPMOST, 0, 0, 0, 0, SWP_NOMOVE | SWP_NOSIZE | SWP_NOACTIVATE)
        self.root.after(500, self.track_focus)

    def play_sound(self, kind: str = "start"):
        play_click(kind)

    def start_recording(self):
        if self.is_transcribing:
            return
        self.last_use_t = time.perf_counter()
        self.done_t = None
        self.audio_muter.mute_others()
        self.play_sound("start")
        logger.info("Recording started.")

        # Clear audio queue
        while not self.audio_queue.empty():
            self.audio_queue.get_nowait()

        # Audio capture callback
        def audio_cb(indata, frames, time_info, status):
            if self.ptt.is_recording:
                flat = indata.flatten().copy()
                self.audio_queue.put(flat)

                # Measure volume for live waveform
                rms = float(np.sqrt(np.mean(indata ** 2)))
                db = 20.0 * math.log10(rms + 1e-9)
                self.level_raw = clamp((db + 52.0) / 38.0)

        self.stream = sd.InputStream(samplerate=SAMPLE_RATE, channels=1, dtype="float32", callback=audio_cb)
        self.stream.start()

    def _close_stream(self):
        if self.stream:
            try:
                self.stream.stop()
                self.stream.close()
            except Exception:
                pass
            self.stream = None

    def cancel(self):
        if self.ptt.is_recording:
            self.ptt.cancel()
            self.level_raw = 0.0
            self._close_stream()
            self.audio_muter.unmute_all()
            while not self.audio_queue.empty():
                self.audio_queue.get_nowait()
            self.play_sound("cancel")
            logger.info("Recording cancelled by user.")

    def stop_and_paste(self):
        t_release = time.perf_counter()
        self.is_transcribing = True
        self.level_raw = 0.0
        self._close_stream()
        self.audio_muter.unmute_all()
        self.play_sound("stop")

        target = self.last_target_hwnd

        def _worker():
            pasted = False
            chunks = []
            while not self.audio_queue.empty():
                chunks.append(self.audio_queue.get_nowait())

            if chunks:
                audio = np.concatenate(chunks).flatten()
                rec_duration = len(audio) / SAMPLE_RATE
                trimmed = trim_silence(audio)
                trim_duration = len(trimmed) / SAMPLE_RATE
                logger.info(f"Key released. Total audio: {rec_duration:.2f}s (trimmed: {trim_duration:.2f}s). Decoding...")

                text = ""
                if len(trimmed) >= int(SAMPLE_RATE * 0.25):
                    t_decode_start = time.perf_counter()
                    try:
                        if self.model is not None:
                            segments, _ = self.model.transcribe(trimmed, language="en", beam_size=1)
                            text = " ".join(s.text.strip() for s in segments if s.text).strip()
                        decode_ms = (time.perf_counter() - t_decode_start) * 1000
                        logger.info(f"Decoded in {decode_ms:.1f}ms: '{text}'")
                    except Exception as err:
                        logger.error(f"Transcribe error: {err}", exc_info=True)

                if text:
                    t_paste_start = time.perf_counter()
                    paste_text(text, target)
                    pasted = True
                    total_latency_ms = (time.perf_counter() - t_release) * 1000
                    logger.info(f"Pasted in {(time.perf_counter() - t_paste_start)*1000:.1f}ms. Total latency: {total_latency_ms:.1f}ms")

            time.sleep(0.08)
            if pasted:
                self.done_t = time.perf_counter()
            self.is_transcribing = False

        threading.Thread(target=_worker, daemon=True).start()

    # ------------------------------------------------------------------ animation
    def tick(self):
        now = time.perf_counter()
        dt = min(0.05, max(0.001, now - self.last_t))
        self.last_t = now

        in_done = self.done_t is not None and (now - self.done_t) < 0.9
        active = self.ptt.is_recording or self.is_transcribing or in_done
        if active:
            self.last_use_t = now

        was_hidden = self.hidden
        self.hidden = not active and not self.dragging and (now - self.last_use_t) >= IDLE_HIDE_SECONDS
        if self.hidden != was_hidden:
            if hasattr(self.surface, "set_input_active"):
                self.surface.set_input_active(not self.hidden)

        # Spring for the expand/collapse (gives that little bounce)
        target = 1.0 if active else 0.0
        acc = SPRING_K * (target - self.expand) - SPRING_C * self.vel
        self.vel += acc * dt
        self.expand = clamp(self.expand + self.vel * dt, -0.2, 1.3)
        if abs(self.vel) < 1e-3 and abs(target - self.expand) < 1e-3:
            self.expand, self.vel = target, 0.0

        # Hover & fast-drag tracking (pointer inside the idle pill)
        px, py = self.root.winfo_pointerxy()
        if not IS_WIN and self.dragging and px >= 0 and py >= 0:
            self.on_drag(type("Ev", (), {"x_root": px, "y_root": py})())
        cxs, cys = self.x + WIN_W / 2, self.y + WIN_H / 2
        inside = not self.hidden and abs(px - cxs) < (IDLE_W / 2 + 10) and abs(py - cys) < (IDLE_H / 2 + 8) and not active
        self.hover += ((1.0 if inside else 0.0) - self.hover) * (1 - math.exp(-14 * dt))
        if abs(self.hover) < 1e-3:
            self.hover = 0.0

        # Mic level (fast attack, slow release)
        lt = self.level_raw if self.ptt.is_recording else 0.0
        self.level += (lt - self.level) * (1 - math.exp(-(28 if lt > self.level else 7) * dt))

        # Colour + glow targets
        if in_done:
            col_t = GREEN
            fade = math.exp(-(now - self.done_t) * 3.0)
            glow_t, glow_col_t = 0.8 * fade, GREEN
        elif self.is_transcribing:
            col_t = CYAN
            glow_t, glow_col_t = 0.55, aurora(now * 0.35)
        elif self.ptt.is_recording:
            col_t = WHITE
            glow_t, glow_col_t = 0.15 + 0.45 * self.level, (210, 200, 255)
        else:
            col_t = lerp_color(IDLE_COL, WHITE, self.hover * 0.8)
            glow_t, glow_col_t = 0.0, self.glow_col
        k = 1 - math.exp(-14 * dt)
        self.col = lerp_color(self.col, col_t, k)
        self.glow_col = lerp_color(self.glow_col, glow_col_t, 1 - math.exp(-12 * dt))
        self.glow += (glow_t - self.glow) * (1 - math.exp(-10 * dt))

        self.update_bars(now, dt, in_done)

        # Only redraw when something visibly changed
        sig = (self.hidden, round(self.expand, 3), round(self.hover, 3), round(self.glow, 3), self.x, self.y,
               tuple(int(v) for v in self.col), tuple(int(v) for v in self.glow_col),
               tuple(round(h, 1) for h in self.bar_h))
        if sig != self.last_sig:
            self.last_sig = sig
            self.surface.update(self.compose(now), self.x, self.y)
            delay = 15
        else:
            delay = 100 if self.hidden else 33
        self.root.after(delay, self.tick)

    def update_bars(self, now, dt, in_done):
        n = NUM_BARS
        for i in range(n):
            c = (i - (n - 1) / 2) / ((n - 1) / 2)  # -1 .. 1
            env = math.exp(-(c * 1.5) ** 2)
            if self.ptt.is_recording:
                wob = 0.6 + 0.4 * math.sin(now * 11 + i * 1.3) * math.sin(now * 5.3 + i * 0.7)
                breathe = 1.6 * env * (0.5 + 0.5 * math.sin(now * 3 + i * 0.4))
                tgt = BAR_W + breathe + (MAX_BAR_H - BAR_W) * self.level * env * wob
            elif self.is_transcribing:
                wave = 0.5 + 0.5 * math.sin(now * 7 - i * 0.55)
                tgt = BAR_W + 13 * wave * (0.35 + 0.65 * env)
            elif in_done:
                r = now - self.done_t
                ring = max(0.0, 1.0 - abs(abs(c) - r * 2.2) * 3.0) * math.exp(-r * 3.5)
                tgt = BAR_W + 18 * ring
            else:
                tgt = BAR_W
            rate = 45 if tgt > self.bar_h[i] else 12
            self.bar_h[i] += (tgt - self.bar_h[i]) * (1 - math.exp(-rate * dt))

    # ------------------------------------------------------------------ rendering
    def compose(self, now):
        W, H, S = WIN_W, WIN_H, SS
        if self.hidden:
            return Image.new("RGBA", (W, H), (0, 0, 0, 0))
        e = self.expand
        e_c = clamp(e)
        hv = self.hover

        pw = max(24.0, lerp(IDLE_W, ACT_W, e) + 14 * hv * (1 - e_c))
        ph = max(18.0, lerp(IDLE_H, ACT_H, e) + 3 * hv * (1 - e_c))
        ph *= 1 - min(0.08, abs(self.vel) * 0.02)  # tiny squash & stretch while moving
        cx, cy = W / 2, H / 2
        x0, y0, x1, y1 = cx - pw / 2, cy - ph / 2, cx + pw / 2, cy + ph / 2
        r = ph / 2

        canvas = Image.new("RGBA", (W, H), (0, 0, 0, 0))

        # Soft drop shadow
        sh = Image.new("L", (W, H), 0)
        ImageDraw.Draw(sh).rounded_rectangle((x0, y0 + 4, x1, y1 + 4), radius=r, fill=120)
        sh = sh.filter(ImageFilter.GaussianBlur(7))
        shadow = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        shadow.putalpha(sh)
        canvas = Image.alpha_composite(canvas, shadow)

        # Coloured glow
        if self.glow > 0.01:
            gm = Image.new("L", (W, H), 0)
            ImageDraw.Draw(gm).rounded_rectangle((x0 - 2, y0 - 2, x1 + 2, y1 + 2), radius=r + 2,
                                                 fill=int(clamp(self.glow) * 210))
            gm = gm.filter(ImageFilter.GaussianBlur(10))
            glow = Image.new("RGBA", (W, H), rgb(self.glow_col) + (0,))
            glow.putalpha(gm)
            canvas = Image.alpha_composite(canvas, glow)

        # Pill body + border + bars
        big = Image.new("RGBA", (W * S, H * S), (0, 0, 0, 0))
        d = ImageDraw.Draw(big)
        border_a = int(lerp(120, 235, e_c) + 25 * hv)
        d.rounded_rectangle((x0 * S, y0 * S, x1 * S, y1 * S), radius=r * S, fill=BG + (248,),
                            outline=(255, 255, 255, border_a), width=int(1.6 * S))

        avail = pw / 2 - 15
        max_h = ph - 10
        for i in range(NUM_BARS):
            off = (i - (NUM_BARS - 1) / 2) * BAR_SPACING
            vis = clamp((avail - abs(off)) / BAR_SPACING + 0.5)
            if vis <= 0.01:
                continue
            h = min(max(self.bar_h[i], BAR_W), max_h)
            bx = cx + off
            if self.is_transcribing:
                col = aurora(now * 0.5 - i * 0.045)
            else:
                col = self.col
            alpha = int(255 * vis * lerp(0.8, 1.0, e_c))
            d.rounded_rectangle(((bx - BAR_W / 2) * S, (cy - h / 2) * S, (bx + BAR_W / 2) * S, (cy + h / 2) * S),
                                radius=BAR_W / 2 * S, fill=rgb(col) + (alpha,))

        big = big.resize((W, H), Image.LANCZOS)
        return Image.alpha_composite(canvas, big)

    def run(self):
        self.root.mainloop()


if __name__ == "__main__":
    if IS_WIN:
        kernel32 = ctypes.windll.kernel32
        mutex = kernel32.CreateMutexW(None, False, "WhistleFlowSingleInstanceMutex")
        ERROR_ALREADY_EXISTS = 183
        if kernel32.GetLastError() == ERROR_ALREADY_EXISTS:
            # Another instance is already running
            sys.exit(0)
    else:
        import fcntl
        _lock_file = open(LOCK_PATH, "w")
        try:
            fcntl.flock(_lock_file, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            sys.exit(0)
    WisprPillApp().run()
