"""星布谷地 · 乐谱界面。布局和命中区域共用同一组坐标。"""
import math
import time
from PIL import ImageDraw

INK='#604832'
MUTED='#866e51'
CREAM='#fff9e8'
PAPER='#fffdf6'
LINE='#e8d9b9'
TEAL='#236e63'
MINT='#d8efe0'
HONEY='#ffdf93'
COCOA='#503b2b'

def library_rows(height):
    # 小窗口少放几行，避免为了容纳十首歌把文字和按钮挤得太小。
    return max(4, min(10, int((height * 2 / 3 / .83 - 290) / 46)))


class Canvas:
    def __init__(self, app, frame, font, w, h, right=False):
        self.d=ImageDraw.Draw(frame)
        self.font=font
        # 右侧曲库保持紧凑，编辑器和结算页沿用原比例。
        scale = (app.H * 2 / 3) / (290 + 46 * library_rows(app.H)) if right else max(.83,app.H/864)
        self.s=s=min(scale, (app.W-20)/(w+20), (app.H-20)/(h+20))
        self.x=round(app.W-(w+12)*s) if right else round((app.W-w*s)/2)
        self.y=round((app.H-h*s)/2)
        self.a=app
        self.mouse=app._cursor()
        app._panel_rect=self.rect(0,0,w,h)
        app._btn_rects={}
        self.box(0,5,w,h,27,'#856747')
        self.box(0,0,w,h,27,CREAM,'#f3dfb1',3)
        self.box(7,7,w-14,h-14,21,CREAM,LINE)
    def rect(self,x,y,w,h):
        return tuple(round(a+b*self.s) for a,b in [(self.x,x),(self.y,y),(self.x,x+w),(self.y,y+h)])
    def box(self,x,y,w,h,r,c,edge=None,b=1):
        rect=self.rect(x,y,w,h)
        self.d.rounded_rectangle(rect,round(r*self.s),c,edge,max(1,round(b*self.s)))
        return rect
    def text(self,x,y,t,size=16,color=INK,align='left',limit=None,bold=True):
        t=str(t)
        f=self.font(round(size*self.s),bold)
        if limit and f.getlength(t)>limit*self.s:
            lo,hi=0,len(t)
            while lo<hi:
                mid=(lo+hi+1)//2
                if f.getlength(t[:mid]+'…')<=limit*self.s: lo=mid
                else: hi=mid-1
            t=t[:lo]+'…'
        l,u,r,b=self.d.textbbox((0,0),t,font=f)
        self.d.text((round(self.x+x*self.s-l-(r-l)*{'left':0,'middle':.5,'right':1}[align]),
                     round(self.y+y*self.s-(b+u)/2)),t,font=f,fill=color)
    def button(self,x,y,w,h,label,primary=False):
        hover=self.a._hit(*self.mouse,self.rect(x,y,w,h))
        rect=self.box(x,y,w,h,h/2,('#338578' if hover else TEAL) if primary else (HONEY if hover else '#f3e8ce'))
        self.text(x+w/2,y+h/2,label,16,CREAM if primary else INK,'middle',w-8)
        return rect
    def trash(self,x,y):
        bg='#fad9c8' if self.a._hit(*self.mouse,self.rect(x,y,54,34)) else '#f9e9dc'
        rect=self.box(x,y,54,34,16,bg)
        red='#984f40'
        self.box(x+20,y+12,14,14,3,bg,red,2)
        self.box(x+18,y+9,18,2,1,red)
        self.box(x+24,y+6,6,2,1,red)
        for offset in (24,29):
            self.box(x+offset,y+15,1,7,0,red)
        return rect
    def title(self,name,width):
        self.box(24,21,42,42,21,TEAL)
        for x,y in [(34,47),(47,44)]:
            self.d.ellipse(self.rect(x,y,8,6),HONEY)
            self.box(x+6,y-14,2,17,1,HONEY)
        self.d.polygon([self.rect(x,y,0,0)[:2] for x,y in [(40,33),(55,30),(55,34),(40,37)]],HONEY)
        self.text(78,42,name,24,INK,limit=width)
    def notice(self,w,h):
        a=self.a
        if getattr(a,'status_text','') and time.perf_counter()<a.status_until:
            y=-44 if self.y>48*self.s else 67
            self.box(20,y,w-40,36,18,COCOA)
            self.text(w/2,y+18,a.status_text,15,CREAM,'middle',w-60)

