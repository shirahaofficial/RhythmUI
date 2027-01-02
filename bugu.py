"""布谷小调公开目录、单曲下载与本地导入。"""
import json
import os
from pathlib import Path
import rhythm_theme
import queue
import re
import sys
from tempfile import NamedTemporaryFile
import threading
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import Request, urlopen

SITE = "https://bugu-tunes.yixiaojiu.top/"
PUBLIC_ID = re.compile(r"[a-z0-9]{8}")
USER_AGENT = "RhythmUI/1.0 (Bugu Tunes catalog)"
CATALOG_FEEDS = ("client/v3/songs.json", "api/v3/songs")
CATALOG_CACHE = Path(__file__).resolve().with_name("bugu-catalog-v3.json")
CATALOG_LIMIT = 12_000_000
DOWNLOAD_DIRECTORY = "布谷小调下载"
DOWNLOAD_LIMIT = 2_000_000


def catalog_rows(songs):
    rows = {}
    for song in songs:
        if not isinstance(song, dict):
            continue
        song_id = song.get("id")
        title = song.get("title")
        if not isinstance(song_id, str) or not PUBLIC_ID.fullmatch(song_id):
            continue
        if not isinstance(title, str) or not title.strip():
            continue
        if song.get("instrument", "recorder") != "recorder":
            rows.pop(song_id, None)
            continue
        row = {"id": song_id, "title": title}
        for key in ("subtitle", "author", "author_url"):
            if isinstance(song.get(key), str):
                row[key] = song[key]
        for key in ("difficulty", "bpm"):
            if type(song.get(key)) is int:
                row[key] = song[key]
        if isinstance(song.get("tags"), list):
            row["tags"] = [tag for tag in song["tags"] if isinstance(tag, str)]
        rows[song_id] = row
    return list(rows.values())


def catalog_songs(raw):
    if len(raw) > CATALOG_LIMIT:
        raise ValueError("目录文件过大")
    data = json.loads(raw.decode("utf-8-sig"))
    if not isinstance(data, dict) or not isinstance(data.get("songs"), list):
        raise ValueError("目录缺少 songs 列表")
    return data["songs"]


def catalog():
    songs = []
    for feed in CATALOG_FEEDS:
        request = Request(SITE + feed, headers={"User-Agent": USER_AGENT, "Accept": "application/json"})
        with urlopen(request, timeout=12) as response:
            songs.extend(catalog_songs(response.read(CATALOG_LIMIT + 1)))
    return catalog_rows(songs)


def load_catalog_cache():
    try:
        with CATALOG_CACHE.open("rb") as stream:
            return catalog_rows(catalog_songs(stream.read(CATALOG_LIMIT + 1)))
    except FileNotFoundError:
        return None


def save_catalog_cache(rows):
    raw = json.dumps({"songs": rows}, ensure_ascii=False).encode("utf-8")
    write_atomic(CATALOG_CACHE, raw)


class SongUnavailable(ValueError):
    pass


def download_song(song_id):
    if not isinstance(song_id, str) or not PUBLIC_ID.fullmatch(song_id):
        raise ValueError("布谷小调曲谱 ID 应为 8 位小写字母或数字")
    request = Request(SITE + "api/v3/songs/" + song_id,
                      headers={"User-Agent": USER_AGENT, "Accept": "application/json"})
    try:
        with urlopen(request, timeout=12) as response:
            raw = response.read(DOWNLOAD_LIMIT + 1)
    except HTTPError as exc:
        if exc.code == 404:
            raise SongUnavailable("这首曲谱已下架或不可用。") from exc
        raise ValueError(f"布谷小调返回 HTTP {exc.code}，请稍后重试。") from exc
    except (URLError, OSError) as exc:
        raise ValueError("无法连接布谷小调，请检查网络后重试。") from exc
    if len(raw) > DOWNLOAD_LIMIT:
        raise ValueError("曲谱文件过大。")
    try:
        song = json.loads(raw.decode("utf-8"))
    except (ValueError, RecursionError) as exc:
        raise ValueError("网站返回的曲谱 JSON 无法读取。") from exc
    if (not isinstance(song, dict) or song.get("id") != song_id
            or song.get("instrument", "recorder") != "recorder"
            or not isinstance(song.get("title"), str) or not song["title"].strip()
            or type(song.get("bpm")) is not int or song["bpm"] < 1
            or not isinstance(song.get("sheet"), str) or not song["sheet"].strip()):
        raise ValueError("网站未返回所选曲目的竖笛谱。")
    return song, raw


