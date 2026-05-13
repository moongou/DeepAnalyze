from __future__ import annotations

from collections import Counter
import hashlib
import json
import os
import re
import sqlite3
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional

from sqlalchemy import bindparam, create_engine, text
from sqlalchemy.engine import URL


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
        "report_formats": ["md", "pdf", "xlsx"],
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
        "objective": "从涉案企业单证出发，在相近时间窗口内比对商品、税号、口岸、原产地与申报行为，锁定最接近的企业对象并形成批量筛查清单。",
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


def _safe_float(value: Any) -> float:
    try:
        return float(value)
    except Exception:
        return 0.0


def _normalize_db_type(value: Any) -> str:
    text = str(value or "mysql").strip().lower()
    if text in {"postgres", "postgresql", "psql"}:
        return "postgresql"
    if text in {"mssql", "sqlserver", "sql_server"}:
        return "mssql"
    if text in {"sqlite", "sqlite3"}:
        return "sqlite"
    return "mysql"


def _tokenize_similarity_text(value: Any) -> List[str]:
    tokens = re.findall(r"[0-9a-z\u4e00-\u9fff]+", str(value or "").lower())
    return [token for token in tokens if len(token) >= 2][:24]


def _top_unique(values: List[str], limit: int = 5) -> List[str]:
    seen = set()
    result: List[str] = []
    for value in values:
        text = str(value or "").strip()
        if not text or text in seen:
            continue
        seen.add(text)
        result.append(text)
        if len(result) >= limit:
            break
    return result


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

    def _user_settings_path(self, username: str, filename: str) -> Path:
        return self.config_base_dir / _safe_username(username) / filename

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

    def _load_saved_db_sources(self, username: str) -> List[Dict[str, Any]]:
        path = self._user_settings_path(username, "database_connections.json")
        if not path.exists():
            return []
        try:
            with path.open("r", encoding="utf-8") as handle:
                payload = json.load(handle)
        except Exception:
            return []
        connections = payload.get("connections") if isinstance(payload, dict) else []
        return [item for item in connections if isinstance(item, dict)]

    def _build_source_label(self, source: Dict[str, Any]) -> str:
        config = source.get("config") if isinstance(source.get("config"), dict) else {}
        db_type = _normalize_db_type(source.get("dbType") or source.get("db_type"))
        label = str(source.get("label") or "").strip()
        if label:
            return label
        database = str(config.get("database") or "").strip()
        if db_type == "sqlite":
            return f"sqlite@{database or 'local'}"
        host = str(config.get("host") or "localhost").strip() or "localhost"
        port = str(config.get("port") or "").strip() or "default"
        return f"{db_type}@{host}:{port}/{database or 'database'}"

    def _build_db_engine(self, source: Dict[str, Any]):
        config = source.get("config") if isinstance(source.get("config"), dict) else {}
        db_type = _normalize_db_type(source.get("dbType") or source.get("db_type"))

        if db_type == "sqlite":
            database = str(config.get("database") or "").strip()
            if not database:
                raise ValueError("SQLite 数据源缺少数据库文件路径")
            return create_engine(f"sqlite:///{database}", pool_pre_ping=True)

        driver_name = {
            "mysql": "mysql+pymysql",
            "postgresql": "postgresql+psycopg2",
            "mssql": "mssql+pymssql",
        }.get(db_type, "mysql+pymysql")
        url = URL.create(
            drivername=driver_name,
            username=str(config.get("user") or "").strip() or None,
            password=None if config.get("password") in (None, "") else str(config.get("password")),
            host=str(config.get("host") or "localhost").strip() or "localhost",
            port=int(str(config.get("port") or 0).strip() or 0) or None,
            database=str(config.get("database") or "").strip() or None,
            query={"charset": "utf8mb4"} if db_type == "mysql" else None,
        )
        return create_engine(url, pool_pre_ping=True)

    def _resolve_first_table(self, conn: Any, candidates: List[str]) -> str:
        for candidate in candidates:
            try:
                conn.execute(text(f"SELECT 1 FROM {candidate} LIMIT 1"))
                return candidate
            except Exception:
                continue
        raise ValueError(f"未找到可用的数据表: {', '.join(candidates)}")

    def _build_similarity_reasons(
        self,
        overlap_hs: List[str],
        overlap_origins: List[str],
        overlap_ports: List[str],
        overlap_tokens: List[str],
        time_hits: int,
    ) -> List[str]:
        reasons: List[str] = []
        if overlap_hs:
            reasons.append(f"共享 HS 编码 { '、'.join(overlap_hs[:3]) }")
        if overlap_origins:
            reasons.append(f"共享原产地 { '、'.join(overlap_origins[:2]) }")
        if overlap_ports:
            reasons.append(f"共享口岸 { '、'.join(overlap_ports[:2]) }")
        if overlap_tokens:
            reasons.append(f"商品关键词重合 { '、'.join(overlap_tokens[:4]) }")
        if time_hits:
            reasons.append(f"在同时间窗口内出现 {time_hits} 票相近申报")
        return reasons[:4]

    def analyze_enterprise_similarity(
        self,
        username: str,
        item_payload: Dict[str, Any],
        selected_database_sources: Optional[List[Dict[str, Any]]] = None,
        limit: int = 5,
    ) -> Dict[str, Any]:
        entities = self._extract_entities(item_payload)
        enterprise_name = (
            str(entities.get("enterprise") or item_payload.get("enterprise") or item_payload.get("importer") or "").strip()
        )
        if not enterprise_name:
            return {"status": "skipped", "reason": "案件中缺少可用于比对的企业主体"}

        sources = [item for item in (selected_database_sources or []) if isinstance(item, dict)]
        if not sources:
            sources = self._load_saved_db_sources(username)
        if not sources:
            return {"status": "skipped", "reason": "当前未配置可用的业务数据库连接", "enterprise_name": enterprise_name}

        target_tokens = set(_tokenize_similarity_text(item_payload.get("commodity") or item_payload.get("summary") or item_payload.get("title")))
        attempted_errors: List[str] = []

        for source in sources[:3]:
            engine = None
            try:
                engine = self._build_db_engine(source)
                with engine.connect() as conn:
                    enterprise_table = self._resolve_first_table(conn, ["public.enterprises", "enterprises"])
                    declaration_table = self._resolve_first_table(conn, ["public.customs_declarations", "customs_declarations"])

                    target_stmt = text(
                        f"""
                        SELECT id, enterprise_name, unified_social_credit_code, customs_credit_level
                        FROM {enterprise_table}
                        WHERE LOWER(COALESCE(enterprise_name, '')) = :exact_name
                           OR LOWER(COALESCE(enterprise_name, '')) LIKE :fuzzy_name
                        ORDER BY CASE WHEN LOWER(COALESCE(enterprise_name, '')) = :exact_name THEN 0 ELSE 1 END, id
                        LIMIT 1
                        """
                    )
                    target_row = conn.execute(
                        target_stmt,
                        {
                            "exact_name": enterprise_name.lower(),
                            "fuzzy_name": f"%{enterprise_name.lower()}%",
                        },
                    ).mappings().first()
                    if not target_row:
                        continue

                    target_decl_stmt = text(
                        f"""
                        SELECT
                            declaration_no,
                            declaration_date,
                            COALESCE(hs_code, '') AS hs_code,
                            COALESCE(goods_name, '') AS goods_name,
                            COALESCE(origin_country, '') AS origin_country,
                            COALESCE(port_of_loading, '') AS port_of_loading,
                            COALESCE(port_of_discharge, '') AS port_of_discharge,
                            COALESCE(total_amount, 0) AS total_amount,
                            COALESCE(goods_quantity, 0) AS goods_quantity
                        FROM {declaration_table}
                        WHERE declarant_enterprise_id = :enterprise_id
                           OR consignor_enterprise_id = :enterprise_id
                           OR consignee_enterprise_id = :enterprise_id
                           OR agent_enterprise_id = :enterprise_id
                        ORDER BY declaration_date DESC
                        LIMIT 600
                        """
                    )
                    target_rows = [dict(row) for row in conn.execute(target_decl_stmt, {"enterprise_id": target_row["id"]}).mappings().all()]
                    if not target_rows:
                        return {
                            "status": "ok",
                            "enterprise_name": target_row["enterprise_name"],
                            "source_label": self._build_source_label(source),
                            "matches": [],
                            "target_profile": {"declaration_count": 0},
                            "reason": "已定位企业主体，但未查到关联单证",
                        }

                    target_hs = {str(row.get("hs_code") or "").strip() for row in target_rows if str(row.get("hs_code") or "").strip()}
                    target_origins = {str(row.get("origin_country") or "").strip() for row in target_rows if str(row.get("origin_country") or "").strip()}
                    target_ports = {
                        str(value).strip()
                        for row in target_rows
                        for value in [row.get("port_of_loading"), row.get("port_of_discharge"), item_payload.get("port")]
                        if str(value or "").strip()
                    }
                    for row in target_rows[:50]:
                        target_tokens.update(_tokenize_similarity_text(row.get("goods_name")))

                    candidate_filters: List[str] = []
                    candidate_params: Dict[str, Any] = {"target_id": target_row["id"], "limit": 4000}
                    candidate_stmt = text(
                        f"""
                        SELECT
                            COALESCE(d.declarant_enterprise_id, d.consignee_enterprise_id, d.consignor_enterprise_id, d.agent_enterprise_id) AS enterprise_id,
                            e.enterprise_name,
                            COALESCE(e.customs_credit_level, '') AS customs_credit_level,
                            d.declaration_date,
                            COALESCE(d.hs_code, '') AS hs_code,
                            COALESCE(d.goods_name, '') AS goods_name,
                            COALESCE(d.origin_country, '') AS origin_country,
                            COALESCE(d.port_of_loading, '') AS port_of_loading,
                            COALESCE(d.port_of_discharge, '') AS port_of_discharge,
                            COALESCE(d.total_amount, 0) AS total_amount,
                            COALESCE(d.goods_quantity, 0) AS goods_quantity
                        FROM {declaration_table} d
                        JOIN {enterprise_table} e
                          ON e.id = COALESCE(d.declarant_enterprise_id, d.consignee_enterprise_id, d.consignor_enterprise_id, d.agent_enterprise_id)
                        WHERE COALESCE(d.declarant_enterprise_id, d.consignee_enterprise_id, d.consignor_enterprise_id, d.agent_enterprise_id) IS NOT NULL
                          AND e.id <> :target_id
                          AND (
                            1 = 0
                            {" OR d.hs_code IN :hs_codes" if target_hs else ""}
                            {" OR d.origin_country IN :origins" if target_origins else ""}
                            {" OR d.port_of_loading IN :ports OR d.port_of_discharge IN :ports" if target_ports else ""}
                            {''.join(f" OR LOWER(COALESCE(d.goods_name, '')) LIKE :kw_{index}" for index, _ in enumerate(_top_unique(list(target_tokens), limit=4)))}
                          )
                        ORDER BY d.declaration_date DESC
                        LIMIT :limit
                        """
                    )
                    bind_params = []
                    if target_hs:
                        candidate_params["hs_codes"] = sorted(target_hs)
                        bind_params.append(bindparam("hs_codes", expanding=True))
                    if target_origins:
                        candidate_params["origins"] = sorted(target_origins)
                        bind_params.append(bindparam("origins", expanding=True))
                    if target_ports:
                        candidate_params["ports"] = sorted(target_ports)
                        bind_params.append(bindparam("ports", expanding=True))
                    for index, token in enumerate(_top_unique(list(target_tokens), limit=4)):
                        candidate_params[f"kw_{index}"] = f"%{token}%"
                    if bind_params:
                        candidate_stmt = candidate_stmt.bindparams(*bind_params)

                    candidate_rows = [dict(row) for row in conn.execute(candidate_stmt, candidate_params).mappings().all()]

                grouped: Dict[str, List[Dict[str, Any]]] = {}
                for row in candidate_rows:
                    candidate_id = str(row.get("enterprise_id") or "").strip()
                    if not candidate_id:
                        continue
                    grouped.setdefault(candidate_id, []).append(row)

                matches: List[Dict[str, Any]] = []
                for candidate_id, rows in grouped.items():
                    candidate_hs = {str(row.get("hs_code") or "").strip() for row in rows if str(row.get("hs_code") or "").strip()}
                    candidate_origins = {str(row.get("origin_country") or "").strip() for row in rows if str(row.get("origin_country") or "").strip()}
                    candidate_ports = {
                        str(value).strip()
                        for row in rows
                        for value in [row.get("port_of_loading"), row.get("port_of_discharge")]
                        if str(value or "").strip()
                    }
                    candidate_tokens = set()
                    for row in rows[:40]:
                        candidate_tokens.update(_tokenize_similarity_text(row.get("goods_name")))

                    overlap_hs = sorted(target_hs & candidate_hs)
                    overlap_origins = sorted(target_origins & candidate_origins)
                    overlap_ports = sorted(target_ports & candidate_ports)
                    overlap_tokens = sorted(target_tokens & candidate_tokens)

                    target_row_count = max(len(target_rows), 1)
                    hs_score = len(overlap_hs) / max(len(target_hs), 1)
                    origin_score = len(overlap_origins) / max(len(target_origins), 1)
                    port_score = len(overlap_ports) / max(len(target_ports), 1)
                    goods_score = len(overlap_tokens) / max(len(target_tokens), 1)
                    volume_score = min(len(rows), target_row_count) / target_row_count

                    target_unit_prices = [
                        _safe_float(row.get("total_amount")) / _safe_float(row.get("goods_quantity"))
                        for row in target_rows
                        if _safe_float(row.get("total_amount")) > 0 and _safe_float(row.get("goods_quantity")) > 0
                    ]
                    candidate_unit_prices = [
                        _safe_float(row.get("total_amount")) / _safe_float(row.get("goods_quantity"))
                        for row in rows
                        if _safe_float(row.get("total_amount")) > 0 and _safe_float(row.get("goods_quantity")) > 0
                    ]
                    price_score = 0.0
                    if target_unit_prices and candidate_unit_prices:
                        target_avg = sum(target_unit_prices) / len(target_unit_prices)
                        candidate_avg = sum(candidate_unit_prices) / len(candidate_unit_prices)
                        if target_avg > 0 and candidate_avg > 0:
                            price_score = max(0.0, 1 - abs(target_avg - candidate_avg) / max(target_avg, candidate_avg))

                    score = round(
                        100 * (
                            0.28 * hs_score
                            + 0.18 * origin_score
                            + 0.16 * port_score
                            + 0.18 * goods_score
                            + 0.10 * volume_score
                            + 0.10 * price_score
                        ),
                        1,
                    )
                    reasons = self._build_similarity_reasons(
                        overlap_hs,
                        overlap_origins,
                        overlap_ports,
                        overlap_tokens,
                        min(len(rows), len(target_rows)),
                    )
                    if score <= 0 or not reasons:
                        continue
                    matches.append(
                        {
                            "enterprise_id": candidate_id,
                            "enterprise_name": str(rows[0].get("enterprise_name") or "").strip() or f"企业 {candidate_id}",
                            "score": score,
                            "reasons": reasons,
                            "shared_hs_codes": overlap_hs[:5],
                            "shared_origins": overlap_origins[:3],
                            "shared_ports": overlap_ports[:3],
                            "declaration_count": len(rows),
                            "credit_level": str(rows[0].get("customs_credit_level") or "").strip(),
                        }
                    )

                matches.sort(key=lambda item: (-float(item.get("score") or 0), -int(item.get("declaration_count") or 0), str(item.get("enterprise_name") or "")))
                date_values = _top_unique([
                    str(row.get("declaration_date") or "").strip()
                    for row in target_rows
                    if str(row.get("declaration_date") or "").strip()
                ], limit=600)
                summary = {
                    "status": "ok",
                    "enterprise_name": str(target_row.get("enterprise_name") or enterprise_name).strip() or enterprise_name,
                    "source_label": self._build_source_label(source),
                    "target_profile": {
                        "declaration_count": len(target_rows),
                        "hs_codes": sorted(target_hs)[:8],
                        "origins": sorted(target_origins)[:5],
                        "ports": sorted(target_ports)[:5],
                        "date_window": {
                            "start": min(date_values) if date_values else "",
                            "end": max(date_values) if date_values else "",
                        },
                    },
                    "matches": matches[:limit],
                }
                if summary["matches"]:
                    return summary
                return {**summary, "reason": "已提取目标企业单证，但未找到足够接近的企业对象"}
            except Exception as exc:
                attempted_errors.append(f"{self._build_source_label(source)}: {str(exc).strip()[:160]}")
            finally:
                if engine is not None:
                    engine.dispose()

        return {
            "status": "unavailable",
            "enterprise_name": enterprise_name,
            "reason": attempted_errors[0] if attempted_errors else "未能完成企业相似性分析",
            "matches": [],
        }

    def _store_case_document(
        self,
        username: str,
        item_id: str,
        source_id: str,
        item_payload: Dict[str, Any],
        analysis_payload: Dict[str, Any],
        similarity: Dict[str, Any],
    ) -> Dict[str, Any]:
        mongo_uri = (
            str(os.getenv("DEEPANALYZE_MONGO_URI") or os.getenv("MONGO_URI") or "mongodb://mongodb:27017").strip()
            or "mongodb://mongodb:27017"
        )
        db_name = str(os.getenv("DEEPANALYZE_MONGO_DB") or "deepanalyze").strip() or "deepanalyze"
        collection_name = str(os.getenv("DEEPANALYZE_MONGO_CASE_COLLECTION") or "case_finding_manual_cases").strip() or "case_finding_manual_cases"
        client = None
        try:
            from pymongo import MongoClient

            client = MongoClient(mongo_uri, serverSelectionTimeoutMS=3000)
            client.admin.command("ping")
            collection = client[db_name][collection_name]
            document = {
                "username": username,
                "item_id": item_id,
                "source_id": source_id,
                "captured_at": _now_iso(),
                "item": item_payload,
                "analysis": analysis_payload,
                "similarity": similarity,
            }
            collection.replace_one({"username": username, "item_id": item_id}, document, upsert=True)
            return {
                "status": "stored",
                "database": db_name,
                "collection": collection_name,
            }
        except Exception as exc:
            return {
                "status": "unavailable",
                "reason": str(exc).strip()[:180] or "文档库不可用",
                "database": db_name,
                "collection": collection_name,
            }
        finally:
            if client is not None:
                client.close()

    def _build_similarity_summary_line(self, similarity: Optional[Dict[str, Any]]) -> str:
        if not isinstance(similarity, dict):
            return ""
        matches = similarity.get("matches") if isinstance(similarity.get("matches"), list) else []
        if not matches:
            return ""
        labels = [
            f"{str(item.get('enterprise_name') or '').strip()}({int(round(float(item.get('score') or 0)))})"
            for item in matches[:3]
            if str(item.get("enterprise_name") or "").strip()
        ]
        return "、".join(labels)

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

    def build_manual_analysis_prompt(
        self,
        analysis: Dict[str, Any],
        config: Optional[Dict[str, Any]] = None,
        similarity: Optional[Dict[str, Any]] = None,
    ) -> str:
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

        similarity_summary = self._build_similarity_summary_line(similarity)
        if isinstance(similarity, dict):
            source_label = str(similarity.get("source_label") or "").strip()
            target_profile = similarity.get("target_profile") if isinstance(similarity.get("target_profile"), dict) else {}
            if source_label:
                lines.append(f"数据源：{source_label}")
            if int(target_profile.get("declaration_count") or 0) > 0:
                date_window = target_profile.get("date_window") if isinstance(target_profile.get("date_window"), dict) else {}
                window_text = ""
                if str(date_window.get("start") or "").strip() and str(date_window.get("end") or "").strip():
                    window_text = f"，时间窗口 {date_window.get('start')} 至 {date_window.get('end')}"
                lines.append(f"主体单证：已提取 {target_profile.get('declaration_count')} 票关联单证{window_text}")
            if similarity_summary:
                lines.append(f"优先比对企业：{similarity_summary}")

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
            "请按以案找案实战流程输出：",
            "1. 先锁定涉案企业、别名及需要联查的关联主体。",
            "2. 明确从 enterprises 与 customs_declarations 等单证表抽取哪些字段、时间范围与过滤条件。",
            "3. 说明应如何计算价格、税号、原产地、口岸、贸易方式、申报频次等特征。",
            "4. 列出最值得优先核查的相似企业对象、相似原因和预期证据链。",
        ])
        return "\n".join(lines).strip()

    def ingest(self, username: str, payload: Dict[str, Any]) -> Dict[str, Any]:
        config = self.get_config(username)
        source_id = str(payload.get("source_id") or payload.get("source") or "manual-import").strip() or "manual-import"
        item_payload = payload.get("item") if isinstance(payload.get("item"), dict) else payload
        analysis_payload = payload.get("analysis") if isinstance(payload.get("analysis"), dict) else {}
        selected_database_sources = payload.get("selected_database_sources") if isinstance(payload.get("selected_database_sources"), list) else []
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
        analysis_context = {
            **analysis_payload,
            "title": analysis_payload.get("title") or title,
            "summary": analysis_payload.get("summary") or summary,
            "severity": analysis_payload.get("severity") or severity,
            "entities": analysis_payload.get("entities") if isinstance(analysis_payload.get("entities"), dict) else entities,
            "item": analysis_payload.get("item") if isinstance(analysis_payload.get("item"), dict) else item_payload,
        }
        similarity = self.analyze_enterprise_similarity(username, item_payload, selected_database_sources=selected_database_sources)
        document_store = self._store_case_document(username, item_id, source_id, item_payload, analysis_context, similarity)
        analysis_prompt = self.build_manual_analysis_prompt(analysis_context, config, similarity=similarity)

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
            generated = self._generate_hypotheses_and_tasks(
                conn,
                username,
                config,
                item_id,
                title,
                summary,
                severity,
                item_payload=item_payload,
                similarity=similarity,
            )
            conn.commit()

        return {
            "item_id": item_id,
            "status": status,
            "analysis_prompt": analysis_prompt,
            "similarity": similarity,
            "document_store": document_store,
            **generated,
            "overview": self.overview(username),
        }

    def _generate_hypotheses_and_tasks(
        self,
        conn: sqlite3.Connection,
        username: str,
        config: Dict[str, Any],
        item_id: str,
        title: str,
        summary: str,
        severity: int,
        item_payload: Optional[Dict[str, Any]] = None,
        similarity: Optional[Dict[str, Any]] = None,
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
        entities = self._extract_entities(item_payload or {})
        enterprise_name = str(entities.get("enterprise") or (item_payload or {}).get("enterprise") or (item_payload or {}).get("importer") or "").strip()
        similarity_summary = self._build_similarity_summary_line(similarity)
        similarity_source = str((similarity or {}).get("source_label") or "").strip() if isinstance(similarity, dict) else ""

        for template in matched_templates[:4]:
            template_id = str(template["id"])
            target = str(template["target"])
            hypothesis_id = f"hyp_{item_id}_{template_id}"
            task_id = f"task_{item_id}_{template_id}"
            now = _now_iso()
            objective = str(template["objective"])
            if enterprise_name:
                objective = f"围绕企业“{enterprise_name}”调取单证并开展 {template['title']} 核查。{objective}"
            if similarity_summary:
                objective = f"{objective} 优先比对 {similarity_summary}。"
            rationale = f"案件线索触发“{template['title']}”规则，需要围绕企业单证、相似主体和证据链继续验证。"
            if similarity_source:
                rationale += f" 当前优先使用数据源 {similarity_source}。"
            hypothesis_cursor = conn.execute(
                """
                INSERT OR IGNORE INTO case_hypotheses (
                    id, item_id, template_id, target, title, rationale, objective, status, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (hypothesis_id, item_id, template_id, target, template["title"], rationale, objective, "open", now, now),
            )
            if hypothesis_cursor.rowcount > 0:
                generated_hypotheses += 1

            priority = max(int(severity), target_priorities.get(target, 60))
            output_path = ""
            if config.get("outputs", {}).get("auto_export_plan", True):
                output_path = self._write_task_plan(username, config, task_id, title, template, priority, enterprise_name, similarity, objective)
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
                    objective,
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

    def _write_task_plan(
        self,
        username: str,
        config: Dict[str, Any],
        task_id: str,
        case_title: str,
        template: Dict[str, Any],
        priority: int,
        enterprise_name: str,
        similarity: Optional[Dict[str, Any]],
        objective: str,
    ) -> str:
        output_dir = self._workspace_output_dir(username, config)
        path = output_dir / f"{task_id}.md"
        similarity_matches = similarity.get("matches") if isinstance(similarity, dict) and isinstance(similarity.get("matches"), list) else []
        similarity_source = str(similarity.get("source_label") or "").strip() if isinstance(similarity, dict) else ""
        lines = [
            f"# 以案找案任务单：{template['title']}",
            "",
            f"- 关联线索：{case_title}",
            f"- 分析目标：{objective}",
            f"- 任务优先级：{priority}",
            f"- 目标方向：{template['target']}",
            f"- 生成时间：{_now_iso()}",
            "",
            "## 自动化链路",
            "",
            "1. 在 enterprises 中锁定涉案主体、别名和关联企业。",
            "2. 从 customs_declarations 提取商品、税号、原产地、口岸、贸易方式、价格与数量等单证字段。",
            "3. 计算价格区间、税号重合、口岸路径、原产地组合、申报频次与时间窗口等特征。",
            "4. 在相近时间范围内筛出相似企业，输出 Top N 候选及其相似原因。",
        ]
        if enterprise_name:
            lines.extend(["", f"## 主体", "", f"- 涉案企业：{enterprise_name}"])
        if similarity_source:
            lines.append(f"- 数据源：{similarity_source}")
        if similarity_matches:
            lines.extend(["", "## 优先比对企业", ""])
            for item in similarity_matches[:5]:
                reasons = item.get("reasons") if isinstance(item.get("reasons"), list) else []
                reason_text = "；".join(str(reason).strip() for reason in reasons if str(reason).strip())
                lines.append(
                    f"- {str(item.get('enterprise_name') or '未知企业').strip()} | 相似度 {item.get('score')} | {reason_text or '存在多维特征重合'}"
                )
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