from __future__ import annotations

import hashlib
import json
import os
import re
import sqlite3
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional


CASE_FINDING_DEFAULT_CONFIG: Dict[str, Any] = {
    "enabled": True,
    "automation_mode": "review_first",
    "source_connectors": [
        {
            "id": "webhook-default",
            "name": "外部查发信息推送",
            "type": "webhook",
            "enabled": True,
            "endpoint": "/v1/case-finding/ingest",
            "auth_mode": "shared_token",
            "last_status": "ready",
        },
        {
            "id": "scheduled-fetch",
            "name": "定期拉取公开案件源",
            "type": "fetch",
            "enabled": False,
            "url": "",
            "interval_minutes": 60,
            "last_status": "not_configured",
        },
        {
            "id": "manual-import",
            "name": "人工导入案件线索",
            "type": "manual",
            "enabled": True,
            "last_status": "ready",
        },
    ],
    "normalization": {
        "dedupe_keys": ["case_no", "title", "occurred_at", "source"],
        "entity_fields": ["enterprise", "commodity", "hs_code", "origin", "port", "declaration_no"],
    },
    "analysis_targets": [
        {"id": "price", "label": "价格异常", "default_priority": 88},
        {"id": "classification", "label": "商品归类", "default_priority": 82},
        {"id": "certificate", "label": "监管证件", "default_priority": 78},
        {"id": "origin", "label": "原产地与贸易路径", "default_priority": 74},
        {"id": "relationship", "label": "企业关系扩展", "default_priority": 70},
    ],
    "queue": {
        "enabled": True,
        "auto_enqueue": True,
        "concurrency": 1,
        "priority_rule": "severity_then_target",
        "approval_required": True,
    },
    "outputs": {
        "project_prefix": "case-finding",
        "output_dir": "generated/case-finding",
        "report_formats": ["md", "pdf"],
        "reader_platform": "",
        "auto_export_plan": True,
    },
}


HYPOTHESIS_TEMPLATES: List[Dict[str, Any]] = [
    {
        "id": "price-low-declaration",
        "target": "price",
        "title": "同类商品申报价格偏离",
        "keywords": ["价格", "低报", "低价", "估价", "价格异常", "完税价格"],
        "objective": "对涉案商品建立同品类、同来源地、同口岸价格基准，验证是否存在持续低报或异常波动。",
    },
    {
        "id": "classification-drift",
        "target": "classification",
        "title": "商品归类漂移或税号规避",
        "keywords": ["归类", "税号", "编码", "hs", "品名", "规格型号"],
        "objective": "围绕品名、规格、税号、税率和历史申报路径，验证是否存在归类漂移或规避监管条件。",
    },
    {
        "id": "certificate-gap",
        "target": "certificate",
        "title": "监管证件缺失或错配",
        "keywords": ["证件", "许可", "监管条件", "许可证", "检验检疫", "3c"],
        "objective": "比对监管条件、单证类型和申报记录，验证是否存在证件缺失、错配或重复借用。",
    },
    {
        "id": "origin-route-anomaly",
        "target": "origin",
        "title": "原产地与贸易路径异常",
        "keywords": ["原产地", "转口", "绕道", "贸易路径", "区域", "制裁"],
        "objective": "比对原产地、启运地、境外发货人和物流路径，验证是否存在异常绕行或原产地风险。",
    },
    {
        "id": "relationship-expansion",
        "target": "relationship",
        "title": "关联主体与相似案件扩展",
        "keywords": ["企业", "关联", "团伙", "供应商", "收发货人", "代理"],
        "objective": "从涉案企业、供应商、代理、商品和时间窗口扩展相似案件，形成对象网络和批量筛查清单。",
    },
]


MANUAL_CASE_ENTITY_LABELS: Dict[str, str] = {
    "enterprise": "涉案企业",
    "commodity": "涉案商品",
    "hs_code": "HS 编码",
    "origin": "原产地",
    "port": "口岸",
    "declaration_no": "报关单号",
    "supplier": "供应商",
    "importer": "进口商",
}


