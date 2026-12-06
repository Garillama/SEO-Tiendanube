#!/usr/bin/env bash
set -euo pipefail
project_root="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$project_root"
if ! command -v uv >/dev/null; then
  echo 'La preparación requiere Python compatible y uv. Consulta README.md.' >&2
  exit 1
fi
export UV_CONCURRENT_DOWNLOADS=2
export UV_CONCURRENT_BUILDS=1
export UV_CONCURRENT_INSTALLS=1
uv sync --locked --no-python-downloads --no-build
uv run --locked --no-sync python scripts/setup_local.py
uv run --locked --no-sync --env-file .env python manage.py check
uv run --locked --no-sync --env-file .env python manage.py migrate --noinput
