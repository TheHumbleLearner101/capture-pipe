# capture-pipe

Screenshot something on your iPhone and forget about it. capture-pipe pulls out the useful part,
scores it, files a one-line note in an index, throws the image away if it isn't worth keeping,
and gives you a review page you can open from anywhere.

No server and no computer that has to stay on. It runs on GitHub Actions and Cloudflare Pages
(both free for this kind of volume), plus whichever OpenAI-compatible model API you choose.

```
iPhone Shortcut ──PUT──> private data repo /inbox ──push──> GitHub Actions
                                                         │ OCR (tesseract)
                                                         │ <40 chars? vision model reads the image instead
                                                         │ JSON: claim, source, links, repos, tags, worth 1-5, action
                                                         │ row -> index/YYYY-MM.md
                                                         │ worth >= 3 -> archive/   else -> delete/ (purged after 30 days)
                                                         └ commit, then deploy the review page to Cloudflare Pages
```

## What you get

- **Capture:** a Share-sheet and Back Tap Shortcut. Share a screenshot, or share a link (an Instagram reel, TikTok or YouTube Short) and only the URL is sent. You can add an optional one-word tag. The tag `private` means the image is deleted as soon as it has been read.
- **Index:** one markdown table per month in your data repo, which you can read on GitHub or in any editor.
- **Review page:** installable to your home screen. It shows every row and has a Keep/Bin toggle that writes back to the repo.
- **Weekly digest:** a plain text file (`index/digest-YYYY-MM-DD.txt`) listing the top 3 captures by worth plus the bin count, shown at the top of the page. Telegram delivery is optional.
- **Nudges:** if the same tag scores below 3 twice in a row, the digest tells you to stop capturing that kind of thing.

## Item types

Every capture is an item with a `type`. They share one inbox, one index and one schema, and ingest branches on the type:

| type | What the Shortcut sends | What ingest does | Status |
|---|---|---|---|
| `image` | the screenshot (`.jpg`) | OCR; if there's little text, a vision model reads the image instead; then extract, archive or delete | working |
| `video` | **only the URL** (`.url`) of a reel, TikTok, Short or other video | yt-dlp download, whisper.cpp transcript, PySceneDetect cut count and pacing, 3 frames, vision breakdown | working, but Instagram is flaky (see below) |
| `link` | the URL of anything that isn't a video | parked in `hold/` with a row | not implemented yet |
| `doc` | a PDF | parked in `hold/` with a row | not implemented yet |

Index columns: `time | file | type | tag | claim | source | links | repos | tags | worth | action | detail`.
Index files written by older versions are upgraded in place on the first run.

### Video breakdown

For each video, `items/<id>/` holds:
- `extract.json`, with the breakdown fields: `hook`, `hook_text`, `visual_type`, `setting`, `outfit`, `voice`, `on_screen_text`, `structure`, `cta`, `pacing` (cuts per 10 seconds), `claim`, `tags`, `worth`, `action`, plus `handle`, `duration_s`, `cuts` and the post caption and counts
- `transcript.txt`, produced by whisper.cpp
- `breakdown.md`, a human-readable version of the same
- `frame-1..3.jpg`, taken at the hook, the middle and near the end, **360px wide, never more than 3**

The row gets `type=video`, the tag `reel` (for Instagram) and `@handle` as its source.

**The video file is never committed.** It's deleted from the runner after analysis. If you want to keep the
MP4s, add an object store, e.g. Cloudflare R2 (S3-compatible, no egress fees) or Supabase Storage.
That isn't built in: add an upload step after `video.handle()` and write the object URL into `extract.json`.

### Instagram blocks datacentre IPs, so treat the video branch as flaky

**This is not solved.** On the test run (15 Dec 2026), Instagram served the reel to a GitHub runner without cookies or a proxy. That was one run on one day. GitHub's shared datacentre IPs do get throttled or login-walled on some days, and you should expect `needs retry` rows when that happens. The retry path below handles them, but it can't make Instagram cooperate.

