#!/bin/bash
# ============================================================================
# fix_container_odps.sh — 内网 DeepAnalyze 容器 ODPS 私网 Endpoint 一键修复
#
# 做五件事（全部幂等，可重复执行）：
#   1. 从容器已保存数据源中自动提取 ODPS Endpoint 域名（也可命令行手动传入）
#   2. 诊断：分别测试宿主机与容器内的 DNS 解析 + TCP 连通，明确故障层
#   3. 若「宿主机能解析、容器不能」→ 把域名->IP 映射写进容器 /etc/hosts
#   4. 给容器内 backend.py 注入 Endpoint 网络 DNS/TCP 自动诊断补订（重启后报错可直接定位故障层）
#   5. 若脚本同目录存在 frontend-next.tgz → 替换容器内前端 .next 产物
#      （含修复：启动新分析后右侧运行轨迹不再回填显示上一轮超时任务）
#
# 用法（必须用 sudo 运行；域名参数可选，多个用空格分隔）：
#   sudo bash fix_container_odps.sh
#   sudo bash fix_container_odps.sh service.cn-zhongwei-hg-d01.odps.ops.bigdata-sc.hg.cn
#
# 注意：容器 docker restart 后 /etc/hosts 会被 Docker 重新生成，
#       本脚本会在重启后自动重写映射；但 `docker rm` 重建容器后需要重跑本脚本，
#       或重建时用 --add-host=<域名>:<IP> 持久化。
# ============================================================================
set -uo pipefail

CONTAINER="${CONTAINER:-deepanalyze-local}"
BACKEND_PATH="/app/demo/chat/backend.py"

step() { echo; echo "======== $* ========"; }

docker_ok() { docker ps --format '{{.Names}}' | grep -qx "$1"; }

if ! docker_ok "$CONTAINER"; then
  echo "错误：容器 $CONTAINER 未在运行。先执行: sudo docker start $CONTAINER" >&2
  exit 1
fi

# ---------------------------------------------------------------------------
step "1/7 收集 ODPS Endpoint 域名"
# ---------------------------------------------------------------------------
DOMAINS=""
for a in "$@"; do DOMAINS="$DOMAINS $a"; done

AUTO_DOMAINS=$(docker exec "$CONTAINER" bash -c \
  "grep -rhoE '\"endpoint\"[[:space:]]*:[[:space:]]*\"https?://[^\"]+\"' /app/demo/chat/configs 2>/dev/null \
   | sed -E 's#.*https?://([^/\"]+).*#\\1#' | sort -u" 2>/dev/null || true)
for d in $AUTO_DOMAINS; do
  case " $DOMAINS " in *" $d "*) ;; *) DOMAINS="$DOMAINS $d" ;; esac
done

DOMAINS=$(echo "$DOMAINS" | tr ' ' '\n' | sed '/^$/d' | sort -u)
if [ -z "$DOMAINS" ]; then
  echo "未发现任何 ODPS Endpoint 域名。请把域名作为参数传入，例如："
  echo "  sudo bash $0 service.cn-zhongwei-hg-d01.odps.ops.bigdata-sc.hg.cn"
  exit 1
fi
echo "发现域名："
echo "$DOMAINS" | sed 's/^/  - /'

# ---------------------------------------------------------------------------
step "2/7 DNS / TCP 诊断（宿主机 vs 容器内）"
# ---------------------------------------------------------------------------
declare -A HOSTMAP

