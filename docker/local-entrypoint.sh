#!/bin/bash

set -euo pipefail

APP_ROOT="/app"
CHAT_DIR="$APP_ROOT/demo/chat"
FRONTEND_DIR="$CHAT_DIR/frontend"
LOG_DIR="$CHAT_DIR/logs"
BACKEND_PORT="${DEEPANALYZE_API_PORT:-8200}"
FILE_PORT="${DEEPANALYZE_HTTP_SERVER_PORT:-8100}"
FRONTEND_PORT="${FRONTEND_PORT:-4000}"

mkdir -p "$LOG_DIR" "$CHAT_DIR/workspace" "$CHAT_DIR/projects" "$CHAT_DIR/state"
export DEEPANALYZE_OFFLINE="${DEEPANALYZE_OFFLINE:-1}"
if [[ "$DEEPANALYZE_OFFLINE" == "1" ]]; then
  export PIP_NO_INDEX=1 HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1
fi

cleanup() {
  local exit_code=$?
  if [[ -n "${FRONTEND_PID:-}" ]] && kill -0 "$FRONTEND_PID" 2>/dev/null; then
    kill "$FRONTEND_PID" 2>/dev/null || true
  fi
  if [[ -n "${BACKEND_PID:-}" ]] && kill -0 "$BACKEND_PID" 2>/dev/null; then
    kill "$BACKEND_PID" 2>/dev/null || true
  fi
  wait || true
  exit "$exit_code"
}

trap cleanup EXIT INT TERM

echo "Starting DeepAnalyze local CPU container"
echo "  Backend API:  http://0.0.0.0:${BACKEND_PORT}"
echo "  Frontend:     http://0.0.0.0:${FRONTEND_PORT}"
echo "  File Service: http://0.0.0.0:${FILE_PORT}"

cd "$CHAT_DIR"
python backend.py > "$LOG_DIR/backend.log" 2>&1 &
BACKEND_PID=$!

for _ in $(seq 1 60); do
  if curl -fsS "http://127.0.0.1:${BACKEND_PORT}/health" >/dev/null 2>&1; then
    break
  fi
  sleep 1
done

if ! curl -fsS "http://127.0.0.1:${BACKEND_PORT}/health" >/dev/null 2>&1; then
  echo "Backend failed to become healthy"
  tail -n 200 "$LOG_DIR/backend.log" || true
  exit 1
fi

cd "$FRONTEND_DIR"
./node_modules/.bin/next start -H 0.0.0.0 -p "$FRONTEND_PORT" > "$LOG_DIR/frontend.log" 2>&1 &
FRONTEND_PID=$!

for _ in $(seq 1 60); do
  if curl -fsS "http://127.0.0.1:${FRONTEND_PORT}" >/dev/null 2>&1; then
    break
  fi
  sleep 1
done

if ! curl -fsS "http://127.0.0.1:${FRONTEND_PORT}" >/dev/null 2>&1; then
  echo "Frontend failed to become reachable"
  tail -n 200 "$LOG_DIR/frontend.log" || true
  exit 1
fi

echo "DeepAnalyze container is ready."

while true; do
  if ! kill -0 "$BACKEND_PID" 2>/dev/null; then
    wait "$BACKEND_PID"
    exit $?
  fi
  if ! kill -0 "$FRONTEND_PID" 2>/dev/null; then
    wait "$FRONTEND_PID"
    exit $?
  fi
  sleep 2
done