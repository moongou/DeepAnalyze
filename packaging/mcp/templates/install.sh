#!/usr/bin/env bash
# DeepAnalyze MCP 离线安装 / 升级脚本（随安装包分发，在解包目录中执行）。
#
# 用法：sudo bash install.sh [选项]        （非 root 用户不加 sudo，默认装到用户目录）
#   --prefix DIR          安装目录（root 默认 /opt/deepanalyze-mcp，否则 ~/deepanalyze-mcp）
#   --data-dir DIR        数据目录（root 默认 /var/lib/deepanalyze-mcp，否则 <安装目录>/data）
#   --port N              监听端口，默认 8300；之后可在管理页“服务设置”中修改
#   --host ADDR           监听地址，默认 0.0.0.0
#   --admin-port N        可选：把管理页单独放到此端口，主端口只保留 /mcp 与 /healthz
#   --public-base-url U   经反向代理或端口映射对外提供时填写的外部根地址
#   --owner NAME          内部配置归属账户，默认 mcp
#   --service-mode auto|systemd|launcher|container   服务托管方式（auto：root 且有 systemd 时用 systemd；
#                                                   container：构建镜像时使用，安装后不启动）
#   --service-user NAME   服务运行账户（systemd 托管或 container 模式），默认系统用户 deepanalyze-mcp
#   --no-autostart        注册 systemd 服务但不设为开机自启
#   --no-start            安装后不启动服务
#   --open-firewall       firewalld 运行时自动放行端口
#   --no-compile          跳过字节码预编译
#   --yes / -y            免确认
#   --force               同一版本已安装时覆盖安装
#
# 直接运行同一个安装包即为升级：新版本装入 releases/<版本>，升级后健康检查不通过会
# 自动回到上一版本。数据目录在升级、回滚之间保持不变；升级时未给出 --data-dir 就沿用上次的数据目录。
# 兼容 bash 3.2；除 tar 与 sha256sum/shasum 之一外不依赖系统命令，其余由随包解释器完成。
set -euo pipefail
umask 022

SERVICE_NAME="deepanalyze-mcp"
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
RELEASE="$HERE/release"

BOLD=""; RESET=""
if [ -t 1 ] && [ -z "${NO_COLOR:-}" ]; then BOLD=$'\033[1m'; RESET=$'\033[0m'; fi
info() { printf '%s\n' "${BOLD}==> $*${RESET}"; }
note() { printf '    %s\n' "$*"; }
warn() { printf '警告：%s\n' "$*" >&2; }
die() { printf '错误：%s\n' "$*" >&2; exit 1; }
usage() { sed -n '2,23p' "${BASH_SOURCE[0]}" | sed 's/^# \{0,1\}//'; }
is_root() { [ "$(id -u)" -eq 0 ]; }

# $1 小于 $2 时返回 0。
version_lt() {
  awk -v a="$1" -v b="$2" 'BEGIN {
    n = split(a, x, "."); m = split(b, y, ".")
    for (i = 1; i <= (n > m ? n : m); i++) {
      dx = (i in x) ? x[i] + 0 : 0; dy = (i in y) ? y[i] + 0 : 0
      if (dx != dy) exit (dx < dy ? 0 : 1)
    }
    exit 1
  }'
}

