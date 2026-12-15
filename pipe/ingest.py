#!/usr/bin/env python3
"""Process every item in <data>/inbox once. Every capture is an item with a type:

  image  .png/.jpg   OCR (tesseract); < MIN_OCR_CHARS -> vision model reads the image instead
  video  .url        yt-dlp -> whisper.cpp transcript -> cuts/pacing -> 3 frames -> vision breakdown
  link   .url        (non-video URL)  not implemented yet: parked in hold/ with a row
  doc    .pdf        not implemented yet: parked in hold/ with a row

Every item gets exactly one row in index/YYYY-MM.md (updated in place on retry). Images go to
archive/ (worth >= KEEP_THRESHOLD) or delete/. Videos keep extract + transcript + 3 frames in
items/<id>/; the video file is never committed. Sensitive items ("s-" prefix or tag "private")
keep their row but the source image is removed.

A failed video download is not a crash: the row says "needs retry (n/MAX)" and the .url stays
in inbox for the next run. After MAX_ATTEMPTS it moves to hold/ with "failed: ..." and comes
back with `ingest.py --retry-held` (workflow mode "retry").

Also applies keep/bin decisions from index/overrides.json and purges old delete/ files.
Logs print names, routes, scores and destinations only, never extracted text.
"""
import argparse
import base64
import json
import re
import shutil
import subprocess
import sys
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import video  # noqa: E402
from common import COLS, HEADER, NAME, env, esc, load_json, migrate, month_files, save_json, split_row  # noqa: E402

KEEP = int(env("KEEP_THRESHOLD", "3"))
MIN_OCR = int(env("MIN_OCR_CHARS", "40"))
PURGE_DAYS = int(env("PURGE_DAYS", "30"))
MAX_ATTEMPTS = int(env("MAX_ATTEMPTS", "3"))
BASE_URL = env("LLM_BASE_URL", "https://api.openai.com/v1").rstrip("/")
TEXT_MODEL = env("TEXT_MODEL", "gpt-4o-mini")
VISION_MODEL = env("VISION_MODEL", TEXT_MODEL)

PROMPT = (
    "You index screenshots for later review. Return ONLY a JSON object with keys: "
    "claim (one standalone sentence saying what is useful here; never 'this screenshot'), "
    "source (domain or @handle, or empty string), links (array of URLs seen), "
    "repos (array of owner/repo code repositories seen), tags (array of short lowercase topics), "
    "worth (integer 1-5: 5 = act on it now, 3 = worth keeping, 1 = no value), "
    "action (one of: use now, reference, bin). User tag hint: "
)


def now():
    return datetime.now(timezone.utc)


# ---------- model ----------

def parse_json(text):
    text = re.sub(r"^```(?:json)?\s*|\s*```$", "", text.strip(), flags=re.I)
    try:
        return json.loads(text)
    except ValueError:
        m = re.search(r"\{.*\}", text, re.S)
        if not m:
            raise
        return json.loads(m.group(0))


