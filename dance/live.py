import sys
import ctypes
import winsound
from datetime import datetime
from pathlib import Path

import time


def report_failure(kind, value, tb):
    import traceback
    with (Path(__file__).resolve().parent.parent / "错误日志.log").open("a", encoding="utf8") as log:
        traceback.print_exception(kind, value, tb, file=log)


if __name__ == "__main__":
    sys.excepthook = report_failure

sys.path.insert(0, str(Path(__file__).resolve().parent))
from vision import normalize, roi
import numpy as np
from rhythm import Player
import mss

import win_input as win
from dance_hud import Overlay, phase_text, GREEN, AMBER, RED, BLUE
user = win.USER32
clock = time.perf_counter
MAX_AGE = 0.028
F8, F9 = 0x77, 0x78


def down(code):
    return bool(user.GetAsyncKeyState(code) & 0x8000)


def game():
    hwnd = win.foreground_hwnd()
    if not hwnd or user.IsIconic(hwnd):
        return None
    title = ctypes.create_unicode_buffer(256)
    user.GetWindowTextW(hwnd, title, len(title))
    if title.value.strip().lower() not in ("星布谷地", "petit planet", "petitplanet"):
        return None
    exe = win._exe_name(hwnd).lower()
    if exe != "petitplanet.exe":
        return None
    rect = win.client_rect(hwnd)
    w, h = rect[2:]
    if h < 540 or abs(w / h - 16 / 9) > 0.015:
        return None
    return hwnd, rect


def frame_limit(lead):
    # 仅已核实上一拍的预测可使用额外 6ms，且发键时须留出 50ms。
    if not isinstance(lead, (int, float)):
        return MAX_AGE
    return max(MAX_AGE, min(.034, lead - .050))


def send(key, window, stamp, failures=None, limit=MAX_AGE):
    def reject(detail):
        if failures is not None:
            failures.append(detail)
        return False

    # 只发一次按下。失败不重试按下，即使失焦仍须松键。
    def packet(flags):
        ki = win.KEYBDINPUT(0, win.SCAN[key], flags, 0, None)
        return win.INPUT(1, win.INPUTUNION(ki))

    press = packet(win.KEYEVENTF_SCANCODE)
    release = packet(win.KEYEVENTF_SCANCODE | win.KEYEVENTF_KEYUP)
    if game() != window:
        return reject("游戏失焦或窗口位置变化")
    for code in (F8, F9, 16, 17, 18, 91, 92, 65, 87, 68):
        if down(code):
            return reject(f"按键占用 VK={code}")
    age = clock() - stamp
    if age > limit:
        return reject(f"发键前画面超时 {age*1000:.1f}/{limit*1000:.1f}ms")
    if user.SendInput(1, ctypes.byref(press), ctypes.sizeof(press)) != 1:
        return reject("系统未接收按键")
    try:
        time.sleep(0.022)
    finally:
        if user.SendInput(1, ctypes.byref(release), ctypes.sizeof(release)) != 1:
            if user.SendInput(1, ctypes.byref(release), ctypes.sizeof(release)) != 1:
                raise RuntimeError(f"松键失败，请手动点一下 {key} 后退出")
    return True


class SessionLog:
    """每条记录独立写入。关闭控制台也能保留已写出的记录。"""

    def __init__(self, directory):
        self.path = Path(directory) / "实测日志.txt"
        self.enabled = True

    def __call__(self, *parts):
        text = " ".join(map(str, parts))
        if self.enabled:
            try:
                with self.path.open("a", encoding="utf-8") as file:
                    stamp = datetime.now().isoformat(" ", timespec="milliseconds")
                    file.write(f"{stamp} {text}\n")
            except OSError as exc:
                self.enabled = False
                print(f"无法保存实测日志 {exc}")
        print(text)


def announce(record, enabled):
    text = "自动已开启，等待完整示范" if enabled else "自动已关闭"
    record(text)
    ctypes.windll.kernel32.SetConsoleTitleW("跳舞助手 | " + text)
    try:
        winsound.Beep(1050 if enabled else 480, 90)
    except (RuntimeError, OSError):
        pass


