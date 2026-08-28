#!/usr/bin/env bash
# ==============================================================================
# DeepAnalyze Docker 镜像打包脚本
#
# 功能：
#   1. 构建 DeepAnalyze 全栈镜像（默认 CPU 版，可切 GPU 版）
#   2. 自动打 tag：deepanalyze:<version>[-cpu|-gpu] 以及 deepanalyze:latest[-cpu|-gpu]
#   3. 可选导出离线分发包：image.tar.gz + sha256 + deploy.sh + README + .env.example
#
# 用法：
#   bash docker/build_image.sh                 # 构建 CPU 镜像（默认）
#   bash docker/build_image.sh --gpu           # 构建 GPU 镜像（含 vLLM，约 17GB）
#   bash docker/build_image.sh --export        # 构建并导出离线分发包到 dist/
#   bash docker/build_image.sh --gpu --export # GPU 版并导出
#   bash docker/build_image.sh --no-cache      # 不使用 Docker 缓存
#   bash docker/build_image.sh --push <repo>   # 构建并推送到远程仓库（如 facdbe/deepanalyze）
#
# 依赖：docker（建议 20.10+）。GPU 构建额外需要可联网拉取 nvidia/cuda 基础镜像。
# ==============================================================================
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_ROOT="$(cd "$SCRIPT_DIR/.." && pwd)"
DIST_DIR="${DIST_DIR:-$PROJECT_ROOT/dist}"

# ---- 默认参数 ----
FLAVOR="cpu"            # cpu | gpu
DO_EXPORT=0
NO_CACHE=0
PUSH_REPO=""

# ---- 解析参数 ----
while [[ $# -gt 0 ]]; do
  case "$1" in
    --gpu)      FLAVOR="gpu"; shift ;;
    --cpu)      FLAVOR="cpu"; shift ;;
    --export)   DO_EXPORT=1; shift ;;
    --no-cache) NO_CACHE=1; shift ;;
    --push)     PUSH_REPO="${2:?--push 需要一个仓库名，例如 facdbe/deepanalyze}"; shift 2 ;;
    -h|--help)
      awk 'NR==1{next} /^#/{sub(/^# ?/,""); print; next} /^$/{print; next} {exit}' "$0"
      exit 0 ;;
    *) echo "未知参数: $1" >&2; exit 1 ;;
  esac
done

# ---- 版本号 ----
VERSION="$(awk '{print $1}' "$PROJECT_ROOT/VERSION" 2>/dev/null | tr -cd '0-9A-Za-z.-' || true)"
if [[ -z "$VERSION" ]]; then
  VERSION="0.0.0"
fi
GIT_SHA="$(cd "$PROJECT_ROOT" && git rev-parse --short HEAD 2>/dev/null || echo "nogit")"
BUILD_DATE="$(date -u +%Y%m%d-%H%M%S)"

if [[ "$FLAVOR" == "gpu" ]]; then
  DOCKERFILE="$SCRIPT_DIR/Dockerfile"
  TAG_VERSION="deepanalyze:${VERSION}-gpu"
  TAG_LATEST="deepanalyze:latest-gpu"
  BASE_IMAGE_DEFAULT="nvidia/cuda:12.1.0-devel-ubuntu22.04"
else
  DOCKERFILE="$SCRIPT_DIR/Dockerfile.local"
  TAG_VERSION="deepanalyze:${VERSION}-cpu"
  TAG_LATEST="deepanalyze:latest-cpu"
  BASE_IMAGE_DEFAULT="python:3.11-bookworm"
fi
# 通用 latest 标签（跨 flavor）
TAG_GENERIC_LATEST="deepanalyze:latest"

# ---- 前置检查 ----
if ! command -v docker >/dev/null 2>&1; then
  echo "[ERROR] 未检测到 docker，请先安装 Docker。" >&2
  exit 1
fi
if [[ ! -f "$DOCKERFILE" ]]; then
  echo "[ERROR] 找不到 Dockerfile: $DOCKERFILE" >&2
  exit 1
fi

echo "=================================================================="
echo " DeepAnalyze Docker 镜像打包"
echo "=================================================================="
echo " 项目目录 : $PROJECT_ROOT"
echo " Dockerfile: $DOCKERFILE"
echo " Flavor   : $FLAVOR"
echo " Version  : $VERSION (git: $GIT_SHA, built: $BUILD_DATE)"
echo " Tags     : $TAG_VERSION, $TAG_LATEST, $TAG_GENERIC_LATEST"
echo " Export   : $([[ $DO_EXPORT -eq 1 ]] && echo yes || echo no)"
echo " Push     : ${PUSH_REPO:-none}"
echo " No-cache : $NO_CACHE"
echo "=================================================================="

cd "$PROJECT_ROOT"

BUILD_ARGS=(--file "$DOCKERFILE")
[[ $NO_CACHE -eq 1 ]] && BUILD_ARGS+=(--no-cache)
# GPU 版的 Dockerfile 用固定基础镜像；CPU 版可注入 BASE_IMAGE arg（保持默认即可）
if [[ "$FLAVOR" == "cpu" ]]; then
  BUILD_ARGS+=(--build-arg "BASE_IMAGE=$BASE_IMAGE_DEFAULT")
