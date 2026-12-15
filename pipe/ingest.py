#!/usr/bin/env python3
"""Process every screenshot in <data>/inbox once.

For each image: OCR (tesseract) -> if fewer than MIN_OCR_CHARS characters, send the image
to a vision model instead -> structured JSON -> one row in index/YYYY-MM.md -> move the image
to archive/ (worth >= KEEP_THRESHOLD) or delete/ (lower). Sensitive captures (name starts
with "s-" or tag "private") keep their row but the image is removed straight away.

Also applies keep/bin decisions from index/overrides.json (written by the review page) and
purges delete/ files older than PURGE_DAYS.

Logs print file names, scores and destinations only, never extracted text.
Config is environment variables (see README). Standard library only, plus the tesseract binary.
"""
import argparse
import base64
import json
import re
import shutil
import subprocess
import sys
import urllib.error
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import HEADER, NAME, env, esc, load_json, save_json, split_row  # noqa: E402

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


def ocr(path):
    try:
        r = subprocess.run(["tesseract", str(path), "stdout"], capture_output=True, text=True, timeout=120)
        return r.stdout.strip()
    except (OSError, subprocess.TimeoutExpired):
        return ""


def parse_json(text):
    text = re.sub(r"^```(?:json)?\s*|\s*```$", "", text.strip(), flags=re.I)
    try:
        return json.loads(text)
    except ValueError:
        m = re.search(r"\{.*\}", text, re.S)
        if not m:
            raise
        return json.loads(m.group(0))


