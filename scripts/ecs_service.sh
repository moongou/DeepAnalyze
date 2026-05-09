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
ECS_SSH_CONNECT_TIMEOUT="${ECS_SSH_CONNECT_TIMEOUT:-15}"
REMOTE_SERVICE_NAME="${REMOTE_SERVICE_NAME:-deepanalyze-api}"
REMOTE_FRONTEND_SERVICE_NAME="${REMOTE_FRONTEND_SERVICE_NAME:-deepanalyze-web}"
REMOTE_BASE_DIR="${REMOTE_BASE_DIR:-/opt/deepanalyze}"
REMOTE_API_PORT="${REMOTE_API_PORT:-8420}"
REMOTE_FRONTEND_PORT="${REMOTE_FRONTEND_PORT:-18400}"

SSH_IDENTITY_ARG=""
if [ -n "${ECS_SSH_KEY_PATH:-}" ]; then
    SSH_IDENTITY_ARG="-i $ECS_SSH_KEY_PATH"
fi
SSH_CONTROL_PATH="${ECS_SSH_CONTROL_PATH:-/tmp/da-ssh-%C}"

ACTION="${1:-status}"
TARGET="${2:-all}"
SSH_OPTS="-p $ECS_SSH_PORT -o ConnectTimeout=$ECS_SSH_CONNECT_TIMEOUT -o ServerAliveInterval=15 -o ServerAliveCountMax=3 -o StrictHostKeyChecking=accept-new -o ControlMaster=auto -o ControlPersist=600 -o ControlPath=$SSH_CONTROL_PATH $SSH_IDENTITY_ARG"

resolve_effective_port() {
    local key="$1"
    ssh $SSH_OPTS "$ECS_USER@$ECS_HOST" \
        "grep '^${key}=' '$REMOTE_BASE_DIR/shared/deploy.env' | head -n 1 | cut -d= -f2-" 2>/dev/null || true
}

resolve_service_names() {
    case "$TARGET" in
        api|backend)
            echo "$REMOTE_SERVICE_NAME"
            ;;
        web|frontend)
            echo "$REMOTE_FRONTEND_SERVICE_NAME"
            ;;
        all)
            echo "$REMOTE_SERVICE_NAME $REMOTE_FRONTEND_SERVICE_NAME"
            ;;
        *)
            echo "Error: unsupported target '$TARGET'. Use api, web, or all." >&2
            exit 1
            ;;
    esac
}

SERVICE_NAMES="$(resolve_service_names)"

case "$ACTION" in
    status)
        ssh $SSH_OPTS "$ECS_USER@$ECS_HOST" "systemctl --no-pager status $SERVICE_NAMES"
        ;;
    start)
        ssh $SSH_OPTS "$ECS_USER@$ECS_HOST" "systemctl start $SERVICE_NAMES && systemctl --no-pager status $SERVICE_NAMES | sed -n '1,32p'"
        ;;
    restart)
        ssh $SSH_OPTS "$ECS_USER@$ECS_HOST" "systemctl restart $SERVICE_NAMES && systemctl --no-pager status $SERVICE_NAMES | sed -n '1,32p'"
        ;;
    stop)
        ssh $SSH_OPTS "$ECS_USER@$ECS_HOST" "systemctl stop $SERVICE_NAMES && systemctl --no-pager status $SERVICE_NAMES | sed -n '1,32p'"
        ;;
    logs)
        ssh $SSH_OPTS "$ECS_USER@$ECS_HOST" "journalctl $(printf -- '-u %s ' $SERVICE_NAMES) -n 120 --no-pager"
        ;;
    health)
        EFFECTIVE_API_PORT="$(resolve_effective_port DEEPANALYZE_API_PORT)"
        EFFECTIVE_FRONTEND_PORT="$(resolve_effective_port DEEPANALYZE_FRONTEND_PORT)"
        if [ -z "$EFFECTIVE_API_PORT" ]; then
            EFFECTIVE_API_PORT="$REMOTE_API_PORT"
        fi
        if [ -z "$EFFECTIVE_FRONTEND_PORT" ]; then
            EFFECTIVE_FRONTEND_PORT="$REMOTE_FRONTEND_PORT"
        fi
        case "$TARGET" in
            api|backend)
                ssh $SSH_OPTS "$ECS_USER@$ECS_HOST" "curl -fsS http://127.0.0.1:$EFFECTIVE_API_PORT/health"
                ;;
            web|frontend)
                ssh $SSH_OPTS "$ECS_USER@$ECS_HOST" "curl -fsSI http://127.0.0.1:$EFFECTIVE_FRONTEND_PORT/ | sed -n '1,6p'"
                ;;
            all)
                ssh $SSH_OPTS "$ECS_USER@$ECS_HOST" "curl -fsS http://127.0.0.1:$EFFECTIVE_API_PORT/health && printf '\n---\n' && curl -fsSI http://127.0.0.1:$EFFECTIVE_FRONTEND_PORT/ | sed -n '1,6p'"
                ;;
        esac
        ;;
    *)
        echo "Usage: $0 {status|start|restart|stop|logs|health} [api|web|all]"
        exit 1
        ;;
esac
