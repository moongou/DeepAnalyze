#!/usr/bin/env python3
"""Execute deterministic assurance checks or grade saved offline observations."""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "demo" / "chat"))
from analysis_assurance.evaluation import (
    compare_baseline, evaluate, fingerprint, load_cases, read_json, run_builtin,
)


def parser() -> argparse.ArgumentParser:
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--cases", type=Path)
    source = cli.add_mutually_exclusive_group()
    source.add_argument("--run", action="store_true", help="执行允许的本地纯函数，不调用模型")
    source.add_argument("--observations", type=Path, help="按 case ID 索引的真实执行产物 JSON")
    cli.add_argument("--output", type=Path)
    cli.add_argument("--baseline", type=Path)
    cli.add_argument("--require-expert", action="store_true")
    for name in ("model", "prompt", "knowledge", "skill"):
        cli.add_argument(f"--{name}-version", default="not-used:deterministic-only")
    return cli


def main() -> int:
    args = parser().parse_args()
    try:
        cases = load_cases(args.cases)
        observations = run_builtin(cases) if args.run else (read_json(args.observations) if args.observations else {})
        versions = {key: getattr(args, f"{key}_version") for key in ("model", "prompt", "knowledge", "skill")}
        source_root = Path(__file__).resolve().parents[1] / "demo" / "chat" / "analysis_assurance"
        implementation = {p.name: fingerprint(p.read_text(encoding="utf-8")) for p in sorted(source_root.glob("*.py"))}
        report = {**evaluate(cases, observations, {**versions, "implementation": fingerprint(implementation)}),
                  "observation_source": "builtin-functions" if args.run else "external-artifact" if args.observations else "none"}
        if args.baseline:
            report = {**report, "comparison": compare_baseline(report, read_json(args.baseline))}
        output = json.dumps(report, ensure_ascii=False, indent=2, allow_nan=False) + "\n"
        if args.output:
            args.output.write_text(output, encoding="utf-8")
        print(output, end="")
        if report["summary"]["failed"]:
            return 1
        if report["summary"]["not_executed"] or (args.require_expert and report["summary"]["needs_expert_review"]):
            return 3
        return 0
    except (OSError, ValueError, KeyError, TypeError) as exc:
        print(f"评测输入或产物无效：{type(exc).__name__}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
