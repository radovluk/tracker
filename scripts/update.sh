#!/usr/bin/env bash
# Fetch both wallets from Etherscan, decode everything, and build site/index.html.
# Needs ESKEY (an Etherscan v2 API key) in the environment.
set -euo pipefail
cd "$(dirname "$0")/.."
PY="${PYTHON:-python3}"
mkdir -p work
"$PY" scripts/fetch.py work/raw.json
"$PY" scripts/decode.py work/raw.json work/decoded.json
"$PY" scripts/build.py work/decoded.json work/out work/raw.json
"$PY" scripts/build_site.py work/out site
