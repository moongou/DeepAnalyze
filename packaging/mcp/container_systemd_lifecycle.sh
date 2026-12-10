#!/usr/bin/env bash
# 容器内的 systemd 托管模式演练（由 test_package_systemd.sh 调用，在带 systemd 的环境里以 root 运行）。
#
#   container_systemd_lifecycle.sh <安装包文件名（位于 /dist）>
set -u
PKG="/dist/$1"
DATA=/var/lib/da-e2e
ROOT=/opt/deepanalyze-mcp
PY="$ROOT/current/runtime/bin/python3.12"
HELPER="$ROOT/bin/deepanalyze-mcp-helper.py"
LAUNCHER="$ROOT/bin/deepanalyze-mcp"
UNIT=/etc/systemd/system/deepanalyze-mcp.service
SERVICE_USER=deepanalyze-mcp
PASS=0
FAIL=0
STARTED_AT="$SECONDS"

export DEEPANALYZE_MCP_DATA_DIR="$DATA"

# 子进程里拿不到函数，所有检查都写成可直接在 bash -c 中执行的命令。
step() {
  local name="$1" want="$2" log got
  shift 2
  log="${STEP_LOG:-$(mktemp)}"
  if "$@" >"$log" 2>&1; then got=0; else got=$?; fi
  if [ "$got" -eq "$want" ]; then
    PASS=$((PASS + 1)); echo "通过  $name"
  else
    FAIL=$((FAIL + 1)); echo "失败  ${name}（退出码 ${got}，期望 ${want}）"
    tail -n 40 "$log" | sed 's/^/        | /' >&2
  fi
  [ -n "${STEP_LOG:-}" ] || rm -f "$log"
}
show() { echo; echo "====== $* ======"; }
mark() { MARK="$SECONDS"; }
elapsed() { echo "      用时 $((SECONDS - MARK)) 秒"; }
healthy() { "$PY" -I -B "$HELPER" health 150; }
running_version() { bash -c '"$0" version | grep -qE "\+mcp\.$1\$"' "$LAUNCHER" "$1"; }
main_pid() { systemctl show -p MainPID --value deepanalyze-mcp; }
# 被测安装包的修订号与演练用“下一版”的修订号（由 test_package_systemd.sh 按安装包推算后传入）。
BASE_REV="${BASE_REV:-1}"
NEXT_REV="${NEXT_REV:-2}"
base_active() { running_version "$BASE_REV" && [ "$(systemctl is-active deepanalyze-mcp)" = active ]; }

show "安装（root + systemd，自定义端口 18300 与数据目录）"
mark
STEP_LOG=/tmp/install.log step "安装" 0 bash "$PKG" --yes --port 18300 --data-dir "$DATA"
echo "      安装用时 $((SECONDS - MARK)) 秒（含字节码预编译与首次启动）"
step "安装输出中没有依赖包的语法告警" 1 grep -q "SyntaxWarning" /tmp/install.log
step "单元文件已写入" 0 test -f "$UNIT"
step "开机自启已设置" 0 systemctl is-enabled deepanalyze-mcp
step "服务处于 active" 0 systemctl is-active deepanalyze-mcp
step "以专用账户运行" 0 bash -c '[ "$(systemctl show -p User --value deepanalyze-mcp)" = "$1" ]' _ "$SERVICE_USER"
step "主进程属于运行账户而不是 root" 0 bash -c 'grep -E "^Uid:" "/proc/$(systemctl show -p MainPID --value deepanalyze-mcp)/status" | awk "{ exit !(\$2 != 0 && \$2 == \$3) }"'
step "数据目录归运行账户所有" 0 bash -c '[ "$(stat -c %U "$1")" = "$2" ]' _ "$DATA" "$SERVICE_USER"
step "代码目录归 root 且对运行账户只读" 0 bash -c '[ "$(stat -c %U "$0/current")" = root ] && [ "$(stat -c %A "$0/current/runtime/bin/python3.12" | tr -cd "w" | wc -c)" = 1 ]' "$ROOT"
step "健康检查" 0 healthy
step "status 显示 systemd 托管且开机自启" 0 bash -c '"$0" status | grep -q "systemd 状态：active / 开机自启：enabled"' "$LAUNCHER"
step "运行日志可读（journal 与日志文件）" 0 bash -c '"$0" logs | grep -q "启动，数据目录"' "$LAUNCHER"
step "doctor" 0 "$LAUNCHER" doctor
step "命令入口 /usr/local/bin/deepanalyze-mcp 指向安装目录" 0 bash -c '[ "$(readlink -f "$(command -v deepanalyze-mcp)")" = "$0" ] && deepanalyze-mcp version' "$LAUNCHER"

show "端到端（不依赖外部服务）"
step "管理页与管理接口、令牌与 MCP 工具" 0 "$LAUNCHER" python /tools/package_e2e.py --base http://127.0.0.1:18300 --data-dir "$DATA" --admin-password e2e-admin-password

show "服务被强杀后由 systemd 拉起"
OLD_PID="$(main_pid)"
kill -9 "$OLD_PID" 2>/dev/null
sleep 10
step "重新处于 active，主进程已更换，健康检查通过" 0 bash -c '[ "$(systemctl is-active deepanalyze-mcp)" = active ] && [ "$(systemctl show -p MainPID --value deepanalyze-mcp)" != "$1" ] && [ "$(systemctl show -p MainPID --value deepanalyze-mcp)" != 0 ]' _ "$OLD_PID"
step "拉起后健康" 0 healthy

