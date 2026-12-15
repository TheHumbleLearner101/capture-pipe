"""Video branch: a shared URL (Instagram reel, TikTok, YouTube Short, ...) -> breakdown.

download (yt-dlp) -> transcript (whisper.cpp) -> cuts and pacing (PySceneDetect, ffmpeg
fallback) -> 3 frames at 360px wide -> vision pass over frames + transcript -> extract.

Writes items/<id>/{extract.json, transcript.txt, frame-1.jpg..frame-3.jpg, breakdown.md}.
The video file itself is deleted after analysis and never committed (see README, media store).

Raises DownloadError for anything that looks like a block, rate limit or login wall, so the
caller can record a clean "needs retry" row instead of crashing.
"""
import json
import os
import re
import shutil
import subprocess
import tempfile
from pathlib import Path

from common import env

VIDEO_HOSTS = re.compile(r"(^|\.)(instagram\.com|tiktok\.com|youtube\.com|youtu\.be|vimeo\.com|facebook\.com|fb\.watch|threads\.net)$", re.I)


class DownloadError(Exception):
    pass


def classify(url):
    """Return 'video' for hosts yt-dlp handles as video, else 'link'."""
    from urllib.parse import urlparse
    u = urlparse(url)
    host = (u.hostname or "").lower()
    if not VIDEO_HOSTS.search(host):
        return "link"
    if "youtube.com" in host and not re.match(r"^/(watch|shorts/|live/)", u.path):
        return "link"
    if "instagram.com" in host and not re.match(r"^/(reel|reels|p|tv)/", u.path):
        return "link"
    return "video"


def sub(cmd, timeout=600):
    return subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)


def download(url, work):
    cmd = ["yt-dlp", "--no-playlist", "--no-progress", "--write-info-json", "--no-write-comments",
           "-f", "mp4[height<=1280]/best[ext=mp4]/best", "--max-filesize", "200M",
           "-o", str(work / "video.%(ext)s"), url]
    cookies = env("YTDLP_COOKIES_FILE")
    tmp_cookie = None
    if not cookies and env("YTDLP_COOKIES"):
        tmp_cookie = work / "cookies.txt"
        tmp_cookie.write_text(env("YTDLP_COOKIES"))
        cookies = str(tmp_cookie)
    if cookies:
        cmd[1:1] = ["--cookies", cookies]
    if env("YTDLP_PROXY"):
        cmd[1:1] = ["--proxy", env("YTDLP_PROXY")]
    try:
        r = sub(cmd, timeout=300)
    except subprocess.TimeoutExpired:
        raise DownloadError("yt-dlp timed out")
    finally:
        if tmp_cookie and tmp_cookie.exists():
            tmp_cookie.unlink()
    vids = [p for p in work.glob("video.*") if p.suffix not in (".json", ".part")]
    if r.returncode != 0 or not vids:
        err = " ".join(l for l in (r.stderr or "").splitlines() if "ERROR" in l)[:240] or f"exit {r.returncode}"
        raise DownloadError(err)
    info = {}
    j = next(work.glob("video*.info.json"), None)
    if j:
        try:
            info = json.loads(j.read_text())
        except ValueError:
            pass
    return vids[0], info


def duration(video):
    r = sub(["ffprobe", "-v", "error", "-show_entries", "format=duration:stream=width,height", "-of", "json", str(video)])
    d = json.loads(r.stdout or "{}")
    w = h = 0
    for s in d.get("streams", []):
        if s.get("width"):
            w, h = s["width"], s["height"]
            break
    return float(d.get("format", {}).get("duration", 0) or 0), w, h


def cuts(video, dur):
    """Scene cut count. PySceneDetect if installed, else ffmpeg scene filter at 0.3 (a floor)."""
    try:
        from scenedetect import detect, ContentDetector
        scenes = detect(str(video), ContentDetector())
        return max(0, len(scenes) - 1), "pyscenedetect"
    except ImportError:
        r = sub(["ffmpeg", "-hide_banner", "-i", str(video), "-vf", "select='gt(scene,0.3)',showinfo", "-f", "null", "-"])
        return len(re.findall(r"pts_time:", r.stderr or "")), "ffmpeg-scene-0.3"


def transcript(video, work):
    model = env("WHISPER_MODEL_PATH")
    binary = env("WHISPER_BIN", "whisper-cli")
    if not model or not Path(model).exists() or not shutil.which(binary):
        return "", "skipped (no whisper model)"
    wav = work / "audio.wav"
    r = sub(["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", "-i", str(video), "-ar", "16000", "-ac", "1", str(wav)])
    if r.returncode != 0 or not wav.exists():
        return "", "no audio track"
    r = sub([binary, "-m", model, "-f", str(wav), "-l", "auto", "-nt", "-np", "-otxt", "-of", str(work / "transcript")], timeout=900)
    t = work / "transcript.txt"
    text = t.read_text().strip() if t.exists() else ""
    return text, Path(model).name


