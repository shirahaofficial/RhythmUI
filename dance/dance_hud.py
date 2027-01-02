"""不抢焦点的 Windows 状态条。绘制线程只读取最新的一条状态。"""
import ctypes as c
from ctypes import wintypes as w
import threading
import time
import struct
from queue import SimpleQueue

from dance_panel import BUTTONS, render, W as PANEL_W, H as PANEL_H, GREEN, BLUE, AMBER, RED

u = c.WinDLL("user32", use_last_error=True)
g = c.WinDLL("gdi32", use_last_error=True)
H = w.HANDLE
I = c.c_int
S = c.c_wchar_p
P = c.c_void_p


def bind(lib, name, result, *args):
    fn = getattr(lib, name)
    fn.restype, fn.argtypes = result, args
    return fn


create = bind(u, "CreateWindowExW", H, w.DWORD,S,S,w.DWORD,I,I,I,I,H,H,H,P)
position = bind(u, "SetWindowPos", I, H,H,I,I,I,I,w.UINT)
destroy = bind(u, "DestroyWindow", I, H)
select = bind(g, "SelectObject", H, H,H)
delete = bind(g, "DeleteObject", I,H)
memory = bind(g, "CreateCompatibleDC", H,H)
free_dc = bind(g, "DeleteDC", I,H)
dib = bind(g, "CreateDIBSection", H,H,P,w.UINT,P,H,w.DWORD)
present = bind(u,"UpdateLayeredWindow",I,H,H,P,P,H,P,w.DWORD,P,w.DWORD)
ARROWS = str.maketrans("AWD", "←↑→")


def phase_text(player, armed, now, reason):
    if reason:
        return reason, AMBER
    if not player.phase or now - player.start > 7:
        return "等待完整示范", None
    if player.phase == "M":
        return "正在记忆兔子动作", BLUE
    if not player.plan:
        return "示范不完整 · 本轮跳过", AMBER
    sequence = "".join(b.key for b in player.plan).translate(ARROWS)
    verb = "已发" if armed else "模拟"
    mode = "跟跳"
    if getattr(player, "opening", False):
        mode = "首轮预测"
    elif player.index == 0 and not getattr(player, "prediction", False):
        mode = "等首拍"
    return f"{mode}  {sequence}   {verb} {player.index}/{len(player.plan)}", None


# 面板本体继续穿透。两个独立的无焦点窗口只覆盖控件，鼠标消息
# 由浮窗线程处理，主循环只取切换请求，不模拟键盘快捷键。
Proc = c.WINFUNCTYPE(c.c_ssize_t,H,w.UINT,w.WPARAM,w.LPARAM)
subclass = bind(u,"SetWindowLongPtrW",P,H,I,P)
call_old = bind(u,"CallWindowProcW",c.c_ssize_t,P,H,w.UINT,w.WPARAM,w.LPARAM)
set_alpha = bind(u,"SetLayeredWindowAttributes",I,H,w.DWORD,w.BYTE,w.DWORD)
capture = bind(u,"SetCapture",H,H)
cursor = bind(u,"LoadCursorW",H,H,P)
set_cursor = bind(u,"SetCursor",H,H)
wait_input = bind(u,"MsgWaitForMultipleObjectsEx",w.DWORD,w.DWORD,P,w.DWORD,w.DWORD,w.DWORD)


class MouseControls:
    def __init__(self, owner, hud):
        self.hud = hud
        self.windows = {}
        self.original = {}
        self.pressed = self.drag = None
        self.geometry = None
        self.callback = Proc(self.handle)
        self.hand = cursor(None,32649)
        try:
            for name in BUTTONS:
                hwnd = create(0x08080088,"STATIC","",0x80000000,0,0,1,1,owner,None,None,None)
                if not hwnd:
                    raise c.WinError(c.get_last_error())
                self.windows[hwnd] = name
                if not set_alpha(hwnd,0,1,2):
                    raise c.WinError(c.get_last_error())
                self.original[hwnd] = subclass(hwnd,-4,self.callback)
                if not self.original[hwnd]:
                    raise c.WinError(c.get_last_error())
        except Exception:
            self.close()
            raise

    def move(self,x,y,scale):
        if self.geometry == (x,y,scale):
            return
        self.geometry = x,y,scale
        for hwnd,name in self.windows.items():
            l,t,r,b = BUTTONS[name]
            position(hwnd,-1,x+round(l*scale),y+round(t*scale),
                     round((r-l)*scale),round((b-t)*scale),0x50)

    def handle(self,hwnd,msg,wp,lp):
        if msg == 0x84:  # WM_NCHITTEST，STATIC 默认返回 HTTRANSPARENT
            return 1  # HTCLIENT，仅按钮窗口接收鼠标
        if msg == 0x21:  # WM_MOUSEACTIVATE
            return 3
        if msg == 0x20:
            set_cursor(self.hand)
            return 1
        if msg == 0x215:  # WM_CAPTURECHANGED
            self.pressed = self.drag = None
        if msg in (0x201,0x203,0x202,0x200) and self.geometry:
            name = self.windows[hwnd]
            scale = self.geometry[2]
            l,t,r,b = BUTTONS[name]
            x = l+c.c_short(lp & 65535).value/scale
            y = t+c.c_short((lp>>16) & 65535).value/scale
            if msg in (0x201,0x203):
                self.pressed = name
                self.origin = x
                capture(hwnd)
            elif self.pressed == name:
                if name=="mode" and 86<=self.origin<=129 and abs(x-self.origin)>4:
                    self.drag = max(0,min(1,(x-96)/23))
                if msg == 0x202:
                    if l<=x<r and t<=y<b:
                        if name=="exit":
                            action = "exit"
                        elif self.drag is not None:
                            action = "auto" if self.drag>=.5 else "simulate"
                        elif 50<=self.origin<86:
                            action = "simulate"
                        elif self.origin>129:
                            action = "auto"
                        else:
                            action = "toggle"
                        if action in ("exit","toggle") or (action=="auto") != self.hud.auto:
                            self.hud.requests.put(action)
                    self.pressed = self.drag = None
                    u.ReleaseCapture()
            return 0
        return call_old(self.original[hwnd],hwnd,msg,wp,lp)

    def close(self):
        for hwnd in self.windows:
            if self.original.get(hwnd):
                subclass(hwnd,-4,self.original[hwnd])
            destroy(hwnd)
        self.windows.clear()


