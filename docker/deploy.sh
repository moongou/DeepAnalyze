#!/usr/bin/env bash
# ==============================================================================
# DeepAnalyze Docker 一键部署 / 管理脚本
#
# 在目标机器上使用。把本脚本、镜像包(*.tar.gz)、deploy.env.example 放在同一目录。
#
# 常用：
#   bash deploy.sh            # 默认：未安装则 setup，已安装则 start
#   bash deploy.sh setup      # 加载镜像(离线/在线) + 创建并启动容器 + 健康检查
#   bash deploy.sh start      # 启动已存在的容器
#   bash deploy.sh stop       # 停止容器
#   bash deploy.sh restart    # 重启容器
#   bash deploy.sh status     # 容器状态 + 端口 + 健康
#   bash deploy.sh logs       # 查看日志（-f 跟随）
#   bash deploy.sh shell      # 进入容器 shell
#   bash deploy.sh upgrade <新镜像包>  # 导入新镜像并替换运行中的容器
#   bash deploy.sh uninstall  # 停止并删除容器（默认保留数据卷）
#   bash deploy.sh images     # 列出本地 DeepAnalyze 相关镜像
#   bash deploy.sh clean-images  # 清理悬空(dangling)镜像
#
# 取镜像的优先顺序：
#   1) 本目录下有 *.tar.gz 离线包 -> docker load 导入（默认，离线友好）
#   2) 没有 tar 包但能联网且设置了 IMAGE_TAG -> docker pull
#   3) 设置了 BUILD_CONTEXT 指向项目源码 -> 本地 docker build
# ==============================================================================
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

# ---- 默认配置（可被 deploy.env 覆盖）----
IMAGE_TAG="deepanalyze:latest"
CONTAINER_NAME="deepanalyze"
RESTART_POLICY="unless-stopped"
PORT_FRONTEND="4000:4000"
PORT_BACKEND="8200:8200"
PORT_FILESERVER="8100:8100"
DATA_DIR=""
COMPUTE_BACKEND="cpu"
MODEL_BASE_URL="https://api.openai.com/v1"
MODEL_NAME="gpt-5"
MODEL_API_KEY=""
TZ="Asia/Shanghai"
BUILD_CONTEXT=""
OFFLINE_MODE="1"

# 可选 Mongo
DEEPANALYZE_MONGO_URI="${DEEPANALYZE_MONGO_URI:-}"
DEEPANALYZE_MONGO_DB="${DEEPANALYZE_MONGO_DB:-}"

# 读取配置文件
ENV_FILE="${DEPLOY_ENV:-$SCRIPT_DIR/deploy.env}"
if [[ -f "$ENV_FILE" ]]; then
  # shellcheck disable=SC1090
  set -a; source "$ENV_FILE"; set +a
fi

# ---- 颜色 ----
if [[ -t 1 ]]; then
  C_RESET=$'\033[0m'; C_GREEN=$'\033[32m'; C_RED=$'\033[31m'
  C_YELLOW=$'\033[33m'; C_BLUE=$'\033[34m'; C_BOLD=$'\033[1m'
else
  C_RESET=""; C_GREEN=""; C_RED=""; C_YELLOW=""; C_BLUE=""; C_BOLD=""
fi
ok()    { echo "${C_GREEN}[OK]${C_RESET} $*"; }
warn()  { echo "${C_YELLOW}[WARN]${C_RESET} $*"; }
err()   { echo "${C_RED}[ERROR]${C_RESET} $*" >&2; }
info()  { echo "${C_BLUE}[INFO]${C_RESET} $*"; }
die()   { err "$*"; exit 1; }

# ---- 前置检查 ----
check_docker() {
  if ! command -v docker >/dev/null 2>&1; then
    die "未检测到 docker。请先安装 Docker（https://docs.docker.com/engine/install/）。"
  fi
  if ! docker info >/dev/null 2>&1; then
    die "docker daemon 未运行或当前用户无权限。请启动 docker，或将用户加入 docker 组：sudo usermod -aG docker \$USER && 重新登录。"
  fi
}

