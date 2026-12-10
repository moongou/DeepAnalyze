#!/usr/bin/env bash
# 在指定版本的 Docker 里演练 Docker 镜像的完整生命周期。
# 被测的 Docker 运行在特权容器里（Docker-in-Docker），当作麒麟主机的替身：导入、端口映射、
# 数据卷的文件归属、停止信号都是 Linux 上的真实行为。这只是构建机上的验证，不能替代麒麟实机验收。
#
#   bash packaging/mcp/test_package_docker.sh exports/mcp/dist/<镜像包>.tar.gz [--docker-version 20.10|24|27] [--real]
#
#   --real  额外走一次真实链路：把本机已保存的模型与数据库配置以只读方式交给容器内的服务，
#           执行一次完整的分析。配置文件用完即删，输出中不包含密钥。
#   退出码 3 表示只验证了导入部分：20.10 之前的 Docker 不支持构建机上的 cgroup v2，运行不了容器。
set -euo pipefail

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ROOT="$(cd "$HERE/../.." && pwd)"
IMAGE="${DIND_IMAGE:-docker}"

usage() { sed -n '2,10p' "${BASH_SOURCE[0]}" | sed 's/^# \{0,1\}//'; }
if [ $# -lt 1 ] || [ ! -f "$1" ]; then usage >&2; exit 64; fi
PKG="$(cd "$(dirname "$1")" && pwd)/$(basename "$1")"
DIST="$(dirname "$PKG")"
shift

VERSION=20.10
REAL=0
while [ $# -gt 0 ]; do
  case "$1" in
    --docker-version) VERSION="$2"; shift 2 ;;
    --docker-version=*) VERSION="${1#*=}"; shift ;;
    --real) REAL=1; shift ;;
    -h|--help) usage; exit 0 ;;
    *) echo "未知选项：$1" >&2; usage >&2; exit 64 ;;
  esac
done

WORK="$(mktemp -d "${TMPDIR:-/tmp}/da-docker-e2e-XXXXXX")"
NAME="da-dind-${VERSION//./-}-$$"
# 必须带 -v：Docker-in-Docker 镜像把 /var/lib/docker 声明成了数据卷，只删容器会留下一个装着内层镜像数据的匿名卷
# （每个几 GB）。2026-12-10 清理过这样漏下的 36 个。
cleanup() { docker rm -f -v "$NAME" >/dev/null 2>&1 || true; rm -rf "$WORK"; }
trap cleanup EXIT

SECRETS_MOUNT=()
if [ "$REAL" = 1 ]; then
  SOURCE_DIR="$ROOT/exports/mcp/dev-data/configs"
  echo "==> 准备真实链路用的配置（来自 ${SOURCE_DIR}，只读挂入）"
  mkdir -m 700 "$WORK/secrets"
  for account in "$SOURCE_DIR"/*/; do
    for name in model_providers.json database_connections.json; do
      [ -f "$account/$name" ] && cp "$account/$name" "$WORK/secrets/$name" && chmod 600 "$WORK/secrets/$name"
    done
    [ -f "$WORK/secrets/model_providers.json" ] && [ -f "$WORK/secrets/database_connections.json" ] && break
  done
  SECRETS_MOUNT=(-v "$WORK/secrets:/secrets:ro")
fi

echo "==> 启动 Docker ${VERSION}（Docker-in-Docker 容器 ${NAME}）"
# 内层守护进程偶尔会启动失败（退出或迟迟不就绪）：最多启动三次，每次失败都留下日志便于判断版本是否可用。
READY=0
for attempt in 1 2 3; do
  docker rm -f -v "$NAME" >/dev/null 2>&1 || true
  docker run -d --privileged --name "$NAME" -e DOCKER_TLS_CERTDIR="" \
    -v "$DIST:/dist:ro" -v "$HERE:/tools:ro" ${SECRETS_MOUNT[@]+"${SECRETS_MOUNT[@]}"} "${IMAGE}:${VERSION}-dind" >/dev/null
  for _ in $(seq 1 45); do
    if [ "$(docker inspect -f '{{.State.Running}}' "$NAME" 2>/dev/null)" != true ]; then break; fi
    if docker exec "$NAME" docker info >/dev/null 2>&1; then READY=1; break; fi
    sleep 2
  done
  [ "$READY" = 1 ] && break
  echo "   Docker ${VERSION} 第 ${attempt} 次启动未成功，日志末尾：" >&2
  docker logs --tail 12 "$NAME" 2>&1 | grep -v "level=warning\|level=info" | sed 's/^/      /' >&2
done
if [ "$READY" != 1 ]; then
  echo "Docker ${VERSION} 未能启动（该版本可能不支持当前内核的 cgroup）。" >&2
  exit 1
fi
# 演练脚本需要 bash 与 curl；Docker-in-Docker 镜像基于 Alpine，自带的只有 busybox。
docker exec "$NAME" sh -c 'sed -i "s#https\?://dl-cdn.alpinelinux.org#https://mirrors.aliyun.com#g" /etc/apk/repositories && apk add --no-cache bash curl >/dev/null'
# 构建机上的数据库在容器内经 host.docker.internal 访问；把这里解析到的地址带给内层的容器。
HOST_IP="$(docker exec "$NAME" getent hosts host.docker.internal 2>/dev/null | awk '{print $1; exit}' || true)"

docker exec "$NAME" bash /tools/container_docker_lifecycle.sh "$(basename "$PKG")" "$REAL" "$HOST_IP"
