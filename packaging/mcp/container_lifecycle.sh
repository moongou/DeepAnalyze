#!/usr/bin/env bash
# 容器内的安装包生命周期演练（由 test_package_container.sh 调用，在目标平台的近似环境中运行）。
#
#   container_lifecycle.sh <安装包文件名（位于 /dist）> <是否执行真实链路 0|1>
set -u
PKG="/dist/$1"
REAL="${2:-0}"
DATA=/var/lib/da-e2e
ROOT=/opt/deepanalyze-mcp
PY="$ROOT/current/runtime/bin/python3.12"
HELPER="$ROOT/bin/deepanalyze-mcp-helper.py"
LAUNCHER="$ROOT/bin/deepanalyze-mcp"
ENV_FILE="$ROOT/etc/deepanalyze-mcp.env"
PASS=0
FAIL=0
STARTED_AT="$SECONDS"

export DEEPANALYZE_MCP_DATA_DIR="$DATA"

# 子进程里拿不到函数，所有检查都写成可直接在 bash -c 中执行的命令。
# 设置 STEP_LOG 时命令的完整输出保留在该文件，供后续对输出内容的断言使用。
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
# 服务健康：由管理命令按其环境文件里的数据目录判断（不依赖本脚本假定的数据目录）。
healthy() { bash -c '"$0" status | grep -q "健康检查：通过"' "$LAUNCHER"; }
records_data_dir() { grep -qF "DEEPANALYZE_DATA_DIR='$1'" "$ENV_FILE"; }
running_version() { bash -c '"$0" version | grep -qE "\+mcp\.$1\$"' "$LAUNCHER" "$1"; }
# 被测安装包的修订号与演练用“下一版”的修订号（由 test_package_container.sh 按安装包推算后传入）。
BASE_REV="${BASE_REV:-1}"
NEXT_REV="${NEXT_REV:-2}"
versions_marked() {
  "$LAUNCHER" versions | grep -q "mcp.${NEXT_REV} \[当前\]" && "$LAUNCHER" versions | grep -q "mcp.${BASE_REV} \[上一版本\]"
}
next_is_previous() { "$LAUNCHER" versions | grep -q "mcp.${NEXT_REV} \[上一版本\]"; }
base_still_healthy() { running_version "$BASE_REV" && "$PY" -I -B "$HELPER" health 150; }
# 真实分析用的问题须是测试库答得出来的（customs_declarations 只有 2026-01-26 至 2026-04-25 的数据），并且避开
# 应用对“月度比较”的专门规则：各月覆盖天数不同时月总量不可比，模型常因此把后续任务判为受阻、不出成稿。这里用企业排名。
QUESTION="${QUESTION:-统计 customs_declarations 表中报关单数量最多的前 10 家企业（company_name），列出企业名称和报关单数量，绘制条形图，并输出 Markdown 与 PDF 报告。}"
# 分段计时；STARTED_AT 只用于合计用时。
mark() { MARK="$SECONDS"; }
elapsed() { echo "      用时 $((SECONDS - MARK)) 秒"; }

show "安装包信息与完整性"
step ".run --info" 0 bash "$PKG" --info
step ".run --check" 0 bash "$PKG" --check
step "被改动的安装包校验失败" 1 bash -c 'cp "$1" /tmp/broken.run && printf X >> /tmp/broken.run; bash /tmp/broken.run --check; rc=$?; rm -f /tmp/broken.run; exit $rc' _ "$PKG"

show "安装（后台监督进程托管，自定义端口 18300 与数据目录）"
mark
STEP_LOG=/tmp/install.log step "安装" 0 bash "$PKG" --yes --port 18300 --data-dir "$DATA"
echo "      安装用时 $((SECONDS - MARK)) 秒（含字节码预编译与首次启动）"
step "安装结束显示一次性设置令牌" 0 grep -q "一次性设置令牌" /tmp/install.log
step "安装输出中没有依赖包的语法告警" 1 grep -q "SyntaxWarning" /tmp/install.log
step "status" 0 "$LAUNCHER" status
step "versions" 0 "$LAUNCHER" versions
step "doctor" 0 "$LAUNCHER" doctor
step "doctor：解释器路径配置与实际安装位置一致" 0 bash -c '"$0" doctor | grep -q "^\[通过\] 解释器路径配置"' "$LAUNCHER"
step "命令入口 /usr/local/bin/deepanalyze-mcp 指向安装目录" 0 bash -c '[ "$(readlink -f "$(command -v deepanalyze-mcp)")" = "$0" ] && deepanalyze-mcp version' "$LAUNCHER"
step "设置保存在数据目录" 0 test -s "$DATA/service/settings.json"
step "数据目录带有标记文件" 0 test -f "$DATA/.deepanalyze-mcp-data"
step "代码目录内的数据位置是指向数据目录的链接" 0 test "$(readlink -f "$ROOT/current/demo/chat/configs")" = "$DATA/configs"
step "安装目录内没有账号配置或数据库文件的副本" 0 "$PY" -I -c '
import os, sys
names = {"model_providers.json", "database_connections.json", "deepanalyze.db", "tokens.json", "admin.json"}
for root, _dirs, files in os.walk(sys.argv[1]):
    for name in files:
        path = os.path.join(root, name)
        if name in names and not os.path.islink(path):
            sys.exit(1)
