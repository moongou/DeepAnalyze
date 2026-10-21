#!/usr/bin/env bash
set -euo pipefail
# Lifecycle belongs to the central manager, including manual stop and ownership.
PROJECT_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
# The central recipe is CPU-only and never starts a local model.
backend="${DEEPANALYZE_COMPUTE_BACKEND:-cpu}"
if [[ $# -gt 0 ]]; then
  case "$1" in
    --help|-h)
      [[ $# -eq 1 ]] || { echo "--help does not accept extra arguments" >&2; exit 64; }
      echo "Usage: $0 [--backend cpu|remote|only_cpu|cpu_only|2]"
      echo "Central lifecycle uses CPU-only mode; local MLX startup is unsupported."
      exit 0 ;;
    --backend)
      [[ $# -eq 2 ]] || { echo "Use --backend cpu" >&2; exit 64; }
      backend="$2" ;;
    --backend=*)
      [[ $# -eq 1 ]] || { echo "Unexpected extra arguments" >&2; exit 64; }
      backend="${1#--backend=}" ;;
    *) echo "Unknown argument: $1; use --help" >&2; exit 64 ;;
  esac
fi
backend="$(printf '%s' "$backend" | tr '[:upper:]' '[:lower:]')"
case "$backend" in
  cpu|remote|only_cpu|cpu_only|2) ;;
  *) echo "Unsupported backend: $backend. Central lifecycle supports CPU-only mode; use --backend cpu." >&2; exit 64 ;;
esac
MANAGER_DIR="${DEV_DASHBOARD_HOME:-${HOME}/VS-CODE-PROJECT/dev-dashboard}"
PYTHON_BIN="${MANAGER_DIR}/venv/bin/python3"
SERVICE="${MANAGER_DIR}/local_service.py"
SPEC="${PROJECT_ROOT}/scripts/dev-dashboard-service.json"
if [[ ! -x "$PYTHON_BIN" || ! -f "$SERVICE" || ! -f "$SPEC" ]]; then
  echo "Central lifecycle manager or project spec is unavailable." >&2
  exit 78
fi
exec "$PYTHON_BIN" "$SERVICE" start --spec "$SPEC"
