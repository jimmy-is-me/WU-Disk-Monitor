"""WU Disk Monitor 1.0.0 — local snapshot engine."""
import csv
import hashlib
import ctypes
import datetime as dt
import fnmatch
import json
import os
from pathlib import Path
import shutil
import sqlite3
import stat
import threading
import time

HOME = Path(os.getenv("LOCALAPPDATA", Path.home())) / "WUDiskMonitor"
WIN = os.name == "nt"
if WIN:
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.GetCompressedFileSizeW.restype = ctypes.c_uint32


class Cancelled(Exception):
    pass


def normalize(path):
    path = os.fspath(path)
    if not path:
        raise ValueError("請指定掃描範圍")
    if WIN and (not os.path.splitdrive(path)[0] or path.startswith(("\\\\?", "\\\\."))
                or (not path.startswith("\\\\") and path[2:3] not in ("\\", "/"))):
        raise ValueError("請指定完整磁碟路徑或 UNC 共用資料夾")
    return os.path.abspath(path)


def extended(path):
    if not WIN:
        return path
    return "\\\\?\\UNC\\" + path[2:] if path.startswith("\\\\") else "\\\\?\\" + path


def allocated(path, info):
    if not WIN:
        return info.st_blocks * 512
    high = ctypes.c_uint32()
    ctypes.set_last_error(0)
    low = kernel.GetCompressedFileSizeW(path, ctypes.byref(high))
    if low == 0xffffffff and ctypes.get_last_error():
        return None
    return (high.value << 32) + low


def connect():
    HOME.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(HOME / "history.db", timeout=5)
    db.row_factory = sqlite3.Row
    db.executescript("""
    PRAGMA journal_mode=WAL;
    PRAGMA foreign_keys=ON;
    CREATE TABLE IF NOT EXISTS runs(
      id INTEGER PRIMARY KEY, root TEXT, rules TEXT, device TEXT, stamp REAL,
      status TEXT, total INTEGER, used INTEGER, size INTEGER);
    CREATE TABLE IF NOT EXISTS items(
      run INTEGER REFERENCES runs ON DELETE CASCADE, path TEXT, parent TEXT,
      kind TEXT, size INTEGER, disk INTEGER, modified REAL, status TEXT,
      PRIMARY KEY(run,path)) WITHOUT ROWID;
    CREATE INDEX IF NOT EXISTS children ON items(run,parent,kind);
    """)
    return db


def failure(exc):
    return "無權限" if isinstance(exc, PermissionError) else f"離線或讀取失敗 ({exc.errno})"


def scan(root, exclude="", delay=0, days=90, stop=None, progress=lambda n: None):
    root = normalize(root)
    if not 0 <= delay <= 60000 or not 1 <= days <= 36500:
        raise ValueError("節流 0–60000 毫秒，保存 1–36500 天")
    stop = stop or threading.Event()
    patterns = sorted(set(x.strip().casefold() for x in exclude.split(";") if x.strip()))
    rules = json.dumps(patterns)
    start = time.time()
    base = extended(root)
    device = total = used = None
    status = "完整"
    try:
        for part in [*reversed(Path(root).parents), Path(root)]:
            # Check intermediate links, never enumerate their siblings.
            s = os.lstat(extended(str(part)))
            if linked(s):
                raise ValueError("範圍含連結或重新解析點，請選實體路徑")
        if os.path.normcase(root) == os.path.normcase(str(HOME)) or not stat.S_ISDIR(s.st_mode):
            raise ValueError("請選資料夾")
        device = str(s.st_dev) if s.st_dev else None
        try:
            usage = shutil.disk_usage(base)
            total, used = usage.total, usage.used
        except OSError:
            pass
    except OSError as exc:
        status = failure(exc)

    db = connect()
    count = 0
    try:
        with db:
            run = db.execute("INSERT INTO runs VALUES(NULL,?,?,?,?,?,?,?,NULL)",
                             (root, rules, device, start, status, total, used)).lastrowid

            def add(path, kind, size=None, disk=None, modified=None, note=""):
                db.execute("INSERT INTO items VALUES(?,?,?,?,?,?,?,?)",
                           (run, path, os.path.dirname(path) if path else None,
                            kind, size, disk, modified, note))

            # Post-order stack. Keep only directory accumulators in memory.
            stack = [("", False)] if status == "完整" else []
            sums = {"": [0, 0, status]}
            while stack:
                if stop.is_set():
                    raise Cancelled
                rel, finish = stack.pop()
                acc = sums[rel]
                if finish:
                    add(rel, "D", *acc[:2], note=acc[2])
                    if rel:
                        parent = sums[os.path.dirname(rel)]
                        merge(parent, *acc[:2])
                        if acc[2] != "完整" and parent[2] == "完整":
                            parent[2] = "部分掃描"
                        del sums[rel]
                    continue
                stack.append((rel, True))
                try:
                    with os.scandir(os.path.join(base, rel) if rel else base) as entries:
                        for entry in entries:
                            count += 1
                            if stop.is_set():
                                raise Cancelled
                            if count % 100 == 0:
                                progress(count)
                                if stop.wait(delay / 1000):
                                    raise Cancelled
                            name = os.path.join(rel, entry.name)
                            if (os.path.normcase(entry.path) == os.path.normcase(extended(str(HOME)))
                                or any(fnmatch.fnmatchcase(entry.name.casefold(), p)
                                       or fnmatch.fnmatchcase(name.casefold(), p) for p in patterns)):
                                add(name, "X", note="已排除")
                                continue
                            try:
                                info = os.lstat(entry.path)
                                if linked(info) or getattr(info, "st_file_attributes", 0) & 0x1000:
                                    add(name, "X", note="連結或離線檔，略過")
                                elif stat.S_ISDIR(info.st_mode):
                                    sums[name] = [0, 0, "完整"]
                                    stack.append((name, False))
                                elif stat.S_ISREG(info.st_mode):
                                    disk = allocated(entry.path, info)
                                    merge(acc, info.st_size, disk)
                                    add(name, "F", info.st_size, disk, info.st_mtime,
                                        "硬連結" if info.st_nlink > 1 else "")
                                else:
                                    add(name, "X", note="特殊檔案")
                            except OSError as exc:
                                add(name, "?", note=failure(exc))
                                acc[2] = "部分掃描"
                except OSError as exc:
                    acc[2] = "部分掃描" if acc[0] or rel == "" and count else failure(exc)
                    if acc[2] != "部分掃描":
                        acc[:2] = [None, None]
            # Skipped subtrees must never turn into apparent deletions.
            skipped = hashlib.sha256()
            for item in db.execute("SELECT path FROM items WHERE run=? AND kind='X' ORDER BY path", (run,)):
                skipped.update(item[0].encode() + b"\0")
            db.execute("UPDATE runs SET rules=? WHERE id=?", (rules + skipped.hexdigest(), run))
            size, _, status = sums[""]
            db.execute("UPDATE runs SET size=?,status=? WHERE id=?",
                       (size if status == "完整" else None, status, run))
            db.execute("DELETE FROM runs WHERE root=? AND stamp<?",
                       (root, start - days * 86400))
            if stop.is_set():
                raise Cancelled
        return run
    finally:
        db.close()


