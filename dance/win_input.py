"""来自原工程的窗口定位和按键结构定义。"""
import os
import ctypes
from ctypes import wintypes

USER32 = ctypes.windll.user32
try:
    ctypes.windll.shcore.SetProcessDpiAwareness(2)   # 高分屏坐标对齐
except Exception:
    pass

class RECT(ctypes.Structure):
    _fields_ = [("left", wintypes.LONG), ("top", wintypes.LONG),
                ("right", wintypes.LONG), ("bottom", wintypes.LONG)]


class POINT(ctypes.Structure):
    _fields_ = [("x", wintypes.LONG), ("y", wintypes.LONG)]


def _exe_name(hwnd):
    """取窗口所属进程的可执行文件名(用来排除浏览器/聊天窗这类同名窗口)"""
    try:
        pid = wintypes.DWORD()
        USER32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
        h = ctypes.windll.kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, pid.value)
        if not h:
            return ""
        try:
            buf = ctypes.create_unicode_buffer(512)
            size = wintypes.DWORD(512)
            if ctypes.windll.kernel32.QueryFullProcessImageNameW(h, 0, buf, ctypes.byref(size)):
                return os.path.basename(buf.value)
        finally:
            ctypes.windll.kernel32.CloseHandle(h)
    except Exception:
        pass
    return ""


def client_rect(hwnd):
    rc = RECT()
    USER32.GetClientRect(hwnd, ctypes.byref(rc))
    pt = POINT(0, 0)
    USER32.ClientToScreen(hwnd, ctypes.byref(pt))
    return (pt.x, pt.y, rc.right, rc.bottom)

SCAN = {"A": 0x1E, "W": 0x11, "D": 0x20}   # 扫描码: 老游戏/Unity 更认这个
KEYEVENTF_KEYUP = 0x0002
KEYEVENTF_SCANCODE = 0x0008


class KEYBDINPUT(ctypes.Structure):
    _fields_ = [("wVk", wintypes.WORD), ("wScan", wintypes.WORD),
                ("dwFlags", wintypes.DWORD), ("time", wintypes.DWORD),
                ("dwExtraInfo", ctypes.POINTER(wintypes.ULONG))]


class MOUSEINPUT(ctypes.Structure):
    _fields_ = [("dx", wintypes.LONG), ("dy", wintypes.LONG),
                ("mouseData", wintypes.DWORD), ("dwFlags", wintypes.DWORD),
                ("time", wintypes.DWORD), ("dwExtraInfo", ctypes.c_void_p)]


class INPUTUNION(ctypes.Union):
    # 必须同时包含 MOUSEINPUT, 否则 x64 下 sizeof(INPUT)=32, SendInput 会直接拒绝
    _fields_ = [("ki", KEYBDINPUT), ("mi", MOUSEINPUT)]


class INPUT(ctypes.Structure):
    _fields_ = [("type", wintypes.DWORD), ("u", INPUTUNION)]


assert ctypes.sizeof(INPUT) == 40, f"INPUT 结构体大小错了: {ctypes.sizeof(INPUT)}"
def foreground_hwnd():
    return USER32.GetForegroundWindow()

def needs_admin(hwnd):
    """只检查前台游戏的提升状态，不请求提升权限。"""
    if ctypes.windll.shell32.IsUserAnAdmin():
        return False
    pid = wintypes.DWORD()
    USER32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    kernel = ctypes.WinDLL("kernel32")
    api = ctypes.WinDLL("advapi32")
    kernel.OpenProcess.restype = wintypes.HANDLE
    process = kernel.OpenProcess(0x1000, False, pid.value)
    if not process:
        return False
    token = wintypes.HANDLE()
    try:
        if not api.OpenProcessToken(wintypes.HANDLE(process), 8, ctypes.byref(token)):
            return False
        flag, size = wintypes.DWORD(), wintypes.DWORD()
        ok = api.GetTokenInformation(token, 20, ctypes.byref(flag), 4, ctypes.byref(size))
        return bool(ok and flag.value)
    finally:
        if token.value:
            kernel.CloseHandle(token)
        kernel.CloseHandle(wintypes.HANDLE(process))
