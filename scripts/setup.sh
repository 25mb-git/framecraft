#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")/.."
if [[ "$(uname -s)" != Darwin || "$(uname -m)" != arm64 ]]; then
  echo 'This studio requires an Apple silicon Mac.' >&2
  exit 1
fi
command -v python3.12 >/dev/null || { echo 'Install Python 3.12 first (brew install python@3.12).'; exit 1; }
command -v ffmpeg >/dev/null || { echo 'Install FFmpeg first (brew install ffmpeg).'; exit 1; }
command -v ffprobe >/dev/null || { echo 'Install FFmpeg including ffprobe first.'; exit 1; }
if [[ ! -d .venv ]]; then python3.12 -m venv .venv; fi
.venv/bin/python -c 'import sys; assert sys.version_info[:2] == (3, 12), "Use a Python 3.12 virtual environment"'
.venv/bin/python -m pip install -r requirements.txt
printf '\nRuntime ready. Download models next:\n.venv/bin/python scripts/download_models.py\n'
