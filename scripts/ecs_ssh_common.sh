#!/usr/bin/env bash

# Common SSH helpers for ECS deployment scripts.

ECS_SSH_SERVER_ALIVE_INTERVAL="${ECS_SSH_SERVER_ALIVE_INTERVAL:-15}"
ECS_SSH_SERVER_ALIVE_COUNT_MAX="${ECS_SSH_SERVER_ALIVE_COUNT_MAX:-3}"
ECS_SSH_CONTROL_PERSIST="${ECS_SSH_CONTROL_PERSIST:-600}"
ECS_SSH_RETRY_ATTEMPTS="${ECS_SSH_RETRY_ATTEMPTS:-3}"
ECS_SSH_RETRY_DELAY="${ECS_SSH_RETRY_DELAY:-2}"

ecs_retry_pause() {
    local delay="${1:-$ECS_SSH_RETRY_DELAY}"
    if [ "$delay" -gt 0 ] 2>/dev/null; then
        sleep "$delay"
    fi
}

SSH_TARGET=""
SSH_CONTROL_PATH=""
SSH_MASTER_CREATED=0
SSH_RSYNC_SHELL=""
SSH_BASE_ARGS=()

ecs_init_ssh_common() {
    : "${ECS_HOST:?ECS_HOST is required}"
    : "${ECS_USER:?ECS_USER is required}"
    : "${ECS_SSH_PORT:?ECS_SSH_PORT is required}"
    : "${ECS_SSH_CONNECT_TIMEOUT:?ECS_SSH_CONNECT_TIMEOUT is required}"

    SSH_TARGET="${ECS_USER}@${ECS_HOST}"
    SSH_CONTROL_PATH="${ECS_SSH_CONTROL_PATH:-/tmp/da-ssh-%C}"
    SSH_MASTER_CREATED=0
    SSH_BASE_ARGS=(
        -p "$ECS_SSH_PORT"
        -o "ConnectTimeout=$ECS_SSH_CONNECT_TIMEOUT"
        -o "ServerAliveInterval=$ECS_SSH_SERVER_ALIVE_INTERVAL"
        -o "ServerAliveCountMax=$ECS_SSH_SERVER_ALIVE_COUNT_MAX"
        -o "TCPKeepAlive=yes"
        -o "StrictHostKeyChecking=accept-new"
        -o "ControlMaster=auto"
        -o "ControlPersist=$ECS_SSH_CONTROL_PERSIST"
        -o "ControlPath=$SSH_CONTROL_PATH"
    )

    if [ -n "${ECS_SSH_KEY_PATH:-}" ]; then
        SSH_BASE_ARGS+=(-i "$ECS_SSH_KEY_PATH")
    fi

    printf -v SSH_RSYNC_SHELL '%q ' ssh "${SSH_BASE_ARGS[@]}"
    SSH_RSYNC_SHELL="${SSH_RSYNC_SHELL% }"
}

ecs_open_ssh_master() {
    local attempt
    local exit_code=1

    if ssh "${SSH_BASE_ARGS[@]}" -O check "$SSH_TARGET" >/dev/null 2>&1; then
        return 0
    fi

    for attempt in $(seq 1 "$ECS_SSH_RETRY_ATTEMPTS"); do
        if ssh "${SSH_BASE_ARGS[@]}" -o "ControlMaster=yes" -o "ControlPersist=$ECS_SSH_CONTROL_PERSIST" -Nf "$SSH_TARGET" >/dev/null 2>&1; then
            SSH_MASTER_CREATED=1
            return 0
        fi
        exit_code=$?
        if [ "$attempt" -lt "$ECS_SSH_RETRY_ATTEMPTS" ]; then
            echo "==> SSH control connection warm-up failed (attempt $attempt/$ECS_SSH_RETRY_ATTEMPTS); retrying in ${ECS_SSH_RETRY_DELAY}s..."
            ecs_retry_pause "$ECS_SSH_RETRY_DELAY"
        fi
    done

    echo "Error: failed to establish reusable SSH control connection to $SSH_TARGET" >&2
    return "$exit_code"
}

ecs_close_ssh_master() {
    if [ "${SSH_MASTER_CREATED:-0}" = "1" ]; then
        ssh "${SSH_BASE_ARGS[@]}" -O exit "$SSH_TARGET" >/dev/null 2>&1 || true
    fi
}

ecs_prime_ssh_connection() {
    ecs_open_ssh_master
    trap ecs_close_ssh_master EXIT
}

ecs_ssh() {
    local attempt
    local exit_code=1

    for attempt in $(seq 1 "$ECS_SSH_RETRY_ATTEMPTS"); do
        ssh "${SSH_BASE_ARGS[@]}" "$@"
        exit_code=$?
        if [ "$exit_code" -eq 0 ]; then
            return 0
        fi
        if [ "$attempt" -lt "$ECS_SSH_RETRY_ATTEMPTS" ]; then
            echo "==> SSH command failed (attempt $attempt/$ECS_SSH_RETRY_ATTEMPTS, exit $exit_code); retrying in ${ECS_SSH_RETRY_DELAY}s..."
            ecs_retry_pause "$ECS_SSH_RETRY_DELAY"
            ecs_open_ssh_master || true
        fi
    done

    return "$exit_code"
}

ecs_ssh_quiet() {
    ssh "${SSH_BASE_ARGS[@]}" "$@"
}

ecs_rsync() {
    local attempt
    local exit_code=1

    for attempt in $(seq 1 "$ECS_SSH_RETRY_ATTEMPTS"); do
        rsync -e "$SSH_RSYNC_SHELL" "$@"
        exit_code=$?
        if [ "$exit_code" -eq 0 ]; then
            return 0
        fi
        if [ "$attempt" -lt "$ECS_SSH_RETRY_ATTEMPTS" ]; then
            echo "==> rsync failed (attempt $attempt/$ECS_SSH_RETRY_ATTEMPTS, exit $exit_code); retrying in ${ECS_SSH_RETRY_DELAY}s..."
            ecs_retry_pause "$ECS_SSH_RETRY_DELAY"
            ecs_open_ssh_master || true
        fi
    done

    return "$exit_code"
}