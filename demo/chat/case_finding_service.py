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