class CaptureTiming:
    """仅换机模式使用。测抓屏到识别完成的耗时，不推算游戏判定。"""
    def __init__(self):
        self.samples = []
        self.credit = 0.0
        self.last = None

    def observe(self, start, elapsed):
        gap = start - self.last if self.last is not None else 0.
        self.last = start
        if gap > .095 or not 0 < elapsed < MAX_AGE:
            self.samples.clear()
            self.credit = 0.
        if not 0 < elapsed < MAX_AGE:
            return 0.0
        self.samples.append((elapsed, gap))
        if len(self.samples) == 60:
            times = sorted(t for t, _ in self.samples)
            gaps = sorted(g for _, g in self.samples)
            self.samples.clear()
            # 低帧率时跨一帧的代价太大。只在耗时持续偏高且稳定时启用。
            stable = gaps[53] <= .026 and times[53] - times[6] <= .004
            self.credit = min(.006, times[6] - .018) if stable and times[6] >= .021 else 0.
        if gap > .026 or elapsed > .026:
            return 0.
        return min(self.credit, max(0., elapsed - .018))


def run(auto=False, hud=None, adaptive=False, owner=None):
    reason = ""
    last_frame = clock()
    last_rect = None
    blocked = False
    def show(title, detail, tint):
        if hud:
            hud.auto = bool(armed or pending or resume_hwnd is not None)
            hud.update(title, detail, tint, last_rect)

    record = SessionLog(Path(__file__).resolve().parent)
    record("===== RhythmUI · 节奏跟跳 =====")
    if adaptive:
        record("换机自适应 · 采样中，普通预测拍门槛最多提前 6ms")
    pending = auto
    resume_hwnd = None
    record("自动跟跳 | 等待星布谷地，切回同一游戏窗口自动恢复，无需按 F8。" if pending
           else "星布谷地 · 节奏版 | 当前只模拟，不按键。请关闭其他跳舞助手。")
    record("游戏置于前台，倒计时前按 F8 或点滑钮切换自动 / 模拟，F9 或点返回按钮回到选曲。切出暂停，切回同一窗口重新记忆。")
    if pending:
        ctypes.windll.kernel32.SetConsoleTitleW("跳舞助手 | 自动待命，切回游戏开启")
    active = None
    timing = None
    previous = None
    armed = False
    held = down(F8)
    messages = []
    player = Player(messages.append)
    with mss.mss() as grabber:
        while not down(F9):
            if owner and not user.IsWindow(owner):
                break
            if hud is not None and not hud.thread.is_alive():
                raise RuntimeError("跟跳浮窗未能运行")
            toggle = down(F8)
            window = game()
            if active != window:
                timing = CaptureTiming() if adaptive else None
                if armed and active:
                    resume_hwnd = active[0]
                reason = ""
                last_frame = clock()
                active = window
                previous = None
                player = Player(messages.append)
                armed = False
                if window:
                    last_rect = window[1]
                    armed = pending or resume_hwnd == window[0]
                    pending = False
                    if armed:
                        resume_hwnd = None
                    record("已连接游戏", window[0], window[1][2:])
                    blocked = bool(hud and win.needs_admin(window[0]))
                    if resume_hwnd is not None:
                        record("自动暂停 | 游戏窗口已更换，等待原窗口或手动重新开启")
                    elif blocked:
                        record("游戏权限高于助手，暂停发键。请以管理员身份重启助手。")
                    elif armed:
                        announce(record, True)
                    else:
                        record("模拟 | 等待完整示范")
                elif resume_hwnd is not None:
                    record("自动暂停 | 返回同一游戏窗口后重新记忆")
                    ctypes.windll.kernel32.SetConsoleTitleW("跳舞助手 | 自动暂停，切回游戏恢复")
                else:
                    record("已脱离游戏")
                if window and resume_hwnd is not None:
                    show("自动暂停", "游戏窗口已更换 · 请手动重新开启", AMBER)
                elif window and blocked and armed:
                    show("权限不足 · 未发键", "请以管理员身份重启助手", RED)
                elif window:
                    show("已连接 · 自动开启" if armed else "已连接 · 模拟不按键",
                         "等待完整示范", GREEN if armed else BLUE)
                elif resume_hwnd is not None:
                    show("自动暂停", "切回原游戏窗口后恢复", AMBER)
                else:
                    show("未连接", "请切回游戏 · 检查 16:9", AMBER)
                held = toggle
                continue
            command = hud.command() if hud else None
            if command == "exit":
                record("点击返回")
                break
            selected = armed or pending or resume_hwnd is not None
            change = ((toggle and not held) or command == "toggle"
                      or (command == "auto" and not selected)
                      or (command == "simulate" and selected))
            if change:
                record("手动切换", "F8" if toggle and not held else "浮窗", "模拟" if selected else "自动")
            if change and window:
                reason = ""
                armed = not selected
                resume_hwnd = None
                player = Player(messages.append)
                if not (blocked and armed):
                    announce(record, armed)
                previous = None
                show("已连接 · 自动开启" if armed else "已连接 · 模拟不按键",
                     "等待完整示范", GREEN if armed else BLUE)
            elif change and selected:
                pending = False
                resume_hwnd = None
                announce(record, False)
                show("模拟模式", "请切回星布谷地", BLUE)
            elif change and command in ("toggle","auto"):
                pending = True
                show("自动待命", "请切回星布谷地", AMBER)
            held = toggle
            if not window or resume_hwnd is not None:
                time.sleep(0.025)
                continue
            if blocked and armed:
                show("权限不足 · 未发键", "请以管理员身份重启助手", RED)
                time.sleep(.025)
                continue
            start = clock()
            frame = np.asarray(grabber.grab(roi(window[1])))
            # 画面冻结时不要用墙钟继续回放。恢复后由 Player 的断帧保护清空计划。
            sample = frame[::5, ::5, :3]
            if previous is not None and np.array_equal(previous, sample):
                if start - last_frame > .75:
                    show("画面未更新", "暂停发键 · 检查游戏画面", AMBER)
                time.sleep(.002)
                continue
            last_frame = start
            previous = sample.copy()
            if sample.max() < 100:
                if adaptive:
                    timing = CaptureTiming()
                show("抓屏过暗", "暂停发键 · 检查游戏画面", AMBER)
                player = Player(messages.append)
                continue
            data = normalize(frame)
            if timing is not None:
                old = timing.credit
                player.capture_credit = timing.observe(start, clock() - start)
                if round(old * 1000) != round(timing.credit * 1000):
                    messages.append(f"换机自适应 预测门槛补偿上限 {timing.credit*1000:.1f}ms")
            previous_phase = (player.phase, player.start)
            key = player.feed(start, data)
            if previous_phase != (player.phase, player.start):
                reason = ""
            mode = "自动计划" if armed else "模拟"
            if key and armed:
                failures = []
                limit = frame_limit(player.verified_lead)
                age = clock() - start
                if owner and not user.IsWindow(owner):
                    break
                if hud and hud.command_pending():
                    # 在本帧抓屏期间收到鼠标操作时，优先处理控件。
                    player.cancel("控件操作")
                elif age > limit:
                    record(f"{key} 画面超时 {age*1000:.1f}/{limit*1000:.1f}ms，跳过本轮，保留下一轮自动")
                    reason = "画面过期 · 等下一轮"
                    player.cancel("画面过期")
                elif not send(key, window, start, failures, limit):
                    # 不补按、不沿用半轮预测。模式由用户控制，重新等完整示范。
                    detail = failures[0] if failures else "未确认发键"
                    reason = f"{detail} · 等下一轮"
                    record("本轮停止，保留自动", key, detail)
                    player = Player(messages.append)
                else:
                    record("系统已接收按键", key, f"采集时刻 {start:.3f}s",
                           f"识别耗时 {age*1000:.1f}ms 上限 {limit*1000:.1f}ms")
            for message in messages:
                if message.startswith("停止本轮 ") and not message.endswith("已换轮"):
                    reason = message
                record(mode, message)
            if hud:
                detail, tint = phase_text(player, armed, start, reason)
                show("已连接 · 自动开启" if armed else "已连接 · 模拟不按键",
                     detail, tint or (GREEN if armed else BLUE))
            messages.clear()
            time.sleep(max(0.001, 0.008 - (clock() - start)))


if __name__ == "__main__":
    mutex = ctypes.windll.kernel32.CreateMutexW
    mutex.restype = ctypes.c_void_p
    handle = mutex(None, False, "Local\\PetitPlanetRhythmSingle")
    if not handle or ctypes.windll.kernel32.GetLastError() == 183:
        ctypes.windll.user32.MessageBoxW(None, "已有助手运行或无法获得运行锁。请按 F9 退出旧版后再启动。", "跳舞助手", 0x40030)
        time.sleep(4)
        raise SystemExit(1)
    owner = ctypes.c_void_p(int(sys.argv[1]))
    if not owner.value or not user.IsWindow(owner):
        raise SystemExit(1)
    hud = Overlay(True)
    try:
        run(auto=True, hud=hud, adaptive=True, owner=owner)
    finally:
        hud.close()
