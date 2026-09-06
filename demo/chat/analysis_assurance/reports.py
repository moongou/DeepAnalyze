"""Deterministic evidence report; export consumes this Markdown unchanged."""
from __future__ import annotations

import html
import json
from typing import Mapping

from .review import validate_report


STATUS_LABELS = {"draft": "草稿：校验未通过", "conditional": "条件性报告：仍有待核事项", "verified": "证据与指标引用校验通过"}


def _dict(value):
    return value.model_dump(mode="json") if hasattr(value, "model_dump") else dict(value)


def _text(value):
    text = html.escape(str(value), quote=False).replace("\n", " ").replace("\r", " ")
    return text.replace("|", "\\|").replace("[", "\\[").replace("]", "\\]")


def _metric_value(value):
    if isinstance(value, Mapping):
        return json.dumps(value, ensure_ascii=False, sort_keys=True, allow_nan=False)
    if isinstance(value, (tuple, list)):
        return json.dumps(value, ensure_ascii=False, allow_nan=False)
    return str(value)


def _metric_lines(findings, evidence):
    index = {item["id"]: item for item in evidence}
    lines = []
    for finding in findings:
        identifier = _text(finding.get("id", ""))
        refs = [ref for ref in finding.get("metric_refs", ()) if isinstance(ref, Mapping)]
        valid = [ref for ref in refs if ref.get("evidence_id") in finding.get("evidence_ids", ()) and ref.get("metric") in index.get(ref.get("evidence_id"), {}).get("metrics", {})]
        items = [f"- {identifier} · {_text(ref['metric'])}：{_text(_metric_value(index[ref['evidence_id']]['metrics'][ref['metric']]))}（证据 {_text(ref['evidence_id'])}）" for ref in valid]
        lines = [*lines, *(items or [f"- {identifier}：尚无可复算指标，不能作为已验证事实。"])]
    return lines or ["尚无分析发现。"]


def _evidence_lines(evidence):
    return [f"- {_text(item['id'])}：来源 {_text(item.get('source_id', '未记录'))}；版本 {_text(item.get('source_version') or item.get('snapshot_id', '未记录'))}；步骤 {_text(item.get('step_id', ''))}；SHA-256 `{_text(item.get('sha256') or item.get('artifact_hash', '未记录'))}`。"
            for item in evidence] or ["尚无证据。"]


def _coverage_lines(review):
    labels = {"completed": "完成", "unavailable": "无法完成", "pending": "待确认"}
    return [f"- {_text(item['constraint_id'])}：{_text(item.get('text', ''))} — {labels[item['status']]}。" for item in review["coverage"]]


def _counter_lines(findings):
    def describe(item):
        checked = "已记录检查" if item.get("counterevidence_checked") else "尚未完成反证核查"
        refs = ", ".join(_text(ref) for ref in item.get("counter_evidence_ids", ())) or "无"
        missing = "；".join(_text(text) for text in item.get("missing_checks", ())) or "仍需业务人员核查解释的适用性"
        return f"- {_text(item.get('id', ''))}：{checked}；反证编号：{refs}；待核：{missing}。"
    return [describe(item) for item in findings] or ["尚未开展反证核查。"]


def render_report(spec, steps, evidence, findings, review=None) -> str:
    """Re-run the gate; callers cannot publish by passing status='verified'.

    Arbitrary model statement/claim/summary text is deliberately not interpolated
    as facts. Numbers are rendered only from server-produced evidence metrics.
    """
    spec = _dict(spec)
    steps, evidence, findings = tuple(map(_dict, steps)), tuple(map(_dict, evidence)), tuple(map(_dict, findings))
    checked = validate_report(spec, steps, evidence, findings)
    limitations = [str(value) for item in evidence for value in item.get("limitations", ())]
    warnings = [item["message"] for item in checked["issues"]]
    objects = [f"- 发现 {_text(item.get('id', ''))}：待核对象 {', '.join(_text(obj) for obj in item.get('object_refs', ())) or '尚未确认'}；核查优先级 {_text(item.get('priority', '未分级'))}（分析建议，非违法概率）。" for item in findings]
    sections = [
        ("一、分析目标、范围及执行摘要", [f"用户目标：{_text(spec.get('goal', ''))}", f"状态：{STATUS_LABELS[checked['status']]}。", f"粒度：{_text(spec.get('entity_grain', '未确认'))}；时间范围：{_text(spec.get('time_range', '未确认'))}。", *_coverage_lines(checked)]),
        ("二、数据来源、业务口径与质量限制", [*_evidence_lines(evidence), *[f"- {_text(value)}" for value in limitations], "样本、截断或未确认数据覆盖的结果不能解释为全量核查。"]),
        ("三、核心发现及验证过程", _metric_lines(findings, evidence)),
        ("四、风险机制解释、反证及替代解释", [*_counter_lines(findings), "机制解释仍须结合业务依据核实；相关性不代表因果关系。"]),
        ("五、关联延伸与新增发现", ["延伸仅使用本次执行所得证据；共址、同名与图连通性不构成控制关系或共同违法认定。", "尚未登记证据支持的延伸内容不作为正式发现。"]),
        ("六、重点风险对象与核查优先级", objects or ["尚无已确认的重点对象。"]),
        ("七、不确定性、未完成核查及后续建议", [*[f"- {_text(value)}" for value in warnings], "最终风险定性与处置须经人工核查；尚未核查不作为正常样本。"]),
        ("八、附件：对象清单、证据索引与口径记录", [*_evidence_lines(evidence), "指标名称与取值见第三节。原始查询、参数及产物保存在对应任务的证据记录中。", "本报告由证据记录确定性生成，导出 PDF/DOCX 时应保持数字与内容不变。"]),
    ]
    return "# 专项风险分析报告\n" + "".join(f"\n## {title}\n\n" + "\n\n".join(lines) + "\n" for title, lines in sections)
