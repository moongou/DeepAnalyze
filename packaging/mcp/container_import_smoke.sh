#!/usr/bin/env bash
# 在 glibc 2.28 的 arm64 Linux 容器里，用随包解释器逐个导入全部第三方库。
# 用法：bash container_import_smoke.sh <缓存目录（含 python-linux-aarch64 与 site-aarch64）>
set -euo pipefail
CACHE="$(cd "$1" && pwd)"
docker run --rm -v "$CACHE:/cache:ro" -v "$(cd "$(dirname "$0")" && pwd)/import_smoke.py:/smoke.py:ro" rockylinux:8 \
  bash -c '
    echo "glibc: $(getconf GNU_LIBC_VERSION)  arch: $(uname -m)"
    for lib in libstdc++.so.6 libgcc_s.so.1; do
      path="$(ldconfig -p | awk -v n="$lib" "\$3 ~ n\"\$\" {print \$3; exit}")"
      if [ -n "$path" ]; then
        echo "$lib -> $path  最高 GLIBCXX: $(strings "$path" | grep -E "^GLIBCXX_3\.4\.[0-9]+$" | sort -t. -k3 -n | tail -n 1)"
      else
        echo "$lib 未安装"
      fi
    done
    PY=/cache/python-linux-aarch64/cpython-3.12.13-linux-aarch64-gnu/bin/python3.12
    "$PY" -I -B /smoke.py /cache/site-aarch64
  '
