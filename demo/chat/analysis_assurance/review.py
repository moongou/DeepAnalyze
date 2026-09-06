"""Conservative deterministic publication gate, independent of model confidence."""
from __future__ import annotations

import re
from typing import Mapping, Sequence


def _dict(value):
    return value.model_dump(mode="json") if hasattr(value, "model_dump") else dict(value)


def _identifier(item):
    return item.get("id", item.get("step_id", ""))


def _issue(code, message, severity="error", finding_id=""):
    return {"code": code, "message": message, "severity": severity, "finding_id": finding_id}


def evidence_is_traceable(item: Mapping) -> bool:
    checksum = item.get("sha256") or item.get("artifact_hash", "")
    source_version = item.get("source_version") or item.get("snapshot_id")
    return bool(item.get("step_id") and item.get("source_id") and source_version
                and re.fullmatch(r"[a-f0-9]{64}", checksum)
                and item.get("status", "verified") not in {"failed", "stale", "pending"})


def _evidence_issues(evidence, steps):
    completed = {_identifier(step) for step in steps if step.get("status") in {"completed", "succeeded"}}
    return [_issue("unverified_execution", f"证据 {item['id']} 缺少来源版本、产物校验或成功执行记录")
            for item in evidence if not evidence_is_traceable(item) or item.get("step_id") not in completed]


def _metric_issues(finding, referenced):
    refs = finding.get("metric_refs", ())
    if not refs:
        return [_issue("missing_metric_binding", "发现未绑定可复算指标，不能作为已验证事实", "warning", finding.get("id", ""))]
    indexed = {item["id"]: item for item in referenced}
    return [_issue("invalid_metric_reference", "发现引用了不存在或未关联的指标", finding_id=finding.get("id", ""))
            for ref in refs if not isinstance(ref, Mapping) or ref.get("metric") not in indexed.get(ref.get("evidence_id"), {}).get("metrics", {})]


def _finding_issues(finding, evidence):
    identifier = finding.get("id", "")
    refs = tuple(finding.get("evidence_ids", ()))
    missing = [ref for ref in refs if ref not in evidence]
    items = [evidence[ref] for ref in refs if ref in evidence]
    issues = ([_issue("missing_evidence", "发现缺少有效证据引用", finding_id=identifier)] if not refs or missing else [])
    issues += _metric_issues(finding, items)
    text = str(finding.get("statement", finding.get("claim", "")))
    full_claim = finding.get("scope") == "all" or bool(re.search(r"(?:全部|全量|所有).{0,10}(?:记录|企业|数据|对象)|完整覆盖", text))
    if full_claim and any(item.get("truncated") or item.get("limitations") for item in items):
        issues += [_issue("unsupported_full_coverage", "受限样本不能支持全量判断", finding_id=identifier)]
    if finding.get("probability") is not None or re.search(r"(?:走私|违法|违规).{0,8}概率|概率.{0,8}(?:走私|违法|违规)", text):
        issues += [_issue("uncalibrated_probability", "概率功能尚未通过校准验收，不能输出违法概率", finding_id=identifier)]
    checked = finding.get("counterevidence_checked", False)
    reasons = finding.get("alternative_explanations") or finding.get("counter_evidence_ids") or finding.get("counterevidence")
    if not checked or not reasons or finding.get("missing_checks"):
        issues += [_issue("counterevidence_incomplete", "反证及合理替代解释仍需核实", "warning", identifier)]
    invalid_counters = [ref for ref in finding.get("counter_evidence_ids", ()) if ref not in evidence]
    if invalid_counters:
        issues += [_issue("invalid_counterevidence", "反证引用不存在", finding_id=identifier)]
    if any(item.get("truncated") or item.get("limitations") for item in items):
        issues += [_issue("limited_evidence", "证据有覆盖或质量限制，应给出条件性判断", "warning", identifier)]
    if len({item.get("source_version", item.get("snapshot_id")) for item in items}) > 1:
        issues += [_issue("mixed_snapshots", "发现引用不同数据快照，需核对时间口径", "warning", identifier)]
    return issues


def _coverage(spec, steps, evidence, findings):
    finished = [step for step in steps if step.get("status") in {"completed", "succeeded"}]
    def covered(identifier):
        matching = [step for step in finished if identifier in step.get("constraint_ids", ())]
        supports = [item for item in evidence if item.get("step_id") in {_identifier(step) for step in matching} and evidence_is_traceable(item)]
        return bool(supports and any(identifier in finding.get("constraint_ids", ()) for finding in findings))
    return [{"constraint_id": item["id"], "text": item.get("text", ""),
             "status": "completed" if covered(item["id"]) else ("unavailable" if item.get("status") == "unavailable" else "pending")}
            for item in spec.get("constraints", ())]


def validate_report(spec, steps: Sequence, evidence: Sequence, findings: Sequence) -> dict:
    """A verified result certifies deterministic bindings, never legal truth.

    Callers must supply server-recorded execution/evidence, not client attestations.
    Free-form model prose is excluded from verified report facts by the renderer.
    """
    spec = _dict(spec)
    steps, evidence, findings = tuple(map(_dict, steps)), tuple(map(_dict, evidence)), tuple(map(_dict, findings))
    index = {item["id"]: item for item in evidence}
    coverage = _coverage(spec, steps, evidence, findings)
    issues = _evidence_issues(evidence, steps) + [issue for finding in findings for issue in _finding_issues(finding, index)]
    if len(index) != len(evidence):
        issues += [_issue("duplicate_evidence", "证据编号重复")]
    if not findings:
        issues += [_issue("no_findings", "尚无经检查的分析发现")]
    if not spec.get("constraints") or any(item["status"] != "completed" for item in coverage):
        issues += [_issue("uncovered_constraints", "部分业务要求未完成或尚未明确", "warning")]
    status = "draft" if any(item["severity"] == "error" for item in issues) else ("conditional" if issues else "verified")
    return {"status": status, "issues": issues, "coverage": coverage, "probability_enabled": False,
            "meaning": "verified 仅表示执行和指标引用校验通过；风险定性与处置仍须人工审核"}
