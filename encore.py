"""Performance timing, recording interchange and the end-of-song view."""
from pathlib import Path
from functools import lru_cache
from PIL import Image, ImageDraw
import time, math, os
from songbook import library_position, Canvas, TEAL, CREAM, INK, MUTED, LINE, PAPER, HONEY
import sheets

ROOT=Path(__file__).resolve().parent
PREFIX='录制 · '
HEADER='# RhythmUI take 1'
def save_take(folder,title,events):
    # Capture at key transitions. Round absolute times once to avoid accumulating drift.
    if not events: raise ValueError('没有录到音符')
    folder=Path(folder)
    folder.mkdir(exist_ok=True,parents=True)
    title=''.join(c for c in title if c not in '<>:"/\\|?*' and ord(c)>=32).strip(' .')[:52] or '随心弹'
    origin=events[0][1]
    times=[round((e[1]-origin)*1000) for e in events]
    holds=[max(1,round((e[2]-e[1])*1000)) for e in events]
    gaps=[b-a for a,b in zip(times,times[1:])]+[holds[-1]]
    if min(gaps)<0: raise ValueError('录音时间异常')
    body=''.join('[%d]%s'%(gap,event[0]) for event,gap in zip(events,gaps))
    i=1
    while True:
        name=PREFIX+title+(' (%d)'%i if i>1 else '')
        path=folder/(name+'.txt')
        try:
            with path.open('x',encoding='utf8') as f:
                f.write(HEADER+'\n# holds '+' '.join(map(str,holds))+'\n'+body+'\n')
            return name
        except FileExistsError:
            i+=1

def load(folder):
    rows=[]
    fixes=None
    for sh in sheets.load_folder(folder):
        try:
            if any(not 0<=gap<=86400000 for _,gap in sh["steps"]):
                continue
            with open(sh["path"],encoding="utf-8-sig",errors="ignore") as f:
                tag=f.readline().strip()
                if tag in (HEADER,"# RhythmUI arrangement 1"):
                    sh["recorded"]=tag==HEADER
                    sh["arranged"]=not sh["recorded"]
                    values=f.readline().split()
                    line=f.readline()
                    if sh["arranged"] and sh["name"].startswith("布谷 · ") and line.startswith("["):
                        if fixes is None:
                            import bugu
                            fixes=bugu.legacy_charts(folder)
                        f.seek(0)
                        fixed=bugu.match_legacy(fixes,sh["name"],f.read())
                        if fixed:
                            values=fixed.splitlines()[1].split()
                    if values[:2]==["#","holds"]:
                        sh["holds"]=[int(x) for x in values[2:] if x.isdecimal() and len(x)<=9]
                    if line.startswith("# chords "):
                        sh["chords"]=line.split()[2:]
            rows.append(sh)
        except (OSError,ValueError):
            continue
    return sorted(rows,key=lambda s:not s.get('recorded'))

def remove(a,idx):
    sh=a.sheets[idx]
    path=Path(sh['path'])
    base=Path(a._sheet_dir()).resolve()
    if (path.suffix.lower() != '.txt' or path.is_symlink() or
            path.resolve().parent!=base or path.parent.resolve()!=base):
        raise ValueError('只能移除当前乐谱目录中的曲目')
    archive=base/('已删除录制' if sh.get('recorded') else '已删除乐谱')
    if archive.resolve().parent!=base:
        raise ValueError('删除目录无效')
    archive.mkdir(exist_ok=True)
    path.rename(archive/(str(time.time_ns())+'_'+path.name))
    for key in ['best_percent','sheet_holds','sheet_intervals','sheet_gaps']:
        a.cfg.get(key,{}).pop(sh['name'],None)
    if sh['name'] in a.cfg.get('starred',[]): a.cfg['starred'].remove(sh['name'])
    if a.cfg.get('sheet')==sh['name']: a.cfg['sheet']=''
    a.sheets=load(a._sheet_dir())
    a.sheet_index=-1

def free_play(a):
    import sys
    lib=ROOT/'随心弹'
    if str(lib) not in sys.path: sys.path.append(str(lib))
    os.chdir(lib.parent); os.environ['TCL_LIBRARY']='lib/tcl8.6'
    os.environ['TK_LIBRARY']='lib/tk8.6'
    import piano
    app=piano.App()
    app.run()
    a.sheets=load(a._sheet_dir())
    a.list_scroll=0
    a.sheet_index=-1
    if app.saved:
        a.cfg['sheet']=app.saved
        a.list_scroll=library_position(a,app.saved)
        a._toast('已加入音游 · '+app.saved)

