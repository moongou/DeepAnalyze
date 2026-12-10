#!/usr/bin/env bash
# 容器内的“带入旧版配置”演练（由 test_package_carryover.sh 调用，在带 systemd 的环境里以 root 运行）。
# 对应《MCP 切换操作手册》“把旧版本的配置数据带过来”一节给出的命令：停服务，把旧应用 configs/<账户>/ 下的
# 模型配置、数据源、业务知识库、数据字典相关文件、数据源业务记忆和战法库复制到数据目录的 configs/mcp/ 下，
# 改属主，启动。随后核对：管理接口列出的模型与数据源、业务知识的统计与检索、字典、业务记忆和已发布的战法；
# 再核对做错时的现象。只使用合成资料；REAL=1 时另把真实的模型与数据库配置按文件带入，完成一次完整分析。
# 手册里的命令或页面的文字变了，要同步改这里。
#
#   config_carry_lifecycle.sh <安装包文件名（位于 /dist）>
set -u
PKG="/dist/$1"
REAL="${REAL:-0}"
DATA=/var/lib/deepanalyze-mcp
ROOT=/opt/deepanalyze-mcp
PY="$ROOT/current/runtime/bin/python3.12"
HELPER="$ROOT/bin/deepanalyze-mcp-helper.py"
LAUNCHER="$ROOT/bin/deepanalyze-mcp"
APP="$ROOT/current/demo/chat"
RUNNER=deepanalyze-mcp
BASE=http://127.0.0.1:18300
SAMPLES=/tmp/knowledge-samples
OLDACCT=/tmp/old-backup/configs/oldacct
OLD="$OLDACCT/business_knowledge"
REALACCT=/tmp/old-backup/configs/realacct
NEWROOT="$DATA/configs/mcp"
NEW="$NEWROOT/business_knowledge"
PASS=0
FAIL=0
STARTED_AT="$SECONDS"
# 管理命令靠这个环境变量找到设置文件（这里用的是非默认端口）。
export DEEPANALYZE_MCP_DATA_DIR="$DATA"
# 真实分析用的问题须是测试库答得出来的，并且避开应用对“月度比较”的专门规则（原因见 container_lifecycle.sh）。
QUESTION="${QUESTION:-统计 customs_declarations 表中报关单数量最多的前 10 家企业（company_name），列出企业名称和报关单数量，绘制条形图，并输出 Markdown 与 PDF 报告。}"

