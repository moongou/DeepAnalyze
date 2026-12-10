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
DEPLOY_RSYNC_BWLIMIT_KBPS="${DEPLOY_RSYNC_BWLIMIT_KBPS:-0}"
DEPLOY_REMOTE_INITIAL_WAIT="${DEPLOY_REMOTE_INITIAL_WAIT:-45}"
DEPLOY_REMOTE_POLL_INTERVAL="${DEPLOY_REMOTE_POLL_INTERVAL:-30}"
DEPLOY_REMOTE_POLL_ATTEMPTS="${DEPLOY_REMOTE_POLL_ATTEMPTS:-60}"
DEPLOY_REMOTE_POLL_BACKOFF_INTERVAL="${DEPLOY_REMOTE_POLL_BACKOFF_INTERVAL:-90}"
DEPLOY_REMOTE_MAX_SSH_POLL_FAILURES="${DEPLOY_REMOTE_MAX_SSH_POLL_FAILURES:-4}"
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

# shellcheck source=./ecs_ssh_common.sh
source "$SCRIPT_DIR/ecs_ssh_common.sh"
ecs_init_ssh_common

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

ecs_prime_ssh_connection

ecs_ssh "$SSH_TARGET" "mkdir -p '$REMOTE_RELEASE_DIR'"

RSYNC_EXCLUDES=(
    --exclude ".git/"
    --exclude ".venv/"
    --exclude ".idea/"
    --exclude ".vscode/"
    --exclude "API/"
    --exclude "__pycache__/"
    --exclude "*.pyc"
    --exclude "deepanalyze/"
    --exclude "docker/"
    --exclude "docs/"
    --exclude "example/"
    --exclude "logs/"
    --exclude "packages_py/"
    --exclude "playground/"
    --exclude "workspace/"
    --exclude "demo/cli/"
    --exclude "demo/chat/logs/"
    --exclude "demo/chat/configs/"
    --exclude "demo/chat/deepanalyze.db"
    --exclude "demo/chat/projects/"
    --exclude "demo/chat/tmp_validation_markdown2pdf/"
    --exclude "demo/chat/workspace/"
    --exclude "demo/chat/yutu_backups/"
    --exclude "demo/chat/yutu_zhanyilu.html"
    --exclude "demo/chat_v2/"
    --exclude "demo/chat_v2_backup/"
    --exclude "demo/deepanalyze_general/"
    --exclude "demo/jupyter/"
    --exclude "demo/mock_vllm/"
    --exclude "node_modules/"
    --exclude ".next/"
    --exclude "DeepAnalyze-8B/"
    --exclude "DeepAnalyze-8B-MLX-4bit/"
    --exclude "DeepAnalyze-8B-MLX-FP16/"
    --exclude "*.safetensors"
    --exclude "*.gguf"
    --exclude "assets/fonts/*.ttf"
    # DeepAnalyze MCP 服务与本机工具环境单独打包，不属于 ECS 上的网页版；
    # exports/mcp/ 里还有本机联调用的配置副本（带真实密钥），不能随部署上传。
    --exclude ".venv-mcp/"
    --exclude "exports/mcp/"
    --exclude "mcp_service/"
    --exclude "packaging/"
    --exclude ".zcode/"
)

RSYNC_ARGS=(-az --delete)
if [ "$DEPLOY_RSYNC_BWLIMIT_KBPS" -gt 0 ] 2>/dev/null; then
    RSYNC_ARGS+=(--bwlimit="$DEPLOY_RSYNC_BWLIMIT_KBPS")
    echo "==> Rsync bandwidth limit: ${DEPLOY_RSYNC_BWLIMIT_KBPS} KB/s"
fi

echo "==> Syncing repository files to ECS..."
ecs_rsync "${RSYNC_ARGS[@]}" "${RSYNC_EXCLUDES[@]}" "$PROJECT_ROOT/" "$SSH_TARGET:$REMOTE_RELEASE_DIR/"

echo "==> Starting remote release job..."
REMOTE_JOB_PID="$({ ecs_ssh "$SSH_TARGET" \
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