def call_model(content, model):
    key = env("LLM_API_KEY")
    if not key:
        raise RuntimeError("LLM_API_KEY is not set")
    body = {"model": model, "temperature": 0, "messages": [{"role": "user", "content": content}]}
    req = urllib.request.Request(BASE_URL + "/chat/completions", json.dumps(body).encode(),
                                 {"Authorization": "Bearer " + key, "Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=240) as r:
        raw = json.loads(r.read())
    obj = parse_json(raw["choices"][0]["message"]["content"])
    if not isinstance(obj, dict):
        raise ValueError("model did not return an object")
    return obj


def normalise(obj):
    obj["claim"] = str(obj.get("claim") or "(no claim)")
    try:
        obj["worth"] = max(1, min(5, int(obj.get("worth", 1))))
    except (TypeError, ValueError):
        obj["worth"] = 1
    if obj.get("action") not in ("use now", "reference", "bin"):
        obj["action"] = "reference" if obj["worth"] >= KEEP else "bin"
    return obj


def lst(v):
    if isinstance(v, str):
        v = [v] if v else []
    return [str(x) for x in (v or []) if str(x).strip()]


# ---------- index ----------

def upsert_row(data, name, cells):
    """Replace the row for `name` wherever it is, else append it to this month's file."""
    line = "| " + " | ".join(esc(cells.get(c, "")) for c in COLS) + " |\n"
    for f in month_files(data / "index"):
        lines = f.read_text().splitlines(keepends=True)
        for i, l in enumerate(lines[2:], 2):
            a = split_row(l)
            if len(a) >= 12 and a[1] == name:
                lines[i] = line
                f.write_text("".join(lines))
                return
    f = data / "index" / f"{now():%Y-%m}.md"
    if not f.exists():
        f.write_text(HEADER)
    with f.open("a") as h:
        h.write(line)


def row(name, typ, tag, obj, detail=""):
    return {"time": now().strftime("%Y-%m-%dT%H:%M:%SZ"), "file": name, "type": typ, "tag": tag,
            "claim": obj.get("claim", ""), "source": obj.get("source", ""), "links": ", ".join(lst(obj.get("links"))),
            "repos": ", ".join(lst(obj.get("repos"))), "tags": ", ".join(lst(obj.get("tags"))),
            "worth": str(obj.get("worth", "")), "action": obj.get("action", ""), "detail": detail}


def set_action(data, name, action):
    for f in month_files(data / "index"):
        lines = f.read_text().splitlines(keepends=True)
        for i, l in enumerate(lines[2:], 2):
            a = split_row(l)
            if len(a) >= 12 and a[1] == name:
                a[10] = action
                lines[i] = "| " + " | ".join(esc(c) for c in a) + " |\n"
                f.write_text("".join(lines))
                return


# ---------- handlers ----------

def ocr(path):
    try:
        return subprocess.run(["tesseract", str(path), "stdout"], capture_output=True, text=True, timeout=120).stdout.strip()
    except (OSError, subprocess.TimeoutExpired):
        return ""


def handle_image(data, f, tag, sensitive):
    text = ocr(f)
    vision = len(text) < MIN_OCR
    content = [{"type": "text", "text": PROMPT + (tag or "none") + ("" if vision else "\n\nOCR text:\n" + text[:12000])}]
    if vision:
        mime = "image/png" if f.suffix.lower() == ".png" else "image/jpeg"
        content.append({"type": "image_url", "image_url": {"url": f"data:{mime};base64," + base64.b64encode(f.read_bytes()).decode()}})
    obj = normalise(call_model(content, VISION_MODEL if vision else TEXT_MODEL))
    if sensitive:
        obj["action"] = "sensitive"
    upsert_row(data, f.name, row(f.name, "image", tag, obj))
    if sensitive:
        f.unlink()
        dest = "removed (sensitive)"
    else:
        target = data / ("archive" if obj["worth"] >= KEEP else "delete")
        shutil.move(str(f), str(target / f.name))
        dest = target.name + "/"
    return obj, f"route={'vision' if vision else 'ocr'} ocr_chars={len(text)} -> {dest}"


def first_url(f):
    m = re.search(r"https?://\S+", f.read_text(errors="ignore"))
    return m.group(0).rstrip(").,>\"'") if m else ""


def handle_url(data, f, tag, sensitive, attempts):
    url = first_url(f)
    if not url:
        raise ValueError("no URL in file")
    typ = video.classify(url)
    if typ != "video":
        return hold(data, f, typ, tag, url)
    item_id = f.stem
    item_dir = data / "items" / item_id
    try:
        obj = video.handle(url, item_dir, tag, lambda content: call_model(content, VISION_MODEL))
    except (video.DownloadError, OSError, ValueError, KeyError, RuntimeError, urllib.error.URLError, subprocess.SubprocessError) as e:
        # Any video-branch failure (blocked download, missing tool, model error) -> one clean retry row.
        shutil.rmtree(item_dir, ignore_errors=True)
        if not isinstance(e, video.DownloadError):
            e = f"{type(e).__name__}: {e}"
        n = attempts + 1
        reason = str(e)[:160]
        if n >= MAX_ATTEMPTS:
            (data / "hold").mkdir(exist_ok=True)
            shutil.move(str(f), str(data / "hold" / f.name))
            action, where = f"failed: {reason} (retry: workflow mode 'retry')", "hold/"
        else:
            action, where = f"needs retry ({n}/{MAX_ATTEMPTS}): {reason}", "inbox/ (retried next run)"
        upsert_row(data, f.name, row(f.name, "video", tag, {"claim": "(not downloaded yet)", "source": url,
                                                           "links": [url], "worth": "", "action": action}))
        return None, f"download-failed attempt={n} -> {where} reason={reason}", n
    obj = normalise(obj)
    tags = lst(obj.get("tags"))
    obj["tags"] = [obj.get("kind", "video")] + [t for t in tags if t != obj.get("kind")]
    obj["source"] = "@" + obj["handle"] if obj.get("handle") else url
    obj["links"] = [url]
    if sensitive:
        obj["action"] = "sensitive"
    ex = item_dir / "extract.json"
    ex.write_text(json.dumps({**json.loads(ex.read_text()), "tags": obj["tags"], "source": obj["source"]}, indent=2, ensure_ascii=False) + "\n")
    upsert_row(data, f.name, row(f.name, "video", tag, obj, detail=f"items/{item_id}/"))
    f.unlink()
    return obj, f"type=video kind={obj.get('kind')} handle={obj.get('handle') or '-'} dur={obj.get('duration_s')}s cuts={obj.get('cuts')} frames={len(obj.get('frames', []))} transcript_chars={(item_dir / 'transcript.txt').stat().st_size} -> items/{item_id}/", 0


def hold(data, f, typ, tag, url=""):
    """Types without a handler yet: keep the item, record it, process later."""
    (data / "hold").mkdir(exist_ok=True)
    shutil.move(str(f), str(data / "hold" / f.name))
    upsert_row(data, f.name, row(f.name, typ, tag, {"claim": f"({typ} handler not implemented yet)", "source": url,
                                                    "links": [url] if url else [], "worth": "", "action": "held"}))
    return None, f"type={typ} not implemented -> hold/", 0


# ---------- housekeeping ----------

def apply_overrides(data):
    path = data / "index" / "overrides.json"
    o = load_json(path, {})
    for name, decision in list(o.items()):
        src = next((d / name for d in (data / "archive", data / "delete") if (d / name).exists()), None)
        dest = data / ("archive" if decision == "keep" else "delete")
        if src and src.parent != dest:
            shutil.move(str(src), str(dest / name))
        set_action(data, name, "kept by you" if decision == "keep" else "binned by you")
        print(f"override {name} -> {decision}")
        del o[name]
    if path.exists():
        save_json(path, o)
    return len(o)


def update_nudges(data, tag, worth):
    if not tag:
        return
    stats_path = data / "state" / "tag-stats.json"
    stats = load_json(stats_path, {})
    stats[tag] = stats.get(tag, 0) + 1 if worth < KEEP else 0
    save_json(stats_path, stats)
    lines = [f"stop capturing '{t}': {n} in a row scored below {KEEP}" for t, n in sorted(stats.items()) if n >= 2]
    (data / "index" / "nudges.md").write_text("\n".join(lines) + ("\n" if lines else ""))


def purge_delete(data):
    cutoff = now() - timedelta(days=PURGE_DAYS)
    n = 0
    for f in (data / "delete").glob("*"):
        m = NAME.match(f.name)
        if m and datetime.strptime(m.group(2) + m.group(3), "%Y%m%d%H%M%S").replace(tzinfo=timezone.utc) < cutoff:
            f.unlink()
            n += 1
    return n


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", default=".", help="path to the checked-out data repo")
    ap.add_argument("--retry-held", action="store_true", help="move failed video URLs from hold/ back to inbox/ first")
    args = ap.parse_args()
    data = Path(args.data).resolve()
    for d in ("inbox", "archive", "delete", "index", "state"):
        (data / d).mkdir(exist_ok=True)
    for f in month_files(data / "index"):
        if migrate(f):
            print(f"migrated {f.name} to typed columns")
    failed_path = data / "state" / "failed.json"
    failed = load_json(failed_path, {})

    if args.retry_held and (data / "hold").exists():
        for f in sorted((data / "hold").glob("*.url")):
            if video.classify(first_url(f)) == "video":
                shutil.move(str(f), str(data / "inbox" / f.name))
                failed.pop(f.name, None)
                set_action(data, f.name, "retrying")
                print(f"retry {f.name}: hold/ -> inbox/")

    apply_overrides(data)
    ok = errors = skipped = 0
    for f in sorted((data / "inbox").iterdir()):
        if f.name.startswith(".") or not f.is_file():
            continue
        m = NAME.match(f.name)
        if not m:
            print(f"skip {f.name}: name is not YYYYMMDD-HHMMSS[-tag].png|jpg|url|pdf")
            skipped += 1
            continue
        tag = re.sub(r"[^a-z0-9-]+", "-", urllib.parse.unquote(m.group(4) or "").lower()).strip("-")
        sensitive = bool(m.group(1)) or tag == "private"
        ext = m.group(5).lower()
        try:
            if ext in ("url", "txt"):
                obj, note, n = handle_url(data, f, tag, sensitive, failed.get(f.name, 0))
                if obj is None and n:
                    failed[f.name] = n if n < MAX_ATTEMPTS else 0
                    if not failed[f.name]:
                        del failed[f.name]
                    errors += 1
                    print(f"retry {f.name} {note}")
                    continue
            elif ext == "pdf":
                obj, note, _ = hold(data, f, "doc", tag)
            else:
                obj, note = handle_image(data, f, tag, sensitive)
        except (urllib.error.URLError, ValueError, KeyError, RuntimeError, TypeError, OSError) as e:
            failed[f.name] = failed.get(f.name, 0) + 1
            errors += 1
            print(f"error {f.name} attempt {failed[f.name]}: {type(e).__name__}: {str(e)[:200]}")
            if failed[f.name] >= MAX_ATTEMPTS and f.exists():
                upsert_row(data, f.name, row(f.name, "image" if ext in ("png", "jpg", "jpeg") else "video", tag,
                                             {"claim": "(extraction failed)", "worth": 1, "action": "bin"}))
                shutil.move(str(f), str(data / "delete" / f.name))
                del failed[f.name]
            continue
        failed.pop(f.name, None)
        if obj:
            update_nudges(data, tag, obj["worth"])
            ok += 1
            print(f"ok {f.name} worth={obj['worth']} {note}")
        else:
            skipped += 1
            print(f"held {f.name} {note}")

    save_json(failed_path, failed)
    purged = purge_delete(data)
    print(f"summary processed={ok} errors={errors} skipped={skipped} purged={purged}")
    return 0  # never fail the job: rows for errors/retries must still be committed


if __name__ == "__main__":
    sys.exit(main())
