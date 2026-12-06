#!/usr/bin/env bash
set -euo pipefail
project_root="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$project_root"
if [[ ! -f .env || ! -x .venv/bin/python || -z "${SEO_MCP_TOKEN:-}" ]]; then
  echo 'Prepara el entorno y configura SEO_MCP_TOKEN de forma privada antes de iniciar MCP.' >&2
  exit 1
fi
exec uv run --locked --no-sync --env-file .env python manage.py seo_mcp
