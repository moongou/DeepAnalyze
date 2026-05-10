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

# shellcheck source=./ecs_ssh_common.sh
source "$SCRIPT_DIR/ecs_ssh_common.sh"
ecs_init_ssh_common
ecs_prime_ssh_connection

"$SCRIPT_DIR/deploy_ecs.sh"
"$SCRIPT_DIR/ecs_enable_https_8420.sh"

echo "Done: deploy + HTTPS upgrade completed."
