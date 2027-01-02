# -*- coding: utf-8 -*-
"""
星布谷地 · 悬浮音游（对齐版）
--------------------------------------------------
透明、置顶、点击穿透的 7 轨下落音游，浮在游戏窗口上面。

- 不要按钮：轨道直接对齐游戏里的琴键，底部不画判定圈
- 轨道：半透明颜色柱
- 下落块：和游戏按键一样大（大小可调）
- 判定字：PERFECT / GREAT / MISS，显示在屏幕上方（可换图）

演奏中点击左上角返回，托盘菜单可打开面板或退出。
"""
import ctypes
import json
import math
import os
import sys
import time
from ctypes import wintypes as W

from PIL import Image, ImageDraw, ImageFont, ImageFilter

import sheets as sheets_mod

FROZEN = getattr(sys, "frozen", False)
BASE = os.path.dirname(os.path.abspath(sys.executable if FROZEN else __file__))
ASSETS = os.path.join(BASE, "assets")
CONFIG_FILE = os.path.join(BASE, "config.json")

user32 = ctypes.WinDLL("user32", use_last_error=True)
gdi32 = ctypes.WinDLL("gdi32", use_last_error=True)
kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
shell32 = ctypes.WinDLL("shell32", use_last_error=True)
user32.DefWindowProcW.argtypes = [W.HWND, ctypes.c_uint, W.WPARAM, W.LPARAM]
user32.DefWindowProcW.restype = ctypes.c_ssize_t
user32.CreateWindowExW.restype = W.HWND
user32.EnumWindows.argtypes = [ctypes.c_void_p, W.LPARAM]
user32.EnumWindows.restype = ctypes.c_bool
user32.GetAsyncKeyState.argtypes = [ctypes.c_int]
user32.GetAsyncKeyState.restype = ctypes.c_short
user32.GetWindowLongPtrW.restype = ctypes.c_ssize_t
shell32.Shell_NotifyIconW.argtypes = [ctypes.c_uint32, ctypes.c_void_p]
shell32.Shell_NotifyIconW.restype = ctypes.c_bool
user32.CreatePopupMenu.restype = ctypes.c_void_p
user32.AppendMenuW.argtypes = [ctypes.c_void_p, ctypes.c_uint32, ctypes.c_void_p, ctypes.c_wchar_p]
user32.TrackPopupMenu.argtypes = [ctypes.c_void_p, ctypes.c_uint32, ctypes.c_int, ctypes.c_int,
                                  ctypes.c_int, ctypes.c_void_p, ctypes.c_void_p]
user32.DestroyMenu.argtypes = [ctypes.c_void_p]
user32.LoadIconW.restype = ctypes.c_void_p
user32.LoadIconW.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
user32.GetCursorPos.argtypes = [ctypes.c_void_p]
user32.SetForegroundWindow.argtypes = [ctypes.c_void_p]
user32.MessageBoxW.argtypes = [ctypes.c_void_p, ctypes.c_wchar_p, ctypes.c_wchar_p, ctypes.c_uint]
user32.PostMessageW.argtypes = [ctypes.c_void_p, ctypes.c_uint, ctypes.c_void_p, ctypes.c_void_p]
kernel32.GlobalLock.argtypes = [ctypes.c_void_p]
kernel32.GlobalLock.restype = ctypes.c_void_p
kernel32.GlobalUnlock.argtypes = [ctypes.c_void_p]
user32.OpenClipboard.argtypes = [ctypes.c_void_p]
user32.GetClipboardData.argtypes = [ctypes.c_uint]
user32.GetClipboardData.restype = ctypes.c_void_p
user32.CloseClipboard.argtypes = []


def clipboard_text():
    try:
        if not user32.OpenClipboard(None):
            return ""
        try:
            h = user32.GetClipboardData(13)      # CF_UNICODETEXT
            if not h:
                return ""
            ptr = kernel32.GlobalLock(ctypes.c_void_p(h))
            if not ptr:
                return ""
            try:
                return ctypes.wstring_at(ptr)
            finally:
                kernel32.GlobalUnlock(ctypes.c_void_p(h))
        finally:
            user32.CloseClipboard()
    except Exception:
        return ""


kernel32.CreateMutexW.restype = ctypes.c_void_p
kernel32.CreateMutexW.argtypes = [ctypes.c_void_p, ctypes.c_bool, ctypes.c_wchar_p]
user32.SetWindowsHookExW.argtypes = [ctypes.c_int, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_ulong]
user32.SetWindowsHookExW.restype = ctypes.c_void_p
user32.CallNextHookEx.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_size_t, ctypes.c_ssize_t]
user32.CallNextHookEx.restype = ctypes.c_ssize_t
user32.SendInput.argtypes = [ctypes.c_uint, ctypes.c_void_p, ctypes.c_int]
user32.SendInput.restype = ctypes.c_uint
user32.UnhookWindowsHookEx.argtypes = [ctypes.c_void_p]


def _setup_dpi():
    """尽量让进程 DPI 感知，否则鼠标消息坐标会被系统缩放，点击位置对不上。"""
    try:
        if user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4)):   # PER_MONITOR_AWARE_V2
            return "pmv2"
    except Exception:
        pass
    try:
        if ctypes.windll.shcore.SetProcessDpiAwareness(2) == 0:
            return "permonitor"
    except Exception:
        pass
    try:
        if user32.SetProcessDPIAware():
            return "system"
    except Exception:
        pass
    return "none"


DPI_MODE = _setup_dpi()
user32.SetWindowLongPtrW.restype = ctypes.c_ssize_t
user32.GetDC.restype = ctypes.c_void_p
user32.GetDC.argtypes = [ctypes.c_void_p]
user32.ReleaseDC.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
user32.UpdateLayeredWindow.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p,
                                       ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p,
                                       ctypes.c_uint32, ctypes.c_void_p, ctypes.c_uint32]
user32.CreateWindowExW.argtypes = [ctypes.c_uint32, ctypes.c_wchar_p, ctypes.c_wchar_p, ctypes.c_uint32,
                                   ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int,
                                   ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p]
user32.CreateWindowExW.restype = ctypes.c_void_p
user32.ShowWindow.argtypes = [ctypes.c_void_p, ctypes.c_int]
user32.ShowWindow.restype = ctypes.c_bool
user32.DestroyWindow.argtypes = [ctypes.c_void_p]
user32.SetWindowPos.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_int, ctypes.c_int,
                                ctypes.c_int, ctypes.c_int, ctypes.c_uint]
user32.SetWindowPos.restype = ctypes.c_bool
user32.GetForegroundWindow.restype = ctypes.c_void_p
user32.GetClientRect.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
user32.ClientToScreen.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
user32.GetWindowTextW.argtypes = [ctypes.c_void_p, ctypes.c_wchar_p, ctypes.c_int]
user32.IsWindowVisible.argtypes = [ctypes.c_void_p]
user32.IsIconic.argtypes = [ctypes.c_void_p]
user32.GetWindowThreadProcessId.argtypes = [ctypes.c_void_p, ctypes.POINTER(ctypes.c_ulong)]
user32.PostQuitMessage.argtypes = [ctypes.c_int]
user32.RegisterClassW.argtypes = [ctypes.c_void_p]
user32.PeekMessageW.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_uint, ctypes.c_uint, ctypes.c_uint]
user32.TranslateMessage.argtypes = [ctypes.c_void_p]
user32.DispatchMessageW.argtypes = [ctypes.c_void_p]
user32.LoadCursorW.restype = ctypes.c_void_p
kernel32.GetModuleHandleW.restype = ctypes.c_void_p
kernel32.OpenProcess.argtypes = [ctypes.c_uint32, ctypes.c_bool, ctypes.c_uint32]
kernel32.OpenProcess.restype = ctypes.c_void_p
kernel32.QueryFullProcessImageNameW.argtypes = [ctypes.c_void_p, ctypes.c_uint32, ctypes.c_wchar_p, ctypes.POINTER(ctypes.c_ulong)]
kernel32.CloseHandle.argtypes = [ctypes.c_void_p]
gdi32.CreateCompatibleDC.restype = ctypes.c_void_p
gdi32.CreateCompatibleDC.argtypes = [ctypes.c_void_p]
gdi32.CreateCompatibleBitmap.restype = ctypes.c_void_p
gdi32.CreateCompatibleBitmap.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_int]
gdi32.SelectObject.restype = ctypes.c_void_p
gdi32.SelectObject.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
gdi32.BitBlt.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int,
                         ctypes.c_void_p, ctypes.c_int, ctypes.c_int, ctypes.c_uint32]
gdi32.GetDIBits.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_uint, ctypes.c_uint,
                            ctypes.c_void_p, ctypes.c_void_p, ctypes.c_uint]
gdi32.DeleteObject.argtypes = [ctypes.c_void_p]
gdi32.DeleteDC.argtypes = [ctypes.c_void_p]
gdi32.CreateDIBSection.restype = ctypes.c_void_p
gdi32.CreateDIBSection.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_uint,
                                   ctypes.POINTER(ctypes.c_void_p), ctypes.c_void_p, ctypes.c_uint]

KEYS = [("A", 0x41), ("S", 0x53), ("D", 0x44), ("F", 0x46),
        ("J", 0x4A), ("K", 0x4B), ("L", 0x4C)]
LANE_COLORS = [
    (0x57, 0xD6, 0xFF), (0x7E, 0xF2, 0xA1), (0xFF, 0xD1, 0x66),
    (0xFF, 0x6F, 0xAE), (0xB4, 0x8C, 0xFF), (0x9B, 0xD4, 0xFF), (0xFF, 0xA8, 0x7A),
]
GAME_TITLES = ["星布谷地"]

PERFECT_MS = 70.0
GREAT_MS = 160.0
MISS_MS = 320.0
NO_ACTIVATE = 0x08000000
WS_EX_LAYERED = 0x00080000
WS_EX_TRANSPARENT = 0x00000020
WS_EX_TOPMOST = 0x00000008
WS_EX_TOOLWINDOW = 0x00000080
WS_POPUP = 0x80000000
SW_SHOWNOACTIVATE = 4
HWND_TOPMOST = -1
SWP_NOACTIVATE = 0x0010
SWP_SHOWWINDOW = 0x0040
ULW_ALPHA = 0x00000002
AC_SRC_OVER = 0x00
AC_SRC_ALPHA = 0x01
PM_REMOVE = 0x0001
VK_CONTROL, VK_MENU, VK_Q, VK_R, VK_E, VK_S, VK_LBUTTON, VK_A = 0x11, 0x12, 0x51, 0x52, 0x45, 0x53, 0x01, 0x41
VK_LEFT, VK_RIGHT, VK_UP, VK_DOWN, VK_L = 0x25, 0x27, 0x26, 0x28, 0x4C
VK_LANE = {0x41: 0, 0x53: 1, 0x44: 2, 0x46: 3, 0x4A: 4, 0x4B: 5, 0x4C: 6}
# A S D F J K L 的扫描码（Set 1）
LANE_SCAN = [0x1E, 0x1F, 0x20, 0x21, 0x24, 0x25, 0x26]
KEYEVENTF_KEYUP = 0x0002
KEYEVENTF_SCANCODE = 0x0008


class _KBDINPUT(ctypes.Structure):
    _fields_ = [("wVk", ctypes.c_ushort), ("wScan", ctypes.c_ushort),
                ("dwFlags", ctypes.c_ulong), ("time", ctypes.c_ulong),
                ("dwExtraInfo", ctypes.c_void_p)]


class _MINPUT(ctypes.Structure):
    _fields_ = [("dx", ctypes.c_long), ("dy", ctypes.c_long), ("mouseData", ctypes.c_ulong),
                ("dwFlags", ctypes.c_ulong), ("time", ctypes.c_ulong), ("dwExtraInfo", ctypes.c_void_p)]


class _HINPUT(ctypes.Structure):
    _fields_ = [("uMsg", ctypes.c_ulong), ("wParamL", ctypes.c_ushort), ("wParamH", ctypes.c_ushort)]


class _IUNION(ctypes.Union):
    _fields_ = [("mi", _MINPUT), ("ki", _KBDINPUT), ("hi", _HINPUT)]


