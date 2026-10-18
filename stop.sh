#!/bin/bash
set -euo pipefail

# BEGIN DEV_DASHBOARD_SERVICE_GUARD
PROJECT_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

dashboard_service_guard() {
  if [[ "${DEV_DASHBOARD_SERVICE_CHILD:-}" == "1" ]]; then
    return 0
  fi
  local dashboard_home="${DEV_DASHBOARD_HOME:-$HOME/VS-CODE-PROJECT/dev-dashboard}"
  local dashboard_python="${dashboard_home}/venv/bin/python3"
  local local_service="${dashboard_home}/local_service.py"
  local spec_file="${PROJECT_ROOT}/scripts/dev-dashboard-service.json"
  if [[ ! -x "${dashboard_python}" ]]; then
    echo "[dev-dashboard] Dashboard Python not found or not executable: ${dashboard_python}" >&2
    exit 127
  fi
  if [[ ! -f "${local_service}" ]]; then
    echo "[dev-dashboard] Dashboard local_service.py not found: ${local_service}" >&2
    exit 127
  fi
  if [[ ! -f "${spec_file}" ]]; then
    echo "[dev-dashboard] Service spec not found: ${spec_file}" >&2
    exit 78
  fi
  exec "${dashboard_python}" "${local_service}" stop --spec "${spec_file}"
}

dashboard_service_guard
# END DEV_DASHBOARD_SERVICE_GUARD

SCRIPT_DIR="${PROJECT_ROOT}"
cd "$SCRIPT_DIR/demo/chat" || exit 1
exec bash stop.sh