' "$ROOT"
step "安装目录内没有独立 API 服务留下的本机运行数据（API/workspace）" 0 test ! -e "$ROOT/current/API/workspace"

show "端到端（不依赖外部服务）"
BASE=http://127.0.0.1:18300
step "管理页与管理接口、令牌与 MCP 工具" 0 "$LAUNCHER" python /tools/package_e2e.py --base "$BASE" --data-dir "$DATA" --admin-password e2e-admin-password

show "监督进程：服务被强杀后自动拉起"
OLD_PID="$(cat "$DATA/service/deepanalyze-mcp.python.pid" 2>/dev/null || echo 0)"
kill -9 "$OLD_PID" 2>/dev/null
sleep 10
step "服务已重新拉起并通过健康检查" 0 bash -c '[ "$(cat "$1/service/deepanalyze-mcp.python.pid")" != "$2" ] && [ "$(cat "$1/service/deepanalyze-mcp.python.pid")" != "" ] && "$3" -I -B "$4" health 150' _ "$DATA" "$OLD_PID" "$PY" "$HELPER"

show "管理页“重启服务”：服务进程换新，监督进程不变"
SUPER_PID="$(cat "$DATA/service/deepanalyze-mcp.pid" 2>/dev/null || echo 0)"
OLD_PID="$(cat "$DATA/service/deepanalyze-mcp.python.pid" 2>/dev/null || echo 0)"
step "页面请求重启后服务恢复" 0 "$LAUNCHER" python /tools/in_page_restart.py "$BASE" e2e-admin-password
step "监督进程未变，服务进程已换新" 0 bash -c '[ "$(cat "$1/service/deepanalyze-mcp.pid")" = "$2" ] && [ "$(cat "$1/service/deepanalyze-mcp.python.pid")" != "$3" ] && [ -n "$(cat "$1/service/deepanalyze-mcp.python.pid")" ]' _ "$DATA" "$SUPER_PID" "$OLD_PID"

show "修改端口后重启"
step "configure --port 18301" 0 "$LAUNCHER" configure --port 18301
step "restart" 0 "$LAUNCHER" restart
step "新端口健康" 0 "$PY" -I -B "$HELPER" health 60
step "旧端口已不再监听" 1 "$PY" -I -c 'import urllib.request; urllib.request.urlopen("http://127.0.0.1:18300/healthz", timeout=5)'
BASE=http://127.0.0.1:18301

if [ "$REAL" = 1 ]; then
  show "真实链路：模型接口 + 数据库 + 一次完整分析"
  # 模型是否交付成稿有随机性：任务计划没通过应用校验（约 20 秒结束、一个任务都没登记），或中途把任务判为受阻、
  # 不出报告。这两种都是模型侧的原因，与安装包无关，只对它们再提交一次；连通、协议、下载等失败照常判为失败。
  real_link() {
    local attempt
    for attempt in 1 2; do
      if "$LAUNCHER" python /tools/package_e2e.py --base "$BASE" --data-dir "$DATA" \
           --admin-password e2e-admin-password --models /secrets/model_providers.json --db /secrets/database_connections.json \
           --db-host host.docker.internal --question "$QUESTION" >/tmp/real-link.log 2>&1; then
        return 0
      fi
      if [ "$attempt" = 1 ] && grep -qE "分析实际执行：已验收任务 0/0|失败  生成 Markdown 或 PDF 报告" /tmp/real-link.log; then
        echo "      第 1 次提交没有交付成稿报告（模型侧的原因，与安装包无关）：$(grep -E '分析实际执行|生成 Markdown 或 PDF 报告' /tmp/real-link.log | head -n 2 | tr '\n' ' ')"
        echo "      再提交一次"
        continue
      fi
      tail -n 40 /tmp/real-link.log
      return 1
    done
    return 1
  }
  mark
  step "模型与数据源连通、只读查询、完整分析并取回报告" 0 real_link
  elapsed
fi