def extract(path, text, tag):
    key = env("LLM_API_KEY")
    if not key:
        raise RuntimeError("LLM_API_KEY is not set")
    vision = len(text) < MIN_OCR
    model = VISION_MODEL if vision else TEXT_MODEL
    content = [{"type": "text", "text": PROMPT + (tag or "none") + ("" if vision else "\n\nOCR text:\n" + text[:12000])}]
    if vision:
        mime = "image/png" if path.suffix.lower() == ".png" else "image/jpeg"
        content.append({"type": "image_url", "image_url": {"url": f"data:{mime};base64," + base64.b64encode(path.read_bytes()).decode()}})
    body = {"model": model, "temperature": 0, "messages": [{"role": "user", "content": content}]}
    req = urllib.request.Request(BASE_URL + "/chat/completions", json.dumps(body).encode(),
                                 {"Authorization": "Bearer " + key, "Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=180) as r:
        raw = json.loads(r.read())
    obj = parse_json(raw["choices"][0]["message"]["content"])
    if not isinstance(obj, dict):
        raise ValueError("model did not return an object")
    return obj, ("vision" if vision else "ocr"), model


def lst(v):
    if isinstance(v, str):
        v = [v] if v else []
    return [str(x) for x in (v or []) if str(x).strip()]


def append_row(data, when, name, tag, obj):
    f = data / "index" / f"{when:%Y-%m}.md"
    f.parent.mkdir(parents=True, exist_ok=True)
    if not f.exists():
        f.write_text(HEADER)
    cells = [when.strftime("%Y-%m-%dT%H:%M:%SZ"), name, tag, obj["claim"], obj.get("source", ""),
             ", ".join(lst(obj.get("links"))), ", ".join(lst(obj.get("repos"))), ", ".join(lst(obj.get("tags"))),
             str(obj["worth"]), obj["action"]]
    with f.open("a") as h:
        h.write("| " + " | ".join(esc(c) for c in cells) + " |\n")


def set_action(data, name, action):
    for f in sorted((data / "index").glob("[0-9][0-9][0-9][0-9]-[0-9][0-9].md")):
        lines = f.read_text().splitlines(keepends=True)
        for i, line in enumerate(lines[2:], 2):
            a = split_row(line)
            if len(a) >= 10 and a[1] == name:
                a[9] = action
                lines[i] = "| " + " | ".join(esc(c) for c in a) + " |\n"
                f.write_text("".join(lines))
                return True
    return False


def apply_overrides(data):
    path = data / "index" / "overrides.json"
    o = load_json(path, {})
    if not o:
        return 0
    done = 0
    for name, decision in list(o.items()):
        src = next((d / name for d in (data / "archive", data / "delete") if (d / name).exists()), None)
        dest = data / ("archive" if decision == "keep" else "delete")
        if src and src.parent != dest:
            dest.mkdir(exist_ok=True)
            shutil.move(str(src), str(dest / name))
        set_action(data, name, "kept by you" if decision == "keep" else "binned by you")
        print(f"override {name} -> {decision}")
        del o[name]
        done += 1
    save_json(path, o)
    return done


def update_nudges(data, tag, worth):
    if not tag:
        return
    stats_path = data / "state" / "tag-stats.json"
    stats = load_json(stats_path, {})
    streak = stats.get(tag, 0) + 1 if worth < KEEP else 0
    stats[tag] = streak
    save_json(stats_path, stats)
    lines = [f"stop capturing '{t}': {n} in a row scored below {KEEP}" for t, n in sorted(stats.items()) if n >= 2]
    (data / "index" / "nudges.md").write_text("\n".join(lines) + ("\n" if lines else ""))


def purge_delete(data):
    cutoff = now() - timedelta(days=PURGE_DAYS)
    n = 0
    for f in (data / "delete").glob("*"):
        m = NAME.match(f.name)
        if not m:
            continue
        try:
            stamp = datetime.strptime(m.group(2) + m.group(3), "%Y%m%d%H%M%S").replace(tzinfo=timezone.utc)
        except ValueError:
            continue
        if stamp < cutoff:
            f.unlink()
            n += 1
    return n


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", default=".", help="path to the checked-out data repo")
    data = Path(ap.parse_args().data).resolve()
    for d in ("inbox", "archive", "delete", "index", "state"):
        (data / d).mkdir(exist_ok=True)
    failed_path = data / "state" / "failed.json"
    failed = load_json(failed_path, {})
    ok = errors = skipped = 0

    overridden = apply_overrides(data)

    for f in sorted((data / "inbox").iterdir()):
        if f.name.startswith(".") or not f.is_file():
            continue
        m = NAME.match(f.name)
        if not m:
            print(f"skip {f.name}: name is not YYYYMMDD-HHMMSS[-tag].png|jpg")
            skipped += 1
            continue
        tag = re.sub(r"[^a-z0-9-]+", "-", urllib.request.unquote(m.group(4) or "").lower()).strip("-")
        sensitive = bool(m.group(1)) or tag == "private"
        try:
            text = ocr(f)
            obj, route, model = extract(f, text, tag)
            obj["claim"] = str(obj.get("claim") or "(no claim)")
            obj["worth"] = max(1, min(5, int(obj.get("worth", 1))))
            obj["action"] = obj.get("action") if obj.get("action") in ("use now", "reference", "bin") else ("reference" if obj["worth"] >= KEEP else "bin")
        except (urllib.error.URLError, ValueError, KeyError, RuntimeError, TypeError) as e:
            failed[f.name] = failed.get(f.name, 0) + 1
            errors += 1
            print(f"error {f.name} attempt {failed[f.name]}: {type(e).__name__}: {str(e)[:200]}")
            if failed[f.name] >= MAX_ATTEMPTS:
                append_row(data, now(), f.name, tag, {"claim": "(extraction failed)", "worth": 1, "action": "bin"})
                shutil.move(str(f), str(data / "delete" / f.name))
                del failed[f.name]
            continue
        failed.pop(f.name, None)
        if sensitive:
            obj["action"] = "sensitive"
        append_row(data, now(), f.name, tag, obj)
        update_nudges(data, tag, obj["worth"])
        if sensitive:
            f.unlink()
            dest = "removed (sensitive)"
        else:
            target = data / ("archive" if obj["worth"] >= KEEP else "delete")
            shutil.move(str(f), str(target / f.name))
            dest = target.name + "/"
        ok += 1
        print(f"ok {f.name} route={route} model={model} ocr_chars={len(text)} worth={obj['worth']} -> {dest}")

    save_json(failed_path, failed)
    purged = purge_delete(data)
    print(f"summary processed={ok} errors={errors} skipped={skipped} overrides={overridden} purged={purged}")
    return 1 if errors and not ok else 0


if __name__ == "__main__":
    sys.exit(main())
