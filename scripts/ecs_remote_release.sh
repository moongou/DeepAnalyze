#!/usr/bin/env bash
set -euo pipefail

STATUS_FILE="${RELEASE_STATUS_FILE:-}"
LOG_FILE="${RELEASE_LOG_FILE:-}"
RELEASE_STATE="running"

mark_status() {
    local value="$1"
    if [ -n "$STATUS_FILE" ]; then
        printf '%s\n' "$value" > "$STATUS_FILE"
    fi
}

on_exit() {
    local exit_code="$?"
    if [ "$exit_code" -eq 0 ]; then
        RELEASE_STATE="success"
    elif [ "$RELEASE_STATE" = "running" ]; then
        RELEASE_STATE="failed:${exit_code}"
    fi
    mark_status "$RELEASE_STATE"
}

trap on_exit EXIT

mark_status "$RELEASE_STATE"

mkdir -p "$REMOTE_BASE_DIR/releases" "$REMOTE_BASE_DIR/shared" "$REMOTE_BASE_DIR/logs" "$REMOTE_BASE_DIR/run"
mkdir -p \
    "$REMOTE_BASE_DIR/shared/workspace" \
    "$REMOTE_BASE_DIR/shared/demo-chat-workspace" \
    "$REMOTE_BASE_DIR/shared/demo-chat-projects" \
    "$REMOTE_BASE_DIR/shared/demo-chat-configs" \
    "$REMOTE_BASE_DIR/shared/demo-chat-logs"
ln -sfn "$REMOTE_RELEASE_DIR" "$REMOTE_BASE_DIR/current"

port_is_busy() {
    local port="$1"
    if ss -ltn | awk '{print $4}' | grep -E "(^|[.:])${port}$" >/dev/null 2>&1; then
        return 0
    fi
    return 1
}

CURRENT_API_PORT=""
CURRENT_FILE_PORT=""
CURRENT_FRONTEND_PORT=""
if [ -f "$REMOTE_BASE_DIR/shared/deploy.env" ]; then
    CURRENT_API_PORT="$(grep '^DEEPANALYZE_API_PORT=' "$REMOTE_BASE_DIR/shared/deploy.env" | head -n 1 | cut -d= -f2- || true)"
    CURRENT_FILE_PORT="$(grep '^DEEPANALYZE_HTTP_SERVER_PORT=' "$REMOTE_BASE_DIR/shared/deploy.env" | head -n 1 | cut -d= -f2- || true)"
    CURRENT_FRONTEND_PORT="$(grep '^DEEPANALYZE_FRONTEND_PORT=' "$REMOTE_BASE_DIR/shared/deploy.env" | head -n 1 | cut -d= -f2- || true)"
fi

is_reserved_port() {
    local candidate="$1"
    shift || true
    local reserved
    for reserved in "$@"; do
        if [ -n "$reserved" ] && [ "$candidate" = "$reserved" ]; then
            return 0
        fi
    done
    return 1
}

resolve_effective_port() {
    local requested="$1"
    local current="$2"
    shift 2
    local reserved=("$@")

    if [ -n "$current" ] && ! is_reserved_port "$current" "${reserved[@]}"; then
        echo "$current"
        return 0
    fi

    if ! port_is_busy "$requested" && ! is_reserved_port "$requested" "${reserved[@]}"; then
        echo "$requested"
        return 0
    fi

    local candidate="$requested"
    while port_is_busy "$candidate" || is_reserved_port "$candidate" "${reserved[@]}"; do
        candidate=$((candidate + 1))
        if [ "$candidate" -gt 65535 ]; then
            echo ""
            return 1
        fi
    done

    echo "$candidate"
    return 0
}

EFFECTIVE_API_PORT="$(resolve_effective_port "$REMOTE_API_PORT" "$CURRENT_API_PORT")"
if [ -z "$EFFECTIVE_API_PORT" ]; then
    echo "Error: no available port for API service (requested $REMOTE_API_PORT)."
    exit 1
fi

EFFECTIVE_FILE_PORT="$(resolve_effective_port "$REMOTE_FILE_PORT" "$CURRENT_FILE_PORT" "$EFFECTIVE_API_PORT")"
if [ -z "$EFFECTIVE_FILE_PORT" ]; then
    echo "Error: no available port for file server (requested $REMOTE_FILE_PORT)."
    exit 1
fi