def download_filename(song):
    title = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "", song["title"])[:60].strip(" .")
    return f"{title or '布谷小调'} [{song['id']}].json"


def write_atomic(path, raw):
    path = Path(path)
    with NamedTemporaryFile(dir=path.parent, delete=False) as stream:
        pending = Path(stream.name)
        try:
            stream.write(raw)
            stream.close()
            pending.replace(path)
        finally:
            stream.close()
            pending.unlink(missing_ok=True)


def downloaded_songs(folder):
    songs = {}
    for path in sorted((Path(folder) / DOWNLOAD_DIRECTORY).glob("*.json")):
        try:
            with path.open("rb") as stream:
                raw = stream.read(DOWNLOAD_LIMIT + 1)
            if len(raw) > DOWNLOAD_LIMIT:
                continue
            song = json.loads(raw.decode("utf-8-sig"))
            if not isinstance(song, dict) or song.get("instrument", "recorder") != "recorder":
                continue
            song_id = song.get("id")
            if (isinstance(song_id, str) and PUBLIC_ID.fullmatch(song_id)
                    and isinstance(song.get("title"), str)
                    and isinstance(song.get("sheet"), str) and song["sheet"].strip()):
                songs[song_id] = song
        except (ValueError, OSError, RecursionError):
            continue
    return songs


def store_arrangement(folder, chart):
    title, text = chart
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    content = text.encode("utf-8")
    fixes = None
    for i in range(1, 10000):
        name = title if i == 1 else f"{title} ({i})"
        target = folder / (name + ".txt")
        try:
            stream = target.open("xb")
        except FileExistsError:
            existing = target.read_bytes().replace(b"\r\n", b"\n")
            if existing != content:
                if fixes is None:
                    fixes = legacy_charts(folder)
                if match_legacy(fixes, name, existing.decode("utf-8", errors="replace")) != text:
                    continue
        else:
            try:
                with stream:
                    stream.write(content)
            except OSError:
                target.unlink(missing_ok=True)
                raise
        return name
    raise ValueError("同名曲目过多")


def mark_download(folder, song_id):
    # 老版本会在启动时扫描原始 JSON，不能把用户已删除或仅导入随心弹的曲目重新加入。
    path = Path(folder) / DOWNLOAD_DIRECTORY / "已处理目录.txt"
    ids = set(path.read_text("utf8").splitlines()) if path.exists() else set()
    if song_id not in ids:
        write_atomic(path, ("\n".join(sorted(ids | {song_id})) + "\n").encode("utf8"))


def restore_downloads(folder):
    index = Path(folder) / DOWNLOAD_DIRECTORY / "已处理目录.txt"
    known = set(index.read_text("utf8").splitlines()) if index.exists() else set()
    for ident, song in downloaded_songs(folder).items():
        if ident in known:
            continue
        try:
            store_arrangement(folder, recorder_chart(song))
            mark_download(folder, ident)
        except (ValueError, OSError):
            continue


def store_free(folder, chart):
    """随心弹按用户输入推进，只导入音符和休止，不把毫秒数当音符。"""
    name, text = chart
    name = re.sub(r'[＝=：:\r\n\t]', ' ', name).strip()
    notes = re.findall(r'\[\d+\]([0-7])', text.splitlines()[-1])
    if not notes or not any(n != '0' for n in notes):
        raise ValueError("没有可演奏的音符")
    path = Path(folder) / "导入曲库.txt"
    raw = path.read_bytes() if path.exists() else b""
    entries = {}
    for line in raw.decode("utf-8-sig").splitlines():
        key, sep, seq = line.partition("=")
        if sep:
            entries[key.strip()] = seq.split()
    candidate = name
    i = 1
    while candidate in entries:
        if entries[candidate] == notes:
            return candidate
        i += 1
        candidate = f"{name} ({i})"
    prefix = b"\n" if raw and not raw.endswith(b"\n") else b""
    path.parent.mkdir(parents=True, exist_ok=True)
    write_atomic(path, raw + prefix + (candidate+" = "+" ".join(notes)+"\n").encode("utf8"))
    return candidate


def import_chart(folder, chart, targets):
    game, free = targets
    if not game and not free:
        raise ValueError("请至少选择一个导入位置")
    if free:
        store_free(Path(folder).parent / "随心弹", chart)
    if game:
        try:
            return store_arrangement(folder, chart)
        except (OSError, ValueError) as exc:
            if free:
                raise ValueError(f"随心弹已导入，音游导入失败。{exc}") from exc
            raise
    return None