free_bytes() { df -Pk "$1" | awk 'NR == 2 { print $4 * 1024 }'; }
abs_path() {
  case "$1" in
    /*) printf '%s\n' "$1" ;;
    *) printf '%s/%s\n' "$(cd "$(dirname "$1")" && pwd)" "$(basename "$1")" ;;
  esac
}
# 路径会原样写进单引号包围的环境文件和解释器的 Python 配置数据，这些字符不能出现。
check_path() {
  case "$1" in
    *[[:space:]\'\"\\]*) die "路径不能包含空格、引号或反斜杠：$1" ;;
  esac
}
env_value() { sed -n "s/^$2='\(.*\)'$/\1/p" "$1" | head -n 1; }

BASE_LD_LIBRARY_PATH="${LD_LIBRARY_PATH:-}"
# 随包解释器与随包兼容库的位置随版本目录变化（解包目录 → 暂存目录 → 版本目录）。
use_runtime() {
  PY="$1/${PACKAGE_PYTHON:-runtime/bin/python3.12}"
  export LD_LIBRARY_PATH="$1/runtime/lib/compat${BASE_LD_LIBRARY_PATH:+:$BASE_LD_LIBRARY_PATH}"
}

# 清理函数必须以 0 结束：bash 3.2 在 set -e 下会用 EXIT 处理函数里最后一条命令的状态作为脚本退出码。
die_cleanup() { [ -z "${STAGING:-}" ] || rm -rf "$STAGING"; }
trap die_cleanup EXIT

# ---- 参数 ----

OPT_PREFIX="" OPT_DATA="" OPT_DATA_GIVEN=0 OPT_PORT="" OPT_HOST="" OPT_ADMIN_PORT="" OPT_PUBLIC_URL="" OPT_OWNER=""
OPT_SERVICE_USER="" OPT_SERVICE_MODE="auto" OPT_YES=0 OPT_FORCE=0 OPT_START=1 OPT_AUTOSTART=1
OPT_FIREWALL=0 OPT_COMPILE=1
while [ $# -gt 0 ]; do
  case "$1" in
    --prefix|--install-dir) OPT_PREFIX="$2"; shift 2 ;;
    --prefix=*|--install-dir=*) OPT_PREFIX="${1#*=}"; shift ;;
    --data-dir) OPT_DATA="$2"; OPT_DATA_GIVEN=1; shift 2 ;;
    --data-dir=*) OPT_DATA="${1#*=}"; OPT_DATA_GIVEN=1; shift ;;
    --port) OPT_PORT="$2"; shift 2 ;;
    --port=*) OPT_PORT="${1#*=}"; shift ;;
    --host) OPT_HOST="$2"; shift 2 ;;
    --host=*) OPT_HOST="${1#*=}"; shift ;;
    --admin-port) OPT_ADMIN_PORT="$2"; shift 2 ;;
    --admin-port=*) OPT_ADMIN_PORT="${1#*=}"; shift ;;
    --public-base-url) OPT_PUBLIC_URL="$2"; shift 2 ;;
    --public-base-url=*) OPT_PUBLIC_URL="${1#*=}"; shift ;;
    --owner) OPT_OWNER="$2"; shift 2 ;;
    --owner=*) OPT_OWNER="${1#*=}"; shift ;;
    --service-user) OPT_SERVICE_USER="$2"; shift 2 ;;
    --service-user=*) OPT_SERVICE_USER="${1#*=}"; shift ;;
    --service-mode) OPT_SERVICE_MODE="$2"; shift 2 ;;
    --service-mode=*) OPT_SERVICE_MODE="${1#*=}"; shift ;;
    --no-service) OPT_SERVICE_MODE="launcher"; shift ;;
    --no-autostart) OPT_AUTOSTART=0; shift ;;
    --no-start) OPT_START=0; shift ;;
    --open-firewall) OPT_FIREWALL=1; shift ;;
    --no-compile) OPT_COMPILE=0; shift ;;
    -y|--yes) OPT_YES=1; shift ;;
    --force) OPT_FORCE=1; shift ;;
    -h|--help) usage; exit 0 ;;
    *) printf '未知选项：%s\n\n' "$1" >&2; usage >&2; exit 64 ;;
  esac
done

# ---- 安装位置 ----

if is_root; then
  OPT_PREFIX="${OPT_PREFIX:-/opt/$SERVICE_NAME}"
  DEFAULT_DATA="/var/lib/$SERVICE_NAME"
else
  OPT_PREFIX="${OPT_PREFIX:-$HOME/$SERVICE_NAME}"
  DEFAULT_DATA="$OPT_PREFIX/data"
fi
check_path "$OPT_PREFIX"
if ! mkdir -p "$(dirname "$OPT_PREFIX")" 2>/dev/null || ! mkdir -p "$OPT_PREFIX" 2>/dev/null; then
  die "无法创建安装目录 ${OPT_PREFIX}：请用 root 身份运行，或用 --prefix 指定有写权限的目录（例如 --prefix \$HOME/${SERVICE_NAME}）。"
fi
INSTALL_ROOT="$(cd "$OPT_PREFIX" && pwd)"

# 已有安装即升级：未显式给出 --data-dir 时沿用上次记录的数据目录，
# 直接运行新安装包不会把服务指到一个空的数据目录。
# （.run 自解压会先在 releases/.unpack 下展开，点开头的目录不算已安装的版本。）
installed_release_exists() {
  local dir
  for dir in "$1"/releases/*/; do
    [ -d "$dir" ] && return 0
  done
  return 1
}
ENV_FILE="$INSTALL_ROOT/etc/$SERVICE_NAME.env"
PREVIOUS_DATA_DIR="" PREVIOUS_MODE="" UPGRADE=0
if [ -f "$ENV_FILE" ]; then
  UPGRADE=1
  PREVIOUS_DATA_DIR="$(env_value "$ENV_FILE" DEEPANALYZE_DATA_DIR)"
  PREVIOUS_MODE="$(env_value "$ENV_FILE" DEEPANALYZE_SERVICE_MODE)"
  if [ "$OPT_DATA_GIVEN" != 1 ] && [ -n "$PREVIOUS_DATA_DIR" ]; then
    OPT_DATA="$PREVIOUS_DATA_DIR"
  fi
