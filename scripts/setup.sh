#!/bin/bash
set -euo pipefail
project_dir="$(cd "$(dirname "$0")/.." && pwd)"
cd "$project_dir"
uv sync --all-extras --frozen
uv pip install --target data/vibe-deps --no-deps lightgbm==4.6.0
npm --prefix frontend ci
npm --prefix frontend run build
