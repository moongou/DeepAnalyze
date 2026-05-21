"""MaxCompute / ODPS analysis skill.

This skill packages Alibaba Cloud official MaxCompute guidance into a
structured, installable capability for ODPS-focused analysis tasks.
"""

from __future__ import annotations

import json
import sys
import time
from typing import Any, Dict, List

OFFICIAL_SOURCES = [
    {
        "title": "Download data from MaxCompute using the Java SDK",
        "url": "https://www.alibabacloud.com/help/en/maxcompute/user-guide/simple-download-example",
        "key_points": [
            "Run SQL first, then wait for success before reading results.",
            "Use ResultSet for lightweight reads and InstanceTunnel for controlled downloads.",
            "Choose the tunnel endpoint by region and network type.",
        ],
    },
    {
        "title": "MaxCompute Query Acceleration (MCQA)",
        "url": "https://www.alibabacloud.com/help/en/maxcompute/user-guide/maxcompute-query-acceleration",
        "key_points": [
            "Interactive acceleration is suited for ad hoc and BI-style low-latency queries.",
            "Enable fallback when acceleration cannot be used because of timeout or resource limits.",
            "Use Logview and execution logs to inspect query progress and fallback behavior.",
        ],
    },
    {
        "title": "Data + AI and data science",
        "url": "https://www.alibabacloud.com/help/en/maxcompute/user-guide/data-science-computing-overview",
        "key_points": [
            "PyODPS is the Python SDK layer for MaxCompute operations.",
            "Run SQL, DataFrame, and tunnel reads from a unified Python ecosystem.",
            "Keep heavy computation on MaxCompute instead of pulling raw data locally.",
        ],
    },
]

CORE_PLAYBOOK = {
    "connection_contract": {
        "required_fields": [
            "ODPS Endpoint",
            "Project name",
            "Access Key ID",
            "Access Key Secret",
        ],
        "optional_fields": [
            "Tunnel endpoint for VPC/intranet transfer",
            "MCQA interactive mode and fallback policy",
            "ODPS SQL hints such as odps.sql.mapper.split.size",
        ],
    },
    "execution_modes": [
        {
            "name": "SQL pushdown first",
            "when_to_use": "All table exploration, filtering, joins, aggregations, and candidate-set construction.",
            "actions": [
                "Reduce rows and columns in ODPS SQL before any Python/R step.",
                "Prefer project-local computation instead of exporting full tables.",
                "Treat uploaded files as enrichment inputs, not as a reason to bypass ODPS pushdown.",
            ],
        },
        {
            "name": "Interactive / accelerated query",
            "when_to_use": "Ad hoc analysis, BI-style slicing, and short-latency repeated queries.",
            "actions": [
                "Enable MCQA interactive mode when the project and quota allow it.",
                "Configure fallback for timeout, unsupported feature, upgrading, and no-resource cases.",
                "Capture Logview and execution logs for diagnostics.",
            ],
        },
        {
            "name": "Controlled result extraction",
            "when_to_use": "After SQL has already reduced the result set.",
            "actions": [
                "Use ResultSet/open_reader for small or streaming reads.",
                "Use InstanceTunnel only for bounded result sets and large controlled downloads.",
                "Avoid unbounded table export into local memory.",
            ],
        },
    ],
    "analysis_sequence": [
        "确认 Endpoint、Project、AK 权限和目标地域。",
        "先枚举目标 Project 下的核心表、分区、时间字段和业务主键。",
        "把过滤、关联、分组、采样和候选对象构建尽量下推到 ODPS SQL。",
        "只在得到受控结果集后再进入 Python/R、图表或报告生成。",
        "如果是交互式低延迟场景，优先考虑 MCQA，并显式设置 fallback。",
        "通过 Logview、执行 ID、阶段日志记录异常与回退原因。",
    ],
    "guardrails": [
        "不要在未缩减结果集前拉取全表到本地。",
        "不要把 DataWorks 当作直接 SQL 执行器；它更适合开发与调度编排。",
        "遇到大扫描时先限制时间窗、分区、样本量或实体范围。",
        "结论必须标注来自 ODPS 表、SQL 任务还是上传文件补充数据。",
    ],
}