def linked(info):
    return stat.S_ISLNK(info.st_mode) or getattr(info, "st_file_attributes", 0) & 1024


def merge(acc, size, disk):
    acc[0] += size or 0
    acc[1] = None if disk is None or acc[1] is None else acc[1] + disk


def baselines(history, current):
    if current["status"] != "完整" or not current["device"]:
        return [None] * 3
    stamp = current["stamp"]
    day = dt.date.fromtimestamp(stamp)
    valid = [r for r in history if r["stamp"] < stamp and r["status"] == "完整"
             and all(r[k] == current[k] for k in ("root", "rules", "device"))]
    today = [r for r in valid if dt.date.fromtimestamp(r["stamp"]) == day]
    week = [r for r in valid if dt.date.fromtimestamp(r["stamp"]) == day - dt.timedelta(days=7)]
    return [today[-1] if today else None, next(iter(valid), None),
            min(week, key=lambda r: abs(stamp - r["stamp"] - 604800), default=None)]


MODES = ["資料夾", "本層內容", "檔案異動", "大檔案", "新增大檔案", "一年未修改", "同大小候選", "未掃描／異常"]
COLS = ["相對路徑", "邏輯 Bytes", "增減 Bytes", "配置估計 Bytes", "修改時間", "狀態"]


def report(db, current, prior, mode=0, folder="", query="", sort=2, desc=True, limit=1000):
    old = prior["id"] if prior else -1
    condition = ["kind='D'", "parent=:folder", "kind='F' AND (delta!=0 OR change!='')",
                 "kind='F' AND size>=104857600", "kind='F' AND size>=104857600 AND change='新增'",
                 "kind='F' AND modified<:cut", """kind='F' AND size>0 AND size IN
                 (SELECT size FROM items WHERE run=:now AND kind='F' GROUP BY size HAVING count(*)>1)""",
                 "kind IN ('X','?') OR (kind='D' AND status!='完整')"][mode]
    if mode in (2, 4) and not prior:
        return []
    order = ("path", "size", "delta", "disk", "modified", "status")[sort]
    sql = f"""
    WITH diff AS (
      SELECT a.*,
        CASE WHEN :old<0 OR b.kind='X' OR a.kind='X' THEN NULL
             ELSE a.size-coalesce(b.size,0) END delta,
        CASE WHEN :old<0 THEN '' WHEN b.kind IS NULL AND a.kind!='X' THEN '新增'
             WHEN b.kind!=a.kind THEN '類型或涵蓋變更' ELSE '' END change
      FROM items a LEFT JOIN items b ON b.run=:old AND b.path=a.path WHERE a.run=:now
      UNION ALL
      SELECT b.run,b.path,b.parent,b.kind,NULL,NULL,b.modified,'',-b.size,'已消失'
      FROM items b WHERE b.run=:old AND :changes AND b.kind IN ('F','D')
      AND NOT EXISTS(SELECT 1 FROM items WHERE run=:now AND path=b.path)
    )
    SELECT path,size,delta,disk,datetime(modified,'unixepoch','localtime'),
           trim(change||' '||status) FROM diff
    WHERE path!='' AND ({condition}) AND instr(lower(path),lower(:query))
    ORDER BY {order} {'DESC' if desc else 'ASC'} NULLS LAST,path LIMIT :limit"""
    return db.execute(sql, dict(now=current["id"], old=old, changes=mode in (0,1,2),
                                folder=folder, query=query, limit=limit,
                                cut=current["stamp"] - 365 * 86400))


def export(path, rows, unit=None):
    from dashboard import size_text
    with open(path, "x", newline="", encoding="utf-8-sig") as f:
        writer = csv.writer(f)
        writer.writerow(COLS + [f'{COLS[i].split()[0]}（{unit}）' for i in (1, 2, 3)] if unit else COLS)
        for row in rows:
            extra = [size_text(row[i], unit, signed=i == 2) for i in (1, 2, 3)] if unit else []
            writer.writerow(["'" + v if isinstance(v, str) and v.lstrip().startswith(("=", "+", "-", "@"))
                             else v for v in (*row, *extra)])
