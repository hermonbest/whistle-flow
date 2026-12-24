import os
import sys
import socket
import gc
import io

IS_WIN = sys.platform == "win32"
_RUNTIME_DIR_STR = os.environ.get("XDG_RUNTIME_DIR") or "/tmp"

if not IS_WIN and __name__ == "__main__" and len(sys.argv) > 1 and sys.argv[1] in ("--press", "--release", "--toggle", "--cancel", "--wake"):
    try:
        socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM).sendto(
            sys.argv[1].lstrip("-").encode("utf-8"), f"{_RUNTIME_DIR_STR}/whistle_flow.sock"
        )
    except Exception:
        pass
    os._exit(0)
import math
import re
import time

_PROCESS_T0 = time.perf_counter()
import wave
import queue
import json
import argparse
import logging
import faulthandler
import threading
import subprocess
import ctypes
if IS_WIN:
    import winsound
else:
    winsound = None
    import shutil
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
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
    handlers=[
        logging.FileHandler(str(LOG_FILE), encoding="utf-8"),
        logging.StreamHandler(sys.stdout)
    ]
)
logger = logging.getLogger("whistle_flow")
logger.info("Whistle Flow engine initialized.")

CRASH_LOG_FILE = Path(__file__).resolve().parent / "whisper_flow_crash.log"
try:
    _crash_fh = open(CRASH_LOG_FILE, "a", encoding="utf-8")
    faulthandler.enable(file=_crash_fh, all_threads=True)
except Exception:
    pass


def _log_unhandled_exception(exc_type, exc_value, exc_tb):
    if issubclass(exc_type, KeyboardInterrupt):
        sys.__excepthook__(exc_type, exc_value, exc_tb)
        return
    logger.critical("Unhandled exception", exc_info=(exc_type, exc_value, exc_tb))


sys.excepthook = _log_unhandled_exception
if hasattr(threading, "excepthook"):
    threading.excepthook = lambda args: _log_unhandled_exception(args.exc_type, args.exc_value, args.exc_traceback)

_sd_lock = threading.Lock()