GitHub's runners are datacentre IPs, and Instagram often answers them with a login wall or a rate limit.
TikTok and YouTube block less often, but still do sometimes. Ways to get it working:
1. **Cookies:** export a `cookies.txt` (Netscape format) from a logged-in browser session and save its contents as the repo secret `YTDLP_COOKIES`. Use a throwaway account: automated downloads can get an account flagged.
2. **Proxy:** set the secret `YTDLP_PROXY`, e.g. `http://user:pass@host:port` for a residential proxy.
3. **Run locally:** `local/run_local.sh` on a home connection works most reliably. Set `YTDLP_COOKIES_FILE` to a cookies path if you need one.

### Retry behaviour

A failed download is never a crash, and the item is never lost:
- **Each failure** updates the item's single row to `needs retry (n/3): <reason>`. The `.url` stays in `inbox/`, so the next run (the next capture, or the 6-hourly safety net) tries again.
- **After 3 failures** the row says `failed: <reason>` and the `.url` moves to `hold/`.
- **To retry later**, e.g. after adding cookies or a proxy: go to Actions > capture > Run workflow > mode **retry**. This moves every held video URL back to the inbox and processes it.
- **On the page**, these rows appear under the **Retry** filter, and the weekly digest counts them.

### Actions minutes

Private repos get **2,000 free minutes a month** on GitHub Free. A screenshot run takes about 1 minute. A video
run takes about 2-4 minutes with whisper.cpp **small**; the first run takes about 3 extra minutes to build
whisper.cpp, which is then cached. That's roughly 400 videos a month, or more if you capture fewer screenshots.
Don't switch to a larger whisper model on the free pool: medium and large are 3-10x slower on a 2-core runner.
`WHISPER_MODEL` in `pipe.yml` sets the model.

### Rights

The video branch is for **private reference and research**: studying formats, hooks and pacing for your own
work. The transcripts, frames and captions belong to their creators. **Don't republish them**, don't
redistribute the data repo, and keep it private. Downloading may also be against a platform's terms of
service, and that risk is yours. Only analyse content you're entitled to view.

## Two repos

| Repo | Visibility | Holds |
|---|---|---|
| `capture-pipe` (this one) | public | code only: scripts, reusable workflow, page, Shortcut |
| your data repo, e.g. `capture-data` | **private** | `inbox/ archive/ delete/ index/`, `config.env`, secrets, run logs |

The workflow is a reusable workflow, but it **runs inside your private data repo**. Your screenshots,
extracted text, secrets and run logs therefore never appear in this public repo.

## Install

Follow **[docs/INSTALL.md](docs/INSTALL.md)**. For day-to-day use, see **[docs/USAGE.md](docs/USAGE.md)**. It takes about 20 minutes and needs no coding.

## Security

Read this before you install.

**Your screenshots leave your phone.** Every capture goes to GitHub (your private repo), to the GitHub
Actions runner, and to the model API you configure. That includes captures tagged `private`. There is
no "stays on device" mode in the cloud version. If you need one, use the local mode below.

### The GitHub token in the Shortcut

The Shortcut holds a **fine-grained personal access token** scoped to *one repository* with *Contents:
read and write* and nothing else.

If someone gets that token, they can:
- read every file in the data repo: archived images and the full index of claims and links
- add, change or delete files in the data repo, and push commits to it
- trigger workflow runs by uploading files, which spends your model-API credit

