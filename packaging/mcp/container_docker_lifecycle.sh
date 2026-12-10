#!/usr/bin/env bash
# Docker 镜像的生命周期演练：在一台装有 Docker 的 Linux 主机（通常是 Docker-in-Docker 容器）上，
# 用导出的镜像包走完导入 → 运行 → 端口映射与数据卷 → 运行身份 → 重启与异常拉起 →
# 带入旧版配置（手册里 Docker 方式的命令）→ 换镜像重建（升级与回滚）→ 卸载。由 test_package_docker.sh 调用；
# 这只是构建机上的验证，不能替代麒麟实机验收。
#
#   container_docker_lifecycle.sh <镜像包文件名（位于 /dist）> <是否执行真实分析 0|1> [数据库主机别名地址]
#
# 第三个参数给出时，把它作为 host.docker.internal 写进服务容器，真实链路用它访问构建机上的数据库。
set -u

ARCHIVE="/dist/$1"
REAL="${2:-0}"
HOST_IP="${3:-}"
NAME=deepanalyze-mcp-e2e
DATA=/srv/da-e2e-data
PORT=18400
PASSWORD=e2e-admin-password
PASS=0
FAIL=0
STARTED_AT="$SECONDS"
RUN_EXTRA=()
[ "$REAL" = 1 ] && RUN_EXTRA+=(-v /secrets:/secrets:ro)
[ -n "$HOST_IP" ] && RUN_EXTRA+=(--add-host "host.docker.internal:$HOST_IP")
# 验收脚本位于宿主机的 /tools：服务容器里也要能看到它（只读）。
RUN_EXTRA+=(-v /tools:/tools:ro)
TAG=""
IMAGE_PYTHON=/opt/deepanalyze-mcp/current/runtime/bin/python3.12
# 真实分析用的问题须是构建机上的测试库答得出来的（customs_declarations 只有 2026-01-26 至 2026-04-25 的数据），
# 并且避开应用对“月度比较”的专门规则：各月覆盖天数不同时月总量不可比，模型常因此把后续任务判为受阻、不出成稿。
# 问题超出数据范围时同样不出报告。这里用企业排名。
QUESTION="${QUESTION:-统计 customs_declarations 表中报关单数量最多的前 10 家企业（company_name），列出企业名称和报关单数量，绘制条形图，并输出 Markdown 与 PDF 报告。}"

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