class _INPUT(ctypes.Structure):
    _fields_ = [("type", ctypes.c_ulong), ("u", _IUNION)]


def scan_down(scan):
    d = _INPUT(type=1, u=_IUNION(ki=_KBDINPUT(0, scan, KEYEVENTF_SCANCODE, 0, None)))
    return user32.SendInput(1, ctypes.byref(d), ctypes.sizeof(_INPUT)) == 1


def scan_up(scan):
    u = _INPUT(type=1, u=_IUNION(ki=_KBDINPUT(0, scan, KEYEVENTF_SCANCODE | KEYEVENTF_KEYUP, 0, None)))
    return user32.SendInput(1, ctypes.byref(u), ctypes.sizeof(_INPUT)) == 1


class BITMAPINFOHEADER(ctypes.Structure):
    _fields_ = [("biSize", ctypes.c_ulong), ("biWidth", ctypes.c_long), ("biHeight", ctypes.c_long),
                ("biPlanes", ctypes.c_ushort), ("biBitCount", ctypes.c_ushort),
                ("biCompression", ctypes.c_ulong), ("biSizeImage", ctypes.c_ulong),
                ("biXPelsPerMeter", ctypes.c_long), ("biYPelsPerMeter", ctypes.c_long),
                ("biClrUsed", ctypes.c_ulong), ("biClrImportant", ctypes.c_ulong)]


class BITMAPINFO(ctypes.Structure):
    _fields_ = [("bmiHeader", BITMAPINFOHEADER), ("bmiColors", ctypes.c_ulong * 3)]


class BLENDFUNCTION(ctypes.Structure):
    _fields_ = [("BlendOp", ctypes.c_ubyte), ("BlendFlags", ctypes.c_ubyte),
                ("SourceConstantAlpha", ctypes.c_ubyte), ("AlphaFormat", ctypes.c_ubyte)]


class WNDCLASSW(ctypes.Structure):
    _fields_ = [("style", ctypes.c_uint), ("lpfnWndProc", ctypes.c_void_p),
                ("cbClsExtra", ctypes.c_int), ("cbWndExtra", ctypes.c_int),
                ("hInstance", W.HINSTANCE), ("hIcon", W.HICON), ("hCursor", W.HANDLE),
                ("hbrBackground", W.HBRUSH), ("lpszMenuName", W.LPCWSTR), ("lpszClassName", W.LPCWSTR)]


class POINT(ctypes.Structure):
    _fields_ = [("x", ctypes.c_long), ("y", ctypes.c_long)]


class SIZE(ctypes.Structure):
    _fields_ = [("cx", ctypes.c_long), ("cy", ctypes.c_long)]


class RECT(ctypes.Structure):
    _fields_ = [("left", ctypes.c_long), ("top", ctypes.c_long),
                ("right", ctypes.c_long), ("bottom", ctypes.c_long)]


class MSG(ctypes.Structure):
    _fields_ = [("hwnd", W.HWND), ("message", ctypes.c_uint), ("wParam", W.WPARAM),
                ("lParam", W.LPARAM), ("time", ctypes.c_ulong), ("pt", POINT)]


class KBDLLHOOKSTRUCT(ctypes.Structure):
    _fields_ = [("vkCode", ctypes.c_ulong), ("scanCode", ctypes.c_ulong),
                ("flags", ctypes.c_ulong), ("time", ctypes.c_ulong),
                ("dwExtraInfo", ctypes.c_void_p)]


class NOTIFYICONDATAW(ctypes.Structure):
    _fields_ = [("cbSize", ctypes.c_ulong), ("hWnd", ctypes.c_void_p), ("uID", ctypes.c_uint),
                ("uFlags", ctypes.c_uint), ("uCallbackMessage", ctypes.c_uint),
                ("hIcon", ctypes.c_void_p), ("szTip", ctypes.c_wchar * 128),
                ("dwState", ctypes.c_ulong), ("dwStateMask", ctypes.c_ulong),
                ("szInfo", ctypes.c_wchar * 256), ("uVersion", ctypes.c_uint),
                ("szInfoTitle", ctypes.c_wchar * 64), ("dwInfoFlags", ctypes.c_ulong),
                ("guidItem", ctypes.c_byte * 16), ("hBalloonIcon", ctypes.c_void_p)]


WNDPROC = ctypes.WINFUNCTYPE(ctypes.c_ssize_t, W.HWND, ctypes.c_uint, W.WPARAM, W.LPARAM)
HOOKPROC = ctypes.WINFUNCTYPE(ctypes.c_ssize_t, ctypes.c_int, ctypes.c_size_t, ctypes.c_ssize_t)
ENUMPROC = ctypes.WINFUNCTYPE(ctypes.c_bool, W.HWND, W.LPARAM)

VK_LBUTTON_BIT = 0x01


import songbook, encore
from functools import lru_cache

@lru_cache(maxsize=96)
def load_font(size, bold=True):
    cands = ([r"C:\Windows\Fonts\msyhbd.ttc", r"C:\Windows\Fonts\consolab.ttf",
              r"C:\Windows\Fonts\msyh.ttc", r"C:\Windows\Fonts\consola.ttf"] if bold else
             [r"C:\Windows\Fonts\msyh.ttc", r"C:\Windows\Fonts\consola.ttf",
              r"C:\Windows\Fonts\msyhbd.ttc", r"C:\Windows\Fonts\consolab.ttf"])
    for p in cands:
        try:
            return ImageFont.truetype(p, max(8, int(size)))
        except Exception:
            continue
    return ImageFont.load_default()


COUNTDOWN_SECONDS = 1.0
DEFAULT_CONFIG = {
    "scroll_speed": 1.0,
    "mode": 7,
    "auto_play": False,
    "fps": 240,
    "judge_offset": 0,
    "lane_left": 0.20,
    "lane_right": 0.80,
    "key_y": 0.86,
    "block_scale": 0.84,
    "block_aspect": 1.0,
    "approach": 1.7,
    "judge_hold": 0.55,
    "combo": True,
    "track_alpha": 16,
    "block_alpha": 215,
}


def load_config():
    cfg = dict(DEFAULT_CONFIG)
    try:
        if os.path.isfile(CONFIG_FILE):
            with open(CONFIG_FILE, "r", encoding="utf-8-sig") as f:
                cfg.update(json.load(f))
    except Exception:
        pass
    for key,lo,hi in (("scroll_speed",.5,5),("approach",.1,15),("block_scale",.1,2),("block_aspect",.1,4),
                      ("lane_left",0,1),("lane_right",0,1),("key_y",0,1),
                      ("judge_hold",0,10),("judge_offset",-1000,1000),("fps",60,240)):
        if not isinstance(cfg[key],(int,float)) or not lo<=cfg[key]<=hi:
            cfg[key]=DEFAULT_CONFIG[key]
    if cfg["mode"] not in (4,7): cfg["mode"]=7
    for key in ("sheet_intervals","sheet_holds","sheet_gaps","best_percent"):
        if not isinstance(cfg.get(key),dict): cfg[key]={}
    stars=cfg.get("starred",[])
    cfg["starred"]=list(dict.fromkeys(v for v in stars if isinstance(v,str))) if isinstance(stars,list) else []
    return cfg


def save_config(cfg):
    try:
        with open(CONFIG_FILE+".tmp", "w", encoding="utf-8") as f:
            json.dump(cfg, f, ensure_ascii=False, indent=1)
        os.replace(CONFIG_FILE+".tmp", CONFIG_FILE)
    except Exception:
        pass


def grab_screen(x, y, w, h):
    """从屏幕抓一块区域（游戏是 D3D，PrintWindow 会黑屏）。"""
    hdc = user32.GetDC(0)
    mdc = gdi32.CreateCompatibleDC(hdc)
    bmp = gdi32.CreateCompatibleBitmap(hdc, w, h)
    old_bitmap = gdi32.SelectObject(mdc, bmp)
    gdi32.BitBlt(mdc, 0, 0, w, h, hdc, x, y, 0x00CC0020)
    bmi = BITMAPINFO()
    bmi.bmiHeader.biSize = ctypes.sizeof(BITMAPINFOHEADER)
    bmi.bmiHeader.biWidth = w
    bmi.bmiHeader.biHeight = -h
    bmi.bmiHeader.biPlanes = 1
    bmi.bmiHeader.biBitCount = 32
    buf = ctypes.create_string_buffer(w * h * 4)
    gdi32.SelectObject(mdc, old_bitmap)
    gdi32.GetDIBits(mdc, bmp, 0, h, buf, ctypes.byref(bmi), 0)
    gdi32.DeleteObject(bmp)
    gdi32.DeleteDC(mdc)
    user32.ReleaseDC(0, hdc)
    return Image.frombuffer("RGBA", (w, h), buf, "raw", "BGRA", 0, 1).convert("RGB")


def detect_keys(img, want=7):
    """找一排 7 个浅色圆键：横向亮度带 -> 亮列段 -> 七等分拟合。"""
    W, H = img.size
    top = int(H * 0.50)
    crop = img.crop((0, top, W, H))
    scale = 1.0
    if crop.width > 640:
        scale = 640.0 / crop.width
        crop = crop.resize((640, max(1, int(round(crop.height * scale)))), Image.BILINEAR)
    w, h = crop.size
    px = crop.load()
    mask = bytearray(w * h)
    for y in range(h):
        row = y * w
        for x in range(w):
            r, g, b = px[x, y]
            if r > 185 and g > 185 and b > 175 and max(r, g, b) - min(r, g, b) < 55:
                mask[row + x] = 1
    row_prof = [0] * h
    for y in range(h):
        row = y * w
        row_prof[y] = sum(mask[row:row + w])
    peak = max(row_prof) if row_prof else 0
    if peak < w * 0.10:
        return None
    thr = peak * 0.45
    bands = []
    y0 = None
    for y in range(h):
        if row_prof[y] >= thr and y0 is None:
            y0 = y
        elif row_prof[y] < thr and y0 is not None:
            bands.append((y0, y))
            y0 = None
    if y0 is not None:
        bands.append((y0, h))
    if not bands:
        return None
    by0, by1 = max(bands, key=lambda b: b[1] - b[0])
    bh = by1 - by0
    if bh < h * 0.05:
        return None
    col_h = [0] * w
    for y in range(by0, by1):
        row = y * w
        for x in range(w):
            col_h[x] += mask[row + x]
    for frac in (0.55, 0.45, 0.35):
        runs = []
        x0 = None
        for x in range(w):
            if col_h[x] > bh * frac and x0 is None:
                x0 = x
            elif col_h[x] <= bh * frac and x0 is not None:
                runs.append((x0, x))
                x0 = None
        if x0 is not None:
            runs.append((x0, w))
        # 合并挨得很近的段（键中间的图标会把一个键切成两段）
        merged = []
        for a, b in runs:
            if b - a < 6:
                continue
            if merged and a - merged[-1][1] < 9:
                merged[-1] = (merged[-1][0], b)
            else:
                merged.append((a, b))
        if len(merged) == want:
            break
    if len(merged) != want:
        return None
    widths = [b - a for a, b in merged]
    mean_w = sum(widths) / float(want)
    if mean_w < 8:
        return None
    if sum(abs(x - mean_w) for x in widths) / float(want) / mean_w > 0.30:
        return None
    inv = 1.0 / scale
    raw = [((a + b) / 2.0) * inv for a, b in merged]
    # 七等分最小二乘
    mid = (want - 1) / 2.0
    mean_c = sum(raw) / float(want)
    denom = sum((i - mid) ** 2 for i in range(want))
    slope = sum((i - mid) * (raw[i] - mean_c) for i in range(want)) / max(1.0, denom)
    if slope <= 4:
        return None
    centers = [mean_c + (i - mid) * slope for i in range(want)]
    diameter = (sum(widths) / float(want)) * inv
    # 每个键自己的白色重心，再取平均，保证判定线正好在按键中心
    cy_sum = 0.0
    cy_n = 0
    for a, b in merged:
        acc = 0.0
        cnt = 0
        for y in range(by0, by1):
            row = y * w
            for x in range(a, b):
                if mask[row + x]:
                    acc += y
                    cnt += 1
        if cnt > 0:
            cy_sum += acc / cnt
            cy_n += 1
    cy = (cy_sum / cy_n) * inv + top if cy_n else ((by0 + by1) / 2.0) * inv + top
    return [(centers[i], cy) for i in range(want)], diameter / 2.0