They cannot:
- touch any other repository
- change repo settings
- read or change Actions secrets (your model key and Cloudflare token)
- edit workflow files (that needs the separate *Workflows* permission, which you don't grant)
- act as you anywhere else on GitHub

**To revoke a token:** go to GitHub > Settings > Developer settings > Personal access tokens > Fine-grained
tokens, open the token and click **Delete**. It stops working immediately. Then create a new token
and paste it into the Shortcut: open the Shortcut, edit the second Text action, or delete the Shortcut
and import it again.

Good habits:
- Set an expiry date on the token (90 days is a sensible default).
- Never share *your installed* Shortcut, because it carries the token. Share `shortcut/Capture.shortcut` from this repo instead; it asks each person for their own token.

### The review page

The page is protected by a **shared key**. A Pages Function checks it on every request, including the
HTML, and anything without the key gets a plain 404. You open `https://<project>.pages.dev/?k=<PAGE_KEY>`
once and add that URL to your home screen. A valid key also sets an HttpOnly cookie.

- The key is a long random string (24 characters minimum, 32+ recommended). Anyone who has the full URL can read your index rows and press Keep/Bin. They cannot read the images: the page never serves them.
- **To rotate the key:** change the `PAGE_KEY` secret in the data repo, then run the workflow once with mode `deploy`. Old links stop working.
- If you'd rather have login-based access, put a Cloudflare Access policy (one-time email PIN) on the Pages domain. It stacks with the key, so no code change is needed.
- The Pages Function holds a token (secret `PAGES_GH_TOKEN`, copied to Pages as `GH_TOKEN`) so Keep/Bin can write `index/overrides.json`. Use a fine-grained token with the same one-repo, contents-only scope. It can be the same token as the Shortcut's, or a second one so you can revoke them separately.

### Deleted images and git history

Git keeps history, so an image moved to `delete/` and then purged would normally stay recoverable from older
commits. To prevent that, the weekly run **squashes the data repo's history to a single commit**
(`PURGE_HISTORY=weekly`, the default). After that, deleted images are no longer reachable from the
repo. GitHub may keep unreachable objects on its servers for a while before garbage collection. If you
need a guaranteed wipe, delete the data repo.

### Model API

Your model provider receives either the OCR text or the image itself. Pick a provider whose data-retention
terms you accept, or run a local model (below).

### Run it entirely locally

You don't need GitHub, Cloudflare or a hosted model:

```sh
brew install tesseract          # or: apt install tesseract-ocr
# optional fully offline model: install Ollama, then `ollama pull llama3.2-vision`
export LLM_BASE_URL=http://localhost:11434/v1 LLM_API_KEY=ollama \
       TEXT_MODEL=llama3.2-vision VISION_MODEL=llama3.2-vision
local/run_local.sh ~/captures   # put images in ~/captures/inbox first
open ~/captures/_site/index.html
```

To get images onto the computer, point the Shortcut's Save File action at a synced folder (iCloud Drive,
Syncthing) instead of the GitHub upload, and run the script on a timer (cron or launchd). In local mode,
Keep/Bin choices stay in the browser.

## Configuration

`config.env` in the data repo (not secret):

| Key | Default | Meaning |
|---|---|---|
| `LLM_BASE_URL` | `https://api.openai.com/v1` | any OpenAI-compatible endpoint |
| `TEXT_MODEL` / `VISION_MODEL` | `gpt-4o-mini` | model used for OCR text / for images with little text |
| `KEEP_THRESHOLD` | `3` | worth needed to archive |
| `MIN_OCR_CHARS` | `40` | below this, the image goes to the vision model |
| `PURGE_DAYS` | `30` | age at which files in `delete/` are removed |
| `PURGE_HISTORY` | `weekly` | `off` keeps full git history |
| `CF_PAGES_PROJECT` | empty | Pages project name; empty skips deploys |

Secrets in the data repo (Settings > Secrets and variables > Actions): `LLM_API_KEY` (required),
`CLOUDFLARE_API_TOKEN`, `CLOUDFLARE_ACCOUNT_ID`, `PAGE_KEY` and `PAGES_GH_TOKEN` (for the page),
`TELEGRAM_BOT_TOKEN` and `TELEGRAM_CHAT_ID` (optional), and `YTDLP_COOKIES` and `YTDLP_PROXY` (optional, for the video branch).

## When it runs

- **On every upload:** a push to `inbox/` triggers a run, so a capture is usually indexed within about a minute.
- **Every 6 hours:** a safety-net run catches anything a push run missed.
- **Sunday 02:00 UTC:** the digest is written and history is purged.

There is deliberately no 15-minute cron. Private repos get 2,000 free Actions minutes a month, and a
15-minute schedule alone would use about 2,900.

## Files

| Path | What |
|---|---|
| `pipe/ingest.py` | item router: image / video / link / doc, index rows, retries, archive/delete, overrides, purge |
| `pipe/video.py` | video branch: yt-dlp, whisper.cpp, PySceneDetect, frames, vision breakdown |
| `pipe/digest.py` | weekly digest file + optional Telegram |
| `pipe/build_page.py`, `page/` | review page and its Pages Functions (key check, Keep/Bin) |
| `.github/workflows/pipe.yml` | the reusable workflow |
| `templates/data-repo/` | files to copy into your private data repo |
| `shortcut/Capture.shortcut` | signed iOS Shortcut; `build_shortcut.py` regenerates it |
| `local/run_local.sh` | run everything on your own machine |

## Licence

MIT