import numpy as np
import sounddevice as sd
from PIL import Image, ImageDraw, ImageFilter, ImageFont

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
    kernel32 = ctypes.windll.kernel32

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
    user32.OpenClipboard.argtypes = [ctypes.c_void_p]
    user32.OpenClipboard.restype = wintypes.BOOL
    user32.EmptyClipboard.restype = wintypes.BOOL
    user32.SetClipboardData.argtypes = [wintypes.UINT, ctypes.c_void_p]
    user32.SetClipboardData.restype = ctypes.c_void_p
    user32.CloseClipboard.restype = wintypes.BOOL
    kernel32.GlobalAlloc.argtypes = [wintypes.UINT, ctypes.c_size_t]
    kernel32.GlobalAlloc.restype = ctypes.c_void_p
    kernel32.GlobalLock.argtypes = [ctypes.c_void_p]
    kernel32.GlobalLock.restype = ctypes.c_void_p
    kernel32.GlobalUnlock.argtypes = [ctypes.c_void_p]
    kernel32.GlobalUnlock.restype = wintypes.BOOL
    gdi32.CreateCompatibleDC.argtypes = [ctypes.c_void_p]
    gdi32.CreateCompatibleDC.restype = ctypes.c_void_p
    gdi32.SelectObject.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
    gdi32.SelectObject.restype = ctypes.c_void_p

    CF_UNICODETEXT = 13
    GMEM_MOVEABLE = 0x0002

    def set_clipboard_text(text: str) -> bool:
        """Copy Unicode text to Windows clipboard in < 0.5 ms without spawning clip.exe."""
        data = (text + "\0").encode("utf-16-le")
        for _ in range(3):
            if user32.OpenClipboard(None):
                try:
                    user32.EmptyClipboard()
                    hmem = kernel32.GlobalAlloc(GMEM_MOVEABLE, len(data))
                    if not hmem:
                        return False
                    ptr = kernel32.GlobalLock(hmem)
                    if not ptr:
                        return False
                    try:
                        ctypes.memmove(ptr, data, len(data))
                    finally:
                        kernel32.GlobalUnlock(hmem)
                    user32.SetClipboardData(CF_UNICODETEXT, hmem)
                    return True
                finally:
                    user32.CloseClipboard()
            time.sleep(0.002)
        return False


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

    user32.CallNextHookEx.argtypes = [ctypes.c_void_p, ctypes.c_int, wintypes.WPARAM, wintypes.LPARAM]
    user32.CallNextHookEx.restype = ctypes.c_ssize_t
    user32.SetWindowsHookExW.argtypes = [ctypes.c_int, ctypes.c_void_p, ctypes.c_void_p, wintypes.DWORD]
    user32.SetWindowsHookExW.restype = ctypes.c_void_p
    user32.UnhookWindowsHookEx.argtypes = [ctypes.c_void_p]
    user32.UnhookWindowsHookEx.restype = wintypes.BOOL
    user32.GetMessageW.argtypes = [ctypes.POINTER(wintypes.MSG), ctypes.c_void_p, wintypes.UINT, wintypes.UINT]
    user32.GetMessageW.restype = wintypes.BOOL
    user32.PostThreadMessageW.argtypes = [wintypes.DWORD, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
    user32.PostThreadMessageW.restype = wintypes.BOOL
    user32.GetAsyncKeyState.argtypes = [ctypes.c_int]
    user32.GetAsyncKeyState.restype = ctypes.c_short

    WH_KEYBOARD_LL = 13
    WM_KEYDOWN = 0x0100
    WM_KEYUP = 0x0101
    WM_SYSKEYDOWN = 0x0104
    WM_SYSKEYUP = 0x0105
    WM_QUIT = 0x0012
    VK_LWIN = 0x5B
    VK_RWIN = 0x5C
    VK_H = 0x48

    class KBDLLHOOKSTRUCT(ctypes.Structure):
        _fields_ = [
            ("vkCode", wintypes.DWORD),
            ("scanCode", wintypes.DWORD),
            ("flags", wintypes.DWORD),
            ("time", wintypes.DWORD),
            ("dwExtraInfo", ctypes.POINTER(ctypes.c_ulong)),
        ]

    class WinHotKeyHook:
        """Low-level Windows keyboard hook that intercepts and suppresses Win+H."""

        def __init__(self, on_win_h, on_win_h_up=None):
            self.on_win_h = on_win_h
            self.on_win_h_up = on_win_h_up
            self._hook_id = None
            self._thread = None
            self._thread_id = None
            self._proc = None
            self._win_down = False
            self._h_suppressed = False
            self._stop_requested = False

        def handle_key_event(self, msg: int, vk_code: int, win_key_state: bool | None = None) -> bool:
            """Return True if the event should be suppressed (Win+H)."""
            if vk_code in (VK_LWIN, VK_RWIN):
                if msg in (WM_KEYDOWN, WM_SYSKEYDOWN):
                    self._win_down = True
                elif msg in (WM_KEYUP, WM_SYSKEYUP):
                    self._win_down = False
                    if self._h_suppressed:
                        self._h_suppressed = False
                        if self.on_win_h_up:
                            try:
                                self.on_win_h_up()
                            except Exception as e:
                                logger.error(f"Win+H release callback error: {e}")
                return False

            is_win = self._win_down if win_key_state is None else (win_key_state or False)
            if win_key_state is False:
                self._win_down = False
            if vk_code == VK_H:
                if msg in (WM_KEYDOWN, WM_SYSKEYDOWN) and is_win:
                    if not self._h_suppressed:
                        self._h_suppressed = True
                        try:
                            self.on_win_h()
                        except Exception as e:
                            logger.error(f"Win+H callback error: {e}")
                    return True
                if msg in (WM_KEYUP, WM_SYSKEYUP) and self._h_suppressed:
                    self._h_suppressed = False
                    if self.on_win_h_up:
                        try:
                            self.on_win_h_up()
                        except Exception as e:
                            logger.error(f"Win+H release callback error: {e}")
                    return True
            return False

        def start(self):
            if self._thread is not None:
                return
            self._stop_requested = False

            def _pump():
                self._thread_id = ctypes.windll.kernel32.GetCurrentThreadId()
                if self._stop_requested:
                    return
                hook_cb_type = ctypes.WINFUNCTYPE(ctypes.c_ssize_t, ctypes.c_int, wintypes.WPARAM, wintypes.LPARAM)

                def _ll_proc(n_code, w_param, l_param):
                    if n_code >= 0 and l_param:
                        kb = ctypes.cast(l_param, ctypes.POINTER(KBDLLHOOKSTRUCT)).contents
                        win_state = bool(
                            (user32.GetAsyncKeyState(VK_LWIN) & 0x8000)
                            or (user32.GetAsyncKeyState(VK_RWIN) & 0x8000)
                        )
                        if self.handle_key_event(int(w_param), int(kb.vkCode), win_key_state=win_state):
                            if int(w_param) in (WM_KEYDOWN, WM_SYSKEYDOWN):
                                # Inject harmless VK_NONAME keyup so Windows does not open Start Menu on Win release
                                user32.keybd_event(0xFC, 0, 0x0002, 0)
                            return 1
                    return user32.CallNextHookEx(self._hook_id, n_code, w_param, l_param)

                self._proc = hook_cb_type(_ll_proc)
                self._hook_id = user32.SetWindowsHookExW(WH_KEYBOARD_LL, self._proc, None, 0)
                if not self._hook_id:
                    logger.warning("Failed to install Win+H low-level keyboard hook.")
                    return
                msg = wintypes.MSG()
                while not self._stop_requested and user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
                    pass
                if self._hook_id:
                    user32.UnhookWindowsHookEx(self._hook_id)
                    self._hook_id = None

            self._thread = threading.Thread(target=_pump, daemon=True)
            self._thread.start()

        def stop(self):
            self._stop_requested = True
            if self._thread_id:
                try:
                    user32.PostThreadMessageW(self._thread_id, WM_QUIT, 0, 0)
                except Exception:
                    pass
            self._thread = None
            self._thread_id = None

    GWL_EXSTYLE = -20
    WS_EX_TOPMOST = 0x00000008
    WS_EX_TOOLWINDOW = 0x00000080
    WS_EX_LAYERED = 0x00080000
    WS_EX_NOACTIVATE = 0x08000000
    HWND_TOPMOST = -1
    SWP_NOSIZE, SWP_NOMOVE, SWP_NOACTIVATE = 0x0001, 0x0002, 0x0010

    class LayeredSurface:
        """Pushes RGBA/BGRA images to a window with true per-pixel alpha (smooth edges, soft shadow)."""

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
            self._out = np.empty((h, w, 4), dtype=np.uint8)

        def update_bgra(self, bgra: np.ndarray, x, y):
            ctypes.memmove(self.bits, bgra.ctypes.data, bgra.nbytes)
            pt = wintypes.POINT(int(x), int(y))
            user32.UpdateLayeredWindow(self.hwnd, self.hdc_screen, ctypes.byref(pt), ctypes.byref(self.size),
                                       self.hdc_mem, ctypes.byref(self.src), 0, ctypes.byref(self.blend), 2)

        def update(self, img, x, y):
            out = rgba_to_bgra_premul(img)
            self.update_bgra(out, x, y)
else:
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

        def update_bgra(self, bgra: np.ndarray, x, y):
            nx, ny = int(x), int(y)
            if (nx, ny) != self._pos:
                self._pos = (nx, ny)
                self._LS.set_margin(self.win, self._LS.Edge.LEFT, nx)
                self._LS.set_margin(self.win, self._LS.Edge.TOP, ny)
            self._buf = np.ascontiguousarray(bgra)
            self._surf = self._cairo.ImageSurface.create_for_data(
                memoryview(self._buf), self._cairo.FORMAT_ARGB32, self.w, self.h, self.w * 4
            )
            self.area.queue_draw()

        def update(self, img, x, y):
            self.update_bgra(rgba_to_bgra_premul(img), x, y)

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
    """Plays a soft tactile click via in-memory WAV + winsound (avoids PortAudio thread contention)."""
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
            samples = (np.sin(2 * np.pi * freq * t) * decay * volume * 32767.0).astype(np.int16)
            if winsound is not None:
                buf = io.BytesIO()
                with wave.open(buf, "wb") as wf:
                    wf.setnchannels(1)
                    wf.setsampwidth(2)
                    wf.setframerate(SAMPLE_RATE)
                    wf.writeframes(samples.tobytes())
                winsound.PlaySound(buf.getvalue(), winsound.SND_MEMORY | winsound.SND_NODEFAULT)
            else:
                wave_f32 = (np.sin(2 * np.pi * freq * t) * decay * volume).astype(np.float32)
                sd.play(wave_f32, samplerate=SAMPLE_RATE, blocking=False)
        except Exception:
            pass

    threading.Thread(target=_run, daemon=True).start()


def paste_text(text: str, target: int = 0):
    """Copies text to clipboard and injects it into the active window on Windows or Linux."""
    if IS_WIN:
        if not set_clipboard_text(text):
            subprocess.run(
                ["clip"],
                input=text.encode("utf-16le"),
                check=True,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000),
            )
        if target and user32.IsWindow(target) and user32.GetForegroundWindow() != target:
            try:
                user32.SetForegroundWindow(target)
                time.sleep(0.01)
            except Exception:
                pass
        # Inject Ctrl + V
        user32.keybd_event(0x11, 0, 0, 0)
        user32.keybd_event(0x56, 0, 0, 0)
        user32.keybd_event(0x56, 0, 0x0002, 0)
        user32.keybd_event(0x11, 0, 0x0002, 0)
    else:
        data = text.encode("utf-8")
        if shutil.which("wl-copy"):
            p1 = subprocess.Popen(["wl-copy"], stdin=subprocess.PIPE)
            p2 = subprocess.Popen(["wl-copy", "--primary"], stdin=subprocess.PIPE)
            for p in (p1, p2):
                try:
                    p.communicate(input=data, timeout=0.8)
                except Exception:
                    p.kill()
        else:
            for clip_cmd in (["xclip", "-selection", "clipboard"], ["xsel", "-b", "-i"]):
                if shutil.which(clip_cmd[0]):
                    subprocess.run(clip_cmd, input=data, check=False, timeout=0.8)
                    break
        time.sleep(0.01)
        lua_paste = (
            "local w = hl.get_active_window(); local term = false; "
            "if w and w.tags then for _, t in ipairs(w.tags) do "
            'if t:gsub("%*$", "") == "terminal" then term = true break end end end; '
            'local m = term and "SHIFT" or "CTRL"; local k = term and "Insert" or "V"; '
            'hl.dispatch(hl.dsp.send_key_state({ mods = m, key = k, state = "down" })); '
            'hl.timer(function() hl.dispatch(hl.dsp.send_key_state({ mods = m, key = k, state = "up" })) end, { timeout = 40, type = "oneshot" })'
        )
        sig = os.environ.get("HYPRLAND_INSTANCE_SIGNATURE")
        if sig:
            hypr_sock = f"{_RUNTIME_DIR_STR}/hypr/{sig}/.socket.sock"
            try:
                with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as s:
                    s.settimeout(0.3)
                    s.connect(hypr_sock)
                    s.sendall(f"eval {lua_paste}".encode("utf-8"))
                    reply = s.recv(128).decode("utf-8", errors="ignore")
                    if "ok" in reply.lower():
                        return
            except Exception:
                pass
        if shutil.which("hyprctl"):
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


WAKE_PHRASE = "start dictating"
WAKE_PHRASE_VARIANTS = (
    "start dictating",
    "started dictating",
    "starting dictating",
    "start dictation",
)
WAKE_SPEECH_DB = -38.0
WAKE_WINDOW_SEC = 2.5
WAKE_INACTIVITY_SEC = 60.0


def is_wake_timed_out(last_activity_t: float, now: float, timeout_sec: float = WAKE_INACTIVITY_SEC) -> bool:
    """Return True when always-listening mode has been idle for at least timeout_sec."""
    return (now - last_activity_t) >= timeout_sec


def audio_rms_db(audio: np.ndarray) -> float:
    """Return RMS energy in dBFS for a float32 audio array."""
    if len(audio) == 0:
        return -180.0
    rms = float(np.sqrt(np.mean(audio ** 2)))
    return 20.0 * math.log10(rms + 1e-9)


def normalize_wake_text(text: str) -> str:
    """Lowercase and strip punctuation for reliable wake phrase matching."""
    cleaned = re.sub(r"[^a-z0-9\s]+", " ", (text or "").lower())
    return " ".join(cleaned.split())


