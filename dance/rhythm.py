from dataclasses import dataclass
from statistics import median


@dataclass(frozen=True)
class Beat:
    time: float
    key: str


def spread(row):
    # 向上举的过渡帧里，左右两手短暂同时处于侧举范围。
    xs = [x for a, x, y, w, h in row if a > 280 and 150 < y < 216 and 40 < x < 335]
    return bool(xs) and min(xs) < 110 and max(xs) > 270


def marker(row):
    """只在动作靠近顶点时亮起。侧举同时看横纵位移，上举看手臂收拢。"""
    if spread(row):
        return None
    keys = set()
    for a, x, y, w, h in row:
        if a >= 440 and w >= 22 and 174 <= y <= 213:
            # 高亮手部到达顶点时，允许质心受压缩影响偏移约一个像素。
            near_left = a >= 800 and w >= 32 and 72 <= x <= 90 and y <= 188
            # 连续左的回落只有约三像素。仅在手部亮块大而清楚时收紧边缘。
            retreat = a >= 800 and w >= 32 and x < 80 and y >= 188.8
            if not retreat and 67 < x < 94 and y - x <= (112.5 if near_left else 111):
                keys.add("A")
            if 285 < x < 313 and y >= 186 and x + y <= 502:
                keys.add("D")
        if a >= 205 and 240 <= x <= 258 and 150 < y < 181 and w >= 14:
            keys.add("W")
    return next(iter(keys)) if len(keys) == 1 else None


def left_pose(row):
    # 仅记录归一化画面里左手亮块的位置等级，不存截图。
    for area,x,y,width,_ in row:
        if area >= 800 and width >= 32 and 75 <= x <= 87:
            if x >= 82 and 185 <= y <= 188.4:
                return "high"
            if x <= 80.2 and 188.5 <= y <= 192:
                return "dip"
    return None


def left_returns(samples, poses):
    """短回落只有两三帧时，同时要求前后稳定高点和连续回落证据。"""
    returns = set()
    for i,(t,k) in enumerate(samples):
        if k != "A" or not i or poses.get(t) == "dip":
            continue
        j = i
        while j and poses.get(samples[j-1][0]) == "dip":
            j -= 1
        if i-j < 2 or j == 0:
            continue
        start = samples[j][0]
        if not (.010 <= samples[i-1][0]-start and t-start <= .075):
            continue
        if any(key not in (None,"A") for _,key in samples[j:i]):
            continue
        before = [u for u,key in samples[max(0,j-18):j]
                  if key=="A" and start-u <= .165 and poses.get(u)=="high"]
        after = [u for u,key in samples[i:i+14]
                 if key=="A" and u-t <= .125 and poses.get(u)=="high"]
        if (len(before)>=2 and len(after)>=2 and after[-1]-t >= .050
                and before[-1]-before[0]>=.010 and after[-1]-after[0]>=.010
                and samples[j-1][1]=="A" and t-samples[j-1][0] <= .085):
            returns.add(t)
    return returns


def decode(samples, rejected=None, rise=None, returns=None):
    """相邻帧合成一次点动，容许个别压缩坏帧。"""
    groups = []
    blanks = 0
    for t, k in samples:
        if not k:
            blanks += 1
            continue
        pause = t - groups[-1][-1].time if groups else 0
        # 连续多帧离开顶点再返回是点动，单帧缺失仍按图像抖动处理。
        split = pause > .085 or (groups and blanks >= 2 and pause >= .050
                                 and t - groups[-1][0].time >= .160)
        if (not split and returns and t in returns and groups and groups[-1][0].key == "A"
                and .160 <= t-groups[-1][0].time < .300):
            split = True
        blanks = 0
        if not groups or groups[-1][0].key != k or split:
            groups.append([])
        groups[-1].append(Beat(t, k))
    beats = []
    for pos, group in enumerate(groups):
        first = group[0]
        brief = len(group) < 3 or group[-1].time - first.time < 0.030
        # 首个侧举可由连续上升帧和两帧顶点共同证实，时间仍以顶点为准。
        if (not beats and rise and rise[1] == first.key
                and 0 < first.time - rise[0] <= .055
                and len(group) >= 2 and group[-1].time - first.time >= .015
                and group[-1].time - rise[0] >= .045):
            brief = False
        # 侧举转上举时同侧手可能短暂二次穿过识别区。
        if beats and first.key == beats[-1].key != "W" and pos+1 < len(groups):
            following = groups[pos+1]
            if (following[0].key == "W" and following[0].time - first.time < .090
                    and following[-1].time - following[0].time >= .080):
                brief = True
        close = beats and first.time - beats[-1].time < 0.155
        # 两个不同姿势的识别区间可能靠得比真实按键间距更近。
        # 仅保留持续稳定的第二个方向，单帧换招和同向抖动仍然过滤。
        if (close and first.key != beats[-1].key
                and first.time - beats[-1].time >= .095
                and len(group) >= 4 and group[-1].time - first.time >= .080):
            close = False
        if brief or close:
            if rejected is not None:
                rejected.append((first, len(group), "短" if brief else "密"))
            continue
        beats.append(first)
    return beats


