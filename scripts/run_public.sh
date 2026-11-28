#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")/.."
exec .venv/bin/python -m uvicorn local_studio.public_app:application --factory --host 127.0.0.1 --port 8504 --workers 1 --no-proxy-headers --no-access-log --limit-concurrency 16 --timeout-keep-alive 5
