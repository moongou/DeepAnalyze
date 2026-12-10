#!/usr/bin/env bash
# 在带 systemd 的 arm64 容器里演练安装包的 systemd 托管模式：root 安装、专用运行账户、开机自启、
# 异常退出由 systemd 拉起、改端口、升级、回滚、卸载。这只是构建机上的验证工具，不能替代麒麟实机验收。
#
#   bash packaging/mcp/test_package_systemd.sh exports/mcp/dist/<安装包>.run
#
# 镜像默认名为 deepanalyze-mcp-systemd-test，不存在时用 systemd-test.Dockerfile 构建（需要联网装 systemd）。
set -euo pipefail

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ROOT="$(cd "$HERE/../.." && pwd)"
PYTHON="${PYTHON:-$ROOT/.venv-mcp/bin/python}"
IMAGE="${IMAGE:-deepanalyze-mcp-systemd-test}"

if [ $# -lt 1 ]; then sed -n '2,8p' "${BASH_SOURCE[0]}" | sed 's/^# \{0,1\}//'; exit 64; fi
PKG="$(cd "$(dirname "$1")" && pwd)/$(basename "$1")"
DIST="$(dirname "$PKG")"
NAME="$(basename "$PKG" .run)"
[ -f "$PKG" ] && [ -f "$DIST/$NAME.tar.gz" ] || { echo "找不到 $PKG 或对应的 .tar.gz" >&2; exit 1; }

if ! docker image inspect "$IMAGE" >/dev/null 2>&1; then
  echo "==> 构建带 systemd 的测试镜像 ${IMAGE}"
  docker build -f "$HERE/systemd-test.Dockerfile" -t "$IMAGE" "$HERE"
fi

WORK="$(mktemp -d "${TMPDIR:-/tmp}/da-e2e-systemd-XXXXXX")"
CID=""
cleanup() {
  [ -z "$CID" ] || docker rm -f -v "$CID" >/dev/null 2>&1 || true
  rm -rf "$WORK"
}
trap cleanup EXIT
mkdir -p "$WORK/variants"
# 演练用变体按被测安装包的修订号推算：next 是下一个修订版，broken 是再下一个。
BASE_REV="$("$PYTHON" - "$DIST/$NAME.tar.gz" <<'PYEOF'
import json
import sys
import tarfile

with tarfile.open(sys.argv[1], "r:gz") as archive:
    for member in archive:
        if member.name.count("/") == 1 and member.name.endswith("/manifest.json"):
            print(json.load(archive.extractfile(member))["version"].rsplit("mcp.", 1)[1])
            break
PYEOF
)"
NEXT_REV=$((BASE_REV + 1))
BROKEN_REV=$((NEXT_REV + 1))
echo "==> 制作演练用变体（修订版 ${NEXT_REV}，以及一个故意无法启动的修订版 ${BROKEN_REV}）"
"$PYTHON" "$HERE/make_test_variant.py" --from "$DIST/$NAME.tar.gz" --out "$WORK/variants/next" --revision "$NEXT_REV"
"$PYTHON" "$HERE/make_test_variant.py" --from "$DIST/$NAME.tar.gz" --out "$WORK/variants/broken" --revision "$BROKEN_REV" --break-startup

# systemd 作为 PID 1 运行需要特权模式与宿主的 cgroup 文件系统。
CID="$(docker run -d --privileged --cgroupns=host --tmpfs /run --tmpfs /run/lock \
  -e "BASE_REV=$BASE_REV" -e "NEXT_REV=$NEXT_REV" \
  -v /sys/fs/cgroup:/sys/fs/cgroup:rw -v "$DIST:/dist:ro" -v "$WORK/variants:/variants:ro" -v "$HERE:/tools:ro" \
  "$IMAGE")"
for _ in $(seq 1 60); do
  state="$(docker exec "$CID" systemctl show --property=SystemState --value 2>/dev/null || true)"
  case "$state" in running|degraded) break ;; esac
  sleep 2
done
echo "==> 容器内 systemd 状态：${state:-未就绪}"
[ "${state:-}" = running ] || [ "${state:-}" = degraded ] || { echo "容器内的 systemd 没有启动" >&2; exit 1; }

docker exec "$CID" bash /tools/container_systemd_lifecycle.sh "$NAME.run"
