#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_ROOT="$(cd "$SCRIPT_DIR/.." && pwd)"

PYTHON_BIN="${PYTHON_BIN:-$PROJECT_ROOT/.venv/bin/python}"

if [ ! -x "$PYTHON_BIN" ]; then
  if command -v python3 >/dev/null 2>&1; then
    PYTHON_BIN="$(command -v python3)"
  else
    echo "Error: no usable Python interpreter found." >&2
    exit 1
  fi
fi

log() {
  printf '==> %s\n' "$1"
}

install_python_packages() {
  log "Installing Python PDF export packages with $PYTHON_BIN"
  "$PYTHON_BIN" -m pip install --upgrade pip
  "$PYTHON_BIN" -m pip install fpdf2==2.8.7 weasyprint==66.0
}

install_macos_packages() {
  if ! command -v brew >/dev/null 2>&1; then
    echo "Error: Homebrew is required on macOS to install report export dependencies." >&2
    exit 1
  fi

  if ! command -v pandoc >/dev/null 2>&1; then
    log "Installing pandoc via Homebrew"
    brew install pandoc
  fi

  if ! command -v xelatex >/dev/null 2>&1; then
    log "Installing BasicTeX via Homebrew cask"
    brew install --cask basictex
    export PATH="/Library/TeX/texbin:$PATH"
  fi

  if ! command -v xelatex >/dev/null 2>&1 && command -v sudo >/dev/null 2>&1 && [ -x /Library/TeX/texbin/tlmgr ]; then
    log "Refreshing TeX Live xetex packages"
    sudo /Library/TeX/texbin/tlmgr update --self || true
    sudo /Library/TeX/texbin/tlmgr install xetex collection-xetex || true
    export PATH="/Library/TeX/texbin:$PATH"
  fi
}

install_linux_packages() {
  if ! command -v apt-get >/dev/null 2>&1; then
    echo "Error: this installer currently supports apt-based Linux distributions only." >&2
    exit 1
  fi

  log "Installing system PDF export packages via apt-get"
  export DEBIAN_FRONTEND=noninteractive
  apt-get update
  apt-get install -y \
    pandoc \
    texlive-xetex \
    texlive-fonts-recommended \
    texlive-latex-extra \
    fonts-noto-cjk \
    fonts-wqy-zenhei \
    libcairo2 \
    libgdk-pixbuf-2.0-0 \
    libpango-1.0-0 \
    libpangocairo-1.0-0 \
    libpangoft2-1.0-0 \
    libffi-dev \
    shared-mime-info
}

case "$(uname -s)" in
  Darwin)
    install_macos_packages
    ;;
  Linux)
    install_linux_packages
    ;;
  *)
    echo "Error: unsupported platform $(uname -s)." >&2
    exit 1
    ;;
esac

install_python_packages

log "Dependency probe"
"$PYTHON_BIN" -c "import importlib.util, shutil; mods=['reportlab','pypandoc','weasyprint','fpdf']; print({m: bool(importlib.util.find_spec(m)) for m in mods}); print({'pandoc': shutil.which('pandoc'), 'xelatex': shutil.which('xelatex')})"