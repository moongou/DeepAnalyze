#!/usr/bin/env bash
# 重新生成依赖输入文件和两份带哈希的锁文件：
#   linux-aarch64-cp312.txt  安装包使用（glibc >= 2.28 的二进制 wheel）
#   macos-arm64-cp312.txt    本机测试环境使用
# 锁文件里的哈希与文件一一对应，换用其他镜像下载时同样适用。
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
DIR="$ROOT/packaging/mcp"
PYTHON_VERSION="${MCP_PYTHON_VERSION:-3.12}"
# 直连 PyPI 在部分网络下很慢；镜像上的文件与 PyPI 完全相同。
INDEX="${MCP_PYPI_INDEX:-https://mirrors.aliyun.com/pypi/simple/}"

command -v uv >/dev/null 2>&1 || { echo "需要 uv：https://docs.astral.sh/uv/" >&2; exit 1; }

python3 "$DIR/make_requirements_in.py" > "$DIR/requirements-mcp.in"
echo "已生成 $(basename "$DIR")/requirements-mcp.in"

resolve() {
  local output="$1" platform="$2"
  echo "解析 ${output}（python ${PYTHON_VERSION}, ${platform}）"
  uv pip compile "$DIR/requirements-mcp.in" \
    --python-version "$PYTHON_VERSION" \
    --python-platform "$platform" \
    --generate-hashes \
    --no-header \
    --custom-compile-command "bash packaging/mcp/lock.sh" \
    --default-index "$INDEX" \
    -o "$DIR/requirements/$output"
}

# 两个解析必须串行：并行的 uv 会争用同一个构建缓存锁。
resolve linux-aarch64-cp312.txt aarch64-manylinux_2_28
resolve macos-arm64-cp312.txt aarch64-apple-darwin
echo "完成：$(grep -c '^[a-zA-Z0-9].*==' "$DIR/requirements/linux-aarch64-cp312.txt") 个包（linux）"
