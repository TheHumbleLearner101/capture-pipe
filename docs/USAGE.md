# Using capture-pipe

## Capture a screenshot
1. Take the screenshot, tap the thumbnail, then **Share > Capture**. Or double-tap the back of the phone if Back Tap is set up.
2. Type a one-word tag or leave it empty, then tap Done. The tag `private` means the image is deleted as soon as it has been read.
3. About a minute later it's on the review page: kept if it scores 3 or more, binned if lower.

## Capture a reel or video
1. On the Instagram reel (or TikTok, or YouTube Short), tap **Share > Capture**. Only the link is sent.
2. About 2-4 minutes later it's on the page under **Video**, with the hook, pacing, visual type, setting, transcript and 3 frames.
3. If a download fails, the row shows **needs retry**. Some days that's normal, see "Three strikes" below.

## What `hold/` means
`hold/` is the waiting room. It holds two kinds of item:
- **Failed videos:** links that failed to download three times in a row.
- **Types with no handler yet:** plain links (not videos) and PDFs. Each has a row saying `held` and stays there until a handler exists.

Nothing in `hold/` is deleted.

## Three strikes
- **Each failed download** updates the item's single row to `needs retry (n/3)`. The link stays in `inbox/`, and the next run tries again: that's your next capture, or the 6-hourly safety net.
- **After the 3rd failure** the row says `failed: <reason>` and the link moves to `hold/`.
- **To try again:** in the data repo, go to **Actions > capture > Run workflow** and pick mode **retry**. Every held video goes back to the inbox. If Instagram keeps refusing, add the `YTDLP_COOKIES` secret (from a throwaway account) first. See the README.

## Revoke the token
If your phone is lost, or you think the token has leaked:
1. GitHub > Settings > Developer settings > Personal access tokens > **Fine-grained tokens**. Open `capture-pipe` and click **Delete**. It stops working at once.
2. Make a new one with the same settings: only the `capture-data` repo, Contents read and write.
3. Put the new token into the Shortcut: open it, edit the second Text action, and paste. Also update the `PAGES_GH_TOKEN` secret in the data repo, then run the workflow with mode **deploy**.

A leaked token can read and change the data repo only. It can't touch other repos, read your secrets, or edit workflows.
