#!/usr/bin/env python3
"""Render the review page: page/index.html + rows from <data>/index -> <out>/index.html.

The output contains your extracted rows. Only publish it behind the page key
(page/functions/_middleware.js) or keep it local.
"""
import argparse
import json
import shutil
import sys
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import read_rows  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", default=".")
    ap.add_argument("--out", default="_site")
    a = ap.parse_args()
    data, out = Path(a.data).resolve(), Path(a.out).resolve()
    out.mkdir(parents=True, exist_ok=True)
    rows = sorted(read_rows(data / "index"), key=lambda r: r["time"], reverse=True)
    # Video items: attach the breakdown fields and copy the 3 frames into the (key-protected) site.
    for r in rows:
        det = r.get("detail", "")
        ex = data / det / "extract.json" if det.startswith("items/") else None
        if ex and ex.exists():
            try:
                o = json.loads(ex.read_text())
            except ValueError:
                continue
            r["video"] = {k: o.get(k) for k in ("kind", "handle", "hook", "hook_text", "visual_type", "setting", "outfit",
                                                "voice", "structure", "pacing", "cta", "duration_s", "url")}
            r["frames"] = []
            for fr in o.get("frames", [])[:3]:
                src = data / det / fr
                if src.exists():
                    dst = out / det / fr
                    dst.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copy2(src, dst)
                    r["frames"].append(f"{det}{fr}")
    digests = sorted((data / "index").glob("digest-*.txt"))
    nudges = data / "index" / "nudges.md"
    payload = {
        "rows": rows,
        "digest": digests[-1].read_text() if digests else "",
        "nudges": nudges.read_text().strip() if nudges.exists() else "",
        "built": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC"),
    }
    html = (ROOT / "page" / "index.html").read_text().replace("__DATA__", json.dumps(payload).replace("</", "<\\/"))
    (out / "index.html").write_text(html)
    (out / "robots.txt").write_text("User-agent: *\nDisallow: /\n")
    print(f"page built: {len(rows)} rows -> {out / 'index.html'}")


if __name__ == "__main__":
    main()