def author_homepage(row):
    url = row.get("author_url")
    if not isinstance(url, str) or not row.get("author"):
        return None
    try:
        parsed = urlsplit(url)
        if parsed.scheme in ("https", "http") and parsed.hostname:
            return url
    except ValueError:
        pass
    return None


def convert(raw, choose=None):
    song = json.loads(raw.lstrip('\ufeff'))
    if isinstance(song, dict) and isinstance(song.get("songs"), list):
        songs = [s for s in song["songs"] if isinstance(s, dict)
                 and s.get("instrument", "recorder") == "recorder" and s.get("sheet")]
        if not songs:
            raise ValueError("合集中没有竖笛单曲")
        if len(songs) == 1:
            song = songs[0]
        elif choose:
            song = choose(songs)
            if song is None:
                return None
        else:
            raise ValueError("请选择一首竖笛谱")
    if isinstance(song, dict) and isinstance(song.get("song"), dict):
        song = song["song"]
    return recorder_chart(song)


def recorder_chart(song):
    sustained = set()
    steps = recorder_steps(song, sustained)
    return arrangement(song.get("title"), steps, sustained)


def legacy_charts(folder):
    """只匹配下载原谱可完整复现的旧版输出，不改写用户文件。"""
    fixes = {}
    for song in downloaded_songs(folder).values():
        try:
            sustained = set()
            steps = recorder_steps(song, sustained)
            name, old = arrangement(song["title"], steps)
            _, new = arrangement(song["title"], steps, sustained)
        except ValueError:
            continue
        if new != old:
            fixes[(name, old)] = new
    return fixes


def match_legacy(fixes, name, text):
    # 同名下载的第二份谱面带有编号后缀。
    base = re.sub(r" \(\d+\)$", "", name)
    return fixes.get((name, text)) or fixes.get((base, text))


def recorder_steps(song, sustained=None):
    if not isinstance(song, dict) or not isinstance(song.get("sheet"), str):
        raise ValueError("请选择包含 sheet 字段的单曲 JSON")
    if song.get("instrument", "recorder") != "recorder":
        raise ValueError("当前仅支持竖笛谱")
    bpm = song.get("bpm")
    if type(bpm) is not int or not 1 <= bpm <= 1000:
        raise ValueError("BPM 应为 1 至 1000 的整数")
    steps = []
    for beat, token in enumerate(song["sheet"].replace("|", " ").split()):
        if not re.fullmatch(r'[0-7-]|\[[0-7-]+\]', token):
            raise ValueError(f"第 {beat+1} 拍无法识别：{token[:24]}")
        parts = token.strip("[]")
        for i, digit in enumerate(parts):
            end = round((beat + (i+1)/len(parts))*60000/bpm)
            if digit == "-":
                if not steps:
                    raise ValueError("开头不能使用延音")
                steps[-1][1] = end
                if sustained is not None:
                    sustained.add(len(steps) - 1)
            else:
                steps.append([digit, end])
    return steps


