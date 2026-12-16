#!/bin/bash
set -euo pipefail
project_dir="$(cd "$(dirname "$0")/.." && pwd)"
cd "$project_dir"
if [ ! -d frontend/dist ]; then npm --prefix frontend run build; fi
exec .venv/bin/python -m uvicorn marketpilot.app:app --host 127.0.0.1 --port 8787
