#!/usr/bin/env bash
set -euo pipefail
project_root="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$project_root"
if [[ ! -f .env || ! -x .venv/bin/python ]]; then
  echo 'Prepara el proyecto con bash scripts/setup.sh antes de comprobarlo.' >&2
  exit 1
fi
uv sync --locked --check --no-python-downloads --no-build
uv pip check
uv run --locked --no-sync --env-file .env python manage.py check --database default
uv run --locked --no-sync --env-file .env python manage.py migrate --check
uv run --locked --no-sync --env-file .env python manage.py test tests --keepdb --noinput --verbosity 2