EFFECTIVE_FRONTEND_PORT="$(resolve_effective_port "$REMOTE_FRONTEND_PORT" "$CURRENT_FRONTEND_PORT" "$EFFECTIVE_API_PORT" "$EFFECTIVE_FILE_PORT")"
if [ -z "$EFFECTIVE_FRONTEND_PORT" ]; then
    echo "Error: no available port for frontend service (requested $REMOTE_FRONTEND_PORT)."
    exit 1
fi

if [ "$EFFECTIVE_API_PORT" != "$REMOTE_API_PORT" ]; then
    echo "Requested API port $REMOTE_API_PORT unavailable, using $EFFECTIVE_API_PORT"
fi
if [ "$EFFECTIVE_FILE_PORT" != "$REMOTE_FILE_PORT" ]; then
    echo "Requested file port $REMOTE_FILE_PORT unavailable, using $EFFECTIVE_FILE_PORT"
fi
if [ "$EFFECTIVE_FRONTEND_PORT" != "$REMOTE_FRONTEND_PORT" ]; then
    echo "Requested frontend port $REMOTE_FRONTEND_PORT unavailable, using $EFFECTIVE_FRONTEND_PORT"
fi

if [ ! -x "$REMOTE_BASE_DIR/shared/venv/bin/python" ]; then
    python3 -m venv "$REMOTE_BASE_DIR/shared/venv"
fi

"$REMOTE_BASE_DIR/shared/venv/bin/python" -m pip install --upgrade pip setuptools wheel

PYTHON_BIN="$REMOTE_BASE_DIR/shared/venv/bin/python" \
    bash "$REMOTE_BASE_DIR/current/scripts/install_report_export_deps.sh"

REQ_IN="$REMOTE_BASE_DIR/current/requirements_python.txt"
REQ_OUT="$REMOTE_BASE_DIR/shared/requirements.deploy.txt"

"$REMOTE_BASE_DIR/shared/venv/bin/python" - "$REQ_IN" "$REQ_OUT" <<'PY'
import pathlib
import platform
import re
import sys

src = pathlib.Path(sys.argv[1])
dst = pathlib.Path(sys.argv[2])

lines = src.read_text(encoding="utf-8").splitlines()
block = re.compile(r"^(mlx|mlx-lm|mlx-metal|rpy2|rpy2-rinterface|rpy2-robjects)==", re.IGNORECASE)

is_linux = platform.system().lower() == "linux"
out = []
for line in lines:
    stripped = line.strip()
    if not stripped:
        out.append(line)
        continue
    if stripped.startswith("#"):
        out.append(line)
        continue
    if is_linux and block.match(stripped):
        continue
    out.append(line)

dst.write_text("\n".join(out) + "\n", encoding="utf-8")
PY

"$REMOTE_BASE_DIR/shared/venv/bin/pip" install -r "$REQ_OUT"
"$REMOTE_BASE_DIR/shared/venv/bin/pip" install PyJWT bcrypt

if ! command -v node >/dev/null 2>&1 || ! command -v npm >/dev/null 2>&1; then
    echo "Error: node and npm are required on ECS to build and run demo/chat/frontend."
    exit 1
fi

NODE_BIN="$(command -v node)"

seed_shared_dir() {
    local src="$1"
    local dst="$2"
    mkdir -p "$dst"
    if [ -d "$src" ] && [ -z "$(ls -A "$dst" 2>/dev/null)" ]; then
        cp -a "$src/." "$dst/"
    fi
}

replace_with_symlink() {
    local target="$1"
    local link_path="$2"
    rm -rf "$link_path"
    ln -sfn "$target" "$link_path"
}