elif [ -L "$INSTALL_ROOT/current" ] || installed_release_exists "$INSTALL_ROOT"; then
  UPGRADE=1
  warn "安装目录 $INSTALL_ROOT 已有版本，但缺少 ${ENV_FILE}：无法获知上次的数据目录，本次使用给出的 --data-dir（未给出则为默认目录）。"
fi
OPT_DATA="${OPT_DATA:-$DEFAULT_DATA}"
check_path "$OPT_DATA"
mkdir -p "$(dirname "$OPT_DATA")" 2>/dev/null || die "无法创建数据目录的上级目录：$(dirname "$OPT_DATA")"
DATA_DIR="$(abs_path "$OPT_DATA")"
case "$DATA_DIR" in
  "$INSTALL_ROOT"/*) LINK_RELATIVE=1 ;;
  *) LINK_RELATIVE=0 ;;
esac

# ---- 包内容 ----

[ -d "$RELEASE" ] && [ -f "$HERE/package.env" ] || die "安装包内容不完整：未找到 release/ 或 package.env。"
# 构建时生成的 KEY=VALUE（版本、架构、glibc 下限等）。
# shellcheck disable=SC1091
. "$HERE/package.env"
use_runtime "$RELEASE"
LAUNCHER="$INSTALL_ROOT/bin/$SERVICE_NAME"
UNIT="/etc/systemd/system/$SERVICE_NAME.service"

info "DeepAnalyze MCP ${PACKAGE_VERSION}（${PACKAGE_PLATFORM}）"
[ "$UPGRADE" = 1 ] && note "检测到已有安装，本次为升级：安装目录 ${INSTALL_ROOT}，数据目录 $DATA_DIR"
if [ "$OPT_DATA_GIVEN" = 1 ] && [ "$UPGRADE" = 1 ] && [ "$DATA_DIR" != "$PREVIOUS_DATA_DIR" ]; then
  warn "本次指定的数据目录（${DATA_DIR}）与上次安装（${PREVIOUS_DATA_DIR}）不同：新版本将使用新目录，原有数据不会被自动迁移。"
fi
# 本服务的数据目录：带安装器写的标记文件，或已有服务设置（复制数据目录时漏掉隐藏文件的情况）。
looks_like_data_dir() { [ -e "$1/.deepanalyze-mcp-data" ] || [ -f "$1/service/settings.json" ]; }
if [ "$DATA_DIR" != "$PREVIOUS_DATA_DIR" ] && [ -n "$(ls -A "$DATA_DIR" 2>/dev/null)" ] && ! looks_like_data_dir "$DATA_DIR"; then
  die "数据目录 $DATA_DIR 已存在且不是本服务的数据目录（非空且没有标记文件），为避免混淆请换一个目录。"
fi

# ---- 环境检查（在任何修改之前完成）----

info "环境检查"
ARCH="$(uname -m)"
case "$ARCH" in
  aarch64|arm64) ;;
  *) die "本安装包只适用于 arm64（aarch64）系统，当前系统架构为 ${ARCH}。" ;;
esac
LIBC="$(getconf GNU_LIBC_VERSION 2>/dev/null || true)"
if [ -n "$LIBC" ]; then
  LIBC_VERSION="${LIBC##* }"
  if version_lt "$LIBC_VERSION" "$PACKAGE_GLIBC_MIN"; then
    die "系统 glibc 版本为 ${LIBC_VERSION}，低于安装包要求的 ${PACKAGE_GLIBC_MIN}。"
  fi
  note "系统架构 ${ARCH}，glibc ${LIBC_VERSION}（安装包要求 ≥ ${PACKAGE_GLIBC_MIN}）"
else
  note "系统架构 $ARCH"
fi
# 本脚本自身不调用 tar（解包由 .run 的自解压头部或使用者完成）；容器模式下安装包由 Docker 解开，镜像里可以没有 tar。
if [ "$OPT_SERVICE_MODE" != container ]; then
  for command in tar; do
    command -v "$command" >/dev/null 2>&1 || die "系统缺少命令：$command"
  done
fi

NEED_ROOT_BYTES=$((PACKAGE_SIZE_BYTES + PACKAGE_SIZE_BYTES / 8))
HAVE_ROOT_BYTES="$(free_bytes "$INSTALL_ROOT")"
if [ "$HAVE_ROOT_BYTES" -lt "$NEED_ROOT_BYTES" ]; then
  die "安装目录所在文件系统空间不足：需要约 $((NEED_ROOT_BYTES / 1048576)) MB，当前可用 $((HAVE_ROOT_BYTES / 1048576)) MB。"
fi

info "校验安装包完整性"
if command -v sha256sum >/dev/null 2>&1; then
  (cd "$HERE" && sha256sum --quiet -c SHA256SUMS) || die "安装包校验失败：文件缺失或已被改动，请重新获取安装包。"
elif command -v shasum >/dev/null 2>&1; then
  (cd "$HERE" && shasum -a 256 -c SHA256SUMS >/dev/null) || die "安装包校验失败：文件缺失或已被改动，请重新获取安装包。"
else
  "$PY" -I -B "$HERE/install_helper.py" verify "$HERE" || die "安装包校验失败：文件缺失或已被改动，请重新获取安装包。"
fi

info "解释器自检"
"$PY" -I -B "$HERE/install_helper.py" smoke full || die "随包解释器无法在本机运行（见上方原因）。安装未做任何修改。"
[ -x "$PY" ] || die "随包解释器不可执行：$PY"

# 服务托管方式
if [ "$OPT_SERVICE_MODE" = auto ]; then
  if is_root && command -v systemctl >/dev/null 2>&1 && [ -d /run/systemd/system ]; then
    MODE=systemd
  else
    MODE=launcher
  fi
elif [ "$OPT_SERVICE_MODE" = systemd ]; then
  is_root || die "systemd 托管需要 root 身份；非 root 安装请使用 --service-mode launcher（默认）。"
  command -v systemctl >/dev/null 2>&1 || die "系统没有 systemctl，无法使用 systemd 托管。"
  MODE=systemd
elif [ "$OPT_SERVICE_MODE" = launcher ]; then
  MODE=launcher
elif [ "$OPT_SERVICE_MODE" = container ]; then
  # 镜像构建专用：只安装，不注册托管，也不在构建期间启动。
  is_root || die "container 模式用于构建镜像，需要 root 身份。"
  MODE=container
  if [ "$OPT_START" = 1 ]; then
    OPT_START=0
    note "container 模式：构建镜像期间不启动服务，容器启动时由入口（deepanalyze-mcp serve）运行。"
  fi
else
  die "未知的 --service-mode：${OPT_SERVICE_MODE}（可选 auto、systemd、launcher、container）。"
fi
SERVICE_USER="${OPT_SERVICE_USER:-$SERVICE_NAME}"
if [ "$MODE" = launcher ]; then
  if [ -n "$OPT_SERVICE_USER" ]; then warn "--service-user 仅在 systemd 托管或 container 模式下生效，已忽略。"; fi
  SERVICE_USER="$(id -un)"
fi
# systemd 托管与 container 模式下服务以 root 以外的专用账户运行；launcher 模式以执行安装的用户运行。
uses_service_user() { [ "$MODE" != launcher ] && [ "$SERVICE_USER" != root ]; }

TARGET_DIR="$INSTALL_ROOT/releases/$PACKAGE_VERSION"
if [ -e "$TARGET_DIR" ] && [ "$OPT_FORCE" != 1 ]; then
  die "版本 $PACKAGE_VERSION 已安装在 ${TARGET_DIR}。如需切换到该版本请执行 $LAUNCHER rollback；如需覆盖安装请加 --force。"
fi

# 展示用的端口：命令行给出的，或数据目录里已保存的，或默认值。
helper() { "$PY" -I -B "$HERE/install_helper.py" "$@"; }
WANT_PORT="$OPT_PORT"
if [ -z "$WANT_PORT" ] && [ -f "$DATA_DIR/service/settings.json" ]; then
  WANT_PORT="$(DEEPANALYZE_MCP_DATA_DIR="$DATA_DIR" helper settings port)"
  case "$WANT_PORT" in ''|null) WANT_PORT="" ;; esac
fi
WANT_PORT="${WANT_PORT:-8300}"

if [ "$OPT_YES" != 1 ] && [ -t 0 ]; then
  printf '\n安装计划：\n'
  note "版本：$PACKAGE_VERSION"
  note "安装目录：$INSTALL_ROOT"
  note "数据目录：$DATA_DIR"
  note "服务托管：$(
    if [ "$MODE" = systemd ]; then echo "systemd（${SERVICE_USER}）"
    elif [ "$MODE" = container ]; then echo "container（${SERVICE_USER}，构建镜像）"
    else echo "后台监督进程（$(id -un)）"; fi)"
  note "监听端口：$WANT_PORT${OPT_ADMIN_PORT:+（管理端口 ${OPT_ADMIN_PORT}）}"
  [ "$OPT_START" = 1 ] || note "安装后不启动服务"
  printf '\n是否继续？[Y/n] '
  read -r answer || exit 1
  case "$answer" in n|N|no|NO) echo "已取消。"; exit 0 ;; esac
fi

# ---- 停止旧服务 ----

if [ "$UPGRADE" = 1 ] && [ -x "$LAUNCHER" ]; then
  info "停止当前服务"
  "$LAUNCHER" stop || warn "旧服务未能正常停止，继续安装；启动新版本前会再次确认端口。"
fi

# ---- 数据目录与运行账户 ----

info "准备数据目录 $DATA_DIR"
mkdir -p "$DATA_DIR"
chmod 700 "$DATA_DIR"
# 标记文件（名字与 mcp_service/layout.py 的 MARKER_NAME 一致）：卸载时只删除带标记的数据目录。
if [ ! -e "$DATA_DIR/.deepanalyze-mcp-data" ]; then
  printf 'deepanalyze-mcp data directory\n' > "$DATA_DIR/.deepanalyze-mcp-data"
fi
if uses_service_user && ! id -u "$SERVICE_USER" >/dev/null 2>&1; then
  # 精简的基础镜像里没有 useradd：账户须已存在（镜像构建时直接写入账户文件）。
  command -v useradd >/dev/null 2>&1 \
    || die "系统没有 useradd，无法创建服务账户 ${SERVICE_USER}：请先创建该账户再安装。"
  NOLOGIN="/usr/sbin/nologin"
  for candidate in /sbin/nologin /usr/sbin/nologin /bin/false; do
    if [ -x "$candidate" ]; then NOLOGIN="$candidate"; break; fi
  done
  useradd --system --no-create-home --home-dir "$DATA_DIR" --shell "$NOLOGIN" "$SERVICE_USER" \
    || die "无法创建系统用户 ${SERVICE_USER}。"
  note "已创建系统用户 $SERVICE_USER"
fi

if [ "$UPGRADE" = 1 ]; then
  STAMP="$(date '+%Y%m%d-%H%M%S')"
  BACKUP_DIR="$DATA_DIR/service/backups/pre-upgrade-$STAMP"
  mkdir -p "$BACKUP_DIR" && chmod 700 "$BACKUP_DIR"
  for name in settings.json tokens.json admin.json; do
    [ -f "$DATA_DIR/service/$name" ] && cp -p "$DATA_DIR/service/$name" "$BACKUP_DIR/" && chmod 600 "$BACKUP_DIR/$name"
  done
fi

# ---- 写入服务设置 ----

CONFIG_ARGS=()
[ -n "$OPT_HOST" ] && CONFIG_ARGS+=(--host "$OPT_HOST")
[ -n "$OPT_PORT" ] && CONFIG_ARGS+=(--port "$OPT_PORT")
[ -n "$OPT_ADMIN_PORT" ] && CONFIG_ARGS+=(--admin-port "$OPT_ADMIN_PORT")
[ -n "$OPT_PUBLIC_URL" ] && CONFIG_ARGS+=(--public-base-url "$OPT_PUBLIC_URL")
[ -n "$OPT_OWNER" ] && CONFIG_ARGS+=(--owner "$OPT_OWNER")
(cd "$RELEASE" && "$PY" -m mcp_service.cli configure --data-dir "$DATA_DIR" ${CONFIG_ARGS[@]+"${CONFIG_ARGS[@]}"}) >/dev/null
SETTINGS_JSON="$(DEEPANALYZE_MCP_DATA_DIR="$DATA_DIR" helper settings host port admin_port)"
PORT_LIST="$(printf '%s' "$SETTINGS_JSON" | "$PY" -I -c 'import json,sys; s=json.load(sys.stdin); print(s.get("host") or "0.0.0.0", s["port"], s.get("admin_port") or "")')"
# shellcheck disable=SC2086
if ! helper port-free $PORT_LIST; then
  if [ "$OPT_START" = 1 ]; then
    die "端口被占用（见上方端口与原因），服务无法启动。请释放端口后重试，或用 --port 指定其他端口。安装未完成，未启动服务。"
  fi
  warn "端口被占用（见上方原因）；本次不启动服务，启动前请先处理。"
fi

# ---- 装入新版本 ----

info "装入版本 $PACKAGE_VERSION"
mkdir -p "$INSTALL_ROOT/releases" "$INSTALL_ROOT/bin" "$INSTALL_ROOT/etc"
[ -e "$TARGET_DIR" ] && rm -rf "$TARGET_DIR"
STAGING="$INSTALL_ROOT/releases/.staging-$$"
rm -rf "$STAGING"
# 同一文件系统时直接移动，避免再拷贝一遍全部依赖。
if [ "$(df -Pk "$HERE" | awk 'NR == 2 { print $1 }')" = "$(df -Pk "$INSTALL_ROOT/releases" | awk 'NR == 2 { print $1 }')" ]; then
  mv "$RELEASE" "$STAGING"
else
  cp -a "$RELEASE" "$STAGING"
fi
# 此后解释器位于暂存目录内。
use_runtime "$STAGING"
# 代码目录对所有用户可读、仅属主可写；在建立数据链接之前做，递归 chmod 不会碰到数据目录。
chmod -R u+rwX,go+rX-w "$STAGING"

info "校正解释器的路径配置"
# 独立解释器在构建机上安装时把当时的安装前缀写进了 sysconfig 数据（build_time_vars 的 prefix）。
# 把它换成版本目录下的真实路径（移动之后的位置），sysconfig.get_config_var("LIBDIR") 等取值才与安装位置一致。
# 文件此刻还在暂存目录里：在暂存目录中查找，写入的是移动后的路径。
"$PY" -I -B - "$STAGING/runtime" "$TARGET_DIR/runtime" <<'PYEOF' || die "无法校正解释器的路径配置。"
import ast
import sys
from pathlib import Path

source_root, runtime = Path(sys.argv[1]), Path(sys.argv[2]).resolve()
changed = 0
for data in source_root.glob("lib/python3.*/_sysconfigdata__*.py"):
    text = data.read_text(encoding="utf-8")
    previous = ""
    for node in ast.parse(text).body:
        if isinstance(node, ast.Assign) and isinstance(node.value, ast.Dict):
            values = ast.literal_eval(node.value)
            previous = str(values.get("prefix") or "")
    if previous and previous != str(runtime) and previous in text:
        data.write_text(text.replace(previous, str(runtime)), encoding="utf-8")
        changed += 1
