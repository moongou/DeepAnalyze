#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_ROOT="$(cd "$SCRIPT_DIR/.." && pwd)"

ENV_FILE="${DEPLOY_ENV_FILE:-$SCRIPT_DIR/deploy.ecs.env}"
if [ -f "$ENV_FILE" ]; then
    # shellcheck disable=SC1090
    source "$ENV_FILE"
fi

ECS_HOST="${ECS_HOST:-39.97.253.10}"
ECS_USER="${ECS_USER:-root}"
ECS_SSH_PORT="${ECS_SSH_PORT:-22}"
ECS_SSH_CONNECT_TIMEOUT="${ECS_SSH_CONNECT_TIMEOUT:-15}"
DEPLOY_REMOTE_POLL_INTERVAL="${DEPLOY_REMOTE_POLL_INTERVAL:-10}"
DEPLOY_REMOTE_POLL_ATTEMPTS="${DEPLOY_REMOTE_POLL_ATTEMPTS:-180}"
REMOTE_BASE_DIR="${REMOTE_BASE_DIR:-/opt/deepanalyze}"
REMOTE_SERVICE_NAME="${REMOTE_SERVICE_NAME:-deepanalyze-api}"
REMOTE_FRONTEND_SERVICE_NAME="${REMOTE_FRONTEND_SERVICE_NAME:-deepanalyze-web}"
REMOTE_API_PORT="${REMOTE_API_PORT:-18420}"
REMOTE_FILE_PORT="${REMOTE_FILE_PORT:-18100}"
REMOTE_FRONTEND_PORT="${REMOTE_FRONTEND_PORT:-18400}"
REMOTE_PUBLIC_PORT="${REMOTE_PUBLIC_PORT:-8420}"
REMOTE_DOMAIN="${REMOTE_DOMAIN:-rainforgrain.top}"
REMOTE_PUBLIC_BASE_URL="${REMOTE_PUBLIC_BASE_URL:-https://${REMOTE_DOMAIN}:${REMOTE_PUBLIC_PORT}}"
REMOTE_PUBLIC_FILE_BASE_URL="${REMOTE_PUBLIC_FILE_BASE_URL:-${REMOTE_PUBLIC_BASE_URL}/workspace-files}"
REMOTE_MODEL_API_BASE="${REMOTE_MODEL_API_BASE:-}"
REMOTE_MODEL_API_KEY="${REMOTE_MODEL_API_KEY:-}"
REMOTE_DEFAULT_MODEL_NAME="${REMOTE_DEFAULT_MODEL_NAME:-gpt-5}"
REMOTE_DEFAULT_PROVIDER_TYPE="${REMOTE_DEFAULT_PROVIDER_TYPE:-openai_compatible}"
REMOTE_DEFAULT_PROVIDER_LABEL="${REMOTE_DEFAULT_PROVIDER_LABEL:-云端兼容模型}"
REMOTE_DEFAULT_PROVIDER_DESCRIPTION="${REMOTE_DEFAULT_PROVIDER_DESCRIPTION:-ECS 仅接入云端模型网关}"
REMOTE_DEFAULT_PROVIDER_SUPPORTS_OPENAI_COMPATIBLE="${REMOTE_DEFAULT_PROVIDER_SUPPORTS_OPENAI_COMPATIBLE:-true}"
REMOTE_ENFORCE_CLOUD_MODEL="${REMOTE_ENFORCE_CLOUD_MODEL:-1}"
REMOTE_PURGE_LOCAL_MODEL_ARTIFACTS="${REMOTE_PURGE_LOCAL_MODEL_ARTIFACTS:-1}"
REMOTE_CORS_ALLOW_ORIGINS="${REMOTE_CORS_ALLOW_ORIGINS:-https://rainforgrain.top,https://rainforgrain.top:8420}"
REMOTE_RUN_USER="${REMOTE_RUN_USER:-$ECS_USER}"
REMOTE_RUN_GROUP="${REMOTE_RUN_GROUP:-$ECS_USER}"