show "管理页“重启服务”：systemd 换一个新的主进程"
OLD_PID="$(main_pid)"
step "页面请求重启后服务恢复" 0 "$LAUNCHER" python /tools/in_page_restart.py http://127.0.0.1:18300 e2e-admin-password
step "服务仍为 active，主进程已更换" 0 bash -c '[ "$(systemctl is-active deepanalyze-mcp)" = active ] && [ "$(systemctl show -p MainPID --value deepanalyze-mcp)" != "$1" ] && [ "$(systemctl show -p MainPID --value deepanalyze-mcp)" != 0 ]' _ "$OLD_PID"
step "拉起后健康" 0 healthy

show "修改端口后重启"
step "configure --port 18301" 0 "$LAUNCHER" configure --port 18301
step "configure 只执行一次（输出恰为一行）" 0 bash -c '[ "$("$0" configure --show | wc -l)" = 1 ]' "$LAUNCHER"
step "root 执行 configure 后，设置文件仍归运行账户所有" 0 bash -c '[ "$(stat -c %U "$1/service/settings.json")" = "$2" ]' _ "$DATA" "$SERVICE_USER"
step "restart" 0 "$LAUNCHER" restart
step "新端口健康" 0 healthy
step "旧端口已不再监听" 1 "$PY" -I -c 'import urllib.request; urllib.request.urlopen("http://127.0.0.1:18300/healthz", timeout=5)'

show "升级与回滚"
mark
step "升级安装（不带 --data-dir）" 0 bash /variants/next/install.sh --yes
echo "      升级用时 $((SECONDS - MARK)) 秒"
step "运行中的是新版" 0 running_version "$NEXT_REV"
step "升级后仍为 active 且开机自启" 0 bash -c '[ "$(systemctl is-active deepanalyze-mcp)" = active ] && [ "$(systemctl is-enabled deepanalyze-mcp)" = enabled ]'
step "仍以运行账户运行" 0 bash -c '[ "$(systemctl show -p User --value deepanalyze-mcp)" = "$1" ]' _ "$SERVICE_USER"
step "管理员口令等数据保留" 0 test -s "$DATA/service/admin.json"
step "升级后健康" 0 healthy
step "rollback" 0 "$LAUNCHER" rollback --yes
step "回滚后运行旧版" 0 running_version "$BASE_REV"
step "回滚后健康" 0 healthy

show "用 systemctl 停止后由管理命令启动"
step "systemctl stop" 0 systemctl stop deepanalyze-mcp
step "status 显示未运行" 0 bash -c '"$0" status | grep -q "systemd 状态：inactive"' "$LAUNCHER"
step "start" 0 "$LAUNCHER" start
step "健康" 0 healthy

show "升级失败时自动回滚（systemd 托管下）"
step "无法启动的版本：安装失败并自动回到旧版" 1 env DEEPANALYZE_HEALTH_TIMEOUT=25 bash /variants/broken/install.sh --yes
step "仍在运行可用版本且健康" 0 base_active
step "健康" 0 healthy

show "root 用管理命令写数据目录（systemd 托管下不得留下属于 root 的文件）"
CLI_TOKEN="$("$LAUNCHER" token create --name 验收 2>/dev/null | sed -n 's/^token: //p' | head -n 1)"
step "命令行创建的令牌能通过 MCP 认证" 0 "$LAUNCHER" smoke --url http://127.0.0.1:18301/mcp --token "$CLI_TOKEN"
step "令牌文件归运行账户所有" 0 bash -c '[ "$(stat -c %U "$1/service/tokens.json")" = "$2" ]' _ "$DATA" "$SERVICE_USER"
step "数据目录里没有属于 root 的文件" 0 bash -c '! find "$1" -user root | grep -q .' _ "$DATA"
step "reset-admin --yes" 0 "$LAUNCHER" reset-admin --yes
step "重置后的一次性设置令牌归运行账户所有，服务仍健康" 0 bash -c '[ "$(stat -c %U "$1/service/setup.token")" = "$2" ] && "$3" -I -B "$4" health 60' _ "$DATA" "$SERVICE_USER" "$PY" "$HELPER"
step "数据目录里仍没有属于 root 的文件" 0 bash -c '! find "$1" -user root | grep -q .' _ "$DATA"

show "卸载"
step "uninstall --purge" 0 "$LAUNCHER" uninstall --yes --purge
step "单元文件已删除" 0 test ! -e "$UNIT"
step "systemd 中不再有该服务" 0 bash -c '! systemctl list-unit-files 2>/dev/null | grep -q deepanalyze-mcp'
step "安装目录已删除" 0 test ! -e "$ROOT"
step "数据目录已删除" 0 test ! -e "$DATA"
step "命令入口已删除" 1 bash -c 'command -v deepanalyze-mcp'

echo
echo "合计：$PASS 项通过，$FAIL 项失败；总用时 $((SECONDS - STARTED_AT)) 秒"
[ "$FAIL" -eq 0 ]