step() {
  local name="$1" want="$2" log got
  shift 2
  log="$(mktemp)"
  if "$@" >"$log" 2>&1; then got=0; else got=$?; fi
  if [ "$got" -eq "$want" ]; then PASS=$((PASS + 1)); echo "通过  ${name}"
  else FAIL=$((FAIL + 1)); echo "失败  ${name}（退出码 ${got}，期望 ${want}）"; tail -n 15 "$log" | sed 's/^/        | /'; fi
  rm -f "$log"
}
observe() {
  echo "---- $1"
  shift
  "$@" 2>&1 | head -n "${OBSERVE_LINES:-14}" | sed 's/^/        | /'
  echo "      （退出码 ${PIPESTATUS[0]}）"
}
show() { echo; echo "====== $* ======"; }
healthy() { "$PY" -I -B "$HELPER" health 150; }
doctor_ok() { bash -c '"$0" doctor | tail -n 1 | grep -q "0 失败"' "$LAUNCHER"; }
admin() { "$LAUNCHER" python /tools/config_carry_admin.py "$BASE" "$DATA" "$@"; }
oldcli() { (cd "$APP" && PYTHONPATH="$APP" "$PY" -m business_knowledge --root "$OLD" "$@"); }
as_runner() { runuser -u "$RUNNER" -- env PYTHONPATH="$APP" "$PY" -m business_knowledge --root "$NEW" "$@"; }
seed_old() { (cd "$APP" && PYTHONPATH="$APP" "$PY" -B /tools/config_carry_seed.py synthetic "$OLDACCT"); }
# SQLite 以 WAL 方式打开时也要能写目录，所以对哪个目录做核对，就得用那个目录的属主身份。
check_as_owner() { (cd "$APP" && PYTHONPATH="$APP" "$PY" -B /tools/config_carry_check.py "$1"); }
check_dir() { (cd "$APP" && PYTHONPATH="$APP" runuser -u "$RUNNER" -- "$PY" -B /tools/config_carry_check.py "$1"); }
copy_old() { mkdir -p "$DATA/configs/mcp" && cp -r "$OLD" "$NEW"; }
stats_grep() { bash -c '"$1" python /tools/config_carry_admin.py "$2" "$3" stats | grep -q "$4"' _ "$LAUNCHER" "$BASE" "$DATA" "$1"; }
table_hit() { bash -c '"$1" python /tools/config_carry_admin.py "$2" "$3" search "$4" | grep -q "$4"' _ "$LAUNCHER" "$BASE" "$DATA" "$1"; }
# 知识库目录服务账户读写不了时，接口返回的原因必须是手册里引用的那一句。
unreadable_hint() { bash -c '"$1" python /tools/config_carry_admin.py "$2" "$3" "$4" "${@:5}" | grep -q "服务账户无法读写业务知识库目录"' _ "$LAUNCHER" "$BASE" "$DATA" "$@"; }
models_ready() { bash -c '"$1" python /tools/config_carry_admin.py "$2" "$3" models | grep -q "analysis_providers=[1-9][0-9]* selected=yes masked=yes"' _ "$LAUNCHER" "$BASE" "$DATA"; }
sources_ready() { bash -c '"$1" python /tools/config_carry_admin.py "$2" "$3" sources | grep -q "sources=[1-9][0-9]* .*masked=yes"' _ "$LAUNCHER" "$BASE" "$DATA"; }
# 配置文件服务账户读不了时，数据源页面给出的原因（手册里引用的这一句）。
db_unreadable_hint() { bash -c '"$1" python /tools/config_carry_admin.py "$2" "$3" sources | grep -q "数据库配置读取失败.*未覆盖原配置"' _ "$LAUNCHER" "$BASE" "$DATA"; }
# 手册“带入旧配置”一节的复制命令：逐项复制，旧版本里没有的项跳过；SQLite 的配套文件（如果有）与主文件一起复制。
CARRY_ITEMS=(model_providers.json database_connections.json business_knowledge table_descriptions confirmed_dictionary.sqlite3
             current_database_knowledge.json current_database_knowledge_sources.json database_knowledge_base.json
             data_dictionary_knowledge_base.json knowledge_settings.json datasource_memory.json tactics)