print(f"    已校正 {changed} 个 sysconfig 数据文件")
PYEOF

info "建立到数据目录的链接"
(cd "$STAGING" && "$PY" -m mcp_service.cli relink --app-dir "$STAGING/demo/chat" --data-dir "$DATA_DIR" $([ "$LINK_RELATIVE" = 1 ] && echo --relative)) \
  || die "无法建立数据目录链接。"

if [ "$OPT_COMPILE" = 1 ]; then
  info "预编译字节码（首次启动会明显加快，约需 1–3 分钟）"
  # 第三方包里有带无效转义的文档字符串，预编译会刷出大量 SyntaxWarning；它们不是错误，不显示。
  PYTHONWARNINGS=ignore "$PY" -m compileall -q -j 0 "$STAGING/runtime" "$STAGING/mcp_service" "$STAGING/demo" "$STAGING/API" \
    || warn "部分文件未能预编译：不影响功能，首次运行时会稍慢。"
fi

if is_root; then
  chown -R root:root "$STAGING"
fi

mv "$STAGING" "$TARGET_DIR"
STAGING=""
use_runtime "$TARGET_DIR"

# ---- 切换版本链接 ----

OLD_CURRENT=""
if [ -L "$INSTALL_ROOT/current" ]; then
  OLD_CURRENT="$(readlink "$INSTALL_ROOT/current")"
