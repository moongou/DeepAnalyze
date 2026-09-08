#!/usr/bin/env bash
# Offline installer. Python 3 and Docker are required on the host.
set -euo pipefail
BUNDLE_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$BUNDLE_DIR"

# 清除 macOS 拷贝到 Windows/Linux 时产生的影子文件/影子目录（._* / .DS_Store / __MACOSX），
# 否则 offline_bundle.py verify 会把它们当作多余文件报 manifest mismatch。
find . -name '._*' -delete 2>/dev/null || true
find . -name '.DS_Store' -delete 2>/dev/null || true
rm -rf __MACOSX 2>/dev/null || true

CONTAINER_NAME="${CONTAINER_NAME:-deepanalyze-local}"
PLATFORM="$(docker info --format '{{.OSType}}/{{.Architecture}}')"
PLATFORM="${PLATFORM/x86_64/amd64}"
PLATFORM="${PLATFORM/aarch64/arm64}"
python3 offline_bundle.py verify "$BUNDLE_DIR" --platform "$PLATFORM"
IMAGE_REF="$(python3 -c 'import json; print(json.load(open("bundle-metadata.json"))["image_ref"])')"
ARCHIVE_NAME="$(python3 -c 'import json; print(json.load(open("bundle-metadata.json"))["archive"])')"
docker load -i "$ARCHIVE_NAME"
if [[ -f executor-image.tar.gz ]]; then docker load -i executor-image.tar.gz; fi
PREVIOUS=""
if docker inspect "$CONTAINER_NAME" >/dev/null 2>&1; then
  if docker inspect "$CONTAINER_NAME" --format '{{range .Mounts}}{{println .Destination}}{{end}}' | grep -qx '/app/demo/chat'; then
    echo '旧版本挂载整个代码目录，请先按 OFFLINE_OPERATIONS.md 迁移，原容器保持不变。' >&2
    exit 1
  fi
  PREVIOUS="${CONTAINER_NAME}-previous-$(date +%Y%m%d%H%M%S)"
  docker stop "$CONTAINER_NAME"
  # Backups live outside the immutable bundle and include all runtime data.
  BACKUP_PATH="${DEEPANALYZE_BACKUP_ROOT:-$BUNDLE_DIR/../deepanalyze-backups}/$PREVIOUS"
  python3 offline_bundle.py backup "$CONTAINER_NAME" "$BACKUP_PATH" || {
    docker start "$CONTAINER_NAME" >/dev/null
    echo '备份失败，已恢复旧容器运行，升级中止。' >&2; exit 1;
  }
  docker rename "$CONTAINER_NAME" "$PREVIOUS"
fi
ARGS=(--pull never --name "$CONTAINER_NAME" --restart unless-stopped -d
  -p 18400:4000 -p 127.0.0.1:18200:8200 -p 127.0.0.1:18100:8100
  --add-host=host.docker.internal:host-gateway -e TZ=Asia/Shanghai
  -e DEEPANALYZE_OFFLINE=1 -e DEEPANALYZE_DB_PATH=/app/demo/chat/state/deepanalyze.db)
if [[ -n "${DEEPANALYZE_RUNTIME_ENV:-}" ]]; then ARGS+=(--env-file "$DEEPANALYZE_RUNTIME_ENV"); fi
for part in configs workspace projects logs state yutu_backups; do
  if [[ -n "${DEEPANALYZE_DATA_ROOT:-}" ]]; then
    mkdir -p "$DEEPANALYZE_DATA_ROOT/$part"
    ARGS+=(--mount "type=bind,source=$DEEPANALYZE_DATA_ROOT/$part,target=/app/demo/chat/$part")
  else
    ARGS+=(--mount "type=volume,source=deepanalyze-$part,target=/app/demo/chat/$part")
  fi
done
docker run "${ARGS[@]}" "$IMAGE_REF"
for _ in $(seq 1 30); do
  if curl -fsS http://127.0.0.1:18200/health >/dev/null && curl -fsS http://127.0.0.1:18400/ >/dev/null; then
    echo '应用存活检查通过：http://127.0.0.1:18400。分析就绪请在专项分析页执行自检。'
    exit 0
  fi
  sleep 5
done
echo "启动检查失败。旧容器保留为 $PREVIOUS；先停止新容器，再按 OFFLINE_OPERATIONS.md 从备份恢复数据与旧镜像。" >&2
exit 1