seed_frontend_node_modules() {
    local frontend_dir="$1"
    local package_lock="$frontend_dir/package-lock.json"
    local current_lock_hash=""
    local candidate_dir=""
    local candidate_frontend_dir=""
    local candidate_lock_hash=""
    local candidate_size_mb=""
    local best_candidate_frontend_dir=""
    local best_candidate_size_mb=0

    if [ ! -f "$package_lock" ]; then
        return 1
    fi

    current_lock_hash="$(sha256sum "$package_lock" | awk '{print $1}')"

    for candidate_dir in $(find "$REMOTE_BASE_DIR/releases" -mindepth 1 -maxdepth 1 -type d | sort -r); do
        if [ "$candidate_dir" = "$REMOTE_RELEASE_DIR" ]; then
            continue
        fi

        candidate_frontend_dir="$candidate_dir/demo/chat/frontend"
        if [ ! -f "$candidate_frontend_dir/package-lock.json" ] || [ ! -d "$candidate_frontend_dir/node_modules" ]; then
            continue
        fi

        candidate_lock_hash="$(sha256sum "$candidate_frontend_dir/package-lock.json" | awk '{print $1}')"
        if [ "$candidate_lock_hash" != "$current_lock_hash" ]; then
            continue
        fi

        candidate_size_mb="$(du -sm "$candidate_frontend_dir/node_modules" | awk '{print $1}')"
        if [ -z "$candidate_size_mb" ]; then
            continue
        fi

        if [ "$candidate_size_mb" -gt "$best_candidate_size_mb" ]; then
            best_candidate_size_mb="$candidate_size_mb"
            best_candidate_frontend_dir="$candidate_frontend_dir"
        fi
    done

    if [ -n "$best_candidate_frontend_dir" ]; then
        echo "Seeding frontend node_modules from $best_candidate_frontend_dir (${best_candidate_size_mb}M)"
        rm -rf "$frontend_dir/node_modules"
        cp -a "$best_candidate_frontend_dir/node_modules" "$frontend_dir/node_modules"
        return 0
    fi

    return 1
}

if [ -d "$REMOTE_BASE_DIR/current/workspace" ] && [ ! -L "$REMOTE_BASE_DIR/current/workspace" ]; then
    rm -rf "$REMOTE_BASE_DIR/current/workspace"
fi
ln -sfn "$REMOTE_BASE_DIR/shared/workspace" "$REMOTE_BASE_DIR/current/workspace"

seed_shared_dir "$REMOTE_BASE_DIR/current/demo/chat/configs" "$REMOTE_BASE_DIR/shared/demo-chat-configs"
seed_shared_dir "$REMOTE_BASE_DIR/current/demo/chat/projects" "$REMOTE_BASE_DIR/shared/demo-chat-projects"
seed_shared_dir "$REMOTE_BASE_DIR/current/demo/chat/workspace" "$REMOTE_BASE_DIR/shared/demo-chat-workspace"

replace_with_symlink "$REMOTE_BASE_DIR/shared/demo-chat-configs" "$REMOTE_BASE_DIR/current/demo/chat/configs"
replace_with_symlink "$REMOTE_BASE_DIR/shared/demo-chat-projects" "$REMOTE_BASE_DIR/current/demo/chat/projects"
replace_with_symlink "$REMOTE_BASE_DIR/shared/demo-chat-workspace" "$REMOTE_BASE_DIR/current/demo/chat/workspace"
replace_with_symlink "$REMOTE_BASE_DIR/shared/demo-chat-logs" "$REMOTE_BASE_DIR/current/demo/chat/logs"

FRONTEND_DIR="$REMOTE_BASE_DIR/current/demo/chat/frontend"
NPM_BIN="$(command -v npm)"
NEXT_BIN="$FRONTEND_DIR/node_modules/next/dist/bin/next"
FRONTEND_NODE_MODULES_SEEDED=0

if seed_frontend_node_modules "$FRONTEND_DIR"; then
    FRONTEND_NODE_MODULES_SEEDED=1
fi

if [ "$FRONTEND_NODE_MODULES_SEEDED" -eq 1 ]; then
    NEXT_PUBLIC_BACKEND_URL="$REMOTE_PUBLIC_BASE_URL" \
    NEXT_PUBLIC_FILE_SERVER_BASE="$REMOTE_PUBLIC_FILE_BASE_URL" \
    NEXT_PUBLIC_AI_API_URL="$REMOTE_MODEL_API_BASE" \
    NEXT_PUBLIC_DEFAULT_PROVIDER_TYPE="openai" \
    NEXT_PUBLIC_DEFAULT_PROVIDER_LABEL="Remote API (CPU Only)" \
    NEXT_PUBLIC_DEFAULT_PROVIDER_DESCRIPTION="ECS 默认 CPU 模式，需配置远程 API 模型" \
    NEXT_PUBLIC_DEFAULT_MODEL_NAME="${REMOTE_DEFAULT_MODEL_NAME:-gpt-5}" \
    NEXT_PUBLIC_STARTUP_MODE="cpu_only" \
    NEXT_PUBLIC_COMPUTE_BACKEND="cpu" \
    NEXT_TELEMETRY_DISABLED=1 \
    "$NPM_BIN" --prefix "$FRONTEND_DIR" install --include=dev --prefer-offline --no-audit --no-fund
