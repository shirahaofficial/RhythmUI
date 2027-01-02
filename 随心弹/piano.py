# -*- coding: utf-8 -*-
"""
星布谷地 弹琴助手（半自动）
- 你给一串数字（1~7），程序按顺序帮你按键：A S D F J K L
- 节奏你自己控制：按一下 发音键 = 打一个音
- 可以存很多首曲子，切歌键换下一首
- 快捷键可以在「快捷键.txt」里改，或点界面上的「改键」
"""
import ctypes
import math
import queue
import os
import sys
import threading
import time
import tkinter as tk
from tkinter import font as tkfont
from tkinter import messagebox, ttk
from pathlib import Path

if str(Path(__file__).resolve().parents[1]) not in sys.path:
    sys.path.append(str(Path(__file__).resolve().parents[1]))
import rhythm_theme
from bugu import write_atomic

try:
    ctypes.windll.shcore.SetProcessDpiAwareness(2)
except Exception:
    pass

# 打成 exe 后 __file__ 在临时解包目录里, 曲库要和 exe 放在一起, 所以认 sys.executable
if getattr(sys, "frozen", False):
    BASE = os.path.dirname(os.path.abspath(sys.executable))
else:
    BASE = os.path.dirname(os.path.abspath(__file__))
SONGS_FILE = os.path.join(BASE, "songs.txt")
TITLE_FILE = os.path.join(BASE, "game_title.txt")   # 可选：游戏窗口标题（一行一个）
HOTKEYS_FILE = os.path.join(BASE, "快捷键.txt")      # 可选：自定义快捷键（不存在就用 F8/F9/F10/F7/F6）
LOG_FILE = os.path.join(BASE, "错误日志.log")

# ---------------- 快捷键 ----------------
# 动作顺序也是界面显示顺序；默认键可以随便改，改完不影响已有用户
HOTKEY_DEFAULTS = [
    ("hold", "F8"),      # 按住发音（按住=长音，松开=收音）
    ("back", "F9"),      # 退一格
    ("restart", "F10"),  # 从头再来
    ("next", "F7"),      # 切歌
    ("reload", "F6"),    # 重读曲库
]
HOTKEY_LABELS = {
    "hold": "按住发音",
    "back": "退一格",
    "restart": "从头再来",
    "next": "切歌",
    "reload": "重读曲库",
}

# 支持自定义的按键：规范名 -> 虚拟键码
KEY_VK = {}
for _i in range(12):
    KEY_VK["F%d" % (_i + 1)] = 0x70 + _i
for _c in "ABCDEFGHIJKLMNOPQRSTUVWXYZ":
    KEY_VK[_c] = ord(_c)
for _d in "0123456789":
    KEY_VK[_d] = ord(_d)
for _i in range(10):
    KEY_VK["NUMPAD%d" % _i] = 0x60 + _i
KEY_VK.update({
    "SPACE": 0x20, "ENTER": 0x0D, "TAB": 0x09, "ESC": 0x1B,
    "BACKSPACE": 0x08, "INSERT": 0x2D, "DELETE": 0x2E, "HOME": 0x24,
    "END": 0x23, "PAGEUP": 0x21, "PAGEDOWN": 0x22,
    "UP": 0x26, "DOWN": 0x28, "LEFT": 0x25, "RIGHT": 0x27,
})

# 中文/口语写法的别名
KEY_ALIASES = {
    "空格": "SPACE", "空格键": "SPACE",
    "回车": "ENTER", "回车键": "ENTER", "ENTER": "ENTER",
    "退格": "BACKSPACE", "BACKSPACE": "BACKSPACE",
    "ESC": "ESC", "ESCAPE": "ESC", "退出": "ESC",
    "DEL": "DELETE", "INS": "INSERT", "DELETE": "DELETE", "INSERT": "INSERT",
    "PGUP": "PAGEUP", "PAGEDOWN": "PAGEDOWN", "PGDN": "PAGEDOWN",
    "上": "UP", "下": "DOWN", "左": "LEFT", "右": "RIGHT",
    "上箭头": "UP", "下箭头": "DOWN", "左箭头": "LEFT", "右箭头": "RIGHT",
}
for _i in range(10):
    KEY_ALIASES["小键盘%d" % _i] = "NUMPAD%d" % _i
    KEY_ALIASES["NUM%d" % _i] = "NUMPAD%d" % _i

# 程序自己会往外发的七个音键，不能拿来当快捷键（会自己触发自己）
NOTE_KEYS = {"A", "S", "D", "F", "J", "K", "L"}

# 中文动作名 -> 内部 id（读文件时用）
LABEL2ACTION = {v: k for k, v in HOTKEY_LABELS.items()}


def normalize_key(name: str):
    """把用户写的键名规范成 KEY_VK 里的名字；认不出来返回 None"""
    if not name:
        return None
    t = name.strip().upper()
    if t in KEY_ALIASES:
        t = KEY_ALIASES[t]
    if t in KEY_ALIASES:
        t = KEY_ALIASES[t]
    if t in KEY_VK:
        return t
    # 也允许直接写 0x77 这种虚拟键码
    try:
        if t.startswith("0X"):
            vk = int(t, 16)
            for k, v in KEY_VK.items():
                if v == vk:
                    return k
    except ValueError:
        pass
    return None


def keysym_to_key(keysym: str):
    """Tk 的 keysym -> 规范键名（改键弹窗里用来捕获你按下的键）"""
    if not keysym:
        return None
    if keysym in KEY_VK:
        return keysym
    if len(keysym) == 1 and keysym.isalpha():
        return keysym.upper()
    if len(keysym) == 1 and keysym.isdigit():
        return keysym
    table = {
        "space": "SPACE", "Return": "ENTER", "KP_Enter": "ENTER", "Tab": "TAB",
        "Escape": "ESC", "BackSpace": "BACKSPACE", "Insert": "INSERT",
        "Delete": "DELETE", "Home": "HOME", "End": "END",
        "Prior": "PAGEUP", "Next": "PAGEDOWN",
        "Up": "UP", "Down": "DOWN", "Left": "LEFT", "Right": "RIGHT",
    }
    if keysym in table:
        return table[keysym]
    if keysym.startswith("KP_") and keysym[3:].isdigit():
        return "NUMPAD" + keysym[3:]
    return None


def make_hotkey_file():
    """生成一份带说明的 快捷键.txt（已经存在就不动）"""
    if os.path.isfile(HOTKEYS_FILE):
        return
    try:
        save_hotkeys(dict(HOTKEY_DEFAULTS))
    except Exception:
        pass


def save_hotkeys(bindings: dict):
    """把当前键位写回 快捷键.txt"""
    lines = [
        "# 快捷键.txt —— 想改键就改这里（界面上的「改键」按钮也是改这个文件）",
        "# 格式：动作 = 按键 ，一行一个；改完存盘，按一下「重读」键就生效（或重开程序）",
        "# 动作：按住发音 / 退一格 / 从头再来 / 切歌 / 重读曲库",
        "# 按键：F1~F12、A~Z、0~9、小键盘0~9、空格、回车、Tab、Esc、方向键等",
        "# 注意：A S D F J K L 是游戏里那七个音，不能拿来当快捷键",
        "",
    ]
    for action, _default in HOTKEY_DEFAULTS:
        lines.append("%s = %s" % (HOTKEY_LABELS[action], bindings.get(action, _default)))
    with open(HOTKEYS_FILE, "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")


def load_hotkeys():
    """读 快捷键.txt；没有文件、写错、重复都自动兜底，返回 (bindings, 提示列表)"""
    defaults = dict(HOTKEY_DEFAULTS)
    merged = dict(defaults)
    explicit = set()          # 文件里明确写了的动作
    notes = []
    if os.path.isfile(HOTKEYS_FILE):
        try:
            with open(HOTKEYS_FILE, "r", encoding="utf-8-sig", errors="ignore") as f:
                for line in f:
                    line = line.strip()
                    if not line or line.startswith("#") or ("=" not in line and "＝" not in line):
                        continue
                    sep = "＝" if "＝" in line else "="
                    left, right = line.split(sep, 1)
                    action = LABEL2ACTION.get(left.strip())
                    key = normalize_key(right.strip())
                    if action is None:
                        continue          # 不认识的动作名，忽略
                    if key is None:
                        notes.append("「%s」的键「%s」认不出来，用回默认" % (left.strip(), right.strip()))
                        continue
                    if key in NOTE_KEYS:
                        notes.append("「%s」想用 %s，那是游戏音键，已忽略" % (left.strip(), key))
                        continue
                    merged[action] = key
                    explicit.add(action)
        except Exception as e:
            notes.append("快捷键.txt 读不了（%s），用默认键位" % e)

    # 不允许两个动作抢同一个键：先出现的优先，后面那个用回默认
    result = {}
    seen = {}
    for action, default in HOTKEY_DEFAULTS:
        key = merged.get(action, default)
        if key in seen:
            owner = HOTKEY_LABELS[seen[key]]
            if action in explicit:
                notes.append("「%s」和「%s」都设成了 %s，%s 先占"
                             % (owner, HOTKEY_LABELS[action], key, owner))
            else:
                notes.append("「%s」的默认键 %s 被「%s」占了" % (HOTKEY_LABELS[action], key, owner))
            key = default
            if key in seen:
                free = _first_free_key(seen)
                notes.append("「%s」先改用 %s" % (HOTKEY_LABELS[action], free))
                key = free
        seen[key] = action
        result[action] = key
    return result, notes