class Art:
    def __init__(self, cfg, W, H):
        self.cfg = cfg
        self.resize(W, H)

    def resize(self, W, H):
        self.W, self.H = W, H
        cfg = self.cfg
        self.n = 4 if int(cfg.get("mode", 7)) == 4 else 7
        l7 = W * float(cfg.get("lane_left", 0.20))
        r7 = W * float(cfg.get("lane_right", 0.80))
        if r7 - l7 < 80:
            r7 = l7 + 80
        if self.n == 4:
            # 7 键的第 3~6 个（D F J K）就是 4 键的四个轨道
            sw = (r7 - l7) / 7.0
            self.left = l7 + 2.0 * sw
            self.right = l7 + 6.0 * sw
        else:
            self.left, self.right = l7, r7
        self.lane_w = (self.right - self.left) / float(self.n)
        self.key_y = H * float(cfg.get("key_y", 0.86))
        self.block_w = int(self.lane_w * float(cfg.get("block_scale", 0.86)))
        self.block_h = int(self.block_w * float(cfg.get("block_aspect", 1.0)))
        self.track_alpha = int(cfg.get("track_alpha", 38))
        self.block_alpha = int(cfg.get("block_alpha", 175))
        self.blocks_num = [self._make_block(i, *LANE_COLORS[i]) for i in range(7)]
        self.blocks = self.blocks_num[:self.n]
        self.judges = self._make_judges()
        # 判定字的缩放只取决于窗口大小，开演前备好各档，避免每帧重采样。
        self.judge_frames = {}
        for kind,img in self.judges.items():
            frames = [img, img, img]
            for step in range(3,19):
                k = 1 + step / 100
                frames.append(img.resize((int(img.width*k),int(img.height*k)),Image.BILINEAR))
            self.judge_frames[kind] = frames
            for frame in frames:
                prepare_sprite(frame)
        for block in self.blocks_num:
            prepare_sprite(block)
        self.font_combo = load_font(max(18, int(H * 0.045)))
        self.font_small = load_font(max(12, int(H * 0.018)))
        self.font_ui = load_font(max(16, int(H * 0.028)))

    # 原音 1~7 依次落到 F K D F J K J，D/F/J/K 四个实体键仍对应轨道 0~3。
    MAP4 = {0: 1, 1: 3, 2: 0, 3: 1, 4: 2, 5: 3, 6: 2}

    @staticmethod
    def map_lane(lane7, n):
        if n == 4:
            return Art.MAP4.get(int(lane7), 0)
        return max(0, min(6, lane7))

    def lane_cx(self, i):
        if self.n == 4:
            i = i % 4
        return self.left + (i + 0.5) * self.lane_w

    def _make_block(self, lane, r, g, b):
        """下落按钮：普通厚白圈 + 中间白色数字，和游戏按键同尺寸，无光晕。"""
        d0 = max(10, self.block_w)
        pad = max(4, int(d0 * 0.10))
        size = d0 + pad * 2
        img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
        d = ImageDraw.Draw(img)
        ring_w = max(2, int(round(d0 * 0.05)))
        d.ellipse([pad, pad, pad + d0, pad + d0], fill=(72,51,36,70), outline=(255,244,203,230), width=ring_w)
        num = str(lane + 1)
        f = load_font(int(d0 * 0.36))
        bb = d.textbbox((0, 0), num, font=f)
        tw, th = bb[2] - bb[0], bb[3] - bb[1]
        tx = pad + d0 / 2.0 - tw / 2.0 - bb[0]
        ty = pad + d0 / 2.0 - th / 2.0 - bb[1]
        # 深色描影，只是为了让数字在亮背景上可读，不是光晕
        d.text((tx + max(1, d0 * 0.035), ty + max(1, d0 * 0.035)), num, font=f,
               fill=(30, 30, 45, 70))
        d.text((tx, ty), num, font=f, fill=(255, 249, 222, 250))
        return img

    def _make_judges(self):
        """判定字：和 COMBO 同一字体/描影，只是颜色区分。"""
        out = {}
        h = int(self.H * 0.048)
        f = load_font(h)
        colors = {"perfect": (255, 201, 77), "great": (90, 210, 255), "miss": (255, 92, 122)}
        texts = {"perfect": "PERFECT", "great": "GREAT", "miss": "MISS"}
        for name in ("perfect", "great", "miss"):
            text = texts[name]
            probe = ImageDraw.Draw(Image.new("RGBA", (8, 8), (0, 0, 0, 0)))
            bb = probe.textbbox((0, 0), text, font=f)
            w = bb[2] - bb[0] + 36
            im = Image.new("RGBA", (w, h + 26), (0, 0, 0, 0))
            d = ImageDraw.Draw(im)
            ox, oy = 18 - bb[0], 12 - bb[1]
            d.text((ox + 3, oy + 3), text, font=f, fill=(0, 0, 0, 150))
            d.text((ox, oy), text, font=f, fill=colors[name] + (255,))
            out[name] = im
        return out

    def build_static(self):
        W, H = self.W, self.H
        img = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        d = ImageDraw.Draw(img)
        # 只保留一条判定线（画在按键中心高度）
        y2 = int(round(self.key_y))
        x1, x2 = int(round(self.left)), int(round(self.right))
        d.line([(x1, y2), (x2, y2)], fill=(255, 235, 180, 150), width=max(2, int(H * 0.0035)))
        return img


@lru_cache(maxsize=96)
def cached_text(font,text,anchor,stroke,color,fill):
    x,y,r,b=font.getbbox(text,anchor=anchor,stroke_width=stroke)
    image=Image.new("RGBA",(max(1,r-x),max(1,b-y)))
    ImageDraw.Draw(image).text((-x,-y),text,font=font,anchor=anchor,fill=fill,
                               stroke_width=stroke,stroke_fill=color)
    return image,x,y

def prepare_sprite(im):
    # Paste opaque BGR with its own coverage mask onto the premultiplied DIB.
    if not hasattr(im,"_dib_sprite"):
        r,g,b,mask=im.split()
        src=Image.merge("RGB",(b,g,r))
        src.putalpha(255)
        flat=Image.new("RGBA",im.size)
        flat.paste(src,(0,0),mask)
        im._dib_sprite=src,mask,flat
    return im._dib_sprite