SSH_IDENTITY_ARG=""
if [ -n "${ECS_SSH_KEY_PATH:-}" ]; then
    SSH_IDENTITY_ARG="-i $ECS_SSH_KEY_PATH"
fi
SSH_CONTROL_PATH="${ECS_SSH_CONTROL_PATH:-/tmp/da-ssh-%C}"

SSH_OPTS="-p $ECS_SSH_PORT -o ConnectTimeout=$ECS_SSH_CONNECT_TIMEOUT -o ServerAliveInterval=15 -o ServerAliveCountMax=3 -o StrictHostKeyChecking=accept-new -o ControlMaster=auto -o ControlPersist=600 -o ControlPath=$SSH_CONTROL_PATH $SSH_IDENTITY_ARG"

require_cmd() {
    local cmd="$1"
    if ! command -v "$cmd" >/dev/null 2>&1; then
        echo "Error: required command '$cmd' not found." >&2
        exit 1
    fi
}

require_cmd git
require_cmd ssh
require_cmd rsync
require_cmd python3

is_loopback_http_url() {
    local url="$1"
    printf '%s' "$url" | grep -Eiq '^https?://(localhost|127\.0\.0\.1|0\.0\.0\.0|\[::1\])(?::[0-9]+)?(/|$)'
}

cd "$PROJECT_ROOT"

if [ -z "$REMOTE_MODEL_API_BASE" ]; then
    echo "Error: REMOTE_MODEL_API_BASE is required for ECS deployment." >&2
    echo "Set it to your cloud model gateway, for example https://ollama.com/v1." >&2
    exit 1
fi

if [ "$REMOTE_ENFORCE_CLOUD_MODEL" = "1" ] && is_loopback_http_url "$REMOTE_MODEL_API_BASE"; then
    echo "Error: REMOTE_MODEL_API_BASE points to a loopback address: $REMOTE_MODEL_API_BASE" >&2
    echo "This ECS deployment is configured to require a cloud model gateway and must not rely on local weights." >&2
    exit 1
fi

COMMIT_SHA="$(git rev-parse --short HEAD)"
TS="$(date +%Y%m%d%H%M%S)"
RELEASE_ID="${TS}-${COMMIT_SHA}"
REMOTE_RELEASE_DIR="$REMOTE_BASE_DIR/releases/$RELEASE_ID"
REMOTE_RELEASE_STATUS_FILE="$REMOTE_BASE_DIR/run/release-${RELEASE_ID}.status"
REMOTE_RELEASE_LOG_FILE="$REMOTE_BASE_DIR/logs/release-${RELEASE_ID}.log"

echo "==> Deploy target: $ECS_USER@$ECS_HOST:$REMOTE_RELEASE_DIR"
echo "==> Backend svc:   $REMOTE_SERVICE_NAME"
echo "==> Frontend svc:  $REMOTE_FRONTEND_SERVICE_NAME"
echo "==> API port:      $REMOTE_API_PORT"
echo "==> File port:     $REMOTE_FILE_PORT"
echo "==> Frontend port: $REMOTE_FRONTEND_PORT"
echo "==> Public app:    $REMOTE_PUBLIC_BASE_URL"
echo "==> Model gateway: $REMOTE_MODEL_API_BASE"

ssh $SSH_OPTS "$ECS_USER@$ECS_HOST" "mkdir -p '$REMOTE_RELEASE_DIR'"

RSYNC_EXCLUDES=(
    --exclude ".git/"
    --exclude ".venv/"
    --exclude ".idea/"
    --exclude ".vscode/"
    --exclude "__pycache__/"
    --exclude "*.pyc"
    --exclude "logs/"
    --exclude "workspace/"
    --exclude "demo/chat/logs/"
    --exclude "demo/chat/workspace/"
    --exclude "node_modules/"
    --exclude ".next/"
    --exclude "DeepAnalyze-8B/"
    --exclude "DeepAnalyze-8B-MLX-4bit/"
    --exclude "DeepAnalyze-8B-MLX-FP16/"
    --exclude "*.safetensors"
    --exclude "*.gguf"
    --exclude "assets/fonts/*.ttf"
)

