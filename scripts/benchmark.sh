#!/usr/bin/env bash
set -euo pipefail
project_root="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$project_root"
label="${1:-$(date -u +%Y%m%dT%H%M%SZ)}"
if [[ ! "$label" =~ ^[a-zA-Z0-9_-]{1,60}$ ]]; then
  echo 'Usa una etiqueta de hasta 60 letras, números, guiones o guiones bajos.' >&2
  exit 1
fi
mkdir -p .logs
export SEO_LOCAL_BENCHMARK=1
export SEO_BENCHMARK_OUTPUT="$project_root/.logs/capacity-$label.json"
if [[ -e "$SEO_BENCHMARK_OUTPUT" ]]; then
  echo 'Ya existe una medición con esa etiqueta; usa otra para conservar la comparación.' >&2
  exit 1
fi
exec uv run --locked --no-sync --env-file .env python manage.py test tests.test_local_capacity --keepdb --noinput --verbosity 1
