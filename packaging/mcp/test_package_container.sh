#!/usr/bin/env bash
# 在 glibc 2.28 的 arm64 Linux 容器（RHEL 8 系，麒麟 V10 的近似环境）里演练安装包的完整生命周期。
# 这只是构建机上的验证工具，不能替代麒麟实机验收。
#
#   bash packaging/mcp/test_package_container.sh exports/mcp/dist/<安装包>.run [--real]
#
#   --real  额外走一次真实链路：把本机已保存的模型与数据库配置交给容器内的服务（数据库经
#           host.docker.internal 访问宿主机），执行一次完整的分析。配置文件以只读方式挂入，
#           用完即删，输出中不包含密钥。
set -euo pipefail

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ROOT="$(cd "$HERE/../.." && pwd)"
PYTHON="${PYTHON:-$ROOT/.venv-mcp/bin/python}"
IMAGE="${IMAGE:-rockylinux:8}"

if [ $# -lt 1 ]; then sed -n '2,10p' "${BASH_SOURCE[0]}" | sed 's/^# \{0,1\}//'; exit 64; fi
PKG="$(cd "$(dirname "$1")" && pwd)/$(basename "$1")"
REAL=0
[ "${2:-}" = "--real" ] && REAL=1
DIST="$(dirname "$PKG")"
NAME="$(basename "$PKG" .run)"
[ -f "$PKG" ] && [ -f "$DIST/$NAME.tar.gz" ] || { echo "找不到 $PKG 或对应的 .tar.gz" >&2; exit 1; }

WORK="$(mktemp -d "${TMPDIR:-/tmp}/da-e2e-XXXXXX")"
trap 'rm -rf "$WORK"' EXIT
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

SECRETS_MOUNT=()
if [ "$REAL" = 1 ]; then
  SOURCE_DIR="$ROOT/exports/mcp/dev-data/configs"
  echo "==> 准备真实链路用的配置（来自 ${SOURCE_DIR}，只读挂入容器）"
  mkdir -m 700 "$WORK/secrets"
  for account in "$SOURCE_DIR"/*/; do
    for name in model_providers.json database_connections.json; do
      [ -f "$account/$name" ] && cp "$account/$name" "$WORK/secrets/$name" && chmod 600 "$WORK/secrets/$name"
    done
    [ -f "$WORK/secrets/model_providers.json" ] && [ -f "$WORK/secrets/database_connections.json" ] && break
  done
  SECRETS_MOUNT=(-v "$WORK/secrets:/secrets:ro")
fi

# 这里不能写成 exec：exec 会替换掉当前 shell，EXIT 上的清理就不再执行，演练目录（带 --real 时里面有
# 模型与数据库配置的副本，另有约 1.4 GB 的演练用变体）会留在临时目录里。作为子进程运行，退出码照样传出去。
docker run --rm \
  -e "BASE_REV=$BASE_REV" -e "NEXT_REV=$NEXT_REV" \
  -v "$DIST:/dist:ro" -v "$WORK/variants:/variants:ro" -v "$HERE:/tools:ro" ${SECRETS_MOUNT[@]+"${SECRETS_MOUNT[@]}"} \
  "$IMAGE" bash /tools/container_lifecycle.sh "$NAME.run" "$REAL"
