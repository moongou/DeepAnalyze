#!/usr/bin/env bash
# DeepAnalyze MCP 管理命令（安装时复制到 <安装目录>/bin/deepanalyze-mcp）。
#
#   deepanalyze-mcp status|start|stop|restart|logs|doctor|configure|token|smoke|
#                     reset-admin|versions|rollback|uninstall|python|run|serve|setup-token
#
# systemd 模式下服务由 systemd 拉起（root）；launcher 模式下由本脚本的监督进程
# 在后台运行并负责异常退出后自动重启（非 root 或未注册 systemd 时）。
# container 模式（镜像）下 serve 作为容器的 1 号进程在前台监督运行，启停交给 Docker。
# 兼容 bash 3.2，不依赖 jq、curl 等外部工具，统一使用随包解释器。
set -uo pipefail
umask 027

SERVICE_NAME="deepanalyze-mcp"
# 通常经 /usr/local/bin 的链接调用：先解析到真实位置，才能找到安装目录。
SOURCE="${BASH_SOURCE[0]}"
while [ -L "$SOURCE" ]; do
  LINK_TARGET="$(readlink "$SOURCE")"
  case "$LINK_TARGET" in
    /*) SOURCE="$LINK_TARGET" ;;
    *) SOURCE="$(cd "$(dirname "$SOURCE")" && pwd)/$LINK_TARGET" ;;
  esac
done
SELF="$(cd "$(dirname "$SOURCE")" && pwd)/$(basename "$SOURCE")"
ROOT="$(cd "$(dirname "$SELF")/.." && pwd)"
CURRENT="$ROOT/current"
ENV_FILE="$ROOT/etc/$SERVICE_NAME.env"
HELPER="$ROOT/bin/$SERVICE_NAME-helper.py"
PYTHON_REL="runtime/bin/python3.12"

BOLD=""; RESET=""
if [ -t 1 ] && [ -z "${NO_COLOR:-}" ]; then BOLD=$'\033[1m'; RESET=$'\033[0m'; fi
info() { printf '%s\n' "${BOLD}==> $*${RESET}"; }
note() { printf '    %s\n' "$*"; }
warn() { printf '警告：%s\n' "$*" >&2; }
die() { printf '错误：%s\n' "$*" >&2; exit 1; }
usage() { sed -n '2,10p' "$SELF" | sed 's/^# \{0,1\}//'; }

[ -f "$ENV_FILE" ] || die "找不到 ${ENV_FILE}：安装未完成或安装目录已被移动。"
# 本安装器写入的 KEY=VALUE 文件。
# shellcheck disable=SC1090
. "$ENV_FILE"
DATA_DIR="${DEEPANALYZE_DATA_DIR:?}"
MODE="${DEEPANALYZE_SERVICE_MODE:-launcher}"
# systemd 托管时服务以这个账户运行（root 安装时默认创建系统用户 deepanalyze-mcp）。
SERVICE_USER_NAME="${DEEPANALYZE_SERVICE_USER:-$SERVICE_NAME}"
UNIT="${DEEPANALYZE_UNIT:-/etc/systemd/system/$SERVICE_NAME.service}"
PID_FILE="$DATA_DIR/service/$SERVICE_NAME.pid"
CHILD_PID_FILE="$DATA_DIR/service/$SERVICE_NAME.python.pid"
LOG_DIR="$DATA_DIR/logs"
SERVICE_LOG="$LOG_DIR/mcp-service.log"
LAUNCHER_LOG="$LOG_DIR/launcher.log"
HEALTH_TIMEOUT="${DEEPANALYZE_HEALTH_TIMEOUT:-180}"

export DEEPANALYZE_MCP_DATA_DIR="$DATA_DIR"
export PYTHONNOUSERSITE=1 PYTHONUNBUFFERED=1 PYTHONUTF8=1 PYTHONIOENCODING=utf-8 PYTHONDONTWRITEBYTECODE=1

PY="$CURRENT/$PYTHON_REL"
export LD_LIBRARY_PATH="$CURRENT/runtime/lib/compat${LD_LIBRARY_PATH:+:$LD_LIBRARY_PATH}"

# 需要 Python 的命令才检查解释器：stop、uninstall 等命令在版本损坏时也必须可用。
require_runtime() {
  [ -x "$PY" ] || die "当前版本的解释器不存在：${PY}（current 链接可能已损坏，可执行 $SERVICE_NAME rollback 或重新安装）"
  [ -f "$HELPER" ] || die "辅助脚本不存在：${HELPER}（安装目录不完整）"
}

# 随包解释器：-m 方式运行服务代码时当前目录必须是版本目录（sys.path 的首项）。
helper() { "$PY" -I -B "$HELPER" "$@"; }
# 切换到服务账户后执行目标程序（参数：UID GID 命令 参数…）。不依赖 runuser、setpriv：镜像的基础系统
# 未必带有它们，统一用随包解释器切换用户。环境变量原样保留，只有 HOME 改为该账户的家目录。
DROP_TO_SERVICE_USER='
import os, pwd, sys
uid, gid = int(sys.argv[1]), int(sys.argv[2])
os.setgroups([])
os.setgid(gid)
os.setuid(uid)
os.environ["HOME"] = pwd.getpwuid(uid).pw_dir or "/tmp"
os.execvpe(sys.argv[3], sys.argv[3:], os.environ)
'
service_user_ids() {
  SERVICE_UID="$(id -u "$SERVICE_USER_NAME" 2>/dev/null)" || die "服务账户 ${SERVICE_USER_NAME} 不存在。"
  SERVICE_GID="$(id -g "$SERVICE_USER_NAME" 2>/dev/null)"
}
as_service_user() {
  service_user_ids
  "$PY" -I -B -c "$DROP_TO_SERVICE_USER" "$SERVICE_UID" "$SERVICE_GID" "$@"
}
# 同上，但替换当前进程：容器的 1 号进程降权后必须仍是 1 号进程，才收得到 docker stop 发来的停止信号。
exec_as_service_user() {
  service_user_ids
  exec "$PY" -I -B -c "$DROP_TO_SERVICE_USER" "$SERVICE_UID" "$SERVICE_GID" "$@"
}
# 会读写数据目录的服务命令。服务以专用账户运行时（systemd 托管或容器），root 执行 configure、token、
# reset-admin 也必须切换到该账户：否则写出的设置、令牌文件归 root 所有，服务自己读不到，重启后无法启动。
service_cli() {
  require_runtime
  if uses_service_user && is_root && { use_systemd || use_container; }; then
    # -m 方式运行服务代码时当前目录必须是版本目录（sys.path 的首项）。
    (cd "$CURRENT" && as_service_user "$PY" -m mcp_service.cli "$@")
    return $?
  fi
  (cd "$CURRENT" && "$PY" -m mcp_service.cli "$@")
}
is_root() { [ "$(id -u)" -eq 0 ]; }
use_systemd() { [ "$MODE" = "systemd" ]; }
use_container() { [ "$MODE" = "container" ]; }
# 服务是否以 root 以外的专用账户运行。
uses_service_user() { [ "$SERVICE_USER_NAME" != root ]; }
need_root_for_systemd() {
  if use_systemd && ! is_root; then die "服务由 systemd 管理，请使用 root 身份（例如 sudo $SERVICE_NAME $1）执行。"; fi
}

# 判断 PID 是否仍是本服务的进程，避免误杀被系统复用的 PID。
# 优先读 /proc（最小化系统可能没有 ps），没有 /proc 时才用 ps。
pid_command() {
  if [ -r "/proc/$1/cmdline" ]; then
    tr "\0" " " < "/proc/$1/cmdline" 2>/dev/null
  else
    ps -p "$1" -o command= 2>/dev/null
  fi
}
pid_matches() { [ -n "${1:-}" ] && pid_command "$1" | grep -q -- "$2"; }
supervisor_pid() { [ -f "$PID_FILE" ] && cat "$PID_FILE" 2>/dev/null || true; }
service_pid() { [ -f "$CHILD_PID_FILE" ] && cat "$CHILD_PID_FILE" 2>/dev/null || true; }
launcher_running() { pid_matches "$(supervisor_pid)" "deepanalyze-mcp"; }

# 完整版本号：应用版本（VERSION）加 MCP 包修订号，与服务自报的版本一致。
release_version() {
  local app revision
  app="$(cat "$CURRENT/VERSION" 2>/dev/null || echo "?")"
  revision="$(sed -n 's/^MCP_REVISION *= *\([0-9][0-9]*\).*/\1/p' "$CURRENT/mcp_service/__init__.py" 2>/dev/null | head -n 1)"
  if [ -n "$revision" ]; then printf '%s+mcp.%s\n' "$app" "$revision"; else printf '%s\n' "$app"; fi
}
# current / previous 是相对安装目录的链接；这里统一解析成可用的路径。
link_target() {
  local target
  target="$(readlink "$1" 2>/dev/null || true)"
  case "$target" in
    /*) printf '%s\n' "$target" ;;
    "") printf '\n' ;;
    *) printf '%s/%s\n' "$ROOT" "$target" ;;
  esac
}

wait_health() {
  local timeout="${1:-$HEALTH_TIMEOUT}"
  if helper health "$timeout"; then return 0; fi
  warn "健康检查未通过。最近日志："
  tail -n 25 "$SERVICE_LOG" 2>/dev/null | sed 's/^/    /' >&2
  return 1
}

# 后台启动后的等待：监督进程一旦退出（服务以正常退出码结束且不再拉起）就立即失败，不空等。
wait_started() {
  local deadline=$(( $(date +%s) + HEALTH_TIMEOUT ))
  while [ "$(date +%s)" -lt "$deadline" ]; do
    if helper health 5; then return 0; fi
    if ! launcher_running; then
      warn "服务进程已退出，未通过健康检查。监督进程日志："
      tail -n 15 "$LAUNCHER_LOG" 2>/dev/null | sed 's/^/    /' >&2
      return 1
    fi
  done
  warn "等待 ${HEALTH_TIMEOUT} 秒后服务仍未就绪。最近日志："
  tail -n 25 "$SERVICE_LOG" 2>/dev/null | sed 's/^/    /' >&2
  return 1
}
health_quick() { [ -x "$PY" ] && [ -f "$HELPER" ] && helper health "${1:-8}" >/dev/null 2>&1; }

# 版本目录到数据目录的链接必须指向当前数据目录（升级时更换过 --data-dir 后，旧版本目录里的
# 链接还指着原位置）。启动前按当前数据目录校正：只改链接本身，不移动、不删除任何数据。
ensure_links() {
  local relative=()
  case "$DATA_DIR" in "$ROOT"/*) relative=(--relative) ;; esac
  (cd "$CURRENT" && "$PY" -m mcp_service.cli relink --app-dir "$CURRENT/demo/chat" --data-dir "$DATA_DIR" --force \
    ${relative[@]+"${relative[@]}"}) >/dev/null \
    || die "无法建立版本目录到数据目录 $DATA_DIR 的链接（原因见上）。"
}

# ---- 运行 ----

supervise() {
  require_runtime
  local child="" code=0 stopping=0
  # 只记下停止请求并通知当前的服务进程；等它退出由主循环负责。
  trap 'stopping=1; if [ -n "$child" ]; then kill -TERM "$child" 2>/dev/null; fi' TERM INT HUP
  cd "$CURRENT" || exit 70
  # 挂入空数据卷启动时 service 目录还不存在（安装器在主机上会先建好），进程号文件写不进去。
  mkdir -p "$DATA_DIR/service" 2>/dev/null || true
  echo "[launcher] $(date '+%F %T') 监督进程启动，PID $$，版本 $(cat VERSION 2>/dev/null)"
  # 每一轮开始前都检查停止标记：停止请求若落在重启间隔里，不会再拉起新的服务进程。
  while [ "$stopping" != 1 ]; do
    "$PY" -u -m mcp_service --data-dir "$DATA_DIR" &
    child=$!
    echo "$child" > "$CHILD_PID_FILE"
    # 停止请求恰好落在上面两行之间时，信号处理里还拿不到进程号：这里补发一次。
    if [ "$stopping" = 1 ]; then kill -TERM "$child" 2>/dev/null; fi
    wait "$child"
    code=$?
    if [ "$stopping" = 1 ]; then
      # 上面的等待可能只是被停止信号打断：等服务进程真正退出再结束。作为容器的 1 号进程时，
      # 本进程一退出整个容器立刻结束，正在收尾的分析进程会被直接杀掉。
      wait "$child" 2>/dev/null || true
      child=""
      rm -f "$CHILD_PID_FILE"
      break
    fi
    child=""
    rm -f "$CHILD_PID_FILE"
    # 与 systemd 单元的 Restart=always 一致：除用法错误与配置错误外一律拉起。服务收到停止信号后以 0 退出
    # 也包括管理页“重启服务”主动触发的退出，若把它当成正常停止，点一次重启服务就停了。
    case "$code" in
      64|78)
        echo "[launcher] $(date '+%F %T') 服务以退出码 $code 结束（用法或配置错误），不再自动拉起"
        break
        ;;
      0)
        echo "[launcher] $(date '+%F %T') 服务进程已退出，5 秒后重新拉起"
        ;;
      *)
        echo "[launcher] $(date '+%F %T') 服务异常退出（退出码 ${code}），5 秒后重启"
        ;;
    esac
    sleep 5
  done
  echo "[launcher] $(date '+%F %T') 监督进程退出"
}

cmd_run() {
  # 前台运行，供 systemd 的 ExecStart 使用。
  require_runtime
  cd "$CURRENT" || exit 70
  exec "$PY" -u -m mcp_service --data-dir "$DATA_DIR"
}

# 数据卷在宿主机上的属主未必是容器内的服务账户（用 root 执行 mkdir 建的目录就归 root 所有）。
# 把数据目录及其中第一层内容归还给服务账户；不逐层遍历，数据目录再大也只花常数时间。
adopt_data_dir() {
  local entry changed=0
  service_user_ids
  if [ "$(stat -c %u "$DATA_DIR" 2>/dev/null)" != "$SERVICE_UID" ]; then
    chown -h "$SERVICE_USER_NAME:" "$DATA_DIR" 2>/dev/null || true
    changed=1
  fi
  for entry in "$DATA_DIR"/* "$DATA_DIR"/.[!.]* "$DATA_DIR"/..?*; do
    [ -e "$entry" ] || [ -L "$entry" ] || continue
    if [ "$(stat -c %u "$entry" 2>/dev/null)" != "$SERVICE_UID" ]; then
      chown -h "$SERVICE_USER_NAME:" "$entry" 2>/dev/null || true
      changed=1
    fi
  done
  # 第一层就有不属于服务账户的内容，多半是整棵树在宿主机上由 root 解开（例如恢复备份）：一次纠正到底。
  if [ "$changed" = 1 ]; then chown -R "$SERVICE_USER_NAME:" "$DATA_DIR" 2>/dev/null || true; fi
}

cmd_serve() {
  # 容器入口：作为容器的 1 号进程在前台监督运行。以 root 启动时先把挂入的数据目录交给服务账户，
  # 再降权执行，因此宿主机上的数据目录用什么身份建立都可以；以其他用户启动时只核对可写。
  require_runtime
  use_container || die "serve 只用于容器模式（镜像构建时以 --service-mode container 安装）；主机上请用 start。"
  # 旧版 Docker 给容器的打开文件数软限制可能只有 1024，长时间运行会触发 Too many open files。
  ulimit -n "$(ulimit -Hn)" 2>/dev/null || true
  if ! is_root && ! [ -w "$DATA_DIR" ]; then
    # 以其他用户启动时入口不改动属主。先确认数据目录可写再建立链接：否则建立链接时会抛出权限异常的堆栈，
    # 使用者看不到原因和处理办法。
    die "数据目录 ${DATA_DIR} 对当前账户（UID $(id -u)）不可写，服务无法保存配置和报告。常见原因：用 --user 指定了其他用户，或宿主机目录属主不是 UID $(id -u "$SERVICE_USER_NAME" 2>/dev/null || echo '?')。让容器以 root 启动可自动修正属主；SELinux 为 Enforcing 时挂载需加 :Z（-v <宿主目录>:/data:Z）。"
  fi
  ensure_links
  if is_root; then
    # 宿主机目录挂入时是空的，镜像里的初始内容不会被复制进来：补上标记文件。
    if [ ! -e "$DATA_DIR/.deepanalyze-mcp-data" ] && [ -w "$DATA_DIR" ]; then
      printf 'deepanalyze-mcp data directory\n' > "$DATA_DIR/.deepanalyze-mcp-data" 2>/dev/null || true
    fi
    if uses_service_user; then
      adopt_data_dir
      # 降权后重新执行本脚本：此后监督进程与服务进程都以服务账户运行。
      exec_as_service_user "$BASH" "$SELF" __supervise
    fi
  fi
  supervise
}

cmd_setup_token() {
  local token
  token="$(helper setup-token)"
  if [ -n "$token" ]; then
    printf '%s\n' "$token"
  else
    echo "当前没有待使用的一次性设置令牌：管理员口令已设置，或服务尚未完成首次启动。"
  fi
}

cmd_start() {
  require_runtime
  ensure_links
  if use_systemd; then
    need_root_for_systemd start
    systemctl start "$SERVICE_NAME" || die "systemctl start 失败，请查看 journalctl -u $SERVICE_NAME"
  elif launcher_running; then
    info "服务已在运行（监督进程 PID $(supervisor_pid)，服务 PID $(service_pid)）"
    return 0
  else
    local target; target="$(link_target "$CURRENT")"
    if [ ! -d "$target" ]; then die "current 链接不存在或指向的版本目录缺失：$CURRENT"; fi
    mkdir -p "$LOG_DIR" "$DATA_DIR/service"
    nohup "$BASH" "$SELF" __supervise >>"$LAUNCHER_LOG" 2>&1 </dev/null &
    echo $! > "$PID_FILE"
    info "已在后台启动（监督进程 PID $!），日志：${LAUNCHER_LOG}、$SERVICE_LOG"
  fi
  info "等待服务就绪（首次启动需加载分析后端，最长等待 ${HEALTH_TIMEOUT} 秒）…"
  if use_systemd; then
    wait_health || return 1
  else
    wait_started || { warn "可执行 $SERVICE_NAME logs 查看输出。"; return 1; }
  fi
  info "服务已就绪：版本 $(release_version)"
  cmd_status_summary
}

cmd_stop() {
  if use_systemd; then
    need_root_for_systemd stop
    systemctl stop "$SERVICE_NAME" || die "systemctl stop 失败"
    info "服务已停止"
    return 0
  fi
  local sup child waited=0
  sup="$(supervisor_pid)"
  child="$(service_pid)"
  if ! launcher_running; then
    rm -f "$PID_FILE" "$CHILD_PID_FILE"
    info "服务未在运行"
    return 0
  fi
  if [ -n "$child" ] && pid_matches "$child" "mcp_service"; then
    kill -TERM "$child" 2>/dev/null || true
  fi
  kill -TERM "$sup" 2>/dev/null || true
  info "正在停止服务（等待进行中的分析进程结束，最长 90 秒）…"
  while [ -n "$child" ] && kill -0 "$child" 2>/dev/null && [ "$waited" -lt 90 ]; do
    sleep 1; waited=$((waited + 1))
  done
  if [ -n "$child" ] && kill -0 "$child" 2>/dev/null; then
    warn "服务进程 $child 在 90 秒内未退出，请检查日志后手动处理。"
    return 1
  fi
  waited=0
  while kill -0 "$sup" 2>/dev/null && [ "$waited" -lt 10 ]; do sleep 1; waited=$((waited + 1)); done
  rm -f "$PID_FILE" "$CHILD_PID_FILE"
  info "服务已停止"
}

cmd_restart() {
  if use_systemd; then
    need_root_for_systemd restart
    systemctl restart "$SERVICE_NAME" || die "systemctl restart 失败"
    info "等待服务就绪…"
    wait_health || return 1
  else
    cmd_stop || return 1
    cmd_start
  fi
}

cmd_status_summary() {
  helper settings host port admin_port | "$PY" -I -c 'import json, sys
s = json.load(sys.stdin)
extra = "（独立管理端口 %s）" % s["admin_port"] if s.get("admin_port") else "（管理页与 /mcp 同端口）"
print("    监听：%s:%s %s" % (s["host"], s["port"], extra))
'
}

cmd_status() {
  require_runtime
  info "DeepAnalyze MCP"
  note "安装目录：$ROOT"
  note "数据目录：$DATA_DIR"
  note "当前版本：$(release_version)"
  if use_systemd; then
    note "运行方式：systemd（${UNIT}）"
  elif use_container; then
    note "运行方式：容器（监督进程为容器的 1 号进程，启停与异常拉起由 Docker 负责）"
  else
    note "运行方式：launcher（后台监督进程）"
  fi
  note "管理命令：$SELF"
  if use_systemd; then
    note "systemd 状态：$(systemctl is-active "$SERVICE_NAME" 2>/dev/null || true) / 开机自启：$(systemctl is-enabled "$SERVICE_NAME" 2>/dev/null || true)"
  elif use_container; then
    note "进程：由 Docker 管理（docker ps 查看容器状态）"
  else
    if launcher_running; then
      note "进程：运行中（监督进程 PID $(supervisor_pid)，服务 PID $(service_pid)）"
    else
      note "进程：未运行"
    fi
  fi
  if health_quick; then
    note "健康检查：通过"
    cmd_status_summary
  else
    note "健康检查：未通过（服务未运行或仍在启动）"
  fi
  note "磁盘占用：$(du -sh "$DATA_DIR" 2>/dev/null | cut -f1)（数据） / $(du -sh "$ROOT/releases" 2>/dev/null | cut -f1)（全部版本）"
}

cmd_logs() {
  if use_systemd; then
    # systemd 模式下标准输出进入 journal；带参数时（如 -f）只跟踪 journal。
    if [ $# -eq 0 ]; then
      journalctl -u "$SERVICE_NAME" -n 200 --no-pager
      info "服务日志文件：$SERVICE_LOG"
      tail -n 200 "$SERVICE_LOG" 2>/dev/null || echo "（暂无日志）"
    else
      journalctl -u "$SERVICE_NAME" "$@"
    fi
    return 0
  fi
  if use_container; then
    info "服务日志：${SERVICE_LOG}（容器的标准输出另可用 docker logs <容器名> 查看）"
  else
    info "服务日志：${SERVICE_LOG}（监督进程日志：${LAUNCHER_LOG}）"
  fi
  if [ $# -eq 0 ]; then tail -n 200 "$SERVICE_LOG" 2>/dev/null || echo "（暂无日志）"; else tail "$@" "$SERVICE_LOG"; fi
}

cmd_versions() {
  info "已安装版本（$ROOT/releases）"
  local dir name mark
  for dir in "$ROOT"/releases/*/; do
    [ -d "$dir" ] || continue
    name="$(basename "$dir")"
    mark=""
    [ "$(link_target "$ROOT/current")" = "${dir%/}" ] && mark="$mark [当前]"
    [ "$(link_target "$ROOT/previous")" = "${dir%/}" ] && mark="$mark [上一版本]"
    note "$name$mark"
  done
}

