"""Customs risk analysis skill.

This skill extracts and consolidates customs-domain risk analysis methods,
rules, and execution workflow so the platform can load it as an independent,
installable capability.
"""

from __future__ import annotations

import json
import sys
import time
from typing import Any, Dict, List

MISSION_STATEMENT = {
    "title": "Customs Risk Prevention Mission",
    "objective": "Support customs supervision, risk prevention, and compliance enforcement with data-driven evidence.",
    "core_principles": [
        "National security first",
        "Risk-led supervision",
        "Evidence-chain conclusions",
        "Actionable recommendations",
    ],
}

RISK_DIRECTIONS = [
    {
        "name": "Smuggling and procedural violations",
        "keywords": ["smuggling", "concealment", "declaration mismatch", "绕关", "夹藏", "伪报"],
        "signals": [
            "Abnormal declaration frequency spikes",
            "High-value goods with low declared value",
            "Inconsistent route, cargo, and declaration records",
        ],
    },
    {
        "name": "Safety access violations",
        "keywords": ["safety access", "permit", "准入", "许可", "管制物品"],
        "signals": [
            "Controlled goods without required permissions",
            "Missing or expired supervision certificates",
            "Repeated declarations rejected by compliance checks",
        ],
    },
    {
        "name": "Certificate and tax document evasion",
        "keywords": ["certificate", "license", "origin certificate", "监管证件", "逃证", "逃税"],
        "signals": [
            "Document type and commodity mismatch",
            "Abnormal certificate reuse patterns",
            "Unsupported preferential policy claims",
        ],
    },
    {
        "name": "Tax avoidance and valuation manipulation",
        "keywords": ["transfer pricing", "under-invoicing", "origin manipulation", "价格", "税收规避"],
        "signals": [
            "Price deviation against peer commodity benchmarks",
            "Frequent origin-country switches with stable suppliers",
            "HS code shifts near tariff boundaries",
        ],
    },
]

FOCUS_METHODS = {
    "price": {
        "title": "Price anomaly and valuation analysis",
        "rules": [
            "Build peer benchmark prices by HS code, origin, and period",
            "Measure deviation with z-score and IQR",
            "Flag repeated low-value declarations with high volume",
        ],
        "recommended_outputs": ["price_deviation_table", "outlier_entity_ranking", "benchmark_chart"],
    },
    "classification": {
        "title": "Commodity classification consistency analysis",
        "rules": [
            "Compare commodity description against declared HS code",
            "Track HS code drift by the same enterprise and product",
            "Cross-check tariff rate deltas and tax impact",
        ],
        "recommended_outputs": ["hs_mismatch_cases", "code_shift_timeline", "tax_impact_estimate"],
    },
    "certificate": {
        "title": "Regulatory certificate compliance analysis",
        "rules": [
            "Verify certificate type against supervision requirements",
            "Check validity period, issuer consistency, and reuse frequency",
            "Identify missing-certificate declarations by commodity and route",
        ],
        "recommended_outputs": ["certificate_gap_list", "compliance_heatmap", "high_risk_entities"],
    },
    "network": {
        "title": "Penetrative relationship network analysis",
        "rules": [
            "Build graph over enterprises, legal persons, agents, routes, and accounts",
            "Apply centrality, community detection, and suspicious topology checks",
            "Trace multi-hop paths to identify ultimate controllers",
        ],
        "recommended_outputs": ["risk_graph_nodes", "community_clusters", "control_path_evidence"],
    },
}

WORKFLOW_TEMPLATE = [
    {
        "stage": "data_exploration",
        "goal": "Build data dictionary and identify key customs entities",
        "checkpoints": [
            "Field semantic mapping",
            "Null and uniqueness profile",
            "Commodity and certificate field availability",
        ],
    },
    {
        "stage": "analysis_planning",
        "goal": "Select risk dimensions and define execution tree",
        "checkpoints": [
            "Primary risk direction",
            "Evidence requirements",
            "Deliverable format",
        ],
    },
    {
        "stage": "intelligent_execution",
        "goal": "Run SQL/Python/R analysis tasks with retries",
        "checkpoints": [
            "Small probe before long jobs",
            "Error recovery and fallback",
            "Intermediate artifact persistence",
        ],
    },
    {
        "stage": "insight_synthesis",
        "goal": "Assemble evidence chain and stage conclusions",
        "checkpoints": [
            "Fact-to-inference mapping",
            "Risk level scoring",
            "Boundary and uncertainty notes",
        ],
    },
    {
        "stage": "report_delivery",
        "goal": "Produce professional report and action recommendations",
        "checkpoints": [
            "PDF/DOCX/PPTX completeness",
            "Chart-to-claim alignment",
            "Priority and follow-up tasks",
        ],
    },
]