def library_order(a):
    rank={name:i for i,name in enumerate(a.cfg.get('starred',[]))}
    # 只排列显示位置，编辑、删除和演奏仍使用原始索引。
    return sorted(range(len(a.sheets)),key=lambda i:rank.get(a.sheets[i]['name'],len(rank)))

def library_position(a,name):
    return next((pos for pos,i in enumerate(library_order(a)) if a.sheets[i]['name']==name),0)

def draw_star(c,y,active):
    points=[]
    for j in range(10):
        r=5.6 if j%2 else 11.5
        angle=j*math.pi/5
        points.append(c.rect(45+r*math.sin(angle),y+21-r*math.cos(angle),0,0)[:2])
    c.d.polygon(points,fill='#ffca45' if active else CREAM)
    c.d.line(points+[points[0]],fill='#ad6815' if active else '#b69b70',
             width=max(1,round(1.6*c.s)),joint='curve')
    return c.rect(22,y,43,42)

def library(a,frame,font,pick):
    n=len(a.sheets)
    count=min(n,library_rows(a.H))
    top=108 if pick else 214
    w,h=432,top+76+count*46
    c=Canvas(a,frame,font,w,h,True)
    c.title('编辑乐谱' if pick else 'RhythmUI',190)
    a._mode_rect=None
    a._speed_track=None
    a.delete_buttons={}
    if pick:
        c.text(402,42,'点击曲名编辑',15,MUTED,'right')
    else:
        a._mode_rect=c.button(300,24,107,36,'%s 键模式'%a.cfg.get('mode',7))
        for i,(name,label) in enumerate([('online','在线曲库'),('free','随心弹'),('dance','节奏跟跳')]):
            a._btn_rects[name]=c.button(24+i*131,76,122,38,label,i==2)
        speed=a.cfg['scroll_speed']
        c.box(24,125,384,50,16,'#f4edd8')
        c.text(36,150,'全局流速',15)
        for key,x,label in [('slower',105,'−'),('faster',306,'+')]:
            a._btn_rects[key]=c.button(x,135,30,30,label)
        a._speed_track=c.rect(145,132,151,36)
        fill=151*(speed-.5)/4.5
        c.box(145,147,151,6,3,'#d6c9ac')
        if fill>0: c.box(145,147,fill,6,3,TEAL)
        c.box(145+fill-9,141,18,18,9,TEAL)
        c.box(145+fill-5,145,10,10,5,CREAM)
        a._btn_rects['reset_speed']=c.box(341,134,60,32,12,MINT)
        c.text(371,150,'%.1f×'%speed,16,TEAL,'middle')
    c.text(27,top-20,'我的乐谱  ·  %d 首'%n,15,MUTED)
    c.text(400,top-20,'管理曲目' if pick else '点击演奏    /    个人最佳',14,TEAL,'right')
    a.list_scroll=max(0,min(a.list_scroll,n-count))
    a._row_rects,a._row_ids=[],[]
    order=library_order(a)
    for j in range(count):
        i=order[j+a.list_scroll]
        song=a.sheets[i]
        y=top+j*46
        hover=a.hover_item==i
        recent=song['name']==a.cfg.get('sheet')
        rect=c.box(21,y,380,42,15,MINT if hover else ('#fceac0' if recent else PAPER))
        a._row_rects.append(rect)
        a._row_ids.append(i)
        a._btn_rects[f'star_{i}']=draw_star(c,y,song['name'] in a.cfg.get('starred',[]))
        import encore
        best=a.cfg.get("best_percent",{}).get(song['name'])
        recorded=song.get("recorded",False)
        title=song['name'].removeprefix(encore.PREFIX) if recorded else song['name']
        if recorded:
            c.box(66,y+9,43,24,10,'#ece1fa')
            c.text(87,y+21,'录制',13,'#734f8d','middle')
        left=115 if recorded else 72
        pending=getattr(a,"pending_delete",None)==i
        c.text(left,y+21,title,17,INK,limit=(211 if pending else 332 if pick else 252)-left)
        if pending:
            c.text(243,y+21,'删除？',14,'#984f40','middle')
            a._btn_rects['confirm_delete']=c.box(272,y+4,62,34,17,'#f6d6c8')
            c.text(303,y+21,'确定',15,'#903f33','middle')
            a._btn_rects['cancel_delete']=c.button(343,y+4,54,34,'取消',True)
            continue
        if pick:
            a.delete_buttons[i]=c.trash(343,y+4)
        else:
            c.text(337,y+21,encore.fmt(best) if best is not None else '—',15,TEAL if best is not None else MUTED,'right')
            if recorded:
                a.delete_buttons[i]=c.trash(343,y+4)
            else:
                c.d.polygon([c.rect(x,y+v,0,0)[:2] for x,v in [(370,14),(370,28),(381,21)]],TEAL if hover else '#ad8c58')
    a._scroll_bar=None
    if n>count:
        length=count*46-4
        a._scroll_bar=c.box(405,top,9,length,4,LINE)
        th=max(25,length*count/n)
        a._scroll_thumb=c.box(405,top+(length-th)*a.list_scroll/(n-count),9,th,4,TEAL)
    y=h-58
    c.box(26,y-12,380,1,0,LINE)
    buttons=[('import','新建乐谱',146),('back','返回选曲',146)] if pick else [('settings','编辑乐谱',100)]
    if not pick:
        if int(a.cfg.get('mode',7))==7:
            buttons.append(('auto','自动弹 '+('开' if a._auto_play else '关'),109))
        buttons.extend([('collapse','收起',72),('quit','退出',72)])
    x=24
    gap=(384-sum(b[2] for b in buttons))/(len(buttons)-1)
    for key,label,width in buttons:
        a._btn_rects[key]=c.button(x,y,width,38,label,key in ('settings','import') or (key=='auto' and a._auto_play))
        x+=width+gap
    c.notice(w,h)

