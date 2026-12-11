#!/bin/sh
# One-time setup: Python venv + pinned jsQR (camera QR decoder, Apache-2.0), checked by SHA-256.
set -eu
cd "$(dirname "$0")/.."
python3 -m venv .venv
.venv/bin/pip install -q -r requirements.txt
JSQR_SHA=bc40c8a15196236b2314db0856f72ca0b49980cd5413b8c852a7349f5fee0859
tmp=$(mktemp)
curl -fsSL https://unpkg.com/jsqr@1.4.0/dist/jsQR.js -o "$tmp"
echo "$JSQR_SHA  $tmp" | sha256sum -c - >/dev/null || { echo "jsQR checksum mismatch" >&2; rm -f "$tmp"; exit 1; }
mv "$tmp" app/static/jsQR.js
echo "Setup done. Run: HC_USER=admin HC_PASS='choose-a-password' .venv/bin/python app/server.py --port 8090"
