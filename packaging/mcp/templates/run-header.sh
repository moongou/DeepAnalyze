#!/bin/bash
# DeepAnalyze MCP @PACKAGE_VERSION@ 离线安装包（@PACKAGE_PLATFORM@，自解压，仅依赖 bash 与 tar）
#
# 用法：
#   sudo bash deepanalyze-mcp-...run [选项]        安装或升级（非 root 用户不加 sudo）
#   bash deepanalyze-mcp-...run --help             查看全部安装选项（端口、数据目录等）
#   bash deepanalyze-mcp-...run --info             查看包信息
#   bash deepanalyze-mcp-...run --check            校验安装包完整性，不安装
#   bash deepanalyze-mcp-...run --extract DIR      只解包到 DIR
#
# 常用选项：--port 8300  --data-dir /var/lib/deepanalyze-mcp  --prefix /opt/deepanalyze-mcp
# 同一个安装包直接重复运行即为升级；升级后健康检查不通过会自动回到上一版本。
set -euo pipefail

PACKAGE_VERSION='@PACKAGE_VERSION@'
PACKAGE_PLATFORM='@PACKAGE_PLATFORM@'
PACKAGE_BUILT='@PACKAGE_BUILT@'
PACKAGE_SHA256='@PAYLOAD_SHA256@'
PAYLOAD_BYTES='@PAYLOAD_BYTES@'
MARKER='__DEEPANALYZE_MCP_PAYLOAD_BELOW__'

self="$(readlink -f "$0" 2>/dev/null || echo "$0")"

usage() { sed -n '2,12p' "$self" | sed 's/^# \{0,1\}//'; }
die() { printf '错误：%s\n' "$*" >&2; exit 1; }
payload_start() {
  local line
  line="$(awk -v marker="$MARKER" '$0 == marker { print NR; exit }' "$self")"
  [ -n "$line" ] || die "安装包损坏：找不到数据起始标记，请重新获取安装包。"
  printf '%s\n' "$((line + 1))"
}
digest_tool() {
  if command -v sha256sum >/dev/null 2>&1; then printf 'sha256sum'; elif command -v shasum >/dev/null 2>&1; then printf 'shasum -a 256'; fi
}

orig_args=("$@")
mode=install
prefix_arg="" temp_root="${TMPDIR:-/tmp}" extract_only=""
while [ $# -gt 0 ]; do
  case "$1" in
    -h|--help) usage; exit 0 ;;
    --info) mode=info ;;
    --check|--verify) mode=check ;;
    --extract) extract_only="${2:-}"; [ -n "$extract_only" ] || die "--extract 需要目录参数"; shift ;;
    --extract=*) extract_only="${1#*=}" ;;
    --temp-dir) temp_root="${2:-}"; [ -n "$temp_root" ] || die "--temp-dir 需要目录参数"; shift ;;
    --temp-dir=*) temp_root="${1#*=}" ;;
    --prefix|--install-dir) prefix_arg="${2:-}"; [ -n "$prefix_arg" ] || die "$1 需要目录参数"; shift ;;
    --prefix=*|--install-dir=*) prefix_arg="${1#*=}" ;;
  esac
  shift
done

case "$mode" in
  info)
    printf 'DeepAnalyze MCP %s\n  平台：%s\n  构建时间：%s\n  压缩数据：%s MB\n  数据摘要：sha256 %s\n' \
      "$PACKAGE_VERSION" "$PACKAGE_PLATFORM" "$PACKAGE_BUILT" "$((PAYLOAD_BYTES / 1048576))" "$PACKAGE_SHA256"
    exit 0 ;;
  check)
    tool="$(digest_tool)"
    [ -n "$tool" ] || die "系统缺少 sha256sum 或 shasum，无法校验。"
    actual="$(tail -n +"$(payload_start)" "$self" | $tool | awk '{ print $1 }')"
    if [ "$actual" = "$PACKAGE_SHA256" ]; then echo "安装包完整（sha256 校验通过）"; exit 0; fi
    die "安装包不完整或已被改动：请重新拷贝后再试。"
    ;;
esac

# 解包位置：优先放在安装目录所在的文件系统，安装时即可直接移动而无需再拷贝一份依赖。
[ -n "$prefix_arg" ] || { if [ "$(id -u)" -eq 0 ]; then prefix_arg="/opt/deepanalyze-mcp"; else prefix_arg="$HOME/deepanalyze-mcp"; fi; }
if [ -z "$extract_only" ]; then
  if mkdir -p "$prefix_arg/releases/.unpack" 2>/dev/null; then
    work="$(mktemp -d "$prefix_arg/releases/.unpack/XXXXXX")"
    rmdir "$prefix_arg/releases/.unpack" 2>/dev/null || true
  else
    mkdir -p "$temp_root" || die "无法创建临时目录：${temp_root}（可用 --temp-dir 指定其他位置）"
    work="$(mktemp -d "$temp_root/deepanalyze-mcp-XXXXXX")"
  fi
else
  mkdir -p "$extract_only" || die "无法创建目录：$extract_only"
  work="$(mktemp -d "$extract_only/XXXXXX")"
fi
keep=0
cleanup() { [ "$keep" = 1 ] || rm -rf "$work"; }
trap cleanup EXIT

echo "正在解包（约 $((PAYLOAD_BYTES / 1048576)) MB 压缩数据）…"
start="$(payload_start)"
# 非 root 解包时不保留归档内的 root 属主。
owner_flag=""
[ "$(id -u)" -eq 0 ] || owner_flag="--no-same-owner"
tail -n +"$start" "$self" | tar -xzf - -C "$work" $owner_flag || die "解包失败：安装包不完整或磁盘空间不足（可用 --check 校验安装包）。"
chmod -R u+rwX,go+rX "$work" 2>/dev/null || true
# 归档内有一层以包名命名的顶层目录：以 install.sh 所在位置为准（只用 shell 通配，不依赖 find）。
payload_dir=""
for candidate in "$work"/*/install.sh "$work"/install.sh; do
  if [ -f "$candidate" ]; then payload_dir="${candidate%/install.sh}"; break; fi
done
[ -n "$payload_dir" ] || die "解包结果不完整：找不到 install.sh（可用 --check 校验安装包）。"

if [ -n "$extract_only" ]; then
  keep=1
  echo "已解包到：$payload_dir"
  echo "安装：bash $payload_dir/install.sh [选项]"
  exit 0
fi

# 把原始参数原样交给安装脚本。必须显式退出：本文件在下一行就是数据起始标记，
# 不退出的话 bash 会接着把标记行当成命令执行，安装成功时退出码反而变成 127。
bash "$payload_dir/install.sh" ${orig_args[@]+"${orig_args[@]}"}
exit $?