cmd_rollback() {
  local yes=0 answer=""
  case "${1:-}" in -y|--yes) yes=1 ;; esac
  local current_link previous_link current_target previous_target
  current_link="$(readlink "$ROOT/current" 2>/dev/null || true)"
  previous_link="$(readlink "$ROOT/previous" 2>/dev/null || true)"
  current_target="$(link_target "$ROOT/current")"
  previous_target="$(link_target "$ROOT/previous")"
  [ -n "$previous_target" ] && [ -d "$previous_target" ] || die "没有可回滚的上一版本（$ROOT/previous 不存在或已失效）。"
  [ -n "$current_target" ] && [ -d "$current_target" ] || die "current 链接不存在或已失效。"
  if [ "$yes" != 1 ]; then
    printf '将把当前版本从 %s 切换回 %s，并重启服务。数据目录不会被修改，数据库也不会被降级。是否继续？[y/N] ' "$current_link" "$previous_link"
    read -r answer || exit 1
    case "$answer" in y|Y|yes|YES) ;; *) echo "已取消"; exit 0 ;; esac
  fi
  cmd_stop || die "无法停止当前服务，已中止回滚。"
  rm -f "$ROOT/current" "$ROOT/previous"
  ln -s "$previous_link" "$ROOT/current"
  ln -s "$current_link" "$ROOT/previous"
  info "已切换：current -> ${previous_link}，previous -> $current_link"
  cmd_start || die "回滚后的版本未能通过健康检查，请查看日志。"
}

