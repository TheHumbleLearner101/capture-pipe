#!/bin/sh
# Run capture-pipe entirely on your own machine: no GitHub, no Cloudflare.
# Needs: python3, tesseract (brew install tesseract / apt install tesseract-ocr),
# and any OpenAI-compatible endpoint. For fully offline use, run Ollama with a
# vision model and set LLM_BASE_URL=http://localhost:11434/v1 LLM_API_KEY=ollama
# TEXT_MODEL=llama3.2-vision VISION_MODEL=llama3.2-vision.
#
# Usage: local/run_local.sh [data-dir]      (default: local/data)
# Drop screenshots named YYYYMMDD-HHMMSS[-tag].png|jpg into <data-dir>/inbox first.
set -e
HERE=$(cd "$(dirname "$0")/.." && pwd)
DATA=${1:-$HERE/local/data}
mkdir -p "$DATA/inbox" "$DATA/archive" "$DATA/delete" "$DATA/index"
[ -f "$DATA/config.env" ] && set -a && . "$DATA/config.env" && set +a
python3 "$HERE/pipe/ingest.py" --data "$DATA"
python3 "$HERE/pipe/digest.py" --data "$DATA"
python3 "$HERE/pipe/build_page.py" --data "$DATA" --out "$DATA/_site"
echo "Review page: open $DATA/_site/index.html (keep/bin choices stay in the browser in local mode)"