def _first_free_key(taken):
    for k in KEY_VK:
        if k.startswith("F") and k[1:].isdigit() and k not in taken:
            return k
    return "F8"

# 数字 -> 游戏按键
NUM2KEY = {
    "1": ("A", 0x1E),
    "2": ("S", 0x1F),
    "3": ("D", 0x20),
    "4": ("F", 0x21),
    "5": ("J", 0x24),
    "6": ("K", 0x25),
    "7": ("L", 0x26),
}

# ---------------- 键盘注入（已验证可用的写法） ----------------
user32 = ctypes.WinDLL("user32", use_last_error=True)
ULONG_PTR = ctypes.c_void_p
KEYEVENTF_KEYUP = 0x0002
KEYEVENTF_SCANCODE = 0x0008


class MOUSEINPUT(ctypes.Structure):
    _fields_ = [("dx", ctypes.c_long), ("dy", ctypes.c_long),
                ("mouseData", ctypes.c_ulong), ("dwFlags", ctypes.c_ulong),
                ("time", ctypes.c_ulong), ("dwExtraInfo", ULONG_PTR)]


class KEYBDINPUT(ctypes.Structure):
    _fields_ = [("wVk", ctypes.c_ushort), ("wScan", ctypes.c_ushort),
                ("dwFlags", ctypes.c_ulong), ("time", ctypes.c_ulong),
                ("dwExtraInfo", ULONG_PTR)]


class HARDWAREINPUT(ctypes.Structure):
    _fields_ = [("uMsg", ctypes.c_ulong), ("wParamL", ctypes.c_ushort),
                ("wParamH", ctypes.c_ushort)]


class _INPUTunion(ctypes.Union):
    _fields_ = [("mi", MOUSEINPUT), ("ki", KEYBDINPUT), ("hi", HARDWAREINPUT)]


class INPUT(ctypes.Structure):
    _fields_ = [("type", ctypes.c_ulong), ("u", _INPUTunion)]


_EXPECT_SIZE = 40 if ctypes.sizeof(ctypes.c_void_p) == 8 else 28   # 64 位 / 32 位 Windows
if ctypes.sizeof(INPUT) != _EXPECT_SIZE:
    raise RuntimeError(f"INPUT 结构体大小错误: {ctypes.sizeof(INPUT)}（应为 {_EXPECT_SIZE}）")


def key_down(scan: int) -> bool:
    """只发“按下”（音符开始）"""
    d = INPUT(type=1, u=_INPUTunion(ki=KEYBDINPUT(0, scan, KEYEVENTF_SCANCODE, 0, None)))
    return user32.SendInput(1, ctypes.byref(d), ctypes.sizeof(INPUT)) == 1


def key_up(scan: int) -> bool:
    """只发“抬起”（音符结束）"""
    u = INPUT(type=1, u=_INPUTunion(ki=KEYBDINPUT(0, scan, KEYEVENTF_SCANCODE | KEYEVENTF_KEYUP, 0, None)))
    return user32.SendInput(1, ctypes.byref(u), ctypes.sizeof(INPUT)) == 1


def press_scancode(scan: int, hold_ms: int = 40) -> bool:
    """点一下：按下 -> 保持 -> 抬起"""
    ok1 = key_down(scan)
    time.sleep(hold_ms / 1000.0)
    ok2 = key_up(scan)
    return ok1 and ok2


def foreground_title() -> str:
    if foreground_pid()==os.getpid(): return ""
    hwnd = user32.GetForegroundWindow()
    buf = ctypes.create_unicode_buffer(512)
    user32.GetWindowTextW(hwnd, buf, 512)
    return buf.value


def foreground_pid():
    """前台窗口属于哪个进程（判断焦点是不是在本程序自己身上）"""
    try:
        hwnd = user32.GetForegroundWindow()
        if not hwnd:
            return -1
        pid = ctypes.c_ulong(0)
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        return int(pid.value)
    except Exception:
        return -1


# ---------------- 高 DPI 适配 ----------------
# 窗口里所有固定像素值都过一遍 dp()，随屏幕缩放走；字体是"点"，Tk 会自己跟着 DPI 放大
SCALE = 1.0                                # 1.0 = 96 DPI(100%)，125% -> 1.25
DEFAULT_GAME_TITLES = ["星布谷地"]          # 游戏窗口标题（可在 game_title.txt 里改）
GAME_TITLES = list(DEFAULT_GAME_TITLES)


def dp(v):
    """设计稿像素 -> 当前屏幕像素"""
    return int(round(v * SCALE))


def apply_ui_scale(root, design_w=640, design_h=540):
    """按屏幕 DPI 算缩放；屏幕太小/太挤时自动收一点，保证窗口放得下

    PIANO_UI_SCALE 环境变量可以强制指定（调试用，也可以手动放大界面）
    """
    global SCALE
    try:
        sw = root.winfo_screenwidth()
        sh = root.winfo_screenheight()
    except Exception:
        sw, sh = 1920, 1080
    s = None
    env = os.environ.get("PIANO_UI_SCALE", "").strip()
    if env:
        try:
            v = float(env)
            if 0.5 <= v <= 4.0:
                s = v
        except ValueError:
            s = None
    if s is None:
        try:
            s = root.winfo_fpixels("1i") / 96.0
        except Exception:
            s = 1.0
    # 别让窗口超出屏幕（左右各留 30，上下留 120 给任务栏）
    s = min(s, max(1.0, (sw - 60.0) / design_w), max(1.0, (sh - 120.0) / design_h))
    SCALE = max(1.0, round(s, 3))
    try:
        root.tk.call("tk", "scaling", SCALE * 96.0 / 72.0)   # 字体跟着同一个比例走
    except Exception:
        pass
    return SCALE


def load_game_titles():
    """游戏窗口标题：默认按「星布谷地」匹配；附近有 game_title.txt 就按里面的来（一行一个）"""
    titles = []
    try:
        if os.path.isfile(TITLE_FILE):
            with open(TITLE_FILE, "r", encoding="utf-8-sig", errors="ignore") as f:
                for line in f:
                    line = line.strip()
                    if line and not line.startswith("#"):
                        titles.append(line)
    except Exception:
        titles = []
    return titles or list(DEFAULT_GAME_TITLES)


def is_game_window(title: str) -> bool:
    """只认标题完全相等，或「游戏名 + 空格/横线/版本号」这种，避免误判聊天窗口"""
    t = (title or "").strip()
    if not t:
        return False
    for g in GAME_TITLES:
        if t == g:
            return True
        if t.startswith(g) and t[len(g):][:1] in (" ", "\t", "-", "·", "|", "—", "(", "（", "_"):
            return True
    return False


def log_error(text: str):
    """出错时写一份日志到程序旁边（exe 没有控制台，用户能发给我们看）"""
    try:
        with open(LOG_FILE, "a", encoding="utf-8") as f:
            f.write(f"\n===== {time.strftime('%Y-%m-%d %H:%M:%S')} =====\n{text}\n")
    except Exception:
        pass


# ---------------- 曲库 ----------------
def _split_line(line: str):
    """拆成 (名字, 音符串)。等号支持 = ＝ : ： 以及制表符"""
    for sep in ("＝", "=", "：", ":", "\t"):
        if sep in line:
            name, seq = line.split(sep, 1)
            return name.strip().strip('"“”'), seq
    return "", line


def _notes_from_text(seq: str):
    """先从纯数字解析；如果没有数字但有音名(C D E)，就自动转调"""
    notes = [] if any(c.upper() in "ABCDEFG" for c in seq) else parse_notes(seq)
    if notes:
        return notes
    if any(ch.upper() in "ABCDEFG" for ch in seq):
        try:
            import convert as mod        # 和 piano.py 放一起；打包成 exe 时会被一起收进去
            pcs = mod.parse_sequence(seq)
            nums, _ = mod.convert(pcs)
            return [n for n in nums if n in NUM2KEY or n == "0"]
        except Exception:
            return []
    return []


def load_songs(sources=None):
    """按文件和行号定位，重名曲目也可单独编辑或删除。"""
    songs = []
    if sources is not None:
        sources.clear()
    for path in (Path(SONGS_FILE).with_name("导入曲库.txt"), Path(SONGS_FILE)):
        if not path.is_file():
            continue
        try:
            raw = path.read_bytes()
            lines = raw.decode("utf-8-sig").splitlines(keepends=True)
        except (OSError,UnicodeError) as exc:
            log_error(f"无法读取 {path.name}，保留原文件：{exc}")
            continue
        for i, line in enumerate(lines):
            line = line.strip().lstrip("\ufeff")
            if not line or line.startswith("#"):
                continue
            name, seq = _split_line(line)
            notes = _notes_from_text(seq)
            if notes:
                songs.append((name or f"曲子{len(songs) + 1}", notes))
                if sources is not None:
                    sources.append((path, i, raw))
    return songs