copy_items() {
  local account="$1" name
  mkdir -p "$NEWROOT"
  for name in "${CARRY_ITEMS[@]}"; do
    if [ -e "$account/$name" ]; then cp -a "$account/$name" "$NEWROOT/"; else echo "旧版本里没有 ${name}，跳过"; fi
  done
  for name in "$account"/*.sqlite3-wal "$account"/*.sqlite3-shm; do
    [ -e "$name" ] && cp -a "$name" "$NEWROOT/"
    true
  done
}
# 手册里的命令：停服务，逐项复制，改属主，启动。目标账户目录里已有的其他内容不动。
carry() {
  "$LAUNCHER" stop
  copy_items "$1"
  chown -R "$RUNNER:" "$NEWROOT"
  "$LAUNCHER" start
}
# 只供演练切换场景用：先清空新版的账户目录再带入。手册里没有这一步，不要写进去。
carry_fresh() {
  "$LAUNCHER" stop
  rm -rf "$NEWROOT"
  copy_items "$1"
  chown -R "$RUNNER:" "$NEWROOT"
  "$LAUNCHER" start
}
# 模型是否交付成稿有随机性（原因见 container_lifecycle.sh）：只对两种模型侧的情况再提交一次。
real_analysis() {
  local attempt
  for attempt in 1 2; do
    if "$LAUNCHER" python /tools/package_e2e.py --base "$BASE" --data-dir "$DATA" \
         --admin-password e2e-knowledge-password --question "$QUESTION" >/tmp/real-carry.log 2>&1; then
      return 0
    fi
    if [ "$attempt" = 1 ] && grep -qE "分析实际执行：已验收任务 0/0|失败  生成 Markdown 或 PDF 报告" /tmp/real-carry.log; then
      echo "      第 1 次提交没有交付成稿报告（模型侧的原因，与安装包无关）：$(grep -E '分析实际执行|生成 Markdown 或 PDF 报告' /tmp/real-carry.log | head -n 2 | tr '\n' ' ')"
      echo "      再提交一次"
      continue
    fi
    tail -n 40 /tmp/real-carry.log
    return 1
  done
  return 1
}

rm -rf /tmp/old-backup "$DATA" "$SAMPLES"
mkdir -p "$SAMPLES/bulk"
# 样例里的表名互不包含：检索按词做 OR 匹配，带下划线的名字会互相命中。文件带 BOM，与 Excel 另存的 CSV 一致。
printf '\357\273\277表名,字段名,数据类型,代码枚举,精度\nKDECLX,DECL_MODE,CHAR(1),0,0\nKDECLX,DECL_NO,CHAR(18),,0\n' >"$SAMPLES/sample_a.csv"
printf '\357\273\277表名,字段名,数据类型,代码枚举,精度\nKCORPX,COMPANY_NAME,VARCHAR(200),,0\n' >"$SAMPLES/sample_b.csv"
printf '\357\273\277表名,字段名,数据类型,代码枚举,精度\nKBULKZ,BULK_FLAG,CHAR(1),1,0\n' >"$SAMPLES/bulk/bulk_one.csv"
printf 'not a workbook' > "$SAMPLES/broken.xlsx"

show "安装（root + systemd，端口 18300）"
step "安装" 0 bash "$PKG" --yes --port 18300 --data-dir "$DATA"
observe "安装目录占用" du -sh "$ROOT"
step "服务以专用账户运行" 0 bash -c '[ "$(systemctl show -p User --value deepanalyze-mcp)" = "$1" ]' _ "$RUNNER"
step "数据目录归运行账户所有" 0 bash -c '[ "$(stat -c %U "$1")" = "$2" ]' _ "$DATA" "$RUNNER"
step "管理员初始化并登录（新服务此时知识库为空）" 0 stats_grep 'documents=0'
step "此时没有已保存的模型" 0 bash -c '"$1" python /tools/config_carry_admin.py "$2" "$3" models | grep -q "analysis_providers=0 selected=no"' _ "$LAUNCHER" "$BASE" "$DATA"
step "此时没有已保存的数据源" 0 bash -c '"$1" python /tools/config_carry_admin.py "$2" "$3" sources | grep -q "sources=0 "' _ "$LAUNCHER" "$BASE" "$DATA"

show "造一个旧版应用的账户目录（位置与旧容器里的 configs/<账户>/ 相同）"
step "用应用自带的导入命令建知识库" 0 oldcli import "$SAMPLES/sample_a.csv" --namespace demo
step "旧库有 1 个文档、2 个条目" 0 bash -c 'cd "$1" && PYTHONPATH="$1" "$2" -m business_knowledge --root "$3" stats | grep -q "\"documents\": 1, \"ready_documents\": 1, \"failed_documents\": 0, \"entries\": 2,"' _ "$APP" "$PY" "$OLD"
step "造出模型配置、数据源、已确认数据字典、数据源业务记忆、知识库设置与一条已发布的战法" 0 seed_old
step "在旧账户目录上核对一遍（合成数据本身成立）" 0 check_as_owner "$OLDACCT"
chown -R root:root /tmp/old-backup
chmod -R go-rwx /tmp/old-backup

show "手册“把旧版本的配置数据带过来”一节：停服务，逐项复制，改属主，启动"
step "带入并启动" 0 carry "$OLDACCT"
step "健康检查" 0 healthy
step "管理接口列出了带入的模型（2 个，已选用 1 个），密钥被遮蔽" 0 bash -c '"$1" python /tools/config_carry_admin.py "$2" "$3" models | grep -q "analysis_providers=2 selected=yes masked=yes"' _ "$LAUNCHER" "$BASE" "$DATA"
step "管理接口列出了带入的数据源（MaxCompute 与 PostgreSQL 各 1 个），密码被遮蔽" 0 bash -c '"$1" python /tools/config_carry_admin.py "$2" "$3" sources | grep -q "sources=2 types=maxcompute:1,postgresql:1 masked=yes"' _ "$LAUNCHER" "$BASE" "$DATA"
step "MCP 工具 list_data_sources 列出带入的两个数据源，MaxCompute 按服务 Endpoint 与 Project 表述" 0 bash -c '"$1" python /tools/config_carry_admin.py "$2" "$3" mcp-sources | grep -q "mcp_sources=2 types=maxcompute:1,postgresql:1 maxcompute_described_by=endpoint+project"' _ "$LAUNCHER" "$BASE" "$DATA"
step "带入的模型可以发起连通测试（地址是合成的，测试应给出失败而不是报错）" 3 admin model-test
step "带入的数据源可以发起连通测试（同上）" 3 admin source-test postgresql
step "以运行账户身份读出带入的配置：模型、数据源、字典、业务记忆、已发布战法" 0 check_dir "$NEWROOT"
step "文件属主是运行账户" 0 bash -c '[ "$(stat -c %U "$1/model_providers.json")" = "$2" ] && [ "$(stat -c %U "$1/tactics/tactics.sqlite3")" = "$2" ]' _ "$NEWROOT" "$RUNNER"
step "知识库统计为 1 个文档、2 个条目、0 个失败" 0 stats_grep 'documents=1 ready=1 failed=0 entries=2'
step "检索旧库里的表名，命中的正是那张表" 0 table_hit KDECLX
step "doctor 不受影响" 0 doctor_ok

show "反例：配置文件复制后忘了改属主（root 属主、仅 root 可读）"
"$LAUNCHER" stop
for name in model_providers.json database_connections.json; do
  rm -f "$NEWROOT/$name"
  cp -a "$OLDACCT/$name" "$NEWROOT/$name"
  chown root:root "$NEWROOT/$name"
  chmod 600 "$NEWROOT/$name"
done
"$LAUNCHER" start
step "服务本身仍健康" 0 healthy
step "模型页此时是空的（手册里写的现象）" 0 bash -c '"$1" python /tools/config_carry_admin.py "$2" "$3" models | grep -q "analysis_providers=0 selected=no"' _ "$LAUNCHER" "$BASE" "$DATA"
step "数据源页提示“数据库配置读取失败……未覆盖原配置”（手册里引用的文字）" 0 db_unreadable_hint
step "原来的数据源文件没有被覆盖" 0 bash -c '[ "$(stat -c %U "$1/database_connections.json")" = root ] && cmp -s "$1/database_connections.json" "$2/database_connections.json"' _ "$NEWROOT" "$OLDACCT"
step "doctor 不受影响" 0 doctor_ok
step "补改属主并重启后恢复" 0 bash -c '"$1" stop && chown -R "$2:" "$3" && "$1" start && "$4" -I -B "$5" health 150 && "$1" python /tools/config_carry_admin.py "$6" "$7" models | grep -q "analysis_providers=2 selected=yes masked=yes" && "$1" python /tools/config_carry_admin.py "$6" "$7" sources | grep -q "sources=2 "' _ "$LAUNCHER" "$RUNNER" "$NEWROOT" "$PY" "$HELPER" "$BASE" "$DATA"

if [ "$REAL" = 1 ]; then
  show "真实链路：旧目录里放真实的模型与数据库配置，按文件带入后使用"
  rm -rf "$REALACCT"
  mkdir -p "$REALACCT"
  cp /secrets/model_providers.json "$REALACCT/model_providers.json"
  "$PY" -I /tools/config_carry_seed.py real "$REALACCT/database_connections.json" /secrets/database_connections.json host.docker.internal
  chmod 600 "$REALACCT"/*.json
  step "按手册的命令带入并启动" 0 carry_fresh "$REALACCT"
  step "健康检查" 0 healthy
  step "管理接口列出了带入的模型，密钥被遮蔽" 0 models_ready
  step "管理接口列出了带入的数据源，密码被遮蔽" 0 sources_ready
  step "带入的模型连通测试通过" 0 admin model-test
  step "带入的数据源连通测试通过" 0 admin source-test postgresql
  step "带入的数据源经 MCP 读表结构并执行只读查询" 0 admin source-smoke postgresql
  MARK="$SECONDS"
  step "用带入的模型与数据源完成分析并取回报告" 0 real_analysis
  echo "      真实链路用时 $((SECONDS - MARK)) 秒"
  rm -rf "$REALACCT"
  show "换回合成的旧账户目录，继续后面与知识库有关的核对"
  step "清空后重新带入并启动" 0 carry_fresh "$OLDACCT"
  step "健康检查" 0 healthy
fi

show "带入之后：页面继续导入、重复上传、坏文件、重启后仍在"
step "管理页方式导入第二份" 0 bash -c '"$1" python /tools/config_carry_admin.py "$2" "$3" ingest "$4" | grep -q "status=imported | documents=2 ready=2 failed=0"' _ "$LAUNCHER" "$BASE" "$DATA" "$SAMPLES/sample_b.csv"
step "同一份再传一次：内容未变化，不重复入库" 0 bash -c '"$1" python /tools/config_carry_admin.py "$2" "$3" ingest "$4" | grep -q "status=unchanged | documents=2 "' _ "$LAUNCHER" "$BASE" "$DATA" "$SAMPLES/sample_b.csv"
step "坏文件：接口拒绝并给出应用的原因（退出码 3）" 3 admin ingest "$SAMPLES/broken.xlsx"
step "坏文件计入失败数，文档总数为 3" 0 stats_grep 'documents=3 ready=2 failed=1'
step "重启服务" 0 "$LAUNCHER" restart
step "健康检查" 0 healthy
step "重启后统计不变" 0 stats_grep 'documents=3 ready=2 failed=1'
step "检索第二份里的表名" 0 table_hit KCORPX
step "检索第一份里的表名" 0 table_hit KDECLX
step "重启后模型与数据源仍在" 0 models_ready
step "重启后数据源仍在" 0 sources_ready

show "反例一：复制后忘了改属主（root 属主、仅 root 可读）"
"$LAUNCHER" stop
rm -rf "$NEW"
copy_old
"$LAUNCHER" start
step "服务本身仍健康" 0 healthy
step "统计接口说明原因（手册里引用的那一句），而不是“服务内部错误”" 0 unreadable_hint stats
step "检索接口说明原因" 0 unreadable_hint search KDECLX
step "管理页方式导入说明原因" 0 unreadable_hint ingest "$SAMPLES/sample_b.csv"
step "doctor 不受影响" 0 doctor_ok

show "反例二：复制后忘了改属主（root 属主、所有人可读）"
"$LAUNCHER" stop
rm -rf "$NEW"
copy_old
chown -R root:root "$NEW"
chmod -R u+rwX,go+rX "$NEW"
"$LAUNCHER" start
step "服务本身仍健康" 0 healthy
step "统计仍可读" 0 stats_grep 'documents=1 ready=1 failed=0 entries=2'
step "检索仍可读" 0 table_hit KDECLX
step "导入被拒绝并说明原因" 0 unreadable_hint ingest "$SAMPLES/sample_b.csv"

show "反例三：知识库还不存在时用 root 身份做命令行导入（新文件归 root，服务读不了）"
"$LAUNCHER" stop
rm -rf "$NEW"
mkdir -p "$DATA/configs/mcp"
( cd "$APP" && PYTHONPATH="$APP" "$PY" -m business_knowledge --root "$NEW" import "$SAMPLES/sample_b.csv" --namespace demo ) >/dev/null 2>&1
step "导入后的文件归 root" 0 bash -c '[ "$(stat -c %U "$1")" = root ]' _ "$NEW/knowledge.sqlite3"
"$LAUNCHER" start
step "健康检查" 0 healthy
step "统计接口说明原因" 0 unreadable_hint stats
step "改属主并重启后恢复：统计为 1 个文档" 0 bash -c '"$1" stop && chown -R "$2:" "$3" && "$1" start && "$4" -I -B "$5" health 150 && "$1" python /tools/config_carry_admin.py "$6" "$7" stats | grep -q "documents=1 ready=1 failed=0 entries=1"' _ "$LAUNCHER" "$RUNNER" "$NEW" "$PY" "$HELPER" "$BASE" "$DATA"

show "手册里的命令行导入：以服务账户身份执行（服务运行中）"
step "以运行账户身份导入一个目录" 0 as_runner import "$SAMPLES/bulk" --namespace bulk
step "知识库统计为 2 个文档、2 个条目" 0 stats_grep 'documents=2 ready=2 failed=0 entries=2'
step "检索批量导入的表名" 0 table_hit KBULKZ

show "卸载"
step "卸载" 0 "$LAUNCHER" uninstall --yes --purge
rm -rf /tmp/old-backup "$SAMPLES" /tmp/real-carry.log
echo
echo "合计：${PASS} 项通过，${FAIL} 项失败；总用时 $((SECONDS - STARTED_AT)) 秒"
[ "$FAIL" = 0 ]
