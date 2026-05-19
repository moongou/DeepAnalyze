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
REMOTE_DOMAIN="${REMOTE_DOMAIN:-rainforgrain.top}"
REMOTE_PUBLIC_PORT="${REMOTE_PUBLIC_PORT:-8420}"
REMOTE_NGINX_SITE_FILE="${REMOTE_NGINX_SITE_FILE:-/etc/nginx/sites-available/roundtable}"
REMOTE_SSL_CERT_DIR="${REMOTE_SSL_CERT_DIR:-/etc/letsencrypt/live/${REMOTE_DOMAIN}}"

# shellcheck source=./ecs_ssh_common.sh
source "$SCRIPT_DIR/ecs_ssh_common.sh"
ecs_init_ssh_common
ecs_prime_ssh_connection

REMOTE_DEPLOY_ENV_SNAPSHOT="$(ecs_ssh_quiet "$SSH_TARGET" "awk -F= '/^(DEEPANALYZE_API_PORT|DEEPANALYZE_HTTP_SERVER_PORT|DEEPANALYZE_FRONTEND_PORT)=/ { print }' /opt/deepanalyze/shared/deploy.env 2>/dev/null" || true)"
EFFECTIVE_API_PORT="$(printf '%s\n' "$REMOTE_DEPLOY_ENV_SNAPSHOT" | sed -n 's/^DEEPANALYZE_API_PORT=//p' | head -n 1)"
EFFECTIVE_FILE_PORT="$(printf '%s\n' "$REMOTE_DEPLOY_ENV_SNAPSHOT" | sed -n 's/^DEEPANALYZE_HTTP_SERVER_PORT=//p' | head -n 1)"
EFFECTIVE_FRONTEND_PORT="$(printf '%s\n' "$REMOTE_DEPLOY_ENV_SNAPSHOT" | sed -n 's/^DEEPANALYZE_FRONTEND_PORT=//p' | head -n 1)"
if [ -z "$EFFECTIVE_API_PORT" ]; then
    echo "Error: cannot read DEEPANALYZE_API_PORT from /opt/deepanalyze/shared/deploy.env"
    exit 1
fi
if [ -z "$EFFECTIVE_FILE_PORT" ]; then
    echo "Error: cannot read DEEPANALYZE_HTTP_SERVER_PORT from /opt/deepanalyze/shared/deploy.env"
    exit 1
fi
if [ -z "$EFFECTIVE_FRONTEND_PORT" ]; then
    echo "Error: cannot read DEEPANALYZE_FRONTEND_PORT from /opt/deepanalyze/shared/deploy.env"
    exit 1
fi

ecs_ssh "$SSH_TARGET" \
    REMOTE_DOMAIN="$REMOTE_DOMAIN" \
    REMOTE_PUBLIC_PORT="$REMOTE_PUBLIC_PORT" \
    REMOTE_NGINX_SITE_FILE="$REMOTE_NGINX_SITE_FILE" \
    REMOTE_SSL_CERT_DIR="$REMOTE_SSL_CERT_DIR" \
    EFFECTIVE_API_PORT="$EFFECTIVE_API_PORT" \
    EFFECTIVE_FILE_PORT="$EFFECTIVE_FILE_PORT" \
    EFFECTIVE_FRONTEND_PORT="$EFFECTIVE_FRONTEND_PORT" \
    'bash -s' <<'EOF'
set -euo pipefail

if [ ! -f "$REMOTE_NGINX_SITE_FILE" ]; then
    echo "Error: nginx site file not found: $REMOTE_NGINX_SITE_FILE"
    exit 1
fi

if [ ! -f "$REMOTE_SSL_CERT_DIR/fullchain.pem" ] || [ ! -f "$REMOTE_SSL_CERT_DIR/privkey.pem" ]; then
    echo "Error: SSL certificate files not found under $REMOTE_SSL_CERT_DIR"
    exit 1
fi

TS="$(date +%Y%m%d%H%M%S)"
cp "$REMOTE_NGINX_SITE_FILE" "${REMOTE_NGINX_SITE_FILE}.bak.${TS}"

BLOCK_FILE="$(mktemp)"
cat > "$BLOCK_FILE" <<NGINXBLOCK

