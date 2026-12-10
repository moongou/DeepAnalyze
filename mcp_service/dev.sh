#!/usr/bin/env bash
# 本机开发与测试：把代码按安装后的形态放到 exports/mcp/dev-release，链接到独立的
# 数据目录，然后启动服务。不改动源码目录，也不触碰 demo/chat 下现有的数据。
#
#   bash mcp_service/dev.sh                          # 全新数据目录，默认端口 8300
#   bash mcp_service/dev.sh --port 8400              # 透传给 python -m mcp_service 的参数
#   bash mcp_service/dev.sh --without-agent          # 不加载应用后端，只调试协议与管理页
#
# 复用现有本机数据（例如沿用 rfg 账户已保存的模型和数据源配置）：
#   bash mcp_service/dev.sh --data-dir <仓库>/demo/chat --owner rfg
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
RELEASE="$ROOT/exports/mcp/dev-release"
DEFAULT_DATA="$ROOT/exports/mcp/dev-data"
VENV="${DEEPANALYZE_MCP_VENV:-$ROOT/.venv-mcp}"

if [ ! -x "$VENV/bin/python" ]; then
  echo "未找到测试环境 ${VENV}。创建方法：" >&2
  echo "  uv venv --python 3.12 $ROOT/.venv-mcp" >&2
  echo "  uv pip install --python $ROOT/.venv-mcp/bin/python --require-hashes \\" >&2
  echo "      -r $ROOT/packaging/mcp/requirements/macos-arm64-cp312.txt" >&2
  exit 1
fi

DATA_DIR="$DEFAULT_DATA"
ARGS=()
while [ $# -gt 0 ]; do
  case "$1" in
    --data-dir) DATA_DIR="$2"; shift 2 ;;
    *) ARGS+=("$1"); shift ;;
  esac
done

PYTHONPATH="$ROOT" "$VENV/bin/python" "$ROOT/packaging/mcp/stage.py" \
  --dest "$RELEASE" --data-dir "$DATA_DIR" --mode symlink

cd "$RELEASE"
# bash 3.2 在 set -u 下把空数组视为未定义，使用带条件展开的写法。
exec env DEEPANALYZE_MCP_DATA_DIR="$DATA_DIR" "$VENV/bin/python" -m mcp_service ${ARGS[@]+"${ARGS[@]}"}
