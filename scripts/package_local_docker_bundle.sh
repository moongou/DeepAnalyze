#!/bin/bash

set -euo pipefail

export PATH="/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin:/usr/sbin:/sbin:${PATH:-}"

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
REPO_ROOT="$(cd "$SCRIPT_DIR/.." && pwd)"
VERSION="$(tr -d '[:space:]' < "$REPO_ROOT/VERSION")"

IMAGE_NAME="deepanalyze-local"
IMAGE_TAG="$VERSION"
PLATFORM=""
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
  --platform <platform>    Optional single target platform, e.g. linux/amd64 or linux/arm64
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
  "${BUILD_ARGS[@]}"
else
  echo "[1/4] Skipping build and reusing local image $IMAGE_REF"
  docker image inspect "$IMAGE_REF" >/dev/null 2>&1 || {
    echo "Image $IMAGE_REF does not exist locally. Re-run without --skip-build or build it first." >&2
    exit 1
  }
fi

IMAGE_OS="$(docker image inspect "$IMAGE_REF" --format '{{.Os}}')"
IMAGE_ARCH="$(docker image inspect "$IMAGE_REF" --format '{{.Architecture}}')"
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
docker save "$IMAGE_REF" | gzip -c > "$ARCHIVE_PATH"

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

cat > "$RUN_SCRIPT_PATH" <<EOF
#!/bin/bash

set -euo pipefail

ARCHIVE_NAME="${ARCHIVE_BASENAME}"
IMAGE_REF="${IMAGE_REF}"
CONTAINER_NAME="deepanalyze-local"

if [[ ! -f "\$ARCHIVE_NAME" ]]; then
  echo "Missing archive: \$ARCHIVE_NAME" >&2
  exit 1
fi

docker load -i "\$ARCHIVE_NAME"
docker rm -f "\$CONTAINER_NAME" >/dev/null 2>&1 || true
docker run -d \
  --name "\$CONTAINER_NAME" \
  -p 18400:4000 \
  -p 18200:8200 \
  -p 18100:8100 \
  --add-host=host.docker.internal:host-gateway \
  --mount type=volume,source=deepanalyze-configs,target=/app/demo/chat/configs \
  --mount type=volume,source=deepanalyze-workspace,target=/app/demo/chat/workspace \
  --mount type=volume,source=deepanalyze-projects,target=/app/demo/chat/projects \
  --mount type=volume,source=deepanalyze-logs,target=/app/demo/chat/logs \
  "\$IMAGE_REF"

echo "DeepAnalyze is starting."
echo "Frontend: http://127.0.0.1:18400"
echo "Backend health: http://127.0.0.1:18200/health"
echo "File service: http://127.0.0.1:18100/"
EOF
chmod +x "$RUN_SCRIPT_PATH"

cat > "$POWERSHELL_RUN_SCRIPT_PATH" <<'EOF'
$ErrorActionPreference = "Stop"
$ArchiveName = "__ARCHIVE_BASENAME__"
$ImageRef = "__IMAGE_REF__"
$ContainerName = "deepanalyze-local"
$ArchivePath = Join-Path $PSScriptRoot $ArchiveName

if (-not (Test-Path $ArchivePath)) {
  throw "Missing archive: $ArchivePath"
}

docker load -i $ArchivePath
docker rm -f $ContainerName 2>$null | Out-Null
docker run -d `
  --name $ContainerName `
  -p 18400:4000 `
  -p 18200:8200 `
  -p 18100:8100 `
  --add-host=host.docker.internal:host-gateway `
  --mount type=volume,source=deepanalyze-configs,target=/app/demo/chat/configs `
  --mount type=volume,source=deepanalyze-workspace,target=/app/demo/chat/workspace `
  --mount type=volume,source=deepanalyze-projects,target=/app/demo/chat/projects `
  --mount type=volume,source=deepanalyze-logs,target=/app/demo/chat/logs `
  $ImageRef | Out-Null

Write-Host "DeepAnalyze is starting."
Write-Host "Frontend: http://127.0.0.1:18400"
Write-Host "Backend health: http://127.0.0.1:18200/health"
Write-Host "File service: http://127.0.0.1:18100/"
EOF
sed -i.bak \
  -e "s|__ARCHIVE_BASENAME__|$ARCHIVE_BASENAME|g" \
  -e "s|__IMAGE_REF__|$IMAGE_REF|g" \
  "$POWERSHELL_RUN_SCRIPT_PATH"
rm -f "$POWERSHELL_RUN_SCRIPT_PATH.bak"

if [[ -f "$GUIDE_SRC" ]]; then
  cp "$GUIDE_SRC" "$GUIDE_DEST"
fi
cp "$REPO_ROOT/docs/项目专用业务知识库设计.md" "$OUTPUT_DIR/BUSINESS_KNOWLEDGE_GUIDE.md"

echo "[4/4] Bundle ready"
echo "Output directory: $OUTPUT_DIR"
echo "Archive: $ARCHIVE_PATH"
echo "Checksum: $CHECKSUM_PATH"
echo "Run helper: $RUN_SCRIPT_PATH"
echo "Windows run helper: $POWERSHELL_RUN_SCRIPT_PATH"
if [[ -n "$KNOWLEDGE_ROOT" ]]; then
  echo "Knowledge backup: $OUTPUT_DIR/knowledge.sqlite3.gz (restore instructions: BUSINESS_KNOWLEDGE_GUIDE.md)"
fi
