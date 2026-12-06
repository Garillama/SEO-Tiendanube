#!/usr/bin/env bash
set -euo pipefail
project_root="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$project_root"
if [[ ! -f .env || ! -x .venv/bin/python ]]; then
  echo 'Prepara el entorno siguiendo README.md antes de iniciar.' >&2
  exit 1
fi
exec uv run --locked --no-sync --env-file .env python manage.py runserver 127.0.0.1:8000 --noreload --nothreading
