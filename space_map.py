"""Snapshot-only treemap of the twenty largest first-level folders."""
import tkinter as tk
from tkinter import ttk

from dashboard import size_text
from workspace_view import blend


def rectangles(rows, x, y, width, height):
    if not rows:
        return
    if len(rows) == 1:
        yield rows[0], x, y, width, height
        return
    total = sum(row[1] for row in rows)
    subtotal = 0
    for index, row in enumerate(rows[:-1], 1):
        subtotal += row[1]
        if subtotal >= total / 2:
            break
    if width >= height:
        pivot = width * subtotal / total
        yield from rectangles(rows[:index], x, y, pivot, height)
        yield from rectangles(rows[index:], x+pivot, y, width-pivot, height)
    else:
        pivot = height * subtotal / total
        yield from rectangles(rows[:index], x, y, width, pivot)
        yield from rectangles(rows[index:], x, y+pivot, width, height-pivot)


class SpaceMap(ttk.Frame):
    def __init__(self, tabs, app):
        super().__init__(tabs, padding=15)
        self.app = app
        ttk.Label(self, text="資料夾空間分布", font=("Microsoft JhengHei UI", 17, "bold")).pack(anchor="w")
        self.note = ttk.Label(self, style="Status.TLabel")
        self.note.pack(fill="x", pady=9)
        self.canvas = tk.Canvas(self, highlightthickness=0)
        self.canvas.pack(fill="both", expand=True)
        self.canvas.bind("<Configure>", lambda e: self.draw())

    def draw(self):
        c, app = self.canvas, self.app
        p = app.palette
        c.delete("all")
        c.configure(bg=p.background)
        data = app.dashboard_data
        rows = [] if not data or not app.current or data[0] != app.current["id"] else [
            row for row in data[1][0][0] if row[1] and row[1] > 0]
        if not rows:
            self.note.configure(text="請掃描含有非空子資料夾的範圍。")
            return
        total = sum(size for _, size in rows)
        description = (f'{app.current["status"]}  ·  第一層最大 {len(rows)} 個資料夾佔比  ·  '
                       '按區塊進入該資料夾的快照明細')
        self.note.configure(text=description)
        colors = ("#bc6030", "#276b71", "#595999", "#925064", "#597148", "#425c84")
        for i, ((path, size), x, y, w, h) in enumerate(rectangles(
                rows, 0, 0, c.winfo_width(), c.winfo_height())):
            if min(w,h) < 3:
                continue
            tag = f"folder{i}"
            caption = f"{size_text(size,app.unit.get())}   {size/total:.1%}"
            color = blend(colors[i % len(colors)], p.panel, .32 if app.theme == "dark" else .75)
            c.create_rectangle(x+1, y+1, x+w-1, y+h-1, fill=color, width=0, tags=tag)
            if w > 75 and h > 35:
                limit = max(3, int((w-26)/16))
                name = path if len(path) <= limit else path[:limit-1]+"…"
                c.create_text(x+11,y+10,anchor="nw",text=name,fill=p.ink,
                              font=("Microsoft JhengHei UI",11,"bold"),tags=tag)
                if w > 165 and h > 68:
                    c.create_text(x+11,y+39,anchor="nw",text=caption,fill=p.ink,tags=tag)
            c.tag_bind(tag,"<Enter>",lambda e,t=path+"    "+caption: self.note.configure(text=t))
            c.tag_bind(tag,"<Leave>",lambda e: self.note.configure(text=description))
            c.tag_bind(tag,"<Button-1>",lambda e,folder=path: self.open(folder))

    def open(self, folder):
        app = self.app
        if not app.busy:
            app.folder = folder
            app.mode.current(1)
            app.query.delete(0, "end")
            app.tabs.select(app.growth)
            app.refresh()