def change_song(source, replacement=None):
    path, i, original = source
    if path.read_bytes() != original:
        raise ValueError("曲库文件已变化，请先点重读")
    encoding = "utf-8-sig" if original.startswith(b"\xef\xbb\xbf") else "utf8"
    lines = original.decode(encoding).splitlines(keepends=True)
    if replacement is None:
        del lines[i]
    else:
        name, notes = replacement
        end = lines[i][len(lines[i].rstrip("\r\n")):]
        lines[i] = name + " = " + " ".join(notes) + end
    write_atomic(path, "".join(lines).encode(encoding))


def parse_notes(text: str):
    """把 '1 2 3' / '123' / '1,2,3' 都拆成 ['1','2','3']"""
    out = []
    for ch in text:
        if ch.isdigit():
            out.append(ch)
    return [c for c in out if c in NUM2KEY or c == "0"]


# ---------------- 外观 ----------------
BG        = "#fff9e8"   # 窗口底色
CARD      = "#fffdf7"   # 卡片底色
HAIR      = "#e8d9b9"   # 1px 描边
TEXT      = "#543e2f"   # 主文字
TEXT2     = "#715640"   # 次级文字
TEXT3     = "#82674b"   # 弱化文字
ACCENT    = "#236e63"   # 强调色（唯一）
ACCENT_DK = "#cceddf"   # 强调色底
GREEN     = "#227462"
KEY_BG    = "#f2e6ce"
KEY_BR    = "#cfb696"
KEY_FLASH = "#ffd77b"
BTN_BG    = "#f0e4ca"
BTN_HOV   = "#f7d890"
TILE_BG   = "#f6eccf"
TILE_PA   = "#ebdfc9"

F_UI   = ("微软雅黑", 9)
F_UI_B = ("微软雅黑", 10, "bold")
F_TTL  = ("微软雅黑", 12, "bold")
F_MONO = ("Consolas", 10)
F_BIG  = ("Consolas", 44, "bold")


def round_rect_points(x1, y1, x2, y2, r, steps=5):
    """生成圆角矩形的顶点（配合 smooth=True 画圆角）"""
    r = max(0.0, min(r, (x2 - x1) / 2.0, (y2 - y1) / 2.0))
    pts = []
    corners = [
        (x2 - r, y2 - r, 0, 90),
        (x1 + r, y2 - r, 90, 180),
        (x1 + r, y1 + r, 180, 270),
        (x2 - r, y1 + r, 270, 360),
    ]
    for cx, cy, a0, a1 in corners:
        for i in range(steps + 1):
            a = math.radians(a0 + (a1 - a0) * i / steps)
            pts.append(cx + r * math.cos(a))
            pts.append(cy + r * math.sin(a))
    return pts


def flat_button(parent, text, command, bg=BTN_BG, fg=TEXT2, hover=BTN_HOV,
                font=F_UI, padx=10, pady=4):
    style="Catalog.Primary.TButton" if bg==ACCENT else "Catalog.Action.TButton"
    return ttk.Button(parent,text=text,command=command,style=style,
                      padding=(dp(padx),dp(pady)),cursor="hand2")


def hairline_frame(parent, bg=CARD):
    """带 1px 描边的卡片容器"""
    return tk.Frame(parent, bg=bg, highlightthickness=1,
                    highlightbackground=HAIR, highlightcolor=HAIR)