def _now_iso() -> str:
    return datetime.now().isoformat(timespec="seconds")


def _safe_username(username: str) -> str:
    normalized = re.sub(r"[^A-Za-z0-9_.-]+", "_", str(username or "default").strip())
    return normalized or "default"


def _json_dumps(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True)


def _json_loads(value: Any, fallback: Any) -> Any:
    if not value:
        return fallback
    try:
        return json.loads(value)
    except Exception:
        return fallback


def _deep_merge(defaults: Dict[str, Any], override: Any) -> Dict[str, Any]:
    merged = dict(defaults)
    if not isinstance(override, dict):
        return merged
    for key, value in override.items():
        if isinstance(merged.get(key), dict) and isinstance(value, dict):
            merged[key] = _deep_merge(merged[key], value)
        elif value is not None:
            merged[key] = value
    return merged


def _normalize_text_value(value: Any, fallback: str = "", limit: int = 200) -> str:
    text = str(value or fallback).strip()
    if not text:
        return ""
    condensed = re.sub(r"\s+", " ", text)
    return condensed[:limit]


def _normalize_string_list(value: Any, limit: int = 8) -> List[str]:
    if isinstance(value, list):
        candidates = value
    elif isinstance(value, str):
        candidates = re.split(r"[；;、,\n]+", value)
    elif value is None:
        candidates = []
    else:
        candidates = [value]

    normalized: List[str] = []
    seen = set()
    for item in candidates:
        if isinstance(item, dict):
            text = str(item.get("label") or item.get("name") or item.get("value") or item.get("target") or "").strip()
        else:
            text = str(item or "").strip()
        if not text or text in seen:
            continue
        seen.add(text)
        normalized.append(text)
        if len(normalized) >= limit:
            break
    return normalized


def _stringify_entity_value(value: Any) -> str:
    if isinstance(value, list):
        return "、".join(str(item).strip() for item in value if str(item).strip())
    return str(value or "").strip()


