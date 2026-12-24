"""Native dashboard with rounded, layered cards and locally drawn icons."""
import datetime as dt
import math
import os
import tkinter as tk

import dashboard


ICONS = {
    "drive": (((2, 14), (5, 5), (19, 5), (22, 14), (22, 20), (2, 20), (2, 14), (22, 14)),
              ((5, 17), (7, 17)), ((10, 17), (12, 17))),
    "trend": (((3, 4), (3, 20), (22, 20)), ((6, 15), (11, 10), (15, 12), (21, 6))),
    "folder": (((2, 7), (9, 7), (12, 10), (22, 10), (22, 20), (2, 20), (2, 7)),),
    "file": (((5, 3), (15, 3), (20, 8), (20, 21), (5, 21), (5, 3)),
             ((15, 3), (15, 8), (20, 8)), ((8, 13), (16, 13)), ((8, 17), (15, 17))),
    "layers": (((2, 8), (12, 3), (22, 8), (12, 13), (2, 8)),
               ((2, 12), (12, 17), (22, 12)), ((2, 16), (12, 21), (22, 16))),
    "scan": (((8, 3), (3, 3), (3, 8)), ((16, 3), (21, 3), (21, 8)),
             ((3, 16), (3, 21), (8, 21)), ((21, 16), (21, 21), (16, 21)),
             ((5, 12), (19, 12))),
    "settings": (((3, 6), (21, 6)), ((3, 12), (21, 12)), ((3, 18), (21, 18)),
                 ((8, 3), (8, 9)), ((16, 9), (16, 15)), ((10, 15), (10, 21))),
    "arrow": (((5, 12), (19, 12), (13, 6)), ((19, 12), (13, 18))),
}


def widget_icon(master, name, color):
    """Rasterize small original line icons for ordinary Tk controls."""
    image = tk.PhotoImage(master=master, width=20, height=20)
    for shape in ICONS[name]:
        for (ax, ay), (bx, by) in zip(shape, shape[1:]):
            steps = max(abs(bx-ax), abs(by-ay))
            for n in range(steps+1):
                x = round((ax+(bx-ax)*n/steps)*.75)
                y = round((ay+(by-ay)*n/steps)*.75)
                image.put(color, to=(x, y, x+2, y+2))
    return image


def blend(a, b, amount):
    a = tuple(int(a[i:i+2], 16) for i in (1, 3, 5))
    b = tuple(int(b[i:i+2], 16) for i in (1, 3, 5))
    return "#{:02x}{:02x}{:02x}".format(*(round(x+(y-x)*amount) for x, y in zip(a,b)))


def rounded_points(x, y, w, h, r):
    return (x+r,y, x+r,y, x+w-r,y, x+w-r,y, x+w,y, x+w,y+r,
            x+w,y+r, x+w,y+h-r, x+w,y+h-r, x+w,y+h, x+w-r,y+h,
            x+w-r,y+h, x+r,y+h, x+r,y+h, x,y+h, x,y+h-r,
            x,y+h-r, x,y+r, x,y+r, x,y)