# deepanalyze-8420 begin
server {
    listen ${REMOTE_PUBLIC_PORT} ssl;
    listen [::]:${REMOTE_PUBLIC_PORT} ssl;
    server_name ${REMOTE_DOMAIN};

    ssl_certificate ${REMOTE_SSL_CERT_DIR}/fullchain.pem;
    ssl_certificate_key ${REMOTE_SSL_CERT_DIR}/privkey.pem;
    include /etc/letsencrypt/options-ssl-nginx.conf;
    ssl_dhparam /etc/letsencrypt/ssl-dhparams.pem;

    location ^~ /workspace-files/ {
        proxy_pass http://127.0.0.1:${EFFECTIVE_API_PORT};
        proxy_http_version 1.1;
        proxy_set_header Host \$host;
        proxy_set_header X-Real-IP \$remote_addr;
        proxy_set_header X-Forwarded-For \$proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto https;
        proxy_connect_timeout 30s;
        proxy_send_timeout 300s;
        proxy_read_timeout 300s;
    }

    location ^~ /api/ {
        proxy_pass http://127.0.0.1:${EFFECTIVE_API_PORT};
        proxy_http_version 1.1;
        proxy_set_header Host \$host;
        proxy_set_header X-Real-IP \$remote_addr;
        proxy_set_header X-Forwarded-For \$proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto https;
        proxy_set_header Upgrade \$http_upgrade;
        proxy_set_header Connection "upgrade";
        proxy_connect_timeout 30s;
        proxy_send_timeout 300s;
        proxy_read_timeout 300s;
    }

    location ^~ /v1/ {
        proxy_pass http://127.0.0.1:${EFFECTIVE_API_PORT};
        proxy_http_version 1.1;
        proxy_set_header Host \$host;
        proxy_set_header X-Real-IP \$remote_addr;
        proxy_set_header X-Forwarded-For \$proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto https;
        proxy_set_header Upgrade \$http_upgrade;
        proxy_set_header Connection "upgrade";
        proxy_connect_timeout 30s;
        proxy_send_timeout 300s;
        proxy_read_timeout 300s;
    }

    location = /proxy {
        proxy_pass http://127.0.0.1:${EFFECTIVE_API_PORT};
        proxy_http_version 1.1;
        proxy_set_header Host \$host;
        proxy_set_header X-Real-IP \$remote_addr;
        proxy_set_header X-Forwarded-For \$proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto https;
        proxy_connect_timeout 30s;
        proxy_send_timeout 300s;
        proxy_read_timeout 300s;
    }

    location = /health {
        proxy_pass http://127.0.0.1:${EFFECTIVE_API_PORT}/health;
        proxy_http_version 1.1;
        proxy_set_header Host \$host;
        proxy_set_header X-Real-IP \$remote_addr;
        proxy_set_header X-Forwarded-For \$proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto https;
    }

    location = /openapi.json {
        proxy_pass http://127.0.0.1:${EFFECTIVE_API_PORT}/openapi.json;
        proxy_http_version 1.1;
        proxy_set_header Host \$host;
        proxy_set_header X-Real-IP \$remote_addr;
        proxy_set_header X-Forwarded-For \$proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto https;
    }

    location ^~ /docs {
        proxy_pass http://127.0.0.1:${EFFECTIVE_API_PORT};
        proxy_http_version 1.1;
        proxy_set_header Host \$host;
        proxy_set_header X-Real-IP \$remote_addr;
        proxy_set_header X-Forwarded-For \$proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto https;
    }

    location ^~ /redoc {
        proxy_pass http://127.0.0.1:${EFFECTIVE_API_PORT};
        proxy_http_version 1.1;
        proxy_set_header Host \$host;
        proxy_set_header X-Real-IP \$remote_addr;
        proxy_set_header X-Forwarded-For \$proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto https;
    }

    location / {
        proxy_pass http://127.0.0.1:${EFFECTIVE_FRONTEND_PORT};
        proxy_http_version 1.1;
        proxy_set_header Host \$host;
        proxy_set_header X-Real-IP \$remote_addr;
        proxy_set_header X-Forwarded-For \$proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto https;
        proxy_set_header Upgrade \$http_upgrade;
        proxy_set_header Connection "upgrade";
        proxy_connect_timeout 30s;
        proxy_send_timeout 300s;
        proxy_read_timeout 300s;
    }
}
# deepanalyze-8420 end
NGINXBLOCK

if grep -q "# deepanalyze-8420 begin" "$REMOTE_NGINX_SITE_FILE"; then
    awk '
    BEGIN { inblock = 0 }
    /# deepanalyze-8420 begin/ { inblock = 1; next }
    /# deepanalyze-8420 end/ { inblock = 0; next }
    inblock == 0 { print }
    ' "$REMOTE_NGINX_SITE_FILE" > "${REMOTE_NGINX_SITE_FILE}.tmp"
    mv "${REMOTE_NGINX_SITE_FILE}.tmp" "$REMOTE_NGINX_SITE_FILE"
fi

printf "\n" >> "$REMOTE_NGINX_SITE_FILE"
cat "$BLOCK_FILE" >> "$REMOTE_NGINX_SITE_FILE"
rm -f "$BLOCK_FILE"

if ss -ltnp | grep -q ':8420 .*frps'; then
    systemctl stop frps || true
    systemctl disable frps || true
fi

PORT_8420_STATE="$(ss -ltnp | grep ':8420 ' || true)"
if [ -n "$PORT_8420_STATE" ] && ! printf '%s\n' "$PORT_8420_STATE" | grep -q 'nginx'; then
    echo "Error: port 8420 is still occupied by a non-nginx process:"
    printf '%s\n' "$PORT_8420_STATE"
    exit 1
fi

nginx -t
systemctl reload nginx
ufw allow 8420/tcp >/dev/null 2>&1 || true

curl -k -fsS "https://127.0.0.1:${REMOTE_PUBLIC_PORT}/" >/dev/null
curl -k -fsS "https://127.0.0.1:${REMOTE_PUBLIC_PORT}/health" >/dev/null
curl -k -fsS "https://127.0.0.1:${REMOTE_PUBLIC_PORT}/workspace-files/" >/dev/null
curl -k -fsS "https://127.0.0.1:${REMOTE_PUBLIC_PORT}/proxy?url=http%3A%2F%2F127.0.0.1%3A${EFFECTIVE_API_PORT}%2Fhealth" >/dev/null

echo "HTTPS ${REMOTE_PUBLIC_PORT} enabled -> frontend 127.0.0.1:${EFFECTIVE_FRONTEND_PORT}, api 127.0.0.1:${EFFECTIVE_API_PORT}, workspace-files/proxy via api"
EOF

echo "HTTPS endpoint ready: https://${REMOTE_DOMAIN}:${REMOTE_PUBLIC_PORT}/"