class SongDropdown(tk.Frame):
    """曲目下拉框（自己画的）

    原生 tk.Menu 曲子一多就一路拉长到屏幕外，而且没有滚动条，所以这里不用它：
    - 最多同时露出 MAX_ROWS 条（15 条），多出来的靠滚轮 / 右侧拖条 / 上下键翻
    - 当前曲目左边有一道强调色竖线，鼠标划过会提亮
    """

    MAX_ROWS = 15        # 最多露出几条
    ROW_H = 26           # 每行高度（设计稿像素）
    PAD_X = 12           # 文字左缩进

    def __init__(self, master, on_pick):
        super().__init__(master, bg=BTN_BG, highlightthickness=1,
                         highlightbackground=HAIR, highlightcolor=HAIR)
        self.on_pick = on_pick
        self.names = []
        self.current = 0
        self.sel = 0
        self.top = 0                       # 第一行可见的下标
        self.hover = -1
        self.popup = None
        self.canvas = None
        self._bar_drag = False
        self._opened_at = 0.0
        self._font = tkfont.Font(family=F_UI[0], size=F_UI[1])

        self.config(width=dp(192), height=dp(30))
        self.pack_propagate(False)
        self.label = tk.Label(self, text="", font=F_UI_B, bg=BTN_BG, fg=TEXT,
                              anchor="w", padx=10, cursor="hand2")
        self.label.pack(fill="both", expand=True)
        for w in (self, self.label):
            w.bind("<Button-1>", self._click)
            w.bind("<Enter>", lambda e: self._hover(True))
            w.bind("<Leave>", lambda e: self._hover(False))

    # ---------------- 数据 ----------------
    def set_songs(self, names, current=0):
        """换一整份曲库；正在展开的话先收起来"""
        self.names = list(names)
        self.current = current if 0 <= current < len(self.names) else 0
        self.sel = self.current
        self.top = 0
        if self.popup is not None:
            self.close()
        self.label.config(text=self._label_text())

    def set_current(self, idx):
        """当前曲目变了（切歌按钮 / 选歌）"""
        if not self.names:
            return
        self.current = max(0, min(idx, len(self.names) - 1))
        self.sel = self.current
        self.label.config(text=self._label_text())

    def _label_text(self):
        if not self.names:
            return "（没有曲子）  ▾"
        return self.names[self.current] + "  ▾"

    def _hover(self, on):
        self.label.config(bg=BTN_HOV if on else BTN_BG)

    # ---------------- 展开 / 收起 ----------------
    def _click(self, e=None):
        if self.popup is not None:
            self.close()
        else:
            self.open()

    def open(self):
        if self.popup is not None or not self.names:
            return
        self.sel = self.current
        self.hover = -1
        self.top = 0
        n = len(self.names)
        rows = min(self.MAX_ROWS, n)
        rh = dp(self.ROW_H)
        w = max(self.winfo_width(), dp(150))
        h = rh * rows

        top = tk.Toplevel(self)
        top.withdraw()
        top.overrideredirect(True)
        top.transient(self.winfo_toplevel())
        cv = tk.Canvas(top, bg="#fffaf1", highlightthickness=0, bd=0,
                       takefocus=1, width=w, height=h)
        cv.pack()
        # 贴在按钮下面；下面放不下就翻到上面去
        sw, sh = self.winfo_screenwidth(), self.winfo_screenheight()
        x = self.winfo_rootx()
        y = self.winfo_rooty() + self.winfo_height() + dp(2)
        if y + h > sh - dp(10):
            y = self.winfo_rooty() - h - dp(2)
        x = max(dp(4), min(x, sw - w - dp(4)))
        y = max(dp(4), min(y, sh - h - dp(4)))
        top.geometry("%dx%d+%d+%d" % (w, h, x, y))

        self.popup, self.canvas = top, cv
        self._opened_at = time.time()
        top.deiconify()
        top.lift()
        try:
            top.attributes("-topmost", bool(self.winfo_toplevel().attributes("-topmost")))
        except Exception:
            pass

        cv.bind("<Button-1>", self._on_press)
        cv.bind("<Configure>", lambda e: self._draw())
        cv.bind("<Motion>", self._on_motion)
        cv.bind("<ButtonRelease-1>", self._on_release)
        cv.bind("<MouseWheel>", self._wheel)
        cv.bind("<Up>", lambda e: self._step(-1))
        cv.bind("<Down>", lambda e: self._step(1))
        cv.bind("<Return>", self._pick_sel)
        cv.bind("<Escape>", lambda e: self.close())
        cv.bind("<Prior>", lambda e: self._page(-1))
        cv.bind("<Next>", lambda e: self._page(1))
        top.bind("<Button-1>", self._on_popup_click, add="+")
        top.bind("<FocusOut>", self._focus_out)
        top.bind("<Escape>", lambda e: self.close())

        # 打开时把当前曲子露出来（尽量显示在靠下一行，后面还有歌也看得见）
        self.top = max(0, min(self.sel - rows + 1, max(0, n - rows)))
        self._draw()
        try:
            top.grab_set()          # 展开时吃掉别处的点击，方便"点外面就关"
        except Exception:
            pass
        cv.focus_set()

    def close(self, e=None):
        top = self.popup
        self.popup = None
        self.canvas = None
        self._bar_drag = False
        self.hover = -1
        if top is None:
            return
        try:
            top.grab_release()
        except Exception:
            pass
        try:
            top.destroy()
        except Exception:
            pass

    def close_if_open(self):
        """主窗口里随便点一下也收起来（grab 没吃到的兜底）"""
        if self.popup is not None and time.time() - self._opened_at > 0.15:
            self.close()

    # ---------------- 画 ----------------
    def _draw(self):
        cv = self.canvas
        if cv is None:
            return
        cv.delete("all")
        w, h = cv.winfo_width(), cv.winfo_height()
        if w <= 1 or h <= 1:
            return
        n = len(self.names)
        rh = dp(self.ROW_H)
        vis = self._page_rows()
        bar_w = dp(12) if n > vis else 0
        text_w = w - bar_w - dp(self.PAD_X) - dp(8)

        cv.create_rectangle(0, 0, w - 1, h - 1, outline=HAIR)
        for i in range(self.top, min(n, self.top + vis)):
            y = (i - self.top) * rh
            if i == self.sel:
                fill, fg = ACCENT_DK, ACCENT
            elif i == self.hover:
                fill, fg = BTN_HOV, TEXT
            else:
                fill, fg = "#fffaf1", TEXT
            if fill != "#fffaf1":
                cv.create_rectangle(0, y, w - bar_w, y + rh, fill=fill, outline="")
            if i == self.current:
                cv.create_rectangle(dp(1), y + dp(5), dp(4), y + rh - dp(5),
                                    fill=ACCENT, outline="")
            cv.create_text(dp(self.PAD_X), y + rh / 2.0,
                           text=self._fit(self.names[i], text_w),
                           anchor="w", font=F_UI, fill=fg)

        if n > vis:      # 右侧那条拖条
            x0, x1 = w - dp(10), w - dp(3)
            ty0, ty1 = dp(4), h - dp(4)
            th = self._thumb_len()
            ty = ty0 + int((ty1 - ty0 - th) * (self.top / max(1, n - vis)))
            cv.create_rectangle(x0, ty0, x1, ty1, fill="#14171d", outline="")
            cv.create_polygon(round_rect_points(x0, ty, x1, ty + th, dp(2)),
                              fill="#586377", outline="", smooth=True)

    def _fit(self, text, max_w):
        """太长就截断加省略号，别把弹出框撑破"""
        try:
            if self._font.measure(text) <= max_w:
                return text
            t = text
            while t and self._font.measure(t + "…") > max_w:
                t = t[:-1]
            return (t + "…") if t else text[:1]
        except Exception:
            return text

    # ---------------- 滚动 ----------------
    def _page_rows(self):
        if self.canvas is None:
            return min(self.MAX_ROWS, len(self.names))
        h = self.canvas.winfo_height()
        if h <= 1:
            return min(self.MAX_ROWS, max(1, len(self.names)))
        return max(1, h // dp(self.ROW_H))

    def _max_top(self):
        return max(0, len(self.names) - self._page_rows())

    def _thumb_len(self):
        cv = self.canvas
        n = len(self.names)
        if cv is None or n <= 0:
            return dp(20)
        track = max(1, cv.winfo_height() - dp(8))
        return max(dp(22), int(track * self._page_rows() / n))

    def _set_top(self, v):
        v = max(0, min(int(v), self._max_top()))
        if v != self.top:
            self.top = v
            self._draw()

    def _ensure_visible(self, i):
        vis = self._page_rows()
        if i < self.top:
            self.top = i
        elif i >= self.top + vis:
            self.top = i - vis + 1
        self.top = max(0, min(self.top, self._max_top()))

    # ---------------- 鼠标 / 键盘 ----------------
    def _on_press(self, e):
        cv = self.canvas
        if cv is None:
            return
        w = cv.winfo_width()
        n = len(self.names)
        vis = self._page_rows()
        if n > vis and e.x >= w - dp(12):       # 点在拖条上：开始拖
            self._bar_drag = True
            self._bar_to(e.y)
            return
        i = self.top + int(e.y // max(1, dp(self.ROW_H)))
        if 0 <= i < n:
            self._choose(i)

    def _on_motion(self, e):
        cv = self.canvas
        if cv is None:
            return
        if self._bar_drag:
            self._bar_to(e.y)
            return
        i = self.top + int(e.y // max(1, dp(self.ROW_H)))
        if i < 0 or i >= len(self.names):
            i = -1
        if i != self.hover:
            self.hover = i
            self._draw()

    def _on_release(self, e):
        self._bar_drag = False

    def _bar_to(self, y):
        cv = self.canvas
        n = len(self.names)
        vis = self._page_rows()
        span = n - vis
        if cv is None or span <= 0:
            return
        track = max(1, cv.winfo_height() - dp(8))
        th = self._thumb_len()
        usable = max(1, track - th)
        ratio = (y - dp(4) - th / 2.0) / usable
        self._set_top(round(max(0.0, min(1.0, ratio)) * span))

    def _wheel(self, e):
        """滚轮：一格滚 3 行（Windows 常见手感），触控板的小步长也能滚"""
        try:
            d = int(e.delta)
        except Exception:
            d = 0
        if not d:
            return "break"
        step = max(1, abs(d) // 120) * (1 if d < 0 else -1)
        self._set_top(self.top + step * 3)
        return "break"

    def _step(self, d):
        if not self.names:
            return "break"
        self.sel = max(0, min(len(self.names) - 1, self.sel + d))
        self._ensure_visible(self.sel)
        self._draw()
        return "break"

    def _page(self, d):
        self._set_top(self.top + d * self._page_rows())
        return "break"

    def _pick_sel(self, e=None):
        self._choose(self.sel)
        return "break"

    def _choose(self, i):
        if not (0 <= i < len(self.names)):
            return
        self.set_current(i)
        name = self.names[i]
        self.close()
        if self.on_pick:
            self.on_pick(i)

    def _on_popup_click(self, e):
        """grab 状态下点到弹窗外面（坐标跑到框外）就收起来"""
        top = self.popup
        if top is None:
            return
        try:
            if not (0 <= e.x < top.winfo_width() and 0 <= e.y < top.winfo_height()):
                self.close()
        except Exception:
            pass

    def _focus_out(self, e):
        if self.popup is None or time.time() - self._opened_at < 0.2:
            return
        try:
            if self.popup.focus_get() is None:
                self.close()
        except Exception:
            self.close()


class KeyBadge(tk.Canvas):
    """显示当前要按的游戏按键字母"""

    def __init__(self, master):
        super().__init__(master, width=dp(46), height=dp(46), bg=CARD,
                         highlightthickness=0, bd=0)
        self.key = ""
        self.bind("<Configure>", lambda e: self._draw())

    def set_key(self, key):
        self.key = key or ""
        self._draw()

    def _draw(self):
        self.delete("all")
        w, h = self.winfo_width(), self.winfo_height()
        if w <= 1:
            return
        if self.key:
            self.create_polygon(round_rect_points(dp(1), dp(1), w - dp(1), h - dp(1), dp(11)),
                                fill=ACCENT, outline="", smooth=True)
            self.create_text(w / 2, h / 2 + dp(1), text=self.key,
                             font=("Consolas", 22, "bold"), fill="#fff9e8")
        else:
            self.create_polygon(round_rect_points(dp(1), dp(1), w - dp(1), h - dp(1), dp(11)),
                                fill="#f2e6ce", outline=KEY_BR, smooth=True)
            self.create_text(w / 2, h / 2 + dp(1), text="–",
                             font=("Consolas", 20), fill=TEXT3)


class KeyStrip(tk.Canvas):
    """A S D F J K L 七个键，下一个要按的键高亮"""

    def __init__(self, master):
        super().__init__(master, height=dp(47), bg=CARD, highlightthickness=0, bd=0)
        self.current = None
        self.flash = None
        self.bind("<Configure>", lambda e: self._draw())

    def set_state(self, current=None, flash=None):
        self.current = current
        self.flash = flash
        self._draw()

    def _draw(self):
        self.delete("all")
        w = self.winfo_width()
        h = self.winfo_height()
        if w <= 1:
            return
        digits = list("1234567")
        gap = dp(6)
        kw = (w - gap * 6) / 7.0
        for i, d in enumerate(digits):
            letter = NUM2KEY[d][0]
            x1 = i * (kw + gap)
            x2 = x1 + kw
            active = (d == self.current)
            flash = (d == self.flash)
            if active:
                fill, outline, fg, sub = ACCENT, ACCENT, "#fff9e8", "#ffdf93"
            elif flash:
                fill, outline, fg, sub = KEY_FLASH, "#4a5468", TEXT, TEXT3
            else:
                fill, outline, fg, sub = KEY_BG, KEY_BR, TEXT2, TEXT3
            self.create_polygon(round_rect_points(x1, dp(2), x2, h - dp(2), dp(8)),
                                fill=fill, outline=outline, smooth=True)
            self.create_text((x1 + x2) / 2, h * 0.42, text=letter,
                             font=("Consolas", 15, "bold"), fill=fg)
            self.create_text((x1 + x2) / 2, h * 0.80, text=d,
                             font=("Consolas", 9), fill=sub)


class Ribbon(tk.Canvas):
    """滚动乐谱条：只框出下一个真正要按的音"""

    def __init__(self, master):
        super().__init__(master, height=dp(28), bg=CARD, highlightthickness=0, bd=0)
        self.notes = []
        self.cur = 0
        self.bind("<Configure>", lambda e: self._draw())

    def set_notes(self, notes, cur):
        self.notes = notes or []
        self.cur = cur          # None = 没有"下一个音"要框
        self._draw()

    def _draw(self):
        self.delete("all")
        w = self.winfo_width()
        if w <= 1 or not self.notes:
            return
        tw, th, gap = dp(24), dp(22), dp(6)
        left = dp(4)
        if self.cur is not None:
            anchor, back = self.cur, 2
        else:
            anchor, back = len(self.notes), 12   # 弹完了: 露出最后一段
        start = max(0, anchor - back)
        for i in range(start, len(self.notes)):
            x = left + (i - start) * (tw + gap)
            if x > w:
                break
            n = self.notes[i]
            if self.cur is not None and i == self.cur:
                fill, outline, fg = ACCENT_DK, ACCENT, ACCENT
            elif self.cur is not None and i < self.cur:
                fill, outline, fg = TILE_PA, HAIR, TEXT3
            else:
                fill, outline, fg = TILE_BG, HAIR, TEXT2
            self.create_polygon(round_rect_points(x, dp(2), x + tw, dp(2) + th, dp(6)),
                                fill=fill, outline=outline, smooth=True)
            if n == "0":
                self.create_text(x + tw / 2, dp(2) + th / 2 + dp(1), text="·",
                                 font=("Consolas", 13), fill="#454c5b")
            else:
                self.create_text(x + tw / 2, dp(2) + th / 2 + dp(1), text=n,
                                 font=("Consolas", 12), fill=fg)


class ProgressBar(tk.Canvas):
    """细进度条"""

    def __init__(self, master):
        super().__init__(master, height=dp(5), bg=CARD, highlightthickness=0, bd=0)
        self.frac = 0.0
        self.bind("<Configure>", lambda e: self._draw())

    def set_frac(self, frac):
        self.frac = max(0.0, min(1.0, frac))
        self._draw()

    def _draw(self):
        self.delete("all")
        w = self.winfo_width()
        h = self.winfo_height()
        if w <= 1:
            return
        y = h / 2.0
        self.create_line(dp(2.5), y, w - dp(2.5), y, fill=HAIR, width=dp(4),
                         capstyle="round")
        fw = (w - dp(5)) * self.frac
        if fw > 1:
            self.create_line(dp(2.5), y, dp(2.5) + fw, y, fill=ACCENT, width=dp(4),
                             capstyle="round")


# ---------------- 主界面 ----------------
class App:
    def __init__(self):
        self.recording=False
        self.events=[]
        self.saved=None
        self.pending_note=None
        self.sources = []
        self.songs = load_songs(self.sources)
        self.idx_song = 0
        self.pos = 0
        self.running = True
        self.last_note = "-"
        self.pressed_list = []
        self.actions = queue.Queue()
        self.ui_queue = queue.Queue()    # worker 线程 -> 主线程的界面消息
        self.note_down = None          # (扫描码, 开始时刻) 当前按住的音
        self.held_scans = set()        # 所有处于按下状态的键, 退出时强制抬起
        self.flash_note = None         # 刚按下的音（用来闪一下琴键）
        self.flash_until = 0.0           # 闪键到期时间
        self.flash_drawn = False         # 闪键是否已经真的画出来过
        self.flash_shown_at = 0.0        # 首次画出来的时刻
        self.hotkeys, self.hotkey_notes = load_hotkeys()
        self.codes = {a: KEY_VK[k] for a, k in self.hotkeys.items()}
        self.codes_ver = 1               # 改键后 +1，轮询线程据此重建状态
        self.binding = False             # 改键弹窗打开时暂停全局热键
        self._keydlg = None
        make_hotkey_file()               # 没有就生成一份带说明的 快捷键.txt

        self.root = tk.Tk()
        self.root.title("RhythmUI · 随心弹")
        # 高 DPI: 窗口尺寸和字体一起按屏幕缩放走, 免得高缩放下文字被裁
        global GAME_TITLES
        GAME_TITLES = load_game_titles()
        apply_ui_scale(self.root)
        rhythm_theme.install(self.root,ttk)
        # 按当前屏幕尺寸摆位置, 换分辨率也不会跑到屏幕外
        sw = self.root.winfo_screenwidth()
        sh = self.root.winfo_screenheight()
        w, h = dp(640), dp(512)
        x = max(dp(20), sw - w - dp(40))
        y = max(dp(20), int(sh * 0.10))
        self.root.geometry(f"{w}x{h}+{x}+{y}")
        self.topmost = True                    # 用户意愿: 想在游戏上置顶
        self._applied_top = None               # 实际状态: 只在游戏前台时置顶
        self.root.attributes("-topmost", False)
        self._top_after = self.root.after(800, self._keep_top)
        self._flash_after=self.root.after(20, self._flash_tick)
        self.root.configure(bg=BG,highlightthickness=5,highlightbackground=HAIR)
        self.root.resizable(False, False)

        self.song_var = tk.StringVar()
        self._build_ui()
        self.refresh_song_menu()
        if self.hotkey_notes:
            self.status.config(text="快捷键提示：" + self.hotkey_notes[0])
        # 窗口高度按实际内容算（各 DPI 下都刚好装下），同时保证不跑到屏幕下面
        self.root.update_idletasks()
        need_h = self.root.winfo_reqheight()
        y = max(dp(20), min(y, sh - need_h - dp(60)))
        self.root.geometry(f"{w}x{need_h}+{x}+{y}")

        self.root.protocol("WM_DELETE_WINDOW", self.on_close)
        try:
            ctypes.windll.winmm.timeBeginPeriod(1)   # 1ms 定时精度, 否则 sleep(0.002) 会被拖到 15ms
        except Exception:
            pass
        threading.Thread(target=self.hotkey_loop, daemon=True).start()
        self._drain_after=self.root.after(3,self.drain)

    # ---------------- 界面搭建 ----------------
    def _build_ui(self):
        box = tk.Frame(self.root, bg=BG)
        box.pack(fill="both", expand=True, padx=17, pady=13)

        # 顶部：标题 + 操作按钮
        head = tk.Frame(box, bg=BG)
        head.pack(fill="x")
        rhythm_theme.heading(head,"随心弹","手动演奏 · 录制")
        self.btn_top = flat_button(head, "置顶", self.toggle_top, fg=TEXT3)
        self.btn_top.config(style="Catalog.Primary.TButton" if self.topmost else "Catalog.Action.TButton")
        self.btn_top.pack(side="right")
        self.btn_reload = flat_button(head, "", self.reload_songs, fg=TEXT3)
        self.btn_reload.pack(side="right", padx=(0, 8))
        self.btn_next = flat_button(head, "", self.next_song, fg=TEXT3)
        self.btn_next.pack(side="right", padx=(0, 8))
        self.btn_keys = flat_button(head, "改键", self.open_hotkeys, fg=TEXT3)
        self.btn_keys.pack(side="right", padx=(0, 8))

        tools=tk.Frame(box,bg=BG)
        tools.pack(fill="x",pady=(9,0))
        self.record_button=flat_button(tools,"开始录制",self.toggle_record,bg=ACCENT,fg=BG,hover="#398376")
        self.record_button.pack(side="left")
        self.rec_label=tk.Label(tools,text="录制按住时长与起音间隔",bg=BG,fg=TEXT2,font=F_UI)
        self.rec_label.pack(side="left",padx=10)
        flat_button(tools,"返回选曲",self.on_close).pack(side="right")
        flat_button(tools,"转调工具",self.converter).pack(side="right",padx=8)

        # 曲目选择
        srow = tk.Frame(box, bg=BG)
        srow.pack(fill="x", pady=(10, 0))
        tk.Label(srow, text="曲目", font=F_UI, bg=BG, fg=TEXT2).pack(side="left")
        self.song_btn = SongDropdown(srow, on_pick=self.select_song)
        self.song_btn.pack(side="left", padx=(10, 0))
        self.song_count = tk.Label(srow, text="", font=F_MONO, bg=BG, fg=TEXT3)
        self.pending_delete = None
        self.trash_image = rhythm_theme.trash_icon(srow)
        self.trash = ttk.Button(srow, image=self.trash_image, style="Catalog.Danger.TButton",
                                command=self.ask_delete, cursor="hand2")
        self.trash.pack(side="right",padx=(6,0),ipadx=0)
        self.confirm = ttk.Button(srow, text="确定",style="Catalog.Danger.TButton",
                                  command=self.delete_current,cursor="hand2")
        self.song_count.pack(side="right")
        self.root.bind("<Escape>",lambda event:self.cancel_delete())
        # 点到主窗口别处时把曲目弹窗收起来（grab 没吃到的兜底）
        self.root.bind("<Button-1>", lambda e: self.song_btn.close_if_open(), add="+")

        # 主显示卡：下一个音 + 进度
        stage = hairline_frame(box)
        stage.pack(fill="x", pady=(11, 0))
        inner = tk.Frame(stage, bg=CARD)
        inner.pack(fill="both", expand=True, padx=13, pady=10)

        r1 = tk.Frame(inner, bg=CARD)
        r1.pack(fill="x")
        tk.Label(r1, text="下一个音", font=F_UI, bg=CARD, fg=TEXT2).pack(side="left")
        self.prog_label = tk.Label(r1, text="0 / 0", font=F_MONO, bg=CARD, fg=TEXT2)
        self.prog_label.pack(side="right")

        r2 = tk.Frame(inner, bg=CARD)
        r2.pack(fill="x", pady=(2, 0))
        self.big = tk.Label(r2, text="-", font=F_BIG, bg=CARD, fg=ACCENT)
        self.big.pack(side="left")
        self.badge = KeyBadge(r2)
        self.badge.pack(side="left", padx=(12, 0))
        right = tk.Frame(r2, bg=CARD)
        right.pack(side="right", fill="both", expand=True, padx=(18, 0))
        tk.Label(right, text="进度", font=F_UI, bg=CARD, fg=TEXT3).pack(anchor="e")
        self.bar = ProgressBar(right)
        self.bar.pack(fill="x", pady=(6, 0))

        self.strip = KeyStrip(inner)
        self.strip.pack(fill="x", pady=(9, 0))

        # 乐谱条
        rib = hairline_frame(box)
        rib.pack(fill="x", pady=(9, 0))
        ri = tk.Frame(rib, bg=CARD)
        ri.pack(fill="both", expand=True, padx=13, pady=7)
        self.ribbon = Ribbon(ri)
        self.ribbon.pack(fill="x")

        # 快捷键说明
        chips = tk.Frame(box, bg=BG)
        chips.pack(fill="x", pady=(9, 0))
        self.chip_keys = {}
        for action, _default in HOTKEY_DEFAULTS:
            chip = tk.Frame(chips, bg=BTN_BG)
            chip.pack(side="left", padx=(0, 6))
            key_lbl = tk.Label(chip, text="", font=("Consolas", 9, "bold"),
                               bg=BTN_BG, fg=TEXT)
            key_lbl.pack(side="left", padx=(7, 4), pady=3)
            tk.Label(chip, text=HOTKEY_LABELS[action], font=F_UI,
                     bg=BTN_BG, fg=TEXT2).pack(side="left", padx=(0, 7), pady=3)
            self.chip_keys[action] = key_lbl

        # 编辑当前曲子
        ed = hairline_frame(box)
        ed.pack(fill="x", pady=(9, 0))
        ei = tk.Frame(ed, bg=CARD)
        ei.pack(fill="both", expand=True, padx=13, pady=9)
        etop = tk.Frame(ei, bg=CARD)
        etop.pack(fill="x", pady=(0, 5))
        tk.Label(etop, text="编辑当前曲子", font=F_UI, bg=CARD, fg=TEXT2).pack(side="left")
        tk.Label(etop, text="1~7 音符 · 0 空拍 · 改动只存当前这首", font=F_UI,
                 bg=CARD, fg=TEXT3).pack(side="right")
        erow = tk.Frame(ei, bg=CARD)
        erow.pack(fill="x")
        self.edit = tk.Entry(erow, bg="#fffaf1", fg=TEXT, insertbackground=TEXT,
                             relief="flat", bd=0, highlightthickness=1,
                             highlightbackground=HAIR, highlightcolor=ACCENT,
                             font=("Consolas", 12), width=4)
        self.edit.pack(side="left", fill="x", expand=True)
        flat_button(erow, "保存到曲库", self.save_current, bg=ACCENT,
                    fg="#fff9e8", hover="#35796b").pack(side="left", padx=(9, 0))
        self.status = tk.Label(box, text="", font=F_UI, bg=BG, fg=TEXT2)
        self.status.pack(anchor="w", pady=(5, 0))
        self._refresh_hotkey_texts()

    # ---------------- 置顶 ----------------
    def _keep_top(self):
        """只在“游戏在前台”时才置顶；切到别的程序就自动让开，不打扰你"""
        if not self.running:
            return
        try:
            if self.topmost:
                # 标题要和游戏名完全一致（或游戏名+空格/版本号），
                # 否则像"让你写一个星布谷地的…"这种窗口也会被误判成游戏
                is_game = is_game_window(foreground_title())
                if is_game != getattr(self, "_applied_top", None):
                    self.root.attributes("-topmost", is_game)
                    self._applied_top = is_game
        except Exception:
            pass
        self._top_after = self.root.after(1000, self._keep_top)

    def toggle_top(self):
        self.topmost = not self.topmost
        self._applied_top = self.topmost
        self.root.attributes("-topmost", self.topmost)
        self.btn_top.config(style="Catalog.Primary.TButton" if self.topmost else "Catalog.Action.TButton")
        self.set_status("已置顶（只在游戏前台时生效）" if self.topmost else "取消置顶")

    # ---------------- 改键 ----------------
    def _refresh_hotkey_texts(self):
        """界面上的键名跟着 hotkeys 走"""
        for action, lbl in getattr(self, "chip_keys", {}).items():
            try:
                lbl.config(text=self.hotkeys.get(action, ""))
            except Exception:
                pass
        try:
            self.btn_next.config(text="切歌 %s" % self.hotkeys["next"])
            self.btn_reload.config(text="重读 %s" % self.hotkeys["reload"])
        except Exception:
            pass

    def _apply_hotkeys(self, bindings, persist=True):
        """应用一套新键位：更新轮询、界面、并写回 快捷键.txt"""
        self.hotkeys = dict(bindings)
        self.codes = {a: KEY_VK[k] for a, k in self.hotkeys.items()}
        self.codes_ver += 1          # 让轮询线程重建状态，避免误触发
        self._refresh_hotkey_texts()
        if persist:
            try:
                save_hotkeys(self.hotkeys)
            except Exception as e:
                self.set_status("键位已生效，但写不进 快捷键.txt：%s" % e)
                return

    def open_hotkeys(self):
        if self.recording and not self.finish_record(): return
        self.release_all()
        """改键弹窗：点一个动作，然后按下你要的键"""
        if self._keydlg is not None:
            try:
                if self._keydlg.winfo_exists():
                    self._keydlg.lift()
                    self._keydlg.focus_force()
                    return
            except Exception:
                pass
        self.binding = True          # 弹窗开着的时候，全局热键先歇着

        dlg = tk.Toplevel(self.root)
        self._keydlg = dlg
        dlg.title("改快捷键")
        dlg.configure(bg=BG)
        dlg.transient(self.root)
        dlg.resizable(False, False)
        dlg.attributes("-topmost", True)

        box = tk.Frame(dlg, bg=BG)
        box.pack(fill="both", expand=True, padx=dp(16), pady=dp(12))
        tk.Label(box, text="点一个动作，然后按下你想换成的那个键",
                 font=F_UI_B, bg=BG, fg=TEXT).pack(anchor="w")
        tk.Label(box, text="F1~F12、A~Z、0~9、小键盘、空格、方向键都能用；A S D F J K L 不行（游戏音键）",
                 font=F_UI, bg=BG, fg=TEXT3).pack(anchor="w", pady=(2, 8))

        self._dlg_rows = {}
        for action, _default in HOTKEY_DEFAULTS:
            row = tk.Frame(box, bg=CARD, highlightthickness=1,
                           highlightbackground=HAIR, highlightcolor=HAIR)
            row.pack(fill="x", pady=(0, dp(5)))
            tk.Label(row, text=HOTKEY_LABELS[action], font=F_UI,
                     bg=CARD, fg=TEXT2, width=8, anchor="w").pack(side="left", padx=(dp(10), 0), pady=dp(5))
            key_lbl = tk.Label(row, text=self.hotkeys[action], font=F_MONO,
                               bg=CARD, fg=ACCENT, width=8, anchor="w")
            key_lbl.pack(side="left")
            flat_button(row, "改这个", lambda a=action: self._begin_bind(a),
                        padx=10, pady=2).pack(side="right", padx=(0, dp(6)), pady=dp(4))
            self._dlg_rows[action] = key_lbl

        self._dlg_hint = tk.Label(box, text="", font=F_UI, bg=BG, fg=ACCENT)
        self._dlg_hint.pack(anchor="w", pady=(dp(4), 0))

        btns = tk.Frame(box, bg=BG)
        btns.pack(fill="x", pady=(dp(10), 0))
        flat_button(btns, "恢复默认", self._reset_hotkeys, fg=TEXT2).pack(side="left")
        flat_button(btns, "关闭", self._close_hotkeys).pack(side="right")

        dlg.bind("<KeyPress>", self._on_bind_key)
        dlg.protocol("WM_DELETE_WINDOW", self._close_hotkeys)
        dlg.update_idletasks()
        # 摆在主窗口旁边
        rx, ry = self.root.winfo_x(), self.root.winfo_y()
        w, h = dlg.winfo_reqwidth(), dlg.winfo_reqheight()
        dlg.geometry("+%d+%d" % (max(dp(20), rx - w - dp(12)), ry))
        dlg.grab_set()
        dlg.focus_force()

    def _begin_bind(self, action):
        self._bind_action = action
        self._dlg_hint.config(text="正在改「%s」：现在按下要用的键…" % HOTKEY_LABELS[action])

    def _on_bind_key(self, event):
        action = getattr(self, "_bind_action", None)
        if not action:
            self._dlg_hint.config(text="先点一下右边的「改这个」，再按键盘")
            return "break"
        key = keysym_to_key(event.keysym)
        if key is None:
            self._dlg_hint.config(text="这个键不支持（试试 F1~F12、字母、数字、方向键）")
            return "break"
        if key in NOTE_KEYS:
            self._dlg_hint.config(text="%s 是游戏里的音键，换一个" % key)
            return "break"
        for other, k in self.hotkeys.items():
            if other != action and k == key:
                self._dlg_hint.config(text="%s 已经被「%s」用了，换一个或先改那个"
                                      % (key, HOTKEY_LABELS[other]))
                return "break"
        new = dict(self.hotkeys)
        new[action] = key
        self._apply_hotkeys(new)
        self._dlg_rows[action].config(text=key)
        self._dlg_hint.config(text="「%s」已改成 %s" % (HOTKEY_LABELS[action], key))
        self._bind_action = None
        self.set_status("快捷键已保存到 快捷键.txt")
        return "break"

    def _reset_hotkeys(self):
        self._apply_hotkeys(dict(HOTKEY_DEFAULTS))
        for action, lbl in getattr(self, "_dlg_rows", {}).items():
            lbl.config(text=self.hotkeys[action])
        self._dlg_hint.config(text="已恢复默认")
        self._bind_action = None

    def _close_hotkeys(self):
        self.binding = False
        self._bind_action = None
        try:
            self._keydlg.grab_release()
        except Exception:
            pass
        try:
            self._keydlg.destroy()
        except Exception:
            pass
        self._keydlg = None

    # ---- 曲库操作
    def cancel_delete(self):
        self.pending_delete = None
        self.confirm.pack_forget()
        self.trash.config(image=self.trash_image,text="",style="Catalog.Danger.TButton")
        self.song_count.config(text=f"{len(self.songs)} 首",fg=TEXT3)

    def ask_delete(self):
        if self.pending_delete is not None:
            self.cancel_delete()
            return
        if not self.songs or self.recording:
            self.set_status("请先结束录制" if self.recording else "曲库为空")
            return
        self.release_all()
        self.pending_delete = self.idx_song
        self.trash.config(image="",text="取消",style="Catalog.Primary.TButton")
        self.confirm.pack(side="right",before=self.song_count,padx=(6,0))
        self.song_count.config(text="删除当前曲目？",fg="#903f33")

    def delete_current(self):
        idx = self.pending_delete
        self.cancel_delete()
        if idx is None or idx != self.idx_song or self.recording:
            return
        self.release_all()
        try:
            change_song(self.sources[idx])
            self.songs = load_songs(self.sources)
        except (OSError,ValueError) as exc:
            self.set_status("删除失败 · "+str(exc))
            return
        self.idx_song = min(idx,max(0,len(self.songs)-1))
        self.refresh_song_menu()
        self.set_status("已从随心弹移除，音游乐谱不受影响")

    def refresh_song_menu(self):
        self.cancel_delete()
        self.song_btn.set_songs([name for name, _ in self.songs], self.idx_song)
        self.trash.config(state="normal" if self.songs else "disabled")
        self.reset()

    def select_song(self, idx):
        if self.recording and not self.finish_record():
            self.song_btn.set_current(self.idx_song)
            return
        self.release_all()
        self.idx_song = idx
        self.song_var.set(self.songs[idx][0])
        self.song_btn.set_current(idx)
        self.reset()

    def reload_songs(self):
        if self.recording and not self.finish_record(): return
        self.release_all()
        keep = self.songs[self.idx_song][0] if self.songs else None
        sources = []
        try:
            songs = load_songs(sources)
        except (OSError,ValueError) as exc:
            self.set_status("读取失败 · "+str(exc))
            return
        self.sources, self.songs = sources, songs
        self.idx_song = 0
        for i, (n, _) in enumerate(self.songs):
            if n == keep:
                self.idx_song = i
                break
        self.refresh_song_menu()
        msg = f"已重读曲库：{len(self.songs)} 首"
        new_keys, notes = load_hotkeys()
        if new_keys != self.hotkeys:
            self._apply_hotkeys(new_keys, persist=False)
            msg += "；快捷键已按 快捷键.txt 更新"
        elif notes:
            msg += "；快捷键提示：" + notes[0]
        self.set_status(msg)

    def next_song(self):
        if not self.songs: return
        if self.recording and not self.finish_record(): return
        self.release_all()
        self.idx_song = (self.idx_song + 1) % len(self.songs)
        self.song_var.set(self.songs[self.idx_song][0])
        self.song_btn.set_current(self.idx_song)
        self.reset()

    def reset(self):
        self.cancel_delete()
        self.pos = 0
        self.pressed_list = []
        self.last_note = "-"
        name, notes = self.songs[self.idx_song] if self.songs else ("",[])
        self.edit.delete(0, "end")
        self.edit.insert(0, " ".join(notes))
        self.update_ui()
        self.set_status(f"已选择《{name}》，共 {len(notes)} 个音" if name else "曲库为空，去在线曲库导入，或在下方输入数字保存")

    def _next_index(self, notes):
        """下一个"真正要按的音"的下标：空拍(0)会被自动跳过，所以不框空拍"""
        i = self.pos
        while i < len(notes) and notes[i] == "0":
            i += 1
        return i

    def update_ui(self):
        if threading.current_thread() is not threading.main_thread():
            self.ui_queue.put(("update", None))   # 不跨线程碰 Tk
            return
        _, notes = self.songs[self.idx_song] if self.songs else ("",[])
        total = len(notes)
        nxt_i = self._next_index(notes)
        if self.flash_note is not None:
            if not self.flash_drawn:
                self.flash_drawn = True
                self.flash_shown_at = time.perf_counter()
        if not self.songs:
            self.big.config(text="♪",fg=ACCENT)
            self.prog_label.config(text="暂无曲目")
            self.badge.set_key("")
            self.strip.set_state(current=None,flash=None)
            self.bar.set_frac(0.)
        elif self.pos > total:
            self.big.config(text="✔", fg=GREEN)
            self.prog_label.config(text="按 %s 从头再来" % self.hotkeys["hold"], fg=TEXT3)
            self.badge.set_key("")
            self.strip.set_state(current=None, flash=self.flash_note)
            self.bar.set_frac(1.0)
        elif self.pos >= total or nxt_i >= total:
            # 最后一音已弹完，等收尾空拍
            self.big.config(text="♪", fg=ACCENT)
            self.prog_label.config(text="按一下收尾", fg=TEXT2)
            self.badge.set_key("")
            self.strip.set_state(current=None, flash=self.flash_note)
            self.bar.set_frac(1.0)
        else:
            nxt = notes[nxt_i]
            self.big.config(text=nxt, fg=ACCENT)
            self.prog_label.config(text=f"{nxt_i + 1} / {total}", fg=TEXT2)
            self.badge.set_key(NUM2KEY[nxt][0])
            self.strip.set_state(current=nxt, flash=self.flash_note)
            self.bar.set_frac(nxt_i / float(total) if total else 0.0)
        if self.pos >= total or nxt_i >= total:
            self.ribbon.set_notes(notes, None)   # 已经没有下一个音了, 不框
        else:
            self.ribbon.set_notes(notes, nxt_i)

    def set_status(self, msg):
        if threading.current_thread() is threading.main_thread():
            self.status.config(text=msg)
        else:
            self.ui_queue.put(("status", msg))

    # ---- 打一个短音（按下即抬起；长音走 note_begin/note_end）
    def advance(self):
        self.note_begin()
        self.note_end()

    def _legacy_advance(self):
        if not self.songs: return
        _, notes = self.songs[self.idx_song]
        if self.pos >= len(notes):
            self.set_status("这首已经弹完了，按 F10 从头再来")
            self.update_ui()
            return
        n = notes[self.pos]
        self.pos += 1
        if n == "0":
            self.last_note = "空拍"
            self.pressed_list.append("·")
            self.set_status("空拍（没按键，只前进）")
        else:
            key, scan = NUM2KEY[n]
            title = foreground_title()
            if "星布谷地" not in title:
                self.set_status(f"注意：当前窗口不是游戏（{title[:18]}），可能弹不进去")
            ok = press_scancode(scan)
            self.last_note = key
            self.pressed_list.append(n)
            self.set_status(f"已按 {key}" if ok else "按键被系统拒绝（试试用管理员运行）")
        self.update_ui()

    def back(self):
        self.note_end(auto=False)
        if self.pos > 0:
            self.pos -= 1
            if self.recording and self.events and self.pos<len(self.songs[self.idx_song][1]) and self.songs[self.idx_song][1][self.pos]!="0":
                self.events.pop()
                self.rec_label.config(text="录制中  ·  %d 个音符"%len(self.events))
            if self.pressed_list:
                self.pressed_list.pop()
            self.update_ui()
            self.set_status("退回一格")
        else:
            self.set_status("已经在开头了")

    def restart(self):
        self.release_all()
        if self.recording:
            self.events=[]
            self.rec_label.config(text="重新录制 · 等待首音")
        self.pos = 0
        self.pressed_list = []
        self.update_ui()
        self.set_status("已回到开头")

    def save_current(self):
        self.cancel_delete()
        if self.recording and not self.finish_record(): return
        self.release_all()
        notes = parse_notes(self.edit.get())
        if not notes:
            messagebox.showwarning("提示", "请输入数字（1-7）")
            return
        try:
            if self.songs:
                name = self.songs[self.idx_song][0]
                change_song(self.sources[self.idx_song], (name,notes))
            else:
                path = Path(SONGS_FILE)
                raw = path.read_bytes() if path.exists() else b""
                raw.decode("utf-8-sig")
                write_atomic(path,raw+("\n新曲 = "+" ".join(notes)+"\n").encode("utf8"))
            self.songs = load_songs(self.sources)
        except (ValueError,OSError) as e:
            messagebox.showerror("保存失败",str(e),parent=self.root)
            return
        self.refresh_song_menu()
        self.set_status(f"已保存到随心弹（{len(notes)} 个音）")

    # ---- 热键（极速轮询，只负责发现按下/抬起，立刻丢进队列）
    def hotkey_loop(self):
        """按「动作 -> 键码」轮询；改键时 codes_ver 变化，自动重建状态"""
        ver = -1
        prev = {}
        while self.running:
            if ver != self.codes_ver:
                ver = self.codes_ver
                prev = {a: (user32.GetAsyncKeyState(vk) & 0x8000) != 0
                        for a, vk in self.codes.items()}
            if self.binding:                     # 改键弹窗开着：只同步状态，不触发
                for act, vk in self.codes.items():
                    prev[act] = (user32.GetAsyncKeyState(vk) & 0x8000) != 0
                time.sleep(0.01)
                continue
            for act, vk in self.codes.items():
                down = (user32.GetAsyncKeyState(vk) & 0x8000) != 0
                if down != prev.get(act, False):
                    if act == "hold":
                        self.actions.put(("hold", "down" if down else "up",time.perf_counter(),is_game_window(foreground_title())))
                    elif down:
                        self.actions.put((act,"tap",time.perf_counter(),is_game_window(foreground_title())))
                prev[act] = down
            time.sleep(0.002)                    # 2ms 轮询，快速连点也不会漏

    # ---- 动作线程（真正发键，和界面线程完全分开）
    def converter(self):
        if self.recording and not self.finish_record(): return
        self.release_all()
        import convert
        self.binding=True
        try:
            tool=convert.App()
            tool.root.transient(self.root)
            self.root.wait_window(tool.root)
            self.reload_songs()
        finally:
            self.binding=False

    def drain(self):
        if not self.running: return
        try:
            while not self.actions.empty():
                act,kind,t,game=self.actions.get_nowait()
                if act=="hold" and kind=="up":
                    self.note_end(t)
                elif game and is_game_window(foreground_title()):
                    if act=="hold": self.note_begin(t)
                    else: {"back":self.back,"next":self.next_song,"restart":self.restart,"reload":self.reload_songs}[act]()
            if self.note_down and not is_game_window(foreground_title()):
                self.note_end()
        except Exception as e:
            self.set_status(str(e))
        if self.running: self._drain_after=self.root.after(3,self.drain)

    def toggle_record(self):
        self.cancel_delete()
        if not self.songs: return
        if self.recording: return self.finish_record()
        self.release_all()
        self.restart()
        self.record_title=self.songs[self.idx_song][0]
        self.events=[]
        self.recording=True
        self.record_button.config(text="结束录制",style="Catalog.Danger.TButton")
        self.rec_label.config(text="等待首音 · 回到游戏按 "+self.hotkeys["hold"])
        self.set_status("从第一声开始计时，弹完后可保存到音游")

    def finish_record(self):
        if not self.recording: return True
        self.note_end(auto=False)
        self.recording=False
        self.record_button.config(text="开始录制",style="Catalog.Primary.TButton")
        self.rec_label.config(text="录制按住时长与起音间隔")
        if not self.events:
            self.set_status("没有录到音符")
            return True
        self.binding=True
        try:
            from encore import save_take
            if messagebox.askyesno("录制完成","《%s》  ·  %d 个音符\n保存到音游模式吗？"%(self.record_title,len(self.events)),parent=self.root):
                self.saved=save_take(os.path.join(os.path.dirname(BASE),"乐谱"),self.record_title,self.events)
                self.set_status("已保存："+self.saved+"，返回音游即可选曲")
            else:
                self.set_status("本次录制未保存")
        except Exception as exc:
            self.recording=True
            self.record_button.config(text="重试保存",style="Catalog.Danger.TButton")
            messagebox.showerror("保存失败",str(exc),parent=self.root)
            return False
        finally:
            self.binding=False
        return True

    def note_begin(self,stamp=None):
        if not self.songs: return
        if self.note_down is not None: self.note_end(stamp,False)
        if not is_game_window(foreground_title()): return
        _, notes = self.songs[self.idx_song]

        # 已经弹完(过了收尾空拍) -> 再按一次从头开始
        if self.pos > len(notes):
            self.pos = 0
            self.pressed_list = []
            self.set_status("从头再来一遍")

        # 跳过中间的空拍
        while self.pos < len(notes) and notes[self.pos] == "0":
            self.pos += 1
            self.pressed_list.append("·")

        # 收尾空拍: 最后一音已弹完, 这一下不出声, 只做收尾
        if self.pos >= len(notes):
            self.pos = len(notes) + 1
            self.pressed_list.append("·")
            self.set_status("✔ 整首弹完了！按 %s 从头再来" % self.hotkeys["hold"])
            self.update_ui()
            return

        n = notes[self.pos]
        self.pos += 1
        key, scan = NUM2KEY[n]
        self.last_note = key
        self.pressed_list.append(n)
        self.note_down = (scan, time.perf_counter() if stamp is None else stamp)
        self.pending_note = n
        self.held_scans.add(scan)
        if not key_down(scan):
            self.release_all()
            self.pos-=1
            self.pressed_list.pop()
            self.set_status("发音失败，请检查游戏窗口")
            return
        # 只改普通属性(worker 线程安全), 真正的重画交给主线程的计时器
        self.flash_note = n
        self.flash_drawn = False
        self.flash_shown_at = 0.0
        self.flash_until = time.perf_counter() + 0.35
        self.set_status(f"按下 {key}（按住 = 长音）")
        self.update_ui()

    def _flash_tick(self):
        """主线程计时器: 闪键到期就灭, 并处理 worker 线程送来的界面消息"""
        if not self.running:
            return
        # 先记下"上一轮是否已经画出来过", 保证闪键至少完整显示一帧
        was_drawn = self.flash_drawn
        try:
            while True:
                kind, payload = self.ui_queue.get_nowait()
                if kind == "update":
                    self.update_ui()
                elif kind == "status":
                    self.status.config(text=payload)
        except queue.Empty:
            pass
        except Exception:
            pass
        now = time.perf_counter()
        if (self.flash_note is not None and was_drawn and now >= self.flash_until
                and now >= self.flash_shown_at + 0.12):
            # 已经画出来过, 而且从画出来算起至少显示了 120ms 才收
            self.flash_note = None
            self.flash_drawn = False
            self.update_ui()
        self._flash_after=self.root.after(20, self._flash_tick)

    def note_end(self,stamp=None,auto=True):
        if not self.note_down: return
        scan,start=self.note_down
        self.note_down=None
        end=time.perf_counter() if stamp is None else stamp
        key_up(scan)
        self.held_scans.discard(scan)
        self.set_status("音长 %d ms"%round((end-start)*1000))
        if self.recording:
            self.events.append((self.pending_note,start,end))
            self.rec_label.config(text="录制中  ·  %d 个音符"%len(self.events))
            notes=self.songs[self.idx_song][1]
            if auto and self._next_index(notes)>=len(notes):
                self.finish_record()

    def release_all(self):
        """强制把所有按下的键抬起来, 防止卡键"""
        for scan in list(self.held_scans):
            try:
                key_up(scan)
            except Exception:
                pass
        self.held_scans.clear()
        self.note_down = None

    def on_close(self):
        if self.recording and not self.finish_record(): return
        self.release_all()
        self.running = False
        try:
            self.root.after_cancel(self._flash_after)
            self.root.after_cancel(self._drain_after)
            if getattr(self, "_top_after", None):
                self.root.after_cancel(self._top_after)
        except Exception:
            pass
        try:
            self.release_all()      # 关窗时把所有按住的键抬起来, 防卡键
        except Exception:
            pass
        try:
            ctypes.windll.winmm.timeEndPeriod(1)   # 还原系统定时精度
        except Exception:
            pass
        self.root.destroy()

    def run(self):
        self.root.mainloop()


def _show_fatal(exc_text: str):
    """exe 没有控制台，出错时弹个窗 + 写日志，别让用户一脸懵"""
    log_error(exc_text)
    try:
        r = tk.Tk()
        r.withdraw()
        messagebox.showerror("弹琴助手 启动失败",
                             "程序没能启动，把窗口里这段发给我就能定位：\n\n" + exc_text[-1200:])
        r.destroy()
    except Exception:
        pass


if __name__ == "__main__":
    try:
        App().run()
    except Exception:
        import traceback
        _show_fatal(traceback.format_exc())
