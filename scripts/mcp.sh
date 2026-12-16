#!/bin/bash
set -euo pipefail
project_dir="$(cd "$(dirname "$0")/.." && pwd)"
cd "$project_dir"
exec .venv/bin/python -m marketpilot.mcp_server "$@"