echo "==> Syncing repository files to ECS..."
rsync -az --delete -e "ssh $SSH_OPTS" "${RSYNC_EXCLUDES[@]}" "$PROJECT_ROOT/" "$ECS_USER@$ECS_HOST:$REMOTE_RELEASE_DIR/"

echo "==> Starting remote release job..."
REMOTE_JOB_PID="$({ ssh $SSH_OPTS "$ECS_USER@$ECS_HOST" \
    REMOTE_BASE_DIR="$REMOTE_BASE_DIR" \
    REMOTE_RELEASE_DIR="$REMOTE_RELEASE_DIR" \
    REMOTE_SERVICE_NAME="$REMOTE_SERVICE_NAME" \
    REMOTE_FRONTEND_SERVICE_NAME="$REMOTE_FRONTEND_SERVICE_NAME" \
    REMOTE_API_PORT="$REMOTE_API_PORT" \
    REMOTE_FILE_PORT="$REMOTE_FILE_PORT" \
    REMOTE_FRONTEND_PORT="$REMOTE_FRONTEND_PORT" \
    REMOTE_PUBLIC_BASE_URL="$REMOTE_PUBLIC_BASE_URL" \
    REMOTE_PUBLIC_FILE_BASE_URL="$REMOTE_PUBLIC_FILE_BASE_URL" \
    REMOTE_MODEL_API_BASE="$REMOTE_MODEL_API_BASE" \
    REMOTE_MODEL_API_KEY="$REMOTE_MODEL_API_KEY" \
    REMOTE_DEFAULT_MODEL_NAME="$REMOTE_DEFAULT_MODEL_NAME" \
    REMOTE_DEFAULT_PROVIDER_TYPE="$REMOTE_DEFAULT_PROVIDER_TYPE" \
    REMOTE_DEFAULT_PROVIDER_LABEL="$REMOTE_DEFAULT_PROVIDER_LABEL" \
    REMOTE_DEFAULT_PROVIDER_DESCRIPTION="$REMOTE_DEFAULT_PROVIDER_DESCRIPTION" \
    REMOTE_DEFAULT_PROVIDER_SUPPORTS_OPENAI_COMPATIBLE="$REMOTE_DEFAULT_PROVIDER_SUPPORTS_OPENAI_COMPATIBLE" \
    REMOTE_PURGE_LOCAL_MODEL_ARTIFACTS="$REMOTE_PURGE_LOCAL_MODEL_ARTIFACTS" \
    REMOTE_CORS_ALLOW_ORIGINS="$REMOTE_CORS_ALLOW_ORIGINS" \
    REMOTE_RUN_USER="$REMOTE_RUN_USER" \
    REMOTE_RUN_GROUP="$REMOTE_RUN_GROUP" \
    RELEASE_STATUS_FILE="$REMOTE_RELEASE_STATUS_FILE" \
    RELEASE_LOG_FILE="$REMOTE_RELEASE_LOG_FILE" \
    'bash -s' <<'EOF'
set -euo pipefail

mkdir -p "$REMOTE_BASE_DIR/logs" "$REMOTE_BASE_DIR/run"
rm -f "$RELEASE_STATUS_FILE" "$RELEASE_LOG_FILE"
touch "$RELEASE_LOG_FILE"