class Overlay:
    def __init__(self):
        self.cfg = load_config()
        self.running = True
        self.hwnd = None
        self.dc_screen = None
        self.mem_dc = None
        self.hbmp = None
        self.bits = None
        self.frame_w = 0
        self.frame_h = 0
        self.art = None
        self.static = None
        self.notes = []
        self.judge = {"kind": "", "until": 0.0}
        self.combo = 0
        self.max_combo = 0
        self.perfect = self.great = self.miss = 0
        self.start = time.perf_counter()
        self.last_rect_check = 0.0
        self.rect = (0, 0, 0, 0)
        self.was_down = [False] * 7
        self.sheets = []
        self.sheet_index = -1
        self.panel = ""
        self.settings_index = -1
        self._row_rects = []
        self._btn_rects = {}
        self.hover_item = -1
        self.status_until = 0.0
        self.status_text = ""
        self._click_pending = False
        self._click_pos = (0, 0)
        self._held_lanes = set()
        self.long_notes={}
        self.demo=False
        self.caret = 0
        self.pending_delete = None
        self.delete_buttons = {}
        self._speed_track = None
        self._speed_drag = False
        self._dance = None
        self._h_drag = False
        self._h_track = None
        self._panel_rect = None
        self._mode_rect = None
        self._digits_rect = None
        self.list_scroll = 0
        self._scroll_drag = None
        self.collapsed = False
        self.icon_img = None
        self.flip_t0 = None
        self.bubble_until = 0.0
        self._last_icon_click = 0.0
        self._pending_expand = None
        self._icon_origin = (0, 0)
        self._play_exit = None
        self.icon_w, self.icon_h = 132, 178
        self._drag = None
        self._panel_keys = []
        self.edit_digits = ""
        self.edit_focus = ""
        self.import_mode = False
        self._hook = None
        self._hook_proc = None
        self._down_scans = {}
        self._manual_inject = {}
        self.calib_dts = None
        self._auto_play = bool(self.cfg["auto_play"])
        self._fg_prev = 0
        self._fg_check = 0.0
        self._countdown = None
        self._pending_start = None
        self._song_end_at = None
        self._create_window()
        self._layout(force=True)
        self._init_sheets()
        if os.environ.get("RHYTHM_SETTINGS") == "1" and self.sheets:
            self._enter_settings(3)

    # ---------- 窗口 ----------
    def _create_window(self):
        hinst = kernel32.GetModuleHandleW(None)
        wc = WNDCLASSW()
        self._wndproc_cb = WNDPROC(self._wndproc)   # 必须保留引用，否则窗口过程指针会失效
        wc.lpfnWndProc = ctypes.cast(self._wndproc_cb, ctypes.c_void_p)
        wc.hInstance = hinst
        wc.lpszClassName = "StarValleyOverlay"
        wc.hCursor = user32.LoadCursorW(None, 32512)
        user32.RegisterClassW(ctypes.byref(wc))
        ex = (WS_EX_LAYERED | WS_EX_TRANSPARENT | WS_EX_TOPMOST | WS_EX_TOOLWINDOW | NO_ACTIVATE)
        self.hwnd = user32.CreateWindowExW(ex, "StarValleyOverlay", "星布谷地 · 悬浮音游",
                                           WS_POPUP, 0, 0, 800, 600, None, None, hinst, None)
        user32.ShowWindow(self.hwnd, SW_SHOWNOACTIVATE)
        self._msg = MSG()
        self._tray_add()
        self._install_hook()
        self._load_icon()

    def _wndproc(self, hwnd, msg, wp, lp):
        if msg == 0x0010:                      # WM_CLOSE
            self.running = False
            user32.PostQuitMessage(0)
            return 0
        if msg == 0x8001:                      # 托盘图标回调
            ev = lp & 0xFFFF
            if ev == 0x0205:                   # 右键
                self._tray_menu()
            elif ev in (0x0201, 0x0203):        # 左键 / 双击
                self._enter_list()
            return 0
        if msg in (0x0201,0x0203) and self.panel == "list" and not self.collapsed:
            x,y = ctypes.c_short(lp & 65535).value, ctypes.c_short(lp >> 16).value
            if self._hit(x,y,self._speed_track):
                self._speed_drag=True
                user32.SetCapture(W.HWND(hwnd))
                self._slide_speed(x)
                return 0
        if self._speed_drag and msg in (0x0200,0x0202,0x0215):
            if msg != 0x0215:
                self._slide_speed(ctypes.c_short(lp & 65535).value)
            if msg != 0x0200:
                self._speed_drag=False
                if msg == 0x0202:
                    user32.ReleaseCapture()
                save_config(self.cfg)
            return 0
        if msg == 0x020A and self.panel == "settings" and hasattr(self,"_max_scroll"):
            delta = ctypes.c_short((wp >> 16) & 0xFFFF).value
            self.h_scroll = min(self._max_scroll, max(0,self.h_scroll + (-1 if delta>0 else 1)))
            return 0
        if msg == 0x0201 and self.panel == "settings" and self._h_track:
            x,y = ctypes.c_short(lp & 65535).value, ctypes.c_short((lp >> 16) & 65535).value
            if self._hit(x,y,self._h_track):
                self._begin_scroll(x)
                user32.SetCapture(W.HWND(hwnd))
                return 0
        if msg == 0x0200 and self.panel == "settings" and getattr(self, "_h_drag", False):
            cx = ctypes.c_short(lp & 0xFFFF).value
            self._hscroll_to_x(cx)
            return 0
        if msg in (0x0202,0x0215) and self._h_drag:
            self._h_drag = False
            if msg == 0x0202:
                user32.ReleaseCapture()
        if msg == 0x020A and self.panel in ("list", "pick"):  # WM_MOUSEWHEEL
            delta = ctypes.c_short((wp >> 16) & 0xFFFF).value
            n = len(self.sheets)
            self.pending_delete = None
            visible = min(n, songbook.library_rows(self.H))
            step = -2 if delta > 0 else 2
            self.list_scroll = max(0, min(max(0, n - visible), self.list_scroll + step))
            return 0
        if msg == 0x0200 and self.panel in ("list", "pick") and self._scroll_drag:
            cx = ctypes.c_short(lp & 0xFFFF).value
            cy = ctypes.c_short((lp >> 16) & 0xFFFF).value
            self._scroll_to_y(cy)
            return 0
        if msg == 0x0202 and self.panel in ("list", "pick"):
            self._scroll_drag = False
        if msg == 0x0201 and getattr(self, "collapsed", False):
            try:
                pt = (ctypes.c_long * 2)()
                user32.GetCursorPos(pt)
                rc = (ctypes.c_long * 4)()
                user32.GetWindowRect(self.hwnd, rc)
                self._drag = {"cursor": (pt[0], pt[1]), "win": (rc[0], rc[1]), "moved": False}
            except Exception as e:
                self._log("icon down err: %s" % e)
            return 0
        if msg == 0x0200 and getattr(self, "collapsed", False) and self._drag:
            pt = ctypes.wintypes.POINT()
            user32.GetCursorPos(ctypes.byref(pt))
            dx = pt.x - self._drag["cursor"][0]
            dy = pt.y - self._drag["cursor"][1]
            if abs(dx) + abs(dy) > 4:
                self._drag["moved"] = True
            if self._drag["moved"]:
                nx = self._drag["win"][0] + dx
                ny = self._drag["win"][1] + dy
                self._icon_origin = (nx, ny)
                user32.SetWindowPos(self.hwnd, HWND_TOPMOST, nx, ny, self.icon_w, self.icon_h,
                                    SWP_NOACTIVATE | SWP_SHOWWINDOW)
            return 0
        if msg == 0x0202 and getattr(self, "collapsed", False):
            if self._drag and not self._drag["moved"]:
                self._on_icon_click()
            elif self._drag and self._drag["moved"]:
                self.cfg["icon_pos"] = list(self._icon_origin)
                save_config(self.cfg)
            self._drag = None
            return 0
        if msg == 0x0201:                      # WM_LBUTTONDOWN
            x = ctypes.c_short(lp & 0xFFFF).value
            y = ctypes.c_short((lp >> 16) & 0xFFFF).value
            self._click_pos = (x, y)
            self._click_pending = True
            return 0
        if msg == 0x0203:                      # WM_LBUTTONDBLCLK
            x = ctypes.c_short(lp & 0xFFFF).value
            y = ctypes.c_short((lp >> 16) & 0xFFFF).value
            self._click_pos = (x, y)
            self._click_pending = True
            return 0
        return user32.DefWindowProcW(hwnd, msg, wp, lp)

    def _load_icon(self):
        try:
            path = os.path.join(ASSETS, "icon.png")
            if os.path.isfile(path):
                im = Image.open(path).convert("RGBA")
                k = 68.0 / im.height
                self.icon_img = im.resize((max(1, int(im.width * k)), max(1, int(im.height * k))), Image.LANCZOS)
        except Exception as e:
            self._log("icon load fail: %s" % e)
            self.icon_img = None

    def _collapse(self):
        if not self.icon_img:
            self._load_icon()
        x, y, w, h = self.rect
        saved = self.cfg.get("icon_pos")
        if saved and len(saved) == 2:
            ix, iy = int(saved[0]), int(saved[1])
        else:
            ix = x + w - self.icon_w - 16
            iy = y + h - self.icon_h - 16
        ix=max(x,min(ix,x+w-self.icon_w))
        iy=max(y,min(iy,y+h-self.icon_h))
        self._icon_origin = (ix, iy)
        self._panel_key=None
        self.collapsed = True
        self._pending_expand = None
        self.flip_t0 = None
        self.bubble_until = 0.0
        self._set_click_through(False)
        user32.SetWindowPos(self.hwnd, HWND_TOPMOST, ix, iy, self.icon_w, self.icon_h,
                            SWP_NOACTIVATE | SWP_SHOWWINDOW)

    def _expand(self):
        self.collapsed = False
        self._pending_expand = None
        x, y, w, h = self.rect
        user32.SetWindowPos(self.hwnd, HWND_TOPMOST, x, y, w, h,
                            SWP_NOACTIVATE | SWP_SHOWWINDOW)
        self.last_rect_check = 0.0
        self._layout(force=True)

    def _on_icon_click(self):
        now = time.perf_counter()
        window=min(.55,max(.30,user32.GetDoubleClickTime()/1000))
        if self._pending_expand is not None and now-self._last_icon_click<=window:
            self._last_icon_click = 0.0
            self._pending_expand = None
            self.flip_t0 = now
            self.flip_count=getattr(self,"flip_count",0)+1
            self.bubble_until = 0.0
        else:
            self._last_icon_click = now
            self._pending_expand = now + window

    def _install_hook(self):
        try:
            self._hook_proc = HOOKPROC(self._ll_keyboard)
            self._hook = user32.SetWindowsHookExW(13, self._hook_proc,
                                                  kernel32.GetModuleHandleW(None), 0)
            if not self._hook: self._log("键盘输入初始化失败")
        except Exception as e:
            self._log("hook fail: %s" % e)

    def _game_active(self):
        return bool(getattr(self,"game_hwnd",None)) and user32.GetForegroundWindow()==self.game_hwnd

    def _lane_event(self, physical, down, when):
        # Track the physical key for release. The judgement lane is folded only in _press.
        if not down:
            held=getattr(self,"long_notes",{}).pop(physical,None)
            if held and held["state"]=="holding":
                now=when-self.start-float(self.cfg.get("judge_offset",0) or 0)/1000
                self._resolve_hold(held,now)
            captured = physical in self._held_lanes
            self._held_lanes.discard(physical)
            for scan in self._manual_inject.pop(physical,()):
                self._release_scan(scan)
            return captured and self.art.n==4
        if physical in self._held_lanes:
            return self.art.n==4
        if self.panel or self.collapsed or not self.notes or self.demo or not self._game_active():
            return False
        self._held_lanes.add(physical)
        self._press(physical,when-self.start)
        return self.art.n==4

    def _ll_keyboard(self,nCode,wParam,lParam):
        if nCode==0 and wParam in (0x100,0x104,0x101,0x105):
            try:
                kb=ctypes.cast(lParam,ctypes.POINTER(KBDLLHOOKSTRUCT)).contents
                if not kb.flags & 0x10:
                    vk=kb.vkCode
                    down=wParam in (0x100,0x104)
                    if vk in VK_LANE and self._lane_event(VK_LANE[vk],down,time.perf_counter()):
                        return 1
                    if down and self.panel=="settings" and self._game_active():
                        if vk in (8,13,35,36,37,39,46) or 48<=vk<=57 or 96<=vk<=105:
                            self._panel_keys.append(vk)
                            return 1
            except Exception as exc:
                self._log("输入处理失败：%r" % exc)
        return user32.CallNextHookEx(self._hook,nCode,wParam,lParam)

    def _tray_add(self):
        try:
            nid = NOTIFYICONDATAW()
            nid.cbSize = ctypes.sizeof(NOTIFYICONDATAW)
            nid.hWnd = self.hwnd
            nid.uID = 1
            nid.uFlags = 1 | 2 | 4
            nid.uCallbackMessage = 0x8001
            nid.hIcon = user32.LoadIconW(None, 32512)
            nid.szTip = "悬浮音游（右键打开/退出）"
            shell32.Shell_NotifyIconW(0, ctypes.byref(nid))
            self._nid = nid
        except Exception as e:
            self._log("托盘图标失败: %s" % e)

    def _tray_remove(self):
        try:
            if getattr(self, "_nid", None) is not None:
                shell32.Shell_NotifyIconW(2, ctypes.byref(self._nid))
        except Exception:
            pass

    def _tray_menu(self):
        menu = user32.CreatePopupMenu()
        user32.AppendMenuW(ctypes.c_void_p(menu), 0x0000, ctypes.c_void_p(1), "打开面板")
        user32.AppendMenuW(ctypes.c_void_p(menu), 0x0000, ctypes.c_void_p(2), "退出")
        pt = POINT()
        user32.GetCursorPos(ctypes.byref(pt))
        user32.SetForegroundWindow(self.hwnd)
        cmd = user32.TrackPopupMenu(ctypes.c_void_p(menu), 0x0102, pt.x, pt.y, 0, self.hwnd, None)
        user32.DestroyMenu(ctypes.c_void_p(menu))
        user32.PostMessageW(self.hwnd, 0, 0, 0)
        if cmd == 1:
            self._enter_list()
        elif cmd == 2:
            self.running = False

    def _set_click_through(self, on):
        val = user32.GetWindowLongPtrW(self.hwnd, -20)
        if on:
            val |= WS_EX_TRANSPARENT
        else:
            val &= ~WS_EX_TRANSPARENT
        user32.SetWindowLongPtrW(self.hwnd, -20, val)
        # 改扩展样式后必须让窗口重新计算，否则鼠标命中不变
        user32.SetWindowPos(self.hwnd, HWND_TOPMOST, self.rect[0], self.rect[1],
                            self.W, self.H, SWP_NOACTIVATE | 0x0020 | SWP_SHOWWINDOW)

    def _is_game_process(self, hwnd):
        try:
            pid = ctypes.c_ulong(0)
            user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
            h = kernel32.OpenProcess(0x1000, False, pid.value)
            if not h:
                return False
            buf = ctypes.create_unicode_buffer(1024)
            size = ctypes.c_ulong(1024)
            ok = kernel32.QueryFullProcessImageNameW(h, 0, buf, ctypes.byref(size))
            kernel32.CloseHandle(h)
            return ok and buf.value.lower().endswith("petitplanet.exe")
        except Exception:
            return False

    def _game_rect(self):
        best = None
        best_hwnd = [None]
        fg = [user32.GetForegroundWindow()]

        @ENUMPROC
        def enum_proc(hwnd, lp):
            nonlocal best
            if not user32.IsWindowVisible(hwnd):
                return True
            if hwnd == self.hwnd:
                return True
            buf = ctypes.create_unicode_buffer(256)
            user32.GetWindowTextW(hwnd, buf, 256)
            title = buf.value.strip()
            hit = (title in GAME_TITLES) or self._is_game_process(hwnd)
            if not hit:
                return True
            r = RECT()
            if user32.GetClientRect(hwnd, ctypes.byref(r)):
                pt = POINT(0, 0)
                user32.ClientToScreen(hwnd, ctypes.byref(pt))
                w, h = r.right - r.left, r.bottom - r.top
                if w <= 400 or h <= 300:
                    return True
                # 只按「屏幕上真正能看到的面积」打分，前台窗口优先
                sw = user32.GetSystemMetrics(0)
                sh = user32.GetSystemMetrics(1)
                ix = max(0, min(pt.x + w, sw) - max(pt.x, 0))
                iy = max(0, min(pt.y + h, sh) - max(pt.y, 0))
                area = ix * iy
                if area <= 0:
                    return True
                score = area + (10 ** 12 if hwnd == fg[0] else 0)
                if best is None or score > best[4]:
                    best = (pt.x, pt.y, w, h, score)
                    best_hwnd[0] = hwnd
            return True

        user32.EnumWindows(enum_proc, 0)
        if best:
            return best_hwnd[0], (best[0], best[1], best[2], best[3])
        return None, (0, 0, user32.GetSystemMetrics(0), user32.GetSystemMetrics(1))

    def _ensure_dib(self, w, h):
        if (w, h) == (self.frame_w, self.frame_h) and self.mem_dc:
            return
        if self.mem_dc:
            self._canvas.close()
            self._pixels.release()
            gdi32.DeleteDC(self.mem_dc)
            gdi32.DeleteObject(self.hbmp)
        if not self.dc_screen:
            self.dc_screen = user32.GetDC(0)
        self.mem_dc = gdi32.CreateCompatibleDC(self.dc_screen)
        bmi = BITMAPINFO()
        bmi.bmiHeader.biSize = ctypes.sizeof(BITMAPINFOHEADER)
        bmi.bmiHeader.biWidth = w
        bmi.bmiHeader.biHeight = -h
        bmi.bmiHeader.biPlanes = 1
        bmi.bmiHeader.biBitCount = 32
        ppv = ctypes.c_void_p()
        self.hbmp = gdi32.CreateDIBSection(self.mem_dc, ctypes.byref(bmi), 0, ctypes.byref(ppv), None, 0)
        gdi32.SelectObject(self.mem_dc, self.hbmp)
        self.bits = ppv
        if not self.hbmp or not ppv.value:
            raise OSError("无法创建悬浮窗口画布")
        self.frame_w, self.frame_h = w, h
        self._pixels = memoryview((ctypes.c_ubyte*(w*h*4)).from_address(ppv.value)).cast("B")

        # Pillow normally treats borrowed images as read-only. This DIB is owned
        # by this window, writable and closed before its bitmap is released.
        self._canvas=Image.frombuffer("RGBA",(w,h),self._pixels,"raw","RGBA",0,1)
        self._canvas.readonly=0
        self._surface=None

    def _present(self,img,x,y):
        w,h=img.size
        self._ensure_dib(w,h)
        if img is not self._canvas:
            self._surface=None
            self._pixels[:]=img.convert("RGBa").tobytes("raw","BGRa")
        pt_dst, pt_src, size = POINT(x, y), POINT(0, 0), SIZE(w, h)
        blend = BLENDFUNCTION(AC_SRC_OVER, 0, 255, AC_SRC_ALPHA)
        user32.UpdateLayeredWindow(self.hwnd, self.dc_screen, ctypes.byref(pt_dst),
                                   ctypes.byref(size), self.mem_dc, ctypes.byref(pt_src), 0,
                                   ctypes.byref(blend), ULW_ALPHA)

    # ---------- 布局/校准 ----------
    def _layout(self, force=False):
        now = time.perf_counter()
        if not force and now - self.last_rect_check < 1.0:
            return
        self.last_rect_check = now
        hwnd, rect = self._game_rect()
        self.game_hwnd = hwnd
        changed = (rect != self.rect)
        if changed or force:
            self.rect = rect
            self.game_hwnd = hwnd
            x, y, w, h = rect
            user32.SetWindowPos(self.hwnd, HWND_TOPMOST, x, y, w, h, SWP_NOACTIVATE | SWP_SHOWWINDOW)
            self.W, self.H = w, h
            if not getattr(self, "_logged_layout", False):
                self._logged_layout = True
                self._log("layout %dx%d dpi=%s" % (w, h, DPI_MODE))
            self.art = Art(self.cfg, w, h)
            self.static = self.art.build_static()
            self._ensure_dib(w, h)
            if hwnd and (force or not self.notes) and self.cfg.get("auto_calibrate", True):
                self._auto_calibrate()

    def _log(self, msg):
        try:
            with open(os.path.join(BASE, "校准日志.txt"), "a", encoding="utf-8") as f:
                f.write("%s  %s\n" % (time.strftime("%H:%M:%S"), msg))
        except Exception:
            pass

    def _auto_calibrate(self):
        if not getattr(self, "game_hwnd", None):
            return False
        try:
            user32.SetWindowPos(self.hwnd, HWND_TOPMOST, -30000, -30000, self.W, self.H, SWP_NOACTIVATE)
            time.sleep(0.06)
            img = grab_screen(self.rect[0], self.rect[1], self.W, self.H)
        except Exception as e:
            self._log("抓图失败: %s" % e)
            return False
        finally:
            try:
                user32.SetWindowPos(self.hwnd, HWND_TOPMOST, self.rect[0], self.rect[1],
                                    self.W, self.H, SWP_NOACTIVATE | SWP_SHOWWINDOW)
            except Exception:
                pass
        res = detect_keys(img, 7)
        if not res:
            self._log("识别失败（%dx%d），用上次保存的位置" % (self.W, self.H))
            return False
        centers, radius = res
        xs = [c[0] for c in centers]
        ys = [c[1] for c in centers]
        spacing = (xs[-1] - xs[0]) / 6.0
        if spacing < 20:
            self._log("识别失败：间距太小 %.1f" % spacing)
            return False
        # 合理性检查：7 个键的间距和位置必须符合布局，避免识别到别的白色 UI
        cy = sum(ys) / 7.0
        low = self.W * 0.055
        high = self.W * 0.16
        if not (low <= spacing <= high):
            self._log("识别结果不合理（间距 %.1fpx），已忽略" % spacing)
            return False
        if spacing * 6 > self.W * 0.92:
            self._log("识别结果太宽（%.1fpx），已忽略" % (spacing * 6))
            return False
        if not (self.H * 0.45 <= cy <= self.H * 0.99):
            self._log("识别结果位置不合理（y=%.0f），已忽略" % cy)
            return False
        left, right = xs[0] - spacing / 2.0, xs[0] + 6.5 * spacing
        self.cfg["lane_left"] = max(0.0, min(1.0, left / self.W))
        self.cfg["lane_right"] = max(0.0, min(1.0, right / self.W))
        self.cfg["key_y"] = max(0.2, min(0.99, (sum(ys) / 7.0) / self.H))
        self.cfg["block_scale"] = 0.84
        self._apply_cfg()
        save_config(self.cfg)
        self._log("自动校准成功：间距 %.1fpx，判定线 %.1f%%，块径 %.1fpx" %
                  (spacing, self.cfg["key_y"] * 100, spacing * 0.84))
        return True

    def _apply_cfg(self):
        self.art = Art(self.cfg, self.W, self.H)
        self.static = self.art.build_static()

    def _cursor(self):
        pt = POINT()
        user32.GetCursorPos(ctypes.byref(pt))
        return pt.x - self.rect[0], pt.y - self.rect[1]

    def _poll(self):
        if self.panel:
            self._panel_poll()
            return
        if self._click_pending:
            self._click_pending=False
            cx, cy = self._click_pos
            if self._hit(cx, cy, self._play_exit):
                self._enter_list()
                return
        # One physical press has one source. Poll only if no hook is available.
        if not self._hook and self.notes and not self.demo and self._game_active():
            for i, (_, vk) in enumerate(KEYS):
                down = bool(user32.GetAsyncKeyState(vk) & 0x8000)
                if down != self.was_down[i]:
                    self._lane_event(i,down,time.perf_counter())
                self.was_down[i] = down

    def _sheet_dir(self):
        return os.path.join(BASE, "乐谱")

    def _init_sheets(self):
        from bugu import restore_downloads

        folder = self._sheet_dir()
        try:
            restore_downloads(folder)
        except OSError as exc:
            self._log(f"恢复已下载谱面失败：{exc}")
        try:
            self.sheets = encore.load(folder)
        except Exception:
            self.sheets = []
        self._enter_list()

    def _start_with_countdown(self, idx, gaps=None):
        if not self.sheets:
            return
        idx = max(0, min(len(self.sheets) - 1, idx))
        if not self.game_hwnd:
            self._toast("请先打开星布谷地的演奏界面")
            return
        if not self._hook and self.art.n==4:
            self._toast("四键输入不可用，请退出后重启插件")
            return
        user32.SetForegroundWindow(self.game_hwnd)
        if gaps is None:
            saved = (self.cfg.get("sheet_gaps") or {}).get(self.sheets[idx]["name"])
            if saved:
                gaps = saved
        self.panel = ""
        self._set_click_through(False)
        self.combo = 0
        self.notes = []
        self._song_end_at = None
        self._held_lanes.clear()
        self.was_down=[False]*7
        self.judge={"kind":"","until":0}
        self._pending_start = (idx, gaps)
        self._countdown = time.perf_counter() + COUNTDOWN_SECONDS
        self.status_text = ""

    def _check_focus(self):
        t = time.perf_counter()
        if t - self._fg_check < (0.016 if self._held_lanes or self._down_scans else 0.15):
            return
        self._fg_check = t
        try:
            fg = user32.GetForegroundWindow()
        except Exception:
            return
        if fg != self._fg_prev or (fg != self.game_hwnd and (self._held_lanes or self._down_scans)):
            self._fg_prev = fg
            if fg != self.game_hwnd:
                for scan in list(self._down_scans):
                    self._release_scan(scan)
                self._manual_inject.clear()
                for n in self.long_notes.values():
                    if n['state']=='holding': self._resolve_hold(n,t-self.start)
                self.long_notes.clear()
                self._held_lanes.clear()

    def _tick_icon(self):
        w, h = self.icon_w, self.icon_h
        frame = Image.new("RGBA", (w, h), (0, 0, 0, 0))
        now = time.perf_counter()
        img = self.icon_img
        angle=jump=0.
        sx=sy=1.
        special=getattr(self,'flip_count',0)%3==0
        phase=-1
        if self.flip_t0 is not None:
            t=max(0.,now-self.flip_t0)
            if t<.13:
                q=math.sin(math.pi*.5*t/.13)**2
                sx,sy=1+.11*q,1-.2*q
                angle=9*q
            elif t<.77:
                phase=(t-.13)/.64
                lift=4*phase*(1-phase)
                jump=76*lift
                roll=phase*phase*(3-2*phase)
                angle=9*(1-phase)**4-360*roll
                sx=1+.11*max(0,1-10*phase)-.12*lift
                sy=1-.2*max(0,1-10*phase)-.12*lift
            elif t<1.05:
                q=(t-.77)/.28
                pulse=math.sin(3*math.pi*q)*(1-q)**2
                sx,sy=1+.18*pulse,1-.23*pulse
                jump=5*max(0,-math.sin(2*math.pi*q))
            else:
                self.flip_t0=None
                self.bubble_until=now+1.55
        if img is not None:
            cur=img
            if self.flip_t0 is not None:
                cur=img.resize((round(img.width*sx),round(img.height*sy)),Image.Resampling.LANCZOS)
                cur=cur.rotate(angle,resample=Image.Resampling.BICUBIC,expand=True)
                if special and 0<phase<1:
                    d=ImageDraw.Draw(frame)
                    for i in range(6):
                        a=math.tau*(i/6+phase*.25)
                        cx=w/2+math.cos(a)*53
                        cy=h-48-jump+math.sin(a)*45
                        r=round(6*math.sin(math.pi*phase))
                        d.polygon([(cx+r*dx,cy+r*dy) for dx,dy in [(0,-1),(.28,-.28),(1,0),(.28,.28),(0,1),(-.28,.28),(-1,0),(-.28,-.28)]],fill='#ffe595')
            px=round((w-cur.width)/2)
            py=round(h-14-img.height*sy/2-jump-cur.height/2)
            frame.alpha_composite(cur,(px,py))
        if self.bubble_until > now:
            d = ImageDraw.Draw(frame)
            txt = "摘到星星啦" if special else "后空翻了喵"
            f = load_font(int(h * 0.095))
            bb = d.textbbox((0, 0), txt, font=f)
            bw, bh = bb[2] - bb[0] + 36, bb[3] - bb[1] + 24
            bx = int(w / 2 - bw / 2)
            by = 8
            d.rounded_rectangle([bx, by, bx + bw, by + bh], radius=int(bh / 2),
                                fill=(255, 255, 255, 245), outline=(255, 140, 185, 250), width=3)
            d.rounded_rectangle([bx + 5, by + 5, bx + bw - 5, by + bh - 5], radius=int((bh - 10) / 2),
                                outline=(255, 205, 225, 200), width=1)
            d.text((bx + 18 - bb[0], by + (bh - (bb[3] - bb[1])) / 2 - bb[1]), txt, font=f,
                   fill=(210, 70, 120, 255))
            tail_y = by + bh - 4
            d.polygon([(w / 2 - 10, tail_y), (w / 2 + 10, tail_y), (w / 2, tail_y + 14)],
                      fill=(255, 255, 255, 245))
            d.polygon([(w / 2 - 10, tail_y), (w / 2 - 4, tail_y), (w / 2, tail_y + 14)],
                      outline=(255, 140, 185, 250))
        self._present(frame, self._icon_origin[0], self._icon_origin[1])
        if self._pending_expand is not None and now >= self._pending_expand and self.flip_t0 is None:
            self._expand()

    def _slide_speed(self, x):
        left,_,right,_ = self._speed_track
        self.cfg["scroll_speed"]=round(min(5,max(.5,.5+4.5*(x-left)/max(1,right-left))),1)

    def _open_dance(self):
        import subprocess
        path=os.path.join(BASE,"dance","live.py")
        if not os.path.isfile(path):
            self._toast("缺少跟跳模块，请检查 dance 文件夹")
            return
        try:
            self._dance = subprocess.Popen(
                [os.path.join(BASE,"runtime","pythonw.exe"),"-B","-X","utf8",path,str(self.hwnd)],
                cwd=BASE, creationflags=subprocess.CREATE_NO_WINDOW)
        except OSError as exc:
            self._toast("跟跳启动失败："+str(exc))
            return
        self.panel="dance"
        self._panel_key=None
        self._tray_remove()
        user32.ShowWindow(self.hwnd,0)

    def _delete_click(self, x, y):
        if self.pending_delete is not None:
            idx = self.pending_delete
            self.pending_delete = None
            if self._hit(x,y,self._btn_rects.get("confirm_delete")):
                try:
                    encore.remove(self,idx)
                    save_config(self.cfg)
                    self._toast("已移至删除目录")
                except (OSError,ValueError) as exc:
                    self._toast(str(exc))
            return True
        for idx,rect in self.delete_buttons.items():
            if self._hit(x,y,rect):
                self.pending_delete=idx
                return True
        return False

    def _panel_poll(self):
        x, y = self._cursor()
        click = False
        if getattr(self, "_click_pending", False):
            self._click_pending = False
            x, y = self._click_pos
            click = True
        typed = list(getattr(self, "_panel_keys", []))
        self._panel_keys = []

        if self.panel == "result":
            if not click:return
            for action,rect in self._btn_rects.items():
                if not self._hit(x,y,rect): continue
                if action=="retry":
                    self._start_with_countdown(self.sheet_index)
                else: self._enter_list()
                return
            return

        if click and self.panel in ("pick","list"):
            if self._delete_click(x,y):
                return
            for idx in self._row_ids:
                if self._hit(x,y,self._btn_rects.get(f"star_{idx}")):
                    name=self.sheets[idx]["name"]
                    stars=self.cfg["starred"]
                    if name in stars:
                        stars.remove(name)
                    else:
                        stars.insert(0,name)
                        self.list_scroll=0
                    self.hover_item=-1
                    save_config(self.cfg)
                    return

        if self.panel == "pick":
            self.hover_item = -1
            for r, idx in zip(self._row_rects, getattr(self, "_row_ids", [])):
                if self._hit(x, y, r):
                    self.hover_item = idx
                    break
            if not click:
                return
            if getattr(self, "_scroll_bar", None) and self._hit(x, y, self._scroll_bar):
                self._scroll_drag = True
                self._scroll_to_y(y)
                return
            if self._btn_rects.get("import") and self._hit(x, y, self._btn_rects["import"]):
                self.panel = "settings"
                self._settings_action("new")
                return
            if self._btn_rects.get("back") and self._hit(x, y, self._btn_rects["back"]):
                self._enter_list()
                return
            if self.hover_item >= 0:
                self._enter_settings(self.hover_item)
                return
            return

        if self.panel == "list":
            self.hover_item = -1
            for r, idx in zip(self._row_rects, getattr(self, "_row_ids", [])):
                if self._hit(x, y, r):
                    self.hover_item = idx
                    break
            if not click:
                return
            for key,delta in (("slower",-.1),("faster",.1),("reset_speed",0)):
                if self._hit(x,y,self._btn_rects.get(key)):
                    value=self.cfg["scroll_speed"]+delta if delta else 1.
                    self.cfg["scroll_speed"]=round(max(.5,min(5,value)),1)
                    save_config(self.cfg)
                    return
            if self._hit(x,y,self._btn_rects.get("dance")):
                self._open_dance()
                return
            online = self._hit(x,y,self._btn_rects.get("online"))
            if online or self._hit(x,y,self._btn_rects.get("free")):
                self.panel="free"
                self.notes=[]
                user32.ShowWindow(self.hwnd,0)
                self._tray_remove()
                try:
                    if online:
                        import bugu
                        bugu.show(self)
                    else:
                        encore.free_play(self)
                except Exception as exc:
                    import traceback
                    self._log(traceback.format_exc())
                    self._toast(("在线曲库" if online else "随心弹")+"启动失败："+str(exc))
                finally:
                    self._tray_add()
                    self._enter_list()
                    user32.ShowWindow(self.hwnd,SW_SHOWNOACTIVATE)
                return
            if self._mode_rect and self._hit(x, y, self._mode_rect):
                new_mode = 4 if int(self.cfg.get("mode", 7)) == 7 else 7
                self.cfg["mode"] = new_mode
                save_config(self.cfg)
                self._apply_cfg()
                self._auto_calibrate()
                self._toast("已切换到 %d 键模式" % new_mode)
                return
            if getattr(self, "_scroll_bar", None) and self._hit(x, y, self._scroll_bar):
                self._scroll_drag = True
                self._scroll_to_y(y)
                return
            if self._btn_rects.get("auto") and self._hit(x, y, self._btn_rects["auto"]):
                self._auto_play = not self._auto_play
                self.cfg["auto_play"] = self._auto_play
                save_config(self.cfg)
                self._toast("自动弹：%s" % ("开" if self._auto_play else "关"))
                return
            if self._btn_rects.get("collapse") and self._hit(x, y, self._btn_rects["collapse"]):
                self._collapse()
                return
            if self._btn_rects.get("quit") and self._hit(x, y, self._btn_rects["quit"]):
                self.running = False
                return
            if self._btn_rects.get("settings") and self._hit(x, y, self._btn_rects["settings"]):
                self.panel = "pick"
                self.list_scroll = 0
                self._set_click_through(False)
                return
            if self.hover_item >= 0:
                self._start_with_countdown(self.hover_item)
            return

        self.hover_item = -1
        if click:
            if getattr(self,"game_hwnd",None) and not self._game_active():
                user32.SetForegroundWindow(self.game_hwnd)
            if getattr(self, "_digits_rect", None) and self._hit(x, y, self._digits_rect):
                self._commit_cell()
                self.sel_cell = None
                self.edit_focus = "digits"
                self.caret = self.h_scroll + sum(x>=centre for centre in self._digit_centres)
                return
            if getattr(self, "_h_track", None) and self._hit(x, y, self._h_track):
                self._begin_scroll(x)
                return
            for k, r in list(getattr(self, "_pad", {}).items()):
                if self._hit(x, y, r):
                    if self.sel_cell and self.sel_cell[1]=="chord":
                        self._chord_key(k)
                    elif k == "bs":
                        self.ms_text = self.ms_text[:-1]
                    elif k == "ok":
                        self._commit_cell()
                        self.sel_cell = None
                    elif len(self.ms_text) < 4:
                        self.ms_text += k
                    return
            for key, r in list(getattr(self, "_cells", {}).items()):
                if self._hit(x, y, r):
                    self._commit_cell()
                    self.sel_cell = key
                    self.ms_text = ""
                    self.edit_focus = "cell"
                    return
            if getattr(self, "_btn_rects_new", None) and self._hit(x, y, self._btn_rects_new):
                self._settings_action("new")
                return
            for name, r in getattr(self, "_btn_rects", {}).items():
                if self._hit(x, y, r):
                    self._settings_action(name)
                    return
        for vk in typed:
            if self.sel_cell:
                if self.sel_cell[1]=="chord":
                    if vk in (8,46,13):
                        self._chord_key({8:"bs",46:"clear",13:"ok"}[vk])
                    elif 48<=vk<=55 or 96<=vk<=103:
                        self._chord_key(str(vk-(96 if vk>=96 else 48)))
                    continue
                if vk==13:
                    self._commit_cell()
                    self.sel_cell=None
                elif vk==8:
                    self.ms_text=self.ms_text[:-1]
                elif len(self.ms_text)<4 and (48<=vk<=57 or 96<=vk<=105):
                    self.ms_text+=str(vk-(96 if vk>=96 else 48))
            elif self.edit_focus=="digits":
                self._edit_key(vk)

    def _chord_key(self,key):
        i,_=self.sel_cell
        item=self.edit_notes[i]
        digits=item.get("chord","")
        if key=="ok":
            self.sel_cell=None
        elif key in ("clear","0"):
            item["chord"]=""
        elif key=="bs":
            item["chord"]=digits[:-1]
        elif key in "1234567" and int(key)!=item["lane"]+1:
            item["chord"]=digits.replace(key,"") if key in digits else digits+key

    def _edit_key(self,vk):
        p=self.caret
        n=len(self.edit_notes)
        if vk in (35,36,37,39):
            p={35:n,36:0,37:max(0,p-1),39:min(n,p+1)}[vk]
        elif vk in (8,46):
            at=p-1 if vk==8 else p
            if not 0<=at<n:
                return
            self.edit_notes.pop(at)
            self.edit_digits=self.edit_digits[:at]+self.edit_digits[at+1:]
            p=at
        elif 48<=vk<=55 or 96<=vk<=103:
            digit=vk-(96 if vk>=96 else 48)
            gap=self.edit_notes[max(0,p-1)]["gap"] if n else 400
            self.edit_notes.insert(p,dict(lane=digit-1 if digit else None,hold=60 if digit else 0,gap=gap))
            self.edit_digits=self.edit_digits[:p]+str(digit)+self.edit_digits[p:]
            p+=1
        else:
            return
        self.caret=p
        self._max_scroll=max(0,len(self.edit_notes)-8)
        self.h_scroll=max(0,min(self._max_scroll,min(p,max(self.h_scroll,p-8))))

    def _save_settings_to_disk(self, nm=None):
        self._commit_cell()
        self._sync_digits()
        if not any(n["lane"] is not None for n in self.edit_notes):
            self._toast("至少需要一个音符")
            return False
        try:
            if self.import_mode:
                os.makedirs(self._sheet_dir(),exist_ok=True)
                path = os.path.join(self._sheet_dir(), nm+".txt")
            else:
                sh = self.sheets[self.settings_index]
                nm, path = sh["name"], sh["path"]
            body = "".join("[%s]%s" % (n["gap"], "0" if n["lane"] is None else n["lane"]+1)
                           for n in self.edit_notes)
            with open(path+".tmp","w",encoding="utf-8") as f:
                chords=[encore.chord_digits(n.get("chord",""),n["lane"]) or "-" for n in self.edit_notes]
                has_chords=any(d!="-" for d in chords)
                tag=encore.HEADER if not self.import_mode and sh.get("recorded") else "# RhythmUI arrangement 1"
                f.write(tag+"\n# holds "+" ".join(str(n["hold"]) for n in self.edit_notes if n["lane"] is not None)+"\n")
                if has_chords:
                    f.write("# chords "+" ".join(chords)+"\n")
                f.write("# %s\n间隔=%s\n%s\n" % (nm,self.edit_notes[0]["gap"],body))
            os.replace(path+".tmp",path)
            for k in ("sheet_intervals","sheet_gaps","sheet_holds"):
                self.cfg.get(k,{}).pop(nm,None)
            save_config(self.cfg)
            self.sheets = encore.load(self._sheet_dir())
            self.sheet_index = next((i for i,sh in enumerate(self.sheets) if sh["name"]==self.cfg.get("sheet")),-1)
            return True
        except Exception as e:
            self._toast("保存失败：%s" % e)
            return False

    def _enter_list(self):
        if self.collapsed: self._expand()
        self._panel_key=None
        self._countdown = self._pending_start = self._play_exit = None
        self._song_end_at=None
        self.notes=[]
        self.calib_dts = None
        self.combo = 0
        for scan in list(self._down_scans):
            self._release_scan(scan)
        self._manual_inject = {}
        self._held_lanes.clear()
        self._panel_keys.clear()
        self._click_pending=False
        self._row_rects=[]
        self._row_ids=[]
        self._btn_rects={}
        self.delete_buttons={}
        self.pending_delete=None
        self.long_notes={}
        self.panel = "list"
        self.hover_item = -1
        self._set_click_through(False)

    def _enter_settings(self, idx):
        if not self.sheets:
            return
        idx = max(0, min(len(self.sheets) - 1, idx))
        sh = self.sheets[idx]
        self.settings_index = idx
        self.panel = "settings"
        self.hover_item = -1
        self._set_click_through(False)
        self.ms_text = ""
        self.edit_focus = ""
        self.caret = 0
        self.import_mode = False
        self.edit_digits = "".join("0" if lane is None else str(lane+1) for lane,dt in sh["steps"])
        holds = iter(sh.get("holds") or (self.cfg.get("sheet_holds") or {}).get(sh["name"]) or [])
        self.edit_notes = [{"lane":lane, "gap":dt, "hold":0 if lane is None else next(holds,60)}
                           for lane,dt in sh["steps"]]
        for note,value in zip(self.edit_notes,sh.get("chords",[])):
            note["chord"]=encore.chord_digits(value,note["lane"])
        self.sel_cell = None
        self.h_scroll = 0
        self._max_scroll = max(0,len(self.edit_notes)-8)

    def _start_sheet(self, idx, interval=None, gaps=None):
        if not self.sheets:
            return
        idx = max(0, min(len(self.sheets) - 1, idx))
        sh = self.sheets[idx]
        self.sheet_index = idx
        self.panel = ""
        self._set_click_through(False)
        if sh.get("recorded") or (sh.get("arranged") and interval is None):
            interval=sh["interval"]
            gaps=None
        if interval is None:
            saved = (self.cfg.get("sheet_intervals") or {}).get(sh["name"])
            interval = float(saved) if saved else None
        notes = []
        used_gaps = None
        try:
            steps = sh["steps"]
            if gaps is not None and len(gaps) == len(steps):
                t = 2000.0
                for (lane, _dt), dt in zip(steps, gaps):
                    if lane is not None:
                        notes.append({"lane": lane, "t": round(t, 1)})
                    t += float(dt)
                used_gaps = gaps
            else:
                notes = sheets_mod.steps_to_notes(sh, interval)
        except Exception:
            notes = []
        if not notes:
            used_gaps = None
            try:
                notes = sheets_mod.steps_to_notes(sh, interval)
            except Exception:
                notes = []
        if used_gaps is not None:
            self.cfg.setdefault("sheet_gaps", {})[sh["name"]] = \
                [round(float(g), 1) for g in used_gaps]
            save_config(self.cfg)
        if not notes:
            self._enter_settings(idx)
            self._toast("这首歌没有可弹的音符，检查乐谱")
            return
        # 乐谱时间单位是毫秒，渲染用秒，这里统一换算
        n_lanes = getattr(self.art, "n", 7)
        holds = list(sh.get("holds") or (self.cfg.get("sheet_holds") or {}).get(sh["name"]) or [])
        if len(holds) != len(notes):
            holds = [60] * len(notes)
        notes = [{"lane": Art.map_lane(int(n["lane"]), n_lanes), "src": int(n["lane"]),
                  "hold": max(1, int(holds[i])) / 1000.0,
                  "t": float(n["t"]) / 1000.0} for i, n in enumerate(notes)]
        self.notes = [dict(n, state="pending") for n in notes]
        self.notes=encore.expand_chords(sh,self.notes,n_lanes,Art.map_lane)
        self.demo=self._auto_play and n_lanes==7
        self.long_notes={}
        self._song_end_at = max(n["t"]+n["hold"] for n in self.notes) + 1.2
        self.combo = 0
        self.max_combo = 0
        self.perfect = self.great = self.miss = 0
        self.judge = {"kind": "", "until": 0.0}
        self.cfg["sheet"] = sh["name"]
        self._first_note = 0
        save_config(self.cfg)
        self.start=time.perf_counter()

    def _sync_digits(self):
        # Keep 0 as a timed rest; it advances rhythm without creating a note.
        old = self.edit_notes
        base = int(old[0]["gap"]) if old else 400
        new = []
        for i, ch in enumerate(self.edit_digits):
            if ch not in "01234567":
                continue
            i = len(new)
            hold = (int(old[i]["hold"]) or 60) if i < len(old) else 60
            gap = old[i]["gap"] if i < len(old) else base
            if ch == "0":
                new.append({"lane": None, "hold": 0, "gap": gap})
            else:
                cell={"lane": int(ch) - 1, "hold": hold, "gap": gap}
                if i<len(old) and old[i]["lane"]==cell["lane"] and old[i].get("chord"):
                    cell["chord"]=old[i]["chord"]
                new.append(cell)
        self.edit_notes = new

    def _commit_cell(self):
        if not self.sel_cell:
            return
        i, field = self.sel_cell
        if field=="chord": return
        try:
            v = int(self.ms_text)
        except Exception:
            return
        v = max(10, min(9000, v))
        if 0 <= i < len(self.edit_notes):
            self.edit_notes[i][field] = v

    def _toast(self, text):
        self.status_text = text
        self.status_until = time.perf_counter() + 1.6

    # ---------- 面板交互 ----------
    def _hit(self, x, y, rect):
        return rect is not None and rect[0] <= x <= rect[2] and rect[1] <= y <= rect[3]

    def _settings_action(self, name):
        if name=="songfile":
            self.edit_focus=""
            self._commit_cell()
            self.sel_cell=None
            try:
                os.startfile(os.path.join(BASE,"随心弹","songs.txt"))
            except OSError as exc:
                self._toast("打开曲库失败："+str(exc))
            return
        if name == "cancel":
            self._enter_list()
            return
        if name == "new":
            self.import_mode = True
            self.settings_index = 0
            self.edit_notes = []
            self.caret = 0
            self.edit_digits = self.ms_text = ""
            self.edit_focus = "digits"
            self.sel_cell = None
            self.h_scroll = 0
            return
        idx = self.settings_index
        sh = self.sheets[idx] if not self.import_mode else None
        if name == "calib":
            if self._save_settings_to_disk():
                self._start_calibration()
            return
        if name == "paste":
            txt = clipboard_text()
            digits = "".join(ch for ch in txt if ch in "01234567")
            if digits:
                self._commit_cell()
                if digits!=self.edit_digits:
                    for note in self.edit_notes:
                        note.pop("chord",None)
                self.edit_digits = digits
                self.caret = 0
                self._sync_digits()
                self.sel_cell = None
                self.edit_focus = "digits"
                self.h_scroll = 0
                self._toast("已粘贴 %d 拍" % len(digits))
            else:
                self._toast("剪贴板里没有 0~7 的数字")
            return
        if name == "save":
            self._commit_cell()
            self._sync_digits()
            if not any(note["lane"] is not None for note in self.edit_notes):
                self._toast("至少需要一个音符")
                return
            if self.import_mode:
                num = len(self.sheets)+1
                while os.path.exists(os.path.join(self._sheet_dir(), "新歌%d.txt"%num)):
                    num += 1
                nm = "新歌%d"%num
            else:
                nm = sh["name"]
            if self._save_settings_to_disk(nm):
                self._enter_list()
                self._toast("已保存 · "+nm)
            return


    def _release_scan(self, scan):
        if scan in self._down_scans:
            try:
                scan_up(scan)
            except Exception:
                pass
            self._down_scans.pop(scan, None)

    def _inject_scan(self, scan, hold):
        # 同一个键还在按下时先松开，保证游戏能收到一次新的“按下”
        self._release_scan(scan)
        ok = scan_down(scan)
        if not ok:
            self._toast("游戏未收到映射键，请检查启动权限")
            self._log("inject fail scan=%d err=%d" % (scan, ctypes.get_last_error()))
        self._down_scans[scan] = time.perf_counter() + max(0.02, float(hold))

    def _inject_note(self, n):
        lane7 = n.get("src", n["lane"])
        scan = LANE_SCAN[max(0, min(6, lane7))]
        self._inject_scan(scan, n.get("hold", 0.06))

    def _start_calibration(self):
        base = 0.5
        lead = 2.5
        self.notes = [{"lane": Art.map_lane(3,self.art.n), "src": 3, "hold": 0.06, "t": lead + i * base, "state": "pending"}
                      for i in range(20)]
        self._song_end_at = None
        self.demo=False
        self._first_note = 0
        self.calib_dts = []
        self.panel = ""
        self._set_click_through(False)
        self.start = time.perf_counter()
        self.combo = 0
        self.perfect = self.great = self.miss = 0
        self.judge = {"kind": "", "until": 0.0}
        self._toast("校准判定：圆圈压到 F 键时按 F，弹 20 次")

    def _press(self, lane, now=None):
        physical = lane
        lane = Art.map_lane(physical, self.art.n)
        if now is None:
            now = time.perf_counter() - self.start
        if self.calib_dts is not None:
            best2, best2d = None, 1e9
            for n in self.notes:
                if n["state"] != "pending":
                    continue
                d = now - n["t"]
                if abs(d) < best2d:
                    best2, best2d = n, d
            if best2 is not None and abs(best2d) < 0.30:
                self.calib_dts.append(best2d)
                best2["state"] = "hit"
                self._judge("perfect" if abs(best2d) < 0.12 else "great", best2["lane"])
            return
        now = now - float(self.cfg.get("judge_offset", 0) or 0) / 1000.0
        best, bestd = None, 1e9
        for i in range(getattr(self,"_first_note",0),len(self.notes)):
            n=self.notes[i]
            if n["t"]>now+GREAT_MS/1000+.000001:
                break
            if n["state"] != "pending" or n["lane"] != lane:
                continue
            d = abs(now - n["t"])
            if d < bestd:
                best, bestd = n, d
        if best is None:
            return
        error_ms=round(bestd*1000,6)
        if error_ms > GREAT_MS:
            return
        kind = "perfect" if error_ms <= PERFECT_MS else "great"
        best["state"] = "hit"

        if getattr(self.art, "n", 7) == 4:       # 4 键纯映射：发音符原本的键
            scans = [LANE_SCAN[src] for src in best.get("sources",[best.get("src",best["lane"])])]
            self._manual_inject[physical] = scans
            for scan in scans:
                self._inject_scan(scan, float("inf"))  # 随手指释放，失焦或返回时兜底释放
        if best.get("hold",0)>.20:
            best.update(state="holding",head=kind)
            self.long_notes[physical]=best
        else:
            self._judge(kind,lane)

    def _resolve_hold(self,n,now):
        early=n["t"]+n["hold"]-now
        kind=n["head"]
        if early>min(.160,n["hold"]*.4): kind="miss"
        elif early>.070: kind="great"
        n["state"]="miss" if kind=="miss" else "hit"
        self._judge(kind,n["lane"])

    def _judge(self, kind, lane=-1):
        self.judge = {"kind": kind, "lane": lane,
                      "until": time.perf_counter() + self.cfg.get("judge_hold", 0.55)}
        if kind == "miss":
            self.miss += 1
            self.combo = 0
        else:
            if kind == "perfect":
                self.perfect += 1
            else:
                self.great += 1
            self.combo += 1
            self.max_combo = max(self.max_combo, self.combo)

    def _scroll_to_y(self, cy):
        bar = getattr(self, "_scroll_bar", None)
        if not bar:
            return
        n = len(self.sheets)
        visible = min(n, songbook.library_rows(self.H))
        if n <= visible:
            return
        frac = (cy - bar[1]) / float(max(1, bar[3] - bar[1]))
        self.list_scroll = int(round(frac * (n - visible)))
        self.list_scroll = max(0, min(n - visible, self.list_scroll))

    def _draw_list(self, frame, pick=False):
        songbook.library(self, frame, load_font, pick)

    def _draw_settings(self, frame):
        songbook.editor(self, frame, load_font)

    def _begin_scroll(self,cx):
        left,_,right,_=self._h_thumb
        self._h_drag=True
        self._grab_offset=cx-left if left<=cx<=right else (right-left)/2
        self._hscroll_to_x(cx)

    def _hscroll_to_x(self,cx):
        track=self._h_track
        thumb=self._h_thumb
        travel=(track[2]-track[0])-(thumb[2]-thumb[0])
        if travel<=0: return
        fraction=(cx-track[0]-self._grab_offset)/travel
        self.h_scroll=round(self._max_scroll*max(0,min(1,fraction)))

    def _masks(self,d):
        left=self.W*float(self.cfg.get("lane_left",.20))
        step=(self.W*float(self.cfg.get("lane_right",.80))-left)/7
        r=step*float(self.cfg.get("block_scale",.84))/2
        y=self.art.key_y
        for i in (0,1,6):
            x=left+(i+.5)*step
            d.ellipse((x-r,y-r,x+r,y+r),fill=(0,0,0,125))

    def _tick(self):
        if self._dance is not None:
            code = self._dance.poll()
            if code is None:
                return
            self._dance = None
            self._tray_add()
            self._enter_list()
            user32.ShowWindow(self.hwnd,SW_SHOWNOACTIVATE)
            if code:
                self._toast("跟跳未能运行，请检查 dance 文件夹和错误日志")
        if self.collapsed:
            self._tick_icon()
            return
        self._layout()
        self._check_focus()
        if self._countdown is not None and not self._game_active():
            self._countdown = time.perf_counter()+COUNTDOWN_SECONDS
            self._toast("请点一下游戏画面，回到游戏后再开始")
        if self._countdown is not None and time.perf_counter() >= self._countdown:
            self._countdown = None
            idx,gaps=self._pending_start
            self._pending_start=None
            self.status_text=""
            self._start_sheet(idx,gaps=gaps)
        event=bool(getattr(self,"_click_pending",False) or self._panel_keys)
        self._poll()
        if self._dance is not None or self.collapsed or not self.running:
            return
        if self.panel:
            self._surface=None
            t=time.perf_counter()
            animated=self.panel=="result" and t-self.result_at<1.42
            mouse=self._cursor()
            cursor=tuple(k for group in (self._btn_rects,getattr(self,"_pad",{}))
                         for k,rect in group.items() if self._hit(*mouse,rect))
            if self._hit(*mouse,self._mode_rect):cursor+=("mode",)
            key=(self.art,self.panel,self.hover_item,self.list_scroll,getattr(self,"h_scroll",0),
                 self.pending_delete, self.status_text if t<self.status_until else "",cursor,self._auto_play,self.cfg["scroll_speed"])
            if not animated and not event and key==getattr(self,"_panel_key",None):
                return
            self._panel_key=None if animated else key
            frame=Image.new("RGBA",(self.W,self.H)) if self.panel != "settings" else self.static.copy()
            if self.panel == "result":
                encore.modal(self,frame,load_font)
            elif self.panel == "settings":
                self._draw_settings(frame)
            elif self.panel == "pick":
                self._draw_list(frame, pick=True)
            else:
                self._draw_list(frame)
            self._present(frame, self.rect[0], self.rect[1])
            return
        now = time.perf_counter() - self.start
        self._panel_key=None
        art=self.art
        self._ensure_dib(self.W,self.H)
        frame=self._canvas
        fresh=self._surface is None or self._surface_art is not art
        if fresh:
            self._surface=frame
            self._surface_art=art
            self._backdrop=Image.new("RGBA",frame.size)
            d=ImageDraw.Draw(self._backdrop)
            y=round(art.key_y)
            d.line([(round(art.left),y),(round(art.right),y)],fill=(106,138,150,150),width=max(2,int(self.H*.0035)))
            if art.n==4:
                self._masks(d)
            self._clear_until = y - (art.block_w if art.n==4 else max(2,int(self.H*.0035)))
            frame.paste(self._backdrop)
        else:
            for box in self._dirty:
                if box[3] <= self._clear_until:
                    frame.paste(0,box)
                else:
                    frame.paste(self._backdrop.crop(box),box)
        dirty=self._dirty=[]
        def mark(x,y,w,h):
            box=(max(0,x),max(0,y),min(self.W,x+w),min(self.H,y+h))
            if box[0]<box[2] and box[1]<box[3]:
                dirty.append(box)
        def sprite(img,x,y,*,blend=False):
            src,mask,flat=prepare_sprite(img)
            right,bottom=x+img.width,y+img.height
            # 空白处直接复制预乘像素。与判定线、长音或其他图形相交时保留混合。
            if not blend and bottom <= self._clear_until and not any(
                    x<r and right>l and y<b and bottom>t for l,t,r,b in dirty):
                frame.paste(flat,(x,y))
            else:
                frame.paste(src,(x,y),mask)
            mark(x,y,img.width,img.height)
        def label_note(x,y,number,size):
            im,dx,dy=cached_text(load_font(size),number,"mm",1,(78,54,65,140),"#fff9e8")
            # 长音底色刚画好，整段区域要到回调结束后才计入 dirty。
            sprite(im,x+dx,y+dy,blend=True)
        d=ImageDraw.Draw(frame)
        approach = float(self.cfg.get("approach", 1.7)) / self.cfg["scroll_speed"]
        now_real = time.perf_counter()
        for scan, due in list(self._down_scans.items()):
            if now_real >= due:
                scan_up(scan)
                self._down_scans.pop(scan, None)
        first=getattr(self,"_first_note",0)
        while first<len(self.notes):
            n=self.notes[first]
            if n["state"] in ("pending","holding") or now<n["t"]+n["hold"]:
                break
            first+=1
        self._first_note=first
        for i in range(first,len(self.notes)):
            n=self.notes[i]
            if n["t"]-now>approach:
                break
            if n['hold']>.200 and n['state']!='miss' and now<n['t']+n['hold']:
                rect=encore.sustain(frame,art,n,now,approach,label_note)
                if rect: mark(*rect)
            if n['state']=='holding' and now-float(self.cfg.get('judge_offset',0) or 0)/1000>=n['t']+n['hold']:
                self._resolve_hold(n,n['t']+n['hold'])
            if n["state"] != "pending":
                continue
            if self.demo and now >= n["t"] and self._game_active():
                self._inject_note(n)
                n["state"] = "hit"
                self._judge("perfect", n["lane"])
                continue
            dt = n["t"] - now
            p = 1.0 - dt / approach
            # 从最顶部（刚好在屏幕外一个半径）落下来
            r = art.block_w / 2.0
            img = (art.blocks_num[min(6, int(n.get("src", n["lane"])))]
                   if getattr(art, "n", 7) == 4 else art.blocks[n["lane"]])
            x = art.lane_cx(n["lane"])
            if n["hold"]>.200:
                pass  # The capsule already includes its number and both caps.
            elif 0.0 <= p <= 1.0:
                y = -r + (art.key_y + r) * p
                sprite(img,int(x-img.width/2),int(y-img.height/2))
            elif now <= n["t"] + MISS_MS / 1000.0:
                # 已经过判定线、但还在判定窗口里：停在按键上等你按
                sprite(img,int(x-img.width/2),int(art.key_y-img.height/2))
            if now - float(self.cfg.get("judge_offset", 0) or 0) / 1000.0 > n["t"] + MISS_MS / 1000.0:
                n["state"] = "miss"
                self._judge("miss", n["lane"])
        kind = self.judge.get("kind")
        if kind and time.perf_counter() < self.judge["until"]:
            img = art.judges.get(kind)
            if img is not None:
                lane = self.judge.get("lane", -1)
                cx = art.lane_cx(lane) if 0 <= lane < 7 else self.W / 2.0
                age = self.judge["until"] - time.perf_counter()
                step = max(0,min(18,round((age-.40)*120)))
                im2 = art.judge_frames[kind][step]
                top = int(art.key_y - art.block_h * 0.55 - im2.height)
                sprite(im2,int(cx-im2.width/2),max(0,top))
        if self.calib_dts is not None and self._song_end_at is not None and now > self._song_end_at:
            ds = [d for d in self.calib_dts if abs(d) < 0.25]
            if len(ds) >= 6:
                avg = sum(ds) / len(ds)
                off = int(round(max(-150, min(150, avg * 1000.0))))
                self.cfg["judge_offset"] = off
                save_config(self.cfg)
                self._toast("判定校准完成：%d 次，平均偏差 %+dms，已应用" % (len(ds), off))
            else:
                self._toast("校准次数太少（%d 次），没改偏移" % len(ds))
            self.calib_dts = None
            self.notes = []
            self._song_end_at = None
            self._enter_list()
            return
        if self.calib_dts is not None and self._song_end_at is None:
            self._song_end_at = max(n["t"] for n in self.notes) + 1.0 if self.notes else None
        if self._song_end_at is not None and now > self._song_end_at:
            self._song_end_at = None
            encore.finish(self)
            save_config(self.cfg)
            return
        small = art.font_small
        def label(pos,text,font,anchor,stroke=0,color="#684c30",fill="#fff6db"):
            im,dx,dy=cached_text(font,text,anchor,stroke,color,fill)
            sprite(im,pos[0]+dx,pos[1]+dy)
        unit = max(12, int(self.H*.019))
        if self.notes or self._countdown:
            ex = (18,16,18+unit*6,16+unit*2)
            self._play_exit = ex
            mark(18,16,unit*6+1,unit*2+1)
            d.rounded_rectangle(ex, radius=unit,fill="#dbf6ff",outline="#8dc1db")
            label((18+unit*3,16+unit),"返回选曲",small,"mm",fill="#63482f")
        if self.cfg.get("combo",True) and self.combo and self.notes:
            label((self.W//2,unit*2),str(self.combo),art.font_combo,"mm",2)
            label((self.W//2,unit*4),"C O M B O",small,"mm",1)
        if 0<=self.sheet_index<len(self.sheets) and self.notes:
            title=self.sheets[self.sheet_index]["name"]
            if len(title)>16: title=title[:15]+"…"
            label((self.W-18,16+unit),title,small,"rm",2,"#674a36")
        if self._countdown is not None and self._game_active():
            title=self.sheets[self._pending_start[0]]["name"]
            font=load_font(round(self.H*.05))
            if font.getlength(title)>self.W*.85:
                title=title[:max(1,int(len(title)*self.W*.8/font.getlength(title)))]+"…"
            label((self.W//2,round(self.H*.38)),title,font,"mm",3,"#745333","#fff2ca")
        elif self.status_text and time.perf_counter()<self.status_until:
            label((self.W//2,round(self.H*.66)),self.status_text[:34],small,"mm",2,"#674a36")
        self._present(frame,self.rect[0],self.rect[1])

    def run(self):
        deadline=time.perf_counter()
        try:
            fps=max(60,min(240,int(self.cfg.get("fps",240))))
        except (ValueError,TypeError):
            fps=240
        try:
            while self.running:
                while user32.PeekMessageW(ctypes.byref(self._msg),None,0,0,PM_REMOVE):
                    user32.TranslateMessage(ctypes.byref(self._msg))
                    user32.DispatchMessageW(ctypes.byref(self._msg))
                if not self.running: break
                now=time.perf_counter()
                if now<deadline:
                    time.sleep(min(.001,deadline-now))
                    continue
                self._tick()
                if self._dance is not None:
                    time.sleep(.020)
                    continue
                if self.collapsed:
                    rate = 60 if self.flip_t0 is not None else 24
                else:
                    rate = 60 if self.panel or self._countdown is not None else fps
                period=1/rate
                deadline=now+period if now-deadline>period else deadline+period
        finally:
            for scan in list(self._down_scans):
                self._release_scan(scan)
            if self._hook: user32.UnhookWindowsHookEx(self._hook)
            self._tray_remove()
            if self.mem_dc:
                self._canvas.close()
                self._pixels.release()
                gdi32.DeleteDC(self.mem_dc)
                gdi32.DeleteObject(self.hbmp)
            if self.dc_screen: user32.ReleaseDC(0,self.dc_screen)
            if self.hwnd: user32.DestroyWindow(self.hwnd)


_MUTEX = None


def main():
    global _MUTEX
    if os.environ.get("RHYTHM_TEST") == "1":   # 测试模式不受单实例限制
        _MUTEX = None
    else:
        _MUTEX = kernel32.CreateMutexW(None, False, "Local\\StarValleyOverlaySingleton")
    if _MUTEX and ctypes.get_last_error() == 183:        # ERROR_ALREADY_EXISTS
        user32.MessageBoxW(None, "悬浮音游已经在运行。\n\n右键任务栏托盘的小图标，可以打开面板或退出。",
                           "悬浮音游", 0x40)
        return
    Overlay().run()


if __name__ == "__main__":
    try:
        main()
    except Exception:
        import traceback
        try:
            with open(os.path.join(BASE, "错误日志.log"), "a", encoding="utf-8") as f:
                f.write("\n===== %s =====\n" % time.strftime("%Y-%m-%d %H:%M:%S"))
                f.write(traceback.format_exc())
        except Exception:
            pass