for d in $DOMAINS; do
  C_DNS=$(docker exec "$CONTAINER" python -c "
import socket
try:
    print(socket.gethostbyname('$d'))
except Exception:
    print('FAIL')
" 2>/dev/null || echo FAIL)

  H_DNS=$(getent hosts "$d" 2>/dev/null | awk 'NR==1{print $1}')
  [ -z "$H_DNS" ] && H_DNS="FAIL"

  echo "  $d"
  echo "      容器内 DNS: $C_DNS"
  echo "      宿主机 DNS: $H_DNS"

  if [ "$C_DNS" = "FAIL" ] && [ "$H_DNS" != "FAIL" ]; then
    HOSTMAP[$d]="$H_DNS"
    echo "      -> 容器解析失败但宿主机正常，稍后写入容器 /etc/hosts"
  elif [ "$C_DNS" = "FAIL" ] && [ "$H_DNS" = "FAIL" ]; then
    echo "      -> 宿主机也解析不了：需在宿主机 /etc/resolv.conf 配置能解析该私有域的内网 DNS 后重跑本脚本"
  fi
done

# ---------------------------------------------------------------------------
step "3/7 写入容器 /etc/hosts 映射（仅当容器 DNS 失败而宿主机正常）"
# ---------------------------------------------------------------------------
if [ "${#HOSTMAP[@]:-0}" -eq 0 ] 2>/dev/null || [ -z "${HOSTMAP+x}" ]; then
  echo "无需写入（容器 DNS 正常，或宿主机也解析不了）。"
fi
apply_hosts() {
  if [ "${#HOSTMAP[@]:-0}" -eq 0 ] 2>/dev/null || [ -z "${HOSTMAP+x}" ]; then
    echo "  （无映射需要写入）"
    return 0
  fi
  local applied=0
  for d in "${!HOSTMAP[@]}"; do
    docker exec "$CONTAINER" bash -c \
      "grep -qE ' $d( |\$)' /etc/hosts 2>/dev/null || echo '${HOSTMAP[$d]} $d' >> /etc/hosts"
    echo "  已写入: ${HOSTMAP[$d]} $d"
    applied=1
  done
  [ "$applied" -eq 0 ] && echo "  （无映射需要写入）"
  return 0
}
apply_hosts

# ---------------------------------------------------------------------------
step "4/7 容器内 TCP 连通复测"
# ---------------------------------------------------------------------------
for d in $DOMAINS; do
  docker exec "$CONTAINER" python -c "
import socket
for port in (443, 80):
    try:
        s = socket.create_connection(('$d', port), timeout=3)
        s.close()
        print('  $d TCP %d 可达' % port)
        break
    except Exception as e:
        print('  $d TCP %d 失败: %s' % (port, type(e).__name__))
" 2>/dev/null || echo "  $d 复测执行失败"
done
echo "（若 DNS 已通但 TCP 仍超时：检查宿主机到该网段的路由、firewalld 是否拦截 docker0："
echo "  sudo firewall-cmd --list-all ；必要时 sudo firewall-cmd --zone=trusted --add-interface=docker0 --permanent && sudo firewall-cmd --reload ）"

# ---------------------------------------------------------------------------
step "5/7 注入 backend.py Endpoint 诊断补订（幂等，自动备份原文件）"
# ---------------------------------------------------------------------------
docker exec -i "$CONTAINER" python - <<'PYEOF'
import shutil
import sys
import time

path = "/app/demo/chat/backend.py"
with open(path, encoding="utf-8") as f:
    src = f.read()

if "_diagnose_odps_endpoint_error" in src:
    print("补订已存在，跳过注入。")
    sys.exit(0)

import_marker = "from urllib.parse import quote\n"
if import_marker not in src:
    print("错误：未找到 urllib 导入锚点，文件版本不符，放弃修改。")
    sys.exit(1)

func_marker = "def format_db_error(exc: Exception, db_type: Optional[str]) -> str:"
if func_marker not in src:
    print("错误：未找到 format_db_error 锚点，文件版本不符，放弃修改。")
    sys.exit(1)

old_branch = (
    '        if "endpoint" in lower or "service" in lower or "connection" in lower or "timed out" in lower:\n'
    '            return "ODPS 服务 Endpoint 无法连接，请检查当前容器到私网/VPC Endpoint 的路由、DNS 与白名单"'
)
if old_branch not in src:
    print("错误：未找到 endpoint 错误分支锚点，文件版本不符，放弃修改。")
    sys.exit(1)

diag_func = '''_ODPS_ENDPOINT_DIAGNOSTIC_TIMEOUT = 3.0


def _diagnose_odps_endpoint_error(raw_message: str) -> str:
    """从 ODPS 连接异常中提取 Endpoint 并做容器内 DNS/TCP 探测，生成可直接定位故障层的诊断。

    只探测元数据：域名解析结果与 TCP 端口连通性，不发送任何业务数据或凭据。
    """
    match = re.search(r"https?://[A-Za-z0-9.\\-:\\[\\]]+", raw_message)
    if not match:
        return ""
    try:
        parsed = urlparse(match.group(0).rstrip(".,;，。；)）"))
    except Exception:
        return ""
    host = str(parsed.hostname or "").strip()
    if not host:
        return ""
    port = parsed.port or (443 if parsed.scheme == "https" else 80)
    notes: List[str] = []
    try:
        addr_items = socket.getaddrinfo(host, port, proto=socket.IPPROTO_TCP)
        addrs: List[str] = []
        for item in addr_items:
            ip = str(item[4][0])
            if ip not in addrs:
                addrs.append(ip)
    except Exception as dns_exc:
        return (
            f"诊断：DNS 解析 {host} 失败（{dns_exc.__class__.__name__}: {str(dns_exc)[:80]}）。"
            "容器内无法解析该域名：请确认宿主机 DNS 可解析后在 /etc/hosts 固定映射，"
            "或 docker run 加 --dns 指定内网 DNS，或改用 --network host"
        )
    notes.append(f"DNS 解析 {host} → {'、'.join(addrs[:3])}")
    tcp_errors: List[str] = []
    for ip in addrs[:2]:
        try:
            with socket.create_connection((ip, port), timeout=_ODPS_ENDPOINT_DIAGNOSTIC_TIMEOUT):
                notes.append(f"TCP {ip}:{port} 可达，网络通路正常；失败发生在 TLS/鉴权/白名单层，请核对 Project 白名单中的 VPC 来源 IP")
                return "诊断：" + "；".join(notes)
        except Exception as tcp_exc:
            tcp_errors.append(f"{ip}:{port} {tcp_exc.__class__.__name__}")
    notes.append(
        f"TCP 连接失败（{'；'.join(tcp_errors)}）。域名可解析但端口不通："
        "请检查宿主机到该网段的路由、麒麟 firewalld 是否拦截 docker0 转发，以及 Endpoint 是否为当前网络可达的私网/VPC 地址"
    )
    return "诊断：" + "；".join(notes)


'''

new_branch = (
    '        if "endpoint" in lower or "service" in lower or "connection" in lower or "timed out" in lower:\n'
    '            message = "ODPS 服务 Endpoint 无法连接，请检查当前容器到私网/VPC Endpoint 的路由、DNS 与白名单"\n'
    '            diagnosis = _diagnose_odps_endpoint_error(safe_message)\n'
    '            if diagnosis:\n'
    '                message = f"{message}。{diagnosis}"\n'
    '            return f"{message}（原始错误: {safe_message[:200]}）"'
)

src = src.replace(import_marker, "from urllib.parse import quote, urlparse\n", 1)
src = src.replace(func_marker, diag_func + func_marker, 1)
src = src.replace(old_branch, new_branch, 1)

backup = f"{path}.bak-{time.strftime('%Y%m%d%H%M%S')}"
shutil.copy2(path, backup)
with open(path, "w", encoding="utf-8") as f:
    f.write(src)
print(f"backend.py 补订注入完成，原文件已备份为 {backup}")
PYEOF

if [ $? -ne 0 ]; then
  echo "补订注入失败，跳过重启（网络映射仍已生效）。" >&2
  exit 1
fi

# ---------------------------------------------------------------------------
step "6/7 更新前端产物（可选：仅当脚本同目录存在 frontend-next.tgz）"
# ---------------------------------------------------------------------------
SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
FRONTEND_TGZ="$SCRIPT_DIR/frontend-next.tgz"
if [ -f "$FRONTEND_TGZ" ]; then
  docker cp "$FRONTEND_TGZ" "$CONTAINER:/tmp/frontend-next.tgz"
  docker exec "$CONTAINER" bash -c \
    "cd /app/demo/chat/frontend && rm -rf .next && tar -xzf /tmp/frontend-next.tgz && rm -f /tmp/frontend-next.tgz"
  echo "  前端 .next 产物已更新（含右侧运行轨迹修复）。"
else
  echo "  未找到 frontend-next.tgz，跳过前端更新（仅应用后端补订）。"
fi

# ---------------------------------------------------------------------------
step "7/7 重启容器并做健康检查"
# ---------------------------------------------------------------------------
docker restart "$CONTAINER" >/dev/null
echo "容器已重启，等待服务就绪..."
sleep 15

# 重启后 Docker 会重新生成 /etc/hosts，重写一次映射
apply_hosts

HEALTH=$(curl -s --max-time 8 http://127.0.0.1:18200/health || echo "UNREACHABLE")
echo "后端健康检查: $HEALTH"
case "$HEALTH" in
  UNREACHABLE)
    echo "健康检查未通过，查看日志: sudo docker logs --tail 50 $CONTAINER"
    exit 1
    ;;
  *)
    echo
    echo "全部完成。请在页面重试数据源上下文生成或 SQL 预览。"
    echo "若仍失败，新的错误提示会附带『诊断：DNS→…；TCP→…』信息，把完整提示发回即可继续定位。"
    echo
    echo "持久化建议（防止重建容器后失效）：重建容器时追加 --add-host=<域名>:<IP>，"
    echo "或在宿主机 /etc/resolv.conf 保证私有域 *.hg.cn 可解析后重建容器。"
    ;;
esac
