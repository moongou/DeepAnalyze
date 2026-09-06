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
# Fixed executor image shares the verified analytics dependency environment.
EXECUTOR_REF="${IMAGE_NAME}-executor:${IMAGE_TAG}"
if [[ "$SKIP_BUILD" -eq 0 ]]; then
  docker build --pull=false --platform "$IMAGE_OS/$IMAGE_ARCH" --build-arg "APP_IMAGE=$IMAGE_REF" -f "$REPO_ROOT/docker/Dockerfile.executor" -t "$EXECUTOR_REF" "$REPO_ROOT" < /dev/null
else
  docker image inspect "$EXECUTOR_REF" >/dev/null 2>&1 || {
    echo "Missing executor image $EXECUTOR_REF; build docker/Dockerfile.executor before --skip-build." >&2
    exit 1
  }
fi
docker save "$EXECUTOR_REF" | gzip -1 -c > "$OUTPUT_DIR/executor-image.tar.gz"

if [[ -f "$GUIDE_SRC" ]]; then
  cp "$GUIDE_SRC" "$GUIDE_DEST"
fi
cp "$REPO_ROOT/docs/项目专用业务知识库设计.md" "$OUTPUT_DIR/BUSINESS_KNOWLEDGE_GUIDE.md"

python3 "$OUTPUT_DIR/offline_bundle.py" manifest "$OUTPUT_DIR" --platform "$IMAGE_OS/$IMAGE_ARCH" --image "$IMAGE_REF"

echo "[4/4] Bundle ready"
echo "Output directory: $OUTPUT_DIR"
echo "Archive: $ARCHIVE_PATH"
echo "Checksum: $CHECKSUM_PATH"
echo "Run helper: $RUN_SCRIPT_PATH"
echo "Windows run helper: $POWERSHELL_RUN_SCRIPT_PATH"
if [[ -n "$KNOWLEDGE_ROOT" ]]; then
  echo "Knowledge backup: $OUTPUT_DIR/knowledge.sqlite3.gz (restore instructions: BUSINESS_KNOWLEDGE_GUIDE.md)"
fi