def approach(row, key):
    # 只为已经排定的动作检查起势，不能凭此新增按键。
    if spread(row):
        return False
    for a, x, y, w, h in row:
        if key == "W" and a >= 200 and 236 <= x <= 277 and 150 < y < 181 and w >= 14:
            return True
        if a < 430 or w < 21:
            continue
        if key == "D" and 285 < x < 320 and 185 <= y < 215:
            return True
        if key == "A" and 55 < x < 95 and 178 <= y < 209:
            return True
    return False


def opening_delay(plan, memo, go):
    """从首轮示范估算跟跳字幕到首个动作标志的时间。"""
    if len(plan) < 2:
        return None
    gaps = [b.time-a.time for a,b in zip(plan, plan[1:])]
    head = plan[0].time - memo
    span = go - memo
    if len(plan) == 2:
        # 两拍没有第二段间隔可供比较。用两次字幕之间的整段时长
        # 分别核对两个动作位置，沿用示范的真实间隔，不新增动作。
        step = span / 8
        if not .20 <= step <= .40:
            return None
        second = round((plan[1].time - memo - .065) / step)
        if (3 <= second <= 6
                and abs(head - 2*step - .065) <= .055
                and abs(plan[1].time - memo - second*step - .065) <= .055
                and abs(gaps[0] - (second-2)*step) <= .060):
            return min(head, 2*step + .065)
        return None
    if len(plan) == 4:
        # 开场倒计时占去一个小拍。用整段时长估拍长，再用实际间距核验。
        tick = span / 7
        if (.30 <= tick <= .46 and abs(head-tick-.070) <= .080
                and abs(gaps[0]-2*tick) <= .075
                and min(abs(gaps[1]-tick), abs(gaps[1]-2*tick)) <= .080
                and abs(gaps[2]-tick) <= .080):
            return 2*tick + .065
    # 无额外倒计时的首轮或重新同步轮。用完整示范的时长检验
    # 首拍及每个间隔，不要求各拍等距，不补造未观察到的动作。
    # 快速三拍的间隔可以是短、长。按示范内的位置核对，避免把
    # 方向转换带来的单帧偏差累加到首拍。
    eighth = span / 8
    if (len(plan) == 3 and .20 <= eighth <= .30
            and all(abs(beat.time - memo - n*eighth - .065) <= .065
                    for beat,n in zip(plan,(2,3,5)))):
        return min(head, 2*eighth+.075)
    step = span / 16
    # 较快的开场按每个动作在整段示范中的位置校验。相邻动作的
    # 动画误差可能相反，逐个间隔取差会把误差放大。
    if .10 <= step < .14 and len(plan) in (3, 4):
        positions = [(b.time - memo - .065) / step for b in plan]
        slots = [round(pos) for pos in positions]
        if (slots[0] == 4 and slots[-1] <= 13
                and all(2 <= b-a <= 5 for a,b in zip(slots,slots[1:]))
                and all(abs(pos-slot)*step <= min(.050, .40*step)
                        for pos,slot in zip(positions,slots))):
            return min(head, span/4 + .065)
    if (len(plan) in (3, 4) and .14 <= step <= .22
            and abs(head - span/4 - .065) <= .050
            and all(2 <= round(g/step) <= 5
                    and abs(g - round(g/step)*step) <= .045 for g in gaps)
            and go - plan[-1].time >= 1.5*step):
        return head
    # 三个动作分别落在五等分的第 2、3、4 格。两次举手间隔短，
    # 用整段示范定格长，避免首尾动画偏差被外推放大。
    if len(plan) == 3:
        tick = span / 5
        offsets = [beat.time - memo - i*tick for i,beat in enumerate(plan,2)]
        if (.30 <= tick <= .85 and min(gaps) >= .270
                and all(abs(err) <= .075 for err in offsets)
                and all(abs(gap-tick) <= .100 for gap in gaps)):
            return head
    unit = median(gaps)
    tail = go - plan[-1].time
    if (.30 <= unit <= .85 and max(gaps)-min(gaps) <= .050
            and abs(tail-unit) <= .050 and abs(head-2*unit) <= .085):
        return head
    # 三次等距动作，首尾各留一拍。
    if (len(plan) == 3 and .40 <= unit <= .70 and abs(head-span/4-.070) <= .060
            and all(abs(gap-span/4) <= .055 for gap in gaps)):
        return head
    return None


