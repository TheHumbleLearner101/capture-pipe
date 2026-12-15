#!/usr/bin/env python3
"""Weekly digest: top 3 rows of the last 7 days by worth, plus counts and nudges.

Always writes index/digest-YYYY-MM-DD.txt. Also sends it to Telegram when
TELEGRAM_BOT_TOKEN and TELEGRAM_CHAT_ID are set (optional; the review page replaces it).
"""
import argparse
import json
import sys
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import env, read_rows  # noqa: E402

KEEP = int(env("KEEP_THRESHOLD", "3"))


def build(data):
    now = datetime.now(timezone.utc)
    since = now - timedelta(days=7)
    rows = []
    for r in read_rows(data / "index"):
        try:
            t = datetime.strptime(r["time"].rstrip("Z"), "%Y-%m-%dT%H:%M:%S").replace(tzinfo=timezone.utc)
        except ValueError:
            continue
        if t >= since:
            rows.append(r)
    kept = [r for r in rows if r["worth"] >= KEEP and r["action"] not in ("sensitive", "binned by you")]
    binned = len([r for r in rows if 0 < r["worth"] < KEEP and r["action"] != "kept by you"])
    retry = [r for r in rows if r["action"].startswith(("needs retry", "failed"))]
    top = sorted(kept, key=lambda r: (r["worth"], r["time"]), reverse=True)[:3]
    out = [f"Capture digest, week to {now:%d %b %Y}", f"Captured: {len(rows)}  Kept: {len(kept)}  Binned: {binned}  Waiting on retry: {len(retry)}", ""]
    if top:
        out.append("Top 3:")
        for i, r in enumerate(top, 1):
            where = r["links"][0] if r["links"] else r["source"]
            out.append(f"{i}. [{r['worth']}/5 {r['action']}] {r['claim']}" + (f" -- {where}" if where else ""))
    else:
        out.append(f"Top 3: nothing scored {KEEP}+ this week.")
    nudges = data / "index" / "nudges.md"
    if nudges.exists() and nudges.read_text().strip():
        out += ["", "Nudges:", nudges.read_text().strip()]
    return now, "\n".join(out) + "\n"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", default=".")
    data = Path(ap.parse_args().data).resolve()
    now, msg = build(data)
    path = data / "index" / f"digest-{now:%Y-%m-%d}.txt"
    path.write_text(msg)
    print(f"wrote index/{path.name}")
    token, chat = env("TELEGRAM_BOT_TOKEN"), env("TELEGRAM_CHAT_ID")
    if not (token and chat):
        print("telegram: skipped (TELEGRAM_BOT_TOKEN / TELEGRAM_CHAT_ID not set)")
        return 0
    req = urllib.request.Request(f"https://api.telegram.org/bot{token}/sendMessage",
                                 json.dumps({"chat_id": chat, "text": msg}).encode(), {"Content-Type": "application/json"})
    urllib.request.urlopen(req, timeout=30).read()
    print("telegram: sent")
    return 0


if __name__ == "__main__":
    sys.exit(main())