class CaseFindingService:
    def __init__(self, config_base_dir: str, workspace_base_dir: str) -> None:
        self.config_base_dir = Path(config_base_dir)
        self.workspace_base_dir = Path(workspace_base_dir)

    def _user_case_dir(self, username: str) -> Path:
        path = self.config_base_dir / _safe_username(username) / "case_finding"
        path.mkdir(parents=True, exist_ok=True)
        return path

    def _db_path(self, username: str) -> Path:
        return self._user_case_dir(username) / "case_finding.db"

    def _config_path(self, username: str) -> Path:
        return self._user_case_dir(username) / "config.json"

    def _workspace_output_dir(self, username: str, config: Dict[str, Any]) -> Path:
        output_dir = str(config.get("outputs", {}).get("output_dir") or "generated/case-finding").strip()
        relative_dir = Path(output_dir.lstrip("/"))
        path = self.workspace_base_dir / _safe_username(username) / "case_finding" / relative_dir
        path.mkdir(parents=True, exist_ok=True)
        return path

    def _connect(self, username: str) -> sqlite3.Connection:
        conn = sqlite3.connect(str(self._db_path(username)))
        conn.row_factory = sqlite3.Row
        self._ensure_schema(conn)
        return conn

    def _ensure_schema(self, conn: sqlite3.Connection) -> None:
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS case_items (
                id TEXT PRIMARY KEY,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                source_id TEXT NOT NULL,
                title TEXT NOT NULL,
                summary TEXT NOT NULL,
                case_no TEXT,
                source_url TEXT,
                status TEXT NOT NULL,
                severity INTEGER NOT NULL,
                dedupe_key TEXT NOT NULL,
                payload_json TEXT NOT NULL,
                entities_json TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS case_hypotheses (
                id TEXT PRIMARY KEY,
                item_id TEXT NOT NULL,
                template_id TEXT NOT NULL,
                target TEXT NOT NULL,
                title TEXT NOT NULL,
                rationale TEXT NOT NULL,
                objective TEXT NOT NULL,
                status TEXT NOT NULL,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS case_tasks (
                id TEXT PRIMARY KEY,
                item_id TEXT NOT NULL,
                hypothesis_id TEXT NOT NULL,
                target TEXT NOT NULL,
                title TEXT NOT NULL,
                objective TEXT NOT NULL,
                status TEXT NOT NULL,
                priority INTEGER NOT NULL,
                output_path TEXT,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            );
            """
        )
        conn.commit()

    def get_config(self, username: str) -> Dict[str, Any]:
        path = self._config_path(username)
        if not path.exists():
            return json.loads(_json_dumps(CASE_FINDING_DEFAULT_CONFIG))
        try:
            with path.open("r", encoding="utf-8") as handle:
                saved = json.load(handle)
        except Exception:
            saved = {}
        return _deep_merge(CASE_FINDING_DEFAULT_CONFIG, saved)

    def save_config(self, username: str, config: Dict[str, Any]) -> Dict[str, Any]:
        merged = _deep_merge(CASE_FINDING_DEFAULT_CONFIG, config or {})
        path = self._config_path(username)
        tmp_path = path.with_suffix(".json.tmp")
        with tmp_path.open("w", encoding="utf-8") as handle:
            json.dump(merged, handle, ensure_ascii=False, indent=2)
        os.replace(tmp_path, path)
        return merged

    def overview(self, username: str) -> Dict[str, Any]:
        with self._connect(username) as conn:
            item_count = conn.execute("SELECT COUNT(*) FROM case_items").fetchone()[0]
            hypothesis_count = conn.execute("SELECT COUNT(*) FROM case_hypotheses").fetchone()[0]
            queued_count = conn.execute("SELECT COUNT(*) FROM case_tasks WHERE status = 'queued'").fetchone()[0]
            draft_count = conn.execute("SELECT COUNT(*) FROM case_tasks WHERE status = 'draft'").fetchone()[0]
            latest_items = self.list_items(username, limit=6, conn=conn)
            latest_tasks = self.list_tasks(username, limit=8, conn=conn)
        return {
            "items": item_count,
            "hypotheses": hypothesis_count,
            "queued_tasks": queued_count,
            "draft_tasks": draft_count,
            "latest_items": latest_items,
            "latest_tasks": latest_tasks,
        }

    def _dedupe_key(self, payload: Dict[str, Any], source_id: str) -> str:
        parts = [
            payload.get("case_no") or payload.get("caseNumber") or payload.get("id"),
            payload.get("title") or payload.get("case_name") or payload.get("name"),
            payload.get("occurred_at") or payload.get("published_at") or payload.get("date"),
            payload.get("source") or source_id,
        ]
        text = "|".join(str(part or "").strip().lower() for part in parts)
        if not text.replace("|", ""):
            text = _json_dumps(payload)
        return hashlib.sha256(text.encode("utf-8")).hexdigest()

    def _extract_entities(self, payload: Dict[str, Any]) -> Dict[str, Any]:
        entities: Dict[str, Any] = {}
        for key in ["enterprise", "commodity", "hs_code", "origin", "port", "declaration_no", "supplier", "importer"]:
            value = payload.get(key)
            if value:
                entities[key] = value
        text = " ".join(str(payload.get(key) or "") for key in ["title", "summary", "content", "description"])
        hs_codes = sorted(set(re.findall(r"\b\d{8,10}\b", text)))
        if hs_codes and "hs_code" not in entities:
            entities["hs_code"] = hs_codes[:5]
        return entities

    def normalize_manual_analysis(self, raw_content: str, extracted: Dict[str, Any]) -> Dict[str, Any]:
        content = str(raw_content or "").strip()
        if not content:
            raise ValueError("案件原文不能为空")

        parsed = extracted if isinstance(extracted, dict) else {}
        entity_source = parsed.get("entities") if isinstance(parsed.get("entities"), dict) else {}
        entities: Dict[str, Any] = {}

        for key in MANUAL_CASE_ENTITY_LABELS:
            raw_value = entity_source.get(key)
            if raw_value in (None, "", []):
                raw_value = parsed.get(key)
            if isinstance(raw_value, list):
                values = _normalize_string_list(raw_value, limit=5)
                if values:
                    entities[key] = values if key == "hs_code" or len(values) > 1 else values[0]
                continue
            normalized_value = str(raw_value or "").strip()
            if normalized_value:
                entities[key] = normalized_value

        keywords = _normalize_string_list(parsed.get("keywords"), limit=12)
        dimensions = _normalize_string_list(parsed.get("dimensions"), limit=12)
        behavior_features = _normalize_string_list(parsed.get("behavior_features") or parsed.get("behaviors"), limit=12)
        risk_signals = _normalize_string_list(parsed.get("risk_signals"), limit=10)
        analysis_targets = _normalize_string_list(parsed.get("analysis_targets") or parsed.get("targets"), limit=8)
        recommended_actions = _normalize_string_list(parsed.get("recommended_actions"), limit=8)

        title_seed = content.splitlines()[0][:48] if content else ""
        summary_seed = content[:180]
        title = _normalize_text_value(
            parsed.get("title") or parsed.get("case_title") or parsed.get("name"),
            fallback=title_seed or "未命名案件线索",
            limit=80,
        )
        summary = _normalize_text_value(
            parsed.get("summary") or parsed.get("case_summary") or parsed.get("description"),
            fallback=summary_seed or title,
            limit=220,
        )
        analysis_focus = _normalize_text_value(parsed.get("analysis_focus"), limit=220)
        case_no = _normalize_text_value(parsed.get("case_no") or parsed.get("caseNumber"), limit=64)
        source_url = _normalize_text_value(parsed.get("source_url") or parsed.get("url"), limit=300)

        severity_raw = parsed.get("severity") or parsed.get("risk_score") or 68
        try:
            severity = int(float(str(severity_raw).strip()))
        except Exception:
            severity = 68
        severity = max(1, min(severity, 100))

        item: Dict[str, Any] = {
            "title": title,
            "summary": summary,
            "content": content,
            "severity": severity,
            "source": "manual-text",
        }
        if case_no:
            item["case_no"] = case_no
        if source_url:
            item["source_url"] = source_url
        if keywords:
            item["keywords"] = keywords
        if dimensions:
            item["dimensions"] = dimensions
        if behavior_features:
            item["behavior_features"] = behavior_features
        if analysis_targets:
            item["analysis_targets"] = analysis_targets
        if risk_signals:
            item["risk_signals"] = risk_signals

        for key, value in entities.items():
            item[key] = value

        return {
            "title": title,
            "summary": summary,
            "severity": severity,
            "analysis_focus": analysis_focus,
            "keywords": keywords,
            "dimensions": dimensions,
            "behavior_features": behavior_features,
            "risk_signals": risk_signals,
            "analysis_targets": analysis_targets,
            "recommended_actions": recommended_actions,
            "entities": entities,
            "item": item,
        }

    def render_manual_feature_summary(self, analysis: Dict[str, Any]) -> str:
        item = analysis.get("item") if isinstance(analysis.get("item"), dict) else {}
        lines: List[str] = [
            f"案件标题：{analysis.get('title') or item.get('title') or '未命名案件线索'}",
            f"案情摘要：{analysis.get('summary') or item.get('summary') or '-'}",
            f"风险强度：{analysis.get('severity') or item.get('severity') or 0}/100",
        ]

        analysis_focus = str(analysis.get("analysis_focus") or "").strip()
        if analysis_focus:
            lines.extend(["", f"初步研判：{analysis_focus}"])

        entities = analysis.get("entities") if isinstance(analysis.get("entities"), dict) else {}
        if entities:
            lines.extend(["", "关键要素："])
            for key, label in MANUAL_CASE_ENTITY_LABELS.items():
                value = entities.get(key)
                display = _stringify_entity_value(value)
                if display:
                    lines.append(f"- {label}：{display}")

        sections = [
            ("可分析维度", analysis.get("dimensions")),
            ("行为特征", analysis.get("behavior_features")),
            ("风险信号", analysis.get("risk_signals")),
            ("建议优先方向", analysis.get("analysis_targets")),
            ("建议动作", analysis.get("recommended_actions")),
        ]
        for title, values in sections:
            items = _normalize_string_list(values, limit=12)
            if not items:
                continue
            lines.extend(["", f"{title}："])
            for item_text in items:
                lines.append(f"- {item_text}")

        keywords = _normalize_string_list(analysis.get("keywords"), limit=12)
        if keywords:
            lines.extend(["", f"关键词：{'、'.join(keywords)}"])

        return "\n".join(lines).strip()

    def build_manual_analysis_prompt(self, analysis: Dict[str, Any], config: Optional[Dict[str, Any]] = None) -> str:
        item = analysis.get("item") if isinstance(analysis.get("item"), dict) else {}
        entities = analysis.get("entities") if isinstance(analysis.get("entities"), dict) else {}
        configured_targets = []
        if isinstance(config, dict):
            configured_targets = [
                str(target.get("label") or target.get("id") or "").strip()
                for target in config.get("analysis_targets", [])
                if isinstance(target, dict) and str(target.get("label") or target.get("id") or "").strip()
            ]

        lines: List[str] = [
            "请根据以下案件要素，直接生成后续数据分析任务。",
            f"案件：{analysis.get('title') or item.get('title') or '未命名案件线索'}",
            f"摘要：{analysis.get('summary') or item.get('summary') or '-'}",
            f"风险：{analysis.get('severity') or item.get('severity') or 0}/100",
        ]

        analysis_focus = str(analysis.get("analysis_focus") or "").strip()
        if analysis_focus:
            lines.append(f"研判：{analysis_focus}")

        if configured_targets:
            lines.append(f"系统方向：{'、'.join(configured_targets[:5])}")

        if entities:
            entity_lines: List[str] = []
            for key, label in MANUAL_CASE_ENTITY_LABELS.items():
                value = entities.get(key)
                display = _stringify_entity_value(value)
                if display:
                    entity_lines.append(f"{label}={display}")
                if len(entity_lines) >= 4:
                    break
            if entity_lines:
                lines.append(f"要素：{'；'.join(entity_lines)}")

        sections = [
            ("行为特征", analysis.get("behavior_features")),
            ("可分析维度", analysis.get("dimensions")),
            ("风险信号", analysis.get("risk_signals")),
            ("建议优先方向", analysis.get("analysis_targets")),
        ]
        for title, values in sections:
            items = _normalize_string_list(values, limit=4)
            if not items:
                continue
            lines.append(f"{title}：{'；'.join(items)}")

        lines.extend([
            "请重点输出：",
            "1. 核心风险判断与优先级。",
            "2. 建议核查的数据表、字段、关联对象与时间范围。",
            "3. 相似案件扩展路径、筛查条件与规则。",
            "4. 推荐的分析步骤、预期证据链与产出物。",
        ])
        return "\n".join(lines).strip()

    def ingest(self, username: str, payload: Dict[str, Any]) -> Dict[str, Any]:
        config = self.get_config(username)
        source_id = str(payload.get("source_id") or payload.get("source") or "manual-import").strip() or "manual-import"
        item_payload = payload.get("item") if isinstance(payload.get("item"), dict) else payload
        if not isinstance(item_payload, dict):
            raise ValueError("案件线索必须是 JSON 对象")

        title = str(item_payload.get("title") or item_payload.get("case_name") or item_payload.get("name") or "未命名案件线索").strip()
        summary = str(item_payload.get("summary") or item_payload.get("description") or item_payload.get("content") or title).strip()
        case_no = str(item_payload.get("case_no") or item_payload.get("caseNumber") or "").strip()
        source_url = str(item_payload.get("source_url") or item_payload.get("url") or "").strip()
        severity = int(item_payload.get("severity") or item_payload.get("risk_score") or 60)
        severity = max(1, min(severity, 100))
        dedupe_key = self._dedupe_key(item_payload, source_id)
        item_id = f"case_{dedupe_key[:16]}"
        entities = self._extract_entities(item_payload)
        now = _now_iso()

        with self._connect(username) as conn:
            existing = conn.execute("SELECT id FROM case_items WHERE id = ?", (item_id,)).fetchone()
            status = "updated" if existing else "new"
            conn.execute(
                """
                INSERT INTO case_items (
                    id, created_at, updated_at, source_id, title, summary, case_no, source_url,
                    status, severity, dedupe_key, payload_json, entities_json
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(id) DO UPDATE SET
                    updated_at = excluded.updated_at,
                    source_id = excluded.source_id,
                    title = excluded.title,
                    summary = excluded.summary,
                    case_no = excluded.case_no,
                    source_url = excluded.source_url,
                    status = excluded.status,
                    severity = excluded.severity,
                    payload_json = excluded.payload_json,
                    entities_json = excluded.entities_json
                """,
                (
                    item_id,
                    now,
                    now,
                    source_id,
                    title,
                    summary,
                    case_no,
                    source_url,
                    status,
                    severity,
                    dedupe_key,
                    _json_dumps(item_payload),
                    _json_dumps(entities),
                ),
            )
            generated = self._generate_hypotheses_and_tasks(conn, username, config, item_id, title, summary, severity)
            conn.commit()

        return {"item_id": item_id, "status": status, **generated, "overview": self.overview(username)}

    def _generate_hypotheses_and_tasks(
        self,
        conn: sqlite3.Connection,
        username: str,
        config: Dict[str, Any],
        item_id: str,
        title: str,
        summary: str,
        severity: int,
    ) -> Dict[str, Any]:
        text = f"{title}\n{summary}".lower()
        matched_templates = [
            template
            for template in HYPOTHESIS_TEMPLATES
            if any(keyword.lower() in text for keyword in template.get("keywords", []))
        ]
        if not matched_templates:
            matched_templates = [HYPOTHESIS_TEMPLATES[-1], HYPOTHESIS_TEMPLATES[0]]

        auto_enqueue = bool(config.get("queue", {}).get("auto_enqueue", True)) and bool(config.get("queue", {}).get("enabled", True))
        task_status = "queued" if auto_enqueue else "draft"
        target_priorities = {
            item.get("id"): int(item.get("default_priority") or 60)
            for item in config.get("analysis_targets", [])
            if isinstance(item, dict)
        }
        generated_hypotheses = 0
        generated_tasks = 0

        for template in matched_templates[:4]:
            template_id = str(template["id"])
            target = str(template["target"])
            hypothesis_id = f"hyp_{item_id}_{template_id}"
            task_id = f"task_{item_id}_{template_id}"
            now = _now_iso()
            rationale = f"案件线索触发“{template['title']}”规则，需要围绕相似案件、目标数据源和证据链继续验证。"
            hypothesis_cursor = conn.execute(
                """
                INSERT OR IGNORE INTO case_hypotheses (
                    id, item_id, template_id, target, title, rationale, objective, status, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (hypothesis_id, item_id, template_id, target, template["title"], rationale, template["objective"], "open", now, now),
            )
            if hypothesis_cursor.rowcount > 0:
                generated_hypotheses += 1

            priority = max(int(severity), target_priorities.get(target, 60))
            output_path = ""
            if config.get("outputs", {}).get("auto_export_plan", True):
                output_path = self._write_task_plan(username, config, task_id, title, template, priority)
            task_cursor = conn.execute(
                """
                INSERT OR IGNORE INTO case_tasks (
                    id, item_id, hypothesis_id, target, title, objective, status, priority, output_path, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    task_id,
                    item_id,
                    hypothesis_id,
                    target,
                    f"以案找案：{template['title']}",
                    template["objective"],
                    task_status,
                    priority,
                    output_path,
                    now,
                    now,
                ),
            )
            if task_cursor.rowcount > 0:
                generated_tasks += 1

        return {"generated_hypotheses": generated_hypotheses, "generated_tasks": generated_tasks}

    def _write_task_plan(self, username: str, config: Dict[str, Any], task_id: str, case_title: str, template: Dict[str, Any], priority: int) -> str:
        output_dir = self._workspace_output_dir(username, config)
        path = output_dir / f"{task_id}.md"
        lines = [
            f"# 以案找案任务单：{template['title']}",
            "",
            f"- 关联线索：{case_title}",
            f"- 分析目标：{template['objective']}",
            f"- 任务优先级：{priority}",
            f"- 目标方向：{template['target']}",
            f"- 生成时间：{_now_iso()}",
            "",
            "## 自动化链路",
            "",
            "1. 接收或拉取案件线索并完成去重。",
            "2. 抽取企业、商品、税号、口岸、原产地等关键实体。",
            "3. 生成待验证假设和数据分析目标。",
            "4. 入队等待分析执行，后续可接入现有会话分析与报告导出流程。",
        ]
        path.write_text("\n".join(lines), encoding="utf-8")
        try:
            return str(path.relative_to(self.workspace_base_dir / _safe_username(username) / "case_finding"))
        except Exception:
            return str(path)

    def list_items(self, username: str, limit: int = 30, conn: Optional[sqlite3.Connection] = None) -> List[Dict[str, Any]]:
        owns_conn = conn is None
        if conn is None:
            conn = self._connect(username)
        try:
            rows = conn.execute(
                """
                SELECT
                    item.*,
                    (SELECT COUNT(*) FROM case_hypotheses hyp WHERE hyp.item_id = item.id) AS hypothesis_count,
                    (SELECT COUNT(*) FROM case_tasks task WHERE task.item_id = item.id) AS task_count
                FROM case_items item
                ORDER BY updated_at DESC
                LIMIT ?
                """,
                (int(limit),),
            ).fetchall()
            return [self._row_to_item(row) for row in rows]
        finally:
            if owns_conn:
                conn.close()

    def list_tasks(self, username: str, limit: int = 30, conn: Optional[sqlite3.Connection] = None) -> List[Dict[str, Any]]:
        owns_conn = conn is None
        if conn is None:
            conn = self._connect(username)
        try:
            rows = conn.execute(
                """
                SELECT task.*, item.title AS case_title
                FROM case_tasks task
                LEFT JOIN case_items item ON item.id = task.item_id
                ORDER BY
                    CASE task.status WHEN 'queued' THEN 0 WHEN 'draft' THEN 1 WHEN 'running' THEN 2 ELSE 3 END,
                    task.priority DESC,
                    task.updated_at DESC
                LIMIT ?
                """,
                (int(limit),),
            ).fetchall()
            return [dict(row) for row in rows]
        finally:
            if owns_conn:
                conn.close()

    def enqueue_task(self, username: str, task_id: str) -> Dict[str, Any]:
        with self._connect(username) as conn:
            row = conn.execute("SELECT id FROM case_tasks WHERE id = ?", (task_id,)).fetchone()
            if not row:
                raise KeyError(task_id)
            conn.execute(
                "UPDATE case_tasks SET status = 'queued', updated_at = ? WHERE id = ?",
                (_now_iso(), task_id),
            )
            conn.commit()
        return {"task_id": task_id, "status": "queued", "overview": self.overview(username)}

    def _row_to_item(self, row: sqlite3.Row) -> Dict[str, Any]:
        item = dict(row)
        item["payload"] = _json_loads(item.pop("payload_json", ""), {})
        item["entities"] = _json_loads(item.pop("entities_json", ""), {})
        return item