fi
# 重装当前版本（--force 修复安装）时保留已有的 previous：回滚目标不应因修复安装而丢失。
rm -f "$INSTALL_ROOT/current"
if [ -n "$OLD_CURRENT" ] && [ "$OLD_CURRENT" != "releases/$PACKAGE_VERSION" ] && [ -d "$INSTALL_ROOT/$OLD_CURRENT" ]; then
  rm -f "$INSTALL_ROOT/previous"
  ln -s "$OLD_CURRENT" "$INSTALL_ROOT/previous"
fi
ln -s "releases/$PACKAGE_VERSION" "$INSTALL_ROOT/current"

# ---- 管理命令与环境文件 ----

install -m 755 "$HERE/$SERVICE_NAME.sh" "$LAUNCHER"
install -m 644 "$HERE/install_helper.py" "$INSTALL_ROOT/bin/$SERVICE_NAME-helper.py"
cat > "$ENV_FILE" <<EOF
DEEPANALYZE_DATA_DIR='$DATA_DIR'
DEEPANALYZE_SERVICE_MODE='$MODE'
DEEPANALYZE_SERVICE_USER='$SERVICE_USER'
DEEPANALYZE_UNIT='$UNIT'
EOF
chmod 644 "$ENV_FILE"
if is_root && { [ -d /usr/local/bin ] || mkdir -p /usr/local/bin 2>/dev/null; }; then
  ln -sf "$LAUNCHER" "/usr/local/bin/$SERVICE_NAME"