else
    NEXT_PUBLIC_BACKEND_URL="$REMOTE_PUBLIC_BASE_URL" \
    NEXT_PUBLIC_FILE_SERVER_BASE="$REMOTE_PUBLIC_FILE_BASE_URL" \
    NEXT_PUBLIC_AI_API_URL="$REMOTE_MODEL_API_BASE" \
    NEXT_PUBLIC_DEFAULT_PROVIDER_TYPE="openai" \
    NEXT_PUBLIC_DEFAULT_PROVIDER_LABEL="Remote API (CPU Only)" \
    NEXT_PUBLIC_DEFAULT_PROVIDER_DESCRIPTION="ECS 默认 CPU 模式，需配置远程 API 模型" \
    NEXT_PUBLIC_DEFAULT_MODEL_NAME="${REMOTE_DEFAULT_MODEL_NAME:-gpt-5}" \
    NEXT_PUBLIC_STARTUP_MODE="cpu_only" \
    NEXT_PUBLIC_COMPUTE_BACKEND="cpu" \
    NEXT_TELEMETRY_DISABLED=1 \
    "$NPM_BIN" --prefix "$FRONTEND_DIR" ci --include=dev --prefer-offline --no-audit --no-fund
fi

NEXT_PUBLIC_BACKEND_URL="$REMOTE_PUBLIC_BASE_URL" \
NEXT_PUBLIC_FILE_SERVER_BASE="$REMOTE_PUBLIC_FILE_BASE_URL" \
NEXT_PUBLIC_AI_API_URL="$REMOTE_MODEL_API_BASE" \
NEXT_PUBLIC_DEFAULT_PROVIDER_TYPE="openai" \
NEXT_PUBLIC_DEFAULT_PROVIDER_LABEL="Remote API (CPU Only)" \
NEXT_PUBLIC_DEFAULT_PROVIDER_DESCRIPTION="ECS 默认 CPU 模式，需配置远程 API 模型" \
NEXT_PUBLIC_DEFAULT_MODEL_NAME="${REMOTE_DEFAULT_MODEL_NAME:-gpt-5}" \
NEXT_PUBLIC_STARTUP_MODE="cpu_only" \
NEXT_PUBLIC_COMPUTE_BACKEND="cpu" \
NEXT_TELEMETRY_DISABLED=1 \
NODE_ENV=production \
"$NPM_BIN" --prefix "$FRONTEND_DIR" run build

if [ ! -f "$NEXT_BIN" ]; then
    echo "Error: Next.js CLI not found after frontend install: $NEXT_BIN"
    exit 1
fi

cat > "$REMOTE_BASE_DIR/shared/deploy.env" <<ENVVARS
DEEPANALYZE_API_PORT=$EFFECTIVE_API_PORT
DEEPANALYZE_HTTP_SERVER_PORT=$EFFECTIVE_FILE_PORT
DEEPANALYZE_FRONTEND_PORT=$EFFECTIVE_FRONTEND_PORT
DEEPANALYZE_PUBLIC_BASE_URL=$REMOTE_PUBLIC_BASE_URL
DEEPANALYZE_PUBLIC_FILE_BASE_URL=$REMOTE_PUBLIC_FILE_BASE_URL
DEEPANALYZE_MODEL_API_BASE=$REMOTE_MODEL_API_BASE
DEEPANALYZE_COMPUTE_BACKEND=cpu
DEEPANALYZE_STARTUP_MODE=cpu_only
DEEPANALYZE_MODEL_AUTOSTART=off
DEEPANALYZE_DEFAULT_PROVIDER_TYPE=openai
DEEPANALYZE_DEFAULT_PROVIDER_LABEL=Remote API (CPU Only)
DEEPANALYZE_DEFAULT_PROVIDER_DESCRIPTION=ECS 默认 CPU 模式，需配置远程 API 模型
DEEPANALYZE_DEFAULT_MODEL_BASE_URL=$REMOTE_MODEL_API_BASE
DEEPANALYZE_DEFAULT_MODEL_NAME=${REMOTE_DEFAULT_MODEL_NAME:-gpt-5}
DEEPANALYZE_CORS_ALLOW_ORIGINS=$REMOTE_CORS_ALLOW_ORIGINS
NEXT_PUBLIC_BACKEND_URL=$REMOTE_PUBLIC_BASE_URL
NEXT_PUBLIC_FILE_SERVER_BASE=$REMOTE_PUBLIC_FILE_BASE_URL
NEXT_PUBLIC_AI_API_URL=$REMOTE_MODEL_API_BASE
NEXT_PUBLIC_DEFAULT_PROVIDER_TYPE=openai
NEXT_PUBLIC_DEFAULT_PROVIDER_LABEL=Remote API (CPU Only)
NEXT_PUBLIC_DEFAULT_PROVIDER_DESCRIPTION=ECS 默认 CPU 模式，需配置远程 API 模型
NEXT_PUBLIC_DEFAULT_MODEL_NAME=${REMOTE_DEFAULT_MODEL_NAME:-gpt-5}
NEXT_PUBLIC_STARTUP_MODE=cpu_only
NEXT_PUBLIC_COMPUTE_BACKEND=cpu
NEXT_TELEMETRY_DISABLED=1
NODE_ENV=production
PORT=$EFFECTIVE_FRONTEND_PORT
HOSTNAME=127.0.0.1
PYTHONUNBUFFERED=1
ENVVARS

