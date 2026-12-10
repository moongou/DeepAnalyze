#!/usr/bin/env bash
# 演练《MCP 切换操作手册》“把旧版本的配置数据带过来”一节：在带 systemd 的 arm64 Linux 容器里以 root 安装，
# 把手册给出的命令原样走一遍，并核对做错时的现象。这只是构建机上的验证工具，不能替代麒麟实机验收。
# 依赖 test_package_systemd.sh 首次运行时构建的测试镜像。
#
#   bash packaging/mcp/test_package_carryover.sh exports/mcp/dist/<安装包>.run [--real]
#
# --real 另把本机已保存的模型与数据库配置以只读方式交给容器，按文件带入后做连通测试并跑一次完整分析。
set -euo pipefail

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ROOT="$(cd "$HERE/../.." && pwd)"
IMAGE="${IMAGE:-deepanalyze-mcp-systemd-test}"

PKG=""
REAL=0
for arg in "$@"; do
  case "$arg" in
    --real) REAL=1 ;;
    -h|--help) sed -n '2,9p' "${BASH_SOURCE[0]}" | sed 's/^# \{0,1\}//'; exit 0 ;;
    -*) echo "未知参数：$arg" >&2; exit 64 ;;
    *) [ -z "$PKG" ] || { echo "只能指定一个安装包" >&2; exit 64; }; PKG="$arg" ;;
  esac
done
if [ -z "$PKG" ]; then sed -n '2,9p' "${BASH_SOURCE[0]}" | sed 's/^# \{0,1\}//'; exit 64; fi
PKG="$(cd "$(dirname "$PKG")" && pwd)/$(basename "$PKG")"
NAME="$(basename "$PKG")"
[ -f "$PKG" ] || { echo "找不到 $PKG" >&2; exit 1; }
if ! docker image inspect "$IMAGE" >/dev/null 2>&1; then
  echo "找不到测试镜像 ${IMAGE}：先运行一次 bash packaging/mcp/test_package_systemd.sh <安装包>.run（需要联网构建）" >&2
  exit 1
fi

# 带真实链路时，配置副本放在演练专用的临时目录里，退出时连同容器一起清除。
WORK=""
SECRETS_MOUNT=()
cleanup() {
  [ -z "${CID:-}" ] || docker rm -f -v "$CID" >/dev/null 2>&1 || true
  [ -z "$WORK" ] || rm -rf "$WORK"
}
CID=""
trap cleanup EXIT
if [ "$REAL" = 1 ]; then
  SOURCE_DIR="$ROOT/exports/mcp/dev-data/configs"
  echo "==> 准备真实链路用的配置（来自 ${SOURCE_DIR}，只读挂入）"
  WORK="$(mktemp -d "${TMPDIR:-/tmp}/da-e2e-carryover.XXXXXX")"
  chmod 700 "$WORK"
  mkdir -m 700 "$WORK/secrets"
  for account in "$SOURCE_DIR"/*/; do
    for name in model_providers.json database_connections.json; do
      [ -f "$account/$name" ] && cp "$account/$name" "$WORK/secrets/$name" && chmod 600 "$WORK/secrets/$name"
    done
    [ -f "$WORK/secrets/model_providers.json" ] && [ -f "$WORK/secrets/database_connections.json" ] && break
  done
  if [ ! -f "$WORK/secrets/model_providers.json" ] || [ ! -f "$WORK/secrets/database_connections.json" ]; then
    echo "在 ${SOURCE_DIR} 下没有找到模型与数据库配置，无法执行真实链路。" >&2
    exit 1
  fi
  SECRETS_MOUNT=(-v "$WORK/secrets:/secrets:ro")
fi

# systemd 作为 PID 1 运行需要特权模式与宿主的 cgroup 文件系统。
CID="$(docker run -d --privileged --cgroupns=host --tmpfs /run --tmpfs /run/lock \
  -v /sys/fs/cgroup:/sys/fs/cgroup:rw -v "$(dirname "$PKG"):/dist:ro" -v "$HERE:/tools:ro" \
  ${SECRETS_MOUNT[@]+"${SECRETS_MOUNT[@]}"} "$IMAGE")"
state=""
for _ in $(seq 1 60); do
  state="$(docker exec "$CID" systemctl show --property=SystemState --value 2>/dev/null || true)"
  case "$state" in running|degraded) break ;; esac
  sleep 2
done
echo "==> 容器内 systemd 状态：${state:-未就绪}"
[ "$state" = running ] || [ "$state" = degraded ] || { echo "容器内的 systemd 没有启动" >&2; exit 1; }

docker exec -e REAL="$REAL" "$CID" bash /tools/config_carry_lifecycle.sh "$NAME"