nohup env \
    REMOTE_BASE_DIR="$REMOTE_BASE_DIR" \
    REMOTE_RELEASE_DIR="$REMOTE_RELEASE_DIR" \
    REMOTE_SERVICE_NAME="$REMOTE_SERVICE_NAME" \
    REMOTE_FRONTEND_SERVICE_NAME="$REMOTE_FRONTEND_SERVICE_NAME" \
    REMOTE_API_PORT="$REMOTE_API_PORT" \
    REMOTE_FILE_PORT="$REMOTE_FILE_PORT" \
    REMOTE_FRONTEND_PORT="$REMOTE_FRONTEND_PORT" \
    REMOTE_PUBLIC_BASE_URL="$REMOTE_PUBLIC_BASE_URL" \
    REMOTE_PUBLIC_FILE_BASE_URL="$REMOTE_PUBLIC_FILE_BASE_URL" \
    REMOTE_MODEL_API_BASE="$REMOTE_MODEL_API_BASE" \
    REMOTE_MODEL_API_KEY="$REMOTE_MODEL_API_KEY" \
    REMOTE_DEFAULT_MODEL_NAME="$REMOTE_DEFAULT_MODEL_NAME" \
    REMOTE_DEFAULT_PROVIDER_TYPE="$REMOTE_DEFAULT_PROVIDER_TYPE" \
    REMOTE_DEFAULT_PROVIDER_LABEL="$REMOTE_DEFAULT_PROVIDER_LABEL" \
    REMOTE_DEFAULT_PROVIDER_DESCRIPTION="$REMOTE_DEFAULT_PROVIDER_DESCRIPTION" \
    REMOTE_DEFAULT_PROVIDER_SUPPORTS_OPENAI_COMPATIBLE="$REMOTE_DEFAULT_PROVIDER_SUPPORTS_OPENAI_COMPATIBLE" \
    REMOTE_PURGE_LOCAL_MODEL_ARTIFACTS="$REMOTE_PURGE_LOCAL_MODEL_ARTIFACTS" \
    REMOTE_CORS_ALLOW_ORIGINS="$REMOTE_CORS_ALLOW_ORIGINS" \
    REMOTE_RUN_USER="$REMOTE_RUN_USER" \
    REMOTE_RUN_GROUP="$REMOTE_RUN_GROUP" \
    RELEASE_STATUS_FILE="$RELEASE_STATUS_FILE" \
    RELEASE_LOG_FILE="$RELEASE_LOG_FILE" \
    bash "$REMOTE_RELEASE_DIR/scripts/ecs_remote_release.sh" >>"$RELEASE_LOG_FILE" 2>&1 < /dev/null &

echo $!
EOF
} | tail -n 1)"

if [ -z "$REMOTE_JOB_PID" ]; then
    echo "Error: failed to start remote release job."
    exit 1
fi

echo "==> Remote release job PID: $REMOTE_JOB_PID"
echo "==> Remote release log: $REMOTE_RELEASE_LOG_FILE"
echo "==> Polling remote release status..."

read_remote_release_state() {
    ssh $SSH_OPTS "$ECS_USER@$ECS_HOST" "test -f '$REMOTE_RELEASE_STATUS_FILE' && cat '$REMOTE_RELEASE_STATUS_FILE' || true" 2>/dev/null
}

REMOTE_RELEASE_STATE=""
REMOTE_POLL_SSH_FAILURES=0
for attempt in $(seq 1 "$DEPLOY_REMOTE_POLL_ATTEMPTS"); do
    if REMOTE_RELEASE_STATE="$(read_remote_release_state)"; then
        REMOTE_POLL_SSH_FAILURES=0
    else
        REMOTE_RELEASE_STATE=""
        REMOTE_POLL_SSH_FAILURES=$((REMOTE_POLL_SSH_FAILURES + 1))
        echo "==> Remote release status poll lost SSH connectivity ($REMOTE_POLL_SSH_FAILURES consecutive)"
    fi
    if [ "$REMOTE_RELEASE_STATE" = "success" ]; then
        echo "==> Remote release completed successfully"
        break
    fi
    if printf '%s' "$REMOTE_RELEASE_STATE" | grep -q '^failed:'; then
        echo "Error: remote release failed with state $REMOTE_RELEASE_STATE"
        ssh $SSH_OPTS "$ECS_USER@$ECS_HOST" "tail -n 120 '$REMOTE_RELEASE_LOG_FILE'" || true
        exit 1
    fi
    echo "==> Remote release pending (attempt $attempt/$DEPLOY_REMOTE_POLL_ATTEMPTS)"
    sleep "$DEPLOY_REMOTE_POLL_INTERVAL"
