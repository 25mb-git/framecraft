#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")/.."
if [[ "$(uname -s)" != Darwin || "$(uname -m)" != arm64 ]]; then
  echo 'Story models require an Apple silicon Mac.' >&2
  exit 1
fi
command -v python3.12 >/dev/null || { echo 'Install Python 3.12 first.'; exit 1; }
if [[ ! -d .venv-story ]]; then python3.12 -m venv .venv-story; fi
.venv-story/bin/python -c 'import sys; assert sys.version_info[:2] == (3,12), "Use Python 3.12"'
.venv-story/bin/python -m pip install -r requirements-story.txt
printf '\nDownload story models next:\n.venv-story/bin/python scripts/download_story_models.py\n'