def frames(video, dur, out):
    """3 frames: the hook (0.8s), the middle, near the end. 360px wide JPEG."""
    stamps = [min(0.8, dur * 0.1), dur * 0.5, max(dur - 1.0, dur * 0.9)]
    paths = []
    for i, t in enumerate(stamps, 1):
        p = out / f"frame-{i}.jpg"
        sub(["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", "-ss", f"{t:.2f}", "-i", str(video),
             "-frames:v", "1", "-vf", "scale=360:-2", "-q:v", "5", str(p)])
        if p.exists():
            paths.append(p)
    return paths, stamps


PROMPT = """You are breaking down a short-form video for private format research.
You get 3 frames (at {stamps}), the transcript, and the post metadata.
Return ONLY a JSON object with keys:
claim (one standalone sentence: the useful idea or takeaway of the video),
hook (what happens and is said/shown in the first 1.5 seconds),
hook_text (on-screen text visible in frame 1, verbatim, or empty),
visual_type (e.g. talking head, AI-generated, b-roll montage, screen recording, product shots),
setting (where it is filmed), outfit (what the person wears, or empty if no person),
voice (human, AI voice, voiceover, music only, none),
on_screen_text (style of captions/overlays),
structure (beat by beat, short, with rough timestamps),
cta (call to action, or empty),
tags (array of short lowercase topics), worth (integer 1-5: 5 = act on it now, 3 = worth keeping, 1 = no value),
action (one of: use now, reference, bin).
User tag hint: {tag}
Metadata: {meta}
Transcript:
{transcript}"""


def handle(url, item_dir, tag, call_model):
    """Run the whole branch. call_model(content_list, vision=True) -> dict."""
    import base64
    work = Path(tempfile.mkdtemp(prefix="cp-video-"))
    try:
        video, info = download(url, work)
        dur, w, h = duration(video)
        n_cuts, cut_method = cuts(video, dur)
        text, whisper_model = transcript(video, work)
        item_dir.mkdir(parents=True, exist_ok=True)
        frame_paths, stamps = frames(video, dur, item_dir)
        uid = str(info.get("uploader_id") or "")
        handle_ = info.get("channel") or (uid if uid and not uid.isdigit() else "") or info.get("uploader") or ""
        meta = {"handle": handle_, "uploader": info.get("uploader", ""), "duration_s": round(dur, 1),
                "caption": (info.get("description") or "")[:1500], "title": info.get("title", ""),
                "views": info.get("view_count"), "likes": info.get("like_count"), "upload_date": info.get("upload_date")}
        content = [{"type": "text", "text": PROMPT.format(stamps=", ".join(f"{s:.1f}s" for s in stamps), tag=tag or "none",
                                                          meta=json.dumps(meta, ensure_ascii=False), transcript=text[:8000] or "(none)")}]
        for p in frame_paths:
            content.append({"type": "image_url", "image_url": {"url": "data:image/jpeg;base64," + base64.b64encode(p.read_bytes()).decode()}})
        obj = call_model(content)
        pacing = round(n_cuts / dur * 10, 1) if dur else 0
        obj.update({"type": "video", "kind": "reel" if "instagram.com" in url else "video", "url": url,
                    "handle": handle_, "duration_s": round(dur, 1), "resolution": f"{w}x{h}", "cuts": n_cuts,
                    "cuts_per_10s": pacing, "cut_method": cut_method, "whisper_model": whisper_model,
                    "frames": [p.name for p in frame_paths], "caption": meta["caption"],
                    "views": meta["views"], "likes": meta["likes"], "upload_date": meta["upload_date"]})
        obj["pacing"] = f"{n_cuts} cuts in {dur:.1f}s ({pacing}/10s)"
        (item_dir / "transcript.txt").write_text(text + "\n")
        (item_dir / "extract.json").write_text(json.dumps(obj, indent=2, ensure_ascii=False) + "\n")
        (item_dir / "breakdown.md").write_text(breakdown_md(obj, text))
        return obj
    finally:
        shutil.rmtree(work, ignore_errors=True)  # the MP4 never leaves the runner


def breakdown_md(o, text):
    g = lambda k: "-" if o.get(k) in (None, "", []) else str(o.get(k))
    lines = [f"# {g('kind')}: @{g('handle')}", "", f"Source: {g('url')}", "",
             f"- Length / size: {g('duration_s')}s, {g('resolution')}",
             f"- Cuts: {g('cuts')}, per 10s: {g('cuts_per_10s')} ({g('cut_method')}; a floor, misses jump cuts on the same background)",
             f"- First 1.5 seconds: {g('hook')}", f"- Hook text on screen: {g('hook_text')}",
             f"- Visual type: {g('visual_type')}", f"- Setting: {g('setting')}", f"- Outfit: {g('outfit')}",
             f"- Voice: {g('voice')}", f"- On-screen text: {g('on_screen_text')}", f"- Structure: {g('structure')}",
             f"- CTA: {g('cta')}", f"- Claim: {g('claim')}", f"- Worth: {g('worth')}/5, {g('action')}",
             "", "Frames: " + " ".join(f"![{f}]({f})" for f in o.get("frames", [])), "",
             f"Transcript (whisper.cpp {g('whisper_model')}, verbatim, unedited):", "", "> " + (text.replace("\n", "\n> ") or "(none)"), ""]
    return "\n".join(lines)