show "升级到修订版 ${NEXT_REV}（不带 --data-dir，应沿用原数据目录）"
mark
STEP_LOG=/tmp/upgrade.log step "升级安装" 0 bash /variants/next/install.sh --yes
echo "      升级用时 $((SECONDS - MARK)) 秒"
step "升级输出中没有依赖包的语法告警" 1 grep -q "SyntaxWarning" /tmp/upgrade.log
step "环境文件仍记录原数据目录" 0 records_data_dir "$DATA"
step "versions 标出当前与上一版本" 0 versions_marked
step "运行中的是新版" 0 running_version "$NEXT_REV"
step "管理员口令等数据保留" 0 test -s "$DATA/service/admin.json"
step "升级前备份了服务设置" 0 bash -c 'ls "$1"/service/backups/pre-upgrade-*/settings.json >/dev/null 2>&1' _ "$DATA"
step "服务仍监听升级前设置的端口" 0 bash -c '"$0" status | grep -q ":18301"' "$LAUNCHER"

show "回滚"
step "rollback" 0 "$LAUNCHER" rollback --yes
step "回滚后运行旧版" 0 running_version "$BASE_REV"
step "previous 指向修订版 ${NEXT_REV}" 0 next_is_previous

show "更换数据目录（停机复制后以新目录升级，再回滚到旧版本）"
DATA_B="${DATA}-b"
step "停止服务" 0 "$LAUNCHER" stop
step "复制数据目录到新位置" 0 cp -a "$DATA" "$DATA_B"
step "以新数据目录升级" 0 bash /variants/next/install.sh --yes --force --data-dir "$DATA_B"
step "环境文件记录了新数据目录" 0 records_data_dir "$DATA_B"
step "新数据目录上的服务与管理员口令可用" 0 "$LAUNCHER" python /tools/package_e2e.py --base "$BASE" --data-dir "$DATA_B" --admin-password e2e-admin-password
step "rollback（旧版本目录的链接随之改指新数据目录）" 0 "$LAUNCHER" rollback --yes
step "回滚后运行旧版" 0 running_version "$BASE_REV"
step "回滚后服务健康" 0 healthy
step "旧版本目录的链接指向新数据目录" 0 test "$(readlink -f "$ROOT/current/demo/chat/configs")" = "$DATA_B/configs"
step "用原安装包切回原数据目录（重装当前版本）" 0 bash "$PKG" --yes --force --data-dir "$DATA"
step "环境文件记录了原数据目录" 0 records_data_dir "$DATA"
step "重装当前版本后仍保留上一版本" 0 next_is_previous
step "服务健康" 0 healthy
rm -rf "$DATA_B"

show "升级失败时自动回滚"
step "无法启动的版本：安装失败并自动回到旧版" 1 env DEEPANALYZE_HEALTH_TIMEOUT=25 bash /variants/broken/install.sh --yes
step "仍在运行可用版本" 0 base_still_healthy

show "重复安装保护"
step "同版本重复安装被拒绝" 1 bash "$PKG" --yes
step "服务未受影响" 0 "$PY" -I -B "$HELPER" health 60

show "停止与启动"
step "stop" 0 "$LAUNCHER" stop
step "status（已停止）" 0 "$LAUNCHER" status
step "start" 0 "$LAUNCHER" start

show "卸载保护：数据目录位置被误改时不删除无关目录"
mkdir -p /tmp/unrelated-data
echo keep > /tmp/unrelated-data/keep.txt
step "停止服务" 0 "$LAUNCHER" stop
sed -i "s|^DEEPANALYZE_DATA_DIR=.*|DEEPANALYZE_DATA_DIR='/tmp/unrelated-data'|" "$ENV_FILE"
step "uninstall --purge 不删除没有标记的目录" 0 bash -c '"$0" uninstall --yes --purge >/dev/null 2>&1; test -e /tmp/unrelated-data/keep.txt' "$LAUNCHER"
step "原数据目录未被删除" 0 test -d "$DATA"
step "安装目录已删除" 0 test ! -e "$ROOT"
rm -rf /tmp/unrelated-data

show "在已有数据目录上重新安装（设置与口令保留）"
step "重新安装" 0 bash "$PKG" --yes --data-dir "$DATA"
step "沿用数据目录中保存的端口" 0 bash -c '"$0" status | grep -q ":18301"' "$LAUNCHER"
step "管理员口令保留且可登录" 0 "$LAUNCHER" python /tools/package_e2e.py --base "$BASE" --data-dir "$DATA" --admin-password e2e-admin-password

show "卸载"
step "uninstall --purge" 0 "$LAUNCHER" uninstall --yes --purge
step "安装目录已删除" 0 test ! -e "$ROOT"
step "数据目录已删除" 0 test ! -e "$DATA"
step "命令入口已删除" 1 bash -c 'command -v deepanalyze-mcp'

echo
echo "合计：$PASS 项通过，$FAIL 项失败；总用时 $((SECONDS - STARTED_AT)) 秒"
[ "$FAIL" -eq 0 ]