fi

# ---- systemd ----

if [ "$MODE" = systemd ]; then
  info "注册 systemd 服务"
  sed -e "s|@ROOT@|$INSTALL_ROOT|g" -e "s|@USER@|$SERVICE_USER|g" -e "s|@NAME@|$SERVICE_NAME|g" \
    "$HERE/$SERVICE_NAME.service" > "$UNIT"
  chmod 644 "$UNIT"
  systemctl daemon-reload
  if [ "$OPT_AUTOSTART" = 1 ]; then
    systemctl enable "$SERVICE_NAME" >/dev/null 2>&1 || warn "设置开机自启失败，请手动执行：systemctl enable $SERVICE_NAME"
    note "已设为开机自启"
  fi
elif [ "$PREVIOUS_MODE" = systemd ] && [ -f "$UNIT" ] && is_root; then
  systemctl disable "$SERVICE_NAME" >/dev/null 2>&1 || true
  rm -f "$UNIT"
  systemctl daemon-reload
  note "已移除原 systemd 单元，改为后台监督进程托管"
fi

# 数据目录由服务账户持有。
if uses_service_user; then
  chown -R "$SERVICE_USER:" "$DATA_DIR"
fi

# ---- 启动与验收 ----

STARTED=0
if [ "$OPT_START" = 1 ]; then
  info "启动服务"
  if "$LAUNCHER" start; then
    STARTED=1
  elif [ "$UPGRADE" = 1 ] && [ -n "$OLD_CURRENT" ] && [ -d "$INSTALL_ROOT/$OLD_CURRENT" ]; then
    warn "新版本未能通过健康检查，正在回到上一版本。"
    "$LAUNCHER" stop >/dev/null 2>&1 || true
    # 失败的版本留在 releases/ 供排查，但不作为回滚目标：previous 仍是原先的上一版本。
    rm -f "$INSTALL_ROOT/current"
    ln -s "$OLD_CURRENT" "$INSTALL_ROOT/current"
    if "$LAUNCHER" start; then
      die "升级失败，已回滚到 $(basename "$OLD_CURRENT") 并恢复服务。新版本保留在 $TARGET_DIR 供排查，日志：$DATA_DIR/logs/mcp-service.log。"
    fi
    die "升级失败，且上一版本也未能启动。请查看日志：$DATA_DIR/logs/mcp-service.log（可用 $LAUNCHER status / logs 排查）。"
  else
    die "服务启动失败，请查看日志：$DATA_DIR/logs/mcp-service.log 与 $DATA_DIR/logs/launcher.log。"
  fi