fi

echo "[1/3] 构建镜像..."
docker build \
  --tag "$TAG_VERSION" \
  --tag "$TAG_LATEST" \
  --tag "$TAG_GENERIC_LATEST" \
  --label "deepanalyze.version=$VERSION" \
  --label "deepanalyze.flavor=$FLAVOR" \
  --label "deepanalyze.git_sha=$GIT_SHA" \
  --label "deepanalyze.build_date=$BUILD_DATE" \
  "${BUILD_ARGS[@]}" \
  "$PROJECT_ROOT"

echo "[2/3] 镜像信息："
docker image inspect "$TAG_VERSION" \
  --format '  镜像 ID: {{.Id}}' \
  --format '  大小   : {{.Size}}' >/dev/null
docker images "$TAG_VERSION" --format "  {{.Repository}}:{{.Tag}}  {{.Size}}  {{.CreatedSince}}"

# ---- 推送（可选）----
if [[ -n "$PUSH_REPO" ]]; then
  echo "[3/3] 推送到远程仓库: $PUSH_REPO"
  docker tag "$TAG_VERSION" "$PUSH_REPO:${VERSION}-${FLAVOR}"
  docker tag "$TAG_LATEST"  "$PUSH_REPO:latest-${FLAVOR}"
  docker push "$PUSH_REPO:${VERSION}-${FLAVOR}"
  docker push "$PUSH_REPO:latest-${FLAVOR}"
  echo "推送完成：$PUSH_REPO:${VERSION}-${FLAVOR}"
fi

# ---- 导出离线分发包（可选）----
if [[ $DO_EXPORT -eq 1 ]]; then
  echo "[3/3] 导出离线分发包到 $DIST_DIR/"
  mkdir -p "$DIST_DIR"

  EXPORT_REF="$TAG_VERSION"
  TAR_NAME="deepanalyze_${VERSION}-${FLAVOR}_${BUILD_DATE}.tar"
  GZ_NAME="${TAR_NAME}.gz"
  SUM_NAME="${GZ_NAME}.sha256"
  TAR_PATH="$DIST_DIR/$TAR_NAME"
  GZ_PATH="$DIST_DIR/$GZ_NAME"

  echo "  -> docker save -> $TAR_PATH"
  docker save -o "$TAR_PATH" "$EXPORT_REF" "$TAG_LATEST" "$TAG_GENERIC_LATEST"

  echo "  -> gzip -> $GZ_PATH"
  gzip -f "$TAR_PATH"

  echo "  -> 生成 sha256 校验"
  if command -v sha256sum >/dev/null 2>&1; then
    (cd "$DIST_DIR" && sha256sum "$GZ_NAME" > "$SUM_NAME")
  else
    (cd "$DIST_DIR" && shasum -a 256 "$GZ_NAME" > "$SUM_NAME")
  fi

  # 打包部署脚本与文档一起分发
  DEPLOY_SRC="$SCRIPT_DIR/deploy.sh"
  ENV_SRC="$SCRIPT_DIR/deploy.env.example"
  GUIDE_SRC="$SCRIPT_DIR/DEPLOYMENT_GUIDE.md"
  for f in "$DEPLOY_SRC" "$ENV_SRC" "$GUIDE_SRC"; do
    if [[ -f "$f" ]]; then
      cp "$f" "$DIST_DIR/"
      echo "  -> 已附带 $(basename "$f")"
    fi
  done

  # 生成一个清单
  cat > "$DIST_DIR/MANIFEST.txt" <<EOF
DeepAnalyze Docker 离线分发包
版本     : $VERSION
Flavor   : $FLAVOR
Git SHA  : $GIT_SHA
构建时间 : $BUILD_DATE
镜像标签 : $TAG_VERSION / $TAG_LATEST / $TAG_GENERIC_LATEST

文件清单：
  $GZ_NAME          镜像压缩包
  $SUM_NAME          SHA256 校验
  deploy.sh          一键部署/管理脚本（目标机上执行）
  deploy.env.example 环境变量示例
  DEPLOYMENT_GUIDE.md 完整部署指南
  MANIFEST.txt       本清单

在目标机器上：
  1. 把整个 dist/ 目录拷贝到目标机
  2. 校验：shasum -a 256 -c $SUM_NAME
  3. 部署：bash deploy.sh setup
  4. 访问：http://<目标机IP>:4000
EOF

  echo ""
  echo "离线分发包已生成："
  ls -lh "$DIST_DIR/"
  echo ""
  echo "下一步：把 $DIST_DIR/ 整个目录拷到目标机，运行 bash deploy.sh setup"
else
  echo "[3/3] 跳过导出（如需离线包，加 --export）"
fi

echo ""
echo "打包完成。镜像本地可直接运行："
echo "  docker run --rm -p 4000:4000 -p 8200:8200 -p 8100:8100 $TAG_GENERIC_LATEST"