SCENARIO_MAP = {
    "schema_profile": {
        "keywords": ["schema", "字段", "表", "结构", "metadata", "profile"],
        "focus": "schema_profile",
        "recommended_steps": [
            "列出主表、维表、时间字段、分区字段和主键候选。",
            "优先读取受限数量的表元数据，避免无边界全库扫描。",
            "给后续 SQL 任务标出主事实表与高价值维度表。",
        ],
    },
    "ad_hoc_query": {
        "keywords": ["ad hoc", "临时", "即席", "快速", "bi", "dashboard"],
        "focus": "interactive_query",
        "recommended_steps": [
            "优先判断当前项目是否适合 MCQA 交互式查询。",
            "设置 fallback，避免交互式失败后整条链路中断。",
            "限制返回行数并缓存可复用结果口径。",
        ],
    },
    "batch_extract": {
        "keywords": ["download", "导出", "tunnel", "extract", "批量"],
        "focus": "bounded_extract",
        "recommended_steps": [
            "先用 SQL 缩减结果集，再决定是否走 InstanceTunnel。",
            "确认地域和网络环境是否需要内网 tunnel endpoint。",
            "优先导出结果表而不是明细全量表。",
        ],
    },
    "risk_analysis": {
        "keywords": ["risk", "风险", "异常", "排名", "海关", "企业"],
        "focus": "risk_pushdown",
        "recommended_steps": [
            "先在 ODPS SQL 内构建风险候选集、基线和聚合指标。",
            "再把候选结果传给 Python/R 做排序、建图或报告增强。",
            "保留任务 ID、Logview 和 SQL 文本，形成可追溯证据链。",
        ],
    },
}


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


def _detect_scenarios(text: str) -> List[str]:
    lowered = text.lower()
    selected: List[str] = []
    for scenario_id, scenario in SCENARIO_MAP.items():
        keywords = scenario.get("keywords") if isinstance(scenario.get("keywords"), list) else []
        if any(str(keyword).lower() in lowered for keyword in keywords):
            selected.append(scenario_id)
    if not selected:
        selected = ["schema_profile", "risk_analysis"]
    return selected


def _collect_recommended_steps(scenarios: List[str]) -> List[str]:
    ordered: List[str] = []
    seen = set()
    for scenario_id in scenarios:
        scenario = SCENARIO_MAP.get(scenario_id) or {}
        for step in scenario.get("recommended_steps", []):
            if step in seen:
                continue
            ordered.append(step)
            seen.add(step)
    return ordered


def run_maxcompute_odps_analysis_skill(
    context: Dict[str, Any],
    config: Dict[str, Any] | None = None,
) -> Dict[str, Any]:
    cfg = dict(config or {})
    text = _flatten_text(
        [
            context.get("task"),
            context.get("prompt"),
            context.get("analysis_goal"),
            context.get("question"),
            context.get("constraints"),
            context.get("notes"),
        ]
    )
    scenarios = _detect_scenarios(text)
    recommended_steps = _collect_recommended_steps(scenarios)
    scenario_payload = [
        {
            "id": scenario_id,
            "focus": SCENARIO_MAP.get(scenario_id, {}).get("focus"),
            "recommended_steps": SCENARIO_MAP.get(scenario_id, {}).get("recommended_steps", []),
        }
        for scenario_id in scenarios
    ]

    return {
        "skill_id": "maxcompute-odps-analyst",
        "name": "MaxCompute / ODPS Analyst",
        "version": str(cfg.get("version") or "1.0.0"),
        "executed_at": int(time.time()),
        "official_sources": OFFICIAL_SOURCES,
        "playbook": CORE_PLAYBOOK,
        "detected_scenarios": scenario_payload,
        "recommended_steps": recommended_steps,
        "delivery_requirements": {
            "must_keep": [
                "ODPS SQL first, local analysis second",
                "Logview or execution trace for long-running jobs",
                "Bounded extraction only after reduction",
                "Fallback policy for interactive acceleration paths",
            ],
            "report_notes": [
                "标明使用的是 ODPS SQL、MCQA、ResultSet 还是 InstanceTunnel。",
                "区分官方数据仓结果与上传文件补充结果。",
                "对大表扫描、回退执行和结果截断给出边界说明。",
            ],
        },
    }


def _run_from_stdin() -> None:
    raw = sys.stdin.read().strip()
    payload = json.loads(raw) if raw else {}
    context = payload.get("context") if isinstance(payload.get("context"), dict) else {}
    config = payload.get("config") if isinstance(payload.get("config"), dict) else {}
    output = run_maxcompute_odps_analysis_skill(context=context, config=config)
    sys.stdout.write(json.dumps(output, ensure_ascii=False))


if __name__ == "__main__":
    _run_from_stdin()