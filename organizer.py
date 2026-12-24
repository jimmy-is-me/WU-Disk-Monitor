"""Preview-first organization; only immediate regular files are candidates."""
from contextlib import closing
from dataclasses import dataclass
from datetime import datetime
import json
import os
from pathlib import Path
import re
import sqlite3
import stat
import uuid

import core

MODES = ("類型／年－月", "年－月／類型", "依檔案類型", "依修改年月", "僅重新命名")
GROUPS = {
    "照片": "jpg jpeg png gif webp bmp tiff tif heic heif avif raw cr2 nef arw dng",
    "影片": "mp4 mov avi mkv webm m4v mts",
    "音樂": "mp3 m4a wav flac aac ogg",
    "文件": "pdf doc docx ppt pptx xls xlsx csv txt md odt rtf",
    "壓縮檔": "zip rar 7z tar gz bz2",
    "安裝檔": "exe msi msix",
}
TYPES = {suffix: name for name, group in GROUPS.items() for suffix in group.split()}
SKIP = {".tmp", ".part", ".crdownload", ".download", ".lnk", ".url", ".partial"}


@dataclass(frozen=True)
class Move:
    source: Path
    target: Path
    identity: tuple


def check_folder(folder):
    for path in (*reversed(folder.parents), folder):
        info = path.lstat()
        if core.linked(info) or not stat.S_ISDIR(info.st_mode):
            raise ValueError(f"資料夾含有連結或不是實體目錄：{path}")


def identity(path):
    info = path.lstat()
    if (not stat.S_ISREG(info.st_mode) or core.linked(info) or info.st_nlink != 1
            or not info.st_ino or getattr(info, "st_file_attributes", 0) & 0x1006):
        raise ValueError("略過連結、離線檔、隱藏檔或系統檔")
    return info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns


def preview(folder, mode=0, prefix="", stop=None):
    root = Path(core.normalize(str(folder)))
    check_folder(root)
    if root == root.parent or root == core.HOME or core.HOME in root.parents:
        raise ValueError("請選擇個人資料夾，避免整理磁碟根目錄或程式資料。")
    prefix = prefix.strip()
    if prefix and not re.fullmatch(r"[\w -]{1,60}", prefix):
        raise ValueError("前綴限 60 字，可使用中英文、數字、空白、底線與連字號。")
    if mode == 4 and not prefix:
        raise ValueError("僅重新命名時請輸入前綴。")
    moves, reserved, skipped = [], set(), 0
    for source in sorted(root.iterdir(), key=lambda p: p.name.casefold()):
        if stop and stop.is_set():
            raise core.Cancelled
        suffix = source.suffix.lower()
        if (source.name.startswith((".", "~")) or suffix in SKIP
                or source.name.lower() in ("desktop.ini", "thumbs.db", "wudiskmonitor.exe")):
            skipped += 1
            continue
        try:
            key = identity(source)
            day = datetime.fromtimestamp(key[3]/1e9)
        except (OSError, ValueError, OverflowError):
            skipped += 1
            continue
        month = day.strftime("%Y-%m")
        group = TYPES.get(suffix[1:], "其他")
        parts = ((group, month), (month, group), (group,), (month,), ())[mode]
        directory = root
        for part in parts:
            directory /= part
            if os.path.lexists(directory):
                check_folder(directory)
        name = f"{prefix}_{day:%Y%m%d}_{len(moves)+1:04d}" if prefix else source.stem
        target = directory / (name + source.suffix)
        serial = 1
        while target in reserved or os.path.lexists(target):
            serial += 1
            target = directory / f"{name} ({serial}){source.suffix}"
        reserved.add(target)
        moves.append(Move(source, target, key))
    return moves, skipped


def journal():
    core.HOME.mkdir(exist_ok=True, parents=True)
    db = sqlite3.connect(core.HOME / "organizer.db")
    db.execute("""CREATE TABLE IF NOT EXISTS moves (
        id INTEGER PRIMARY KEY, batch TEXT, source TEXT, target TEXT, fingerprint TEXT,
        state TEXT, created TEXT DEFAULT CURRENT_TIMESTAMP)""")
    return db


def move_file(source, target, expected):
    check_folder(source.parent)
    check_folder(target.parent)
    if identity(source) != expected:
        raise ValueError("檔案已變更，請重新預覽")
    if os.path.lexists(target):
        raise FileExistsError("目標已存在")
    if os.name != "nt":
        raise OSError("移動功能僅限 Windows")
    # Windows rename fails if the target appears after the check.
    os.rename(source, target)


def execute(moves, stop=None):
    batch = uuid.uuid4().hex
    errors = []
    count = 0
    with closing(journal()) as db:
        for move in moves:
            if stop and stop.is_set():
                break
            row = None
            try:
                root = move.source.parent
                check_folder(root)
                current = root
                for part in move.target.parent.relative_to(root).parts:
                    if part in ("..", "."):
                        raise ValueError("超出整理範圍")
                    current /= part
                    current.mkdir(exist_ok=True)
                    check_folder(current)
                with db:
                    row = db.execute("INSERT INTO moves(batch,source,target,fingerprint,state) VALUES(?,?,?,?,?)",
                                     (batch, str(move.source), str(move.target),
                                      json.dumps(move.identity), "pending")).lastrowid
                move_file(move.source, move.target, move.identity)
                with db:
                    db.execute("UPDATE moves SET state='done' WHERE id=?", (row,))
                count += 1
            except (OSError, ValueError) as exc:
                if row is not None:
                    with db:
                        db.execute("UPDATE moves SET state='failed' WHERE id=?", (row,))
                errors.append(f"{move.source.name} · {exc}")
    return count, errors


def latest():
    with closing(journal()) as db:
        # Reconcile an interrupted rename before offering undo.
        for row, source, target, key in db.execute(
                "SELECT id,source,target,fingerprint FROM moves WHERE state='pending'").fetchall():
            try:
                if not os.path.lexists(source) and identity(Path(target)) == tuple(json.loads(key)):
                    with db:
                        db.execute("UPDATE moves SET state='done' WHERE id=?", (row,))
            except (OSError, ValueError):
                continue
        return db.execute("""SELECT id,source,target,fingerprint FROM moves WHERE state='done'
          AND batch=(SELECT batch FROM moves WHERE state='done' ORDER BY id DESC LIMIT 1)
          ORDER BY id DESC""").fetchall()


def undo(records, stop=None):
    count, errors = 0, []
    with closing(journal()) as db:
        for row, source, target, key in records:
            if stop and stop.is_set():
                break
            try:
                move_file(Path(target), Path(source), tuple(json.loads(key)))
                with db:
                    db.execute("UPDATE moves SET state='undone' WHERE id=?", (row,))
                count += 1
            except (OSError, ValueError) as exc:
                errors.append(f"{Path(target).name} · {exc}")
    return count, errors