def arrangement(name, steps, sustained=None):
    previous = 0
    holds, body = [], []
    for index, (digit, end) in enumerate(steps):
        gap = end - previous
        if gap < 1:
            raise ValueError("分拍过密，无法转换为毫秒")
        body.append(f"[{gap}]{digit}")
        if digit != "0":
            # MIDI 自带松键时间。竖笛简谱只有显式延音才需要长按。
            hold = gap
            if sustained is not None:
                hold = max(1, gap - 100) if index in sustained else min(60, max(1, gap // 2))
            holds.append(str(hold))
        previous = end
    if not holds:
        raise ValueError("没有可演奏的音符")
    title = re.sub(r'[<>:"/\\|?*\x00-\x1f]', '', str(name or '未命名'))[:60]
    return "布谷 · "+title.strip(" ."), "# RhythmUI arrangement 1\n# holds "+" ".join(holds)+"\n"+"".join(body)+"\n"


def write_preview(path, song):
    """Render up to 30 seconds of the selected local recorder score."""
    from array import array
    from math import sin, tau
    import wave

    steps = recorder_steps(song)
    if not any(note != "0" for note, _ in steps):
        raise ValueError("没有可试听的音符")
    sample_rate = 22050
    fade = sample_rate // 200
    frequencies = (523.25, 587.33, 659.25, 698.46, 783.99, 880.0, 987.77)
    previous = 0
    with wave.open(str(path), "wb") as audio:
        audio.setparams((1, 2, sample_rate, 0, "NONE", "not compressed"))
        for note, end in steps:
            end = min(end, 30000)
            count = round(end * sample_rate / 1000) - round(previous * sample_rate / 1000)
            if count <= 0:
                raise ValueError("分拍过密，无法试听")
            if note == "0":
                audio.writeframesraw(b"\0\0" * count)
            else:
                phase = tau * frequencies[int(note) - 1] / sample_rate
                samples = array("h", (
                    int(8000 * sin(phase * i) * min(1, i / fade, (count - 1 - i) / fade))
                    for i in range(count)
                ))
                audio.writeframesraw(samples.tobytes())
            previous = end
            if end == 30000:
                break
    return previous


def show(app):
    import encore
    import winsound
    from songbook import library_position, CREAM, HONEY, INK, LINE, MINT, PAPER, TEAL

    base = Path(__file__).resolve().parent
    lib = str(base/"随心弹")
    if lib not in sys.path:
        sys.path.append(lib)
    for key in ("TCL", "TK"):
        os.environ[key+"_LIBRARY"] = str(base/"lib"/(key.lower()+"8.6"))
    import tkinter as tk
    from tkinter import filedialog, messagebox, ttk

    root = tk.Tk()
    root.title("RhythmUI · 在线曲库")
    # 选曲层隐藏后，新建的 Tk 窗口不会继承它的置顶状态。
    root.attributes("-topmost", True)
    width = min(root.winfo_screenwidth()-36, max(900, round(root.winfo_screenwidth()*.38)))
    height = min(root.winfo_screenheight()-85, max(660, round(root.winfo_screenheight()*.60)))
    root.geometry(f"{width}x{height}+{max(0,root.winfo_screenwidth()-width-36)}+{max(0,(root.winfo_screenheight()-height)//2-24)}")
    root.minsize(min(690,width), min(520,height))
    root.configure(background=LINE)
    rhythm_theme.install(root, ttk)
    icon_path = base / "assets" / "icon.png"
    if icon_path.is_file():
        icon = tk.PhotoImage(master=root, file=icon_path)
        root.iconphoto(True, icon)
    panel = ttk.Frame(root, padding=(22, 18), style="Catalog.TFrame")
    panel.pack(fill="both", expand=True, padx=5, pady=5)
    panel.columnconfigure(0, weight=1)
    panel.rowconfigure(2, weight=1)
    query = tk.StringVar(root)
    status = tk.StringVar(root)
    search_status = tk.StringVar(root)
    sheet_dir = Path(app._sheet_dir())
    downloads_dir = sheet_dir / DOWNLOAD_DIRECTORY

    heading = ttk.Frame(panel, style="Catalog.TFrame")
    heading.grid(row=0, column=0, sticky="ew", pady=(0, 16))
    rhythm_theme.heading(heading, "在线曲库", "布谷小调 · 竖笛")
    ttk.Button(heading, text="返回选曲", command=root.destroy, style="Catalog.Action.TButton").pack(side="right")

    search_bar = ttk.Frame(panel, style="Catalog.TFrame")
    search_bar.grid(row=1, column=0, sticky="ew", pady=(0, 12))
    search_bar.columnconfigure(0, weight=1)
    ttk.Label(search_bar, text="搜索曲名、作者、出处、标签或 ID", style="Catalog.Muted.TLabel").grid(
        row=0, column=0, sticky="w", pady=(0, 5),
    )
    entry = ttk.Entry(search_bar, textvariable=query, style="Catalog.TEntry")
    entry.grid(row=1, column=0, sticky="ew", padx=(0, 10))
    entry.focus_set()

    list_panel = tk.Frame(panel, background=LINE, padx=1, pady=1)
    list_panel.grid(row=2, column=0, sticky="nsew")
    list_panel.rowconfigure(0, weight=1)
    list_panel.columnconfigure(0, weight=1)
    table = ttk.Treeview(list_panel, columns=("title", "author", "difficulty", "bpm"),
                         show="headings", selectmode="browse", style="Catalog.Treeview")
    for key, label, width, anchor in (
        ("title", "曲名", 320, "w"), ("author", "整理者", 155, "w"),
        ("difficulty", "难度", 75, "center"), ("bpm", "BPM", 72, "center"),
    ):
        table.heading(key, text=label, anchor=anchor)
        table.column(key, width=width, minwidth=width // 2, anchor=anchor, stretch=key == "title")
    table.tag_configure("alternate", background="#fcf5e3")
    table.tag_configure("local", foreground=TEAL)
    bar = ttk.Scrollbar(list_panel, command=table.yview, style="Catalog.Vertical.TScrollbar")
    table.configure(yscrollcommand=bar.set)
    table.grid(row=0, column=0, sticky="nsew")
    bar.grid(row=0, column=1, sticky="ns")
    empty = tk.Label(table, text="没有匹配的竖笛谱", background=PAPER, foreground=INK,
                     font=("Microsoft YaHei UI", 11))

    details = ttk.Frame(panel, style="Catalog.TFrame")
    details.grid(row=3, column=0, sticky="ew", pady=(8, 0))
    details.columnconfigure(0, weight=1)
    ttk.Label(details, textvariable=search_status, style="Catalog.Muted.TLabel").grid(row=0, column=0, sticky="w")
    notice = ttk.Label(panel, textvariable=status, style="Catalog.Muted.TLabel", wraplength=620)
    notice.grid(row=4, column=0, sticky="ew", pady=(3, 9))
    ttk.Separator(panel, style="Catalog.Rule.TSeparator").grid(row=5, column=0, sticky="ew")
    footer = ttk.Frame(panel, style="Catalog.TFrame")
    to_game = tk.BooleanVar(root, True)
    to_free = tk.BooleanVar(root, False)
    targets_bar = tk.Frame(panel, bg=CREAM)
    targets_bar.grid(row=6, column=0, sticky="ew", pady=(10,0))
    ttk.Label(targets_bar,text="导入到",style="Catalog.Muted.TLabel").pack(side="left",padx=(0,10))
    for title,var in [("我的乐谱",to_game), ("随心弹",to_free)]:
        rhythm_theme.destination(targets_bar,title,var).pack(side="left",padx=(0,10))
    ttk.Label(targets_bar,text="可多选 · 随心弹由你控制节奏",style="Catalog.Muted.TLabel").pack(side="right")
    footer.grid(row=7, column=0, sticky="ew", pady=(11, 0))
    footer.columnconfigure(0, weight=1)
    import_actions = ttk.Frame(footer, style="Catalog.TFrame")
    song_actions = ttk.Frame(footer, style="Catalog.TFrame")
    import_actions.grid(row=0, column=0, sticky="w")
    song_actions.grid(row=0, column=1, sticky="e")

    def layout_footer(event):
        compact = event.width < import_actions.winfo_reqwidth() + song_actions.winfo_reqwidth() + 12
        song_actions.grid_configure(row=int(compact), column=int(not compact), pady=(7 if compact else 0, 0))

    footer.bind("<Configure>", layout_footer)
    panel.bind("<Configure>", lambda event: notice.configure(wraplength=max(200, event.width - 48)))
    rows = []
    downloaded = downloaded_songs(sheet_dir)
    library = {}
    visible = {}
    results = queue.Queue()
    downloads = queue.Queue()
    unavailable = set()
    catalog_refreshing = False
    download_in_progress = False
    preview_path = None
    preview_timer = None

    def selection_changed(*_):
        selected = table.selection()
        available = selected and (selected[0] in library or selected[0] in downloaded) and not download_in_progress
        add.config(state="normal" if available else "disabled")
        row = visible.get(selected[0], {}) if selected else {}
        song_id = row.get("id")
        has_source = (isinstance(song_id, str) and re.fullmatch(r"[a-zA-Z0-9_-]+", song_id)
                      and song_id not in unavailable)
        busy = catalog_refreshing or download_in_progress
        can_download = has_source and PUBLIC_ID.fullmatch(song_id) and not busy
        download.config(state="normal" if can_download else "disabled")
        refresh.config(state="disabled" if busy else "normal")
        source.config(state="normal" if has_source else "disabled")
        can_preview = preview_path or has_source or (selected and (
            selected[0] in downloaded or selected[0] in library
        ))
        preview.config(text="停止试听" if preview_path else "试听",
                       state="normal" if can_preview else "disabled")
        if author_homepage(row):
            author = str(row["author"])
            label = author if len(author) <= 12 else author[:12] + "…"
            author_link.config(text=f"整理者 · {label}")
            author_link.grid()
        else:
            author_link.grid_remove()

    def search(*_):
        selected = table.selection()
        table.delete(*table.get_children())
        visible.clear()
        terms = query.get().casefold().split()
        combined = {row["id"]: row for row in rows}
        for key, song in {**downloaded, **library}.items():
            combined[key] = {**combined.get(key, {}), **song}
        for key, row in combined.items():
            fields = ' '.join(str(row.get(k,'')) for k in ('title','subtitle','author','tags','id')).casefold()
            if all(term in fields for term in terms):
                values = [row.get(k,'') for k in table["columns"]]
                if key in downloaded:
                    values[0] = "〔已下载〕" + str(values[0])
                elif key in library:
                    values[0] = "〔本地合集〕" + str(values[0])
                tags = []
                if len(visible) % 2:
                    tags.append("alternate")
                if key in library or key in downloaded:
                    tags.append("local")
                table.insert("", "end", iid=key, values=values, tags=tags)
                visible[key] = row
        if terms and not visible:
            empty.place(relx=.5, rely=.5, anchor="center")
        else:
            empty.place_forget()
        if selected and selected[0] in visible:
            table.selection_set(selected[0])
        selection_changed()
        search_status.set(
            f"竖笛目录 {len(rows)} 首 · 匹配 {len(visible)} 首 · 已下载 {len(downloaded)} 首 · 合集 {len(library)} 首"
        )

    def fetch():
        try:
            results.put(list(catalog()))
        except Exception as exc:
            results.put(str(exc))

    def poll():
        nonlocal catalog_refreshing
        if results.empty():
            root.after(100, poll)
            return
        result = results.get()
        catalog_refreshing = False
        selection_changed()
        if isinstance(result, str):
            if rows:
                status.set("刷新失败，已保留本地目录。 " + result)
            else:
                status.set("目录加载失败，可继续导入本地文件。 " + result)
        else:
            unavailable.clear()
            rows[:] = result
            search()
            try:
                save_catalog_cache(rows)
            except OSError as exc:
                status.set("目录已刷新，但无法保存本地副本。 " + str(exc))
            else:
                status.set("目录已刷新并保存到本地。")

    def reload_catalog():
        nonlocal catalog_refreshing
        if catalog_refreshing or download_in_progress:
            return
        catalog_refreshing = True
        selection_changed()
        status.set("正在读取布谷小调目录…")
        threading.Thread(target=fetch, daemon=True).start()
        poll()

    def detail(event=None):
        if table.selection():
            song_id = visible.get(table.selection()[0], {}).get("id")
            if (isinstance(song_id, str) and re.fullmatch(r"[a-zA-Z0-9_-]+", song_id)
                    and song_id not in unavailable):
                os.startfile(SITE+"song?id="+song_id)
            else:
                status.set("没有可查看的原谱")

    def open_author():
        selected = table.selection()
        if selected:
            url = author_homepage(visible.get(selected[0], {}))
            if url:
                os.startfile(url)

    def stop_preview(update_controls=True):
        nonlocal preview_path, preview_timer
        if preview_path is None:
            return
        winsound.PlaySound(None, 0)
        preview_path.unlink(missing_ok=True)
        preview_path = None
        if update_controls:
            root.after_cancel(preview_timer)
            selection_changed()
        preview_timer = None

    def audition():
        nonlocal preview_path, preview_timer
        if preview_path:
            stop_preview()
            status.set("已停止试听。")
            return
        selected = table.selection()
        if not selected:
            return
        key = selected[0]
        song = library.get(key) or downloaded.get(key)
        if song is None:
            detail()
            status.set("已打开原谱，可在布谷小调点击「试听」。")
            return
        path = None
        try:
            with NamedTemporaryFile(suffix=".wav", delete=False) as stream:
                path = Path(stream.name)
            duration = write_preview(path, song)
            winsound.PlaySound(str(path), winsound.SND_FILENAME | winsound.SND_ASYNC | winsound.SND_NODEFAULT)
        except (ValueError, RuntimeError, OSError) as exc:
            if path:
                path.unlink(missing_ok=True)
            messagebox.showerror("试听失败", str(exc), parent=root)
            return
        preview_path = path
        preview_timer = root.after(duration + 100, stop_preview)
        selection_changed()
        status.set("试听本地竖笛谱 · 最多播放前 30 秒")

    def update_local_library(name):
        app.sheets = encore.load(sheet_dir)
        app.sheet_index = -1
        app.list_scroll = library_position(app,name)
        app.cfg["sheet"] = name

    def import_selected(chart, targets):
        name = import_chart(sheet_dir, chart, targets)
        if name:
            update_local_library(name)
        labels = "、".join(label for label, on in zip(("我的乐谱", "随心弹"), targets) if on)
        msg = f"已加入{labels} · {name or chart[0]}"
        status.set(msg)
        app._toast(msg)

    def destinations():
        return to_game.get(), to_free.get()

    def start_download():
        nonlocal download_in_progress
        selected = table.selection()
        if not selected or download_in_progress or catalog_refreshing:
            return
        song_id = visible.get(selected[0], {}).get("id")
        if not isinstance(song_id, str) or not PUBLIC_ID.fullmatch(song_id) or song_id in unavailable:
            return
        targets = destinations()
        if not any(targets):
            status.set("请至少选择一个导入位置")
            return
        download_in_progress = True
        for child in targets_bar.winfo_children():
            if isinstance(child,tk.Checkbutton): child.config(state="disabled")
        selection_changed()
        status.set("正在下载布谷小调谱面…")

        def worker():
            try:
                downloads.put(download_song(song_id))
            except Exception as exc:
                downloads.put(exc)

        def finish():
            nonlocal download_in_progress
            try:
                result = downloads.get_nowait()
            except queue.Empty:
                root.after(100, finish)
                return
            try:
                if isinstance(result, SongUnavailable):
                    unavailable.add(song_id)
                    if any(row["id"] == song_id for row in rows):
                        rows[:] = [row for row in rows if row["id"] != song_id]
                        try:
                            save_catalog_cache(rows)
                        except OSError as exc:
                            result = ValueError(f"{result} 无法更新本地目录。 {exc}")
                    search()
                if isinstance(result, Exception):
                    status.set(str(result))
                    messagebox.showerror("下载失败", str(result), parent=root)
                    return
                song, raw = result
                downloads_dir.mkdir(parents=True, exist_ok=True)
                filename = download_filename(song)
                mark_download(sheet_dir, song_id)
                write_atomic(downloads_dir / filename, raw)
                downloaded[song_id] = song
                search()
                try:
                    chart = recorder_chart(song)
                    import_selected(chart, targets)
                except (ValueError, OSError) as exc:
                    status.set("原始 JSON 已下载，自动入库失败。 " + str(exc))
                    return

            except OSError as exc:
                status.set("保存谱面失败。")
                messagebox.showerror("保存失败", str(exc), parent=root)
            finally:
                download_in_progress = False
                for child in targets_bar.winfo_children():
                    if isinstance(child,tk.Checkbutton): child.config(state="normal")
                selection_changed()

        threading.Thread(target=worker, daemon=True).start()
        root.after(100, finish)

    def connect():
        path = filedialog.askopenfilename(parent=root, filetypes=[("JSON", "*.json")])
        if not path:
            return
        try:
            data = json.loads(Path(path).read_text(encoding="utf-8-sig"))
            if not isinstance(data, dict):
                raise ValueError("请选择单曲或 songs 合集")
            songs = data.get("songs", [data.get("song", data)])
            if not isinstance(songs, list):
                raise ValueError("songs 应为数组")
            pending = {}
            for index, song in enumerate(songs):
                if (not isinstance(song, dict) or song.get("instrument", "recorder") != "recorder"
                        or not isinstance(song.get("sheet"), str) or not song["sheet"].strip()):
                    continue
                key = song.get("id")
                if not isinstance(key, str) or not re.fullmatch(r"[a-zA-Z0-9_-]+", key):
                    key = f"local:{index}"
                pending[key] = song
            if not pending:
                raise ValueError("没有可载入的竖笛谱")
        except (ValueError, OSError, RecursionError) as exc:
            messagebox.showerror("载入失败", str(exc), parent=root)
            return
        library.clear()
        library.update(pending)
        search()
        status.set(f"已打开合集，共 {len(library)} 首。选曲后可以试听或导入所选。")

    def choose(songs):
        dialog = tk.Toplevel(root)
        dialog.title("选择要导入的竖笛谱")
        dialog.transient(root)
        dialog.configure(background=CREAM)
        selected = []
        listing = tk.Listbox(dialog, width=55, height=13, exportselection=False,
                             background=PAPER, foreground=INK, selectbackground=MINT,
                             selectforeground=TEAL, highlightbackground=LINE,
                             highlightcolor=TEAL, relief="flat", borderwidth=0,
                             font=("Microsoft YaHei UI", 10))
        listing.pack(fill="both", expand=True, padx=16, pady=(16, 10))
        for song in songs:
            listing.insert("end", f"{song.get('title','未命名')}   {song.get('author','')}   {song.get('id','')}")

        def accept(event=None):
            if listing.curselection():
                selected.append(songs[listing.curselection()[0]])
                dialog.destroy()

        listing.bind("<Double-1>", accept)
        ttk.Button(dialog, text="导入选中曲目", command=accept,
                   style="Catalog.Primary.TButton").pack(pady=(0, 14))
        dialog.grab_set()
        root.wait_window(dialog)
        return selected[0] if selected else None

    def save(paste=False, song=None):
        if download_in_progress:
            status.set("请等待当前下载完成")
            return
        targets = destinations()
        if not any(targets):
            status.set("请至少选择一个导入位置")
            return
        try:
            if song is not None:
                result = recorder_chart(song)
            elif paste:
                result = convert(root.clipboard_get(), choose)
            else:
                initial_dir = {"initialdir": str(downloads_dir)} if downloads_dir.is_dir() else {}
                path = filedialog.askopenfilename(
                    parent=root, filetypes=[("布谷小调", "*.json *.mid *.midi"), ("所有文件", "*")],
                    **initial_dir,
                )
                if not path:
                    return
                path = Path(path)
                if path.suffix.lower() in (".mid", ".midi"):
                    from bugu_midi import read_midi
                    result = arrangement(*read_midi(path.read_bytes(), path.stem))
                else:
                    result = convert(path.read_text(encoding="utf-8-sig"), choose)
            if result is None:
                return
            import_selected(result, targets)
        except (ValueError, OSError, tk.TclError, RecursionError) as exc:
            messagebox.showerror("导入失败", str(exc), parent=root)
            return
        root.destroy()

    def add_selected():
        selected = table.selection()
        if selected:
            song = library.get(selected[0]) or downloaded.get(selected[0])
            if song:
                save(song=song)

    source = ttk.Button(details, text="布谷小调 · 查看原谱", command=detail,
                        state="disabled", style="Catalog.Link.TButton")
    source.grid(row=0, column=1, padx=(8, 0))
    author_link = ttk.Button(details, command=open_author, style="Catalog.Link.TButton")
    author_link.grid(row=0, column=2, padx=(6, 0))
    author_link.grid_remove()

    download = ttk.Button(song_actions, text="下载并入库", command=start_download,
                          state="disabled", style="Catalog.Primary.TButton")
    download.pack(side="right")
    preview = ttk.Button(song_actions, text="试听", command=audition, width=8,
                         state="disabled", style="Catalog.Action.TButton")
    preview.pack(side="right", padx=(0, 8))
    add = ttk.Button(song_actions, text="导入所选", command=add_selected,
                     state="disabled", style="Catalog.Action.TButton")
    add.pack(side="right", padx=(0, 8))
    for label, action in (("导入 JSON/MIDI", save), ("粘贴 JSON", lambda: save(True)), ("浏览合集", connect)):
        ttk.Button(import_actions, text=label, command=action,
                   style="Catalog.Action.TButton").pack(side="left", padx=(0, 8))
    table.bind("<<TreeviewSelect>>", selection_changed)
    query.trace_add("write", search)
    table.bind("<Double-1>", detail)
    refresh = ttk.Button(search_bar, text="刷新目录", command=reload_catalog, style="Catalog.Action.TButton")
    refresh.grid(row=1, column=1)
    try:
        cached = load_catalog_cache()
    except (OSError, ValueError, RecursionError):
        cached = None
    if cached is None:
        search()
        reload_catalog()
    else:
        rows[:] = cached
        search()
        status.set("已加载本地目录。点击「刷新目录」获取最新曲目。")
    def follow_game():
        nonlocal top_timer
        # 只在游戏或曲库自身位于前台时置顶，切回游戏时不抢键盘焦点。
        on_top = app._game_active() or root.focus_displayof() is not None
        if bool(root.attributes("-topmost")) != on_top:
            root.attributes("-topmost", on_top)
        top_timer = root.after(250, follow_game)

    def cancel_follow(event):
        if event.widget is root:
            root.after_cancel(top_timer)

    root.after_idle(root.lift)
    top_timer = root.after(350, follow_game)
    root.bind("<Destroy>", cancel_follow, add="+")
    try:
        root.mainloop()
    finally:
        stop_preview(update_controls=False)