# 容器内端口提取（用于健康检查）
container_port() {
  local mapping="$1"
  echo "${mapping%%:*}"
}

# ---- 获取镜像：离线包 > 在线拉取 > 本地构建 ----
ensure_image() {
  if docker image inspect "$IMAGE_TAG" >/dev/null 2>&1; then
    ok "镜像已存在: $IMAGE_TAG"
    return 0
  fi

  # 1) 离线包导入
  local found_tar=""
  local shasum_file=""
  while IFS= read -r f; do
    if [[ -z "$found_tar" ]]; then found_tar="$f"; fi
  done < <(find "$SCRIPT_DIR" -maxdepth 1 -type f \( -name '*.tar.gz' -o -name '*.tgz' \) 2>/dev/null)

  if [[ -n "$found_tar" ]]; then
    info "发现离线镜像包: $found_tar"
    # 优先寻找同名 .sha256
    local sum_candidate="${found_tar}.sha256"
    [[ -f "$sum_candidate" ]] || sum_candidate="$(find "$SCRIPT_DIR" -maxdepth 1 -name '*.sha256' | head -n1)"
    if [[ -n "$sum_candidate" && -f "$sum_candidate" ]]; then
      info "校验 SHA256: $sum_candidate"
      if command -v sha256sum >/dev/null 2>&1; then
        (cd "$SCRIPT_DIR" && sha256sum -c "$(basename "$sum_candidate")") || die "校验未通过，拒绝导入镜像"
      else
        (cd "$SCRIPT_DIR" && shasum -a 256 -c "$(basename "$sum_candidate")") || die "校验未通过，拒绝导入镜像"
      fi
    fi
    info "导入镜像中（较大文件可能需要几分钟）..."
    case "$found_tar" in
      *.tar.gz|*.tgz) gunzip -c "$found_tar" | docker load ;;
      *.tar)          docker load -i "$found_tar" ;;
    esac
    if docker image inspect "$IMAGE_TAG" >/dev/null 2>&1; then
      ok "离线镜像导入成功: $IMAGE_TAG"
      return 0
    fi
    warn "导入完成但未找到 $IMAGE_TAG，可能包内 tag 不同。运行 docker images 查看。"
    return 1
  fi

  [[ "$OFFLINE_MODE" == "1" ]] && die "离线模式没有找到已安装镜像或离线包，禁止联网拉取和构建。"

  # 2) 在线拉取
  if [[ "$IMAGE_TAG" == */* ]]; then
    info "尝试在线拉取镜像: $IMAGE_TAG"
    if docker pull "$IMAGE_TAG"; then
      ok "拉取成功"
      return 0
    fi
    warn "拉取失败，将尝试本地构建。"
  fi

  # 3) 本地构建
  if [[ -n "$BUILD_CONTEXT" && -d "$BUILD_CONTEXT" ]]; then
    info "从源码本地构建镜像: $BUILD_CONTEXT"
    local df="$BUILD_CONTEXT/docker/Dockerfile.local"
    docker build -t "$IMAGE_TAG" -f "$df" "$BUILD_CONTEXT" || die "本地构建失败"
    ok "构建成功"
    return 0
  fi

  die "无法获取镜像 $IMAGE_TAG：本目录无离线包、未配置可拉取的远程仓库、BUILD_CONTEXT 未指向源码目录。"
}

# ---- 组装 docker run 参数 ----
build_run_args() {
  local args=()
  args+=(--name "$CONTAINER_NAME")
  args+=(--restart "$RESTART_POLICY")
  args+=(-d)
  args+=(-p "$PORT_FRONTEND")
  args+=(-p "$PORT_BACKEND")
  args+=(-p "$PORT_FILESERVER")

  # 数据持久化
  local part
  for part in configs workspace projects logs state yutu_backups; do
    if [[ -n "$DATA_DIR" ]]; then
      mkdir -p "$DATA_DIR/$part"
      args+=(--mount "type=bind,source=$DATA_DIR/$part,target=/app/demo/chat/$part")
    else
      args+=(--mount "type=volume,source=deepanalyze-$part,target=/app/demo/chat/$part")
    fi
  done
  args+=(--pull never)
  args+=(-e "DEEPANALYZE_OFFLINE=$OFFLINE_MODE")
  args+=(-e "DEEPANALYZE_DB_PATH=/app/demo/chat/state/deepanalyze.db")

  # 环境变量
  args+=(-e "TZ=$TZ")
  args+=(-e "DEEPANALYZE_COMPUTE_BACKEND=$COMPUTE_BACKEND")
  args+=(-e "DEEPANALYZE_STARTUP_MODE=cpu_only")
  args+=(-e "DEEPANALYZE_DEFAULT_PROVIDER_TYPE=openai")
  args+=(-e "DEEPANALYZE_DEFAULT_MODEL_BASE_URL=$MODEL_BASE_URL")
  args+=(-e "DEEPANALYZE_DEFAULT_MODEL_NAME=$MODEL_NAME")
  args+=(-e "NEXT_PUBLIC_AI_API_URL=$MODEL_BASE_URL")
  args+=(-e "NEXT_PUBLIC_DEFAULT_MODEL_NAME=$MODEL_NAME")
  args+=(-e "NEXT_PUBLIC_COMPUTE_BACKEND=$COMPUTE_BACKEND")
  [[ -n "$MODEL_API_KEY" ]] && args+=(-e "DEEPANALYZE_DEFAULT_MODEL_API_KEY=$MODEL_API_KEY")
  [[ -n "$DEEPANALYZE_MONGO_URI" ]] && args+=(-e "DEEPANALYZE_MONGO_URI=$DEEPANALYZE_MONGO_URI")
  [[ -n "$DEEPANALYZE_MONGO_DB" ]] && args+=(-e "DEEPANALYZE_MONGO_DB=$DEEPANALYZE_MONGO_DB")

  printf '%s\0' "${args[@]}"
}

# ---- 启动容器 ----
create_container() {
  info "创建并启动容器: $CONTAINER_NAME (镜像 $IMAGE_TAG)"
  if docker ps -a --format '{{.Names}}' | grep -qx "$CONTAINER_NAME"; then
    die "容器 $CONTAINER_NAME 已存在。如需重建请先执行: bash deploy.sh uninstall"
  fi
  mapfile -d '' -t RUN_ARGS < <(build_run_args)
  docker run "${RUN_ARGS[@]}" "$IMAGE_TAG" >/dev/null
  ok "容器已创建"
}

# ---- 健康检查 ----
wait_health() {
  local fe_host_port="${PORT_FRONTEND%%:*}"
  local be_host_port="${PORT_BACKEND%%:*}"
  info "等待服务就绪（最多 90s）..."
  local i=0
  while (( i < 90 )); do
    if curl -fsS "http://127.0.0.1:${be_host_port}/health" >/dev/null 2>&1; then
      ok "后端 API 健康: http://127.0.0.1:${be_host_port}/health"
      # 再确认前端
      if curl -fsS "http://127.0.0.1:${fe_host_port}" >/dev/null 2>&1; then
        ok "前端就绪"
        return 0
      fi
    fi
    sleep 2; i=$((i+2))
    printf '.'
  done
  echo
  warn "服务在 90s 内未完全就绪。可查看日志: bash deploy.sh logs"
  return 1
}

print_access() {
  local host_ip
  host_ip="$(hostname -I 2>/dev/null | awk '{print $1}' || echo 127.0.0.1)"
  [[ -z "$host_ip" ]] && host_ip="127.0.0.1"
  echo
  echo "${C_BOLD}========== DeepAnalyze 已启动 ==========${C_RESET}"
  echo " 前端 Web UI : http://${host_ip}:${PORT_FRONTEND%%:*}"
  echo " 后端 API    : http://${host_ip}:${PORT_BACKEND%%:*}/health"
  echo " 文件服务    : http://${host_ip}:${PORT_FILESERVER%%:*}"
  echo " 查看日志    : bash deploy.sh logs"
  echo " 停止服务    : bash deploy.sh stop"
  echo "========================================="
}

# ---- 子命令实现 ----
cmd_setup() {
  check_docker
  ensure_image
  create_container
  wait_health || true
  print_access
}

cmd_start() {
  check_docker
  if ! docker ps -a --format '{{.Names}}' | grep -qx "$CONTAINER_NAME"; then
    die "容器 $CONTAINER_NAME 不存在，请先执行: bash deploy.sh setup"
  fi
  docker start "$CONTAINER_NAME" >/dev/null
  ok "容器已启动"
  wait_health || true
  print_access
}

cmd_stop() {
  check_docker
  docker stop "$CONTAINER_NAME" >/dev/null 2>&1 || warn "容器未在运行"
  ok "容器已停止"
}

cmd_restart() {
  check_docker
  docker restart "$CONTAINER_NAME" >/dev/null 2>&1 || die "重启失败，容器是否存在？"
  ok "容器已重启"
  wait_health || true
}

cmd_status() {
  check_docker
  echo "${C_BOLD}容器状态:${C_RESET}"
  docker ps -a --filter "name=^${CONTAINER_NAME}$" --format 'table {{.Names}}\t{{.Status}}\t{{.Ports}}\t{{.Image}}'
  echo
  echo "${C_BOLD}健康检查:${C_RESET}"
  local be_host_port="${PORT_BACKEND%%:*}"
  local fe_host_port="${PORT_FRONTEND%%:*}"
  if curl -fsS "http://127.0.0.1:${be_host_port}/health" >/dev/null 2>&1; then
    ok "后端 /health 正常"
  else
    warn "后端 /health 不可达"
  fi
  if curl -fsS "http://127.0.0.1:${fe_host_port}" >/dev/null 2>&1; then
    ok "前端正常"
  else
    warn "前端不可达"
  fi
  echo
  echo "${C_BOLD}数据卷:${C_RESET}"
  if [[ -n "$DATA_DIR" ]]; then
    echo "  绑定目录: $DATA_DIR ($(du -sh "$DATA_DIR" 2>/dev/null | cut -f1))"
  else
    docker volume inspect deepanalyze-data --format '  卷: {{.Name}}  挂载点: {{.Mountpoint}}' 2>/dev/null || echo "  (无)"
  fi
}

cmd_logs() {
  check_docker
  local follow=""
  [[ "${1:-}" == "-f" || "${1:-}" == "--follow" ]] && follow="-f"
  docker logs ${follow:+$follow} --tail 200 "$CONTAINER_NAME" 2>&1 || die "无法读取日志"
}

cmd_shell() {
  check_docker
  docker exec -it "$CONTAINER_NAME" /bin/bash || docker exec -it "$CONTAINER_NAME" /bin/sh
}

cmd_images() {
  check_docker
  echo "${C_BOLD}DeepAnalyze 相关镜像:${C_RESET}"
  docker images --filter "reference=deepanalyze*" --format 'table {{.Repository}}\t{{.Tag}}\t{{.ID}}\t{{.Size}}\t{{.CreatedSince}}'
  echo
  echo "${C_BOLD}容器内使用的镜像:${C_RESET}"
  docker images "$IMAGE_TAG" --format 'table {{.Repository}}\t{{.Tag}}\t{{.ID}}\t{{.Size}}'
}

cmd_clean_images() {
  check_docker
  echo "${C_BOLD}清理悬空(dangling)镜像:${C_RESET}"
  docker image prune -f
  warn "如需彻底清理旧版本镜像，请手动: docker rmi <image>"
}

cmd_upgrade() {
  check_docker
  local new_pkg="${1:-}"
  if [[ -z "$new_pkg" ]]; then
    # 自动找目录下最新的 tar.gz
    new_pkg="$(find "$SCRIPT_DIR" -maxdepth 1 -type f \( -name '*.tar.gz' -o -name '*.tgz' \) -print | sort -r | head -n1)"
    [[ -z "$new_pkg" ]] && die "请指定新镜像包路径: bash deploy.sh upgrade <new.tar.gz>"
  fi
  info "导入新镜像: $new_pkg"
  case "$new_pkg" in
    *.tar.gz|*.tgz) gunzip -c "$new_pkg" | docker load ;;
    *.tar)          docker load -i "$new_pkg" ;;
    *) die "不支持的包格式: $new_pkg" ;;
  esac
  # Legacy all-code mounts need an explicit data migration before replacement.
  if docker inspect "$CONTAINER_NAME" --format '{{range .Mounts}}{{println .Destination}}{{end}}' 2>/dev/null | grep -qx '/app/demo/chat'; then
    die "旧容器挂载整个代码目录；请按离线升级指南先备份并迁移运行数据，禁止直接升级。"
  fi
  # 替换容器（保留数据卷/绑定目录，所以数据不丢）
  info "替换运行中的容器（数据保留）..."
  docker stop "$CONTAINER_NAME" >/dev/null 2>&1 || true
  docker rm "$CONTAINER_NAME" >/dev/null 2>&1 || true
  create_container
  wait_health || die "新版本未通过健康检查，请执行回滚流程；不能判定升级成功"
  ok "升级完成"
  print_access
}

cmd_uninstall() {
  check_docker
  echo "${C_YELLOW}⚠️ 将停止并删除容器 $CONTAINER_NAME。数据卷/绑定目录默认保留。${C_RESET}"
  read -r -p "确认继续？[y/N] " ans
  [[ "$ans" =~ ^[Yy]$ ]] || { echo "已取消"; exit 0; }
  docker stop "$CONTAINER_NAME" >/dev/null 2>&1 || true
  docker rm "$CONTAINER_NAME" >/dev/null 2>&1 || true
  ok "容器已删除"
  if [[ -z "$DATA_DIR" ]]; then
    read -r -p "是否同时删除数据卷 deepanalyze-data？[y/N] " ans2
    if [[ "$ans2" =~ ^[Yy]$ ]]; then
      docker volume rm deepanalyze-data >/dev/null 2>&1 && ok "数据卷已删除"
    else
      info "数据卷已保留：docker volume ls | grep deepanalyze"
    fi
  else
    info "绑定目录保留在: $DATA_DIR"
  fi
  info "如需彻底清理镜像: docker rmi $IMAGE_TAG"
}

cmd_help() {
  # 只打印文件开头连续的注释行（含空行），到第一行非注释为止
  awk 'NR==1{next} /^#/{sub(/^# ?/,""); print; next} /^$/{print; next} {exit}' "$0"
}

# ---- 入口 ----
sub="${1:-}"
[[ $# -gt 0 ]] && shift
case "$sub" in
  ""|setup)      cmd_setup ;;
  start)         cmd_start ;;
  stop)          cmd_stop ;;
  restart)       cmd_restart ;;
  status|ps)     cmd_status ;;
  logs)          cmd_logs "${1:-}" ;;
  shell|exec)    cmd_shell ;;
  images|img)    cmd_images ;;
  clean-images)  cmd_clean_images ;;
  upgrade)       cmd_upgrade "${1:-}" ;;
  uninstall|rm)  cmd_uninstall ;;
  -h|--help|help) cmd_help ;;
  *) err "未知命令: $sub"; cmd_help; exit 1 ;;
esac