if [ "$DEPLOY_REMOTE_INITIAL_WAIT" -gt 0 ] 2>/dev/null; then
    echo "==> Initial quiet period: waiting ${DEPLOY_REMOTE_INITIAL_WAIT}s before the first SSH status poll"
    sleep "$DEPLOY_REMOTE_INITIAL_WAIT"
fi

read_remote_release_state() {
    ecs_ssh_quiet "$SSH_TARGET" "test -f '$REMOTE_RELEASE_STATUS_FILE' && cat '$REMOTE_RELEASE_STATUS_FILE' || true" 2>/dev/null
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

        if [ "$REMOTE_POLL_SSH_FAILURES" -ge "$DEPLOY_REMOTE_MAX_SSH_POLL_FAILURES" ]; then
            echo "Error: stopping active SSH polling after $REMOTE_POLL_SSH_FAILURES consecutive failures to protect the ECS host."
            echo "Check the release status later with one targeted command after connectivity stabilizes:"
            echo "  ssh $SSH_TARGET 'cat $REMOTE_RELEASE_STATUS_FILE; tail -n 120 $REMOTE_RELEASE_LOG_FILE'"
            exit 1
        fi

        echo "==> Backing off status polling for ${DEPLOY_REMOTE_POLL_BACKOFF_INTERVAL}s to avoid hammering sshd"
        sleep "$DEPLOY_REMOTE_POLL_BACKOFF_INTERVAL"
        continue
    fi
    if [ "$REMOTE_RELEASE_STATE" = "success" ]; then
        echo "==> Remote release completed successfully"
        break
    fi
    if printf '%s' "$REMOTE_RELEASE_STATE" | grep -q '^failed:'; then
        echo "Error: remote release failed with state $REMOTE_RELEASE_STATE"
        ecs_ssh "$SSH_TARGET" "tail -n 120 '$REMOTE_RELEASE_LOG_FILE'" || true
        exit 1
    fi
    if [ "$REMOTE_RELEASE_STATE" = "running" ]; then
        echo "==> Remote release still running (attempt $attempt/$DEPLOY_REMOTE_POLL_ATTEMPTS)"
    else
        echo "==> Remote release pending (attempt $attempt/$DEPLOY_REMOTE_POLL_ATTEMPTS)"
    fi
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
REMOTE_DEPLOY_ENV_SNAPSHOT="$(ecs_ssh_quiet "$SSH_TARGET" "awk -F= '/^(DEEPANALYZE_API_PORT|DEEPANALYZE_HTTP_SERVER_PORT|DEEPANALYZE_FRONTEND_PORT)=/ { print }' '$REMOTE_BASE_DIR/shared/deploy.env' 2>/dev/null" 2>/dev/null || true)"
EFFECTIVE_API_PORT_REMOTE="$(printf '%s\n' "$REMOTE_DEPLOY_ENV_SNAPSHOT" | sed -n 's/^DEEPANALYZE_API_PORT=//p' | head -n 1)"
EFFECTIVE_FILE_PORT_REMOTE="$(printf '%s\n' "$REMOTE_DEPLOY_ENV_SNAPSHOT" | sed -n 's/^DEEPANALYZE_HTTP_SERVER_PORT=//p' | head -n 1)"
EFFECTIVE_FRONTEND_PORT_REMOTE="$(printf '%s\n' "$REMOTE_DEPLOY_ENV_SNAPSHOT" | sed -n 's/^DEEPANALYZE_FRONTEND_PORT=//p' | head -n 1)"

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
echo "Workspace file route (ECS):   http://$ECS_HOST:$EFFECTIVE_API_PORT_REMOTE/workspace-files/"
echo "Effective frontend endpoint:   http://$ECS_HOST:$EFFECTIVE_FRONTEND_PORT_REMOTE"
if [ "$EFFECTIVE_API_PORT_REMOTE" != "$REMOTE_API_PORT" ]; then
    echo "Note: requested API port $REMOTE_API_PORT was occupied on ECS and remapped to $EFFECTIVE_API_PORT_REMOTE."
fi
if [ "$EFFECTIVE_FILE_PORT_REMOTE" != "$REMOTE_FILE_PORT" ]; then
    echo "Note: requested legacy file port $REMOTE_FILE_PORT was occupied on ECS and remapped to $EFFECTIVE_FILE_PORT_REMOTE. Public ingress now serves /workspace-files via the API service."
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