class Overlay:
    def __init__(self, auto):
        self.stop = threading.Event()
        self.requests = SimpleQueue()
        self.auto = auto
        self.controls = None
        self.hwnd = None
        self.update("自动待命" if auto else "模拟模式", "请切回星布谷地", AMBER)
        self.thread = threading.Thread(target=self._run, daemon=True)
        self.thread.start()

    def update(self, title, detail, tint, rect=None):
        x,y,width,height = rect or (0,0,u.GetSystemMetrics(0),u.GetSystemMetrics(1))
        scale = round(min((width*.375-18)/PANEL_W,max(1,min(1.65,height/1080))),3)
        left = x+width-round(PANEL_W*scale)-10
        self.state = ((title,detail,tint),left,y+round(height*.17),scale)

    def command_pending(self):
        return not self.requests.empty()

    def command(self):
        if not self.requests.empty():
            return self.requests.get_nowait()
        return None

    def close(self):
        self.stop.set()
        self.thread.join(1)

    def _run(self):
        # NOACTIVATE | LAYERED | TOOLWINDOW | TRANSPARENT | TOPMOST
        hwnd = create(0x080800A8, "STATIC", "跳舞助手状态", 0x80000000,
                      0,0,1,1,None,None,None,None)
        if not hwnd:
            print("浮窗创建失败", c.get_last_error(), flush=True)
            return
        self.hwnd = hwnd
        dc = memory(None)
        bits, bmp, original = P(), None, None
        last = size = None
        born = changed = time.monotonic()
        try:
            self.controls = buttons = MouseControls(hwnd,self)
            slider = float(self.auto)
            msg = w.MSG()
            while not self.stop.is_set():
                while u.PeekMessageW(c.byref(msg),None,0,0,1):
                    u.TranslateMessage(c.byref(msg))
                    u.DispatchMessageW(c.byref(msg))
                now = time.monotonic()
                state,x,y,scale = self.state
                if state != last:
                    changed = now
                    last = state
                age = now-changed
                goal = buttons.drag if buttons.drag is not None else float(self.auto)
                slider += max(-.25,min(.25,goal-slider))
                img = render(state,scale,now,age,slider,buttons.pressed)
                if size != img.size:
                    if bmp:
                        select(dc,original)
                        delete(bmp)
                    size = img.size
                    header = struct.pack("<IiiHH6I",40,size[0],-size[1],1,32,0,0,0,0,0,0)
                    bmp = dib(dc,header,0,c.byref(bits),None,0)
                    if not bmp or not bits.value:
                        raise c.WinError(c.get_last_error())
                    original = select(dc,bmp)
                pixels = img.convert("RGBa").tobytes("raw","BGRa")
                c.memmove(bits,pixels,len(pixels))
                fade = 1-(1-min(1,(now-born)/.26))**3
                dest = w.POINT(x+round(10*(1-fade)),y)
                blend = (c.c_ubyte*4)(0,0,round(253*fade),1)
                if not present(hwnd,None,c.byref(dest),c.byref(w.SIZE(*size)),dc,
                               c.byref(w.POINT()),0,blend,2):
                    raise c.WinError(c.get_last_error())
                if age == 0:
                    position(hwnd,-1,0,0,0,0,0x53)
                buttons.move(dest.x,dest.y,scale)
                active = buttons.pressed or slider != goal
                delay = .025 if active else 1/25 if age < .35 else 1/12
                wait_input(0,None,max(5,round(1000*(delay-time.monotonic()+now))),0x04FF,4)
        finally:
            if self.controls:
                self.controls.close()
            if bmp:
                select(dc,original)
                delete(bmp)
            free_dc(dc)
            destroy(hwnd)
            self.hwnd = None