cmd_uninstall() {
  local purge=0 yes=0 answer=""
  while [ $# -gt 0 ]; do
    case "$1" in
      --purge) purge=1 ;;
      -y|--yes) yes=1 ;;
      *) die "未知选项：$1（可用：--purge 删除数据目录，--yes 免确认）" ;;
    esac
    shift
  done
  if [ "$yes" != 1 ]; then
    info "将卸载 $ROOT 下的全部版本、管理命令和 systemd 单元。"
    [ "$purge" = 1 ] && warn "同时删除数据目录：${DATA_DIR}（配置、令牌、工作区、日志都会丢失）"
    printf '是否继续？%s [y/N] ' "$([ "$purge" = 1 ] && printf '输入 yes 确认删除数据' || true)"
    read -r answer || exit 1
    if [ "$purge" = 1 ]; then
      [ "$answer" = "yes" ] || { echo "已取消"; exit 0; }
    else
      case "$answer" in y|Y|yes|YES) ;; *) echo "已取消"; exit 0 ;; esac
    fi
  fi
  cmd_stop || warn "服务未能正常停止，继续卸载。"
  if use_systemd && is_root; then
    systemctl disable "$SERVICE_NAME" >/dev/null 2>&1 || true
    rm -f "$UNIT"
    systemctl daemon-reload >/dev/null 2>&1 || true
  fi
  if [ -L "/usr/local/bin/$SERVICE_NAME" ] && [ "$(readlink "/usr/local/bin/$SERVICE_NAME")" = "$ROOT/bin/$SERVICE_NAME" ]; then
    rm -f "/usr/local/bin/$SERVICE_NAME"
  fi
  rm -rf "$ROOT"
  if [ "$purge" = 1 ]; then
    # 只删除确认属于本服务的数据目录（有安装器写入的标记文件），避免环境文件有误时误删其他目录。
    if [ -f "$DATA_DIR/.deepanalyze-mcp-data" ]; then
      rm -rf -- "$DATA_DIR"
      info "已删除数据目录 $DATA_DIR"
    else
      warn "数据目录 $DATA_DIR 缺少本服务的标记文件，未删除；请人工确认后处理。"
    fi
  fi
  info "卸载完成。系统用户 ${SERVICE_NAME}（如已创建）保留，可用 userdel 删除。"
}