done

if [ "$REMOTE_RELEASE_STATE" != "success" ]; then
    echo "Error: remote release did not finish successfully within the polling window."
    if [ "$REMOTE_POLL_SSH_FAILURES" -gt 0 ]; then
        echo "Warning: one or more remote status polls lost SSH connectivity, so the release may still be running or may have completed without confirmation."
    fi
    echo "Check remote log after connectivity recovers: $REMOTE_RELEASE_LOG_FILE"
    exit 1
fi

echo "==> Deployment finished"
EFFECTIVE_API_PORT_REMOTE="$(ssh $SSH_OPTS "$ECS_USER@$ECS_HOST" "grep '^DEEPANALYZE_API_PORT=' '$REMOTE_BASE_DIR/shared/deploy.env' | head -n 1 | cut -d= -f2-" 2>/dev/null || true)"
EFFECTIVE_FILE_PORT_REMOTE="$(ssh $SSH_OPTS "$ECS_USER@$ECS_HOST" "grep '^DEEPANALYZE_HTTP_SERVER_PORT=' '$REMOTE_BASE_DIR/shared/deploy.env' | head -n 1 | cut -d= -f2-" 2>/dev/null || true)"
EFFECTIVE_FRONTEND_PORT_REMOTE="$(ssh $SSH_OPTS "$ECS_USER@$ECS_HOST" "grep '^DEEPANALYZE_FRONTEND_PORT=' '$REMOTE_BASE_DIR/shared/deploy.env' | head -n 1 | cut -d= -f2-" 2>/dev/null || true)"

if [ -z "$EFFECTIVE_API_PORT_REMOTE" ]; then
    EFFECTIVE_API_PORT_REMOTE="$REMOTE_API_PORT"
fi

if [ -z "$EFFECTIVE_FILE_PORT_REMOTE" ]; then
    EFFECTIVE_FILE_PORT_REMOTE="$REMOTE_FILE_PORT"
fi

if [ -z "$EFFECTIVE_FRONTEND_PORT_REMOTE" ]; then
    EFFECTIVE_FRONTEND_PORT_REMOTE="$REMOTE_FRONTEND_PORT"
fi

echo "Effective API endpoint (ECS):  http://$ECS_HOST:$EFFECTIVE_API_PORT_REMOTE/health"
echo "Effective file endpoint (ECS): http://$ECS_HOST:$EFFECTIVE_FILE_PORT_REMOTE"
echo "Effective frontend endpoint:   http://$ECS_HOST:$EFFECTIVE_FRONTEND_PORT_REMOTE"
if [ "$EFFECTIVE_API_PORT_REMOTE" != "$REMOTE_API_PORT" ]; then
    echo "Note: requested API port $REMOTE_API_PORT was occupied on ECS and remapped to $EFFECTIVE_API_PORT_REMOTE."
fi
if [ "$EFFECTIVE_FILE_PORT_REMOTE" != "$REMOTE_FILE_PORT" ]; then
    echo "Note: requested file port $REMOTE_FILE_PORT was occupied on ECS and remapped to $EFFECTIVE_FILE_PORT_REMOTE."
fi
if [ "$EFFECTIVE_FRONTEND_PORT_REMOTE" != "$REMOTE_FRONTEND_PORT" ]; then
    echo "Note: requested frontend port $REMOTE_FRONTEND_PORT was occupied on ECS and remapped to $EFFECTIVE_FRONTEND_PORT_REMOTE."
fi
echo "Public app URL:               $REMOTE_PUBLIC_BASE_URL"
echo "Public file URL base:         $REMOTE_PUBLIC_FILE_BASE_URL"
echo ""
echo "Service management checklist (run locally):"
echo "  bash scripts/ecs_service.sh status"
echo "  bash scripts/ecs_service.sh start"
echo "  bash scripts/ecs_service.sh restart"
echo "  bash scripts/ecs_service.sh stop"
echo "  bash scripts/ecs_service.sh logs"
echo "  bash scripts/ecs_service.sh health"
