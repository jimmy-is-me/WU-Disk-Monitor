import csv
import datetime as dt
import os
from pathlib import Path
import tempfile
import threading
import time
import unittest
from unittest.mock import patch

import alerts
import core
import monitor
import dashboard


class TestSnapshots(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name) / "繁中"
        self.root.mkdir()
        self.patch = patch.object(core, "HOME", Path(tmp.name) / "db")
        self.patch.start()
        self.addCleanup(self.patch.stop)
        self.db = core.connect()
        self.addCleanup(self.db.close)

    def history(self):
        return list(self.db.execute("SELECT * FROM runs ORDER BY stamp DESC"))

    def test_growth(self):
        sub = self.root / "圖片"
        sub.mkdir()
        f = sub / "一"
        f.write_bytes(b"123")
        removed = self.root / "old"
        removed.write_bytes(b"12")
        core.scan(self.root)
        f.write_bytes(b"12345678")
        removed.unlink()
        (self.root / "=new").write_bytes(b"12345678")
        core.scan(self.root)
        runs = self.history()
        now, before = runs
        self.assertEqual(core.baselines(runs, now)[1], before)
        self.assertEqual(now["size"] - before["size"], 11)
        self.assertEqual(list(core.report(self.db,now,before))[0][2], 5)
        rows = list(core.report(self.db,now,before,2))
        self.assertEqual({r[0]:r[2] for r in rows}, {"=new":8, "old":-2, os.path.join("圖片","一"):5})
        self.assertEqual(len(list(core.report(self.db,now,before,6))), 2)
        out = self.root / "報表.csv"
        core.export(out, rows)
        with out.open(encoding="utf-8-sig") as fp:
            self.assertIn("'=new", [r[0] for r in csv.reader(fp)])
        core.scan(self.root, exclude="圖片")
        self.assertIsNone(core.baselines(self.history(), self.history()[0])[1])

    def test_large_and_long(self):
        sub = self.root
        for i in range(6):
            sub = sub / ("data" * 11)
            os.mkdir(core.extended(str(sub)))
        core.scan(self.root)
        name = core.extended(str(sub / "big.bin"))
        try:
            with open(name, "wb") as f:
                f.truncate(104857600)
            core.scan(self.root)
            now, old = self.history()
            self.assertEqual(list(core.report(self.db,now,old,4))[0][2],104857600)
        finally:
            if os.path.exists(name):
                os.unlink(name)
            while sub != self.root:
                os.rmdir(core.extended(str(sub)))
                sub = sub.parent

    def test_existing_snapshot_and_export_units(self):
        (self.root / "a.bin").write_bytes(b"123")
        run = core.scan(self.root)
        (self.root / "sub").mkdir()
        core.scan(self.root)
        before, after = reversed(self.history())
        self.assertEqual(before["id"], run)
        self.assertTrue(dashboard.comparable(before, after))
        self.assertEqual(dashboard.current_usage(self.db, run)[1], [(".bin", 3)])
        core.scan(self.root, exclude=dashboard.SYSTEM)
        self.assertFalse(dashboard.comparable(after, self.history()[0]))
        out = self.root / "units.csv"
        core.export(out, [("a.bin", 123, 123, 123, "", "")], "MB")
        with out.open(encoding="utf-8-sig") as fp:
            headers, row = csv.reader(fp)
        self.assertEqual(headers[1], "邏輯 Bytes")
        self.assertEqual(row[1], "123")
        self.assertEqual(row[7], "'+0.00 MB")
        self.assertEqual(dashboard.size_text(-1500000), "−1.50 MB")

    def test_growth_notification_conditions(self):
        sub = self.root / "logs"
        sub.mkdir()
        earlier = dt.datetime.now().replace(hour=12) - dt.timedelta(days=1)
        with patch("time.time", return_value=earlier.timestamp()):
            core.scan(self.root)
        (sub / "app.log").write_bytes(b"123")
        core.scan(self.root)
        self.assertTrue(any("logs" in message for message in
                            alerts.reasons(self.db, self.history()[0], growth_bytes=2)))
        self.assertFalse(any("logs" in message for message in
                             alerts.reasons(self.db, self.history()[0], growth_bytes=3)))

    def test_empty_scope(self):
        run = core.scan(self.root)
        self.assertEqual(self.history()[0]["size"], 0)
        self.assertEqual(dashboard.current_usage(self.db, run), ([[], []], [], 0))

    def test_partial(self):
        (self.root / "private").mkdir()
        core.scan(self.root)
        real = os.scandir
        def denied(path):
            if str(path).endswith("private"):
                raise PermissionError
            return real(path)
        with patch("os.scandir",denied):
            core.scan(self.root)
        partial = self.history()[0]
        self.assertEqual(partial["status"], "部分掃描")
        self.assertIsNone(partial["size"])
        self.assertIsNone(core.baselines(self.history(),partial)[1])
        core.scan(self.root / "offline")
        self.assertIsNone(self.history()[0]["size"])
        self.assertIn("離線",self.history()[0]["status"])

    def test_cancel(self):
        for i in range(110):
            (self.root / str(i)).touch()
        event = threading.Event()
        with self.assertRaises(core.Cancelled):
            core.scan(self.root, stop=event, progress=lambda _:event.set())
        self.assertEqual(self.history(), [])

    def test_links(self):
        f = self.root / "original"
        f.write_bytes(b"123")
        os.link(f,self.root / "hard")
        if not core.WIN:
            os.symlink(self.root,self.root / "cycle")
        core.scan(self.root)
        self.assertEqual(self.history()[0]["size"],6)
        self.assertEqual(self.db.execute("SELECT count(*) FROM items WHERE status='硬連結'").fetchone()[0],2)

    def test_dates(self):
        day = dt.datetime.now().replace(hour=12)
        for offset in (7,1,0,0):
            with patch("time.time",return_value=(day-dt.timedelta(days=offset)).timestamp()):
                core.scan(self.root)
            day += dt.timedelta(seconds=5)
        rows = self.history()
        self.assertEqual([r["id"] for r in core.baselines(rows,rows[0])],[3,3,1])

    @unittest.skipUnless(core.WIN or os.getenv("DISPLAY"), "desktop needed")
    def test_ui(self):
        win = monitor.tk.Tk()
        self.addCleanup(win.destroy)
        prefs = self.root.parent / "test-preferences.json"
        prefs_patch = patch.object(monitor, "PREFS", prefs)
        prefs_patch.start()
        self.addCleanup(prefs_patch.stop)
        app = monitor.Window(win)
        win.update()
        self.assertTrue(app.ring.find_withtag("scan-status"))
        self.assertEqual(app.tabs.tab(app.details, "text"), "掃描排行")
        self.assertTrue(app.icons["folder"])
        self.assertEqual(app.theme, "light")
        app.theme_button.invoke()
        self.assertEqual(app.theme, "dark")
        self.assertIn('"appearance": "dark"', prefs.read_text(encoding="utf8"))
        app.theme_button.invoke()
        self.assertEqual(app.theme, "light")
        self.addCleanup(app.db.close)
        app.path.set(str(self.root))
        (self.root / "test").mkdir()
        (self.root / "test" / "x").write_bytes(b"123")
        def wait():
            deadline = time.monotonic()+10
            while app.busy and time.monotonic()<deadline:
                win.update()
                time.sleep(.01)
            self.assertFalse(app.busy)
        with patch.object(monitor.messagebox,"askokcancel",return_value=True):
            next(b for bar in win.winfo_children() for b in bar.winfo_children()
                 if isinstance(b,monitor.ttk.Button) and b["text"]=="立即掃描").invoke()
            wait()
        self.assertEqual(app.tabs.select(), str(app.overview))
        self.assertIn(app.unit.get(), dashboard.UNITS)
        self.assertEqual(app.current["size"],3)
        app.workspace.change_period(7)
        self.assertEqual(app.workspace.period, 7)
        self.assertTrue(app.ring.find_withtag("rank-detail"))
        labels = [app.ring.itemcget(item, "text") for item in app.ring.find_all()
                  if app.ring.type(item) == "text"]
        self.assertIn("最大檔案", labels)
        self.assertIn("x", labels)
        app.tree.selection_set(app.tree.get_children()[0])
        app.enter(None)
        wait()
        self.assertEqual(app.folder,"test")
        self.assertEqual(len(app.tree.get_children()),1)
        app.nav[app.map_page].invoke()
        win.update()
        self.assertTrue(app.map_page.canvas.find_withtag('folder0'))
        if core.WIN:
            page = app.organizer
            app.nav[page].invoke()
            win.update()
            self.assertEqual(app.tabs.select(), str(page))
            source = self.root / "範例照片.jpg"
            source.write_bytes(b"demo")
            page.source.set(str(self.root))
            page.prefix.set("旅行")
            page.preview_button.invoke()
            wait()
            self.assertEqual(len(page.rows), 1)
            self.assertTrue(source.exists())
            target = page.rows[0].target
            self.assertTrue(target.name.startswith("旅行_"))
            page.toggle_all()
            with patch.object(monitor.messagebox, "askokcancel", return_value=True):
                page.action.invoke()
                wait()
                self.assertEqual(target.read_bytes(), b"demo")
                page.restore.invoke()
                wait()
                self.assertEqual(source.read_bytes(), b"demo")
                self.assertFalse(target.exists())
