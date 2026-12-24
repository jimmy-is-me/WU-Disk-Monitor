"""Windows desktop and unattended entry points."""
import datetime as dt
import json
import os
from pathlib import Path
import queue
import subprocess
import sys
import threading
import time
import tkinter as tk
from tkinter import ttk, filedialog, messagebox

import alerts
import appearance
import workspace_view
import organizer_ui
import space_map
import core
import dashboard
import webbrowser

PREFS = core.HOME / "preferences.json"
CONFIG = core.HOME / "daily.json"
TASK = "WU Disk Monitor Daily"


def amount(n):
    if n is None:
        return "—"
    for unit in ("B", "KiB", "MiB", "GiB", "TiB", "PiB"):
        if abs(n) < 1024:
            return f"{n:,.2f} {unit}" if unit != "B" else f"{n:,} B"
        n /= 1024
    return f"{n:,.2f} EiB"


def stamp(r):
    return dt.datetime.fromtimestamp(r["stamp"]).strftime("%Y-%m-%d %H:%M:%S")


def daily():
    if not CONFIG.exists():
        return 2
    try:
        settings = json.loads(CONFIG.read_text(encoding="utf8"))
        notify = settings.pop("notify", False)
        run_id = core.scan(**settings)
        if notify:
            alerts.notify(run_id)
        return 0
    except Exception as error:
        (core.HOME / "daily-error.txt").write_text(str(error), encoding="utf8")
        return 1


def schedule(settings, hour):
    args = ["schtasks", "/Create", "/TN", TASK, "/SC", "DAILY", "/ST", hour,
            "/TR", subprocess.list2cmdline([sys.executable, "--daily"]), "/IT", "/F"]
    if not settings:
        args = ["schtasks", "/Delete", "/TN", TASK, "/F"]
    elif not getattr(sys, "frozen", False):
        raise ValueError("請使用打包版 EXE 設定排程")
    if settings:
        dt.datetime.strptime(hour, "%H:%M")
        tmp = CONFIG.with_suffix(".tmp")
        tmp.write_text(json.dumps(settings), encoding="utf8")
    result = subprocess.run(args, capture_output=True, creationflags=subprocess.CREATE_NO_WINDOW)
    if result.returncode:
        raise ValueError(result.stderr.decode("mbcs", "replace"))
    if settings:
        tmp.replace(CONFIG)
    else:
        CONFIG.unlink(missing_ok=True)