# ---- 命令分发 ----

# 容器里没有后台进程与版本切换：这些操作由 Docker 完成。
not_in_container() {
  use_container || return 0
  die "容器模式下请改用：$1。"
}

cmd="${1:-}"
[ $# -gt 0 ] && shift
case "$cmd" in
  __supervise) supervise ;;
  run) cmd_run ;;
  serve) cmd_serve ;;
  start) not_in_container "docker start <容器名>"; cmd_start ;;
  stop) not_in_container "docker stop <容器名>"; cmd_stop ;;
  restart) not_in_container "docker restart <容器名>（管理页的“重启服务”按钮仍可用）"; cmd_restart ;;
  status) cmd_status ;;
  logs) cmd_logs "$@" ;;
  versions) cmd_versions ;;
  rollback) not_in_container "用旧版本镜像重新创建容器（docker rm -f <容器名> 后再 docker run，数据在挂载的目录里不受影响）"; cmd_rollback "$@" ;;
  uninstall) not_in_container "docker rm -f <容器名> 与 docker rmi <镜像>；需要清除数据时再删除宿主机上的数据目录"; cmd_uninstall "$@" ;;
  doctor) service_cli doctor --data-dir "$DATA_DIR" "$@" ;;
  configure)
    if use_container; then
      for argument in "$@"; do
        case "$argument" in
          --port|--port=*|--host|--host=*|--admin-port|--admin-port=*)
            die "容器模式下监听地址与端口由环境变量决定（docker run -e DEEPANALYZE_MCP_PORT=端口），修改后需重新创建容器；其余设置仍可用本命令修改。" ;;
        esac
      done
    fi
    service_cli configure --data-dir "$DATA_DIR" "$@" ;;
  token) service_cli token --data-dir "$DATA_DIR" "$@" ;;
  reset-admin) service_cli reset-admin --data-dir "$DATA_DIR" "$@" ;;
  smoke) service_cli smoke "$@" ;;
  # 容器健康检查：按环境变量与设置文件得出实际监听端口后探测 /healthz。
  healthcheck) require_runtime; helper health "${1:-4}" ;;
  # 尚未设置管理员口令时打印一次性设置令牌（容器内：docker exec <容器名> deepanalyze-mcp setup-token）。
  setup-token) require_runtime; cmd_setup_token ;;
  # 随包解释器，并把本版本的服务代码加入模块搜索路径（随包的验收脚本会 import mcp_service）。
  python) PYTHONPATH="$CURRENT${PYTHONPATH:+:$PYTHONPATH}" exec "$PY" "$@" ;;
  version) service_cli version ;;
  -h|--help|help|"") usage ;;
  *) die "未知命令：${cmd}（执行 $SERVICE_NAME help 查看可用命令）" ;;
esac