def percent(p,g,m):
    total=p+g+m
    if not total: return 0
    return 10000 if p==total else min(9999,(10000*p+7000*g)//total)

def fmt(bps):
    return ('%.2f'%(bps/100)).rstrip('0').rstrip('.')+'%'

def finish(a):
    name=a.sheets[a.sheet_index]['name']
    a.result=percent(a.perfect,a.great,a.miss)
    best=a.cfg.setdefault('best_percent',{})
    a.new_best=not a.demo and a.result>best.get(name,-1)
    if a.new_best: best[name]=a.result
    a.result_at=time.perf_counter()
    a._enter_list()
    a.notes=[]
    a.panel='result'
    a._btn_rects={}

@lru_cache(maxsize=12)
def sticker(kind,size):
    with Image.open(ROOT/'assets'/(kind+'.png')) as f:
        im=f.convert('RGBA')
    im.thumbnail((size,size),Image.Resampling.LANCZOS)
    return im

def modal(a,frame,font):
    score=a.result
    kind,ink,tint,headline=(
        ('perfect','#704994','#efe4fa','星光满奏') if score>=9000 else
        ('great','#256f64','#dff2e7','节拍正好') if score>=7000 else
        ('miss','#995638','#fbe6d4','再试一次吧'))
    w,h=622,370
    c=Canvas(a,frame,font,w,h)
    name=a.sheets[a.sheet_index]['name']
    elapsed=max(0,time.perf_counter()-a.result_at)
    t=min(1,elapsed/1.15)
    v=1-(1-t)**3
    c.text(32,43,name,21,INK,limit=393)
    c.text(588,43,'自动演奏' if a.demo else '演奏结算',16,MUTED,'right')
    c.box(30,69,562,1,0,LINE)
    c.box(34,86,204,204,102,tint)
    for x,y,r in [(41,110,10),(223,271,8),(213,99,5),(50,264,5)]:
        r*=1+.12*math.sin(6*min(1.4,elapsed)+x)
        c.d.polygon([c.rect(x+dx*r,y+dy*r,0,0)[:2] for dx,dy in [(0,-1),(.27,-.27),(1,0),(.27,.27),(0,1),(-.27,.27),(-1,0),(-.27,-.27)]],fill='#d9a340')
    im=sticker(kind,round(c.s*206))
    cx,cy=c.rect(136,187+10*(1-min(1,elapsed/.34))**2,0,0)[:2]
    frame.alpha_composite(im,(cx-im.width//2,cy-im.height//2))
    c.text(266,109,headline,22,ink)
    if a.new_best:
        c.box(496,94,94,30,15,HONEY)
        c.text(543,109,'个人新高',14,INK,'middle')
    c.text(263,170,fmt(round(score*v)) if t==1 else '%.1f%%'%(int(score*v/10)/10),62,ink,limit=321)
    c.box(266,219,321,17,9,tint)
    extent=321*v*score/10000
    if extent>1: c.box(266,219,extent,17,min(8,extent/2),ink)
    best=a.cfg.get('best_percent',{}).get(name)
    c.text(267,263,'自动演奏不计入个人最佳' if a.demo else '个人最佳   '+fmt(best or 0),16,MUTED)
    a._btn_rects={'back':c.button(33,303,265,44,'返回选曲'),
                  'retry':c.button(319,303,270,44,'重新演奏',True)}

def sustain(frame,art,n,now,approach,label_note):
    # Both cap centres follow the same motion as the centre of a tap note.
    speed=(art.key_y+art.block_w/2)/approach
    head=round(art.key_y-max(0,n['t']-now)*speed)
    tail=round(art.key_y-(n['t']+n['hold']-now)*speed)
    r=max(6,round(art.block_w*.39))
    if head+r<0 or now>=n['t']+n['hold']: return
    x=round(art.lane_cx(n['lane']))
    tail=max(-r-1,min(head,tail))
    active=n['state'] in ('holding','hit')
    d=ImageDraw.Draw(frame)
    border=max(2,round(r*.115))
    d.rounded_rectangle((x-r,tail-r,x+r,head+r),radius=r,
        fill=(87,105,30,210) if active else (83,47,60,180),
        outline=(209,255,176,255) if active else (202,237,248,248),width=border)
    label_note(x,head,str(n.get('src',n['lane'])+1),round(r*.9))
    return x-r-2,tail-r-2,2*r+5,head-tail+2*r+5


def chord_digits(value,lane):
    if lane is None:
        return ''
    return ''.join(d for d in '1234567' if d in value and int(d)!=lane+1)

def expand_chords(sh,notes,mode,map_lane):
    cells=sh.get('chords')
    if not cells:
        return notes
    out=[]
    it=iter(notes)
    for i,(lane,_) in enumerate(sh['steps']):
        if lane is None:
            continue
        head=next(it)
        group={head['lane']:head}
        for digit in chord_digits(cells[i] if i<len(cells) else '',lane):
            src=int(digit)-1
            key=map_lane(src,mode)
            if key in group:
                note=group[key]
                note.setdefault('sources',[note['src']]).append(src)
            else:
                group[key]=dict(head,lane=key,src=src)
                group[key].pop('sources',None)
        out.extend(group.values())
    return out