class Window:
    def __init__(self, win):
        self.win = win
        win.title("WU Disk Monitor  |  硬碟空間成長監控   v1.4.0")
        win.geometry("1210x790")
        win.minsize(1050, 700)
        self.style = ttk.Style(win)
        self.style.theme_use("clam")
        self.db = core.connect()
        self.queue = queue.Queue()
        self.stop = threading.Event()
        self.busy = False
        self.folder = ""
        self.sort, self.desc = 2, True
        self.current = self.base = None
        self.runs = []
        self.dashboard_status = "就緒 · 選擇磁碟或資料夾開始掃描"
        self.scan_started = None
        self.icon_controls = []
        self.visible = []
        self.full_paths = {}
        self.dashboard_data = None
        self.volumes = []
        self.tooltip_window = None
        try:
            prefs = json.loads(PREFS.read_text(encoding="utf8"))
        except (OSError, ValueError):
            prefs = {}
        if not isinstance(prefs, dict):
            prefs = {}
        theme = prefs.get("appearance")
        self.theme = theme if theme in ("light", "dark") else "light"
        self.palette = appearance.PALETTES[self.theme]
        appearance.apply(self.style, self.palette)
        self.win.configure(bg=self.palette.background)
        self.unit = tk.StringVar(value=prefs.get("unit") if prefs.get("unit") in dashboard.UNITS else "MB")
        self.system = tk.BooleanVar(value=prefs.get("system", True))
        self.notify = tk.BooleanVar(value=prefs.get("notify", False))
        self.short = tk.BooleanVar(value=prefs.get("short", False))

        def line():
            bar = ttk.Frame(section)
            bar.pack(fill="x", padx=18, pady=4)
            return bar

        def label(text):
            ttk.Label(bar, text=text).pack(side="left", padx=4)

        def button(text, action, accent=False, icon=None):
            b = ttk.Button(bar, text=text, command=action,
                           style="Accent.TButton" if accent else "TButton")
            b.pack(side="left", padx=3)
            if icon:
                self.icon_controls.append((b, icon, accent))
            return b

        def field(text, value="", width=10, values=None):
            label(text)
            obj = (ttk.Entry(bar, width=width) if values is None else
                   ttk.Combobox(bar, values=values, width=width))
            obj.insert(0, value)
            obj.pack(side="left")
            return obj

        section = win
        bar = line()
        header = bar
        assets = Path(__file__).resolve().parent
        if (assets / "wu.png").exists():
            self.logo = tk.PhotoImage(file=assets / "wu.png")
            ttk.Label(bar, image=self.logo).pack(side="left", padx=(0, 8))
            win.iconphoto(True, self.logo)
        if core.WIN and (assets / "wu.ico").exists():
            win.iconbitmap(default=str(assets / "wu.ico"))
        identity = ttk.Frame(bar)
        identity.pack(side="left")
        ttk.Label(identity, text="WU Disk Monitor",
                  font=("Segoe UI", 21, "bold")).pack(anchor="w")
        ttk.Label(identity, text="硬碟空間成長監控", style="Status.TLabel").pack(anchor="w")
        ttk.Button(bar, text="Powered by WUMETAX",
                   command=lambda: webbrowser.open("https://wumetax.com/")).pack(side="right")
        self.theme_button = ttk.Button(bar, text="深色模式" if self.theme == "light" else "淺色模式",
                                       command=self.toggle_theme)
        self.theme_button.pack(side="right", padx=8)
        roots = [r[0] for r in self.db.execute("SELECT root FROM runs GROUP BY root ORDER BY max(id) DESC")]
        drives = os.listdrives() if core.WIN else []
        bar = line()
        self.scan_bar = bar
        self.path = field("範圍", roots[0] if roots else (drives[0] if drives else ""), 36, list(dict.fromkeys(roots+drives)))
        button("瀏覽", self.browse, icon="folder")
        button("讀取紀錄", self.history, icon="file")
        self.path.bind("<<ComboboxSelected>>", lambda e: self.history())
        button("立即掃描", self.start, True, "scan")
        button("取消", self.stop.set)
        bar = header
        label("單位")
        unit = self.unit_control = ttk.Combobox(bar, textvariable=self.unit, values=dashboard.UNITS, state="readonly", width=6)
        unit.pack(side="left")
        unit.bind("<<ComboboxSelected>>", self.change_view)
        button("進階設定", self.toggle_settings, icon="settings")
        self.advanced = ttk.Frame(win)
        section = self.advanced
        bar = line()
        self.exclude = field("排除（分號）", "", 26)
        self.delay = field("每百筆暫停 ms", "50", 6)
        self.days = field("保存天數", "90", 6)
        self.hour = field("每日", "09:00", 6)
        button("啟用／更新排程", lambda: self.plan(True))
        button("移除排程", lambda: self.plan(False))
        bar = line()
        ttk.Checkbutton(bar, text="略過資源回收筒與系統還原資料夾", variable=self.system,
                        command=self.save_prefs).pack(side="left")
        ttk.Checkbutton(bar, text="Windows 空間警示（1 GB／10%）", variable=self.notify,
                        command=self.save_prefs).pack(side="left")
        label("排除使用分號分隔，每百項暫停可降低 NAS 負載。保存期限依範圍套用。")
        section = win
        self.status = ttk.Label(win, style="Status.TLabel")
        self.status.pack(side="bottom", anchor="w", padx=20, pady=6)
        self.progress = ttk.Progressbar(win, mode="indeterminate")
        self.body = ttk.Frame(win)
        self.body.pack(fill="both", expand=True, padx=12, pady=6)
        self.rail = ttk.Frame(self.body, padding=(4, 10, 12, 0))
        self.rail.pack(side="left", fill="y")
        self.tabs = ttk.Notebook(self.body, style="Pages.TNotebook")
        self.tabs.pack(fill="both", expand=True)
        self.overview, self.growth, self.details = (ttk.Frame(self.tabs) for _ in range(3))
        self.tabs.add(self.overview, text="使用總覽")
        self.tabs.add(self.growth, text="成長比較")
        self.tabs.add(self.details, text="掃描排行")
        self.map_page = space_map.SpaceMap(self.tabs, self)
        self.tabs.add(self.map_page, text="空間分布")
        self.organizer = organizer_ui.Organizer(self.tabs, self)
        self.tabs.add(self.organizer, text="智慧整理")
        self.nav = {}
        for page, title, icon in ((self.overview, "使用總覽", "drive"),
                                  (self.map_page, "空間分布", "layers"),
                                  (self.details, "掃描排行", "layers"),
                                  (self.growth, "成長比較", "trend"),
                                  (self.organizer, "智慧整理", "folder")):
            if page in (self.overview, self.organizer):
                heading = "磁碟分析" if page == self.overview else "檔案工具"
                ttk.Label(self.rail, text=heading, style="Status.TLabel").pack(anchor="w", padx=10, pady=(15,6))
            control = ttk.Button(self.rail, text="  "+title, style="Nav.TButton",
                                 command=lambda selected=page: self.tabs.select(selected))
            control.pack(fill="x", pady=2)
            self.nav[page] = control
            self.icon_controls.append((control, icon, False))
        self.tabs.bind("<<NotebookTabChanged>>", self.sync_page)
        self.ring = tk.Canvas(self.overview, bg=self.palette.background, highlightthickness=0,
                              yscrollincrement=24)
        scroll = ttk.Scrollbar(self.overview, command=self.ring.yview)
        scroll.pack(side="right", fill="y")
        self.ring.configure(yscrollcommand=scroll.set)
        self.ring.pack(fill="both", expand=True)
        self.workspace = workspace_view.Workspace(self.ring, self)
        self.ring.bind("<Configure>", lambda e: self.workspace.draw())
        self.ring.bind("<MouseWheel>", lambda e: self.ring.yview_scroll(-int(e.delta/120), "units"))
        self.summary = ttk.Label(self.details, padding=(18,12), style="Status.TLabel")
        self.summary.pack(anchor="w")
        panels = ttk.Frame(self.details)
        panels.pack(fill="both", expand=True, padx=14, pady=(0,8))
        self.top_views = []
        for i, title in enumerate(("同層最大資料夾 Top 20", "最大檔案 Top 20", "副檔名佔比")):
            panel = ttk.LabelFrame(panels, text=title)
            panel.grid(row=0, column=i, sticky="nsew", padx=4)
            panels.columnconfigure(i, weight=1)
            tree = ttk.Treeview(panel, columns=("label", "size"), show="headings")
            tree.heading("label", text="名稱")
            tree.heading("size", text="容量")
            tree.column("label", width=145)
            tree.column("size", width=100, anchor="e")
            scroll = ttk.Scrollbar(panel, command=tree.yview)
            tree.configure(yscrollcommand=scroll.set)
            scroll.pack(side="right", fill="y")
            tree.pack(fill="both", expand=True)
            self.top_views.append(tree)
        panels.rowconfigure(0, weight=1)
        section = self.growth
        bar = line()
        ttk.Label(bar, text="比較兩次掃描，查看哪些資料夾增加或縮小。", style="Status.TLabel").pack(side="left")
        bar = line()
        self.date = field("快照日期", "", 12, [""])
        self.date.bind("<<ComboboxSelected>>", lambda e: self.history())
        button("篩選", self.history)
        self.combo = field("快照", "", 27, [])
        self.combo.configure(state="readonly")
        self.combo.bind("<<ComboboxSelected>>", self.select)
        self.compare = field("比較", "", 13, ["上次完整", "當日首筆", "一天前", "七天前", "三十天前", "自選 A→B"])
        self.custom = field("基準 A", "", 23, [])
        self.custom.configure(state="readonly")
        self.custom.bind("<<ComboboxSelected>>", self.select)
        self.compare.current(0)
        self.compare.configure(state="readonly")
        self.compare.bind("<<ComboboxSelected>>", self.select)
        bar = line()
        self.cards = []
        for _ in range(5):
            card = ttk.Label(bar, style="Card.TLabel", anchor="center")
            card.pack(side="left", expand=True, fill="x", padx=3)
            self.cards.append(card)
        self.chart = tk.Canvas(section, height=145, bg=self.palette.panel, highlightthickness=0)
        self.chart.pack(fill="x", padx=20)
        self.chart.bind("<Configure>", lambda e: self.draw())
        bar = line()
        self.mode = field("檢視", "", 16, core.MODES)
        self.mode.configure(state="readonly")
        self.mode.current(0)
        self.mode.bind("<<ComboboxSelected>>", lambda e: self.refresh())
        ttk.Button(bar, text="候選說明", command=lambda: messagebox.showinfo("重複檔候選",
                   "同大小不代表內容相同。此功能不讀取檔案內容。")).pack(side="left")
        self.query = field("搜尋", "", 14)
        self.query.bind("<Return>", lambda e: self.refresh())
        button("套用", self.refresh)
        bar = line()
        button("上一層", self.up)
        button("開啟位置", self.open_location)
        button("匯出 CSV／HTML", self.save)
        ttk.Checkbutton(bar, text="僅顯示名稱", variable=self.short, command=self.change_view).pack(side="left")
        self.info = ttk.Label(section)
        self.info.pack(anchor="w", padx=20)
        frame = ttk.Frame(section)
        frame.pack(fill="both", expand=True, padx=20)
        self.tree = tree = ttk.Treeview(frame, columns=core.COLS, show="headings")
        for i, col in enumerate(core.COLS):
            tree.heading(col, text=f"{col.split()[0]}（{self.unit.get()}）" if i in (1,2,3) else col, command=lambda i=i: self.order(i))
            tree.column(col, width=[320,125,120,146,160,140][i], anchor="e" if 1<=i<=3 else "w")
        for orient, side, axis in [("horizontal","bottom","x"), ("vertical","right","y")]:
            scroll = ttk.Scrollbar(frame, orient=orient, command=getattr(tree, axis+"view"))
            scroll.pack(side=side, fill=axis)
            tree.configure(**{axis+"scrollcommand":scroll.set})
        tree.pack(fill="both", expand=True)
        tree.bind("<Double-1>", self.enter)
        tree.bind("<Motion>", self.hover)
        tree.bind("<Leave>", self.hide_tip)
        tree.bind("<Button-3>", self.context_menu)
        self.apply_table_palette()
        self.apply_icons()
        win.protocol("WM_DELETE_WINDOW", self.close)
        win.after(80, self.poll)
        self.history()
        threading.Thread(target=lambda: self.queue.put(("volumes", dashboard.drive_capacities())),
                         daemon=True).start()

    def sync_page(self, event=None):
        active = self.tabs.select()
        for page, button in self.nav.items():
            button.configure(style="Active.Nav.TButton" if active == str(page) else "Nav.TButton")
        if active == str(self.organizer):
            self.scan_bar.pack_forget()
            self.advanced.pack_forget()
        elif not self.scan_bar.winfo_manager():
            self.scan_bar.pack(fill="x", padx=18, pady=4, before=self.body)

    def apply_icons(self):
        self.icons = {}
        for name in workspace_view.ICONS:
            self.icons[name] = workspace_view.widget_icon(self.win, name, self.palette.accent)
        self.icons["scan-primary"] = workspace_view.widget_icon(self.win, "scan", self.palette.on_accent)
        for button, icon, accent in self.icon_controls:
            button.configure(image=self.icons[icon+"-primary" if accent else icon], compound="left")
        for tab, icon in zip((self.overview, self.growth, self.details), ("drive", "trend", "layers")):
            self.tabs.tab(tab, image=self.icons[icon], compound="left")

    def show_dashboard_help(self):
        messagebox.showinfo("怎麼讀這個畫面",
                            "磁碟剩餘空間是整顆磁碟的數字。\n"
                            "排名和類型佔比只計算這次指定範圍內已掃描的檔案。\n"
                            "同範圍至少需要兩筆完整且可比的快照，才會顯示使用趨勢。\n"
                            "掃描採唯讀方式。進度以已查看項目呈現，沒有預先估算總數。")

    def update_dashboard_status(self, text):
        self.dashboard_status = text
        self.workspace.set_status(text)

    def apply_table_palette(self):
        for tree in (*self.top_views, self.tree):
            tree.tag_configure("stripe", background=self.palette.stripe)
        self.tree.tag_configure("growth", foreground=self.palette.increase)
        self.tree.tag_configure("reduction", foreground=self.palette.decrease)

    def toggle_theme(self):
        self.theme = "dark" if self.theme == "light" else "light"
        self.palette = appearance.PALETTES[self.theme]
        appearance.apply(self.style, self.palette)
        self.win.configure(bg=self.palette.background)
        self.ring.configure(bg=self.palette.background)
        self.chart.configure(bg=self.palette.background)
        self.theme_button.configure(text="深色模式" if self.theme == "light" else "淺色模式")
        self.apply_table_palette()
        self.apply_icons()
        self.render_dashboard()
        self.draw()
        self.save_prefs()

    def save_prefs(self):
        tmp = PREFS.with_suffix(".tmp")
        try:
            tmp.write_text(json.dumps(dict(unit=self.unit.get(), system=self.system.get(),
                                           short=self.short.get(), notify=self.notify.get(),
                                           appearance=self.theme)), encoding="utf8")
            tmp.replace(PREFS)
        except OSError as exc:
            messagebox.showerror("無法儲存偏好", str(exc))

    def change_view(self, event=None):
        self.save_prefs()
        self.render_dashboard()
        for i in (1, 2, 3):
            label = core.COLS[i].split()[0]
            self.tree.heading(core.COLS[i], text=f"{label}（{self.unit.get()}）")
        if not self.busy:
            folder = self.folder
            self.select(folder=folder)

    def toggle_settings(self):
        if self.tabs.select() == str(self.organizer):
            self.tabs.select(self.overview)
            self.sync_page()
        if self.advanced.winfo_ismapped():
            self.advanced.pack_forget()
        else:
            self.advanced.pack(fill="x", before=self.body)

    def offer_daily(self):
        if not CONFIG.exists() and messagebox.askyesno("每日快照",
                                                        "首次掃描已完成。啟用每日 09:00 快照？"):
            self.plan(True)

    def render_dashboard(self):
        for tree in self.top_views:
            tree.delete(*tree.get_children())
        self.workspace.draw()
        self.map_page.draw()
        if not self.current or not self.dashboard_data or self.dashboard_data[0] != self.current["id"]:
            self.summary.config(text="完成掃描後，這裡顯示完整 Top 20 與檔案類型。")
            return
        run = self.current
        note = f'{run["root"]}   ｜   {stamp(run)}   ｜   {run["status"]}'
        forecast = dashboard.runway(self.runs, run)
        if forecast is not None:
            note += f"   ｜   照目前速率約 {forecast:,.1f} 天用完"
        if run["status"] != "完整":
            note += "   ｜   以下僅列已掃描內容"
        self.summary.config(text=note)
        def fmt(n):
            return dashboard.size_text(n, self.unit.get())
        tops, extensions, _ = self.dashboard_data[1]
        for tree, rows in zip(self.top_views, tops):
            for i, (path, size) in enumerate(rows):
                tree.insert("", "end", values=(path, fmt(size)), tags=("stripe",) if i % 2 else ())
        denominator = sum(size for _, size in extensions)
        for i, (ext, size) in enumerate(extensions[:20]):
            share = f" · {size/denominator:.1%}" if denominator else ""
            self.top_views[2].insert("", "end", values=(ext, fmt(size) + share),
                                     tags=("stripe",) if i % 2 else ())

    def hide_tip(self, event=None):
        if self.tooltip_window:
            self.tooltip_window.destroy()
            self.tooltip_window = None
        self.tip_path = None

    def hover(self, event):
        row = self.tree.identify_row(event.y)
        path = self.full_paths.get(row) if self.tree.identify_column(event.x) == "#1" else None
        if path == getattr(self, "tip_path", None):
            return
        self.hide_tip()
        if path:
            self.tip_path = path
            self.tooltip_window = tip = tk.Toplevel(self.win)
            tip.overrideredirect(True)
            tip.geometry(f"+{event.x_root+14}+{max(0,event.y_root-32)}")
            ttk.Label(tip, text=os.path.join(self.current["root"], path),
                      wraplength=800, padding=5, relief="solid").pack()

    def context_menu(self, event):
        item = self.tree.identify_row(event.y)
        rel = self.full_paths.get(item)
        if not rel or self.busy:
            return
        self.tree.selection_set(item)
        menu = tk.Menu(self.win, tearoff=False)
        menu.add_command(label="開啟位置", command=self.open_location)

        def copy():
            self.win.clipboard_clear()
            self.win.clipboard_append(os.path.join(self.current["root"], rel))

        def exclude():
            if ";" in rel:
                messagebox.showinfo("無法加入排除", "路徑含有分號。請在進階設定使用萬用字元。")
                return
            literal = "".join({"[": "[[]", "*": "[*]", "?": "[?]"}.get(c, c) for c in rel)
            if self.exclude.get():
                self.exclude.insert("end", ";")
            self.exclude.insert("end", literal)
            if not self.advanced.winfo_ismapped():
                self.toggle_settings()

        menu.add_command(label="複製完整路徑", command=copy)
        menu.add_command(label="加入本次排除規則", command=exclude)
        menu.tk_popup(event.x_root, event.y_root)

    def close(self):
        if self.busy:
            self.stop.set()
            self.status.config(text="等待背景作業結束後請再關閉")
        else:
            self.db.close()
            self.win.destroy()

    def browse(self):
        if self.busy:
            return
        path = filedialog.askdirectory()
        if path:
            self.path.set(path)
            self.history()

    def settings(self):
        return dict(root=core.normalize(self.path.get()), exclude=";".join(filter(None, (self.exclude.get(), dashboard.SYSTEM if self.system.get() else ""))),
                    delay=int(self.delay.get()), days=int(self.days.get()))

    def confirm(self, title):
        opts = self.settings()
        if not 1 <= opts["days"] <= 36500 or not 0 <= opts["delay"] <= 60000:
            raise ValueError("保存 1–36500 天，暫停 0–60000 毫秒")
        if messagebox.askokcancel(title, "遞迴掃描，略過連結與離線檔\n"
                f'{opts["root"]}\n排除：{opts["exclude"] or "無"}\n'
                f'僅保留此範圍最近 {opts["days"]} 天的快照'):
            return opts

    def plan(self, enable):
        try:
            opts = self.confirm("設定每日 " + self.hour.get() + "（取代原設定）") if enable else None
            if enable and not opts:
                return
            if not enable and not messagebox.askyesno("排程", "移除每日排程？"):
                return
            if opts:
                opts["notify"] = self.notify.get()
            schedule(opts, self.hour.get())
            self.status.config(text="排程已更新" if enable else "已移除排程")
        except Exception as exc:
            messagebox.showerror("排程失敗", str(exc))

    def work(self, action, callback):
        if self.busy:
            return
        for control in (self.mode, self.combo, self.compare, self.path, self.query, self.unit_control, self.custom):
            control.state(["disabled"])
        self.busy = True
        self.stop.clear()
        self.status.config(text="背景處理中…")

        def run():
            try:
                result = action()
                self.queue.put((callback, result))
            except Exception as exc:
                self.queue.put((None, exc))
        threading.Thread(target=run, daemon=True).start()

    def poll(self):
        self.win.after(80, self.poll)
        while not self.queue.empty():
            cb, result = self.queue.get()
            if cb == "alert_error":
                messagebox.showwarning("Windows 通知無法送出", result)
                continue
            if cb == "volumes":
                self.volumes = result
                self.render_dashboard()
                continue
            if cb == "count":
                elapsed = round(time.monotonic() - self.scan_started) if self.scan_started is not None else 0
                note = f"掃描中 · 已查看 {result:,} 項 · {elapsed:,} 秒 · 可按取消"
                self.status.config(text=note)
                self.update_dashboard_status(note)
                continue
            self.busy = False
            self.progress.stop()
            self.progress.pack_forget()
            for control in (self.mode, self.combo, self.compare, self.path, self.query, self.unit_control, self.custom):
                control.state(["!disabled"])
            if cb:
                cb(result)
            else:
                message = "已取消掃描 · 沒有寫入未完成的快照" if isinstance(result, core.Cancelled) else "作業失敗 · 請查看下方狀態"
                self.update_dashboard_status(message)
                if self.tabs.select() == str(self.organizer):
                    self.organizer.summary.config(text="作業已中止，請查看下方訊息")
                self.status.config(text=message if isinstance(result, core.Cancelled) else str(result))

    def start(self):
        if self.busy:
            return
        try:
            opts = self.confirm("確認掃描範圍")
            if opts:
                first = not self.db.execute("SELECT 1 FROM runs LIMIT 1").fetchone()
                self.tabs.select(self.overview)
                self.scan_started = time.monotonic()
                self.update_dashboard_status("正在列舉檔案 · 程式可繼續操作，也可按取消")
                self.progress.pack(side="bottom", fill="x", padx=20, before=self.body)
                self.progress.start(12)

                def done(run_id):
                    self.scan_started = None
                    self.update_dashboard_status("掃描已完成 · 正在整理容量與排行")
                    self.path.set(opts["root"])
                    self.date.delete(0, "end")
                    self.history()
                    if self.notify.get():
                        def show_alert():
                            try:
                                alerts.notify(run_id)
                            except (OSError, subprocess.SubprocessError) as exc:
                                self.queue.put(("alert_error", str(exc)))
                        threading.Thread(target=show_alert, daemon=True).start()
                    if first and self.current and self.current["status"] == "完整" and core.WIN and getattr(sys, "frozen", False):
                        self.win.after(100, self.offer_daily)
                self.work(lambda: core.scan(**opts, stop=self.stop,
                          progress=lambda n: self.queue.put(("count", n))), done)
        except Exception as exc:
            messagebox.showerror("請檢查設定", str(exc))

    def history(self):
        if self.busy:
            return
        try:
            root = core.normalize(self.path.get()) if self.path.get() else ""
        except ValueError as exc:
            self.status.config(text=str(exc))
            return
        self.runs = list(self.db.execute("SELECT * FROM runs WHERE root=? ORDER BY stamp DESC", (root,)))
        date = self.date.get().strip()
        if date:
            try:
                if dt.date.fromisoformat(date).isoformat() != date:
                    raise ValueError
            except ValueError:
                self.status.config(text="請輸入 YYYY-MM-DD，或從快照日期選擇。")
                return
        self.date.configure(values=[""] + list(dict.fromkeys(stamp(r)[:10] for r in self.runs)))
        self.custom.configure(values=[f'{stamp(r)} #{r["id"]}' for r in self.runs])
        self.custom.set("")
        self.visible = [r for r in self.runs if stamp(r).startswith(date)]
        self.combo.configure(values=[f'{stamp(r)}  {r["status"]}  #{r["id"]}' for r in self.visible])
        if self.visible:
            self.combo.current(0)
        else:
            self.combo.set("")
        self.select()

    def select(self, event=None, folder=""):
        if self.busy:
            return
        self.folder = folder
        self.current = r = self.visible[self.combo.current()] if self.visible else None
        bases = core.baselines(self.runs, r) if r else [None]*3
        choice = self.compare.current()
        self.base = bases[[1, 0, 1, 2, 1, 1][choice]]
        if r and choice in (2, 4):
            day = dt.date.fromtimestamp(r["stamp"]) - dt.timedelta(days=1 if choice == 2 else 30)
            self.base = next((entry for entry in self.runs if dashboard.comparable(entry, r)
                              and dt.date.fromtimestamp(entry["stamp"]) == day), None)
        if r and choice == 5:
            selected = self.custom.current()
            candidate = self.runs[selected] if selected >= 0 else None
            self.base = candidate if dashboard.comparable(candidate, r) else None
        fmt = lambda value: dashboard.size_text(value, self.unit.get())
        values = [
            (fmt(r["used"]) + " / " + fmt(r["total"])) if r and r["total"] else "掃描後顯示",
            (fmt(r["size"]) or "範圍未完整") if r else "請先掃描",
        ]
        values += [dashboard.size_text(r["size"] - base["size"], self.unit.get(), True)
                   if base else "需可比快照" for base in bases]
        for card, title, value in zip(self.cards, ["已用 / 總容量","範圍邏輯量","當日成長","較上次","近 7 天"], values):
            card.config(text=title+"\n"+value)
        self.draw()
        self.render_dashboard()
        self.refresh()

    def draw(self):
        c = self.chart
        appearance.draw_panel(c, self.palette)
        if not self.current:
            c.create_text(18, 29, anchor="w", text="還沒有快照可以比較", fill=self.palette.ink,
                          font=("Microsoft JhengHei UI", 14, "bold"))
            c.create_text(18, 64, anchor="w", text="從「使用總覽」開始掃描，再用同範圍的第二筆完整快照比較。",
                          fill=self.palette.muted)
            return
        rows = [r for r in self.visible if r["stamp"] <= self.current["stamp"] and
                r["rules"] == self.current["rules"] and r["device"] == self.current["device"]][:60][::-1]
        scale = max([r["total"] or 0 for r in rows]+[r["size"] or 0 for r in rows]+[1])
        for j,(key,name,color) in enumerate([("total","總容量",self.palette.muted),("used","已用",self.palette.accent),("size","範圍",self.palette.decrease)]):
            c.create_text(6,14+24*j,text=name,fill=color,anchor="w")
            prev = None
            for i,r in enumerate(rows):
                if r[key] is None:
                    prev = None
                    continue
                x = 82+i*(c.winfo_width()-104)/max(len(rows)-1,1)
                y = 65-56*r[key]/scale
                if prev:
                    c.create_line(*prev,x,y,fill=color,width=2)
                c.create_oval(x-2,y-2,x+2,y+2,fill=color,outline="")
                prev = x,y
        if not rows:
            return
        c.create_text(80,80,anchor="w",fill=self.palette.muted,text=stamp(rows[0])+"   →   "+stamp(rows[-1])+"   依快照順序")
        daily = {}
        for entry in rows:
            daily[stamp(entry)[:10]] = entry
        changes = []
        for day, entry in daily.items():
            previous_day = (dt.date.fromisoformat(day) - dt.timedelta(days=1)).isoformat()
            before = daily.get(previous_day)
            if dashboard.comparable(before, entry):
                changes.append(entry["size"] - before["size"])
        c.create_text(6,115,anchor="w",text="每日成長",fill=self.palette.ink)
        if changes:
            scale = max(1, max(map(abs, changes)))
            for i, value in enumerate(changes):
                x = 82 + i * min(30, (c.winfo_width()-90)/len(changes))
                y = 117 - 22 * value / scale
                c.create_rectangle(x, min(y,117), x+8, max(y,117),
                                   fill=self.palette.increase if value>0 else self.palette.decrease, outline="")
        else:
            c.create_text(82,115,anchor="w",text="需要連續兩天的完整可比快照",fill=self.palette.ink)

    def refresh(self, output=None):
        if self.busy:
            return
        if not output:
            self.tree.delete(*self.tree.get_children())
        if not self.current:
            self.dashboard_data = None
            self.render_dashboard()
            self.status.config(text="選擇磁碟或資料夾後，按「立即掃描」。")
            self.info.config(text="")
            return
        mode = self.mode.current()
        if mode != 1:
            self.folder = ""
        args = self.current,self.base,mode,self.folder,self.query.get(),self.sort,self.desc
        unit = self.unit.get()
        need_dashboard = self.dashboard_data is None or self.dashboard_data[0] != self.current["id"]
        self.info.config(text=os.path.join(self.current["root"], self.folder)+"   ｜   "+
            ("基準 "+stamp(self.base) if self.base else "無可比基準")+"   ｜   雙擊資料夾深入")
        def fetch():
            db = core.connect()
            try:
                rows = core.report(db,*args,limit=-1 if output else 1001)
                if output:
                    if output.lower().endswith(".html"):
                        dashboard.write_html(output, rows, unit, f'{args[0]["root"]} ｜ {stamp(args[0])}')
                    else:
                        core.export(output, rows, unit)
                else:
                    return list(rows), dashboard.current_usage(db, args[0]["id"]) if need_dashboard else None
            finally:
                db.close()

        def display(rows):
            if output:
                self.status.config(text="已匯出 "+output)
                return
            rows, overview = rows
            if overview is not None:
                self.dashboard_data = self.current["id"], overview
            self.render_dashboard()
            self.full_paths.clear()
            for i, row in enumerate(rows[:1000]):
                path = os.path.basename(row[0]) if self.short.get() else row[0]
                values = [path] + [dashboard.size_text(row[i], unit, i == 2) for i in (1, 2, 3)] + [v or "" for v in row[4:]]
                tag = "growth" if (row[2] or 0) > 0 else "reduction" if (row[2] or 0) < 0 else ""
                item = self.tree.insert("", "end", values=values, tags=tuple(filter(None, (tag, "stripe" if i % 2 else ""))))
                self.full_paths[item] = row[0]
            skipped = self.dashboard_data[1][2]
            self.update_dashboard_status(f'{self.current["status"]} · {stamp(self.current)} · 略過 {skipped:,} 項')
            count = "僅顯示前 1,000 筆" if len(rows) > 1000 else f"{len(rows)} 筆"
            self.status.config(text=f'{self.current["status"]}  ｜  {count}  ｜  略過 {skipped:,} 項')
        self.work(fetch, display)

    def order(self, i):
        if self.busy:
            return
        self.desc = not self.desc if i == self.sort else True
        self.sort = i
        self.refresh()

    def selected(self):
        if self.tree.selection():
            return self.full_paths.get(self.tree.selection()[0])

    def enter(self, event):
        path = self.selected()
        if path and not self.busy and self.db.execute(
            "SELECT 1 FROM items WHERE run=? AND path=? AND kind='D'",
            (self.current["id"],path)).fetchone():
            self.folder = path
            self.mode.current(1)
            self.query.delete(0,"end")
            self.refresh()

    def up(self):
        if not self.busy:
            self.folder = os.path.dirname(self.folder)
            self.mode.current(1)
            self.refresh()

    def open_location(self):
        if self.selected():
            path = os.path.join(self.current["root"], self.selected())
            subprocess.Popen(["explorer.exe", "/select,", path])

    def save(self):
        if self.current and not self.busy:
            name = filedialog.asksaveasfilename(defaultextension=".csv",
                                                  filetypes=[("CSV", "*.csv"), ("HTML", "*.html")])
            if name:
                self.refresh(name)


if __name__ == "__main__":
    if "--daily" in sys.argv:
        sys.exit(daily())
    window = tk.Tk()
    app = Window(window)
    if "--smoke" in sys.argv:
        window.after(500, window.destroy)
    window.mainloop()
