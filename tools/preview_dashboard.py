"""Capture the Windows dashboard using synthetic fixtures only."""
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
            x,y = win.winfo_rootx(),win.winfo_rooty()
            image = ImageGrab.grab(bbox=(x,y,x+win.winfo_width(),y+win.winfo_height()))
            image.save(out / name)
        try:
            capture("dashboard-light.png")
            app.toggle_theme()
            capture("dashboard-dark.png")
        finally:
            app.db.close()
            win.destroy()


if __name__ == "__main__":
    main()
