"""在线曲库和随心弹共用的控件与配色。"""
from songbook import CREAM, TEAL, HONEY


def heading(parent,title,subtitle):
    import tkinter as tk
    from tkinter import ttk
    badge = tk.Canvas(parent,width=44,height=44,background=CREAM,highlightthickness=0)
    badge.create_oval(1,1,43,43,fill=TEAL,outline="")
    badge.create_text(22,21,text="♫",font=("Segoe UI Symbol",18,"bold"),fill=HONEY)
    badge.pack(side="left",padx=(0,12))
    titles=ttk.Frame(parent,style="Catalog.TFrame")
    titles.pack(side="left")
    ttk.Label(titles,text=title,style="Catalog.Title.TLabel").pack(anchor="w")
    ttk.Label(titles,text=subtitle,style="Catalog.Muted.TLabel").pack(anchor="w")


def destination(parent, title, variable):
    import tkinter as tk
    from PIL import Image, ImageDraw, ImageTk
    from songbook import PAPER, INK, LINE, MINT
    icons = []
    for checked in (False,True):
        im=Image.new("RGBA",(72,72))
        d=ImageDraw.Draw(im)
        d.rounded_rectangle((5,5,65,65),radius=17,fill=TEAL if checked else PAPER,
                            outline=TEAL if checked else LINE,width=5)
        if checked:
            d.line([(18,35),(30,47),(53,23)],fill=CREAM,width=8,joint="curve")
        icons.append(ImageTk.PhotoImage(im.resize((21,21),Image.Resampling.LANCZOS),master=parent))
    button=tk.Checkbutton(parent,text=title,variable=variable,indicatoron=False,
                          image=icons[0],selectimage=icons[1],compound="left",padx=8,pady=4,
                          relief="flat",offrelief="flat",overrelief="flat",background=CREAM,
                          foreground=INK,activebackground=MINT,activeforeground=TEAL,
                          selectcolor=MINT,cursor="hand2",font=("Microsoft YaHei UI",10,"bold"),
                          borderwidth=0,highlightthickness=0)
    button.icons=icons
    return button


def trash_icon(master):
    from PIL import Image, ImageDraw, ImageTk
    image=Image.new("RGBA",(60,60))
    d=ImageDraw.Draw(image)
    ink="#984f40"
    d.rounded_rectangle((12,19,48,54),6,outline=ink,width=5)
    for box in [(7,12,53,16),(22,4,38,8),(24,28,26,44),(34,28,36,44)]:
        d.rectangle(box,fill=ink)
    return ImageTk.PhotoImage(image.resize((20,20),Image.Resampling.LANCZOS),master=master)


def install(root, ttk):
    from PIL import Image, ImageDraw, ImageTk
    from songbook import CREAM, HONEY, INK, LINE, MINT, MUTED, PAPER, TEAL

    font = ("Microsoft YaHei UI", 10)
    style = ttk.Style(root)
    style.theme_use("clam")
    style.configure("Catalog.TFrame", background=CREAM)
    style.configure("Catalog.Title.TLabel", background=CREAM, foreground=INK,
                    font=("Microsoft YaHei UI", 20, "bold"))
    style.configure("Catalog.Muted.TLabel", background=CREAM, foreground=MUTED, font=font)
    style.configure("Catalog.Rule.TSeparator", background=LINE)
    style.configure(
        "Catalog.TEntry", font=font, padding=(12, 8), fieldbackground=PAPER,
        foreground=INK, insertcolor=INK, bordercolor=LINE, lightcolor=PAPER, darkcolor=PAPER,
    )
    style.map("Catalog.TEntry", bordercolor=[("focus", TEAL)])
    style.configure(
        "Catalog.Treeview", background=PAPER, fieldbackground=PAPER, foreground=INK,
        font=font, rowheight=max(32, round(25 * float(root.tk.call("tk", "scaling")))),
        borderwidth=0, padding=0,
    )
    style.map("Catalog.Treeview", background=[("selected", MINT)], foreground=[("selected", TEAL)])
    style.configure(
        "Catalog.Treeview.Heading", font=("Microsoft YaHei UI", 10, "bold"),
        background="#f3e8ce", foreground=INK, padding=(8, 8), relief="flat",
    )
    style.map("Catalog.Treeview.Heading", background=[("active", "#f3e8ce")])
    style.configure(
        "Catalog.Vertical.TScrollbar", background=TEAL, troughcolor="#f3e8ce",
        bordercolor=PAPER, lightcolor=TEAL, darkcolor=TEAL, arrowcolor=PAPER,
        relief="flat", arrowsize=10, borderwidth=0,
    )
    style.map("Catalog.Vertical.TScrollbar", background=[("active", "#338578")])

    images = []
    button_contents = style.layout("TButton")[0][1]["children"]
    for name, colors, foreground in (
        ("Danger", ("#fae3d7", "#f6ecd9", "#e6ad98", "#f6cbb9"), "#903f33"),
        ("Action", ("#f3e8ce", "#f8eedb", "#f2cf81", HONEY), INK),
        ("Primary", (TEAL, "#e9e2cf", "#19574e", "#338578"), CREAM),
    ):
        variants = []
        for color in colors:
            image = Image.new("RGBA", (38, 38))
            ImageDraw.Draw(image).rounded_rectangle((0, 0, 37, 37), radius=18, fill=color)
            variants.append(ImageTk.PhotoImage(image, master=root))
        images.extend(variants)
        normal, disabled, pressed, active = variants
        element = f"Catalog.{name}.background"
        style.element_create(
            element, "image", normal, ("disabled", disabled), ("pressed", pressed),
            ("active", active), border=18, padding=0, sticky="nsew",
        )
        name = f"Catalog.{name}.TButton"
        style.layout(name, [(element, {"sticky": "nsew", "children": button_contents})])
        style.configure(name, font=font, foreground=foreground, background=CREAM,
                        padding=(15, 6), width=0, focusthickness=1)
        style.map(name, foreground=[("disabled", MUTED)], background=[("disabled", CREAM)])

    style.configure("Catalog.Link.TButton", font=font, foreground=TEAL, background=CREAM,
                    lightcolor=CREAM, darkcolor=CREAM, bordercolor=CREAM, padding=(7, 2))
    style.map("Catalog.Link.TButton", foreground=[("disabled", MUTED)],
              background=[("active", MINT)], relief=[("pressed", "flat")])
    root.rhythm_images = images
    return images