RULE_LIBRARY = [
    {
        "rule_id": "CR-PRICE-001",
        "name": "Low declaration price persistence",
        "trigger": "Entity repeatedly declares prices below peer lower quartile",
        "required_evidence": ["peer benchmark", "transaction history", "commodity grouping"],
        "risk_level": "high",
    },
    {
        "rule_id": "CR-HS-002",
        "name": "HS code drift near tariff boundaries",
        "trigger": "Frequent code switching for similar goods with tariff impact",
        "required_evidence": ["hs history", "commodity text similarity", "tax rate table"],
        "risk_level": "high",
    },
    {
        "rule_id": "CR-CERT-003",
        "name": "Regulatory certificate mismatch",
        "trigger": "Declared certificate type does not satisfy commodity supervision rules",
        "required_evidence": ["certificate metadata", "commodity regulation mapping"],
        "risk_level": "medium",
    },
    {
        "rule_id": "CR-NET-004",
        "name": "Hidden control via multi-hop network",
        "trigger": "High centrality connectors across multiple risky entities",
        "required_evidence": ["entity graph", "path traces", "ownership links"],
        "risk_level": "high",
    },
]


def _flatten_text(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, str):
        return value
    if isinstance(value, (list, tuple, set)):
        return " ".join(_flatten_text(item) for item in value)
    if isinstance(value, dict):
        return " ".join(_flatten_text(item) for item in value.values())
    return str(value)


def _collect_focus_terms(text: str) -> List[str]:
    lowered = text.lower()
    focus_terms: List[str] = []
    alias_map = {
        "price": ["price", "pricing", "价格", "低报", "估价"],
        "classification": ["hs", "classification", "归类", "商品编码"],
        "certificate": ["certificate", "license", "监管证件", "准入", "许可证"],
        "network": ["network", "graph", "关联", "关系", "穿透"],
    }

    for key, aliases in alias_map.items():
        if any(alias in lowered for alias in aliases):
            focus_terms.append(key)

    if not focus_terms:
        focus_terms = ["price", "classification", "certificate", "network"]

    seen = set()
    ordered_terms: List[str] = []
    for item in focus_terms:
        if item in seen:
            continue
        ordered_terms.append(item)
        seen.add(item)
    return ordered_terms


def _selected_methods(focus_terms: List[str]) -> Dict[str, Any]:
    return {term: FOCUS_METHODS[term] for term in focus_terms if term in FOCUS_METHODS}


def _selected_rules(focus_terms: List[str]) -> List[Dict[str, Any]]:
    selected: List[Dict[str, Any]] = []
    for rule in RULE_LIBRARY:
        rid = rule.get("rule_id", "")
        if rid.startswith("CR-PRICE") and "price" in focus_terms:
            selected.append(rule)
        elif rid.startswith("CR-HS") and "classification" in focus_terms:
            selected.append(rule)
        elif rid.startswith("CR-CERT") and "certificate" in focus_terms:
            selected.append(rule)
        elif rid.startswith("CR-NET") and "network" in focus_terms:
            selected.append(rule)

    if not selected:
        selected = list(RULE_LIBRARY)
    return selected


def run_customs_risk_analysis_skill(
    context: Dict[str, Any],
    config: Dict[str, Any] | None = None,
) -> Dict[str, Any]:
    cfg = dict(config or {})
    text = _flatten_text(
        [
            context.get("task"),
            context.get("prompt"),
            context.get("analysis_goal"),
            context.get("constraints"),
            context.get("notes"),
        ]
    )
    focus_terms = _collect_focus_terms(text)
    selected_methods = _selected_methods(focus_terms)
    selected_rules = _selected_rules(focus_terms)

    response = {
        "skill_id": "customs-risk-analysis-skill",
        "name": "Customs-risk-analysis-skill",
        "version": str(cfg.get("version") or "1.0.0"),
        "executed_at": int(time.time()),
        "mission": MISSION_STATEMENT,
        "risk_directions": RISK_DIRECTIONS,
        "focus_terms": focus_terms,
        "methodology": selected_methods,
        "workflow": WORKFLOW_TEMPLATE,
        "rules": selected_rules,
        "report_requirements": {
            "structure": [
                "facts",
                "inference",
                "stage_conclusion",
                "supporting_visualization",
            ],
            "quality_gates": [
                "no template-only placeholders",
                "all conclusions must map to evidence",
                "chart claim alignment",
                "explicit boundary notes",
            ],
        },
        "platformization_recommendations": [
            "Keep customs logic isolated as a loadable skill package",
            "Separate skill registry, install state, and runtime execution contracts",
            "Provide policy-scoped permissions per installed skill",
            "Standardize skill outputs for cross-skill orchestration",
        ],
    }
    return response


def _run_from_stdin() -> None:
    raw = sys.stdin.read().strip()
    payload = json.loads(raw) if raw else {}
    context = payload.get("context") if isinstance(payload.get("context"), dict) else {}
    config = payload.get("config") if isinstance(payload.get("config"), dict) else {}
    output = run_customs_risk_analysis_skill(context=context, config=config)
    sys.stdout.write(json.dumps(output, ensure_ascii=False))


if __name__ == "__main__":
    _run_from_stdin()