health_state() { docker inspect -f '{{.State.Health.Status}}' "$1" 2>/dev/null; }
wait_healthy() {
  local deadline=$((SECONDS + ${2:-180}))
  while [ "$(health_state "$1")" != healthy ]; do
    if [ "$SECONDS" -ge "$deadline" ]; then
      echo "等待后仍未健康：$(health_state "$1")" >&2
      docker logs --tail 30 "$1" >&2 2>&1
      return 1
    fi
    sleep 2
  done
}
wait_unhealthy() {
  local deadline=$((SECONDS + ${2:-300}))
  while [ "$(health_state "$1")" != unhealthy ]; do
    if [ "$SECONDS" -ge "$deadline" ]; then
      echo "等待后仍不是 unhealthy：$(health_state "$1")" >&2
      docker logs --tail 30 "$1" >&2 2>&1
      return 1
    fi
    sleep 3
  done
}
http_code() { curl -s -o /dev/null -w '%{http_code}' --max-time 10 "$1"; }
port_ok() { [ "$(http_code "http://127.0.0.1:$1/healthz")" = 200 ]; }
cli() { docker exec "$NAME" deepanalyze-mcp "$@"; }
py() { docker exec -i "$NAME" deepanalyze-mcp python - < "$1"; }
# 在服务容器里执行一段用到管理接口客户端的检查脚本：公共部分与脚本拼接后经标准输入传入。
py_admin() {
  local container="$1" script="$2"
  shift 2
  cat /tmp/e2e-lib.py "$script" | docker exec -i "$container" deepanalyze-mcp python - "$@"
}
e2e() {
  docker exec "$NAME" deepanalyze-mcp python /tools/package_e2e.py \
    --base http://127.0.0.1:8300 --data-dir /data --admin-password "$PASSWORD" "$@"
}
uid_on_host() { stat -c %u "$1" 2>/dev/null; }
# 与文档里的安装语句一致：删除旧容器后用同一组参数重建。
run_service() {
  docker rm -f "$NAME" >/dev/null 2>&1 || true
  docker run -d --name "$NAME" --restart unless-stopped -p "$PORT:8300" -v "$DATA:/data" \
    ${RUN_EXTRA[@]+"${RUN_EXTRA[@]}"} "$1"
}
only_mapped_port() { ! docker port "$NAME" | grep -qv '^8300/tcp -> '; }
no_root_files() { ! find "$DATA" ! -uid 10001 | grep -q .; }
data_dir_owned() { [ "$(uid_on_host "$DATA")" = 10001 ] && [ "$(uid_on_host "$DATA/service/settings.json")" = 10001 ]; }
setup_token_matches_file() {
  local printed stored
  printed="$(cli setup-token)"
  stored="$(py /tmp/e2e-token.py)"
  [ -n "$printed" ] && [ "$printed" = "$stored" ]
}
# 经映射端口访问：概览里的 MCP 地址应按浏览器地址推导，监听项被环境变量接管、页面修改被拒绝。
mapped_address_ok() {
  cat /tmp/e2e-lib.py /tmp/e2e-mapped.py | docker run --rm -i --network host --entrypoint "$IMAGE_PYTHON" "$TAG" - \
    "http://127.0.0.1:$PORT" "$PASSWORD"
}
# 留下一个孤儿进程（父进程立即退出），等它结束后容器内不应有僵尸进程。
no_zombies_after_orphan() {
  docker exec "$NAME" bash -c 'sleep 3 >/dev/null 2>&1 </dev/null & disown; exit 0'
  sleep 8
  [ "$(py /tmp/e2e-zombies.py)" = 0 ]
}
stop_is_graceful() {
  local started=$SECONDS
  docker stop "$NAME" >/dev/null 2>&1 || return 1
  [ "$((SECONDS - started))" -lt 10 ] && [ "$(docker inspect -f '{{.State.ExitCode}}' "$NAME")" = 0 ] \
    && docker logs "$NAME" 2>&1 | grep -q "监督进程退出"
}
broken_stays_unhealthy() {
  run_service "${TAG}-broken" && wait_unhealthy "$NAME" 300
}
# doctor 的汇总行形如“合计：39 通过，0 提示，0 失败”，各项之间是中文逗号；按结尾整段匹配，避免把“10 失败”当成“0 失败”。
last_line_ends_with() {
  local last
  last="$(tail -n 1 "$1")"
  [[ "$last" == *"$2" ]]
}
# 从宿主机一侧强杀容器的主进程：相当于进程崩溃或被 OOM 杀掉。
# docker kill 与 docker stop 一样属于主动停止，重启策略不会拉起，不能用来模拟崩溃。
kill_main_process() {
  local pid
  pid="$(docker inspect -f '{{.State.Pid}}' "$1")"
  [ -n "$pid" ] && [ "$pid" != 0 ] && kill -9 "$pid"
}
restart_count_at_least() {
  local deadline=$((SECONDS + 120))
  while [ "$(docker inspect -f '{{.RestartCount}}' "$1" 2>/dev/null)" -lt "$2" ]; do
    if [ "$SECONDS" -ge "$deadline" ]; then return 1; fi
    sleep 1
  done
}
still_exited_after() {
  sleep "$1"
  [ "$(docker inspect -f '{{.State.Status}} {{.RestartCount}}' "$NAME")" = "exited $2" ]
}

cat > /tmp/e2e-lib.py <<'PYEOF'
import http.cookiejar
import json
import urllib.error
import urllib.request
from pathlib import Path

HEADER = {"x-requested-with": "deepanalyze-mcp", "Content-Type": "application/json"}


class Admin:
    def __init__(self, base):
        self.base = base.rstrip("/")
        self.jar = http.cookiejar.CookieJar()
        self.opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(self.jar))

    def call(self, method, path, body=None):
        data = None if body is None else json.dumps(body).encode()
        request = urllib.request.Request(self.base + path, data=data, method=method, headers=HEADER)
        with self.opener.open(request, timeout=60) as response:
            return json.loads(response.read() or b"null")

    def rejected(self, method, path, body):
        try:
            self.call(method, path, body)
        except urllib.error.HTTPError as error:
            return 400 <= error.code < 500
        return False


def start_time(pid):
    return Path(f"/proc/{pid}/stat").read_text().rsplit(")", 1)[1].split()[19]
PYEOF
cat > /tmp/e2e-token.py <<'PYEOF'
import json

print(json.load(open("/data/service/setup.token", encoding="utf-8"))["token"])
PYEOF
cat > /tmp/e2e-processes.py <<'PYEOF'
from pathlib import Path


def field(pid, name):
    for line in Path(f"/proc/{pid}/status").read_text().splitlines():
        if line.startswith(name + ":"):
            return line.split()[1:]


server = int(Path("/data/service/deepanalyze-mcp.python.pid").read_text())
pid1 = Path("/proc/1/cmdline").read_bytes().replace(b"\0", b" ").decode()
uid1, uid_server = field(1, "Uid")[1], field(server, "Uid")[1]
assert uid1 == uid_server == "10001", (uid1, uid_server)
assert "deepanalyze-mcp __supervise" in pid1, pid1
print("ok")
PYEOF
cat > /tmp/e2e-zombies.py <<'PYEOF'
from pathlib import Path

zombies = []
for entry in Path("/proc").iterdir():
    if not entry.name.isdigit():
        continue
    try:
        state = (entry / "stat").read_text().rsplit(")", 1)[1].split()[0]
    except (OSError, IndexError):
        continue
    if state == "Z":
        zombies.append(entry.name)
print(len(zombies))
PYEOF
cat > /tmp/e2e-mapped.py <<'PYEOF'
import sys

base, password = sys.argv[1].rstrip("/"), sys.argv[2]
admin = Admin(base)
admin.call("POST", "/admin/api/login", {"password": password})
overview = admin.call("GET", "/admin/api/overview")
assert overview["container"] is True, overview
assert overview["listen"] == {"host": "0.0.0.0", "port": 8300, "admin_port": None}, overview["listen"]
assert overview["connection"]["mcp_url"] == base + "/mcp", overview["connection"]
settings = admin.call("GET", "/admin/api/settings")
assert settings["container"] is True, settings
assert {"host", "port"} <= set(settings["env_locked"]), settings["env_locked"]
assert settings["values"]["port"] == 8300, settings["values"]
assert admin.rejected("PUT", "/admin/api/settings", {"port": 9555})
assert admin.rejected("PUT", "/admin/api/settings", {"host": "127.0.0.1"})
# 未被接管的项照常可改
changed = admin.call("PUT", "/admin/api/settings", {"max_concurrent_runs": 3})["state"]
assert changed["values"]["max_concurrent_runs"] == 3, changed["values"]
admin.call("POST", "/admin/api/logout")
print("ok")
PYEOF
cat > /tmp/e2e-restart.py <<'PYEOF'
import json
import sys
import time
import urllib.error
import urllib.request

base = "http://127.0.0.1:8300"
pid1_before = start_time(1)


def health():
    with urllib.request.urlopen(base + "/healthz", timeout=5) as response:
        return json.load(response)


before = health()["uptime_seconds"]
admin = Admin(base)
admin.call("POST", "/admin/api/login", {"password": sys.argv[1]})
admin.call("POST", "/admin/api/service/restart")
# 恢复的判定：先观察到中断、再次读到运行时长；或不经过中断但运行时长比请求之前短。
interrupted = False
deadline = time.time() + 300
while time.time() < deadline:
    time.sleep(1)
    try:
        after = health()["uptime_seconds"]
    except (urllib.error.URLError, OSError):
        interrupted = True  # 重启期间连不上属正常
        continue
    if interrupted or after < before:
        break
else:
    raise SystemExit("管理页请求重启后服务未在限定时间内恢复")
assert start_time(1) == pid1_before
print("ok")
PYEOF
# 自定义容器内端口的容器：首次设置、登录后核对设置接口与概览。
cat > /tmp/e2e-settings.py <<'PYEOF'
import sys

base, port, password = sys.argv[1].rstrip("/"), int(sys.argv[2]), sys.argv[3]
admin = Admin(base)
if not admin.call("GET", "/admin/api/state")["configured"]:
    token = json.load(open("/data/service/setup.token", encoding="utf-8"))["token"]
    admin.call("POST", "/admin/api/setup", {"setup_token": token, "password": password})
admin.call("POST", "/admin/api/login", {"password": password})
settings = admin.call("GET", "/admin/api/settings")
assert settings["container"] is True and settings["values"]["port"] == port, settings
assert "port" in settings["env_locked"] and settings["env_names"]["port"] == "DEEPANALYZE_MCP_PORT", settings
assert admin.call("GET", "/admin/api/overview")["listen"]["port"] == port
assert admin.rejected("PUT", "/admin/api/settings", {"port": 8300})
print("ok")
PYEOF

show "环境"
CGROUP="$(docker info --format '{{.CgroupVersion}}' 2>/dev/null)"
if [ -n "$CGROUP" ]; then CGROUP="v$CGROUP"; else CGROUP="（该版本不报告）"; fi
echo "      Docker：服务端 $(docker version --format '{{.Server.Version}}')，存储驱动 $(docker info --format '{{.Driver}}' 2>/dev/null)，cgroup $CGROUP"
echo "      内核：$(uname -srmo)"

show "导入镜像（交付的镜像包）"
mark
STEP_LOG=/tmp/load.log step "docker load" 0 docker load -i "$ARCHIVE"
TAG="$(sed -n 's/^Loaded image: //p' /tmp/load.log | head -n 1)"
WANT="deepanalyze-mcp:$(basename "$ARCHIVE" .tar.gz | sed -e 's/^deepanalyze-mcp-//' -e 's/-docker-linux-aarch64$//' -e 's/+/-/')"
step "镜像标签为 ${WANT}" 0 test "$TAG" = "$WANT"
echo "      导入用时 $((SECONDS - MARK)) 秒"
step "镜像为 linux/arm64" 0 test "$(docker image inspect -f '{{.Os}}/{{.Architecture}}' "$TAG")" = linux/arm64
IMAGE_CONFIG="$(docker image inspect -f '{{json .Config.Entrypoint}} {{json .Config.Cmd}} {{json .Config.Healthcheck.Test}} {{json .Config.ExposedPorts}}' "$TAG")"
step "入口为 deepanalyze-mcp serve，带健康检查与 8300 端口声明" 0 test "$IMAGE_CONFIG" = '["deepanalyze-mcp"] ["serve"] ["CMD","deepanalyze-mcp","healthcheck"] {"8300/tcp":{}}'
docker run --rm "$TAG" doctor >/tmp/doctor.log 2>&1; DOCTOR_RC=$?
if grep -qi "cgroup mountpoint" /tmp/doctor.log && [ "$DOCTOR_RC" != 0 ]; then
  # 20.10 之前的 Docker（18.09、19.03）不支持 cgroup v2：守护进程能启动、能导入镜像，但一运行容器就报
  # cgroup 挂载点不存在。这是构建机内核的限制而不是镜像的问题，后面的运行部分在这里无法验证。
  echo
  echo "注意：这台机器上的 Docker $(docker version --format '{{.Server.Version}}') 在当前内核上无法运行容器："
  tail -n 2 /tmp/doctor.log | sed 's/^/      /'
  echo "      导入部分 $PASS 项通过、$FAIL 项失败；运行部分（启动、端口映射、数据卷、重启、升级与回滚）没有验证，"
  echo "      须在实机上按验收清单确认。"
  echo "合计：导入部分 $PASS 项通过，$FAIL 项失败；运行部分未验证；总用时 $((SECONDS - STARTED_AT)) 秒"
  [ "$FAIL" = 0 ] && exit 3
  exit 1
fi
step "docker run --rm <镜像> doctor" 0 [ "$DOCTOR_RC" = 0 ]
step "doctor 全部通过" 0 last_line_ends_with /tmp/doctor.log "0 提示，0 失败"

show "首次运行：宿主机端口 ${PORT}，数据目录 ${DATA}（由 root 建立）"
mark
rm -rf "$DATA"
mkdir -p "$DATA"
chown 0:0 "$DATA"
chmod 755 "$DATA"
STEP_LOG=/tmp/run.log step "docker run -d -p $PORT:8300 -v $DATA:/data" 0 docker run -d --name "$NAME" --restart unless-stopped \
  -p "$PORT:8300" -v "$DATA:/data" ${RUN_EXTRA[@]+"${RUN_EXTRA[@]}"} "$TAG"
step "容器健康（镜像自带的健康检查）" 0 wait_healthy "$NAME" 180
echo "      启动用时 $((SECONDS - MARK)) 秒"
step "宿主机端口 $PORT 可访问" 0 port_ok "$PORT"
step "只映射了容器的 8300 端口" 0 only_mapped_port
step "镜像不携带任何账号配置或令牌" 0 docker exec "$NAME" bash -c 'test ! -e /data/configs/mcp/model_providers.json && test ! -e /data/service/tokens.json && test ! -e /data/service/admin.json'
step "setup-token 输出的令牌与数据目录里保存的一致" 0 setup_token_matches_file
step "管理页、管理接口、令牌与 MCP 工具" 0 e2e
STEP_LOG=/tmp/token-after.log step "管理员口令设置后 setup-token 退出码为 0" 0 cli setup-token
step "提示当前没有待使用的设置令牌" 0 grep -q "没有待使用的一次性设置令牌" /tmp/token-after.log

show "运行身份与数据卷"
step "容器的 1 号进程是监督进程，服务进程与它都以服务账户（UID 10001）运行" 0 py /tmp/e2e-processes.py
step "宿主机数据目录及其中的文件归服务账户所有" 0 data_dir_owned
step "数据目录里没有属于 root 的文件" 0 no_root_files
STEP_LOG=/tmp/status.log step "status" 0 cli status
step "status 说明运行方式为容器" 0 grep -q "运行方式：容器" /tmp/status.log
step "status 健康检查通过" 0 grep -q "健康检查：通过" /tmp/status.log
step "doctor" 0 cli doctor

show "端口映射下的对外地址与页面设置"
step "经映射端口访问：MCP 地址按浏览器地址推导；监听项由环境变量接管，页面修改被拒绝" 0 mapped_address_ok

show "重启：管理页按钮、主进程被强杀、docker stop/start"
step "管理页“重启服务”后恢复，容器与 1 号进程不变" 0 py_admin "$NAME" /tmp/e2e-restart.py "$PASSWORD"
RESTARTS="$(docker inspect -f '{{.RestartCount}}' "$NAME")"
step "从宿主机强杀容器主进程（相当于进程崩溃或被 OOM 杀掉）" 0 kill_main_process "$NAME"
step "重启策略自动拉起新的容器实例" 0 restart_count_at_least "$NAME" $((RESTARTS + 1))
step "拉起后健康" 0 wait_healthy "$NAME" 180
step "数据保留：管理员口令仍可登录" 0 e2e
step "docker stop 在宽限期之前正常退出（退出码 0）" 0 stop_is_graceful
RESTARTS="$(docker inspect -f '{{.RestartCount}}' "$NAME")"
step "docker stop 属于主动停止：5 秒后仍是 exited，未被自动拉起" 0 still_exited_after 5 "$RESTARTS"
step "docker start" 0 docker start "$NAME"
step "启动后健康" 0 wait_healthy "$NAME" 180

show "root 用 docker exec 写数据目录（不得留下属于 root 的文件）"
CLI_TOKEN="$(cli token create --name 验收 2>/dev/null | sed -n 's/^token: //p' | head -n 1)"
step "命令行创建的令牌能通过 MCP 认证" 0 cli smoke --url http://127.0.0.1:8300/mcp --token "$CLI_TOKEN"
step "令牌文件归服务账户所有" 0 test "$(uid_on_host "$DATA/service/tokens.json")" = 10001
step "数据目录里仍没有属于 root 的文件" 0 no_root_files
STEP_LOG=/tmp/configure.log step "容器内 configure --port 被拒绝" 1 cli configure --port 1234
step "提示改用环境变量重新创建容器" 0 grep -q "DEEPANALYZE_MCP_PORT" /tmp/configure.log
STEP_LOG=/tmp/start.log step "容器内 start 被拒绝" 1 cli start
step "提示改用 docker start" 0 grep -q "docker start" /tmp/start.log

show "1 号进程回收孤儿进程"
step "孤儿进程结束后不残留僵尸进程" 0 no_zombies_after_orphan

show "自定义容器内端口与具名卷"
IPORT=9000
PORT2=18401
VOL=deepanalyze-mcp-e2e-vol
docker volume rm "$VOL" >/dev/null 2>&1 || true
step "docker run -e DEEPANALYZE_MCP_PORT=$IPORT -p $PORT2:$IPORT -v $VOL:/data" 0 docker run -d --name "$NAME-2" \
  -p "$PORT2:$IPORT" -e "DEEPANALYZE_MCP_PORT=$IPORT" -v "$VOL:/data" "$TAG"
step "健康检查跟随环境变量指定的端口" 0 wait_healthy "$NAME-2" 180
step "宿主机端口 $PORT2 可访问" 0 port_ok "$PORT2"
step "具名卷带入了镜像里的初始设置" 0 docker exec "$NAME-2" test -s /data/service/settings.json
step "设置接口：端口为 ${IPORT}、被环境变量接管、容器模式" 0 py_admin "$NAME-2" /tmp/e2e-settings.py "http://127.0.0.1:$IPORT" "$IPORT" "$PASSWORD"
docker rm -f "$NAME-2" >/dev/null 2>&1
docker volume rm "$VOL" >/dev/null 2>&1

show "以 --user 指定用户运行"
DATA_U="${DATA}-user"
PORT3=18402
rm -rf "$DATA_U"
mkdir -p "$DATA_U"
STEP_LOG=/tmp/user.log step "root 建立的目录配 --user 1000:1000：明确失败" 1 docker run --rm --user 1000:1000 -v "$DATA_U:/data" "$TAG"
step "失败信息说明数据目录不可写" 0 grep -q "不可写" /tmp/user.log
step "失败信息提示让容器以 root 启动可自动修正属主" 0 grep -q "root 启动" /tmp/user.log
chown -R 10001:10001 "$DATA_U"
step "目录属主为服务账户时，--user 10001:10001 正常运行" 0 docker run -d --name "$NAME-3" --user 10001:10001 \
  -p "$PORT3:8300" -v "$DATA_U:/data" "$TAG"
step "以指定用户运行时同样健康" 0 wait_healthy "$NAME-3" 180
step "宿主机端口 $PORT3 可访问" 0 port_ok "$PORT3"
docker rm -f "$NAME-3" >/dev/null 2>&1
rm -rf "$DATA_U"

if [ "$REAL" = 1 ]; then
  show "真实链路：模型接口 + 数据库 + 一次完整分析"
  if [ -n "$HOST_IP" ]; then
    # 模型是否交付成稿有随机性：任务计划没通过应用校验（约 20 秒结束、一个任务都没登记），或中途把任务判为受阻、
    # 不出报告。这两种都是模型侧的原因，与镜像无关，只对它们再提交一次；连通、协议、下载等失败照常判为失败。
    real_link() {
      local attempt
      for attempt in 1 2; do
        if e2e --models /secrets/model_providers.json --db /secrets/database_connections.json \
             --db-host host.docker.internal --question "$QUESTION" >/tmp/real-link.log 2>&1; then
          return 0
        fi
        if [ "$attempt" = 1 ] && grep -qE "分析实际执行：已验收任务 0/0|失败  生成 Markdown 或 PDF 报告" /tmp/real-link.log; then
          echo "      第 1 次提交没有交付成稿报告（模型侧的原因，与镜像无关）：$(grep -E '分析实际执行|生成 Markdown 或 PDF 报告' /tmp/real-link.log | head -n 2 | tr '\n' ' ')"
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
  else
    echo "      未提供数据库主机别名，跳过（该环境里 host.docker.internal 不可解析）"
  fi
fi

show "带入旧版配置（手册里 Docker 方式的命令）"
# 与手册一致：在宿主机上 docker stop → 把旧版账户目录里的各项复制到数据目录的 configs/mcp → 改属主 10001:10001 → docker start。
IMAGE_APP=/opt/deepanalyze-mcp/current/demo/chat
OLDROOT=/srv/old-backup
OLDACCT="$OLDROOT/configs/oldacct"
NEWROOT="$DATA/configs/mcp"
CARRY_ITEMS=(model_providers.json database_connections.json business_knowledge table_descriptions confirmed_dictionary.sqlite3
             current_database_knowledge.json current_database_knowledge_sources.json database_knowledge_base.json
             data_dictionary_knowledge_base.json knowledge_settings.json datasource_memory.json tactics)
carry_admin() { docker exec -e CARRY_ADMIN_PASSWORD="$PASSWORD" "$NAME" deepanalyze-mcp python /tools/config_carry_admin.py http://127.0.0.1:8300 /data "$@"; }
carry_models() { carry_admin models | grep -q "$1"; }
carry_sources() { carry_admin sources | grep -q "$1"; }
carry_stats() { carry_admin stats | grep -q "$1"; }
carry_mcp_sources() { carry_admin mcp-sources | grep -q "mcp_sources=2 types=maxcompute:1,postgresql:1 maxcompute_described_by=endpoint+project"; }
# 配置文件服务账户读不了时，数据源页面给出的原因（手册里引用的文字）。
carry_db_unreadable() { carry_admin sources | grep -q "数据库配置读取失败.*未覆盖原配置"; }
copy_carry_items() {
  local name
  mkdir -p "$NEWROOT"
  for name in "${CARRY_ITEMS[@]}"; do
    if [ -e "$OLDACCT/$name" ]; then cp -a "$OLDACCT/$name" "$NEWROOT/"; else echo "旧版本里没有 ${name}，跳过"; fi
  done
}
rm -rf "$OLDROOT"
mkdir -p "$OLDROOT/configs"
printf '\357\273\277表名,字段名,数据类型,代码枚举,精度\nKDECLX,DECL_MODE,CHAR(1),0,0\nKDECLX,DECL_NO,CHAR(18),,0\n' >"$OLDROOT/sample_a.csv"
step "造出旧版账户的配置与知识库（合成数据，写在宿主机的临时目录里）" 0 docker run --rm --entrypoint bash -v "$OLDROOT:/old" -v /tools:/tools:ro \
  -e PYTHONPATH="$IMAGE_APP" -w "$IMAGE_APP" "$TAG" -c \
  '"$1" -m business_knowledge --root /old/configs/oldacct/business_knowledge import /old/sample_a.csv --namespace demo >/dev/null && "$1" -B /tools/config_carry_seed.py synthetic /old/configs/oldacct >/dev/null' _ "$IMAGE_PYTHON"
chown -R root:root "$OLDROOT"
chmod -R go-rwx "$OLDROOT"
step "docker stop" 0 docker stop "$NAME"
step "逐项复制到数据目录的 configs/mcp（旧版本里没有的项跳过）" 0 copy_carry_items
step "改属主为 10001:10001" 0 chown -R 10001:10001 "$NEWROOT"
step "docker start" 0 docker start "$NAME"
step "启动后健康" 0 wait_healthy "$NAME" 180
step "管理接口列出了带入的模型（2 个，已选用 1 个），密钥被遮蔽" 0 carry_models 'analysis_providers=2 selected=yes masked=yes'
step "管理接口列出了带入的数据源（MaxCompute 与 PostgreSQL 各 1 个），密码被遮蔽" 0 carry_sources 'sources=2 types=maxcompute:1,postgresql:1 masked=yes'
step "MCP 工具 list_data_sources 列出带入的数据源，MaxCompute 按服务 Endpoint 与 Project 表述" 0 carry_mcp_sources
step "以服务账户身份读出带入的配置：模型、数据源、字典、业务记忆、已发布战法、已确认的表业务描述" 0 docker exec --user 10001:10001 \
  -e PYTHONPATH="$IMAGE_APP" -w "$IMAGE_APP" "$NAME" deepanalyze-mcp python -B /tools/config_carry_check.py /data/configs/mcp
step "带入的业务知识库：1 个文档" 0 carry_stats 'documents=1 ready=1 failed=0 entries=2'
step "数据目录里没有属于 root 的文件" 0 no_root_files

show "反例：配置文件复制后忘了改属主（Docker 方式）"
docker stop "$NAME"
for name in model_providers.json database_connections.json; do
  cp -a "$OLDACCT/$name" "$NEWROOT/$name"
  chown root:root "$NEWROOT/$name"
  chmod 600 "$NEWROOT/$name"
done
docker start "$NAME"
step "服务本身仍健康" 0 wait_healthy "$NAME" 180
step "模型页是空的（手册里写的现象）" 0 carry_models 'analysis_providers=0 selected=no'
step "数据源页提示“数据库配置读取失败……未覆盖原配置”（手册里引用的文字）" 0 carry_db_unreadable
step "补改属主并重启" 0 bash -c 'chown -R 10001:10001 "$1" && docker restart "$2" >/dev/null' _ "$NEWROOT" "$NAME"
step "重启后健康" 0 wait_healthy "$NAME" 180
step "模型恢复显示" 0 carry_models 'analysis_providers=2 selected=yes masked=yes'
step "数据源恢复显示" 0 carry_sources 'sources=2 types=maxcompute:1,postgresql:1 masked=yes'
step "数据目录里没有留下属于 root 的文件" 0 no_root_files

show "换镜像重建容器（升级与回滚）"
NEXT="${TAG}-next"
docker tag "$TAG" "$NEXT"
mark
step "删除旧容器，用新镜像和同一组参数重建" 0 run_service "$NEXT"
echo "      重建用时 $((SECONDS - MARK)) 秒"
step "重建后健康" 0 wait_healthy "$NAME" 180
step "管理员口令保留：登录与工具自检通过" 0 e2e
step "换镜像重建后带入的模型与数据源仍在" 0 carry_sources 'sources=2 types=maxcompute:1,postgresql:1 masked=yes'
step "升级前创建的访问令牌仍有效" 0 cli smoke --url http://127.0.0.1:8300/mcp --token "$CLI_TOKEN"
mkdir -p /tmp/broken
cat > /tmp/broken/Dockerfile <<EOF
FROM $TAG
RUN printf '%s\n' "raise SystemExit('演练用镜像：故意无法启动')" \
      | cat - /opt/deepanalyze-mcp/releases/*/mcp_service/__main__.py > /tmp/broken.py \
      && mv /tmp/broken.py /opt/deepanalyze-mcp/releases/*/mcp_service/__main__.py
EOF
STEP_LOG=/tmp/broken-build.log step "制作无法启动的演练用镜像" 0 docker build -q -t "${TAG}-broken" /tmp/broken
step "无法启动的镜像：容器仍在运行但健康检查为 unhealthy" 0 broken_stays_unhealthy
step "回滚：用原镜像重建后恢复" 0 run_service "$TAG"
step "回滚后健康" 0 wait_healthy "$NAME" 180
step "回滚后管理员口令与数据仍在" 0 e2e

show "重置口令与卸载"
step "reset-admin --yes" 0 cli reset-admin --yes
step "新的设置令牌归服务账户所有" 0 test "$(uid_on_host "$DATA/service/setup.token")" = 10001
step "数据目录里仍没有属于 root 的文件" 0 no_root_files
step "docker rm -f" 0 docker rm -f "$NAME"
step "docker rmi" 0 docker rmi "$TAG" "$NEXT" "${TAG}-broken"
step "宿主机数据目录保留（是否删除由使用者决定）" 0 test -s "$DATA/service/tokens.json"
rm -rf "$DATA" "$OLDROOT" /tmp/broken /tmp/e2e-*.py /tmp/load.log /tmp/run.log /tmp/doctor.log /tmp/status.log /tmp/token-after.log \
  /tmp/configure.log /tmp/start.log /tmp/user.log /tmp/broken-build.log

echo
echo "合计：$PASS 项通过，$FAIL 项失败；总用时 $((SECONDS - STARTED_AT)) 秒"
[ "$FAIL" -eq 0 ]