def long_intro_delay(plan, memo, go):
    """长前奏可能在示范字幕前误触发记忆，从换轮时刻反推有效示范起点。"""
    if len(plan) != 4 or plan[0].time - memo < 2.2:
        return None
    # 快速四拍首个标志在第 4 格后约 65ms，至换轮余下 12 格。
    # 先由首拍和换轮估算格长，再用其余三拍独立核对，不假定方向或等距。
    step = (go - plan[0].time + .065) / 12
    if not .10 <= step < .14:
        return None
    start = go - 16 * step
    if start - memo < 1.5 or go - plan[-1].time < 2 * step:
        return None
    for a,b in zip(plan,plan[1:]):
        gap = b.time - a.time
        if abs(gap - round(gap / step) * step) > .050:
            return None
    return opening_delay(plan, start, go)


class Player:
    """同一个时钟驱动录像模拟和实际抓屏。所有时间单位为秒。"""

    WARMUP = .220
    MAX_GAP = .095

    def __init__(self, log=print, audit=False):
        self.capture_credit = 0.0
        self.verified_lead = 0.0
        self.audit = audit
        self.log = log
        self.ready = False
        self.quiet = None
        self.phase = ""
        self.start = self.last = self.last_signal = -100
        self.prev_go = None
        self.periods = []
        self.recheck = None
        self.samples = []
        self.plan = []
        self.shift = None
        self.candidate = ""
        self.last_hit = -100
        self.last_marker = None
        self.index = 0
        self.observed = []
        self.left_poses = {}
        self.turns = []
        self.tail_candidate = None

    def cancel(self, reason):
        if self.index < len(self.plan):
            self.log(f"停止本轮 {reason}")
        self.index = len(self.plan)

    def report_observed(self):
        if self.phase != "G" or not self.observed or self.reported:
            return
        self.reported = True
        observed = decode(self.observed)
        self.log("跟跳画面复读(ms) " + " ".join(
            f"{b.key}@{(b.time-self.start)*1000:.0f}" for b in observed))

        if [b.key for b in observed] != [b.key for b in self.plan] and self.left_poses:
            trace = " ".join(f"{(u-self.memo)*1000:.0f}{'高' if pose=='high' else '落'}"
                             for u,pose in self.left_poses.items())
            self.log("示范与复读不一致 · 左手轨迹(ms) " + trace)

    def switch(self, p, t):
        self.report_observed()
        self.cancel("已换轮")
        self.tail_candidate = None
        self.phase, self.start = p, t
        self.reported = False
        self.plan = []
        self.index = 0
        self.last_marker = None
        self.shift = None
        self.verify = None
        self.prediction = False
        self.opening = False
        self.corrections = []
        self.confirmed = -1
        self.anchor_released = False
        if p == "M":
            self.rise = None
            self.left_poses = {}
            self.memo = t
            self.samples = []
            self.log(f"{t:.3f} 记忆")
            return
        self.observed = []
        recheck, self.recheck = self.recheck, None
        if not self.samples:
            return
        span = t - self.memo
        rejected = []
        returns = left_returns(self.samples, self.left_poses)
        self.plan = decode(self.samples, rejected, self.rise, returns)
        self.log("示范入选(ms) " + " ".join(
            f"{b.key}@{(b.time-self.memo)*1000:.0f}" for b in self.plan))
        if rejected:
            self.log("示范过滤(ms) " + " ".join(
                f"{b.key}@{(b.time-self.memo)*1000:.0f}/{n}帧{reason}"
                for b, n, reason in rejected))
        # 示范帧不足时仍可看图跟随，不提前发送证据不足的动作。
        self.strong = [
            sum(k == b.key and 0 <= t - b.time <= .125
                for t, k in self.samples) >= 3
            and any(k == b.key and .050 <= t - b.time <= .135
                    for t, k in self.samples)
            for b in self.plan
        ]
        # 只把示范中有明确收手、再次举起的紧密同向拍记作已证实连拍。
        self.repeats = set()
        self.left_pairs = set()
        self.wait_release = False
        for i in range(1, len(self.plan)):
            a, b = self.plan[i-1:i+1]
            if (a.key == b.key and .160 <= b.time-a.time < .300
                    and self.strong[i-1] and self.strong[i]):
                between = [k for t,k in self.samples if a.time < t < b.time]
                returned = a.key == "A" and b.time in returns
                if all(k in (None, a.key) for k in between) and (between[-2:] == [None, None] or returned):
                    self.repeats.add(i)
                    if returned:
                        self.left_pairs.add(i)
                        self.log(f"连续左回落核实 {(b.time-a.time)*1000:.0f}ms")
        self.samples = []
        if not self.plan or not 1.3 < span < 7:
            self.plan = []
            return
        # 上轮动作未核实，旧计划已经丢弃。仅用相邻两段字幕重新核验周期。
        if recheck and len(self.plan) >= 2 and all(self.strong):
            previous, period = recheck
            followed = self.memo - previous
            if max(abs(followed-period),abs(span-period),abs(followed-span)) <= .040:
                self.prev_go = previous
                self.periods = [period]
                self.log(f"新轮周期核实 跟跳{followed:.3f}s 示范{span:.3f}s，恢复预测")
        # 连续两次“一起跳”的间距包含完整的示范及跟跳。
        # 首轮有额外倒计时，不能直接把换字间距当作回放偏移。
        if self.prev_go is not None:
            half = (t - self.prev_go) * 0.5
            if abs(half - span) < 0.080:
                self.periods = (self.periods + [half])[-4:]
                self.shift = median(self.periods)
                if abs(self.shift - half) > 0.055:
                    self.periods = [half]
                    self.shift = None
            else:
                self.periods = []
        # 同一次启动可以接连玩多局，长时间空档后重新测首轮。
        opening = self.prev_go is None or t-self.prev_go > 15
        if opening and len(self.plan) >= 2 and all(self.strong):
            delay = opening_delay(self.plan, self.memo, t)
            if delay is None and not any(b.time < self.plan[0].time for b,_,_ in rejected):
                delay = long_intro_delay(self.plan, self.memo, t)
                if delay is not None:
                    extra = self.plan[0].time - self.memo - delay
                    self.log(f"首轮长前奏 已扣除约 {extra*1000:.0f}ms")
            if delay is not None:
                self.shift = t + delay - self.plan[0].time
                self.opening = True
                self.log(f"首轮预测 字幕到首个动作约 {delay*1000:.0f}ms")
        if self.shift is None:
            self.log(f"等待同步 示范{span:.3f}s 上轮{self.prev_go} 强标志{self.strong}")
        # 字幕可能在示范末拍还未举完时切换。只保留紧邻切换的短上举，
        # 且必须在有可靠周期、前面动作已成组时才能继续核实。
        if self.shift is not None and not opening and len(self.plan) >= 2 and rejected:
            last, count, reason = rejected[-1]
            if (last.key == "W" and reason == "短" and count >= 3
                    and 0 < t-last.time <= .080
                    and self.plan[-1].key != last.key
                    and last.time-self.plan[-1].time >= .300):
                self.tail_candidate = last
                self.tail_seen = None
        self.prediction = self.shift is not None
        self.prev_go = t
        if self.audit:
            self.turns.append((self.plan, self.observed, []))
        self.log(
            f"{t:.3f} 跟跳 "
            + "".join(b.key for b in self.plan)
            + (f"  偏移 {self.shift:.3f}s" if self.shift else "  等待首拍同步")
        )

    def forecast(self, t, k, beat):
        # 相邻轮次提供周期，跟跳标志只小幅修正后续时间，避免单帧抖动累积。
        base = beat.time + self.shift
        correction = median(self.corrections) if self.corrections else 0
        target = base + max(-.015, min(.015, correction * .25))
        gap = beat.time - self.plan[self.index - 1].time if self.index else 1
        # 快速换向时，等上一拍验证完成再执行，并预留按键间距。
        quick = gap < .300 and self.confirmed == self.index - 1
        lead = max(.095, min(.140, gap * .53)) if quick else min(.140, gap * .35)
        if self.index in self.repeats:
            lead = min(.110, lead)
        # 只调整普通预测拍的起始门槛。提前区间必须空场，不能提前判冲突。
        credit = self.capture_credit if (k is None and gap >= .300
                  and self.index not in self.repeats) else 0.0
        if t < target - lead - credit:
            self.last_marker = k
            return
        # 即使掉一帧也必须在预计标志前完成，保留抓屏和输入耗时。
        if t > target - .060:
            self.cancel("错过计划，不补按")
            return
        # 已核实上一拍且计划换向时，窗口内首次看到目标方向即为起势。
        # 仍要求后续画面确认，不能用旧姿势确认同向连拍。
        entering = (self.index > 0 and self.confirmed == self.index-1
                    and k == beat.key and k != self.plan[self.index-1].key
                    and self.last_marker != k)
        if k is not None and not entering:
            # 上一拍尚未收回时等到窗口截止，不盲按第二次。
            if not self.index or k != self.plan[self.index - 1].key:
                self.cancel("预计起势前出现其他动作")
                return
            # 上一拍已按时核实，且示范中有清晰的二次起势，才允许同向提前。
            if not quick or (k == beat.key and self.index not in self.repeats):
                return
        if t - self.last_hit < .155:
            return
        self.wait_release = k == beat.key and not entering
        self.dip_at = None
        self.dip_confirmed = False
        self.early_entry = entering
        self.verify = beat
        self.seen_at = None
        return self.emit(t, beat, target)

    def emit(self, t, beat, target):
        # 只给当前这一次预测传递余量，首拍和靠画面起势的按键不放宽。
        verified = self.verify is beat and self.index > 0 and self.confirmed == self.index - 1
        self.verified_lead = target - t if verified else 0.0
        self.last_hit = t
        self.index += 1
        if self.audit:
            self.turns[-1][2].append(Beat(t, beat.key))
        method = "预测" if self.verify is not None else "起势"
        self.log(f"{t:.3f} {beat.key}  相对预计位置 {(t-target)*1000:+.0f}ms {method}")
        return beat.key

    def confirm_tail(self, t, key):
        beat = self.tail_candidate
        if t-self.start > .080 or key != beat.key or self.index:
            self.tail_candidate = None
            return
        if self.tail_seen is None:
            self.tail_seen = t
        elif t-self.tail_seen >= .012 and t-beat.time >= .050:
            self.plan.append(beat)
            self.strong.append(True)
            self.tail_candidate = None
            self.log("示范末拍跨字幕核实 " + beat.key)

    def _wait_for_left_pair_end(self, error):
        """两次左均已发出。仅在示范确有两次起势时，允许用整组收手核验下一次换向。"""
        i = self.index
        if (not self.wait_release or i-1 not in self.left_pairs or self.confirmed != i-2
                or i >= len(self.plan) or not self.strong[i] or self.plan[i].key == "A"
                or len(self.periods) < 2 or max(self.periods)-min(self.periods) > .040):
            return False
        gap = self.plan[i].time - self.verify.time
        if gap < .400 or error > min(.340, gap-.160):
            return False

        # 只检查第二拍附近新采到的连续画面，不接受换向、断帧或一闪而过的手势。
        target = self.verify.time + self.shift
        left = []
        neutral = []
        for stamp,key in reversed(self.observed):
            if stamp < self.last_hit:
                break
            if key == "A":
                left.append(stamp)
            elif key is None and not left:
                neutral.append(stamp)
            else:
                return False
        if (len(left) < 3 or left[-1] > target or left[0] < target+.035
                or left[0]-left[-1] < .075):
            return False
        if len(neutral) < 3 or neutral[0]-neutral[-1] < .030:
            return True
        # 第二拍的单独时间不确定，不据此修正周期，也不再发左。
        self.verify = None
        self.wait_release = False
        self.last_marker = None
        self.log(f"连续左整组收手核实，保留后续换向 {self.plan[i].key}")
        return True

    def feed(self, t, data):
        if t <= self.last:
            return
        g, w, d, row = data
        sig = "G" if g > 0.05 else "M" if w > 0.19 else ""
        gap = t - self.last
        if gap > self.MAX_GAP:
            # 只保留已确认示范的空白等待期。断帧不能跨进采样区或跟跳轮。
            if (self.ready and self.phase == "M" and not self.samples
                    and self.start <= self.last and t - self.start < self.WARMUP
                    and sig != "G" and gap <= .150):
                self.log(f"示范准备期采集间断 {gap*1000:.0f}ms，保留同步")
            else:
                if self.prev_go is not None:
                    self.log(f"同步重置 采集间断 {gap*1000:.0f}ms 阶段{self.phase} 轮内{(t-self.start)*1000:.0f}ms")
                self.report_observed()
                self.tail_candidate = None
                self.cancel("采集间断")
                self.ready = False
                self.quiet = None
                self.phase = self.candidate = ""
                self.samples = []
                self.prev_go = None
                self.periods = []
                self.recheck = None
        self.last = t
        # 启动或掉帧后先等无字幕画面，避免从半轮示范截取错误的第一拍。
        if not self.ready:
            if sig:
                self.quiet = None
            elif self.quiet is None:
                self.quiet = t
            elif t - self.quiet >= 0.12:
                self.ready = True
            return
        if sig and sig == self.candidate:
            if sig != self.phase or self.edge - self.last_signal > 0.48:
                self.switch(sig, self.edge)
            self.last_signal = t
        else:
            self.candidate = sig
            self.edge = t
        if self.phase == "G" and (sig == "M" or d > 0.20):
            self.tail_candidate = None
            self.cancel("换轮或横幅")
            self.verify = None
        k = marker(row)
        if self.tail_candidate is not None:
            self.confirm_tail(t, k)
        if t - self.start < self.WARMUP:
            return
        if self.phase == "M":
            if t - self.start < 7 and sig != "G":
                # 只保留首拍前最后一帧明显的单手侧举轨迹。
                if k is None and t - self.start < 2 and not spread(row):
                    for area, x, y, width, _ in row:
                        if area >= 780 and width >= 32 and 200 <= y <= 226:
                            if 52 <= x <= 70 or 310 <= x <= 332:
                                if not any(key for _, key in self.samples):
                                    self.rise = (t, "A" if x < 100 else "D")
                if k in (None,"A"):
                    pose = left_pose(row)
                    if pose:
                        self.left_poses[t] = pose
                self.samples.append((t, k))
            return
        if self.phase != "G" or not self.plan or t - self.start > 7:
            return
        self.observed.append((t, k))
        if t - self.start > (self.shift or self.start - self.memo) + .25:
            self.report_observed()
        if self.verify is not None:
            error = t - (self.verify.time + self.shift)
            # 首帧必须准时。只允许已出现的同向标志多等一帧做连续性确认。
            confirming = (self.seen_at is not None and k == self.verify.key
                          and t - self.seen_at <= .070)
            if error > .085 and not confirming:
                if self._wait_for_left_pair_end(error):
                    return
                self.verify = None
                self.log(f"同步重置 第{self.index}拍未核实 等待收手={self.wait_release}")
                if (self.confirmed >= 0 and len(self.periods) >= 2
                        and max(self.periods)-min(self.periods) <= .040):
                    self.recheck = self.start, median(self.periods)
                self.cancel("跟跳动作未核实，停止预测")
                self.periods = []
                self.prev_go = None
                return
            if self.early_entry and error < -.085:
                return
            # 提前发出的同向连拍，不能把上一次尚未收回的手当成本拍确认。
            if self.wait_release:
                if k is None:
                    self.wait_release = False
                    return
                # 连续左的小幅回落有时全程仍分类为左。仅示范已核实连拍时，
                # 允许连续回落后重新到达高点，再走下面的多帧方向核实。
                if self.verify.key != "A" or self.index-1 not in self.repeats or k != "A":
                    self.dip_at = None
                    self.dip_confirmed = False
                    return
                pose = left_pose(row)
                if pose == "dip":
                    if self.dip_at is None:
                        self.dip_at = t
                    elif t-self.dip_at >= .010:
                        self.dip_confirmed = True
                    return
                if not self.dip_confirmed:
                    self.dip_at = None
                    return
                if pose != "high" or t-self.dip_at > .095 or error < -.045:
                    return
                self.wait_release = False
                self.log("跟跳连续左回落后重新举起")
            # 左右转上时会闪过一次侧举。连续看到预期动作才放行下一拍。
            if k != self.verify.key:
                self.seen_at = None
                return
            if self.seen_at is None:
                self.seen_at = t
                return
            if t - self.seen_at < .012:
                return
            error = self.seen_at - (self.verify.time + self.shift)
            if error < -.090:
                self.cancel("跟跳提前过多")
                self.verify = None
                return
            if self.opening and self.index == 1:
                # 用已核实的首拍消除推算误差，限制单帧噪声的影响。
                self.shift += max(-.015, min(.015, error * .5))
                self.log(f"首拍核实 观测与预测相差 {error*1000:+.0f}ms")
                error = 0
            self.confirmed = self.index - 1
            self.corrections = (self.corrections + [error])[-3:]
            self.verify = None
            self.last_marker = k
        if self.index >= len(self.plan):
            return
        beat = self.plan[self.index]
        # 快拍必须先核实上一拍，且本拍的示范信号清晰。
        gap = beat.time - self.plan[self.index - 1].time if self.index else 1
        change = self.index > 0 and beat.key != self.plan[self.index - 1].key
        quick = (.105 if change else .160) <= gap < .240 and self.confirmed == self.index - 1
        # 首次同步时，过近的首对换向不能据第一拍估算第二拍的时刻。
        # 等首拍实际收回后，只在观察到目标新姿势时重新对齐，绝不补按。
        if not self.prediction and self.index == 1 and change and gap < .155:
            if t - self.last_hit > min(1.20, (self.start - self.memo) * .45):
                self.cancel("第二拍未重新同步")
                return
            if k is None:
                self.anchor_released = True
                return
            if not self.anchor_released or t - self.last_hit < .155:
                return
            if k != beat.key:
                self.cancel("重新同步方向不符")
                return
            self.shift = t - beat.time
            self.last_marker = k
            self.log(f"第二拍重定位 {self.shift:.3f}s")
            return self.emit(t, beat, t)
        if self.prediction and self.strong[self.index] and (gap >= .240 or quick):
            return self.forecast(t, k, beat)
        if self.shift is None:
            if t - self.start > min(2.2, beat.time - self.memo + 0.7):
                self.cancel("首拍超时")
                return
            if k is None:
                return
            if k != beat.key or abs((t - beat.time) - (self.start - self.memo)) > 0.55:
                self.cancel("首拍不符")
                return
            self.shift = t - beat.time
        target = beat.time + self.shift
        if t > target + 0.044:
            self.cancel("超时，放弃余下动作")
            return
        # 若重复动画比预期先到，只接受刚进入标志区的同向动作。
        fresh = k == beat.key and k != self.last_marker
        if t < target - (0.085 if fresh else 0.056):
            self.last_marker = k
            return
        if k and k != beat.key:
            if t < target:
                return
            self.cancel("方向冲突")
            return
        repeat = self.index and beat.key == self.plan[self.index - 1].key
        if self.last_marker == beat.key:
            self.cancel("未看到新的起势")
            return
        if repeat or t > target + 0.020:
            if k != beat.key:
                return
        elif not approach(row, beat.key):
            return
        if t - self.last_hit < 0.15:
            self.cancel("过密")
            return
        self.last_marker = k
        return self.emit(t, beat, target)


