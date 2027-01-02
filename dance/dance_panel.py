"""RhythmUI 风格的状态面板，独立于抓屏和发键。"""
import math
import os
import re
from functools import lru_cache
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont, ImageFilter

W, H = 306, 148
GREEN, BLUE, AMBER, RED = 0xACED67, 0xFFCB79, 0x65CDFF, 0x8882FF
INK, SOFT, TEAL, GOLD = "#624832", "#886947", "#1D7065", "#FFE495"
BADGES = {
    GREEN: (TEAL, "#FFF9DE"), BLUE: ("#DAEEE7", "#21695F"),
    AMBER: ("#FBE7BA", "#85531F"), RED: ("#FADBD0", "#A43B32"),
}
TURNS = re.compile(r"(\S+)\s+([↑←→]+)\s+(已发|模拟) (\d+)/(\d+)")
FONT_DIR = Path(os.environ.get("WINDIR", "C:/Windows")) / "Fonts"


@lru_cache(maxsize=32)
def font(px):
    for name in ("msyhbd.ttc", "msyh.ttc", "simhei.ttf", "simsun.ttc"):
        try:
            return ImageFont.truetype(str(FONT_DIR/name), px)
        except OSError:
            continue
    return ImageFont.load_default(size=px)


class Canvas:
    def __init__(self, width, height, scale):
        self.scale = scale
        self.image = Image.new("RGBA", (round(width*scale), round(height*scale)))
        self.draw = ImageDraw.Draw(self.image)

    def xy(self,*args):
        return tuple(round(x*self.scale) for x in args)

    def box(self, rect, radius, fill, border=None, line=1):
        self.draw.rounded_rectangle(self.xy(*rect), round(radius*self.scale), fill,
                                    border, max(1, round(line*self.scale)))

    def text(self, x,y,label,size,fill,limit,center=False):
        px = round(size*self.scale)
        while px > round(10*self.scale) and font(px).getlength(label)>limit*self.scale:
            px -= 1
        face = font(px)
        if face.getlength(label)>limit*self.scale:
            while label and face.getlength(label+"…")>limit*self.scale:
                label = label[:-1]
            label += "…"
        l,t,r,b = face.getbbox(label)
        x,y = self.xy(x,y)
        self.draw.text((x-(r+l)//2 if center else x-l, y-(t+b)//2),label,font=face,fill=fill)


def fit(img,scale):
    size = tuple(round(n*scale/3) for n in img.size)
    return img.resize(size,Image.Resampling.LANCZOS)


@lru_cache(maxsize=1)
def frame_base():
    c = Canvas(W,H,3)
    c.box((5,8,301,144),23,"#50342075")
    c.image = c.image.filter(ImageFilter.GaussianBlur(5))
    c.draw = ImageDraw.Draw(c.image)
    c.box((4,6,302,144),23,"#916E46")
    c.box((4,3,302,141),23,"#FFF9E9","#F5DEAD",2)
    c.box((8,7,298,137),19,None,"#EBD2A2",.65)
    c.box((17,15,50,48),17,TEAL)
    return c.image


@lru_cache(maxsize=20)
def card(scale,heading,badge,tint,caption,playing):
    c = Canvas(1,1,3)
    c.image = frame_base().copy()
    c.draw = ImageDraw.Draw(c.image)
    c.text(59,31,heading,19,INK,128)
    bg,fg = BADGES[tint]
    badge_width = max(76,min(117,round(font(36).getlength(badge)/3+32)))
    left = 287-badge_width
    c.box((left,18,287,44),13,bg)
    c.box((left+10,28,left+16,34),3,GOLD if tint==GREEN else fg)
    c.text((left+287)/2+7,31,badge,12,fg,badge_width-24,True)
    c.box((16,54,290,96),14,"#FAEBC7" if not playing else "#F6EACF")
    if playing:
        c.box((220,63,221,87),.5,"#DDC8A1")
    elif caption:
        c.text(153,75,caption,16,"#A43B32" if tint==RED else INK,254,True)
    return fit(c.image,scale)


@lru_cache(maxsize=48)
def count_label(scale,counter):
    c = Canvas(64,24,3)
    c.text(32,12,counter,14,TEAL,59,True)
    return fit(c.image,scale)


@lru_cache(maxsize=16)
def note(scale):
    c = Canvas(26,26,3)
    c.draw.polygon(c.xy(7,7,21,4,21,8,7,11),GOLD)
    for x,y in [(8,19),(20,16)]:
        c.box((x-1,y-11,x+1,y),1,GOLD)
        c.draw.ellipse(c.xy(x-6,y-2.7,x+1,y+3),GOLD)
    return fit(c.image,scale)


@lru_cache(maxsize=96)
def arrow(scale,key,kind):
    c=Canvas(36,36,3)
    bg,shadow,fg = {
        "done":(TEAL,"#15574D","#FFF7D8"),
        "next":("#FFDC83","#CE9842","#754519"),
        "future":("#FFFDF5","#E5D5B4","#9D805A"),
        "mock":("#CDE8DF","#9FC9BC",TEAL),
    }[kind]
    c.box((2,3,34,35),10,shadow)
    c.box((2,1,34,33),10,bg)
    points = [(18,7),(28,17),(24,21),(21,18),(21,27),(15,27),(15,18),(12,21),(8,17)]
    if key=="←":
        points = [(y+1,35-x) for x,y in points]
    elif key=="→":
        points = [(35-y,x-1) for x,y in points]
    c.draw.polygon([c.xy(*p) for p in points],fg)
    return fit(c.image,scale)


# 与鼠标窗口共用逻辑坐标。
BUTTONS = {"mode": (17,101,171,132), "exit": (213,101,289,132)}


@lru_cache(maxsize=64)
def controls(scale, step, pressed):
    c = Canvas(W,34,3)
    pos = step / 8
    auto = pos >= .5
    for name,(x,top,right,bottom) in BUTTONS.items():
        y = 2 if name == pressed else 0
        c.box((x,3,right,31),14,"#D3BA90")
        c.box((x,y,right,28+y),14,"#F2D59D" if name == pressed else "#F5E8CC")
        c.box((x+7,y+5,x+31,y+23),6,"#FFF9EB")
        c.text(x+19,14+y, "F8" if name=="mode" else "F9",11,INK,22,True)
        if name=="mode":
            c.text(67,14+y,"模拟",13,SOFT if auto else TEAL,28,True)
            c.text(148,14+y,"自动",13,TEAL if auto else SOFT,28,True)
            c.box((86,4+y,129,24+y),10,TEAL if auto else "#A78963")
            left=88+23*pos
            c.box((left,6+y,left+16,22+y),8,"#FFFAE9")
        else:
            c.text(265,14+y,"返回",13,INK,32,True)
    return fit(c.image,scale)


def render(state, scale, now, age, slider=None, pressed=None):
    title, detail, tint = state
    match = TURNS.fullmatch(detail)
    linked = title.startswith("已连接")
    badge = title.replace("已连接 · ","")
    heading,caption,counter = "节奏跟跳",detail,""
    if linked:
        # 特殊状态的色彩用于正文，模式标识一直显示真实的开关状态。
        badge = "已连接 · 自动" if "自动开启" in title else "模拟不按键"
        if tint==BLUE and "自动开启" in title:
            tint=GREEN
    if "失败" in detail or "权限不足" in title:
        tint=RED
    if match:
        mode,seq,verb,num,total = match.groups()
        index = int(num)
        heading = {"跟跳":"正在跟跳","等首拍":"等待首拍"}.get(mode,mode)
        counter = f"{verb} {num}/{total}"
        caption = ""
    elif detail.startswith("正在记忆"):
        heading,caption = "记忆动作","观察兔子的示范"
    elif detail.startswith("停止本轮"):
        heading,caption = "本轮暂停",detail[5:]
    elif not linked and title in ("权限不足 · 未发键","画面未更新","抓屏过暗"):
        heading = "请检查游戏"
    panel = card(scale,heading,badge,tint,caption,bool(counter)).copy()
    def xy(x,y):
        return round(x*scale),round(y*scale)
    # 只在方向格弹起时共用同一条曲线。等待、记忆、切换模式时音符静止。
    bounce = math.sin(math.pi*age/.26) if match and index > 0 and 0 < age < .26 else 0
    panel.alpha_composite(note(scale),xy(20.5,18-2.5*bounce))
    d=ImageDraw.Draw(panel)
    if match:
        panel.alpha_composite(count_label(scale,counter),xy(222,63))
        # 超长序列只滚动显示当前附近的五个动作。
        n=min(5,len(seq))
        start=max(0,min(len(seq)-n,index-3))
        for j,key in enumerate(seq[start:start+n]):
            i=start+j
            kind = ("done" if verb=="已发" else "mock") if i<index else "next" if i==index else "future"
            x=118+(j-(n-1)/2)*38
            lift=4*bounce if i==index-1 else 1.2*math.sin(now*5) if i==index else 0
            panel.alpha_composite(arrow(scale,key,kind),xy(x-18,57-lift))
            if i==index-1 and 0<age<.32:
                f=age/.32
                for sign in (-1,1):
                    cx,cy=x+sign*(10+8*f),63-12*f
                    size=4*math.sin(math.pi*f)
                    d.polygon([xy(cx+dx*size,cy+dy*size) for dx,dy in
                               [(0,-1.4),(.32,-.32),(1,0),(.32,.32),(0,1.4),(-.32,.32),(-1,0),(-.32,-.32)]],"#E9AB39")
    if slider is None:
        slider = int("自动" in title or "权限不足" in title)
    panel.alpha_composite(controls(scale, round(slider*8), pressed),xy(0,101))
    # 装饰音柱仅表示程序工作中，不作节拍提示。
    for i in range(7):
        x=176+i*5
        h=3+(1-abs(3-i)/5)*(5+4*math.sin(now*4-i*1.25)+5*bounce) if linked else 3
        d.rounded_rectangle((*xy(x,115-h/2),*xy(x+2.5,115+h/2)),max(1,round(scale*1.2)),
                            TEAL if linked and i%3 else "#DCAA56")
    return panel
