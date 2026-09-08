#!/bin/bash

set -euo pipefail

export PATH="/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin:/usr/sbin:/sbin:${PATH:-}"

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
REPO_ROOT="$(cd "$SCRIPT_DIR/.." && pwd)"
VERSION="$(tr -d '[:space:]' < "$REPO_ROOT/VERSION")"

IMAGE_NAME="deepanalyze-local"
IMAGE_TAG="$VERSION"
PLATFORM="linux/arm64"
SKIP_BUILD=0
WITH_EXECUTOR=0
OUTPUT_DIR=""
KNOWLEDGE_ROOT=""
KNOWLEDGE_METADATA="null"

usage() {
  cat <<'EOF'
Usage:
  bash scripts/package_local_docker_bundle.sh [options]

Options:
  --image-name <name>      Docker image name. Default: deepanalyze-local
  --image-tag <tag>        Docker image tag. Default: VERSION file content
  --platform <platform>    Single target platform. Default: linux/arm64 (Kylin V10)
  --output-dir <path>      Output directory. Default: exports/docker-bundles/<image>-<tag>
  --knowledge-root <path> Include a consistent compressed knowledge backup, without account credentials
  --skip-build             Export the existing local image instead of rebuilding it first
  --with-executor          Also export the isolated-executor sandbox image. Off by default:
                           its layers duplicate the application image, adding ~2 GB to the bundle.
  -h, --help               Show this help message

Examples:
  bash scripts/package_local_docker_bundle.sh --skip-build
  bash scripts/package_local_docker_bundle.sh --platform linux/amd64
  bash scripts/package_local_docker_bundle.sh --knowledge-root demo/chat/configs/rfg/business_knowledge
EOF
}

while [[ $# -gt 0 ]]; do
  case "$1" in
    --image-name)
      IMAGE_NAME="$2"
      shift 2
      ;;
    --image-tag)
      IMAGE_TAG="$2"
      shift 2
      ;;
    --platform)
      PLATFORM="$2"
      shift 2
      ;;
    --output-dir)
      OUTPUT_DIR="$2"
      shift 2
      ;;
    --knowledge-root)
      KNOWLEDGE_ROOT="${2:?--knowledge-root requires a directory}"
      shift 2
      ;;
    --skip-build)
      SKIP_BUILD=1
      shift
      ;;
    --with-executor)
      WITH_EXECUTOR=1
      shift
      ;;
    -h|--help)
      usage
      exit 0
      ;;
    *)
      echo "Unknown option: $1" >&2
      usage >&2
      exit 1
      ;;
  esac
done

IMAGE_REF="${IMAGE_NAME}:${IMAGE_TAG}"

if [[ -z "$OUTPUT_DIR" ]]; then
  OUTPUT_DIR="$REPO_ROOT/exports/docker-bundles/${IMAGE_NAME}-${IMAGE_TAG}"
fi

mkdir -p "$OUTPUT_DIR"

if [[ -e "$OUTPUT_DIR/knowledge.sqlite3" || -e "$OUTPUT_DIR/knowledge.sqlite3.gz" ]]; then
  echo "Output directory already contains a knowledge backup. Choose a new --output-dir to preserve it." >&2
  exit 1
fi

if [[ -n "$KNOWLEDGE_ROOT" ]]; then
  if [[ ! -f "$KNOWLEDGE_ROOT/knowledge.sqlite3" ]]; then
    echo "--knowledge-root must contain an existing knowledge.sqlite3 database." >&2
    exit 1
  fi
  KNOWLEDGE_PYTHON="${DEEPANALYZE_PYTHON_BIN:-$REPO_ROOT/.venv/bin/python}"
  if [[ ! -x "$KNOWLEDGE_PYTHON" ]]; then
    KNOWLEDGE_PYTHON="python3"
  fi
  echo "Backing up extracted business knowledge (original files and credentials are not included)"
  PYTHONPATH="$REPO_ROOT/demo/chat${PYTHONPATH:+:$PYTHONPATH}" "$KNOWLEDGE_PYTHON" \
    -m business_knowledge --root "$KNOWLEDGE_ROOT" backup "$OUTPUT_DIR/knowledge.sqlite3.gz"
  (cd "$OUTPUT_DIR" && shasum -a 256 knowledge.sqlite3.gz > knowledge.sqlite3.gz.sha256)
  KNOWLEDGE_METADATA='"knowledge.sqlite3.gz"'
fi

if [[ "$SKIP_BUILD" -eq 0 ]]; then
  BUILD_ARGS=(
    docker buildx build
    --pull=false
    --build-arg BASE_IMAGE=mcr.microsoft.com/devcontainers/python:3.12-bookworm
    -f "$REPO_ROOT/docker/Dockerfile.local"
    -t "$IMAGE_REF"
    --load
  )
  if [[ -n "$PLATFORM" ]]; then
    BUILD_ARGS+=(--platform "$PLATFORM")
  fi
  BUILD_ARGS+=("$REPO_ROOT")

  echo "[1/4] Building image $IMAGE_REF${PLATFORM:+ for $PLATFORM}"
  "${BUILD_ARGS[@]}" < /dev/null