cat > "/etc/systemd/system/$REMOTE_SERVICE_NAME.service" <<UNIT
[Unit]
Description=DeepAnalyze Chat Backend Service
After=network.target

[Service]
Type=simple
User=$REMOTE_RUN_USER
Group=$REMOTE_RUN_GROUP
WorkingDirectory=$REMOTE_BASE_DIR/current/demo/chat
EnvironmentFile=$REMOTE_BASE_DIR/shared/deploy.env
ExecStart=$REMOTE_BASE_DIR/shared/venv/bin/python backend.py
Restart=always
RestartSec=5
KillSignal=SIGINT
TimeoutStopSec=30

[Install]
WantedBy=multi-user.target
UNIT

cat > "/etc/systemd/system/$REMOTE_FRONTEND_SERVICE_NAME.service" <<UNIT
[Unit]
Description=DeepAnalyze Next.js Frontend Service
After=network.target $REMOTE_SERVICE_NAME.service
Requires=$REMOTE_SERVICE_NAME.service

[Service]
Type=simple
User=$REMOTE_RUN_USER
Group=$REMOTE_RUN_GROUP
WorkingDirectory=$REMOTE_BASE_DIR/current/demo/chat/frontend
EnvironmentFile=$REMOTE_BASE_DIR/shared/deploy.env
ExecStart=$NODE_BIN $NEXT_BIN start --port $EFFECTIVE_FRONTEND_PORT --hostname 127.0.0.1
Restart=always
RestartSec=5
TimeoutStopSec=30

[Install]
WantedBy=multi-user.target
UNIT

systemctl daemon-reload
systemctl enable "$REMOTE_SERVICE_NAME" >/dev/null 2>&1 || true
systemctl enable "$REMOTE_FRONTEND_SERVICE_NAME" >/dev/null 2>&1 || true
systemctl restart "$REMOTE_SERVICE_NAME"
systemctl restart "$REMOTE_FRONTEND_SERVICE_NAME"

sleep 2
systemctl --no-pager --full status "$REMOTE_SERVICE_NAME" | sed -n '1,18p'
systemctl --no-pager --full status "$REMOTE_FRONTEND_SERVICE_NAME" | sed -n '1,18p'

HEALTH_OK=0
for _ in $(seq 1 20); do
    if curl -fsS "http://127.0.0.1:$EFFECTIVE_API_PORT/health" >/dev/null 2>&1; then
        HEALTH_OK=1
        break
    fi
    sleep 1
done

if [ "$HEALTH_OK" -ne 1 ]; then
    echo "Error: health check failed on :$EFFECTIVE_API_PORT"
    exit 1
fi

FRONTEND_OK=0
for _ in $(seq 1 30); do
    if curl -fsS "http://127.0.0.1:$EFFECTIVE_FRONTEND_PORT" >/dev/null 2>&1; then
        FRONTEND_OK=1
        break
    fi
    sleep 1
done

if [ "$FRONTEND_OK" -ne 1 ]; then
    echo "Error: frontend health check failed on :$EFFECTIVE_FRONTEND_PORT"
    exit 1
fi

echo "Remote health check passed on :$EFFECTIVE_API_PORT"
echo "Frontend health check passed on :$EFFECTIVE_FRONTEND_PORT"
echo "Requested API port: $REMOTE_API_PORT"
echo "Effective API port: $EFFECTIVE_API_PORT"
echo "Requested file port: $REMOTE_FILE_PORT"
echo "Effective file port: $EFFECTIVE_FILE_PORT"
echo "Requested frontend port: $REMOTE_FRONTEND_PORT"
echo "Effective frontend port: $EFFECTIVE_FRONTEND_PORT"

RELEASE_STATE="success"