"""Windows desktop and unattended entry points."""
import datetime as dt
import json
import os
from pathlib import Path
import queue
import subprocess
import sys
import threading
import tkinter as tk
from tkinter import ttk, filedialog, messagebox

import core

CONFIG = core.HOME / "daily.json"
TASK = "WU Disk Monitor Daily"
BLUE = "#006ec9"
INK = "#18334a"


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
        core.scan(**json.loads(CONFIG.read_text(encoding="utf8")))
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
        win.title("WU Disk Monitor  |  硬碟空間成長監控   v1.0.0")
        win.geometry("1210x790")
        win.minsize(1050, 700)
        win.configure(bg="white")
        style = ttk.Style()
        style.theme_use("clam")
        style.configure(".", font=("Microsoft JhengHei UI", 10), background="white", foreground=INK)
        style.configure("Treeview", rowheight=27, fieldbackground="white")
        style.configure("Treeview.Heading", background="#eaf3fb")
        style.configure("Accent.TButton", background=BLUE, foreground="white")
        style.map("Accent.TButton", background=[("active", "#075390")])
        self.db = core.connect()
        self.queue = queue.Queue()
        self.stop = threading.Event()
        self.busy = False
        self.folder = ""
        self.sort, self.desc = 2, True
        self.current = self.base = None

        def line():
            bar = ttk.Frame(win)
            bar.pack(fill="x", padx=18, pady=4)
            return bar

        def label(text):
            ttk.Label(bar, text=text).pack(side="left", padx=4)

        def button(text, action, accent=False):
            b = ttk.Button(bar, text=text, command=action,
                           style="Accent.TButton" if accent else "TButton")
            b.pack(side="left", padx=3)
            return b

        def field(text, value="", width=10, values=None):
            label(text)
            obj = (ttk.Entry(bar, width=width) if values is None else
                   ttk.Combobox(bar, values=values, width=width))
            obj.insert(0, value)
            obj.pack(side="left")
            return obj

        bar = line()
        ttk.Label(bar, text="WU Disk Monitor   硬碟空間成長監控",
                  font=("Microsoft JhengHei UI", 16, "bold")).pack(side="left")
        ttk.Label(bar, text="Powered by WUMETAX", foreground=BLUE).pack(side="right")
        roots = [r[0] for r in self.db.execute("SELECT root FROM runs GROUP BY root ORDER BY max(id) DESC")]
        drives = os.listdrives() if core.WIN else []
        bar = line()
        self.path = field("範圍", roots[0] if roots else "", 54, list(dict.fromkeys(roots+drives)))
        button("瀏覽", self.browse)
        button("讀取紀錄", self.history)
        button("開始掃描", self.start, True)
        button("取消", self.stop.set)
        bar = line()
        self.exclude = field("排除（分號）", "", 26)
        self.delay = field("每百筆暫停 ms", "50", 6)
        self.days = field("保存天數", "90", 6)
        self.hour = field("每日", "09:00", 6)
        button("啟用／更新排程", lambda: self.plan(True))
        button("移除排程", lambda: self.plan(False))
        bar = line()
        self.date = field("日期 YYYY-MM-DD", "", 12)
        button("篩選", self.history)
        self.combo = field("快照", "", 39, [])
        self.combo.configure(state="readonly")
        self.combo.bind("<<ComboboxSelected>>", self.select)
        self.compare = field("比較", "", 13, ["上次完整", "當日首筆", "七天前"])
        self.compare.current(0)
        self.compare.configure(state="readonly")
        self.compare.bind("<<ComboboxSelected>>", self.select)
        bar = line()
        self.cards = []
        for _ in range(5):
            card = ttk.Label(bar, background="#eff6fc", anchor="center", padding=9,
                             font=("Microsoft JhengHei UI", 11, "bold"))
            card.pack(side="left", expand=True, fill="x", padx=3)
            self.cards.append(card)
        self.chart = tk.Canvas(win, height=90, bg="white", highlightthickness=0)
        self.chart.pack(fill="x", padx=20)
        self.chart.bind("<Configure>", lambda e: self.draw())
        bar = line()
        self.mode = field("檢視", "", 16, core.MODES)
        self.mode.configure(state="readonly")
        self.mode.current(0)
        self.mode.bind("<<ComboboxSelected>>", lambda e: self.refresh())
        self.query = field("搜尋", "", 21)
        self.query.bind("<Return>", lambda e: self.refresh())
        button("套用", self.refresh)
        button("上一層", self.up)
        button("開啟位置", self.open_location)
        button("匯出全部 CSV", self.save)
        self.info = ttk.Label(win)
        self.info.pack(anchor="w", padx=20)
        self.status = ttk.Label(win, foreground=BLUE)
        self.status.pack(side="bottom", anchor="w", padx=20, pady=6)
        frame = ttk.Frame(win)
        frame.pack(fill="both", expand=True, padx=20)
        self.tree = tree = ttk.Treeview(frame, columns=core.COLS, show="headings")
        for i, col in enumerate(core.COLS):
            tree.heading(col, text=col, command=lambda i=i: self.order(i))
            tree.column(col, width=[320,125,120,146,160,140][i], anchor="e" if 1<=i<=3 else "w")
        for orient, side, axis in [("horizontal","bottom","x"), ("vertical","right","y")]:
            scroll = ttk.Scrollbar(frame, orient=orient, command=getattr(tree, axis+"view"))
            scroll.pack(side=side, fill=axis)
            tree.configure(**{axis+"scrollcommand":scroll.set})
        tree.pack(fill="both", expand=True)
        tree.bind("<Double-1>", self.enter)
        win.protocol("WM_DELETE_WINDOW", self.close)
        win.after(80, self.poll)
        self.history()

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
        return dict(root=core.normalize(self.path.get()), exclude=self.exclude.get(),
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
            schedule(opts, self.hour.get())
            self.status.config(text="排程已更新" if enable else "已移除排程")
        except Exception as exc:
            messagebox.showerror("排程失敗", str(exc))

    def work(self, action, callback):
        if self.busy:
            return
        for control in (self.mode, self.combo, self.compare, self.path, self.query):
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
            if cb == "count":
                self.status.config(text=f"已查看 {result:,} 筆")
                continue
            self.busy = False
            for control in (self.mode, self.combo, self.compare, self.path, self.query):
                control.state(["!disabled"])
            if cb:
                cb(result)
            else:
                self.status.config(text="已取消" if isinstance(result, core.Cancelled) else str(result))

    def start(self):
        if self.busy:
            return
        try:
            opts = self.confirm("確認掃描範圍")
            if opts:
                def done(_):
                    self.path.set(opts["root"])
                    self.date.delete(0, "end")
                    self.history()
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
        self.visible = [r for r in self.runs if stamp(r).startswith(self.date.get().strip())]
        self.combo.configure(values=[f'{stamp(r)}  {r["status"]}  #{r["id"]}' for r in self.visible])
        if self.visible:
            self.combo.current(0)
        else:
            self.combo.set("")
        self.select()

    def select(self, event=None):
        if self.busy:
            return
        self.folder = ""
        self.current = r = self.visible[self.combo.current()] if self.visible else None
        bases = core.baselines(self.runs, r) if r else [None]*3
        self.base = bases[[1,0,2][self.compare.current()]]
        values = [amount(r["used"])+" / "+amount(r["total"]), amount(r["size"])] if r else ["—"]*2
        values += [amount(r["size"]-b["size"]) if b else "—" for b in bases]
        for card, title, value in zip(self.cards, ["已用 / 總容量","範圍邏輯量","當日成長","較上次","近 7 天"], values):
            card.config(text=title+"\n"+value)
        self.draw()
        self.refresh()

    def draw(self):
        c = self.chart
        c.delete("all")
        if not self.current:
            return
        rows = [r for r in self.visible if r["stamp"] <= self.current["stamp"] and
                r["rules"] == self.current["rules"] and r["device"] == self.current["device"]][:60][::-1]
        scale = max([r["total"] or 0 for r in rows]+[r["size"] or 0 for r in rows]+[1])
        for j,(key,name,color) in enumerate([("total","總容量","#8594aa"),("used","已用",BLUE),("size","範圍","#008673")]):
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
        c.create_text(80,80,anchor="w",text=stamp(rows[0])+"   →   "+stamp(rows[-1])+"   依快照順序")

    def refresh(self, output=None):
        if self.busy:
            return
        if not output:
            self.tree.delete(*self.tree.get_children())
        if not self.current:
            self.status.config(text="尚未掃描或無符合日期的紀錄")
            self.info.config(text="")
            return
        mode = self.mode.current()
        if mode != 1:
            self.folder = ""
        args = self.current,self.base,mode,self.folder,self.query.get(),self.sort,self.desc
        self.info.config(text=os.path.join(self.current["root"], self.folder)+"   ｜   "+
            ("基準 "+stamp(self.base) if self.base else "無可比基準")+"   ｜   雙擊資料夾深入")
        def fetch():
            db = core.connect()
            try:
                rows = core.report(db,*args,limit=-1 if output else 1001)
                if output:
                    core.export(output, rows)
                else:
                    return list(rows)
            finally:
                db.close()

        def display(rows):
            if output:
                self.status.config(text="已匯出 "+output)
                return
            for row in rows[:1000]:
                self.tree.insert("", "end", values=[f"{v:,}" if isinstance(v,int) else
                                                     v if v is not None else "—" for v in row])
            self.status.config(text=("僅顯示前 1,000 筆" if len(rows)>1000 else f"{len(rows)} 筆")
                               +"   ｜   同大小不代表內容相同   ｜   部分掃描僅列已知資料")
        self.work(fetch, display)

    def order(self, i):
        if self.busy:
            return
        self.desc = not self.desc if i == self.sort else True
        self.sort = i
        self.refresh()

    def selected(self):
        if self.tree.selection():
            return self.tree.set(self.tree.selection()[0], core.COLS[0])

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
            name = filedialog.asksaveasfilename(defaultextension=".csv")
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