class Workspace:
    def __init__(self, canvas, app):
        self.c = canvas
        self.app = app
        self.period = 30

    def text(self, x, y, value, size=10, bold=False, color=None, anchor="nw", width=0, tags=()):
        return self.c.create_text(x, y, text=value, anchor=anchor, width=width, tags=tags,
                                  fill=color or self.app.palette.ink,
                                  font=("Microsoft JhengHei UI", size, "bold" if bold else "normal"))

    def icon(self, x, y, name, color):
        for shape in ICONS[name]:
            self.c.create_line(*(v for a,b in shape for v in (x+a*.82,y+b*.82)),
                               fill=color, width=1.6, capstyle="round", joinstyle="round")

    def card(self, x, y, w, h, tone=0):
        p = self.app.palette
        self.c.create_polygon(rounded_points(x+1,y+4,w,h,16), smooth=True, splinesteps=12,
                              fill=blend(p.background,p.ink,.105), outline="")
        self.c.create_polygon(rounded_points(x,y,w,h,16), smooth=True, splinesteps=12,
                              fill=p.panel, outline=p.edge)
        if self.app.theme == "light":
            tint = "#b7a88f" if tone == 0 else "#ead5a9"
            colors = (blend(p.panel,tint,.48), blend(p.panel,tint,.11))
        else:
            colors = (blend(p.panel,p.selected,.7 if tone == 0 else .32), p.panel)
        for a in range(1, h-1, 2):
            b = min(a+2, h-1)
            corner = max(17-a,b-h+17,0)
            inset = max(1, 17-math.sqrt(max(0,17**2-corner**2)))
            color = blend(*colors, a/h)
            self.c.create_rectangle(x+inset,y+a,x+w-inset,y+b, width=0, fill=color)

    def heading(self, x, y, icon, title):
        p = self.app.palette
        self.c.create_polygon(rounded_points(x,y,30,29,8), smooth=True, fill=p.selected, outline="")
        self.icon(x+5,y+4,icon,p.accent)
        self.text(x+41,y+2,title,12,True)

    def link(self, x, y, label, tag, action):
        self.text(x,y,label,9,True,self.app.palette.accent,anchor="ne",tags=(tag,))
        self.c.tag_bind(tag,"<Button-1>",lambda event: action())
        self.c.tag_bind(tag,"<Enter>",lambda event: self.c.configure(cursor="hand2"))
        self.c.tag_bind(tag,"<Leave>",lambda event: self.c.configure(cursor=""))

    def fmt(self, value, signed=False):
        return dashboard.size_text(value, self.app.unit.get(), signed=signed)

    def draw(self):
        c, app = self.c, self.app
        w, h = c.winfo_width(), c.winfo_height()
        if w < 700 or h < 250:
            return
        c.delete("all")
        c.configure(cursor="")
        p = app.palette
        margin, gap = 16, 14
        inner = w-2*margin
        banner = blend(p.background,p.selected,.7)
        c.create_polygon(rounded_points(margin,9,inner,36,11), smooth=True, fill=banner, outline="")
        self.icon(margin+10,17,"scan",p.accent)
        self.status = self.text(margin+40,17,"",10,True,tags=("scan-status",))
        self.set_status(app.dashboard_status)
        self.link(w-margin-11,18,"資料與掃描說明 ↗","help",app.show_dashboard_help)
        y = 57
        top = max(240,min(320,round((h-58)*.48)))
        lower = y+top+gap
        bottom = max(238,h-lower-margin)
        left = round(inner*.35)
        bottom_left = round(inner*.55)
        self.card(margin,y,left,top)
        self.card(margin+left+gap,y,inner-left-gap,top,1)
        self.card(margin,lower,bottom_left,bottom,1)
        self.card(margin+bottom_left+gap,lower,inner-bottom_left-gap,bottom)
        run = app.current
        data = app.dashboard_data
        data = data[1] if run and data and data[0] == run["id"] else None
        self.capacity(margin+17,y+15,left-34,top-30,run)
        self.trend(margin+left+gap+17,y+15,inner-left-gap-34,top-30,run)
        self.rank(margin+17,lower+14,bottom_left-34,bottom-28,data)
        self.distribution(margin+bottom_left+gap+17,lower+14,inner-bottom_left-gap-34,bottom-28,data)
        c.configure(scrollregion=(0,0,w,lower+bottom+margin))

    def set_status(self, text):
        if hasattr(self,"status"):
            self.c.itemconfigure(self.status,text=text)

    def capacity(self,x,y,w,h,run):
        p = self.app.palette
        self.heading(x,y,"drive","磁碟剩餘空間")
        total = run["total"] if run else None
        used = run["used"] if run else None
        if not run:
            self.text(x,y+48,"等待第一次掃描",21,True)
            self.text(x,y+89,"選擇磁碟或資料夾，按「立即掃描」。",10,color=p.muted,width=w)
            for i,(root,usage) in enumerate(self.app.volumes[:2]):
                self.text(x,y+147+i*26,root,10,True)
                self.text(x+w,y+147+i*26,"可用 "+self.fmt(usage.free),10,anchor="ne")
            return
        if total and used is not None:
            free = max(0,total-used)
            ratio = min(1,max(0,used/total))
            self.text(x,y+43,self.fmt(free),25,True)
            self.text(x,y+87,"已用 "+self.fmt(used),10,color=p.muted)
            self.text(x+w,y+87,f"{ratio:.0%}",10,True,anchor="ne")
            self.c.create_line(x+3,y+116,x+w-3,y+116,fill=p.track,width=7,capstyle="round")
            if ratio:
                self.c.create_line(x+3,y+116,x+3+(w-6)*ratio,y+116,
                                   fill=p.increase if ratio>.9 else p.accent,width=7,capstyle="round")
            self.text(x,y+132,"總容量 "+self.fmt(total),9,color=p.muted)
        else:
            self.text(x,y+49,"容量資料未取得",19,True)
        root = run["root"]
        limit = max(20, int(w/8))
        if len(root) > limit:
            root = root[:12] + "…" + root[-(limit-13):]
        self.text(x,y+h-58,root,9,True,width=w)
        status = run["status"]
        caption = "範圍邏輯量 "+self.fmt(run["size"]) if run["size"] is not None else "總量須完整掃描後才能確認"
        self.text(x,y+h-22,f"{status}  ·  {caption}",9,color=p.muted,width=w)

    def trend(self,x,y,w,h,run):
        p, c = self.app.palette, self.c
        self.heading(x,y,"trend","磁碟使用趨勢")
        if not run:
            self.text(x,y+55,"累積快照後，就能看出空間變化",15,True,width=w)
            self.text(x,y+89,"至少兩筆相同範圍的完整快照才會畫出趨勢。",10,color=p.muted,width=w)
            return
        for i,days in enumerate((7,30,90)):
            label = f"● {days} 天" if days==self.period else f"{days} 天"
            self.link(x+w-(2-i)*58,y+7,label,f"days-{days}",lambda d=days:self.change_period(d))
        self.text(x,y+44,"同範圍可比快照 · 磁碟已用空間",9,color=p.muted)
        cutoff = run["stamp"]-self.period*86400
        rows = [r for r in reversed(self.app.runs) if cutoff<=r["stamp"]<=run["stamp"]
                and (r["id"]==run["id"] or dashboard.comparable(r,run))
                and r["status"]=="完整" and r["used"] is not None and r["total"]==run["total"]][-60:]
        if len(rows)<2:
            self.text(x,y+84,"此期間還沒有兩筆可比容量資料",13,True,width=w)
            self.text(x,y+118,"可在「成長比較」檢查基準，或稍後再次掃描。",9,color=p.muted,width=w)
            return
        left,right,high,base = x+69,x+w-4,y+76,y+h-22
        values = [r["used"] for r in rows]
        lo,hi = min(values),max(values)
        spread = max(hi-lo,1)
        for t in (0,.5,1):
            yy = base-(base-high)*t
            c.create_line(left,yy,right,yy,fill=p.edge,dash=(2,4))
            self.text(left-8,yy,self.fmt(round(lo+t*spread)),8,color=p.muted,anchor="e")
        first,last = rows[0]["stamp"],rows[-1]["stamp"]
        points = [(left+(right-left)*(r["stamp"]-first)/max(last-first,.001),
                   base-(base-high)*(r["used"]-lo)/spread) for r in rows]
        if len(set(xx for xx,_ in points)) > 1:
            c.create_polygon(left,base,*(v for point in points for v in point),right,base,
                             fill=blend(p.panel,p.selected,.82),outline="")
        c.create_line(*(v for point in points for v in point),fill=p.accent,width=2)
        for i,((xx,yy), row) in enumerate(zip(points, rows)):
            tag=f"datum-{i}"
            c.create_oval(xx-4,yy-4,xx+4,yy+4,fill=p.accent,width=0,tags=(tag,))
            c.tag_bind(tag,"<Enter>",lambda event,r=row: self.chart_hint(x,y+44,r))
            c.tag_bind(tag,"<Leave>",lambda event: c.delete("chart-hint"))
        self.text(left,base+6,dt.datetime.fromtimestamp(first).strftime("%m/%d"),8,color=p.muted)
        self.text(right,base+6,dt.datetime.fromtimestamp(last).strftime("%m/%d"),8,color=p.muted,anchor="ne")

    def chart_hint(self,x,y,run):
        p = self.app.palette
        self.c.delete("chart-hint")
        label = dt.datetime.fromtimestamp(run["stamp"]).strftime("%m/%d %H:%M") + "  ·  已用 " + self.fmt(run["used"])
        item = self.text(x,y,label,9,True,tags=("chart-hint",))
        left,top,right,bottom=self.c.bbox(item)
        box=self.c.create_rectangle(left-3,top-2,right+3,bottom+2,fill=p.panel,
                                    width=0,tags=("chart-hint",))
        self.c.tag_lower(box,item)

    def change_period(self, days):
        self.period = days
        self.draw()

    def rank(self,x,y,w,h,data):
        p = self.app.palette
        self.heading(x,y,"folder","空間主要來源")
        self.link(x+w,y+7,"查看完整排行 ↗","rank-detail",
                  lambda: self.app.tabs.select(self.app.details))
        if not data:
            self.text(x,y+56,"掃描後列出最大資料夾與檔案",12,True,width=w)
            self.text(x,y+90,"以掃描範圍內的檔案邏輯大小排行。",10,color=p.muted,width=w)
            return
        if not any(data[0]):
            self.text(x,y+64,"此範圍沒有可排行的項目",12,True,width=w)
        for col,(kind,title,rows) in enumerate(zip(("folder","file"),("最大資料夾","最大檔案"),data[0])):
            cw=(w-18)/2
            xx=x+col*(cw+18)
            self.icon(xx,y+48,kind,p.accent)
            self.text(xx+25,y+48,title,10,True)
            for i,(path,size) in enumerate(rows[:max(3,min(6,int((h-73)/29)))]):
                yy=y+77+i*29
                name=os.path.basename(path)
                limit=max(7,int((cw-94)/10))
                if len(name)>limit:
                    name=name[:limit-1]+"…"
                self.text(xx,yy,f"{i+1:02d}",8,color=p.muted)
                self.text(xx+22,yy-1,name,9)
                self.text(xx+cw,yy-1,self.fmt(size),9,True,anchor="ne")
                self.c.create_line(xx,yy+20,xx+cw,yy+20,fill=p.edge)

    def distribution(self,x,y,w,h,data):
        p = self.app.palette
        self.heading(x,y,"layers","檔案類型分布")
        if not data or not data[1]:
            self.text(x,y+55,"掃描後顯示各副檔名使用量",12,True,width=w)
            self.text(x,y+92,"百分比以已掃描檔案的邏輯大小計算。",10,color=p.muted,width=w)
            return
        total=sum(size for _,size in data[1])
        for i,(ext,size) in enumerate(data[1][:max(3,min(5,int((h-53)/41)))]):
            yy=y+48+i*41
            ratio=size/total if total else 0
            label=ext.upper() if len(ext)<=15 else ext[:14]+"…"
            self.text(x,yy,label,9,True)
            self.text(x+w,yy,f"{ratio:.1%}  ·  {self.fmt(size)}",9,anchor="ne")
            self.c.create_line(x+2,yy+25,x+w-2,yy+25,fill=p.track,width=4,capstyle="round")
            if ratio:
                self.c.create_line(x+2,yy+25,x+2+(w-4)*ratio,yy+25,fill=p.accent,width=4,capstyle="round")
