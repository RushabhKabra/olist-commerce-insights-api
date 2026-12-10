#!/usr/bin/env bash
# Exit 0 when GET /health returns 200. Uses the stdlib so the slim image needs no curl.
set -euo pipefail

url="${1:-http://127.0.0.1:8000/health}"
python3 -c 'import sys, urllib.request
url = sys.argv[1]
with urllib.request.urlopen(url, timeout=5) as response:
    sys.stdout.write(response.read().decode())
    sys.stdout.write("\n")
' "$url"