fi

# ---- 防火墙与安全提示（容器里没有主机防火墙，端口放行由 Docker 负责）----

if [ "$MODE" != container ]; then
  if command -v firewall-cmd >/dev/null 2>&1 && firewall-cmd --state >/dev/null 2>&1; then
    FW_PORTS="$(printf '%s' "$SETTINGS_JSON" | "$PY" -I -c 'import json,sys; s=json.load(sys.stdin); print(" ".join(str(p) for p in (s["port"], s.get("admin_port")) if p))')"
    if [ "$OPT_FIREWALL" = 1 ] && is_root; then
      for port in $FW_PORTS; do firewall-cmd --permanent --add-port="$port/tcp" >/dev/null 2>&1 || warn "firewalld 放行 $port/tcp 失败"; done
      firewall-cmd --reload >/dev/null 2>&1 || warn "firewall-cmd --reload 失败"
      note "已在 firewalld 放行：$FW_PORTS/tcp"
    else
      note "检测到 firewalld 正在运行。如需从其他机器访问，请放行端口（或重新运行安装包并加 --open-firewall）："
      note "    firewall-cmd --permanent $(for port in $FW_PORTS; do printf -- '--add-port=%s/tcp ' "$port"; done)&& firewall-cmd --reload"
    fi
  fi
  if command -v getenforce >/dev/null 2>&1 && [ "$(getenforce 2>/dev/null)" = Enforcing ]; then
    note "SELinux 处于 Enforcing：本服务以普通 systemd 服务身份运行；若站点有额外的自定义策略限制，请按策略放行端口与数据目录。"
  fi
