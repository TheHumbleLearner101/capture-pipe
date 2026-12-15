# capture data (private)

Data for [capture-pipe](https://github.com/TheHumbleLearner101/capture-pipe). Keep this repo PRIVATE.

- `inbox/` screenshots land here from the iPhone Shortcut
- `archive/` kept images (worth 3+)
- `delete/` low-value images, removed after `PURGE_DAYS`
- `items/<id>/` video breakdowns: extract.json, transcript.txt, breakdown.md, 3 frames (no video files)
- `hold/` items waiting: failed video URLs (retry with workflow mode `retry`) and types without a handler yet
- `index/YYYY-MM.md` one row per item (`type` = image, video, link, doc); `index/digest-*.txt` weekly digests
- `config.env` settings; secrets live in Settings > Secrets and variables > Actions
