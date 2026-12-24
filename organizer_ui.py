"""File Organizer page for WU Disk Monitor."""
import os
from pathlib import Path
import tkinter as tk
from tkinter import ttk, filedialog, messagebox

import dashboard
import organizer


def known(name):
    if os.name == "nt":
        import winreg
        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER,
                    r"Software\Microsoft\Windows\CurrentVersion\Explorer\User Shell Folders") as key:
                value = {"Downloads": "{374DE290-123F-4565-9164-39C4925E467B}",
                         "Pictures": "My Pictures"}.get(name, name)
                return os.path.expandvars(winreg.QueryValueEx(key, value)[0])
        except OSError:
            pass
    return str(Path.home() / name)


class Organizer(ttk.Frame):
    def __init__(self, tabs, app):
        super().__init__(tabs, padding=(16, 10))
        self.app = app
        self.rows = []
        self.checked = set()
        self.source = tk.StringVar(value=known("Downloads"))
        self.prefix = tk.StringVar()
        self.method = tk.StringVar(value=organizer.MODES[0])
        self.signature = None

        def line():
            frame = ttk.Frame(self)
            frame.pack(fill="x", pady=5)
            return frame

        top = line()
        ttk.Label(top, text="智慧檔案整理", font=("Microsoft JhengHei UI", 18, "bold")).pack(side="left")
        ttk.Label(top, text="  WU File Organizer", style="Status.TLabel").pack(side="left")
        self.restore = ttk.Button(top, text="復原上次整理", command=self.reverse)
        self.restore.pack(side="right")
        locations = line()
        for label, key in [("下載", "Downloads"), ("桌面", "Desktop"), ("圖片", "Pictures")]:
            ttk.Button(locations, text=label, width=6,
                       command=lambda name=key: self.source.set(known(name))).pack(side="left", padx=2)
        ttk.Entry(locations, textvariable=self.source).pack(side="left", fill="x", expand=True, padx=6)
        ttk.Button(locations, text="瀏覽…", command=self.browse).pack(side="right")
        options = line()
        ttk.Label(options, text="分類依據  ").pack(side="left")
        self.mode = ttk.Combobox(options, textvariable=self.method, state="readonly",
                                 width=16, values=organizer.MODES)
        self.mode.pack(side="left")
        ttk.Label(options, text="    批次改名前綴  ").pack(side="left")
        ttk.Entry(options, textvariable=self.prefix, width=16).pack(side="left")
        self.preview_button = ttk.Button(options, text="預覽整理", command=self.preview,
                                         style="Accent.TButton")
        self.preview_button.pack(side="right")
        ttk.Label(line(), text="只整理第一層檔案。前綴留空保留原名，填入後會加上修改日期與流水號。重名自動加編號。",
                  style="Status.TLabel").pack(side="left")
        footer = ttk.Frame(self)
        footer.pack(side="bottom", fill="x", pady=(12, 0))
        self.action = ttk.Button(footer, text="整理已選檔案", command=self.apply,
                                 style="Accent.TButton", state="disabled")
        self.action.pack(side="right")
        ttk.Button(footer, text="取消作業", command=app.stop.set).pack(side="right", padx=8)
        self.summary = ttk.Label(footer, text="選擇資料夾後按「預覽整理」", style="Status.TLabel")
        self.summary.pack(side="left")
        box = ttk.Frame(self)
        box.pack(fill="both", expand=True)
        self.table = tree = ttk.Treeview(box, columns=("check","name","size","target"),
                                         show="headings", selectmode="browse")
        for key, label, width in zip(tree["columns"], ("全選","原檔名","容量","整理後的相對路徑"), (60,200,110,350)):
            tree.heading(key, text=label, anchor="w")
            tree.column(key, width=width, stretch=key in ("name","target"))
        tree.heading("check", command=self.toggle_all)
        for axis, side, orient in [("x","bottom","horizontal"),("y","right","vertical")]:
            bar = ttk.Scrollbar(box, orient=orient, command=getattr(tree, axis+"view"))
            bar.pack(side=side, fill=axis)
            tree.configure(**{axis+"scrollcommand":bar.set})
        tree.pack(fill="both", expand=True)
        tree.bind("<ButtonRelease-1>", lambda e: self.toggle(tree.identify_row(e.y)))
        tree.bind("<space>", lambda e: self.toggle(tree.focus()))
        for value in (self.source,self.prefix,self.method):
            value.trace_add("write", self.reset)

    def options(self):
        return self.source.get(), self.mode.current(), self.prefix.get()

    def reset(self, *_):
        self.table.delete(*self.table.get_children())
        self.rows = []
        self.checked.clear()
        self.signature = None
        self.action.state(["disabled"])
        self.summary.config(text="請先預覽整理結果")

    def browse(self):
        folder = filedialog.askdirectory()
        if folder:
            self.source.set(folder)

    def preview(self):
        if self.app.busy:
            return
        self.reset()
        args = self.options()
        self.summary.config(text="正在產生預覽…")

        def ready(result):
            if self.options() != args:
                return
            self.rows, self.skipped = result
            self.signature = args
            for i, row in enumerate(self.rows):
                relative = row.target.relative_to(row.source.parent)
                self.table.insert("", "end", iid=str(i), values=(
                    "☐", row.source.name, dashboard.size_text(row.identity[2], "自動"), str(relative)))
            self.update_summary()
            self.app.status.config(text="點選列以勾選檔案，按「全選」可切換全部。")

        self.app.work(lambda: organizer.preview(*args, stop=self.app.stop), ready)

    def update_summary(self):
        size = sum(self.rows[i].identity[2] for i in self.checked)
        self.summary.config(text=f"已選 {len(self.checked):,} / {len(self.rows):,} 份  ·  "
                                 f"{dashboard.size_text(size, '自動')}  ·  略過 {self.skipped:,} 項")
        self.action.state(["!disabled" if self.checked else "disabled"])

    def toggle(self, item):
        if item and not self.app.busy:
            index = int(item)
            self.checked.symmetric_difference_update({index})
            self.table.set(item, "check", "☑" if index in self.checked else "☐")
            self.update_summary()

    def toggle_all(self):
        if self.rows and not self.app.busy:
            all_selected = len(self.checked) == len(self.rows)
            self.checked = set() if all_selected else set(range(len(self.rows)))
            for item in self.table.get_children():
                self.table.set(item, "check", "☐" if all_selected else "☑")
            self.update_summary()

    def apply(self):
        if self.app.busy or not self.checked or self.signature != self.options():
            return
        selection = [self.rows[i] for i in sorted(self.checked)]
        if messagebox.askokcancel("確認整理", f"依預覽移動或改名 {len(selection)} 份檔案？\n"
                                  f"{selection[0].source.parent}\n已變更的檔案會略過。"):
            self.reset()
            self.summary.config(text="整理中…")
            self.app.work(lambda: organizer.execute(selection, self.app.stop), self.completed)

    def reverse(self):
        if self.app.busy:
            return

        def confirm(records):
            self.app.status.config(text="已讀取復原紀錄")
            if not records:
                messagebox.showinfo("復原", "目前沒有可復原的紀錄。")
            elif messagebox.askokcancel("復原上次整理",
                    f"將 {len(records)} 份檔案移回原處？\n{Path(records[0][1]).parent}\n"
                    "遇到同名或內容已變更時會停止處理該檔。"):
                self.reset()
                self.summary.config(text="復原中…")
                self.app.work(lambda: organizer.undo(records, self.app.stop), self.completed)
        self.app.work(organizer.latest, confirm)

    def completed(self, result):
        count, errors = result
        label = "已中止" if self.app.stop.is_set() else "作業完成"
        self.summary.config(text=f"{label}  ·  成功 {count:,} 份  ·  失敗 {len(errors):,} 份")
        self.app.status.config(text="需要更新磁碟快照時，請回到使用總覽重新掃描。")
        if errors:
            messagebox.showwarning("部分檔案未處理", "\n".join(errors[:8]))
