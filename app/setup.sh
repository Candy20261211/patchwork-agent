#!/bin/sh
# Patchwork setup: stdlib-only, so all we need is a venv with python3.
set -e
cd "$(dirname "$0")"
if [ ! -x .venv/bin/python ]; then
  python3 -m venv .venv
fi
.venv/bin/python -c "import sys; print('python', sys.version.split()[0])"
mkdir -p data/snapshots
test -f data/watches.json || cat > data/watches.json <<'JSON'
[
  {"id": "demo-a", "url": "/demo/shop-a.html",
   "condition": {"type": "price_below", "value": 40},
   "notify": "Tell me when the enamel mug drops under $40"},
  {"id": "demo-b", "url": "/demo/shop-b.html",
   "condition": {"type": "price_below", "value": 40},
   "notify": "Tell me when the camp kettle drops under $40"}
]
JSON
echo setup-ok