else
  echo "[1/4] Skipping build and reusing local image $IMAGE_REF"
  docker image inspect "$IMAGE_REF" >/dev/null 2>&1 || {
    echo "Image $IMAGE_REF does not exist locally. Re-run without --skip-build or build it first." >&2
    exit 1
  }
fi

IMAGE_OS="$(docker image inspect "$IMAGE_REF" --format '{{.Os}}')"
IMAGE_ARCH="$(docker image inspect "$IMAGE_REF" --format '{{.Architecture}}')"
if [[ "$IMAGE_OS/$IMAGE_ARCH" != "$PLATFORM" ]]; then
  echo "Image platform does not match requested target: $IMAGE_OS/$IMAGE_ARCH != $PLATFORM" >&2
  exit 1
fi
PLATFORM_SUFFIX="${IMAGE_OS}-${IMAGE_ARCH}"
ARCHIVE_BASENAME="${IMAGE_NAME}-${IMAGE_TAG}-${PLATFORM_SUFFIX}.tar.gz"
ARCHIVE_PATH="$OUTPUT_DIR/$ARCHIVE_BASENAME"
CHECKSUM_PATH="$OUTPUT_DIR/${ARCHIVE_BASENAME}.sha256"
METADATA_PATH="$OUTPUT_DIR/bundle-metadata.json"
GUIDE_SRC="$REPO_ROOT/docs/DOCKER_IMAGE_MIGRATION_GUIDE.md"
GUIDE_DEST="$OUTPUT_DIR/DOCKER_IMAGE_MIGRATION_GUIDE.md"
RUN_SCRIPT_PATH="$OUTPUT_DIR/load-and-run.sh"
POWERSHELL_RUN_SCRIPT_PATH="$OUTPUT_DIR/load-and-run.ps1"

echo "[2/4] Exporting image archive to $ARCHIVE_PATH"
docker save "$IMAGE_REF" | gzip -1 -c > "$ARCHIVE_PATH"

echo "[3/4] Writing checksum and metadata"
(cd "$OUTPUT_DIR" && shasum -a 256 "$ARCHIVE_BASENAME" > "${ARCHIVE_BASENAME}.sha256")
cat > "$METADATA_PATH" <<EOF
{
  "image_ref": "$IMAGE_REF",
  "version": "$IMAGE_TAG",
  "platform": "$IMAGE_OS/$IMAGE_ARCH",
  "archive": "$ARCHIVE_BASENAME",
  "knowledge_backup": $KNOWLEDGE_METADATA,
  "frontend_port": 18400,
  "backend_port": 18200,
  "file_port": 18100,
  "generated_at": "$(date -u +%Y-%m-%dT%H:%M:%SZ)"
}
EOF

cp "$REPO_ROOT/docker/offline-load-and-run.sh" "$RUN_SCRIPT_PATH"
cp "$REPO_ROOT/docker/offline-load-and-run.ps1" "$POWERSHELL_RUN_SCRIPT_PATH"
cp "$REPO_ROOT/scripts/offline_bundle.py" "$OUTPUT_DIR/offline_bundle.py"
cp "$REPO_ROOT/scripts/offline_job_launcher.py" "$OUTPUT_DIR/offline_job_launcher.py"
mkdir -p "$OUTPUT_DIR/demo/chat/analysis_assurance"
cp "$REPO_ROOT/demo/chat/analysis_assurance/executor.py" "$OUTPUT_DIR/demo/chat/analysis_assurance/executor.py"
cp "$REPO_ROOT/requirements.txt" "$OUTPUT_DIR/requirements.txt"
cp "$REPO_ROOT/docker/runtime.env.example" "$OUTPUT_DIR/runtime.env.example"
cp "$REPO_ROOT/docker/nginx-intranet.conf.example" "$OUTPUT_DIR/nginx-intranet.conf.example"
cp "$REPO_ROOT/requirements_python.txt" "$OUTPUT_DIR/requirements_python.txt"
cp "$REPO_ROOT/demo/chat/frontend/package-lock.json" "$OUTPUT_DIR/frontend-package-lock.json"
cp "$REPO_ROOT/docker/OFFLINE_OPERATIONS.md" "$OUTPUT_DIR/OFFLINE_OPERATIONS.md"
chmod +x "$RUN_SCRIPT_PATH"
# Isolated-executor sandbox image. Optional: its layers duplicate the application
# image, so exporting it doubles the bundle for ~2 GB. Not wired into the runtime.
EXECUTOR_REF="${IMAGE_NAME}-executor:${IMAGE_TAG}"
if [[ "$WITH_EXECUTOR" -eq 1 ]]; then
  if [[ "$SKIP_BUILD" -eq 0 ]]; then
    docker build --pull=false --platform "$IMAGE_OS/$IMAGE_ARCH" --build-arg "APP_IMAGE=$IMAGE_REF" -f "$REPO_ROOT/docker/Dockerfile.executor" -t "$EXECUTOR_REF" "$REPO_ROOT" < /dev/null
  else
    docker image inspect "$EXECUTOR_REF" >/dev/null 2>&1 || {
      echo "Missing executor image $EXECUTOR_REF; build docker/Dockerfile.executor before --skip-build." >&2
      exit 1
    }
  fi
  docker save "$EXECUTOR_REF" | gzip -1 -c > "$OUTPUT_DIR/executor-image.tar.gz"
