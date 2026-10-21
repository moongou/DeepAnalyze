#!/usr/bin/env bash
set -euo pipefail
# Lifecycle belongs to the central manager, including manual stop and ownership.
PROJECT_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
[[ $# -eq 0 ]] || { echo "This lifecycle entry accepts no arguments" >&2; exit 64; }
MANAGER_DIR="${DEV_DASHBOARD_HOME:-${HOME}/VS-CODE-PROJECT/dev-dashboard}"
PYTHON_BIN="${MANAGER_DIR}/venv/bin/python3"
SERVICE="${MANAGER_DIR}/local_service.py"
SPEC="${PROJECT_ROOT}/scripts/dev-dashboard-service.json"
if [[ ! -x "$PYTHON_BIN" || ! -f "$SERVICE" || ! -f "$SPEC" ]]; then
  echo "Central lifecycle manager or project spec is unavailable." >&2
  exit 78
fi
exec "$PYTHON_BIN" "$SERVICE" stop --spec "$SPEC"
