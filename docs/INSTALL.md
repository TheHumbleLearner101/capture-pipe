# Install capture-pipe

This takes about 20 minutes and is all done in a web browser plus your iPhone. You need:
- a GitHub account
- a free Cloudflare account
- an API key for an OpenAI-compatible model (OpenAI, OpenRouter, Venice and others)

Read the Security section of the [README](../README.md) first. Your screenshots will leave your phone.

---

## 1. Create your private data repo

1. On GitHub, click **+ > New repository**. Name it `capture-data`, choose **Private**, tick **Add a README**, and click **Create**.
2. In the new repo click **Add file > Create new file**. Type this as the name, including the slashes:
   `.github/workflows/capture.yml`
   Paste in the contents of [`templates/data-repo/.github/workflows/capture.yml`](../templates/data-repo/.github/workflows/capture.yml), then click **Commit changes**.
   *If you forked capture-pipe:* change `TheHumbleLearner101/capture-pipe` in the `uses:` line to your fork. Also set `pipe_repo:` under `with:`.
3. Click **Add file > Create new file** again. Name it `config.env` and paste [`templates/data-repo/config.env`](../templates/data-repo/config.env). Edit these values, then commit:
   - `LLM_BASE_URL`, `TEXT_MODEL`, `VISION_MODEL`: your provider. OpenAI's defaults work as they are.
   - `CF_PAGES_PROJECT`: a name for your review site. Make it hard to guess, e.g. `captures-7k2q9x`. Lowercase letters, digits and dashes only.

The `inbox/`, `archive/`, `delete/` and `index/` folders are created automatically on the first run.

## 2. Make the two keys you'll need

**a) A Cloudflare API token, so the workflow can publish the page**
1. Go to Cloudflare dashboard > top-right profile > **My Profile > API Tokens > Create Token > Custom token**.
2. Add the permission **Account > Cloudflare Pages > Edit**. Leave everything else empty, then click **Create**. Copy the token.
3. Copy your **Account ID**. It's shown on the dashboard home page, in the right-hand column, or in the URL after `dash.cloudflare.com/`.

**b) A GitHub fine-grained token, for the Shortcut and the page's Keep/Bin buttons**
1. Go to GitHub > profile picture > **Settings > Developer settings > Personal access tokens > Fine-grained tokens > Generate new token**.
2. Fill it in:
   - Name: `capture-pipe`
   - Expiration: 90 days
   - Repository access: **Only select repositories** > `capture-data`
   - Permissions > Repository permissions > **Contents: Read and write**. Leave everything else as "No access". GitHub adds "Metadata: Read" itself.
3. Click **Generate** and copy the token (it starts with `github_pat_`). You can't see it again later.

**c) A page key**
Make a random string of 32 or more letters and digits, for example from a password manager. This is
what lets you, and only you, open the review page.

## 3. Add secrets to the data repo

In `capture-data`, go to **Settings > Secrets and variables > Actions > New repository secret** and add:

| Name | Value |
|---|---|
| `LLM_API_KEY` | your model API key |
| `CLOUDFLARE_API_TOKEN` | token from 2a |
| `CLOUDFLARE_ACCOUNT_ID` | account ID from 2a |
| `PAGE_KEY` | the random string from 2c |
| `PAGES_GH_TOKEN` | the GitHub token from 2b |
| `TELEGRAM_BOT_TOKEN`, `TELEGRAM_CHAT_ID` | optional, only if you want the digest on Telegram too |
| `YTDLP_COOKIES`, `YTDLP_PROXY` | optional, for shared reels/videos when Instagram blocks the runner (README, "Instagram blocks datacentre IPs") |

## 4. First run

In `capture-data`, go to **Actions**. If GitHub asks, enable workflows. Then click **capture > Run workflow**,
pick mode **deploy**, and click **Run workflow**.

When it goes green (about a minute), open the run and expand **Build and deploy review page**. The last
lines show your site address, `https://<CF_PAGES_PROJECT>.pages.dev`.

## 5. Install the Shortcut on your iPhone

1. On the iPhone, open this repo's [`shortcut/Capture.shortcut`](../shortcut/Capture.shortcut) in Safari, tap **Download** (or "View raw"), then open the downloaded file. The Shortcuts app shows **Add Shortcut**.
2. It asks two questions:
   - **Your private data repo:** type `your-github-username/capture-data`.
   - **Fine-grained GitHub token:** paste the `github_pat_...` token from step 2b.
3. Tap **Add Shortcut**.
4. Test it: take a screenshot, tap the thumbnail, then **Share > Capture**. Leave the tag empty or type one word, and tap Done.
   - The first time, iOS asks *"Allow Capture to connect to api.github.com?"*. Tap **Always Allow**.
   - If iOS asks about sharing large amounts of data, allow it (Settings > Apps > Shortcuts > Advanced > **Allow Sharing Large Amounts of Data**).
5. **Back Tap (optional):** go to Settings > Accessibility > Touch > **Back Tap > Double Tap > Capture**. A double tap on the back of the phone now screenshots the current screen and sends it.

**Sharing a reel or video:** in Instagram, TikTok or YouTube, tap **Share** on the post, then **Capture** (it's under "More" the first time). Only the link is sent. The breakdown appears on the page under **Video**, usually within 3-5 minutes. If Instagram blocks the download, the row shows **needs retry**: see the README.

Tag tips: one word, e.g. `ai`, `recipe`, `repo`. The tag `private` means the image is deleted as
soon as it has been read. Its row is kept, but the image still passed through GitHub and the model.

## 6. Open the review page and add it to your home screen

1. In Safari on the iPhone, open `https://<CF_PAGES_PROJECT>.pages.dev/?k=<PAGE_KEY>`.
2. Tap **Share > Add to Home Screen**. The icon opens straight to your captures, from anywhere.
3. **Keep** and **Bin** save to the repo. The image moves on the next run.

## 7. Check it worked

Within about a minute of a capture, the **Actions** tab shows a green **capture** run. In `index/` there's a
`YYYY-MM.md` file with your row, and the image is in `archive/` (worth 3+) or `delete/`. Refresh the page
and the row is there.

## Troubleshooting

| Symptom | Fix |
|---|---|
| Shortcut shows a 404 from GitHub | Wrong `owner/repo` answer, or the token isn't scoped to that repo. Edit the first two Text actions in the Shortcut. |
| Shortcut shows a 401 | The token has expired or was revoked. Make a new one (step 2b) and paste it into the second Text action. |
| Run fails at Ingest with `LLM_API_KEY is not set` | Add the secret (step 3). |
| Run fails with HTTP 400/404 from the model | Check `LLM_BASE_URL` and the model names in `config.env`. |
| Page says `Not found` | The `?k=` value doesn't match `PAGE_KEY`. |
| Page says `PAGE_KEY is not configured` | Add the `PAGE_KEY` secret, then run the workflow with mode `deploy`. |
| Keep/Bin says "not configured" | Add `PAGES_GH_TOKEN`, then run mode `deploy`. |
| A reel row says `needs retry` or `failed` | Instagram blocked the runner. Add `YTDLP_COOKIES` or `YTDLP_PROXY`, then run the workflow with mode **retry**. |
| Nothing happens after a capture | Check the Actions tab. Pushes from the Shortcut trigger a run. The 6-hourly run is the fallback. |

## Uninstall

1. Delete the Shortcut.
2. Delete the GitHub token (Settings > Developer settings).
3. Delete the Cloudflare Pages project and API token.
4. Delete the `capture-data` repo.
