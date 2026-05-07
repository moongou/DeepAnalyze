#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ENV_FILE="${DEPLOY_ENV_FILE:-$SCRIPT_DIR/deploy.ecs.env}"

if [ -f "$ENV_FILE" ]; then
    # shellcheck disable=SC1090
    source "$ENV_FILE"
fi

ECS_HOST="${ECS_HOST:-39.97.253.10}"
ECS_USER="${ECS_USER:-root}"
ECS_SSH_PORT="${ECS_SSH_PORT:-22}"
REMOTE_SERVICE_NAME="${REMOTE_SERVICE_NAME:-deepanalyze-api}"
REMOTE_BASE_DIR="${REMOTE_BASE_DIR:-/opt/deepanalyze}"
REMOTE_API_PORT="${REMOTE_API_PORT:-8420}"

SSH_IDENTITY_ARG=""
if [ -n "${ECS_SSH_KEY_PATH:-}" ]; then
    SSH_IDENTITY_ARG="-i $ECS_SSH_KEY_PATH"
fi

ACTION="${1:-status}"
SSH_OPTS="-p $ECS_SSH_PORT -o StrictHostKeyChecking=accept-new $SSH_IDENTITY_ARG"

resolve_effective_api_port() {
    ssh $SSH_OPTS "$ECS_USER@$ECS_HOST" \
        "grep '^DEEPANALYZE_API_PORT=' '$REMOTE_BASE_DIR/shared/deploy.env' | head -n 1 | cut -d= -f2-" 2>/dev/null || true
}

case "$ACTION" in
    status)
        ssh $SSH_OPTS "$ECS_USER@$ECS_HOST" "systemctl --no-pager status $REMOTE_SERVICE_NAME"
        ;;
    start)
        ssh $SSH_OPTS "$ECS_USER@$ECS_HOST" "systemctl start $REMOTE_SERVICE_NAME && systemctl --no-pager status $REMOTE_SERVICE_NAME | sed -n '1,16p'"
        ;;
    restart)
        ssh $SSH_OPTS "$ECS_USER@$ECS_HOST" "systemctl restart $REMOTE_SERVICE_NAME && systemctl --no-pager status $REMOTE_SERVICE_NAME | sed -n '1,16p'"
        ;;
    stop)
        ssh $SSH_OPTS "$ECS_USER@$ECS_HOST" "systemctl stop $REMOTE_SERVICE_NAME && systemctl --no-pager status $REMOTE_SERVICE_NAME | sed -n '1,16p'"
        ;;
    logs)
        ssh $SSH_OPTS "$ECS_USER@$ECS_HOST" "journalctl -u $REMOTE_SERVICE_NAME -n 120 --no-pager"
        ;;
    health)
        EFFECTIVE_API_PORT="$(resolve_effective_api_port)"
        if [ -z "$EFFECTIVE_API_PORT" ]; then
            EFFECTIVE_API_PORT="$REMOTE_API_PORT"
        fi
        ssh $SSH_OPTS "$ECS_USER@$ECS_HOST" "curl -fsS http://127.0.0.1:$EFFECTIVE_API_PORT/health"
        ;;
    *)
        echo "Usage: $0 {status|start|restart|stop|logs|health}"
        exit 1
        ;;
esac