def editor(a,frame,font):
    w,h=852,620 if a.import_mode else 556
    c=Canvas(a,frame,font,w,h)
    c.title('新建乐谱' if a.import_mode else a.sheets[a.settings_index]['name'],510)
    a._btn_rects_new=None
    n=len(a.edit_notes)
    a._max_scroll=max(0,n-8)
    first=a.h_scroll=max(0,min(a._max_scroll,int(a.h_scroll)))
    end=min(n,first+8)
    c.text(822,42,('%d – %d  /  %d 拍'%(first+1,end,n)) if n else '空白乐谱',16,MUTED,'right')
    c.text(29,85,'和弦可留空，选中的音与主音一起按下和松开。持续和间隔的单位为毫秒。',15,MUTED,bold=False)
    c.box(24,106,804,213,17,'#f5ecd5')
    for j,t in enumerate(('音符','和弦','持续','间隔')):
        c.text(61,[139,183,227,285][j],t,16,MUTED,'middle')
    a._cells={}
    active=a.sel_cell
    def timing(i,field,x,y):
        key=(i,field)
        on=active==key
        a._cells[key]=c.box(x-37,y-17,74,34,10,HONEY if on else PAPER,TEAL if on else LINE,2 if on else 1)
        value=a.ms_text if on and a.ms_text else int(a.edit_notes[i][field])
        c.text(x,y,value,17,INK if field=='hold' else TEAL,'middle',67)
    for j in range(end-first):
        i=first+j
        item=a.edit_notes[i]
        x=141+90*j
        silent=item['lane'] is None
        marked=active and (i==active[0] or (active[1]=='gap' and i==active[0]+1))
        c.box(x-37,120,74,38,12,HONEY if marked else (LINE if silent else MINT))
        c.text(x-24,139,i+1,11,MUTED,'middle',29)
        c.text(x,139,'休' if silent else item['lane']+1,21,TEAL,'middle')
        if silent:
            c.text(x,183,'—',15,MUTED,'middle')
        else:
            key=(i,'chord')
            on=active==key
            digits=''.join(sorted(item.get('chord','')))
            a._cells[key]=c.box(x-37,166,74,34,10,HONEY if on else ('#eae4f8' if digits else PAPER),TEAL if on else LINE,2 if on else 1)
            c.text(x,183,(' '.join(digits) if len(digits)<=3 else digits) or '＋',16 if digits else 18,'#694992' if digits else '#998663','middle',68)
        if silent: c.text(x,227,'—',15,MUTED,'middle')
        else: timing(i,'hold',x,227)
        if i+1<end:
            c.d.line([c.rect(x,249,0,0)[:2],c.rect(x,256,0,0)[:2],c.rect(x+90,256,0,0)[:2],c.rect(x+90,249,0,0)[:2]],fill='#b9a681',width=max(1,round(c.s)))
            c.box(x+44,256,2,12,0,'#b9a681')
            timing(i,'gap',x+45,285)
    if not n:
        c.text(450,230,'点击下方简谱输入数字，或粘贴简谱',18,MUTED,'middle')
    c.text(28,342,'数字简谱',17)
    c.text(125,342,'0 为空拍，点击定位，方向键移动光标',15,MUTED,bold=False)
    a._btn_rects['paste']=c.button(739,326,86,32,'粘贴')
    focused=a.edit_focus=='digits'
    a._digits_rect=c.box(96,365,720,42,11,PAPER,TEAL if focused else LINE,2)
    a._digit_centres=[c.rect(141+90*j,386,0,0)[0] for j in range(end-first)]
    c.text(60,386,'简谱',16,MUTED,'middle')
    for j,digit in enumerate(a.edit_digits[first:end]):
        c.text(141+90*j,386,digit,21,TEAL if digit!='0' else MUTED,'middle')
    caret=getattr(a,'caret',0)
    if focused and first<=caret<=end:
        cx=min(812,max(100,96+(caret-first)*90))
        c.box(cx-1,373,2,26,1,TEAL)
    a._h_track=c.rect(96,409,720,23)
    c.box(96,416,720,9,5,LINE)
    width=max(36,720*8/max(8,n))
    pos=96+(720-width)*first/max(1,n-8)
    a._h_thumb=c.rect(pos,409,width,23)
    c.box(pos,414,width,13,6,TEAL if n>8 else '#cab694')
    a._pad={}
    if a.sel_cell and a.sel_cell[1]=='chord':
        item=a.edit_notes[a.sel_cell[0]]
        c.text(25,452,'多选',15,MUTED)
        for j,d in enumerate('1234567'):
            x=78+74*j
            if int(d)==item['lane']+1:
                c.box(x,434,66,36,17,LINE)
                c.text(x+33,452,d+' 主音',13,MUTED,'middle')
            else:
                a._pad[d]=c.button(x,434,66,36,d,d in item.get('chord',''))
        a._pad['clear']=c.button(608,434,96,36,'清空')
        a._pad['ok']=c.button(716,434,110,36,'确定',True)
    elif a.sel_cell:
        for j,k in enumerate(list('0123456789')+['bs','ok']):
            a._pad[k]=c.button(24+67*j,434,63,36,{'ok':'确定','bs':'退格'}.get(k,k),k=='ok')
    else:
        c.text(28,452,'滚轮或拖条同步翻谱。粘贴会替换整段简谱。',15,MUTED,bold=False)
    if not a.import_mode:
        a._btn_rects['calib']=c.button(24,493,155,40,'保存并校准判定')
    if a.import_mode:
        c.box(24,481,804,70,14,MINT)
        a._btn_rects['songfile']=c.button(35,496,165,40,'打开 songs.txt',True)
        c.text(216,502,'另一种方法：打开随心弹曲库，另起一行粘贴「歌名 = 数字简谱」并保存。',15,INK,limit=604)
        c.text(216,529,'进入随心弹，点击「重读」后选歌，点击「开始录制」，结束时确认导入音游。',15,TEAL,limit=604,bold=False)
    a._btn_rects['cancel']=c.button(554,h-63,112,40,'取消')
    a._btn_rects['save']=c.button(678,h-63,150,40,'保存并返回',True)
    c.notice(w,h)