fi

# ---- 完成 ----

if [ "$MODE" = container ]; then
  FINAL_PORT="$(DEEPANALYZE_MCP_DATA_DIR="$DATA_DIR" helper settings port)"
  info "安装完成（container 模式）"
  note "版本：${PACKAGE_VERSION}（安装目录 ${INSTALL_ROOT}）"
  note "数据目录：${DATA_DIR}（容器启动时由挂入的数据卷提供）"
  note "容器内监听：${FINAL_PORT}（可用环境变量 DEEPANALYZE_MCP_PORT 覆盖；对外的端口与地址由 docker run 的 -p 决定）"
  note "入口：$LAUNCHER serve（容器的 1 号进程，以 ${SERVICE_USER} 运行）"
  exit 0
fi

ADDRESSES="$(hostname -I 2>/dev/null || true)"
[ -z "$ADDRESSES" ] && ADDRESSES="$(hostname 2>/dev/null || echo 本机地址)"
FINAL_SETTINGS="$(DEEPANALYZE_MCP_DATA_DIR="$DATA_DIR" helper settings host port admin_port)"
FINAL_PORT="$(printf '%s' "$FINAL_SETTINGS" | "$PY" -I -c 'import json,sys; print(json.load(sys.stdin)["port"])')"
FINAL_ADMIN="$(printf '%s' "$FINAL_SETTINGS" | "$PY" -I -c 'import json,sys; print(json.load(sys.stdin).get("admin_port") or "")')"
info "安装完成"
note "版本：${PACKAGE_VERSION}（安装目录 ${INSTALL_ROOT}）"
note "数据目录：${DATA_DIR}（配置、令牌、工作区与报告都在这里）"
[ "$STARTED" = 1 ] && note "服务状态：已启动并通过健康检查" || note "服务状态：未启动（--no-start），请执行 $LAUNCHER start"
note "管理页：$(for ip in $ADDRESSES; do printf 'http://%s:%s/  ' "$ip" "$FINAL_PORT"; done)"
[ -n "$FINAL_ADMIN" ] && note "独立管理端口：${FINAL_ADMIN}（主端口 $FINAL_PORT 只提供 /mcp 与 /healthz）"
note "MCP 端点：$(for ip in $ADDRESSES; do printf 'http://%s:%s/mcp  ' "$ip" "$FINAL_PORT"; done)（Streamable HTTP，请求头 Authorization: Bearer <令牌>）"
note "管理命令：$LAUNCHER status|start|stop|restart|logs|doctor|configure|token|smoke|versions|rollback|uninstall"
if [ "$STARTED" = 1 ] && [ ! -f "$DATA_DIR/service/admin.json" ]; then
  SETUP_TOKEN="$(DEEPANALYZE_MCP_DATA_DIR="$DATA_DIR" helper setup-token)"
  if [ -n "$SETUP_TOKEN" ]; then
    note "一次性设置令牌（设置管理员口令前有效；同一令牌也保存在 $DATA_DIR/service/setup.token 文件的 token 字段）：$SETUP_TOKEN"
  fi
fi
note "忘记口令时可执行 $LAUNCHER reset-admin --yes 重新生成一次性设置令牌"
printf '\n下一步：登录管理页 → 配置内网大模型 → 配置 MaxCompute 数据源并做连通测试 → 创建访问令牌 → 在“MCP 测试台”发起一次分析。\n'
