"""Opt-in Windows notifications for completed snapshots."""
import datetime as dt
import os
import subprocess

import core
from dashboard import comparable

SCRIPT = r"""
Add-Type -AssemblyName System.Windows.Forms
Add-Type -AssemblyName System.Drawing
$icon = New-Object System.Windows.Forms.NotifyIcon
try {
    $icon.Icon = [System.Drawing.SystemIcons]::Warning
    $icon.Visible = $true
    $icon.BalloonTipTitle = 'WU Disk Monitor'
    $icon.BalloonTipText = $env:WU_ALERT_TEXT
    $icon.ShowBalloonTip(5000)
    Start-Sleep -Seconds 6
} finally {
    $icon.Dispose()
}
"""


def reasons(db, run, growth_bytes=1_000_000_000, free_percent=10):
    if run is None:
        return []
    messages = []
    if run["total"] and run["used"] is not None:
        percent = (run["total"] - run["used"]) * 100 / run["total"]
        if percent < free_percent:
            messages.append(f"磁碟剩餘空間 {percent:.1f}%")
    if run["status"] != "完整":
        return messages
    previous_day = dt.date.fromtimestamp(run["stamp"]) - dt.timedelta(days=1)
    candidates = db.execute("SELECT * FROM runs WHERE root=? AND stamp<? ORDER BY stamp DESC",
                            (run["root"], run["stamp"]))
    previous = next((entry for entry in candidates if comparable(entry, run)
                     and dt.date.fromtimestamp(entry["stamp"]) == previous_day), None)
    if previous:
        largest = next(iter(core.report(db, run, previous, limit=1)), None)
        if largest and largest[2] is not None and largest[2] > growth_bytes:
            messages.append(f"資料夾成長超過 {growth_bytes/1e9:g} GB：{largest[0]}")
    return messages


def notify(run_id):
    if not core.WIN:
        return
    db = core.connect()
    try:
        run = db.execute("SELECT * FROM runs WHERE id=?", (run_id,)).fetchone()
        messages = reasons(db, run)
    finally:
        db.close()
    if messages:
        env = dict(os.environ, WU_ALERT_TEXT="\n".join(messages)[:200])
        subprocess.run(["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", SCRIPT],
                       env=env, creationflags=subprocess.CREATE_NO_WINDOW, check=True, timeout=20)
