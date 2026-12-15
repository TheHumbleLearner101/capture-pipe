"""Shared helpers: config from environment, index table read/write."""
import json
import os
import re
from pathlib import Path

COLS = ["time", "file", "type", "tag", "claim", "source", "links", "repos", "tags", "worth", "action", "detail"]
HEADER = "| " + " | ".join(COLS) + " |\n|" + "|".join("---:" if c == "worth" else "---" for c in COLS) + "|\n"
# Inbox item names: [s-]YYYYMMDD-HHMMSS[-tag].<ext>
#   .png/.jpg/.jpeg -> image   .url (file holds a URL) -> video or link   .pdf -> doc
NAME = re.compile(r"^(s-)?(\d{8})-(\d{6})(?:-(.*?))?\.(png|jpe?g|url|txt|pdf)$", re.I)
TYPES = ("image", "video", "link", "doc")


def env(key, default=None):
    v = os.environ.get(key, "")
    return v if v.strip() else default


def esc(x):
    return str(x).replace("|", "\\|").replace("\n", " ").replace("\r", " ").strip()


def load_json(p, default):
    try:
        return json.loads(Path(p).read_text())
    except (OSError, ValueError):
        return default


def save_json(p, obj):
    p = Path(p)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(obj, indent=2, sort_keys=True) + "\n")


def split_row(line):
    """Split a markdown table row, honouring escaped pipes."""
    cells, cur, i, s = [], "", 0, line.strip().strip("|")
    while i < len(s):
        if s[i] == "\\" and i + 1 < len(s) and s[i + 1] == "|":
            cur += "|"
            i += 2
            continue
        if s[i] == "|":
            cells.append(cur.strip())
            cur = ""
        else:
            cur += s[i]
        i += 1
    cells.append(cur.strip())
    return cells


def migrate(f):
    """Upgrade a v1 index file (10 columns, no type/detail) to the current columns, in place."""
    lines = Path(f).read_text().splitlines()
    if not lines or "| type |" in lines[0]:
        return False
    out = [HEADER.rstrip("\n")]
    for line in lines[2:]:
        a = split_row(line)
        if len(a) == 10:
            a = a[:2] + ["image"] + a[2:] + [""]
            out.append("| " + " | ".join(esc(c) for c in a) + " |")
    Path(f).write_text("\n".join(out) + "\n")
    return True


def month_files(index_dir):
    return sorted(Path(index_dir).glob("[0-9][0-9][0-9][0-9]-[0-9][0-9].md"))


def read_rows(index_dir):
    """Every row from every index/YYYY-MM.md, oldest first (reads v1 and current layouts)."""
    rows = []
    for f in month_files(index_dir):
        for line in f.read_text().splitlines()[2:]:
            a = split_row(line)
            if len(a) == 10:
                a = a[:2] + ["image"] + a[2:] + [""]
            if len(a) < 12:
                continue
            try:
                worth = int(a[9])
            except ValueError:
                worth = 0
            d = dict(zip(COLS, a))
            d.update(worth=worth, month=f.stem,
                     links=[x for x in a[6].split(", ") if x], repos=[x for x in a[7].split(", ") if x],
                     tags=[x for x in a[8].split(", ") if x])
            rows.append(d)
    return rows
