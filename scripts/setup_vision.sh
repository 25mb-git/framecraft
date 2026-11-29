#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")/.."
[[ "$(uname -s)" == Darwin ]] || { echo 'Find characters requires macOS 14 or newer. Manual selection remains available.' >&2; exit 1; }
command -v xcrun >/dev/null || { echo 'Install Apple Command Line Tools to build the optional character finder.' >&2; exit 1; }
mkdir -p runtime
xcrun swiftc -O native/vision_proposals.swift -o runtime/vision-proposals.new
mv runtime/vision-proposals.new runtime/vision-proposals
printf 'Character finder ready. Restart the public server after updating source.\n'
