"""Offline, deterministic artifact grading. No model calls or dynamic user code."""
from __future__ import annotations

import hashlib
import importlib
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

VERSION_KEYS = ("model", "prompt", "knowledge", "skill")
STATISTICS_CALLS = (
    "convert_unit", "assess_data_quality", "assess_join_cardinality", "percentile",
    "compare_prices", "persistent_anomalies", "threshold_sensitivity",
)
CALL_MODULES = {
    **{name: "statistics" for name in STATISTICS_CALLS},
    "build_evidence_graph": "semantics", "select_semantic_definitions": "semantics",
    "validate_report": "review", "render_report": "reports",
    "validate_spec": "models", "validate_finding": "models",
}
STATUSES = ("passed", "failed", "needs_expert_review", "not_executed")
MAX_ARTIFACT_BYTES = 16 * 1024 * 1024


def read_json(path: Path) -> Any:
    if path.stat().st_size > MAX_ARTIFACT_BYTES:
        raise ValueError("评测文件超过 16 MiB 限制")
    return json.loads(path.read_text(encoding="utf-8"))


def load_cases(path: Path | None = None) -> list[dict]:
    cases = read_json(path or Path(__file__).with_name("eval_cases.json"))
    validate_cases(cases)
    return cases


def validate_cases(cases: list[dict]) -> None:
    if not isinstance(cases, list) or not cases:
        raise ValueError("案例必须为非空数组")
    ids = [case.get("id") for case in cases if isinstance(case, dict)]
    if len(ids) != len(cases) or any(not isinstance(i, str) or not i for i in ids):
        raise ValueError("案例 ID 必须为非空字符串")
    if len(ids) != len(set(ids)):
        raise ValueError("案例 ID 重复")
    for case in cases:
        _validate_case(case)


def _validate_case(case: dict) -> None:
    if not case.get("title") or not case.get("category"):
        raise ValueError("案例需要名称和分类")
    if case.get("kind") == "scenario":
        if case.get("expert_status") != "pending" or case.get("probability_sample") is not False:
            raise ValueError("初始场景必须标记专家待审且不可充当概率样本")
        if not case.get("prompt") or not case.get("rubric"):
            raise ValueError("专家场景需要业务任务和审核标准")
        return
    if case.get("kind") != "synthetic" or case.get("call") not in CALL_MODULES:
        raise ValueError("未知案例类型或非允许的内置被测函数")
    if not isinstance(case.get("arguments"), dict) or not case.get("checks"):
        raise ValueError("合成案例必须包含参数和确定性断言")
    for check in case["checks"]:
        if not isinstance(check, dict) or set(check) != {"path", "equals"}:
            raise ValueError("断言仅支持 path 和 equals")
        if not isinstance(check["path"], list) or any(type(p) not in (str, int) for p in check["path"]):
            raise ValueError("断言路径必须为字符串或整数数组")


def fingerprint(value: Any) -> str:
    encoded = json.dumps(value, ensure_ascii=False, sort_keys=True, allow_nan=False)
    return hashlib.sha256(encoded.encode("utf-8")).hexdigest()


def _run_case(case: dict) -> dict:
    try:
        module = importlib.import_module(f"analysis_assurance.{CALL_MODULES[case['call']]}")
    except ImportError:
        return {"execution_status": "not_executed", "reason": "被测模块或其依赖不可用"}
    try:
        if case["call"] in ("validate_spec", "validate_finding"):
            model = getattr(module, "AnalysisSpec" if case["call"] == "validate_spec" else "Finding")
            return {"result": model.model_validate(case["arguments"]).model_dump(mode="json")}
        function = getattr(module, case["call"])
        return {"result": function(**case["arguments"])}
    except Exception as exc:
        # Exception class is part of the observation; never echo internal data or credentials.
        return {"error_type": type(exc).__name__}


def run_builtin(cases: list[dict]) -> dict:
    validate_cases(cases)
    return {case["id"]: _run_case(case) for case in cases if case["kind"] == "synthetic"}


def _check(observation: dict, assertion: dict) -> bool:
    value: Any = observation
    try:
        for part in assertion["path"]:
            if isinstance(value, list) and (type(part) is not int or part < 0):
                return False
            value = value[part]
    except (KeyError, IndexError, TypeError):
        return False
    return fingerprint(value) == fingerprint(assertion["equals"])


def _grade(case: dict, observation: Any) -> dict:
    common = {"case_id": case["id"], "kind": case["kind"], "category": case["category"],
              "case_hash": fingerprint(case)}
    if case["kind"] == "scenario":
        return {**common, "status": "needs_expert_review", "reason": "初始业务场景尚未经专家确认"}
    if observation is None or observation.get("execution_status") == "not_executed":
        return {**common, "status": "not_executed", "reason": "未提供执行产物或被测能力不可用"}
    outcomes = [_check(observation, check) for check in case["checks"]]
    return {**common, "status": "passed" if all(outcomes) else "failed",
            "assertions": outcomes, "observation_hash": fingerprint(observation)}


def evaluate(cases: list[dict], observations: dict, versions: dict) -> dict:
    validate_cases(cases)
    if any(not isinstance(versions.get(key), str) or not versions[key].strip() for key in VERSION_KEYS):
        raise ValueError("必须记录 model/prompt/knowledge/skill 四个版本")
    known_ids = {case["id"] for case in cases}
    if not isinstance(observations, dict) or set(observations) - known_ids:
        raise ValueError("执行产物存在未知案例 ID")
    if any(not isinstance(value, dict) for value in observations.values()):
        raise ValueError("每条执行产物必须是 JSON 对象")
    results = [_grade(case, observations.get(case["id"])) for case in cases]
    counts = {status: sum(r["status"] == status for r in results) for status in STATUSES}
    executed = counts["passed"] + counts["failed"]
    return {"schema_version": 1, "created_at": datetime.now(timezone.utc).isoformat(),
            "versions": dict(versions), "suite_hash": fingerprint(cases),
            "summary": {**counts, "automatic_executed": executed,
                        "automatic_pass_rate": counts["passed"] / executed if executed else None},
            "business_pass_rate": None, "probability_sample_count": 0, "results": results}


def compare_baseline(current: dict, baseline: dict) -> dict:
    if baseline.get("schema_version") != 1 or not isinstance(baseline.get("results"), list):
        raise ValueError("基线报告格式不受支持")
    old = {item["case_id"]: item for item in baseline["results"]}
    comparable = [r for r in current["results"] if r["case_id"] in old
                  and r["case_hash"] == old[r["case_id"]].get("case_hash")]
    changed = {k: {"before": baseline.get("versions", {}).get(k), "after": current["versions"].get(k)}
               for k in set(current["versions"]) | set(baseline.get("versions", {}))
               if baseline.get("versions", {}).get(k) != current["versions"].get(k)}
    return {"version_changes": changed,
            "regressions": [r["case_id"] for r in comparable if old[r["case_id"]]["status"] == "passed" and r["status"] == "failed"],
            "improvements": [r["case_id"] for r in comparable if old[r["case_id"]]["status"] == "failed" and r["status"] == "passed"],
            "incomparable": [r["case_id"] for r in current["results"] if r not in comparable],
            "removed": sorted(set(old) - {r["case_id"] for r in current["results"]})}
