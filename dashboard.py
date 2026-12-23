"""Current-usage queries and display units. Snapshots remain byte based."""
import os
import shutil

UNITS = ("B", "KB", "MB", "GB", "TiB", "自動")
FACTORS = dict(zip(UNITS, (1, 1000, 1000**2, 1000**3, 1024**4)))
SYSTEM = "$RECYCLE.BIN;System Volume Information"


def size_text(value, unit="MB", signed=False, suffix=True):
    if value is None:
        return ""
    if unit == "自動":
        unit = next((name for name in reversed(FACTORS) if abs(value) >= FACTORS[name]), "B")
        suffix = True
    number = f"{abs(value):,}" if unit == "B" else f"{abs(value) / FACTORS[unit]:,.2f}"
    sign = "−" if value < 0 else "+" if signed and value > 0 else ""
    return sign + number + (f" {unit}" if suffix else "")


def current_usage(db, run):
    tops = []
    for kind in ("D", "F"):
        tops.append(list(db.execute("""
            SELECT path,size FROM items WHERE run=? AND kind=? AND path!=''
            AND size IS NOT NULL AND (?='F' OR parent='')
            ORDER BY size DESC,path LIMIT 20
        """, (run, kind, kind))))
    # Stream metadata rows, retaining only the extension aggregates.
    extensions = {}
    for path, size in db.execute("SELECT path,size FROM items WHERE run=? AND kind='F'", (run,)):
        key = os.path.splitext(path)[1].casefold() or "無副檔名"
        extensions[key] = extensions.get(key, 0) + size
    counts = db.execute("""
        SELECT count(*) FROM items WHERE run=? AND
        (kind IN ('X','?') OR (kind='D' AND status NOT IN ('完整','部分掃描')))
    """, (run,)).fetchone()[0]
    ordered = sorted(extensions.items(), key=lambda pair: (-pair[1], pair[0]))
    return tops, ordered, counts


def comparable(before, after):
    return (before is not None and after is not None and before["status"] == after["status"] == "完整"
            and bool(after["device"]) and before["stamp"] < after["stamp"]
            and all(before[k] == after[k] for k in ("root", "rules", "device")))


def runway(runs, after):
    if not after or after["total"] is None or after["used"] is None:
        return None
    older = next((r for r in reversed(runs) if comparable(r, after)
                  and r["total"] == after["total"] and r["used"] is not None), None)
    if not older or after["used"] <= older["used"] or after["stamp"] - older["stamp"] < 86400:
        return None
    return (after["total"] - after["used"]) * (after["stamp"] - older["stamp"]) / (
        86400 * (after["used"] - older["used"]))


def write_html(path, rows, unit, heading):
    from html import escape
    from core import COLS

    with open(path, "x", encoding="utf8") as report:
        report.write("<!doctype html><html lang='zh-Hant'><meta charset='utf-8'>"
                     "<title>WU Disk Monitor</title>"
                     "<style>body{font:16px system-ui;margin:2rem;color:#18334a}"
                     "table{border-collapse:collapse}td,th{padding:.4em;border:1px solid #bccddd}"
                     "th{background:#eff6fc}</style><h1>WU Disk Monitor</h1>")
        report.write(f"<p>{escape(heading)}</p><table><thead><tr>")
        for i, header in enumerate(COLS):
            label = f"{header.split()[0]} ({unit})" if i in (1, 2, 3) else header
            report.write(f"<th>{escape(label)}</th>")
        report.write("</tr></thead><tbody>")
        for row in rows:
            cells = [row[0]] + [size_text(row[i], unit, i == 2) for i in (1, 2, 3)] + list(row[4:])
            report.write("<tr>" + "".join(f"<td>{escape(str(value or ''))}</td>" for value in cells) + "</tr>")
        report.write("</tbody></table></html>")


def drive_capacities():
    """Read only capacity metadata for local fixed and removable drives."""
    if os.name != "nt":
        return []
    import core
    result = []
    for root in os.listdrives():
        if core.kernel.GetDriveTypeW(root) not in (2, 3):
            continue
        try:
            result.append((root, shutil.disk_usage(root)))
        except OSError:
            continue
    return result
