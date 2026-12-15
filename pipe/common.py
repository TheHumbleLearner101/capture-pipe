"""Shared helpers: config from environment, index table read/write."""
import json
import os
import re
from pathlib import Path

HEADER = "| time | file | tag | claim | source | links | repos | tags | worth | action |\n|---|---|---|---|---|---|---|---|---:|---|\n"
NAME = re.compile(r"^(s-)?(\d{8})-(\d{6})(?:-(.*?))?\.(png|jpe?g)$", re.I)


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


def read_rows(index_dir):
    """Every row from every index/YYYY-MM.md, oldest first."""
    rows = []
    for f in sorted(Path(index_dir).glob("[0-9][0-9][0-9][0-9]-[0-9][0-9].md")):
        for line in f.read_text().splitlines()[2:]:
            a = split_row(line)
            if len(a) < 10:
                continue
            try:
                worth = int(a[8])
            except ValueError:
                continue
            rows.append(dict(time=a[0], file=a[1], tag=a[2], claim=a[3], source=a[4],
                             links=[x for x in a[5].split(", ") if x], repos=[x for x in a[6].split(", ") if x],
                             tags=[x for x in a[7].split(", ") if x], worth=worth, action=a[9], month=f.stem))
    return rows
