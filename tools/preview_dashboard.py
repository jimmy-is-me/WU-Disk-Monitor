"""Capture the Windows dashboard using synthetic fixtures only."""
import ctypes
import os
from pathlib import Path
import sys
import tempfile
import time

from PIL import ImageGrab

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import core
import monitor


def main():
    out = Path(sys.argv[1]).resolve()
    out.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as tmp:
        base = Path(tmp)
        core.HOME = base / "data"
        monitor.PREFS = core.HOME / "preferences.json"
        root = base / "範例資料"
        root.mkdir()
        folders = (("專案存檔", "zip", 26800), ("相片圖庫", "jpg", 17100),
                   ("原始影片", "mp4", 12400), ("歷年報表", "xlsx", 3820),
                   ("本機備份", "zip", 8120), ("文件", "pdf", 1280))
        db = core.connect()
        with db:
            start = time.time() - 12 * 86400
            for i, usage in enumerate((315, 328, 323, 360, 357, 380, 373, 399, 407)):
                run = db.execute("INSERT INTO runs VALUES(NULL,?,?,?,?,?,?,?,?)",
                    (str(root), "demo", "demo", start + i * 1.5 * 86400,
                     "完整", 512_000_000_000, usage*1_000_000_000,
                     sum(n for _,_,n in folders)*1_000_000)).lastrowid
                for folder, ext, size_mb in folders:
                    name = os.path.join(folder, f"範例.{ext}")
                    size = size_mb*1_000_000
                    db.executemany("INSERT INTO items VALUES(?,?,?,?,?,?,?,?)", (
                        (run,folder,"","D",size,size,start,"完整"),
                        (run,name,folder,"F",size,size,start,""),
                    ))
        db.close()
        win = monitor.tk.Tk()
        win.geometry("1210x790+0+0")
        win.attributes("-topmost", True)
        app = monitor.Window(win)
        def capture(name):
            deadline = time.monotonic()+5
            while time.monotonic()<deadline:
                win.update()
                if not app.busy:
                    break
                time.sleep(.02)
            if app.busy or not app.dashboard_data:
                raise RuntimeError("Synthetic dashboard did not load")
            win.update()
            time.sleep(.25)
            hwnd = ctypes.windll.user32.GetAncestor(win.winfo_id(), 2)
            image = ImageGrab.grab(window=hwnd)
            image.save(out / name)
        try:
            capture("dashboard-light.png")
            app.toggle_theme()
            capture("dashboard-dark.png")
            app.tabs.select(app.map_page)
            capture("map-dark.png")
            for name in ("旅遊照片.jpg", "年度報告.pdf", "影片剪輯.mp4", "薪資範例.xlsx", "工作筆記.txt"):
                (root / name).write_bytes(b"demo" * 1000)
            app.tabs.select(app.organizer)
            app.organizer.source.set(str(root))
            app.organizer.preview()
            capture("organizer-dark.png")
            app.organizer.toggle_all()
            app.toggle_theme()
            capture("organizer-light.png")
        finally:
            app.db.close()
            win.destroy()


if __name__ == "__main__":
    main()