else
  # A stale archive would otherwise leak into the manifest inventory.
  rm -f "$OUTPUT_DIR/executor-image.tar.gz"
  echo "Skipping executor image export ($EXECUTOR_REF). Use --with-executor to include it."
fi

if [[ -f "$GUIDE_SRC" ]]; then
  cp "$GUIDE_SRC" "$GUIDE_DEST"
fi
cp "$REPO_ROOT/docs/项目专用业务知识库设计.md" "$OUTPUT_DIR/BUSINESS_KNOWLEDGE_GUIDE.md"

# --- macOS 影子文件防护 ---
# 1) 部署指引（随 bundle 一起分发，也进入传输压缩包）
cat > "$OUTPUT_DIR/README.md" <<'README_EOF'
# DeepAnalyze 离线镜像部署指引

本 bundle 用于在离线内网一键部署/升级 DeepAnalyze。

## 环境要求
- Linux（Kylin V10 等，架构须与本包平台一致）
- Docker 已安装并可用

## 部署步骤

1. 获取 bundle（二选一）：
   - **传输压缩包方式（推荐）**：解压 `deepanalyze-local-<版本>-bundle.zip`，得到本目录。
   - **目录拷贝方式**：直接把本目录拷到目标机。若用 macOS Finder / U 盘 / 网络盘拷贝，
     可能带入 `._*`、`.DS_Store`、`__MACOSX` 等影子文件，可先执行
     `bash cleanup-macos-artifacts.sh` 清理（`load-and-run.sh` 内部也会自动清理，此步非必需）。

2. 一键部署/替换旧容器：
   ```bash
   cd <本目录>
   sudo bash load-and-run.sh
   ```
   脚本会自动完成：完整性校验 → 加载镜像 → 备份旧容器数据 → 停止并保留旧容器
   → 用新镜像启动（复用数据卷）→ 健康检查。数据无缝延续，旧容器保留为 `-previous-时间戳` 可回滚。

3. 访问：浏览器打开 `http://<主机IP>:18400`。

详细迁移 / 备份 / 回滚说明见 `DOCKER_IMAGE_MIGRATION_GUIDE.md` 与 `OFFLINE_OPERATIONS.md`。
README_EOF

# 2) 清理脚本：目录拷贝场景下，运行前手动清除 macOS 影子文件
cat > "$OUTPUT_DIR/cleanup-macos-artifacts.sh" <<'CLEANUP_EOF'
#!/usr/bin/env bash
# 清除 macOS 拷贝到 Windows/Linux 时产生的影子文件（._*）与影子目录（.DS_Store / __MACOSX）。
# 用法：在本 bundle 目录内执行  bash cleanup-macos-artifacts.sh
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")"
find . -name '._*' -delete
find . -name '.DS_Store' -delete
rm -rf __MACOSX
echo "已清除 macOS 影子文件（._* / .DS_Store / __MACOSX）。"
CLEANUP_EOF
chmod +x "$OUTPUT_DIR/cleanup-macos-artifacts.sh"

python3 "$OUTPUT_DIR/offline_bundle.py" manifest "$OUTPUT_DIR" --platform "$IMAGE_OS/$IMAGE_ARCH" --image "$IMAGE_REF"

# 3) 生成单文件传输压缩包（不含 macOS 影子文件），放在 bundle 目录外，避免被 manifest 扫到。
#    COPYFILE_DISABLE=1 阻止 macOS 的 zip 生成 ._* / __MACOSX；-X 排除扩展属性；-0 store 不重复压缩。
BUNDLE_ZIP="$(cd "$OUTPUT_DIR/.." && pwd)/${IMAGE_NAME}-${IMAGE_TAG}-bundle.zip"
rm -f "$BUNDLE_ZIP"
(cd "$OUTPUT_DIR/.." && COPYFILE_DISABLE=1 zip -r -0 -X -q "$BUNDLE_ZIP" "$(basename "$OUTPUT_DIR")")
echo "Transfer zip: $BUNDLE_ZIP"

echo "[4/4] Bundle ready"
echo "Output directory: $OUTPUT_DIR"
echo "Archive: $ARCHIVE_PATH"
echo "Checksum: $CHECKSUM_PATH"
echo "Run helper: $RUN_SCRIPT_PATH"
echo "Windows run helper: $POWERSHELL_RUN_SCRIPT_PATH"
if [[ -n "$KNOWLEDGE_ROOT" ]]; then
  echo "Knowledge backup: $OUTPUT_DIR/knowledge.sqlite3.gz (restore instructions: BUSINESS_KNOWLEDGE_GUIDE.md)"
fi