def contains_wake_phrase(text: str, phrase: str = WAKE_PHRASE) -> bool:
    """Return True when the normalized transcription contains the wake phrase or a close variant."""
    norm_text = normalize_wake_text(text)
    if not norm_text:
        return False
    if phrase != WAKE_PHRASE:
        norm_phrase = normalize_wake_text(phrase)
        return bool(norm_phrase and norm_phrase in norm_text)
    return any(variant in norm_text for variant in WAKE_PHRASE_VARIANTS)


class AudioRingBuffer:
    """Thread-safe fixed-capacity float32 rolling audio buffer."""

    def __init__(self, capacity_samples: int):
        self.capacity = int(capacity_samples)
        self._buf = np.zeros(0, dtype=np.float32)
        self._lock = threading.Lock()

    def append(self, chunk: np.ndarray):
        flat = np.asarray(chunk, dtype=np.float32).flatten()
        if len(flat) == 0:
            return
        with self._lock:
            if len(flat) >= self.capacity:
                self._buf = flat[-self.capacity :].copy()
            else:
                combined = np.concatenate((self._buf, flat))
                if len(combined) > self.capacity:
                    combined = combined[-self.capacity :]
                self._buf = combined

    def get_audio(self) -> np.ndarray:
        with self._lock:
            return self._buf.copy()

    def clear(self):
        with self._lock:
            self._buf = np.zeros(0, dtype=np.float32)


class SilenceEndpointer:
    """Detects speech onset followed by sustained silence to auto-stop hands-free dictation."""

    def __init__(
        self,
        speech_db: float = -35.0,
        silence_sec: float = 2.0,
        no_speech_timeout_sec: float = 8.0,
        max_duration_sec: float = 60.0,
    ):
        self.speech_db = speech_db
        self.silence_sec = silence_sec
        self.no_speech_timeout_sec = no_speech_timeout_sec
        self.max_duration_sec = max_duration_sec
        self.started_t = None
        self.speech_started = False
        self.silence_since_t = None
        self.triggered = False

    def reset(self, now: float | None = None):
        self.started_t = time.perf_counter() if now is None else now
        self.speech_started = False
        self.silence_since_t = None
        self.triggered = False

    def update(self, rms_db: float, now: float | None = None) -> str | None:
        if self.triggered:
            return None
        t = time.perf_counter() if now is None else now
        if self.started_t is None:
            self.started_t = t
        if (t - self.started_t) >= self.max_duration_sec:
            self.triggered = True
            return "stop" if self.speech_started else "timeout"
        if rms_db > self.speech_db:
            self.speech_started = True
            self.silence_since_t = None
            return None
        if self.speech_started:
            if self.silence_since_t is None:
                self.silence_since_t = t
            elif (t - self.silence_since_t) >= self.silence_sec:
                self.triggered = True
                return "stop"
        elif (t - self.started_t) >= self.no_speech_timeout_sec:
            self.triggered = True
            return "timeout"
        return None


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
                if self.on_start() is False:
                    self.is_recording = False
                    self.is_locked = False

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
                if self.on_start() is False:
                    self.is_recording = False
                    self.is_locked = False
            else:
                self.is_recording = False
                self.is_locked = False
                self.on_stop()

    def cancel(self):
        with self.lock:
            self.is_recording = False
            self.is_locked = False


# ---------------------------------------------------------------------------
# Configuration & Cactus Whistle Wake Engine
# ---------------------------------------------------------------------------
CONFIG_FILE = Path(__file__).resolve().parent / "config.json"


def load_config() -> dict:
    cfg = {"engine": "whisper"}
    if CONFIG_FILE.exists():
        try:
            with open(CONFIG_FILE, "r", encoding="utf-8") as f:
                cfg.update(json.load(f))
        except Exception as e:
            logger.warning(f"Error reading config: {e}")
    return cfg


def save_config(cfg: dict):
    try:
        with open(CONFIG_FILE, "w", encoding="utf-8") as f:
            json.dump(cfg, f, indent=2)
    except Exception as e:
        logger.warning(f"Error saving config: {e}")


class CactusWhistleEngine:
    """16.9 MB on-device Cactus Whistle engine with keyword biasing for wake detection."""

    def __init__(self, keywords=None):
        self.keywords = list(keywords) if keywords else [WAKE_PHRASE]
        self.model = None
        self._lock = threading.Lock()

    def load(self):
        with self._lock:
            if self.model is not None:
                return
            os.environ.setdefault("HF_HUB_OFFLINE", "1")
            import cactus
            try:
                self.model = cactus.Whistle()
            except Exception:
                os.environ["HF_HUB_OFFLINE"] = "0"
                self.model = cactus.Whistle()

    def transcribe(self, audio: np.ndarray, language: str = "en") -> str:
        if self.model is None:
            self.load()
        with self._lock:
            res = self.model.transcribe(
                audio.astype(np.float32, copy=False),
                language=language,
                keywords=self.keywords,
            )
            return (res.get("text") or "").strip()


class MoonshineStreamingEngine:
    """Low-latency local ONNX streaming dictation engine (21-84ms release-to-paste on AVX2 CPU)."""

    def __init__(self, arch_name: str = "small-streaming"):
        self.arch_name = arch_name
        self.transcriber = None
        self._stream = None
        self._lock = threading.Lock()
        self._mv = None

    def load(self):
        with self._lock:
            if self.transcriber is not None:
                return
            import moonshine_voice as mv
            from moonshine_voice.transcriber import Transcriber
            self._mv = mv
            arch = mv.string_to_model_arch(self.arch_name)
            model_path, _ = mv.get_model_for_language("en", arch)
            self.transcriber = Transcriber(model_path=model_path, model_arch=arch)

    def start_session(self):
        if self.transcriber is None:
            return False
        with self._lock:
            self._close_stream_locked()
            self._stream = self.transcriber.create_stream()
            self._stream.start()
            return True

    def feed(self, audio_chunk: np.ndarray) -> str:
        if audio_chunk is None or len(audio_chunk) == 0:
            return ""
        with self._lock:
            if self._stream is None:
                return ""
            self._stream.add_audio(audio_chunk.astype(np.float32, copy=False).tolist(), SAMPLE_RATE)
            res = self._stream.update_transcription(0)
            if res and getattr(res, "lines", None):
                return " ".join(l.text.strip() for l in res.lines if l.text).strip()
            return ""

    def finish_session(self, tail_audio: np.ndarray | None = None) -> str:
        with self._lock:
            if self._stream is None:
                return ""
            try:
                if tail_audio is not None and len(tail_audio) > 0:
                    self._stream.add_audio(tail_audio.astype(np.float32, copy=False).tolist(), SAMPLE_RATE)
                res = self._stream.stop()
                if res and getattr(res, "lines", None):
                    return " ".join(l.text.strip() for l in res.lines if l.text).strip()
                return ""
            finally:
                self._close_stream_locked()

    def cancel_session(self):
        with self._lock:
            self._close_stream_locked()

    def _close_stream_locked(self):
        if self._stream is not None:
            try:
                self._stream.close()
            except Exception:
                pass
            self._stream = None

    def close(self):
        with self._lock:
            self._close_stream_locked()
            if self.transcriber is not None:
                try:
                    self.transcriber.close()
                except Exception:
                    pass
                self.transcriber = None


# ---------------------------------------------------------------------------
# Look & feel
# ---------------------------------------------------------------------------
SS = 3                       # supersampling factor for anti-aliasing

PAD = 30                     # room around the pill for shadow / glow / spring overshoot
IDLE_W, IDLE_H = 70, 26
ACT_W, ACT_H = 190, 46
IDLE_HIDE_SECONDS = 300.0    # hide pill after 5 minutes of no use
MAX_ACT_W = 340              # expanded width for live text streaming
WIN_W, WIN_H = MAX_ACT_W + PAD * 2, ACT_H + PAD * 2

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

def _load_ui_font(size_px: int, bold: bool = False):
    candidates = (
        ["segoeuib.ttf", "/usr/share/fonts/TTF/DejaVuSans-Bold.ttf", "/usr/share/fonts/liberation/LiberationSans-Bold.ttf"]
        if bold
        else ["segoeui.ttf", "/usr/share/fonts/noto/NotoSans-Regular.ttf", "/usr/share/fonts/TTF/DejaVuSans.ttf", "/usr/share/fonts/liberation/LiberationSans-Regular.ttf"]
    )
    for path in candidates:
        try:
            return ImageFont.truetype(path, size_px)
        except Exception:
            continue
    return ImageFont.load_default()


