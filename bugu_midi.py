"""Read single-track recorder MIDI exported by 布谷小调."""
from io import BytesIO


def read_midi(data, title):
    stream = BytesIO(data)

    def read(n):
        value = stream.read(n)
        if len(value) != n:
            raise ValueError("MIDI 文件不完整")
        return value

    def number(n):
        return int.from_bytes(read(n), "big")

    def variable():
        value = 0
        for _ in range(4):
            byte = number(1)
            value = value * 128 + (byte & 127)
            if byte < 128:
                return value
        raise ValueError("MIDI 时间字段无效")

    if read(12) != b'MThd\x00\x00\x00\x06\x00\x00\x00\x01':
        raise ValueError("仅支持布谷小调导出的单轨 MIDI（格式 0）")
    division = number(2)
    if not 0 < division < 32768 or read(4) != b'MTrk':
        raise ValueError("不支持的 MIDI 时间格式或音轨")
    stream = BytesIO(read(number(4)))
    tempo = 500000
    elapsed = last = 0
    running = active = None
    steps = []
    keys = (72, 74, 76, 77, 79, 81, 83)
    while True:
        elapsed += variable() * tempo
        now = round(elapsed / (division * 1000))
        status = number(1)
        if status == 255:
            kind = number(1)
            payload = read(variable())
            if kind == 47:
                break
            if kind == 81:
                tempo = int.from_bytes(payload, "big")
                if len(payload) != 3 or not tempo:
                    raise ValueError("无效的 MIDI 速度")
            if kind == 3:
                title = payload.decode("utf-8", "replace").strip() or title
            continue
        if status < 128:
            if running is None:
                raise ValueError("缺少 MIDI 状态字节")
            stream.seek(-1, 1)
            status = running
        if status >= 240:
            raise ValueError("不支持该 MIDI 系统事件")
        running = status
        kind = status >> 4
        pitch = number(1)
        if kind in (12, 13):
            continue
        velocity = number(1)
        if kind not in (8, 9):
            continue
        if kind == 9 and velocity:
            if active is not None or pitch not in keys:
                raise ValueError("仅支持单声部竖笛 MIDI（C5 至 B5 自然音）")
            if now > last:
                steps.append(("0", now))
            active = pitch
        else:
            if pitch != active:
                raise ValueError("MIDI 按下与释放不匹配")
            steps.append((str(keys.index(pitch)+1), now))
            active = None
            last = now
    if active is not None:
        raise ValueError("MIDI 存在未释放音符")
    if now > last:
        steps.append(("0", now))
    return title, steps
