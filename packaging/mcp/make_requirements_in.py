#!/usr/bin/env python3
"""Generate ``requirements-mcp.in`` from the project's pinned requirement list.

The transformation is kept in one place so the input file can be regenerated and
reviewed. Every rule must match exactly once; a changed upstream pin fails loudly
instead of being skipped silently.
"""
from __future__ import annotations

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SOURCE = ROOT / "requirements_python.txt"

# 仅限 macOS 的 MLX 系列，以及需要本机 R 的 rpy2 系列；与 docker/Dockerfile.local
# 和 scripts/ecs_remote_release.sh 的过滤规则一致。
EXCLUDED = re.compile(r"^(mlx|mlx-lm|mlx-metal|rpy2|rpy2-rinterface|rpy2-robjects)==")

# 为引入 MCP SDK 而必须放宽的固定版本：包名 -> (原固定版本, 新约束, 原因)。
PIN_OVERRIDES = {
    "idna": ("3.15", ">=3.18", "MCP SDK 依赖的 httpx2 要求 idna>=3.18"),
}

EXTRAS = """
# --- 与现有镜像对齐的附加项（docker/Dockerfile.local、scripts/ecs_remote_release.sh） ---
xgboost==3.2.0
PyJWT>=2.13.0
bcrypt>=4.0.0

# --- MCP 服务（官方 Python SDK v2，Streamable HTTP） ---
mcp>=2,<3
"""

HEADER = """\
# DeepAnalyze MCP 离线安装包：依赖输入（由 packaging/mcp/lock.sh 生成，请勿手改）
#
# 来源与规则：
#   - 主体来自 requirements_python.txt 的固定版本（docker/Dockerfile.local 同样使用这份清单）；
#   - 过滤仅限 macOS 的 mlx 系列和需要本机 R 的 rpy2 系列；
#   - 放宽 {overrides}；
#   - 追加现有镜像额外安装的 xgboost、PyJWT、bcrypt，以及 MCP 服务本身依赖的官方 SDK。
# 目标：麒麟 V10 / 鲲鹏 920（linux aarch64）、CPython 3.12、仅使用二进制 wheel。
# 修改依赖后运行 bash packaging/mcp/lock.sh 重新生成锁文件并重新构建安装包。
"""


def main() -> int:
    lines = SOURCE.read_text(encoding="utf-8").splitlines()
    excluded = [line for line in lines if EXCLUDED.match(line)]
    kept = [line for line in lines if not EXCLUDED.match(line)]
    expected_excluded = {"mlx", "mlx-lm", "mlx-metal", "rpy2", "rpy2-rinterface", "rpy2-robjects"}
    found = {line.split("==")[0] for line in excluded}
    if found != expected_excluded:
        print(f"过滤结果与预期不符：{sorted(found)}", file=sys.stderr)
        return 1

    for name, (old_version, _constraint, reason) in PIN_OVERRIDES.items():
        pattern = re.compile(rf"^{re.escape(name)}==([^ ]+)$")
        matches = [line for line in kept if pattern.match(line)]
        if len(matches) != 1 or pattern.match(matches[0]).group(1) != old_version:
            print(f"{name} 的固定版本已不是 {old_version}，请复核 PIN_OVERRIDES：{matches}", file=sys.stderr)
            return 1
        kept = [f"{name}{_constraint}" if line == matches[0] else line for line in kept]

    overrides = "、".join(f"{name}=={old} 为 {name}{new}（{reason}）" for name, (old, new, reason) in PIN_OVERRIDES.items())
    print(HEADER.format(overrides=overrides))
    print("\n".join(kept))
    print(EXTRAS, end="")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