FONT_LIVE = _load_ui_font(13 * SS, bold=False)
FONT_LIVE_2X = _load_ui_font(13 * 2, bold=False)
FONT_TOAST = _load_ui_font(11 * SS, bold=True)
FONT_TOAST_2X = _load_ui_font(11 * 2, bold=True)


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
        self.config = load_config()
        self.whistle_engine = CactusWhistleEngine(keywords=[WAKE_PHRASE])

        self.toast_msg, self.toast_col = "WHISTLE FLOW READY", CYAN
        self.toast_t = time.perf_counter()

        if IS_WIN:
            self.root = tk.Tk()
            self.root.title("Whistle Flow")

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
        self._rec_lock = threading.Lock()
        self._rec_chunks = []
        self._rec_total_samples = 0
        self._last_speech_sample = 0
        self._stream_committed_samples = 0
        self._stream_texts = []
        self._stream_stop_event = threading.Event()
        self._stream_thread = None
        self.stream = None
        self.last_target_hwnd = 0
        self.level_raw = 0.0
        self.done_t = None  # perf_counter timestamp of last successful paste
        self.model = None
        self.live_text = ""
        self.dictation_backend = self.config.get("dictation_backend", "moonshine")
        self.moonshine_engine = MoonshineStreamingEngine() if self.dictation_backend == "moonshine" else None
        self._use_moonshine = False
        self.audio_muter = AudioMuter()
        self.wake_mode = False
        self.wake_dictating = False
        self.wake_last_activity_t = 0.0
        self.wake_hook = None
        self.wake_ring = AudioRingBuffer(int(SAMPLE_RATE * WAKE_WINDOW_SEC))
        self.wake_stream = None
        self._wake_stop_event = threading.Event()
        self._wake_thread = None
        self._echo_guard_until = 0.0
        self._state_lock = threading.RLock()
        self._whisper_lock = threading.Lock()
        self._pending_win_h_down = False
        self._pending_win_h_up = False
        self._win_h_down = False
        self._win_h_press_t = 0.0
        self._win_h_ptt_started = False
        self._pending_wake_detected = False
        self._pending_wake_stop = None
        self.endpointer = SilenceEndpointer()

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

        # High-FPS renderer caches & pre-allocated buffers (avoids per-frame PIL LANCZOS/GaussianBlur)
        self._body_cache = {}
        self._glow_cache = {}
        self._frame_bgra = np.zeros((WIN_H, WIN_W, 4), dtype=np.uint8)
        self._bar_bw = 210
        self._bar_bh = ACT_H + 8
        self._bar_bx0 = (WIN_W - self._bar_bw) // 2
        self._bar_by0 = (WIN_H - self._bar_bh) // 2
        byy, bxx = np.mgrid[0:self._bar_bh, 0:self._bar_bw].astype(np.float32)
        self._bar_xx = bxx + self._bar_bx0
        self._bar_yy = byy + self._bar_by0
        try:
            ctypes.windll.winmm.timeBeginPeriod(1)
        except Exception:
            pass

        # Mouse state
        self.drag_off = (0, 0)
        self.press_xy = (0, 0)
        self.dragging = False
        self.dragged = False

        self.setup_controls()

        # Warm up primary dictation engine + Cactus Whistle in parallel
        threading.Thread(target=self.warmup, daemon=True).start()
        threading.Thread(target=self._warmup_whistle, daemon=True).start()

        if IS_WIN:
            self.track_focus()
        self.tick()

        hotkey = "Win + H" if IS_WIN else "Ctrl + Space"
        dictate_label = (
            "Moonshine Small-Streaming (ONNX)"
            if self.dictation_backend == "moonshine"
            else "Faster-Whisper (tiny.en INT8)"
        )
        print("\n" + "=" * 62)
        print("  [WHISTLE FLOW DICTATION PILL IS RUNNING]")
        print("  * Wake Engine   : Cactus Whistle (16.9 MB, offline)")
        print(f"  * Dictate Engine: {dictate_label}")
        print(f"  * Dictate       : Hold [{hotkey}] to talk, release to paste")
        print(f"  * Wake Mode     : Tap [{hotkey}], then say 'start dictating'")
        print("  * Screen Pill   : Floating pill is active at the bottom of your screen")
        print("=" * 62 + "\n", flush=True)
        play_click("start")

    # ------------------------------------------------------------------ input
    def handle_ipc_command(self, cmd: str):
        logger.info(f"IPC command received: {cmd}")
        if cmd == "press":
            self._request_win_h_down()
        elif cmd == "release":
            self._request_win_h_up()
        elif cmd == "wake":
            self.toggle_wake_mode()
        elif cmd == "toggle":
            self.ptt.toggle()
        elif cmd == "cancel":
            self.cancel()

    def setup_controls(self):
        self.root.bind("<Button-1>", self.on_press)
        self.root.bind("<B1-Motion>", self.on_drag)
        self.root.bind("<ButtonRelease-1>", self.on_release)
        self.root.bind("<Button-3>", lambda e: self.on_close())

        # Primary Push-To-Talk: Ctrl + Space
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

        if IS_WIN:
            # Low-level Win+H hook: tap to toggle wake mode, hold to push-to-talk
            self.wake_hook = WinHotKeyHook(
                on_win_h=self._request_win_h_down,
                on_win_h_up=self._request_win_h_up,
            )
            self.wake_hook.start()
        else:
            self._start_ipc_listener()
            if shutil.which("hyprctl"):
                py = sys.executable
                script = Path(__file__).resolve()
                lua_cmd = (
                    "_G.wf_ptt_down = false; "
                    f'local p = function() _G.wf_ptt_down = true; hl.exec_cmd("{py} -S {script} --press") end; '
                    f'local r = function() if _G.wf_ptt_down then _G.wf_ptt_down = false; hl.exec_cmd("{py} -S {script} --release") end end; '
                    'hl.unbind("CTRL + SPACE"); '
                    'hl.unbind("SPACE"); '
                    'hl.unbind("Control_L"); '
                    'hl.unbind("Control_R"); '
                    'hl.unbind("CTRL + Control_L"); '
                    'hl.unbind("CTRL + Control_R"); '
                    'hl.bind("CTRL + SPACE", p, { description = "Whistle Flow (push-to-talk)" }); '
                    'hl.bind("CTRL + SPACE", r, { description = "Whistle Flow stop (push-to-talk)", release = true }); '
                    'hl.bind("SPACE", r, { release = true, non_consuming = true }); '
                    'hl.bind("Control_L", r, { release = true, non_consuming = true }); '
                    'hl.bind("Control_R", r, { release = true, non_consuming = true }); '
                    'hl.bind("CTRL + Control_L", r, { release = true, non_consuming = true }); '
                    'hl.bind("CTRL + Control_R", r, { release = true, non_consuming = true }); '
                    'hl.unbind("F8"); '
                    f'o.bind("F8", "Whistle Flow toggle", "{py} -S {script} --toggle"); '
                    '_G.wf_binds_registered = true'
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

    def _request_win_h_down(self):
        self._pending_win_h_down = True

    def _request_win_h_up(self):
        self._pending_win_h_up = True

    def set_wake_mode(self, enabled: bool, reason: str = ""):
        with self._state_lock:
            if self.wake_mode == enabled:
                if enabled:
                    self.wake_last_activity_t = time.perf_counter()
                return
            if not enabled and self.is_recording:
                self.cancel()
            if enabled and self.ptt.is_recording:
                return
            self.wake_mode = enabled
            if enabled:
                self.wake_last_activity_t = time.perf_counter()
                self.wake_ring.clear()
                self._start_wake_listener()
                self.toast_msg = "LISTENING..."
                self.toast_col = CYAN
                self.toast_t = time.perf_counter()
                self.play_sound("start")
                logger.info("Always-listening wake mode enabled (Win+H).")
            else:
                self.wake_dictating = False
                self._stop_wake_listener()
                self.toast_msg = reason or "WAKE MODE OFF"
                self.toast_col = IDLE_COL
                self.toast_t = time.perf_counter()
                self.play_sound("cancel")
                logger.info(f"Always-listening wake mode disabled. {reason}".strip())

    def toggle_wake_mode(self):
        self.set_wake_mode(not self.wake_mode)

    @property
    def is_recording(self) -> bool:
        return self.ptt.is_recording or self.wake_dictating

    def _start_wake_listener(self):
        self._wake_stop_event.clear()
        if self.wake_stream is None:
            def wake_cb(indata, frames, time_info, status):
                if self.is_recording:
                    self._push_recording_chunk(indata)
                    return
                if not self.wake_mode or self.is_transcribing:
                    return
                if time.perf_counter() < self._echo_guard_until:
                    return
                self.wake_ring.append(indata)

            try:
                with _sd_lock:
                    self.wake_stream = sd.InputStream(
                        samplerate=SAMPLE_RATE, channels=1, dtype="float32", callback=wake_cb
                    )
                    self.wake_stream.start()
            except Exception as e:
                logger.error(f"Failed to start wake audio stream: {e}")
                self.wake_stream = None

        if self._wake_thread is None or not self._wake_thread.is_alive():
            self._wake_thread = threading.Thread(target=self._wake_worker, daemon=True)
            self._wake_thread.start()

    def _stop_wake_listener(self):
        self._wake_stop_event.set()
        with _sd_lock:
            if self.wake_stream is not None:
                try:
                    self.wake_stream.stop()
                    self.wake_stream.close()
                except Exception:
                    pass
                self.wake_stream = None
        if self._wake_thread is not None and self._wake_thread.is_alive() and threading.current_thread() is not self._wake_thread:
            self._wake_thread.join(timeout=0.5)
        self.wake_ring.clear()

    def _wake_worker(self):
        last_infer_t = 0.0
        while not self._wake_stop_event.is_set() and self.wake_mode:
            now = time.perf_counter()
            if (
                self.ptt.is_recording
                or self.wake_dictating
                or self.is_transcribing
                or (self.whistle_engine.model is None and self.model is None)
                or now < self._echo_guard_until
                or (now - last_infer_t) < 0.55
            ):
                self._wake_stop_event.wait(0.15)
                continue

            audio = self.wake_ring.get_audio()
            db = audio_rms_db(audio)
            if len(audio) < int(SAMPLE_RATE * 0.8) or db <= WAKE_SPEECH_DB:
                self._wake_stop_event.wait(0.15)
                continue

            last_infer_t = now
            try:
                if self.whistle_engine.model is not None:
                    text = self.whistle_engine.transcribe(audio, language="en")
                else:
                    with self._whisper_lock:
                        segments, _ = self.model.transcribe(
                            audio,
                            language="en",
                            beam_size=1,
                            vad_filter=True,
                            condition_on_previous_text=False,
                            no_speech_threshold=0.6,
                            initial_prompt="start dictating",
                        )
                        text = " ".join(s.text.strip() for s in segments if s.text).strip()
                if text:
                    logger.info(f"Wake heard ({db:.1f} dB): '{text}'")
                if text and contains_wake_phrase(text):
                    logger.info(f"Wake phrase detected in: '{text}'")
                    self.wake_ring.clear()
                    self._pending_wake_detected = True
                    self._wake_stop_event.wait(1.0)
            except Exception as e:
                logger.warning(f"Wake detector transcribe error: {e}")
                self._wake_stop_event.wait(0.3)

    def on_wake_detected(self):
        """Called on main thread when 'start dictating' is detected."""
        with self._state_lock:
            if not self.wake_mode or self.ptt.is_recording or self.wake_dictating or self.is_transcribing:
                return
            self.wake_last_activity_t = time.perf_counter()
            self.endpointer.reset()
            self._echo_guard_until = time.perf_counter() + 0.35
            self.wake_dictating = True
            if self.start_recording(from_wake=True) is False:
                self.wake_dictating = False

    def stop_wake_dictation(self, reason: str = "stop"):
        with self._state_lock:
            if not self.wake_dictating:
                return
            if reason == "timeout":
                logger.info("Wake dictation timed out waiting for speech.")
                self.cancel()
                self.wake_last_activity_t = time.perf_counter()
                return
            logger.info("Wake dictation silence detected -> stopping and pasting.")
            self.wake_dictating = False
            self.stop_and_paste()

    def on_close(self):
        logger.info("Whistle Flow closing (on_close).")
        self._stop_wake_listener()
        if self.moonshine_engine is not None:
            self.moonshine_engine.close()
        if self.wake_hook:
            self.wake_hook.stop()
        if IS_WIN:
            try:
                ctypes.windll.winmm.timeEndPeriod(1)
            except Exception:
                pass
        self.root.destroy()
        sys.exit(0)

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
            if self.wake_dictating:
                self.stop_wake_dictation("stop")
            else:
                self.ptt.toggle()

    # ------------------------------------------------------------------ STT / audio
    def _warmup_whistle(self):
        try:
            t0 = time.perf_counter()
            self.whistle_engine.load()
            logger.info(f"Cactus Whistle loaded (offline) in {(time.perf_counter() - t0)*1000:.1f}ms.")
        except Exception as e:
            logger.error(f"Cactus Whistle load error: {e}")

    def warmup(self):
        if self.moonshine_engine is not None:
            try:
                t0 = time.perf_counter()
                self.moonshine_engine.load()
                self._use_moonshine = True
                logger.info(
                    f"Moonshine Small-Streaming loaded in {(time.perf_counter() - t0)*1000:.1f}ms "
                    f"(total from start: {(time.perf_counter() - _PROCESS_T0)*1000:.1f}ms)."
                )
                return
            except Exception as e:
                logger.warning(f"Moonshine unavailable ({e}); falling back to Faster-Whisper.")
                self._use_moonshine = False

        try:
            t0 = time.perf_counter()
            from faster_whisper import WhisperModel
            cpu_threads = min(4, os.cpu_count() or 4)
            model = WhisperModel(
                "tiny.en",
                device="cpu",
                compute_type="int8",
                local_files_only=True,
                cpu_threads=cpu_threads,
                num_workers=1,
            )
            with self._whisper_lock:
                segments, _ = model.transcribe(np.zeros(SAMPLE_RATE // 4, dtype=np.float32), language="en", beam_size=1)
                list(segments)
            self.model = model
            gc.collect()
            logger.info(f"Faster-Whisper INT8 model loaded and warmed up in {(time.perf_counter() - t0)*1000:.1f}ms (total from start: {(time.perf_counter() - _PROCESS_T0)*1000:.1f}ms).")
        except Exception as e:
            logger.warning(f"Faster-Whisper local load notice: {e}. Trying default loader...")
            try:
                from faster_whisper import WhisperModel
                cpu_threads = min(4, os.cpu_count() or 4)
                model = WhisperModel("tiny.en", device="cpu", compute_type="int8", cpu_threads=cpu_threads, num_workers=1)
                with self._whisper_lock:
                    segments, _ = model.transcribe(np.zeros(SAMPLE_RATE, dtype=np.float32), language="en", beam_size=1)
                    list(segments)
                self.model = model
                gc.collect()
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
        self._echo_guard_until = time.perf_counter() + 0.35
        play_click(kind)

    def _push_recording_chunk(self, indata: np.ndarray):
        flat = indata.flatten().copy()
        db = audio_rms_db(indata)
        with self._rec_lock:
            self._rec_chunks.append(flat)
            self._rec_total_samples += len(flat)
            if db > -44.0:
                self._last_speech_sample = self._rec_total_samples
        self.audio_queue.put(flat)

        self.level_raw = clamp((db + 52.0) / 38.0)

        if self.wake_dictating and time.perf_counter() >= self._echo_guard_until:
            action = self.endpointer.update(db)
            if action:
                self._pending_wake_stop = action

    def _streaming_worker(self):
        """Overlaps inference with live speech (Moonshine 200ms stream or Whisper pause-chunks)."""
        if self._use_moonshine and self.moonshine_engine is not None:
            while not self._stream_stop_event.is_set() and self.is_recording:
                self._stream_stop_event.wait(0.05)
                if self._stream_stop_event.is_set() or not self.is_recording:
                    break
                with self._rec_lock:
                    total = self._rec_total_samples
                    committed = self._stream_committed_samples
                    if total - committed < int(SAMPLE_RATE * 0.12):
                        continue
                    audio_all = np.concatenate(self._rec_chunks) if self._rec_chunks else np.empty(0, dtype=np.float32)
                    end_idx = len(audio_all)
                    chunk = audio_all[committed:end_idx]
                    self._stream_committed_samples = end_idx
                try:
                    partial = self.moonshine_engine.feed(chunk)
                    if partial:
                        self.live_text = partial
                except Exception as err:
                    logger.warning(f"Moonshine streaming feed error: {err}")
            return

        while not self._stream_stop_event.is_set() and self.is_recording:
            self._stream_stop_event.wait(0.12)
            if self._stream_stop_event.is_set() or not self.is_recording or self.model is None:
                break
            with self._rec_lock:
                total = self._rec_total_samples
                committed = self._stream_committed_samples
                silence_samples = total - self._last_speech_sample
                uncommitted = total - committed
                has_speech = self._last_speech_sample > committed
                should_commit = has_speech and (
                    (silence_samples >= int(SAMPLE_RATE * 0.40) and uncommitted >= int(SAMPLE_RATE * 0.45))
                    or uncommitted >= int(SAMPLE_RATE * 4.0)
                )
                if not should_commit:
                    continue
                audio_all = np.concatenate(self._rec_chunks) if self._rec_chunks else np.empty(0, dtype=np.float32)
                end_idx = len(audio_all)
                chunk = audio_all[committed:end_idx]

            trimmed = trim_silence(chunk)
            if len(trimmed) < int(SAMPLE_RATE * 0.25):
                with self._rec_lock:
                    self._stream_committed_samples = max(self._stream_committed_samples, end_idx)
                continue
            try:
                with self._whisper_lock:
                    segments, _ = self.model.transcribe(trimmed, language="en", beam_size=1)
                    part = " ".join(s.text.strip() for s in segments if s.text).strip()
                with self._rec_lock:
                    if not self._stream_stop_event.is_set() or self.is_transcribing:
                        if part:
                            self._stream_texts.append(part)
                        self._stream_committed_samples = max(self._stream_committed_samples, end_idx)
            except Exception as err:
                logger.warning(f"Streaming chunk transcribe error: {err}")

    def start_recording(self, from_wake: bool = False):
        with self._state_lock:
            if self.is_transcribing or (not from_wake and self.wake_dictating):
                return False
            self.last_use_t = time.perf_counter()
            self.done_t = None
            if self.wake_dictating:
                self.endpointer.reset()
            self._pending_wake_stop = None
            self.audio_muter.mute_others()
            self.play_sound("start")
            logger.info(
                f"Recording started ({'Moonshine Small-Streaming' if self._use_moonshine else 'Whisper INT8'})."
            )

            # Clear audio queue & streaming state
            while not self.audio_queue.empty():
                self.audio_queue.get_nowait()
            with self._rec_lock:
                self._rec_chunks.clear()
                self._rec_total_samples = 0
                self._last_speech_sample = 0
                self._stream_committed_samples = 0
                self._stream_texts.clear()
            self.live_text = ""
            if self._use_moonshine and self.moonshine_engine is not None:
                try:
                    self.moonshine_engine.start_session()
                except Exception as err:
                    logger.warning(f"Moonshine session start error: {err}")
            self._stream_stop_event.clear()
            self._stream_thread = threading.Thread(target=self._streaming_worker, daemon=True)
            self._stream_thread.start()

            # Reuse open wake stream when always-listening is active to avoid duplicate mic handles
            if self.wake_stream is not None:
                return True

            # Audio capture callback
            def audio_cb(indata, frames, time_info, status):
                if self.is_recording:
                    self._push_recording_chunk(indata)

            try:
                with _sd_lock:
                    self.stream = sd.InputStream(samplerate=SAMPLE_RATE, channels=1, dtype="float32", callback=audio_cb)
                    self.stream.start()
            except Exception as e:
                logger.error(f"Failed to start mic stream: {e}")
                self.stream = None
                self.audio_muter.unmute_all()
                return False
            return True

    def _close_stream(self):
        with _sd_lock:
            if self.stream:
                try:
                    self.stream.stop()
                    self.stream.close()
                except Exception:
                    pass
                self.stream = None

    def cancel(self):
        with self._state_lock:
            if self.is_recording:
                self._stream_stop_event.set()
                self.ptt.cancel()
                self.wake_dictating = False
                self._pending_wake_stop = None
                self.level_raw = 0.0
                self._close_stream()
                if self._use_moonshine and self.moonshine_engine is not None:
                    self.moonshine_engine.cancel_session()
                self.audio_muter.unmute_all()
                with self._rec_lock:
                    self._rec_chunks.clear()
                    self._stream_texts.clear()
                    self._stream_committed_samples = 0
                self.live_text = ""
                while not self.audio_queue.empty():
                    self.audio_queue.get_nowait()
                if self.wake_mode:
                    self.wake_last_activity_t = time.perf_counter()
                self.play_sound("cancel")
                logger.info("Recording cancelled by user.")
            elif self.wake_mode:
                self.set_wake_mode(False)

    def stop_and_paste(self):
        with self._state_lock:
            if self.is_transcribing:
                return
            t_release = time.perf_counter()
            self.wake_dictating = False
            self._pending_wake_stop = None
            self.is_transcribing = True
            self._stream_stop_event.set()
            self.level_raw = 0.0
            self._close_stream()
            self.audio_muter.unmute_all()
            self.play_sound("stop")

            target = self.last_target_hwnd
            stream_thread = self._stream_thread

        def _worker():
            pasted = False
            text = ""
            try:
                t_join0 = time.perf_counter()
                if stream_thread is not None and stream_thread.is_alive():
                    stream_thread.join(timeout=1.5)
                join_ms = (time.perf_counter() - t_join0) * 1000

                with self._rec_lock:
                    chunks = list(self._rec_chunks)
                    committed = self._stream_committed_samples
                    prefix_parts = list(self._stream_texts)
                    self._rec_chunks.clear()

                if not chunks:
                    while not self.audio_queue.empty():
                        chunks.append(self.audio_queue.get_nowait())

                if chunks:
                    audio = np.concatenate(chunks).flatten()
                    rec_duration = len(audio) / SAMPLE_RATE
                    tail = audio[committed:] if committed < len(audio) else np.empty(0, dtype=np.float32)

                    if self._use_moonshine and self.moonshine_engine is not None:
                        t_decode_start = time.perf_counter()
                        try:
                            text = self.moonshine_engine.finish_session(tail)
                            decode_ms = (time.perf_counter() - t_decode_start) * 1000
                            logger.info(
                                f"Key released. Audio: {rec_duration:.2f}s | Moonshine finalized in {decode_ms:.1f}ms: '{text}'"
                            )
                        except Exception as err:
                            logger.error(f"Moonshine finalize error: {err}", exc_info=True)
                    else:
                        trimmed = trim_silence(tail)
                        trim_duration = len(trimmed) / SAMPLE_RATE
                        logger.info(
                            f"Key released. Audio: {rec_duration:.2f}s (committed: {committed/SAMPLE_RATE:.2f}s, tail trimmed: {trim_duration:.2f}s)."
                        )

                        tail_text = ""
                        if len(trimmed) >= int(SAMPLE_RATE * 0.25):
                            t_decode_start = time.perf_counter()
                            try:
                                if self.model is not None:
                                    with self._whisper_lock:
                                        segments, _ = self.model.transcribe(trimmed, language="en", beam_size=1)
                                        tail_text = " ".join(s.text.strip() for s in segments if s.text).strip()
                                decode_ms = (time.perf_counter() - t_decode_start) * 1000
                                logger.info(f"Whisper tail decoded in {decode_ms:.1f}ms: '{tail_text}'")
                            except Exception as err:
                                logger.error(f"Whisper transcribe error: {err}", exc_info=True)

                        if tail_text:
                            prefix_parts.append(tail_text)
                        text = " ".join(p for p in prefix_parts if p).strip()

                if text:
                    t_paste_start = time.perf_counter()
                    paste_text(text, target)
                    pasted = True
                    total_latency_ms = (time.perf_counter() - t_release) * 1000
                    logger.info(
                        f"Stage timings: join={join_ms:.1f}ms | paste={(time.perf_counter() - t_paste_start)*1000:.1f}ms | total={total_latency_ms:.1f}ms"
                    )

                if pasted:
                    self.done_t = time.perf_counter()
                if self.wake_mode:
                    self.wake_last_activity_t = time.perf_counter()
            except Exception as err:
                logger.error(f"Transcription/paste worker error: {err}", exc_info=True)
            finally:
                self.is_transcribing = False

        threading.Thread(target=_worker, daemon=True).start()

    # ------------------------------------------------------------------ animation
    def tick(self):
        now = time.perf_counter()
        dt = min(0.05, max(0.001, now - self.last_t))
        self.last_t = now

        if self._pending_win_h_down:
            self._pending_win_h_down = False
            self._win_h_down = True
            self._win_h_press_t = now
            self._win_h_ptt_started = False
        if (
            self._win_h_down
            and not self._win_h_ptt_started
            and (now - self._win_h_press_t) >= PttController.HOLD_THRESHOLD
        ):
            self._win_h_ptt_started = True
            self.ptt.on_press()
        if self._pending_win_h_up:
            self._pending_win_h_up = False
            if self._win_h_down:
                self._win_h_down = False
                if self._win_h_ptt_started:
                    self._win_h_ptt_started = False
                    self.ptt.on_release()
                elif self.wake_dictating:
                    self.stop_wake_dictation("stop")
                elif self.ptt.is_recording:
                    self.ptt.toggle()
                else:
                    self.toggle_wake_mode()
        if self._pending_wake_detected:
            self._pending_wake_detected = False
            self.on_wake_detected()
        if self._pending_wake_stop is not None:
            action = self._pending_wake_stop
            self._pending_wake_stop = None
            self.stop_wake_dictation(action)

        if (
            self.wake_mode
            and not self.is_recording
            and not self.is_transcribing
            and is_wake_timed_out(self.wake_last_activity_t, now)
        ):
            self.set_wake_mode(False, reason="WAKE TIMEOUT")

        in_done = self.done_t is not None and (now - self.done_t) < 0.9
        in_toast = bool(self.toast_msg and (now - self.toast_t < 1.2))
        active = self.is_recording or self.is_transcribing or in_done or in_toast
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
        lt = self.level_raw if self.is_recording else 0.0
        self.level += (lt - self.level) * (1 - math.exp(-(28 if lt > self.level else 7) * dt))

        # Colour + glow targets
        if in_toast:
            col_t = self.toast_col
            glow_t, glow_col_t = 0.7, self.toast_col
        elif in_done:
            col_t = GREEN
            fade = math.exp(-(now - self.done_t) * 3.0)
            glow_t, glow_col_t = 0.8 * fade, GREEN
        elif self.is_transcribing:
            col_t = CYAN
            glow_t, glow_col_t = 0.55, aurora(now * 0.35)
        elif self.is_recording:
            col_t = WHITE
            glow_t, glow_col_t = 0.15 + 0.45 * self.level, (210, 200, 255)
        elif self.wake_mode:
            pulse = 0.5 + 0.5 * math.sin(now * 2.6)
            col_t = lerp_color(CYAN, WHITE, max(self.hover * 0.6, pulse * 0.25))
            glow_t, glow_col_t = 0.14 + 0.14 * pulse, CYAN
        else:
            col_t = lerp_color(IDLE_COL, WHITE, self.hover * 0.8)
            glow_t, glow_col_t = 0.0, self.glow_col
        k = 1 - math.exp(-14 * dt)
        self.col = lerp_color(self.col, col_t, k)
        self.glow_col = lerp_color(self.glow_col, glow_col_t, 1 - math.exp(-12 * dt))
        self.glow += (glow_t - self.glow) * (1 - math.exp(-10 * dt))

        self.update_bars(now, dt, in_done)

        # Only redraw when something visibly changed
        live_sig = self.live_text if self.is_recording else ""
        sig = (self.hidden, round(self.expand, 3), round(self.hover, 3), round(self.glow, 3), self.x, self.y,
               tuple(int(v) for v in self.col), tuple(int(v) for v in self.glow_col),
               tuple(round(h, 1) for h in self.bar_h),
               self.toast_msg if in_toast else "",
               live_sig)
        if sig != self.last_sig:
            self.last_sig = sig
            self.surface.update_bgra(self.compose_bgra(now), self.x, self.y)
            delay = 15
        else:
            delay = 100 if self.hidden else 33
        self.root.after(delay, self.tick)

    def update_bars(self, now, dt, in_done):
        n = NUM_BARS
        for i in range(n):
            c = (i - (n - 1) / 2) / ((n - 1) / 2)  # -1 .. 1
            env = math.exp(-(c * 1.5) ** 2)
            if self.is_recording:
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
    def _rgba_to_premul_bgra(self, img: Image.Image) -> np.ndarray:
        arr = np.asarray(img, dtype=np.uint8)
        a = arr[..., 3:4].astype(np.uint16)
        rgb_p = (arr[..., :3].astype(np.uint16) * a + 127) // 255
        out = np.empty((arr.shape[0], arr.shape[1], 4), dtype=np.uint8)
        out[..., 0] = rgb_p[..., 2]
        out[..., 1] = rgb_p[..., 1]
        out[..., 2] = rgb_p[..., 0]
        out[..., 3] = arr[..., 3]
        return out

    def _fit_live_text(self, text: str, max_px: float, font) -> str:
        """Keep the newest spoken words visible inside max_px, adding a leading ellipsis if trimmed."""
        t = (text or "").strip()
        if not t:
            return ""
        probe = ImageDraw.Draw(Image.new("L", (1, 1), 0))
        if probe.textlength(t, font=font) <= max_px:
            return t
        words = t.split()
        kept = []
        for w in reversed(words):
            cand = "… " + " ".join([w] + kept)
            if probe.textlength(cand, font=font) <= max_px:
                kept.insert(0, w)
            else:
                break
        return ("… " + " ".join(kept)) if kept else t[-24:]

    def _get_body_layers(self, pw: float, ph: float, border_a: int, toast_msg: str, toast_col, live_msg: str = ""):
        key = (round(pw, 1), round(ph, 1), border_a, toast_msg, toast_col if toast_msg else None, live_msg)
        cached = self._body_cache.get(key)
        if cached is not None:
            return cached

        W, H = WIN_W, WIN_H
        cx, cy = W / 2, H / 2
        x0, y0, x1, y1 = cx - pw / 2, cy - ph / 2, cx + pw / 2, cy + ph / 2
        r = ph / 2

        # Half-res shadow blur + bilinear upscale (~10x faster than full-res GaussianBlur)
        hw, hh = W // 2, H // 2
        sh = Image.new("L", (hw, hh), 0)
        ImageDraw.Draw(sh).rounded_rectangle((x0 * 0.5, (y0 + 4) * 0.5, x1 * 0.5, (y1 + 4) * 0.5),
                                             radius=r * 0.5, fill=120)
        sh = sh.filter(ImageFilter.GaussianBlur(3.5)).resize((W, H), Image.BILINEAR)
        sh_a = np.asarray(sh, dtype=np.uint8)
        shadow_bgra = np.zeros((H, W, 4), dtype=np.uint8)
        shadow_bgra[..., 3] = sh_a

        # Supersampled (SS=2) pill body + border on tight crop
        S = 2
        pad_px = 6
        bx0 = max(0, int(math.floor(x0)) - pad_px)
        by0 = max(0, int(math.floor(y0)) - pad_px)
        bx1 = min(W, int(math.ceil(x1)) + pad_px)
        by1 = min(H, int(math.ceil(y1)) + pad_px)
        cw, ch = bx1 - bx0, by1 - by0
        big = Image.new("RGBA", (cw * S, ch * S), (0, 0, 0, 0))
        d = ImageDraw.Draw(big)
        d.rounded_rectangle(((x0 - bx0) * S, (y0 - by0) * S, (x1 - bx0) * S, (y1 - by0) * S),
                            radius=r * S, fill=BG + (248,),
                            outline=(255, 255, 255, border_a), width=int(1.6 * S))
        if toast_msg:
            font = FONT_TOAST_2X
            tw = d.textlength(toast_msg, font=font)
            tx = (cx - bx0) * S - tw / 2
            ty = (cy - by0) * S - 7 * S
            d.text((tx, ty), toast_msg, font=font, fill=rgb(toast_col) + (245,))
        elif live_msg:
            font = FONT_LIVE_2X
            shown = self._fit_live_text(live_msg, (pw - 36) * S, font)
            tx = (x0 - bx0 + 18) * S
            ty = (cy - by0) * S - 8 * S
            d.text((tx, ty), shown, font=font, fill=(255, 255, 255, 245))
        small = big.resize((cw, ch), Image.BILINEAR)
        body_crop = self._rgba_to_premul_bgra(small)

        body_bgra = np.zeros((H, W, 4), dtype=np.uint8)
        body_bgra[by0:by1, bx0:bx1] = body_crop

        # Pre-composite shadow + body for the common no-glow case
        inv_ba = (255.0 - body_bgra[..., 3:4].astype(np.float32)) / 255.0
        combined_bgra = body_bgra.copy()
        combined_bgra[..., 3] = np.clip(body_bgra[..., 3] + shadow_bgra[..., 3] * inv_ba[..., 0], 0, 255).astype(np.uint8)

        if len(self._body_cache) >= 64:
            self._body_cache.pop(next(iter(self._body_cache)))
        val = (shadow_bgra, body_bgra, inv_ba, combined_bgra)
        self._body_cache[key] = val
        return val

    def _get_glow_mask(self, pw: float, ph: float) -> np.ndarray:
        key = (round(pw, 1), round(ph, 1))
        cached = self._glow_cache.get(key)
        if cached is not None:
            return cached

        W, H = WIN_W, WIN_H
        cx, cy = W / 2, H / 2
        x0, y0, x1, y1 = cx - pw / 2, cy - ph / 2, cx + pw / 2, cy + ph / 2
        r = ph / 2
        hw, hh = W // 2, H // 2
        gm = Image.new("L", (hw, hh), 0)
        ImageDraw.Draw(gm).rounded_rectangle(((x0 - 2) * 0.5, (y0 - 2) * 0.5, (x1 + 2) * 0.5, (y1 + 2) * 0.5),
                                             radius=(r + 2) * 0.5, fill=210)
        gm = gm.filter(ImageFilter.GaussianBlur(5.0)).resize((W, H), Image.BILINEAR)
        mask_f = np.asarray(gm, dtype=np.float32) * (1.0 / 255.0)
        if len(self._glow_cache) >= 64:
            self._glow_cache.pop(next(iter(self._glow_cache)))
        self._glow_cache[key] = mask_f
        return mask_f

    def compose_bgra(self, now: float) -> np.ndarray:
        W, H = WIN_W, WIN_H
        if self.hidden:
            self._frame_bgra.fill(0)
            return self._frame_bgra
        e = self.expand
        e_c = clamp(e)
        hv = self.hover

        in_toast = bool(self.toast_msg and (now - self.toast_t < 1.2))
        live_msg = self.live_text if (self.is_recording and self.live_text and not in_toast) else ""
        if in_toast:
            target_act_w = 230.0
        elif live_msg:
            target_act_w = float(MAX_ACT_W)
        else:
            target_act_w = float(ACT_W)

        pw = max(24.0, lerp(IDLE_W, target_act_w, e) + 14 * hv * (1 - e_c))
        ph = max(18.0, lerp(IDLE_H, ACT_H, e) + 3 * hv * (1 - e_c))
        ph *= 1 - min(0.08, abs(self.vel) * 0.02)
        border_a = int(lerp(120, 235, e_c) + 25 * hv)

        shadow_bgra, body_bgra, inv_ba, combined_bgra = self._get_body_layers(
            pw, ph, border_a, self.toast_msg if in_toast else "", self.toast_col, live_msg
        )
        out = self._frame_bgra

        if self.glow > 0.01:
            g_scale = clamp(self.glow)
            gm_f = self._get_glow_mask(pw, ph) * g_scale
            gr, gg, gb = rgb(self.glow_col)
            # Shadow (black) + glow (under pill body)
            ga = gm_f
            inv_ga = 1.0 - ga
            # Under pill body: glow over shadow
            under_a = ga + (shadow_bgra[..., 3].astype(np.float32) / 255.0) * inv_ga
            # Pill body over (glow+shadow)
            ba_f = inv_ba[..., 0]
            out[..., 0] = np.clip(body_bgra[..., 0] + (gb * ga) * ba_f, 0, 255).astype(np.uint8)
            out[..., 1] = np.clip(body_bgra[..., 1] + (gg * ga) * ba_f, 0, 255).astype(np.uint8)
            out[..., 2] = np.clip(body_bgra[..., 2] + (gr * ga) * ba_f, 0, 255).astype(np.uint8)
            out[..., 3] = np.clip(body_bgra[..., 3] + under_a * 255.0 * ba_f, 0, 255).astype(np.uint8)
        else:
            np.copyto(out, combined_bgra)

        if not in_toast and not live_msg:
            cx, cy = W / 2, H / 2
            avail = pw / 2 - 15
            max_h = ph - 10
            r = BAR_W * 0.5
            half_w = r
            bx0, by0 = self._bar_bx0, self._bar_by0
            bw, bh = self._bar_bw, self._bar_bh
            xx, yy = self._bar_xx, self._bar_yy
            is_tx = self.is_transcribing
            base_col = self.col
            alpha_scale = lerp(0.8, 1.0, e_c)

            for i in range(NUM_BARS):
                off = (i - (NUM_BARS - 1) / 2) * BAR_SPACING
                vis = clamp((avail - abs(off)) / BAR_SPACING + 0.5)
                if vis <= 0.01:
                    continue
                h = min(max(self.bar_h[i], BAR_W), max_h)
                half_h = h * 0.5
                bx = cx + off
                x_min = max(0, int(bx - half_w - 1.5 - bx0))
                x_max = min(bw, int(bx + half_w + 2.5 - bx0))
                y_min = max(0, int(cy - half_h - 1.5 - by0))
                y_max = min(bh, int(cy + half_h + 2.5 - by0))
                if x_min >= x_max or y_min >= y_max:
                    continue
                dx = np.abs(xx[y_min:y_max, x_min:x_max] - bx) - (half_w - r)
                dy = np.abs(yy[y_min:y_max, x_min:x_max] - cy) - (half_h - r)
                dist = np.hypot(np.maximum(dx, 0.0), np.maximum(dy, 0.0)) + np.minimum(np.maximum(dx, dy), 0.0) - r
                cov = np.clip(0.5 - dist, 0.0, 1.0) * (vis * alpha_scale)
                col = aurora(now * 0.5 - i * 0.045) if is_tx else base_col
                cr, cg, cb = rgb(col)
                dst = out[by0 + y_min:by0 + y_max, bx0 + x_min:bx0 + x_max]
                inv = 1.0 - cov
                dst[..., 0] = (dst[..., 0] * inv + cb * cov).astype(np.uint8)
                dst[..., 1] = (dst[..., 1] * inv + cg * cov).astype(np.uint8)
                dst[..., 2] = (dst[..., 2] * inv + cr * cov).astype(np.uint8)
                dst[..., 3] = np.minimum(255, dst[..., 3] + (cov * 255.0)).astype(np.uint8)

        return out

    def compose(self, now):
        W, H, S = WIN_W, WIN_H, SS
        if self.hidden:
            return Image.new("RGBA", (W, H), (0, 0, 0, 0))
        e = self.expand
        e_c = clamp(e)
        hv = self.hover

        in_toast = bool(self.toast_msg and (now - self.toast_t < 1.2))
        target_act_w = 230.0 if in_toast else ACT_W

        pw = max(24.0, lerp(IDLE_W, target_act_w, e) + 14 * hv * (1 - e_c))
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

        # Pill body + border
        big = Image.new("RGBA", (W * S, H * S), (0, 0, 0, 0))
        d = ImageDraw.Draw(big)
        border_a = int(lerp(120, 235, e_c) + 25 * hv)
        d.rounded_rectangle((x0 * S, y0 * S, x1 * S, y1 * S), radius=r * S, fill=BG + (248,),
                            outline=(255, 255, 255, border_a), width=int(1.6 * S))

        if in_toast:
            # Draw toast engine message
            tw = d.textlength(self.toast_msg, font=FONT_TOAST)
            tx = cx * S - tw / 2
            ty = cy * S - 7 * S
            d.text((tx, ty), self.toast_msg, font=FONT_TOAST, fill=rgb(self.toast_col) + (245,))
        else:
            # Standard 21 bars (Whisper mode or idle / recording state)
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
            print("\n[Whistle Flow] Another instance of Whistle Flow is already running in the background.")
            print("[Whistle Flow] Check your screen/tray, or terminate the existing process before launching a new one.\n")
            sys.exit(0)
    else:
        import fcntl
        _lock_file = open(LOCK_PATH, "w")
        try:
            fcntl.flock(_lock_file, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            print("\n[Whistle Flow] Another instance of Whistle Flow is already running in the background.\n")
            sys.exit(0)
    WisprPillApp().run()

