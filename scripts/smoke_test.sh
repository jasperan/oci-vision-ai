#!/usr/bin/env bash
# Build the wheel, install it alone in a clean environment, and use it the way a new user would.
# This is what catches missing package data and undeclared dependencies; behaviour is in tests/.
set -euo pipefail

root=$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)
work=$(mktemp -d)
server=""
cleanup() {
  [[ -n "$server" ]] && kill "$server" 2>/dev/null || true
  rm -rf "$work"
}
trap cleanup EXIT

uv build --quiet --out-dir "$work/dist" "$root"
uv venv --quiet "$work/venv"
uv pip install --quiet --python "$work/venv/bin/python" "$work"/dist/*.whl
cd "$work"
cli="$work/venv/bin/oci-vision"

"$cli" --version
"$cli" analyze street_dogs.jpg --demo --save-overlay overlay.png >/dev/null
"$cli" analyze street_dogs.jpg --demo -f html -o report.html >/dev/null
"$cli" eval --demo -f json > eval.json
"$cli" cockpit --demo --screenshot cockpit.svg >/dev/null
"$cli" showcase --demo --output-dir site >/dev/null
test -s overlay.png && test -s report.html && test -s cockpit.svg && test -s site/index.html

port=$("$work/venv/bin/python" -c 'import socket; s = socket.socket(); s.bind(("127.0.0.1", 0)); print(s.getsockname()[1])')
"$cli" web --demo --port "$port" >/dev/null &
server=$!

"$work/venv/bin/python" - "$port" <<'PY'
import json
import re
import sys
import time
import urllib.error
import urllib.request

base = f"http://127.0.0.1:{sys.argv[1]}"
for _ in range(60):
    try:
        html = urllib.request.urlopen(base).read().decode()
        break
    except urllib.error.URLError:
        time.sleep(0.25)
else:
    raise SystemExit("The studio did not start")
for path in re.findall(r'(?:src|href)="(/[^"]+)"', html):
    assert urllib.request.urlopen(base + path).status == 200, path

scores = json.load(open("eval.json"))
assert (scores["true_positives"], scores["false_positives"], scores["false_negatives"]) == (8, 2, 9), scores
PY

echo "The wheel works on its own."
