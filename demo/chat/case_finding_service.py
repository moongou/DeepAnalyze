from __future__ import annotations

from collections import Counter
import hashlib
import json
import os
import re
import shutil
import sqlite3
import threading
import time as time_module
import zipfile
from datetime import timedelta
from urllib.parse import urlsplit
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional, Set, Tuple

import requests
from sqlalchemy import bindparam, create_engine, inspect, text
from sqlalchemy.engine import URL


DEFAULT_ANALYSIS_METHOD_SKELETON_LINES: List[str] = [
    "任务转译：先把案件事实转成可执行的数据分析目标、对象范围、字段抓手、筛查条件、时间窗口和验证顺序，不复述原文，不直接写泛化报告。",
    "主轴识别：若案情明确指向低报价格、逃避监管证件、知识产权/品牌规避等手法，优先把该手法设为分析主轴，并追查是否存在同类企业、同类商品或同类链路。",
    "主体画像：归并企业名称、统一社会信用代码、别名、地址、法人/股东、联系人、收发货人、报关行、境外对手与关联主体，构造主体网络并追查实际控制链条。",
    "行为指纹：把违法手法抽象为可复用字段组合，至少写清商品/HS 前缀、价格区间或偏离带、证件线索、品牌关键词、贸易方式、口岸路径、时间节奏和关系网络条件。",
    "宽召回策略：相似企业召回采用先宽后严，不要求商品、价格、HS、口岸完全一致；优先按商品大类、价格带、HS 前 2/4/6 位、贸易方式、证件类型、品牌词、行为节奏和关系网络召回。",
    "证据回归：语义相似只用于候选召回，不能直接作为结论；候选企业必须回到 SQL、结构化过滤条件、字段统计或对比阈值中逐一验证。",
    "小样本验证：关键假设先用小样本、短时间窗、窄条件或少量主体试查，确认字段含义、数量级和异常方向后再扩展到更大范围。",
    "价格数量核验：核对单价、总价、数量、币制、完税价格、申报频次和同类商品价格区间，识别低报、高报、贴边值、整数化、异常波动和数量价格不自洽。",
    "商品路径核验：围绕商品大类、品名、规格型号、HS 前缀、监管条件、检验检疫要求、原产地/目的国、启运港、到达口岸和贸易路线核查归类漂移、转口绕行、换单或路线伪装。",
    "链路关系核验：沿供应商、进口商、代理、报关行、境外对手、信用等级和上下游共同出现关系扩展，识别协同申报、关联交易、异常代理集中和风险外溢主体。",
    "数据细节与逻辑断点：主动寻找缺失字段、重复申报、异常稀疏/集中、时间错位、编码与文本不一致，并核对单价-总价-数量、品名-税号-监管条件、原产地-路线-贸易救济、贸易方式-许可证是否自洽。",
    "结论分层输出：区分可直接验证结论与待核查假设；首轮输出任务定义、执行计划、3-5 条 H 假设、相似企业 Top N 及命中字段/阈值/过滤条件，证据不足必须显式标注。",
]


CASE_FINDING_DEFAULT_CONFIG: Dict[str, Any] = {
    "enabled": True,
    "automation_mode": "review_first",
    "prompt_theme_weights": {},
    "active_prompt_skeleton_id": "default-common-skeleton",
    "prompt_skeletons": [
        {
            "id": "default-common-skeleton",
            "name": "默认分析思路方法核心骨架",
            "content": "\n".join(DEFAULT_ANALYSIS_METHOD_SKELETON_LINES),
        }
    ],
    "source_connectors": [
        {
            "id": "webhook-default",
            "name": "外部查发信息推送",
            "type": "webhook",
            "enabled": True,
            "endpoint": "/v1/case-finding/ingest",
            "auth_mode": "shared_token",
            "shared_token": "",
            "interval_minutes": 15,
            "push_mode": "single",
            "last_status": "ready",
        },
        {
            "id": "customs-admin-cases-fetch",
            "name": "Customs-Admin-Cases 案件池",
            "type": "fetch",
            "enabled": False,
            "url": "http://127.0.0.1:8012/api/integration/deepanalyze/cases?page=1&page_size=20&include_raw_text=1",
            "interval_minutes": 30,
            "request_method": "GET",
            "pull_mode": "batch",
            "batch_size": 10,
            "item_path": "items",
            "auth_mode": "none",
            "auth_token": "",
            "auth_header_name": "Authorization",
            "remote_profile": "customs-admin-cases-v1",
            "auto_apply_schema": True,
            "request_params": {
                "page": 1,
                "page_size": 20,
                "include_raw_text": 1,
            },
            "query_fields": ["title", "case_id", "case_type", "customs_level1", "quick_tags", "party_name"],
            "display_fields": ["case_type", "case_nature", "customs_level1", "quick_tags", "publish_date", "attachment_urls"],
            "last_run_at": "",
            "last_message": "",
            "last_count": 0,
            "last_status": "ready",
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
        "auto_enqueue": False,
        "concurrency": 1,
        "analysis_timeout_seconds": 420,
        "priority_rule": "severity_then_target",
        "approval_required": True,
    },
    "outputs": {
        "project_prefix": "case-finding",
        "output_dir": "generated/case-finding",
        "delivery_dir": "deliveries/case-finding",
        "report_formats": ["md", "pdf"],
        "reader_platform": "",
        "auto_export_plan": True,
        "save_mode": "report_only",
        "package_mode": "separate",
        "cleanup_mode": "runtime_only",
        "clear_analysis_on_completion": False,
    },
}


SUPPORTED_CASE_REPORT_FORMATS = {"md", "pdf", "docx", "pptx", "xlsx"}
CASE_TASK_STATUS_ORDER = {
    "running": 0,
    "queued": 1,
    "draft": 2,
    "completed": 3,
    "failed": 4,
}
CASE_FINDING_CHAT_COMPLETIONS_URL = os.environ.get(
    "CASE_FINDING_CHAT_COMPLETIONS_URL",
    "http://127.0.0.1:8200/chat/completions",
)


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


PROMPT_THEME_DEFINITIONS: List[Dict[str, Any]] = [
    {
        "id": "price_tax_basis",
        "label": "价格/税基",
        "description": "盯单价、总价、数量和完税价格口径，识别低报、高报与贴边申报。",
        "instruction": "价格/税基专题：检查申报单价、总价、数量、币制、运保杂费与完税价格口径是否自洽，重点挖掘异常低价、贴边申报、分段跳价和长期稳定偏离同类基准的行为模式。",
        "keywords": ["低报", "瞒报价格", "价格", "单价", "完税价格", "税基", "低价", "高报", "货值", "报价"],
    },
    {
        "id": "origin_route",
        "label": "原产地/路线",
        "description": "盯原产地声明、运输路线和境外对手，识别转口或路线伪装。",
        "instruction": "原产地/贸易救济专题：核验原产地声明、路线、境外对手、运输链路与商品结构是否匹配，关注通过转口、换单或口径切换规避贸易救济和准入限制的可能性。",
        "keywords": ["原产地", "原产国", "产地", "转口", "反倾销", "贸易救济", "规避", "路线", "境外", "中转"],
    },
    {
        "id": "license_admission",
        "label": "许可证/准入",
        "description": "盯许可证、批文、配额和监管条件，识别无证、借证和条件错配。",
        "instruction": "许可证/准入专题：把许可证、批文、配额、监管条件与申报商品、贸易方式、时间窗口逐一对照，识别无证、借证、过期证或条件不匹配的逻辑断点。",
        "keywords": ["许可证", "批文", "配额", "禁限", "准入", "证书", "资质", "审批", "监管条件", "许可"],
    },
    {
        "id": "classification_hs",
        "label": "归类/税号",
        "description": "盯品名、规格型号、税号和监管条件的匹配关系，识别错列归类。",
        "instruction": "归类/品名专题：比对品名、规格型号、税号、计量单位、单价区间和监管条件之间的匹配关系，识别通过模糊品名、错列税号或拆分规格规避监管的模式。",
        "keywords": ["税号", "归类", "商品编码", "hs", "品名", "规格型号", "编码", "型号", "归类错误"],
    },
    {
        "id": "trade_mode_path",
        "label": "贸易方式/链路",
        "description": "盯贸易方式、保税路径和业务链路，识别方式切换与链路遮蔽。",
        "instruction": "贸易方式专题：检查贸易方式、征免性质、保税流转、手册核销和实际货物流/资金流是否一致，关注通过贸易方式切换掩盖真实交易目的的行为。",
        "keywords": ["加工贸易", "一般贸易", "保税", "转关", "贸易方式", "手册", "征免", "物流", "链路", "货物流"],
    },
    {
        "id": "ip_rights",
        "label": "知识产权/品牌规避",
        "description": "盯品牌、商标、授权链和申报描述，识别侵权、仿牌与品牌弱化申报。",
        "instruction": "知识产权/品牌规避专题：围绕品牌/商标标识、授权链、申报品名与图片/文本描述之间的一致性，识别假冒侵权、仿牌擦边、拆分品牌字段、弱化品牌描述或借一般品名掩盖真实品牌属性的模式。",
        "keywords": ["知识产权", "侵权", "商标", "品牌", "假冒", "仿牌", "专利", "版权", "著作权", "logo", "授权"],
    },
]


DEFAULT_PROMPT_THEME_WEIGHTS: Dict[str, int] = {
    str(item["id"]): 100 for item in PROMPT_THEME_DEFINITIONS
}


CASE_FINDING_TABLE_CANDIDATES: Dict[str, List[str]] = {
    "enterprises": ["public.enterprises", "enterprises"],
    "customs_declarations": ["public.customs_declarations", "customs_declarations"],
}


CASE_FIELD_MEANINGS: Dict[str, str] = {
    "enterprise_name": "企业主体名称，可用于锁定涉案企业和关联方",
    "unified_social_credit_code": "统一社会信用代码，可用于主体唯一识别",
    "customs_credit_level": "海关信用等级，可用于主体风险分层",
    "declaration_no": "报关单号，可用于串联单证与案件",
    "declaration_date": "申报日期，可用于时间窗口筛查",
    "hs_code": "申报 HS 编码，可用于归类、价格和同类商品对比",
    "goods_name": "申报商品名称，可用于品名匹配与聚类",
    "origin_country": "原产国/原产地，可用于路径与来源风险识别",
    "port_of_loading": "启运港/装货港，可用于贸易路径分析",
    "port_of_discharge": "卸货港/到达口岸，可用于路径与口岸风险分析",
    "trade_mode": "贸易方式，可用于识别申报模式差异",
    "total_amount": "申报总价，可用于价格区间和金额异常筛查",
    "goods_quantity": "申报数量，可用于单价计算和数量异常识别",
    "unit_price": "申报单价，可直接用于价格异常比对",
    "supplier": "境外供应商，可用于上下游关系扩展",
    "supplier_name": "境外供应商名称，可用于关系网络扩展",
    "importer": "进口商，可用于案件主体与收货人识别",
    "importer_name": "进口商名称，可用于主体识别与关系扩展",
    "consignee": "收货人，可用于主体识别与同案扩展",
    "consignor": "发货人，可用于上下游链路分析",
    "agent": "报关代理/委托代理，可用于代理链路分析",
    "certificate_no": "监管证件编号，可用于证件核验",
    "license_no": "许可证编号，可用于证件核验",
    "permit_no": "许可编号，可用于监管证件核验",
}


CASE_TARGET_RULES: Dict[str, Dict[str, Any]] = {
    "price": {
        "label": "价格异常",
        "required_groups": [["total_amount", "goods_quantity"], ["unit_price"], ["declared_unit_price"]],
        "optional_fields": ["hs_code", "goods_name", "declaration_date", "origin_country", "trade_mode"],
        "dimension_template": "按 {fields} 建立同类商品价格基线并核查单价异常。",
    },
    "classification": {
        "label": "商品归类",
        "required_groups": [["hs_code"], ["goods_name"]],
        "optional_fields": ["specification", "model", "trade_mode", "tax_rate"],
        "dimension_template": "围绕 {fields} 复核申报品名、规格与税号归类是否一致。",
    },
    "certificate": {
        "label": "监管证件",
        "required_groups": [["certificate_no"], ["license_no"], ["permit_no"], ["regulation_code"]],
        "optional_fields": ["hs_code", "goods_name", "origin_country"],
        "dimension_template": "联查 {fields} 核验证件要求、适用范围与申报记录是否匹配。",
    },
    "origin": {
        "label": "原产地与贸易路径",
        "required_groups": [["origin_country"], ["port_of_loading"], ["port_of_discharge"]],
        "optional_fields": ["trade_mode", "supplier_name", "consignor", "declaration_date"],
        "dimension_template": "利用 {fields} 还原贸易路径并筛查异常绕行或原产地风险。",
    },
    "relationship": {
        "label": "企业关系扩展",
        "required_groups": [["enterprise_name"], ["supplier_name"], ["importer_name"], ["agent"]],
        "optional_fields": ["unified_social_credit_code", "customs_credit_level", "goods_name", "hs_code"],
        "dimension_template": "基于 {fields} 扩展涉案企业、上下游和代理链路，筛选相似主体。",
    },
}


GENERIC_ANALYSIS_FOCUS_MARKERS = [
    "需要进一步分析",
    "建议进一步分析",
    "待进一步核查",
    "建议核查",
    "综合研判",
    "初步研判",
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


def _clone_json(value: Any) -> Any:
    return json.loads(_json_dumps(value))


def _normalize_report_formats(value: Any) -> List[str]:
    normalized: List[str] = []
    for item in _normalize_string_list(value, limit=8):
        format_name = str(item or "").strip().lower()
        if format_name not in SUPPORTED_CASE_REPORT_FORMATS:
            continue
        if format_name in normalized:
            continue
        normalized.append(format_name)
    return normalized or ["md", "pdf"]


def _sanitize_task_subject(value: Any, fallback: str = "分析任务") -> str:
    text = re.sub(r"[\\/:*?\"<>|]+", "_", str(value or "")).strip()
    text = re.sub(r"\s+", "", text)
    text = text[:96]
    return text or fallback


def _timestamped_task_basename(subject: Any) -> str:
    return f"{datetime.now().strftime('%Y%m%d%H%M')}{_sanitize_task_subject(subject)}"


def _normalize_prompt_skeletons(value: Any) -> List[Dict[str, Any]]:
    candidates = value if isinstance(value, list) else []
    normalized: List[Dict[str, Any]] = []
    seen_ids: Set[str] = set()
    for raw_item in candidates:
        if not isinstance(raw_item, dict):
            continue
        skeleton_id = str(raw_item.get("id") or "").strip() or f"skeleton-{len(normalized) + 1}"
        if skeleton_id in seen_ids:
            continue
        name = str(raw_item.get("name") or "").strip() or "未命名方法骨架"
        content = str(raw_item.get("content") or "").strip()
        if (
            skeleton_id == "default-common-skeleton"
            and (name == "默认共通分析骨架" or "违法主体特征挖掘：沿地址" in content)
        ):
            name = "默认分析思路方法核心骨架"
            content = "\n".join(DEFAULT_ANALYSIS_METHOD_SKELETON_LINES)
        if not content:
            continue
        seen_ids.add(skeleton_id)
        normalized.append({
            "id": skeleton_id,
            "name": name,
            "content": content,
            "updated_at": str(raw_item.get("updated_at") or "").strip(),
        })

    default_skeletons = CASE_FINDING_DEFAULT_CONFIG.get("prompt_skeletons", [])
    default_skeleton = default_skeletons[0] if default_skeletons and isinstance(default_skeletons[0], dict) else {}
    default_id = str(default_skeleton.get("id") or "default-common-skeleton").strip()
    if default_id and default_id not in seen_ids and default_skeleton:
        normalized.insert(0, _clone_json(default_skeleton))
    return normalized


def _resolve_active_prompt_skeleton_lines(config: Optional[Dict[str, Any]]) -> List[str]:
    runtime_config = config if isinstance(config, dict) else {}
    skeletons = _normalize_prompt_skeletons(runtime_config.get("prompt_skeletons"))
    active_id = str(runtime_config.get("active_prompt_skeleton_id") or "").strip()
    active_skeleton = next((item for item in skeletons if str(item.get("id") or "").strip() == active_id), None)
    if not active_skeleton:
        active_skeleton = skeletons[0] if skeletons else {}
    lines = [line.strip() for line in str(active_skeleton.get("content") or "").splitlines() if line.strip()]
    return lines or DEFAULT_ANALYSIS_METHOD_SKELETON_LINES


def _is_legacy_scheduled_fetch_placeholder(connector: Dict[str, Any]) -> bool:
    return (
        str(connector.get("id") or "").strip() == "scheduled-fetch"
        and not str(connector.get("url") or "").strip()
    )


def _normalize_case_finding_config(config: Any) -> Dict[str, Any]:
    merged = _deep_merge(CASE_FINDING_DEFAULT_CONFIG, config or {})
    automation_mode = str(merged.get("automation_mode") or "review_first").strip() or "review_first"
    if automation_mode not in {"review_first", "auto_queue", "full_auto"}:
        automation_mode = "review_first"
    merged["automation_mode"] = automation_mode
    default_connectors = {
        str(item.get("id") or "").strip(): _clone_json(item)
        for item in CASE_FINDING_DEFAULT_CONFIG.get("source_connectors", [])
        if isinstance(item, dict) and str(item.get("id") or "").strip()
    }
    connectors = merged.get("source_connectors") if isinstance(merged.get("source_connectors"), list) else []
    normalized_connectors: List[Dict[str, Any]] = []
    seen_ids = set()
    for raw_connector in connectors:
        if not isinstance(raw_connector, dict):
            continue
        connector_id = str(raw_connector.get("id") or "").strip()
        default_connector = default_connectors.get(connector_id, {})
        normalized_connector = _deep_merge(default_connector, raw_connector)
        if _is_legacy_scheduled_fetch_placeholder(normalized_connector):
            continue
        normalized_connectors.append(normalized_connector)
        if connector_id:
            seen_ids.add(connector_id)
    for connector_id, default_connector in default_connectors.items():
        if connector_id not in seen_ids:
            normalized_connectors.append(_clone_json(default_connector))
    merged["source_connectors"] = normalized_connectors
    merged["prompt_theme_weights"] = _normalize_prompt_theme_weights(merged.get("prompt_theme_weights"))
    prompt_skeletons = _normalize_prompt_skeletons(merged.get("prompt_skeletons"))
    merged["prompt_skeletons"] = prompt_skeletons
    active_prompt_skeleton_id = str(merged.get("active_prompt_skeleton_id") or "").strip()
    if not any(item.get("id") == active_prompt_skeleton_id for item in prompt_skeletons):
        merged["active_prompt_skeleton_id"] = str(prompt_skeletons[0].get("id") if prompt_skeletons else "default-common-skeleton")
    outputs = merged.get("outputs") if isinstance(merged.get("outputs"), dict) else {}
    outputs["report_formats"] = _normalize_report_formats(outputs.get("report_formats"))
    outputs["save_mode"] = str(outputs.get("save_mode") or "report_only").strip() or "report_only"
    if outputs["save_mode"] not in {"report_only", "project_only", "report_and_project"}:
        outputs["save_mode"] = "report_only"
    outputs["package_mode"] = str(outputs.get("package_mode") or "separate").strip() or "separate"
    if outputs["package_mode"] not in {"separate", "zip"}:
        outputs["package_mode"] = "separate"
    outputs["cleanup_mode"] = str(outputs.get("cleanup_mode") or "runtime_only").strip() or "runtime_only"
    if outputs["cleanup_mode"] not in {"none", "runtime_only", "runtime_and_workspace_outputs"}:
        outputs["cleanup_mode"] = "runtime_only"
    outputs["clear_analysis_on_completion"] = bool(outputs.get("clear_analysis_on_completion", False))
    if automation_mode == "full_auto":
        outputs["auto_export_plan"] = True
    merged["outputs"] = outputs

    queue = merged.get("queue") if isinstance(merged.get("queue"), dict) else {}
    queue["enabled"] = bool(queue.get("enabled", True))
    queue["auto_enqueue"] = automation_mode in {"auto_queue", "full_auto"}
    queue["approval_required"] = automation_mode == "review_first"
    if automation_mode in {"auto_queue", "full_auto"}:
        queue["enabled"] = True
    try:
        queue["concurrency"] = max(1, min(8, int(queue.get("concurrency") or 1)))
    except Exception:
        queue["concurrency"] = 1
    try:
        queue_timeout_seconds = int(
            queue.get("analysis_timeout_seconds")
            or os.environ.get("CASE_FINDING_ANALYSIS_MAX_SECONDS", "420")
            or 420
        )
    except Exception:
        queue_timeout_seconds = int(os.environ.get("CASE_FINDING_ANALYSIS_MAX_SECONDS", "420") or 420)
    queue["analysis_timeout_seconds"] = max(60, min(1800, queue_timeout_seconds))
    merged["queue"] = queue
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


def _dedupe_text_list(values: List[str], limit: int = 8) -> List[str]:
    normalized: List[str] = []
    seen = set()
    for value in values:
        text = str(value or "").strip()
        if not text or text in seen:
            continue
        seen.add(text)
        normalized.append(text)
        if len(normalized) >= limit:
            break
    return normalized


def _normalize_prompt_theme_weights(raw: Any) -> Dict[str, int]:
    normalized = dict(DEFAULT_PROMPT_THEME_WEIGHTS)
    if not isinstance(raw, dict):
        return normalized
    for item in PROMPT_THEME_DEFINITIONS:
        key = str(item.get("id") or "").strip()
        if not key:
            continue
        try:
            value = int(round(float(raw.get(key))))
        except Exception:
            continue
        normalized[key] = max(0, min(200, value))
    return normalized


def _normalize_selected_database_sources(raw: Any) -> List[Dict[str, Any]]:
    normalized: List[Dict[str, Any]] = []
    if not isinstance(raw, list):
        return normalized
    for item in raw:
        if not isinstance(item, dict):
            continue
        copied = _json_loads(_json_dumps(item), {})
        if isinstance(copied, dict):
            normalized.append(copied)
    return normalized


def _build_prompt_signal_sources(
    title: str,
    case_type: str,
    case_nature: str,
    quick_tags: List[str],
    illegal_goods: List[str],
    gist: str,
) -> List[Dict[str, Any]]:
    candidates = [
        {"label": "案件标题", "text": title, "boost": 12},
        {"label": "案件类型", "text": " ".join(part for part in [case_type, case_nature] if part), "boost": 14},
        {"label": "快速标签", "text": " ".join(quick_tags), "boost": 16},
        {"label": "涉案商品", "text": " ".join(illegal_goods), "boost": 10},
        {"label": "一句话案情", "text": gist, "boost": 12},
    ]
    return [item for item in candidates if _normalize_text_value(item.get("text"), limit=400)]


def _build_prompt_theme_candidates(
    title: str,
    case_type: str,
    case_nature: str,
    quick_tags: List[str],
    illegal_goods: List[str],
    gist: str,
    prompt_theme_weights: Dict[str, int],
) -> List[Dict[str, Any]]:
    signal_sources = _build_prompt_signal_sources(title, case_type, case_nature, quick_tags, illegal_goods, gist)
    candidates: List[Dict[str, Any]] = []

    for definition in PROMPT_THEME_DEFINITIONS:
        matched_signals: List[str] = []
        base_score = 0
        for source in signal_sources:
            source_text = str(source.get("text") or "").lower()
            matched_keywords = _dedupe_text_list([
                str(keyword)
                for keyword in definition.get("keywords", [])
                if str(keyword).lower() in source_text
            ], limit=3)
            if not matched_keywords:
                continue
            base_score += int(source.get("boost") or 0) + len(matched_keywords) * 6
            matched_signals.append(f"{source.get('label')}：{'、'.join(matched_keywords)}")

        if illegal_goods and str(definition.get("id") or "") in {"price_tax_basis", "origin_route", "classification_hs"}:
            base_score += 6

        theme_id = str(definition.get("id") or "")
        weight = int(prompt_theme_weights.get(theme_id, 100))
        priority_score = max(0, int(round(base_score + (weight - 100) * 0.35)))
        candidates.append({
            "id": theme_id,
            "label": str(definition.get("label") or theme_id),
            "description": str(definition.get("description") or ""),
            "instruction": str(definition.get("instruction") or ""),
            "weight": weight,
            "base_score": base_score,
            "priority_score": priority_score,
            "matched_signals": matched_signals[:4],
            "active": False,
        })

    candidates.sort(key=lambda item: (-int(item.get("priority_score") or 0), -int(item.get("weight") or 0)))
    active_ids = [
        str(item.get("id") or "")
        for item in candidates
        if int(item.get("priority_score") or 0) >= 24
    ][:3]
    if not active_ids:
        fallback = next((item for item in candidates if int(item.get("priority_score") or 0) > 0), None)
        if fallback:
            active_ids = [str(fallback.get("id") or "")]

    active_id_set = set(active_ids)
    return [
        {
            **item,
            "active": str(item.get("id") or "") in active_id_set,
        }
        for item in candidates
    ]


def _first_non_empty_text(*values: Any) -> str:
    for value in values:
        if value is None:
            continue
        if isinstance(value, str):
            text = value.strip()
            if text:
                return text
            continue
        if isinstance(value, (int, float)):
            text = str(value).strip()
            if text:
                return text
    return ""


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
    if text in {"postgres", "postgresql", "psql", "rds_postgresql", "rds_pg", "aliyun_rds_postgresql", "polardb_pg",
                "polardb_postgresql", "aliyun_polardb_postgresql", "analyticdb_postgresql", "analyticdb_pg", "adb_pg"}:
        return "postgresql"
    if text in {"mssql", "sqlserver", "sql_server"}:
        return "mssql"
    if text in {"sqlite", "sqlite3"}:
        return "sqlite"
    if text in {"rds", "rds_mysql", "aliyun_rds_mysql", "polardb", "polardb_mysql", "aliyun_polardb_mysql",
                "ads", "analyticdb", "analyticdb_mysql", "adb", "gbase", "gbase8a", "gbase_8a", "gbase-8a"}:
        return "mysql"
    # maxcompute / mongodb 在 case_finding 中不走 SQLAlchemy，直接返回原始值
    if text in {"maxcompute", "odps", "mc", "aliyun_odps"}:
        return "maxcompute"
    if text in {"mongodb", "mongo"}:
        return "mongodb"
    if text in {"dataworks", "aliyun_dataworks", "data_works"}:
        return "dataworks"
    return "mysql"


def _parse_iso_timestamp(value: Any) -> Optional[datetime]:
    text = str(value or "").strip()
    if not text:
        return None
    try:
        return datetime.fromisoformat(text)
    except Exception:
        return None


def _normalize_dot_path(value: Any) -> List[str]:
    return [segment.strip() for segment in str(value or "").split(".") if segment.strip()]


def _normalize_request_params(params: Any) -> Dict[str, Any]:
    if not isinstance(params, dict):
        return {}
    normalized: Dict[str, Any] = {}
    for key, value in params.items():
        key_text = str(key or "").strip()
        if not key_text:
            continue
        if value is None:
            continue
        if isinstance(value, str):
            value_text = value.strip()
            if not value_text:
                continue
            if key_text == "tags":
                tags = [segment.strip() for segment in re.split(r"[,，;；\s]+", value_text) if segment.strip()]
                if tags:
                    normalized[key_text] = tags
                continue
            normalized[key_text] = value_text
            continue
        if isinstance(value, bool):
            normalized[key_text] = 1 if value else 0
            continue
        if isinstance(value, (int, float)):
            normalized[key_text] = value
            continue
        if isinstance(value, list):
            parts = [str(part).strip() for part in value if str(part).strip()]
            if parts:
                normalized[key_text] = parts
            continue
        normalized[key_text] = str(value).strip()
    return normalized


def _is_generic_focus(value: Any) -> bool:
    text = str(value or "").strip()
    if not text:
        return True
    return any(marker in text for marker in GENERIC_ANALYSIS_FOCUS_MARKERS)


def _safe_int(value: Any, fallback: int = 0) -> int:
    try:
        return int(float(str(value).strip()))
    except Exception:
        return fallback


def _truncate_text(value: Any, limit: int = 240) -> str:
    text = str(value or "").strip()
    if len(text) <= limit:
        return text
    return f"{text[: max(limit - 1, 1)]}…"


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
        self._config_lock = threading.Lock()
        self._task_runner_lock = threading.Lock()
        self._scheduler_stop = threading.Event()
        self._task_runner_stop = threading.Event()
        self._active_task_threads: Dict[str, threading.Thread] = {}
        self._scheduler_thread = threading.Thread(
            target=self._connector_scheduler_loop,
            name="case-finding-connector-scheduler",
            daemon=True,
        )
        self._scheduler_thread.start()
        self._task_runner_thread = threading.Thread(
            target=self._task_queue_loop,
            name="case-finding-task-runner",
            daemon=True,
        )
        self._task_runner_thread.start()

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

    def _user_case_workspace(self, username: str) -> Path:
        path = self.workspace_base_dir / _safe_username(username) / "case_finding"
        path.mkdir(parents=True, exist_ok=True)
        return path

    def _resolve_user_output_dir(self, username: str, raw_path: Any, fallback: str) -> Path:
        candidate_text = str(raw_path or fallback).strip() or fallback
        candidate = Path(os.path.expanduser(candidate_text))
        if not candidate.is_absolute():
            candidate = self._user_case_workspace(username) / candidate
        candidate.mkdir(parents=True, exist_ok=True)
        return candidate

    def _display_path(self, username: str, path: Path) -> str:
        base_dir = self._user_case_workspace(username)
        try:
            return str(path.relative_to(base_dir))
        except Exception:
            return str(path)

    def _workspace_output_dir(self, username: str, config: Dict[str, Any]) -> Path:
        return self._resolve_user_output_dir(
            username,
            config.get("outputs", {}).get("output_dir"),
            "generated/case-finding",
        )

    def _delivery_output_dir(self, username: str, config: Dict[str, Any]) -> Path:
        outputs = config.get("outputs", {}) if isinstance(config.get("outputs"), dict) else {}
        return self._resolve_user_output_dir(
            username,
            outputs.get("delivery_dir") or outputs.get("output_dir"),
            "deliveries/case-finding",
        )

    def _task_delivery_dir(self, username: str, config: Dict[str, Any], task_id: str) -> Path:
        path = self._delivery_output_dir(username, config) / _safe_username(task_id)
        path.mkdir(parents=True, exist_ok=True)
        return path

    def _task_runtime_dir(self, username: str, task_id: str) -> Path:
        path = self._user_case_workspace(username) / "runs" / task_id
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
                entities_json TEXT NOT NULL,
                analysis_json TEXT NOT NULL DEFAULT '{}',
                similarity_json TEXT NOT NULL DEFAULT '{}',
                source_meta_json TEXT NOT NULL DEFAULT '{}'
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
                stage TEXT NOT NULL DEFAULT 'draft',
                progress INTEGER NOT NULL DEFAULT 0,
                progress_label TEXT NOT NULL DEFAULT '',
                started_at TEXT,
                completed_at TEXT,
                last_error TEXT NOT NULL DEFAULT '',
                completed_flag INTEGER NOT NULL DEFAULT 0,
                report_title TEXT NOT NULL DEFAULT '',
                delivery_dir TEXT NOT NULL DEFAULT '',
                delivery_mode TEXT NOT NULL DEFAULT 'report_only',
                package_mode TEXT NOT NULL DEFAULT 'separate',
                cleanup_mode TEXT NOT NULL DEFAULT 'none',
                report_formats_json TEXT NOT NULL DEFAULT '[]',
                artifacts_json TEXT NOT NULL DEFAULT '[]',
                result_summary TEXT NOT NULL DEFAULT '',
                meta_json TEXT NOT NULL DEFAULT '{}',
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            );
            """
        )
        existing_columns = {
            str(row[1]).strip()
            for row in conn.execute("PRAGMA table_info(case_items)").fetchall()
            if len(row) > 1 and str(row[1]).strip()
        }
        if "analysis_json" not in existing_columns:
            conn.execute("ALTER TABLE case_items ADD COLUMN analysis_json TEXT NOT NULL DEFAULT '{}' ")
        if "similarity_json" not in existing_columns:
            conn.execute("ALTER TABLE case_items ADD COLUMN similarity_json TEXT NOT NULL DEFAULT '{}' ")
        if "source_meta_json" not in existing_columns:
            conn.execute("ALTER TABLE case_items ADD COLUMN source_meta_json TEXT NOT NULL DEFAULT '{}' ")
        task_columns = {
            "stage": "TEXT NOT NULL DEFAULT 'draft'",
            "progress": "INTEGER NOT NULL DEFAULT 0",
            "progress_label": "TEXT NOT NULL DEFAULT ''",
            "started_at": "TEXT",
            "completed_at": "TEXT",
            "last_error": "TEXT NOT NULL DEFAULT ''",
            "completed_flag": "INTEGER NOT NULL DEFAULT 0",
            "report_title": "TEXT NOT NULL DEFAULT ''",
            "delivery_dir": "TEXT NOT NULL DEFAULT ''",
            "delivery_mode": "TEXT NOT NULL DEFAULT 'report_only'",
            "package_mode": "TEXT NOT NULL DEFAULT 'separate'",
            "cleanup_mode": "TEXT NOT NULL DEFAULT 'none'",
            "report_formats_json": "TEXT NOT NULL DEFAULT '[]'",
            "artifacts_json": "TEXT NOT NULL DEFAULT '[]'",
            "result_summary": "TEXT NOT NULL DEFAULT ''",
            "meta_json": "TEXT NOT NULL DEFAULT '{}'",
        }
        existing_task_columns = {
            str(row[1]).strip()
            for row in conn.execute("PRAGMA table_info(case_tasks)").fetchall()
            if len(row) > 1 and str(row[1]).strip()
        }
        for column_name, column_spec in task_columns.items():
            if column_name in existing_task_columns:
                continue
            conn.execute(f"ALTER TABLE case_tasks ADD COLUMN {column_name} {column_spec}")
        conn.commit()

    def get_config(self, username: str) -> Dict[str, Any]:
        path = self._config_path(username)
        if not path.exists():
            return _clone_json(CASE_FINDING_DEFAULT_CONFIG)
        try:
            with path.open("r", encoding="utf-8") as handle:
                saved = json.load(handle)
        except Exception:
            saved = {}
        normalized = _normalize_case_finding_config(saved)
        # 自愈历史配置，确保新增预置连接器会真实落盘，避免重启/刷新后丢失。
        if normalized != saved:
            tmp_path = path.with_suffix(".json.tmp")
            with self._config_lock:
                with tmp_path.open("w", encoding="utf-8") as handle:
                    json.dump(normalized, handle, ensure_ascii=False, indent=2)
                os.replace(tmp_path, path)
        return normalized

    def save_config(self, username: str, config: Dict[str, Any]) -> Dict[str, Any]:
        merged = _normalize_case_finding_config(config)
        path = self._config_path(username)
        tmp_path = path.with_suffix(".json.tmp")
        with self._config_lock:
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

    def _load_data_dictionary_entries(self, username: str) -> List[Dict[str, Any]]:
        path = self._user_settings_path(username, "data_dictionary_knowledge_base.json")
        if not path.exists():
            return []
        try:
            with path.open("r", encoding="utf-8") as handle:
                payload = json.load(handle)
        except Exception:
            return []
        entries = payload.get("entries") if isinstance(payload, dict) else []
        return [item for item in entries if isinstance(item, dict)]

    def _build_dictionary_lookup(self, username: str) -> Dict[str, Dict[Any, str]]:
        lookup: Dict[str, Dict[Any, str]] = {
            "source_table_field": {},
            "table_field": {},
            "field": {},
        }
        for item in self._load_data_dictionary_entries(username):
            source_label = str(item.get("source_label") or "").strip().lower()
            table_name = str(item.get("table") or "").strip().lower()
            field_name = str(item.get("field") or "").strip().lower()
            meaning = str(item.get("ai_understanding") or item.get("meaning") or item.get("code_explanation") or "").strip()
            if not field_name or not meaning:
                continue
            if source_label and table_name:
                lookup["source_table_field"][(source_label, table_name, field_name)] = meaning
            if table_name:
                lookup["table_field"][(table_name, field_name)] = meaning
            lookup["field"].setdefault(field_name, meaning)
        return lookup

    def _split_table_reference(self, candidate: str) -> Tuple[Optional[str], str]:
        text = str(candidate or "").strip()
        if "." not in text:
            return None, text
        schema, table_name = text.split(".", 1)
        return schema.strip() or None, table_name.strip()

    def _inspect_first_table(self, engine: Any, candidates: List[str]) -> Tuple[str, List[Dict[str, Any]]]:
        inspector = inspect(engine)
        for candidate in candidates:
            schema_name, table_name = self._split_table_reference(candidate)
            try:
                columns = inspector.get_columns(table_name, schema=schema_name)
            except Exception:
                continue
            if columns:
                return candidate, columns
        return "", []

    def _lookup_field_meaning(
        self,
        source_label: str,
        table_name: str,
        field_name: str,
        dictionary_lookup: Dict[str, Dict[Any, str]],
    ) -> str:
        normalized_source = str(source_label or "").strip().lower()
        normalized_table = str(table_name or "").strip().lower()
        normalized_field = str(field_name or "").strip().lower()
        exact = dictionary_lookup.get("source_table_field", {}).get((normalized_source, normalized_table, normalized_field))
        if exact:
            return exact
        by_table = dictionary_lookup.get("table_field", {}).get((normalized_table, normalized_field))
        if by_table:
            return by_table
        by_field = dictionary_lookup.get("field", {}).get(normalized_field)
        if by_field:
            return by_field
        if normalized_field in CASE_FIELD_MEANINGS:
            return CASE_FIELD_MEANINGS[normalized_field]
        for key, meaning in CASE_FIELD_MEANINGS.items():
            if normalized_field.endswith(f"_{key}") or key in normalized_field:
                return meaning
        return ""

    def _collect_query_seed(self, seed_payload: Optional[Dict[str, Any]]) -> str:
        if not isinstance(seed_payload, dict):
            return ""
        entities = self._extract_entities(seed_payload)
        parts = [
            seed_payload.get("title"),
            seed_payload.get("summary"),
            seed_payload.get("content"),
            seed_payload.get("description"),
        ]
        parts.extend(entities.values())
        return " ".join(_stringify_entity_value(part) for part in parts if _stringify_entity_value(part))

    def _build_source_context(
        self,
        username: str,
        selected_database_sources: Optional[List[Dict[str, Any]]] = None,
        seed_payload: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        sources = [item for item in (selected_database_sources or []) if isinstance(item, dict)]
        if not sources:
            sources = self._load_saved_db_sources(username)
        if not sources:
            return {}

        dictionary_lookup = self._build_dictionary_lookup(username)
        query_seed = self._collect_query_seed(seed_payload)
        query_tokens = set(_tokenize_similarity_text(query_seed))

        table_contexts: List[Dict[str, Any]] = []
        source_labels: List[str] = []

        for source in sources[:3]:
            engine = None
            source_label = self._build_source_label(source)
            try:
                engine = self._build_db_engine(source)
                source_labels.append(source_label)
                for table_key, candidates in CASE_FINDING_TABLE_CANDIDATES.items():
                    resolved_table, columns = self._inspect_first_table(engine, candidates)
                    if not resolved_table or not columns:
                        continue
                    display_fields: List[Dict[str, str]] = []
                    for column in columns:
                        field_name = str(column.get("name") or "").strip()
                        if not field_name:
                            continue
                        meaning = self._lookup_field_meaning(source_label, resolved_table.split(".")[-1], field_name, dictionary_lookup)
                        field_blob = f"{field_name} {meaning}".lower()
                        should_include = len(display_fields) < 8
                        if query_tokens and any(token in field_blob for token in query_tokens):
                            should_include = True
                        if field_name.lower() in CASE_FIELD_MEANINGS:
                            should_include = True
                        if should_include:
                            display_fields.append(
                                {
                                    "name": field_name,
                                    "type": str(column.get("type") or "").strip(),
                                    "meaning": meaning,
                                    "display_name": f"{resolved_table.split('.')[-1]}.{field_name}",
                                }
                            )
                    if display_fields:
                        deduped_fields: List[Dict[str, str]] = []
                        seen_fields = set()
                        for field in display_fields:
                            field_name = str(field.get("name") or "").strip().lower()
                            if not field_name or field_name in seen_fields:
                                continue
                            seen_fields.add(field_name)
                            deduped_fields.append(field)
                        table_contexts.append(
                            {
                                "source_label": source_label,
                                "table": resolved_table,
                                "table_key": table_key,
                                "fields": deduped_fields[:12],
                            }
                        )
            except Exception:
                continue
            finally:
                if engine is not None:
                    engine.dispose()

        if not table_contexts:
            return {"source_labels": _top_unique(source_labels, limit=3)}

        field_catalog: Dict[str, List[str]] = {}
        available_fields = set()
        for table_context in table_contexts:
            for field in table_context.get("fields", []):
                field_name = str(field.get("name") or "").strip().lower()
                if not field_name:
                    continue
                available_fields.add(field_name)
                field_catalog.setdefault(field_name, []).append(str(field.get("display_name") or field_name))

        target_hints: List[Dict[str, Any]] = []
        for target_id, rule in CASE_TARGET_RULES.items():
            matched_display_fields: List[str] = []
            satisfied = False
            for required_group in rule.get("required_groups", []):
                fields_in_group = [field_name for field_name in required_group if field_name in available_fields]
                if fields_in_group:
                    satisfied = True
                    for field_name in fields_in_group:
                        matched_display_fields.extend(field_catalog.get(field_name, [field_name]))
            if not satisfied:
                continue
            for optional_field in rule.get("optional_fields", []):
                if optional_field in available_fields:
                    matched_display_fields.extend(field_catalog.get(optional_field, [optional_field]))
            matched_display_fields = _top_unique(matched_display_fields, limit=4)
            if not matched_display_fields:
                continue
            target_hints.append(
                {
                    "id": target_id,
                    "label": str(rule.get("label") or target_id),
                    "fields": matched_display_fields,
                    "reason": str(rule.get("dimension_template") or "").format(fields="、".join(matched_display_fields)),
                }
            )

        schema_lines = []
        for table_context in table_contexts[:4]:
            field_texts = []
            for field in table_context.get("fields", [])[:6]:
                meaning = str(field.get("meaning") or "").strip()
                display_name = str(field.get("display_name") or field.get("name") or "").strip()
                field_texts.append(f"{display_name}({meaning or '字段已存在'})")
            if field_texts:
                schema_lines.append(f"{table_context.get('source_label')}::{table_context.get('table')} -> {'、'.join(field_texts)}")

        return {
            "source_labels": _top_unique(source_labels, limit=3),
            "tables": table_contexts,
            "schema_lines": schema_lines[:6],
            "supported_targets": [str(item.get("id") or "").strip() for item in target_hints if str(item.get("id") or "").strip()],
            "target_hints": target_hints[:5],
        }

    def build_source_context(
        self,
        username: str,
        selected_database_sources: Optional[List[Dict[str, Any]]] = None,
        seed_payload: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        return self._build_source_context(
            username,
            selected_database_sources=selected_database_sources,
            seed_payload=seed_payload,
        )

    def ground_analysis_with_source_context(
        self,
        analysis: Dict[str, Any],
        config: Optional[Dict[str, Any]] = None,
        source_context: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        if not isinstance(analysis, dict):
            return analysis
        if not isinstance(source_context, dict) or not source_context.get("target_hints"):
            return analysis

        grounded = dict(analysis)
        target_hints = [item for item in source_context.get("target_hints", []) if isinstance(item, dict)]
        if not target_hints:
            return grounded

        configured_labels = {
            str(item.get("id") or "").strip().lower(): str(item.get("label") or item.get("id") or "").strip()
            for item in (config or {}).get("analysis_targets", [])
            if isinstance(item, dict) and str(item.get("label") or item.get("id") or "").strip()
        }
        existing_targets = _normalize_string_list(grounded.get("analysis_targets"), limit=8)
        grounded_targets: List[str] = []
        available_target_aliases = {}
        for hint in target_hints:
            hint_id = str(hint.get("id") or "").strip().lower()
            hint_label = str(hint.get("label") or hint_id).strip()
            if hint_id:
                available_target_aliases[hint_id] = configured_labels.get(hint_id, hint_label)
            if hint_label:
                available_target_aliases[hint_label.lower()] = configured_labels.get(hint_id, hint_label)

        for target in existing_targets:
            matched = available_target_aliases.get(str(target).strip().lower())
            if matched and matched not in grounded_targets:
                grounded_targets.append(matched)
        for hint in target_hints:
            hint_id = str(hint.get("id") or "").strip().lower()
            candidate_label = configured_labels.get(hint_id, str(hint.get("label") or hint_id).strip())
            if candidate_label and candidate_label not in grounded_targets:
                grounded_targets.append(candidate_label)
        if grounded_targets:
            grounded["analysis_targets"] = grounded_targets[:5]

        existing_dimensions = _normalize_string_list(grounded.get("dimensions"), limit=12)
        for hint in target_hints:
            reason = str(hint.get("reason") or "").strip()
            if reason and reason not in existing_dimensions:
                existing_dimensions.append(reason)
        grounded["dimensions"] = existing_dimensions[:12]

        analysis_focus = str(grounded.get("analysis_focus") or "").strip()
        if _is_generic_focus(analysis_focus):
            grounded["analysis_focus"] = "；".join(
                _truncate_text(str(hint.get("reason") or "").strip(), limit=72)
                for hint in target_hints[:3]
                if str(hint.get("reason") or "").strip()
            )[:220]

        grounded["source_context"] = source_context
        item = grounded.get("item") if isinstance(grounded.get("item"), dict) else {}
        if item:
            next_item = dict(item)
            next_item["analysis_targets"] = grounded.get("analysis_targets", [])
            next_item["dimensions"] = grounded.get("dimensions", [])
            grounded["item"] = next_item
        return grounded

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
            running_count = conn.execute("SELECT COUNT(*) FROM case_tasks WHERE status = 'running'").fetchone()[0]
            draft_count = conn.execute("SELECT COUNT(*) FROM case_tasks WHERE status = 'draft'").fetchone()[0]
            completed_count = conn.execute("SELECT COUNT(*) FROM case_tasks WHERE status = 'completed'").fetchone()[0]
            failed_count = conn.execute("SELECT COUNT(*) FROM case_tasks WHERE status = 'failed'").fetchone()[0]
            total_tasks = conn.execute("SELECT COUNT(*) FROM case_tasks").fetchone()[0]
            latest_items = self.list_items(username, limit=6, conn=conn)
            latest_tasks = self.list_tasks(username, limit=8, conn=conn)
        return {
            "items": item_count,
            "hypotheses": hypothesis_count,
            "queued_tasks": queued_count,
            "running_tasks": running_count,
            "draft_tasks": draft_count,
            "completed_tasks": completed_count,
            "failed_tasks": failed_count,
            "total_tasks": total_tasks,
            "completion_rate": int(round((completed_count / total_tasks) * 100)) if total_tasks else 0,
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

        fallback_fields = {
            "enterprise": ["party_name", "enterprise_name", "importer_name", "importer"],
            "commodity": ["goods_name", "item_name", "illegal_goods"],
            "origin": ["origin_country", "customs_level1"],
            "port": ["port_of_discharge", "port_of_loading", "customs_level2"],
            "declaration_no": ["case_no", "case_id", "id"],
            "supplier": ["supplier_name", "consignor"],
            "importer": ["importer_name", "consignee", "party_name"],
        }
        for entity_key, alias_keys in fallback_fields.items():
            if entity_key in entities:
                continue
            for alias_key in alias_keys:
                raw_value = payload.get(alias_key)
                if raw_value in (None, "", []):
                    continue
                if isinstance(raw_value, list):
                    values = _normalize_string_list(raw_value, limit=5)
                    if not values:
                        continue
                    entities[entity_key] = values if entity_key == "hs_code" or len(values) > 1 else values[0]
                else:
                    entities[entity_key] = raw_value
                break

        text = " ".join(
            str(payload.get(key) or "")
            for key in ["title", "summary", "content", "description", "raw_text_excerpt", "illegal_fact"]
        )
        hs_codes = sorted(set(re.findall(r"\b\d{8,10}\b", text)))
        if hs_codes and "hs_code" not in entities:
            entities["hs_code"] = hs_codes[:5]
        return entities

    def _normalize_remote_item_payload(self, connector: Dict[str, Any], item_payload: Dict[str, Any]) -> Dict[str, Any]:
        profile = str(connector.get("remote_profile") or "").strip().lower()
        if profile != "customs-admin-cases-v1":
            return item_payload

        quick_tags = _normalize_string_list(item_payload.get("quick_tags"), limit=10)
        illegal_goods = _normalize_string_list(item_payload.get("illegal_goods"), limit=6)
        attachment_urls = [
            str(value).strip()
            for value in (item_payload.get("attachment_urls") if isinstance(item_payload.get("attachment_urls"), list) else [])
            if str(value).strip()
        ]

        case_no = _first_non_empty_text(
            item_payload.get("case_no"),
            item_payload.get("caseNumber"),
            item_payload.get("case_id"),
            item_payload.get("id"),
        )
        title = _first_non_empty_text(
            item_payload.get("title"),
            item_payload.get("case_title"),
            item_payload.get("case_name"),
            item_payload.get("name"),
            item_payload.get("party_name"),
        ) or "海关案件线索"
        summary = _first_non_empty_text(
            item_payload.get("summary"),
            item_payload.get("raw_text_excerpt"),
            item_payload.get("illegal_fact"),
            item_payload.get("penalty_result"),
            item_payload.get("category_path"),
        ) or title
        content = _first_non_empty_text(
            item_payload.get("content"),
            item_payload.get("raw_text"),
            item_payload.get("raw_text_excerpt"),
            item_payload.get("illegal_fact"),
            item_payload.get("penalty_result"),
            summary,
        )
        source_url = _first_non_empty_text(
            item_payload.get("source_url"),
            item_payload.get("url"),
            item_payload.get("detail_url"),
        )

        severity = _safe_int(item_payload.get("severity"), fallback=0)
        if severity <= 0:
            severity = 58
            if "重大" in str(item_payload.get("case_nature") or ""):
                severity += 12
            if attachment_urls:
                severity += 6
            if quick_tags:
                severity += min(12, len(quick_tags) * 3)
            if str(item_payload.get("penalty_fine") or "").strip():
                severity += 8
        severity = max(1, min(severity, 100))

        normalized: Dict[str, Any] = {
            "title": title,
            "summary": summary,
            "content": content,
            "severity": severity,
            "source": "customs-admin-cases",
            "source_label": "Customs-Admin-Cases",
            "source_system": "customs-admin-cases",
            "case_id": _first_non_empty_text(item_payload.get("case_id"), item_payload.get("id"), case_no),
            "case_type": _first_non_empty_text(item_payload.get("case_type")),
            "case_nature": _first_non_empty_text(item_payload.get("case_nature")),
            "customs_level1": _first_non_empty_text(item_payload.get("customs_level1")),
            "customs_level2": _first_non_empty_text(item_payload.get("customs_level2")),
            "party_name": _first_non_empty_text(item_payload.get("party_name"), item_payload.get("enterprise")),
            "party_type": _first_non_empty_text(item_payload.get("party_type")),
            "publish_date": _first_non_empty_text(item_payload.get("publish_date"), item_payload.get("date")),
            "decision_date": _first_non_empty_text(item_payload.get("decision_date")),
            "illegal_fact": _first_non_empty_text(item_payload.get("illegal_fact")),
            "raw_text_excerpt": _first_non_empty_text(item_payload.get("raw_text_excerpt")),
            "quick_tags": quick_tags,
            "illegal_goods": illegal_goods,
            "attachment_urls": attachment_urls,
            "attachment_count": len(attachment_urls),
        }
        if case_no:
            normalized["case_no"] = case_no
        if source_url:
            normalized["source_url"] = source_url
        if normalized.get("publish_date"):
            normalized["published_at"] = normalized.get("publish_date")
        if normalized.get("party_name"):
            normalized["enterprise"] = normalized.get("party_name")
            normalized["importer"] = normalized.get("party_name")
        if illegal_goods:
            normalized["commodity"] = illegal_goods[0]
        if normalized.get("customs_level1"):
            normalized["origin"] = normalized.get("customs_level1")
        if normalized.get("customs_level2"):
            normalized["port"] = normalized.get("customs_level2")

        merged = dict(item_payload)
        for key, value in normalized.items():
            if value in (None, "", [], {}):
                continue
            merged[key] = value
        return merged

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

    def _case_fingerprint(self, item: Dict[str, Any], title: str = "", publish_date: str = "") -> str:
        case_no = _first_non_empty_text(item.get("case_no"), item.get("case_id"), item.get("caseNumber")).lower()
        if case_no:
            return f"cn:{case_no}"
        normalized_title = _first_non_empty_text(title, item.get("title"), item.get("case_title"), item.get("case_name")).lower()
        normalized_publish_date = _first_non_empty_text(publish_date, item.get("publish_date"), item.get("published_at"))
        return f"tt:{normalized_title}|{normalized_publish_date}"

    def _build_case_detail_lines(self, item: Dict[str, Any], analysis: Optional[Dict[str, Any]] = None, limit: int = 18) -> List[str]:
        analysis = analysis if isinstance(analysis, dict) else {}
        field_specs = [
            ("案件编号", ["case_no", "case_id", "caseNumber", "id"]),
            ("案件类别", ["case_type", "type"]),
            ("案件性质", ["case_nature", "nature"]),
            ("直属海关", ["customs_level1"]),
            ("隶属海关/口岸", ["customs_level2", "port", "port_of_discharge", "port_of_loading"]),
            ("当事人/企业", ["party_name", "enterprise", "enterprise_name", "importer", "importer_name", "consignee"]),
            ("涉案商品", ["illegal_goods", "commodity", "goods_name", "item_name"]),
            ("HS 编码", ["hs_code"]),
            ("原产地/目的国", ["origin", "origin_country", "destination_country"]),
            ("贸易方式", ["trade_mode", "trade_method"]),
            ("发布时间", ["publish_date", "published_at", "date"]),
            ("决定日期", ["decision_date"]),
            ("违法事实", ["illegal_fact", "raw_text_excerpt"]),
            ("处罚结果", ["penalty_result", "punishment"]),
            ("来源链接", ["source_url", "url", "detail_url"]),
        ]
        merged = {**item, **{key: value for key, value in analysis.items() if key not in item}}
        lines: List[str] = []
        for label, keys in field_specs:
            value = ""
            for key in keys:
                raw_value = merged.get(key)
                if isinstance(raw_value, list):
                    value = "、".join(_normalize_string_list(raw_value, limit=12))
                elif isinstance(raw_value, dict):
                    value = _json_dumps(raw_value)[:360]
                else:
                    value = _first_non_empty_text(raw_value)
                if value:
                    break
            if value:
                if len(value) > 520:
                    value = f"{value[:520]}..."
                lines.append(f"{label}：{value}")
            if len(lines) >= limit:
                break
        summary = _first_non_empty_text(analysis.get("summary"), item.get("summary"), item.get("content"), item.get("raw_text"))
        if summary and not any(line.startswith("案情摘要：") for line in lines):
            if len(summary) > 520:
                summary = f"{summary[:520]}..."
            lines.insert(min(3, len(lines)), f"案情摘要：{summary}")
        return lines[:limit]

    def _infer_case_method_lines(self, item: Dict[str, Any], analysis: Optional[Dict[str, Any]] = None, limit: int = 10) -> List[str]:
        analysis = analysis if isinstance(analysis, dict) else {}
        explicit_lines = []
        for key in ["case_method_lines", "behavior_features", "risk_signals", "analysis_targets"]:
            explicit_lines.extend(_normalize_string_list(analysis.get(key) or item.get(key), limit=10))
        illegal_goods = _normalize_string_list(item.get("illegal_goods"), limit=6)
        explicit_lines.extend([f"涉案商品：{name}" for name in illegal_goods])
        text = "\n".join(
            _first_non_empty_text(value)
            for value in [
                item.get("title"), item.get("summary"), item.get("content"), item.get("raw_text"),
                item.get("raw_text_excerpt"), item.get("illegal_fact"), item.get("penalty_result"),
                item.get("case_nature"), analysis.get("analysis_focus"), analysis.get("summary"),
            ]
            if _first_non_empty_text(value)
        )
        inferred: List[str] = []
        rules = [
            (r"低报|低价|价格偏低|审定价格|价格异常|少缴税|漏缴税|偷逃税|完税价格", "低报价格/价格异常：围绕申报单价、完税价格、同类价格带、数量币制和税负差异抽象行为指纹。"),
            (r"监管证件|许可证|许可|批件|证书|检验检疫|强制性认证|3c|ccc|逃避监管|未取得|未提供", "逃避监管证件：围绕监管条件、许可证/检验检疫要求、证件缺失和申报品名规避抽象行为指纹。"),
            (r"知识产权|商标|品牌|侵权|假冒|仿冒|专利|著作权|logo|授权", "知识产权/品牌规避：围绕品牌词、商标授权、品名弱化、型号描述和权利状态抽象行为指纹。"),
            (r"归类|税则号|税号|HS|编码|品名不符|伪报|瞒报|错报", "归类漂移/伪报品名：围绕品名、规格型号、HS 前缀、监管条件和税率差异抽象行为指纹。"),
            (r"原产地|目的国|启运|转口|绕行|换单|路线|贸易救济|反倾销|反补贴", "路径与原产地规避：围绕原产地、启运港、到达口岸、贸易救济和路线异常抽象行为指纹。"),
            (r"报关行|代理|境外|供应商|收发货人|关联|实际控制|同一地址|联系人", "关联主体协同：围绕报关行、境外对手、收发货人、地址联系人和实际控制链条抽象关系指纹。"),
        ]
        for pattern, line in rules:
            if re.search(pattern, text, flags=re.IGNORECASE):
                inferred.append(line)
        return _top_unique([*inferred, *explicit_lines], limit=limit)

    def _build_case_specific_angle_lines(self, item: Dict[str, Any], analysis: Optional[Dict[str, Any]] = None, limit: int = 10) -> List[str]:
        analysis = analysis if isinstance(analysis, dict) else {}
        provided = _normalize_string_list(analysis.get("case_specific_angle_lines"), limit=limit)
        if provided:
            return provided
        methods = self._infer_case_method_lines(item, analysis, limit=8)
        enterprise = _first_non_empty_text(item.get("enterprise"), item.get("party_name"), item.get("enterprise_name"), item.get("importer"), item.get("importer_name"))
        goods = _normalize_string_list(item.get("illegal_goods"), limit=4)
        hs_code = _first_non_empty_text(item.get("hs_code"))
        customs = _first_non_empty_text(item.get("customs_level1"), item.get("customs_level2"))
        publish_date = _first_non_empty_text(item.get("publish_date"), item.get("published_at"), item.get("date"))
        angles = [
            f"主体网络角度：以“{enterprise}”为锚点，扩展同地址、同法人/股东、同联系人、同报关行、同境外对手和同收发货人网络。" if enterprise else "主体网络角度：从企业名称、别名、地址、法人/股东、联系人、报关行、境外对手和收发货人扩展实际控制链条。",
            f"商品与编码角度：围绕{'“' + '、'.join(goods) + '”' if goods else '涉案商品'}{f'、HS {hs_code} 前 2/4/6 位' if hs_code else '、HS 前 2/4/6 位'}做宽召回，再验证归类、监管条件和价格区间。",
            f"行为方式角度：将本案{'“' + '；'.join(methods[:3]) + '”' if methods else '违规/作案方式'}转成可计算字段组合，优先找使用同类手法而非仅主体相似的企业。",
            f"口岸路径角度：以 {customs} 及相关口岸习惯为起点，比对原产地/目的国、启运港、到达口岸、贸易方式和绕行/换单迹象。" if customs else "口岸路径角度：比对原产地/目的国、启运港、到达口岸、贸易方式和路线伪装迹象。",
            f"时间窗口角度：先围绕 {publish_date} 前后短窗口验证，再扩展到连续申报批次和异常集中时段。" if publish_date else "时间窗口角度：先用短窗口和连续批次验证，再扩展到更大时间范围。",
            "证据验证角度：候选企业必须回到 SQL 或结构化过滤条件中验证命中字段、阈值、价格带、HS 前缀、证件线索和关系网络，不以语义相似直接下结论。",
        ]
        return _top_unique(angles, limit=limit)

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

        source_context = analysis.get("source_context") if isinstance(analysis.get("source_context"), dict) else {}
        schema_lines = source_context.get("schema_lines") if isinstance(source_context.get("schema_lines"), list) else []
        target_hints = source_context.get("target_hints") if isinstance(source_context.get("target_hints"), list) else []
        if schema_lines:
            lines.extend(["", "当前连接数据源字段："])
            for line in schema_lines[:3]:
                lines.append(f"- {line}")
        if target_hints:
            lines.extend(["", "基于当前数据源的明确分析目标："])
            for hint in target_hints[:4]:
                reason = str((hint or {}).get("reason") or "").strip()
                if reason:
                    lines.append(f"- {reason}")

        return "\n".join(lines).strip()

    def build_manual_analysis_prompt(
        self,
        analysis: Dict[str, Any],
        config: Optional[Dict[str, Any]] = None,
        similarity: Optional[Dict[str, Any]] = None,
        source_context: Optional[Dict[str, Any]] = None,
        prompt_theme_weights: Optional[Dict[str, Any]] = None,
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

        normalized_prompt_theme_weights = _normalize_prompt_theme_weights(
            prompt_theme_weights if isinstance(prompt_theme_weights, dict) else analysis.get("prompt_theme_weights")
        )
        title_text = str(analysis.get("title") or item.get("title") or "").strip()
        summary_text = str(analysis.get("summary") or item.get("summary") or "").strip()
        case_type_text = str(item.get("case_type") or item.get("type") or "").strip()
        case_nature_text = str(item.get("case_nature") or item.get("nature") or "").strip()
        quick_tags = _normalize_string_list(item.get("quick_tags"), limit=8)
        illegal_goods = _normalize_string_list(item.get("illegal_goods"), limit=6)
        gist_text = _first_non_empty_text(summary_text, analysis.get("analysis_focus"), item.get("illegal_fact"), title_text)
        thematic_candidates = _build_prompt_theme_candidates(
            title=title_text,
            case_type=case_type_text,
            case_nature=case_nature_text,
            quick_tags=quick_tags,
            illegal_goods=illegal_goods,
            gist=gist_text,
            prompt_theme_weights=normalized_prompt_theme_weights,
        )
        active_theme_candidates = [candidate for candidate in thematic_candidates if candidate.get("active")][:3]
        thematic_focus_lines = [
            f"{candidate.get('label')}（优先级 {candidate.get('priority_score')}，权重 {candidate.get('weight')}%"
            f"{'；命中 ' + '；'.join(candidate.get('matched_signals') or []) if candidate.get('matched_signals') else ''}）：{candidate.get('instruction')}"
            for candidate in active_theme_candidates
        ]
        if not thematic_focus_lines:
            thematic_focus_lines.append(
                "若专题特征尚不明显，不要机械套模板，仍要沿主体特征、行为模式、链路关系、数据细节和逻辑断点持续挖掘可归纳的稳定异常。"
            )

        common_deep_dive_lines = _resolve_active_prompt_skeleton_lines(config)

        source_labels: List[str] = []
        schema_lines: List[str] = []
        target_hint_lines: List[str] = []
        if isinstance(source_context, dict):
            source_labels = _normalize_string_list(source_context.get("source_labels"), limit=3)
            schema_lines = source_context.get("schema_lines") if isinstance(source_context.get("schema_lines"), list) else []
            target_hints = source_context.get("target_hints") if isinstance(source_context.get("target_hints"), list) else []
            for hint in target_hints[:5]:
                reason = str((hint or {}).get("reason") or (hint or {}).get("label") or "").strip()
                if reason:
                    target_hint_lines.append(reason)

        similarity_summary = self._build_similarity_summary_line(similarity)
        similarity_hint_lines: List[str] = []
        if isinstance(similarity, dict):
            matches = similarity.get("matches") if isinstance(similarity.get("matches"), list) else []
            for match in matches[:4]:
                if not isinstance(match, dict):
                    continue
                enterprise_name = str(match.get("enterprise_name") or match.get("enterprise_id") or "").strip()
                if not enterprise_name:
                    continue
                score = match.get("score")
                score_text = f"{round(float(score))}分" if isinstance(score, (int, float)) else ""
                reasons = _normalize_string_list(match.get("reasons"), limit=2)
                reason_text = f"命中 {'、'.join(reasons)}" if reasons else ""
                similarity_hint_lines.append(" | ".join([part for part in [enterprise_name, score_text, reason_text] if part]))
            if similarity_summary:
                similarity_hint_lines.insert(0, similarity_summary)

        lines: List[str] = [
            "你现在进入“以案找案”的任务定义阶段。请把案件锚点转换成面向已连接数据源的可执行分析计划，不要复述案情原文，也不要先写成长报告。",
            "",
            "【案件锚点】",
            f"案件：{analysis.get('title') or item.get('title') or '未命名案件线索'}",
            f"摘要：{analysis.get('summary') or item.get('summary') or '-'}",
            f"风险：{analysis.get('severity') or item.get('severity') or 0}/100",
        ]

        analysis_focus = str(analysis.get("analysis_focus") or "").strip()
        if analysis_focus:
            lines.append(f"研判：{analysis_focus}")

        if configured_targets:
            lines.append(f"系统方向：{'、'.join(configured_targets[:5])}")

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

        case_detail_lines = _normalize_string_list(analysis.get("case_detail_lines"), limit=18) or self._build_case_detail_lines(item, analysis, limit=18)
        case_method_lines = _normalize_string_list(analysis.get("case_method_lines"), limit=10) or self._infer_case_method_lines(item, analysis, limit=10)
        case_specific_angle_lines = _normalize_string_list(analysis.get("case_specific_angle_lines"), limit=10) or self._build_case_specific_angle_lines(item, analysis, limit=10)
        if case_detail_lines:
            lines.extend(["", "【案件关键信息保全】", *case_detail_lines[:18]])
        if case_method_lines:
            lines.extend(["", "【本案违规/作案手法摘要】"])
            for index, line in enumerate(case_method_lines[:10], start=1):
                lines.append(f"{index}. {line}")

        lines.extend([
            "",
            "【本轮任务目标】",
            "1. 若案件已明确涉及低报价格、逃避监管证件、知识产权/品牌规避等违规手法，要把该手法作为优先分析主轴，并追查是否有其他企业使用同类模式。",
            "1. 把案件事实翻译成可执行的数据分析目标、对象范围、筛查条件与验证顺序。",
            "2. 同时锁定主体画像、违规行为指纹、相似企业名单与风险外溢方向。",
            "3. 明确哪些结论可以直接验证，哪些仍属于待核查假设。",
            "",
            "【数据约束与抓手】",
            f"已连接数据源：{'、'.join(source_labels)}" if source_labels else "已连接数据源：以当前工作台或本轮配置中的已连接源为准；如缺失需先指出。",
            f"系统方向：{'、'.join(configured_targets[:5])}" if configured_targets else "",
            "优先从主体、商品、口岸、贸易方式、时间窗口、申报单价、原产地/目的国、报关行、关联交易对手切入。",
        ])

        if schema_lines:
            lines.append("已确认字段/业务含义：")
            for line in schema_lines[:4]:
                lines.append(f"- {line}")

        if target_hint_lines:
            lines.append("优先可落地抓手：")
            for line in target_hint_lines[:4]:
                lines.append(f"- {line}")

        if similarity_hint_lines:
            lines.append("待验证候选：")
            for line in similarity_hint_lines[:4]:
                lines.append(f"- {line}")

        sections = [
            ("行为特征", analysis.get("behavior_features")),
            ("可分析维度", analysis.get("dimensions")),
            ("风险信号", analysis.get("risk_signals")),
            ("建议优先方向", analysis.get("analysis_targets")),
        ]
        extracted_section_lines: List[str] = []
        for title, values in sections:
            items = _normalize_string_list(values, limit=4)
            if not items:
                continue
            extracted_section_lines.append(f"{title}：{'；'.join(items)}")

        if extracted_section_lines:
            lines.extend(["", "【案件已提炼线索】", *extracted_section_lines])

        lines.extend([
            "",
            "【分析方法与思路】",
            "1. 先做主体识别与别名归并，再做行为指纹抽象，随后做相似企业召回，最后回到 SQL/结构化条件验证。",
            "2. 优先把低报价格、逃避监管证件、知识产权/品牌规避等明确违法手法抽象成可复用的字段组合，并写清匹配条件、时间窗口与判定阈值。",
            "3. 相似企业不要只按商品、价格、HS 编码、口岸完全一致来找；应优先按商品大类、价格区间/偏离带、HS 前 2/4/6 位、贸易方式、证件线索、品牌关键词、关系网络与时间重叠度做宽召回。",
            "4. 价格、税号、原产地、口岸、贸易方式、申报频次、证件链、品牌/商标线索、关联方网络等特征要写清如何计算与对比。",
            "5. 风险延伸要判断该模式是否扩散到其他商品、口岸、贸易方式、地区或关联主体。",
            "",
            "【分析思路方法核心骨架】",
        ])
        for index, line in enumerate(common_deep_dive_lines, start=1):
            lines.append(f"{index}. {line}")

        lines.extend([
            "",
            "【本案相关分析角度（叠加在核心骨架上）】",
        ])
        for index, line in enumerate(case_specific_angle_lines[:10], start=1):
            lines.append(f"{index}. {line}")

        lines.extend([
            "",
            "【专题增强视角（候选，不要机械套用）】",
        ])
        for index, line in enumerate(thematic_focus_lines[:3], start=1):
            lines.append(f"{index}. {line}")

        lines.extend([
            "",
            "【执行原则】",
            "1. 只从当前已连接数据源中明确存在的表和字段中选择分析要素；不确定字段先核实。",
            "2. 关键假设先做小样本、短时间窗或窄条件验证，再扩展全量。",
            "3. 相似企业召回必须先宽后严，允许商品大类相同、价格相近、HS 前缀相近、口岸不同，再在验证环节收紧条件。",
            "4. 复杂目标拆成可执行子任务，写清输入、输出、过滤条件和预期证据。",
            "5. 结论必须可解释、可回溯；证据不足时显式标注“证据不足”。",
            "",
            "【首轮输出要求】",
            "1. 先输出任务定义：分析目标、对象范围、关键条件、需要联查的主体。",
            "2. 再输出执行计划：首轮字段抓手、表/字段、过滤条件、时间窗口、验证顺序。",
            "3. 输出 3-5 条待验证假设（H1/H2/...），每条注明预期证据与判定阈值。",
            "4. 输出相似企业 Top N（至少 5 家，按相似度排序，含命中字段、相似原因、优先级，并说明命中的是哪些大类/区间/前缀/行为特征，而不只是完全一致字段）。",
        ])
        return "\n".join(lines).strip()

    def ingest(self, username: str, payload: Dict[str, Any]) -> Dict[str, Any]:
        config = self.get_config(username)
        source_id = str(payload.get("source_id") or payload.get("source") or "manual-import").strip() or "manual-import"
        automation_session_id = str(payload.get("session_id") or "").strip()
        item_payload = payload.get("item") if isinstance(payload.get("item"), dict) else payload
        analysis_payload = payload.get("analysis") if isinstance(payload.get("analysis"), dict) else {}
        selected_database_sources = _normalize_selected_database_sources(payload.get("selected_database_sources"))
        analysis_plan_payload = payload.get("analysis_plan") if isinstance(payload.get("analysis_plan"), dict) else {}
        force_draft = bool(payload.get("force_draft") or payload.get("defer_enqueue"))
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
        prompt_theme_weights = _normalize_prompt_theme_weights(
            payload.get("prompt_theme_weights") if isinstance(payload.get("prompt_theme_weights"), dict) else analysis_payload.get("prompt_theme_weights")
        )
        source_context = analysis_payload.get("source_context") if isinstance(analysis_payload.get("source_context"), dict) else {}
        if not source_context:
            source_context = self._build_source_context(username, selected_database_sources=selected_database_sources, seed_payload=item_payload)
        analysis_context = {
            **analysis_payload,
            "title": analysis_payload.get("title") or title,
            "summary": analysis_payload.get("summary") or summary,
            "severity": analysis_payload.get("severity") or severity,
            "entities": analysis_payload.get("entities") if isinstance(analysis_payload.get("entities"), dict) else entities,
            "item": analysis_payload.get("item") if isinstance(analysis_payload.get("item"), dict) else item_payload,
            "prompt_theme_weights": prompt_theme_weights,
            "selected_plan_option_ids": _normalize_string_list(analysis_payload.get("selected_plan_option_ids") or analysis_plan_payload.get("option_ids"), limit=12),
            "selected_plan_titles": _normalize_string_list(analysis_payload.get("selected_plan_titles") or analysis_plan_payload.get("option_titles"), limit=12),
            "selected_plan_prompts": _normalize_string_list(analysis_payload.get("selected_plan_prompts") or analysis_plan_payload.get("option_prompts"), limit=12),
        }
        analysis_context = self.ground_analysis_with_source_context(analysis_context, config, source_context)
        similarity = self.analyze_enterprise_similarity(username, item_payload, selected_database_sources=selected_database_sources)
        document_store = self._store_case_document(username, item_id, source_id, item_payload, analysis_context, similarity)
        default_analysis_prompt = self.build_manual_analysis_prompt(
            analysis_context,
            config,
            similarity=similarity,
            source_context=source_context,
            prompt_theme_weights=prompt_theme_weights,
        )
        analysis_prompt = str(payload.get("analysis_prompt") or analysis_payload.get("analysis_prompt") or default_analysis_prompt).strip() or default_analysis_prompt
        case_detail_lines = _normalize_string_list(analysis_context.get("case_detail_lines"), limit=18) or self._build_case_detail_lines(item_payload, analysis_context, limit=18)
        case_method_lines = _normalize_string_list(analysis_context.get("case_method_lines"), limit=10) or self._infer_case_method_lines(item_payload, analysis_context, limit=10)
        case_specific_angle_lines = _normalize_string_list(analysis_context.get("case_specific_angle_lines"), limit=10) or self._build_case_specific_angle_lines(item_payload, analysis_context, limit=10)
        analysis_context["case_detail_lines"] = case_detail_lines
        analysis_context["case_method_lines"] = case_method_lines
        analysis_context["case_specific_angle_lines"] = case_specific_angle_lines
        source_meta = {
            "source_id": source_id,
            "source_context": source_context,
            "document_store": document_store,
            "prompt_theme_weights": prompt_theme_weights,
        }

        with self._connect(username) as conn:
            existing = conn.execute("SELECT id FROM case_items WHERE id = ?", (item_id,)).fetchone()
            status = "updated" if existing else "new"
            conn.execute(
                """
                INSERT INTO case_items (
                    id, created_at, updated_at, source_id, title, summary, case_no, source_url,
                    status, severity, dedupe_key, payload_json, entities_json, analysis_json, similarity_json, source_meta_json
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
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
                    entities_json = excluded.entities_json,
                    analysis_json = excluded.analysis_json,
                    similarity_json = excluded.similarity_json,
                    source_meta_json = excluded.source_meta_json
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
                    _json_dumps(analysis_context),
                    _json_dumps(similarity),
                    _json_dumps(source_meta),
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
                automation_session_id=automation_session_id,
                selected_database_sources=selected_database_sources,
                item_payload=item_payload,
                similarity=similarity,
                source_context=source_context,
                force_draft=force_draft,
                task_meta_extra={
                    "analysis_plan_ids": _normalize_string_list(analysis_plan_payload.get("option_ids"), limit=12),
                    "analysis_plan_titles": _normalize_string_list(analysis_plan_payload.get("option_titles"), limit=12),
                    "analysis_plan_prompts": _normalize_string_list(analysis_plan_payload.get("option_prompts"), limit=12),
                    "analysis_prompt_draft": analysis_prompt,
                    "case_fingerprint": self._case_fingerprint(item_payload, title=title),
                    "case_no": case_no,
                    "publish_date": _first_non_empty_text(item_payload.get("publish_date"), item_payload.get("published_at")),
                    "case_detail_lines": case_detail_lines,
                    "case_method_lines": case_method_lines,
                    "case_specific_angle_lines": case_specific_angle_lines,
                    "ingest_mode": str(payload.get("ingest_mode") or "individual").strip() or "individual",
                },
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
        automation_session_id: str = "",
        selected_database_sources: Optional[List[Dict[str, Any]]] = None,
        item_payload: Optional[Dict[str, Any]] = None,
        similarity: Optional[Dict[str, Any]] = None,
        source_context: Optional[Dict[str, Any]] = None,
        force_draft: bool = False,
        task_meta_extra: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        text = f"{title}\n{summary}".lower()
        supported_targets = {
            str(item or "").strip()
            for item in (source_context or {}).get("supported_targets", [])
            if str(item or "").strip()
        }
        matched_templates = [
            template
            for template in HYPOTHESIS_TEMPLATES
            if any(keyword.lower() in text for keyword in template.get("keywords", []))
        ]
        if supported_targets:
            matched_templates = [template for template in matched_templates if str(template.get("target") or "") in supported_targets]
        if not matched_templates:
            matched_templates = [
                template
                for template in HYPOTHESIS_TEMPLATES
                if not supported_targets or str(template.get("target") or "") in supported_targets
            ]
        if not matched_templates:
            matched_templates = [HYPOTHESIS_TEMPLATES[-1], HYPOTHESIS_TEMPLATES[0]]

        auto_enqueue = (not force_draft) and bool(config.get("queue", {}).get("auto_enqueue", True)) and bool(config.get("queue", {}).get("enabled", True))
        task_status = "queued" if auto_enqueue else "draft"
        task_stage = "queued" if auto_enqueue else "draft"
        target_priorities = {
            item.get("id"): int(item.get("default_priority") or 60)
            for item in config.get("analysis_targets", [])
            if isinstance(item, dict)
        }
        generated_hypotheses = 0
        generated_tasks = 0
        existing_hypotheses = 0
        existing_tasks = 0
        entities = self._extract_entities(item_payload or {})
        enterprise_name = str(entities.get("enterprise") or (item_payload or {}).get("enterprise") or (item_payload or {}).get("importer") or "").strip()
        similarity_summary = self._build_similarity_summary_line(similarity)
        similarity_source = str((similarity or {}).get("source_label") or "").strip() if isinstance(similarity, dict) else ""
        extra_meta = task_meta_extra if isinstance(task_meta_extra, dict) else {}
        case_fingerprint = _first_non_empty_text(extra_meta.get("case_fingerprint")) or self._case_fingerprint(item_payload or {}, title=title)
        case_detail_lines = _normalize_string_list(extra_meta.get("case_detail_lines"), limit=18) or self._build_case_detail_lines(item_payload or {}, {"title": title, "summary": summary}, limit=18)
        case_method_lines = _normalize_string_list(extra_meta.get("case_method_lines"), limit=10) or self._infer_case_method_lines(item_payload or {}, {"title": title, "summary": summary}, limit=10)
        case_specific_angle_lines = _normalize_string_list(extra_meta.get("case_specific_angle_lines"), limit=10) or self._build_case_specific_angle_lines(item_payload or {}, {"title": title, "summary": summary}, limit=10)
        target_hint_map = {
            str(item.get("id") or "").strip(): item
            for item in (source_context or {}).get("target_hints", [])
            if isinstance(item, dict) and str(item.get("id") or "").strip()
        }

        for template in matched_templates[:4]:
            template_id = str(template["id"])
            target = str(template["target"])
            hypothesis_id = f"hyp_{item_id}_{template_id}"
            task_id = f"task_{item_id}_{template_id}"
            now = _now_iso()
            objective = str(template["objective"])
            if enterprise_name:
                objective = f"围绕企业“{enterprise_name}”调取单证并开展 {template['title']} 核查。{objective}"
            if case_method_lines:
                objective = f"{objective} 本任务必须把本案违规/作案手法（{'；'.join(case_method_lines[:2])}）转成可计算条件，优先寻找使用相似行为方式的企业。"
            target_hint = target_hint_map.get(target)
            if target_hint and str(target_hint.get("reason") or "").strip():
                objective = f"{objective} 必须结合当前数据源中的 {target_hint.get('reason')}。"
            rationale = f"案件线索触发“{template['title']}”规则，需要围绕企业单证、相似主体和证据链继续验证。"
            if similarity_source:
                rationale += f" 当前优先使用数据源 {similarity_source}。"
            if target_hint and str(target_hint.get("fields") or ""):
                rationale += f" 该目标可直接依赖字段 {'、'.join(_normalize_string_list(target_hint.get('fields'), limit=4))}。"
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
            else:
                existing_hypotheses += 1

            priority = max(int(severity), target_priorities.get(target, 60))
            plan_output_path = ""
            if config.get("outputs", {}).get("auto_export_plan", True):
                plan_output_path = self._write_task_plan(
                    username,
                    config,
                    task_id,
                    title,
                    template,
                    priority,
                    enterprise_name,
                    similarity,
                    objective,
                    source_context=source_context,
                )
            task_formats = _normalize_report_formats(config.get("outputs", {}).get("report_formats"))
            task_cursor = conn.execute(
                """
                INSERT OR IGNORE INTO case_tasks (
                    id, item_id, hypothesis_id, target, title, objective, status, priority, output_path,
                    stage, progress, progress_label, report_title, delivery_dir, delivery_mode, package_mode,
                    cleanup_mode, report_formats_json, meta_json, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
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
                    "",
                    task_stage,
                    0,
                    "已入队，待分析" if auto_enqueue else "等待入队",
                    f"{title} - {template['title']}",
                    "",
                    str(config.get("outputs", {}).get("save_mode") or "report_only"),
                    str(config.get("outputs", {}).get("package_mode") or "separate"),
                    str(config.get("outputs", {}).get("cleanup_mode") or "runtime_only"),
                    _json_dumps(task_formats),
                    _json_dumps(
                        {
                            "case_title": title,
                            "case_summary": summary,
                            "case_fingerprint": case_fingerprint,
                            "case_no": _first_non_empty_text((item_payload or {}).get("case_no"), (item_payload or {}).get("case_id")),
                            "publish_date": _first_non_empty_text((item_payload or {}).get("publish_date"), (item_payload or {}).get("published_at")),
                            "severity": severity,
                            "case_detail_lines": case_detail_lines,
                            "case_method_lines": case_method_lines,
                            "case_specific_angle_lines": case_specific_angle_lines,
                            "automation_mode": str(config.get("automation_mode") or "review_first"),
                            "clear_analysis_on_completion": bool(config.get("outputs", {}).get("clear_analysis_on_completion", False)),
                            "source_session_id": str(automation_session_id or "").strip(),
                            "plan_output_path": str(plan_output_path or "").strip(),
                            "selected_database_sources": _normalize_selected_database_sources(selected_database_sources),
                            **extra_meta,
                        }
                    ),
                    now,
                    now,
                ),
            )
            if task_cursor.rowcount > 0:
                generated_tasks += 1
            else:
                existing_tasks += 1

        return {
            "generated_hypotheses": generated_hypotheses,
            "generated_tasks": generated_tasks,
            "existing_hypotheses": existing_hypotheses,
            "existing_tasks": existing_tasks,
        }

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
        source_context: Optional[Dict[str, Any]] = None,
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
            lines.extend(["", "## 初筛相似企业候选（待验证）", ""])
            for item in similarity_matches[:5]:
                reasons = item.get("reasons") if isinstance(item.get("reasons"), list) else []
                reason_text = "；".join(str(reason).strip() for reason in reasons if str(reason).strip())
                lines.append(
                    f"- {str(item.get('enterprise_name') or '未知企业').strip()} | 相似度 {item.get('score')} | {reason_text or '存在多维特征重合'}"
                )
        schema_lines = (source_context or {}).get("schema_lines") if isinstance((source_context or {}).get("schema_lines"), list) else []
        target_hints = (source_context or {}).get("target_hints") if isinstance((source_context or {}).get("target_hints"), list) else []
        if schema_lines:
            lines.extend(["", "## 当前数据源字段", ""])
            for line in schema_lines[:4]:
                lines.append(f"- {line}")
        if target_hints:
            lines.extend(["", "## 目标约束", ""])
            for hint in target_hints[:5]:
                reason = str((hint or {}).get("reason") or "").strip()
                if reason:
                    lines.append(f"- {reason}")
        path.write_text("\n".join(lines), encoding="utf-8")
        try:
            return str(path.relative_to(self.workspace_base_dir / _safe_username(username) / "case_finding"))
        except Exception:
            return str(path)

    def list_items(
        self,
        username: str,
        limit: int = 30,
        query: str = "",
        conn: Optional[sqlite3.Connection] = None,
    ) -> List[Dict[str, Any]]:
        owns_conn = conn is None
        if conn is None:
            conn = self._connect(username)
        try:
            normalized_query = str(query or "").strip()
            sql = """
                SELECT
                    item.*,
                    (SELECT COUNT(*) FROM case_hypotheses hyp WHERE hyp.item_id = item.id) AS hypothesis_count,
                    (SELECT COUNT(*) FROM case_tasks task WHERE task.item_id = item.id) AS task_count
                FROM case_items item
            """
            params: List[Any] = []
            if normalized_query:
                sql += """
                    WHERE LOWER(item.title) LIKE ?
                       OR LOWER(item.summary) LIKE ?
                       OR LOWER(COALESCE(item.case_no, '')) LIKE ?
                       OR LOWER(COALESCE(item.source_id, '')) LIKE ?
                       OR LOWER(COALESCE(item.source_url, '')) LIKE ?
                       OR LOWER(COALESCE(item.payload_json, '')) LIKE ?
                       OR LOWER(COALESCE(item.analysis_json, '')) LIKE ?
                """
                like_value = f"%{normalized_query.lower()}%"
                params.extend([like_value, like_value, like_value, like_value, like_value, like_value, like_value])
            sql += " ORDER BY item.updated_at DESC LIMIT ?"
            params.append(int(limit))
            rows = conn.execute(sql, tuple(params)).fetchall()
            return [self._row_to_item(row) for row in rows]
        finally:
            if owns_conn:
                conn.close()

    def get_item_detail(self, username: str, item_id: str) -> Dict[str, Any]:
        with self._connect(username) as conn:
            row = conn.execute(
                """
                SELECT
                    item.*,
                    (SELECT COUNT(*) FROM case_hypotheses hyp WHERE hyp.item_id = item.id) AS hypothesis_count,
                    (SELECT COUNT(*) FROM case_tasks task WHERE task.item_id = item.id) AS task_count
                FROM case_items item
                WHERE item.id = ?
                LIMIT 1
                """,
                (item_id,),
            ).fetchone()
            if not row:
                raise KeyError(item_id)
            item = self._row_to_item(row)
            hypotheses = conn.execute(
                """
                SELECT *
                FROM case_hypotheses
                WHERE item_id = ?
                ORDER BY updated_at DESC, created_at DESC
                """,
                (item_id,),
            ).fetchall()
            tasks = conn.execute(
                """
                SELECT *
                FROM case_tasks
                WHERE item_id = ?
                ORDER BY
                    CASE status WHEN 'running' THEN 0 WHEN 'queued' THEN 1 WHEN 'draft' THEN 2 WHEN 'completed' THEN 3 ELSE 4 END,
                    priority DESC,
                    updated_at DESC
                """,
                (item_id,),
            ).fetchall()
        item["hypotheses"] = [dict(row) for row in hypotheses]
        item["tasks"] = [self._row_to_task(row) for row in tasks]
        return item

    def _find_connector(self, config: Dict[str, Any], connector_id: str) -> Dict[str, Any]:
        for connector in config.get("source_connectors", []):
            if isinstance(connector, dict) and str(connector.get("id") or "").strip() == connector_id:
                return connector
        raise KeyError(connector_id)

    def _update_connector_runtime_state(self, username: str, connector_id: str, patch: Dict[str, Any]) -> Dict[str, Any]:
        config = self.get_config(username)
        next_connectors: List[Dict[str, Any]] = []
        updated_connector: Dict[str, Any] = {}
        for connector in config.get("source_connectors", []):
            if not isinstance(connector, dict):
                continue
            if str(connector.get("id") or "").strip() == connector_id:
                updated_connector = {**connector, **patch}
                next_connectors.append(updated_connector)
            else:
                next_connectors.append(connector)
        if not updated_connector:
            raise KeyError(connector_id)
        config["source_connectors"] = next_connectors
        self.save_config(username, config)
        return updated_connector

    def _merge_connector_state(self, connector: Dict[str, Any], patch: Dict[str, Any]) -> Dict[str, Any]:
        merged = dict(connector)
        for key, value in patch.items():
            if key == "request_params":
                merged[key] = dict(value) if isinstance(value, dict) else {}
                continue
            if key == "request_body":
                merged[key] = dict(value) if isinstance(value, dict) else {}
                continue
            if key in {"query_fields", "display_fields"}:
                merged[key] = list(value) if isinstance(value, list) else []
                continue
            merged[key] = value
        return merged

    def _prepare_fetch_connector(
        self,
        username: str,
        connector_id: str,
        connector_override: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        config = self.get_config(username)
        connector = self._find_connector(config, connector_id)
        if str(connector.get("type") or "") != "fetch":
            raise ValueError("当前仅支持拉取型连接器")
        if isinstance(connector_override, dict) and connector_override:
            connector = self._merge_connector_state(connector, connector_override)
        if not str(connector.get("url") or "").strip():
            raise ValueError("请先配置远端接口地址")

        contract_patch = self._load_remote_connector_contract(connector)
        if contract_patch:
            if isinstance(connector_override, dict) and connector_override:
                connector = self._merge_connector_state(connector, contract_patch)
            else:
                connector = self._update_connector_runtime_state(username, connector_id, contract_patch)
        return connector

    def _request_remote_connector_payload(self, connector: Dict[str, Any]) -> Any:
        request_method = str(connector.get("request_method") or "GET").strip().upper() or "GET"
        headers = {"Accept": "application/json"}
        auth_mode = str(connector.get("auth_mode") or "none").strip().lower()
        auth_token = str(connector.get("auth_token") or "").strip()
        if auth_mode == "bearer" and auth_token:
            headers["Authorization"] = f"Bearer {auth_token}"
        elif auth_mode == "header" and auth_token:
            header_name = str(connector.get("auth_header_name") or "X-CaseFinding-Token").strip() or "X-CaseFinding-Token"
            headers[header_name] = auth_token

        request_params = _normalize_request_params(connector.get("request_params"))
        request_body = connector.get("request_body") if isinstance(connector.get("request_body"), dict) else None
        response = requests.request(
            request_method,
            str(connector.get("url") or "").strip(),
            headers=headers,
            params=request_params or None,
            json=request_body if request_method in {"POST", "PUT", "PATCH"} else None,
            timeout=(5, 30),
        )
        response.raise_for_status()
        return response.json()

    def _load_remote_connector_contract(self, connector: Dict[str, Any]) -> Dict[str, Any]:
        if str(connector.get("type") or "").strip().lower() != "fetch":
            return {}
        if not bool(connector.get("auto_apply_schema", True)):
            return {}
        profile = str(connector.get("remote_profile") or "").strip().lower()
        if profile != "customs-admin-cases-v1":
            return {}

        url = str(connector.get("url") or "").strip()
        if not url:
            return {}

        parsed = urlsplit(url)
        if not parsed.scheme or not parsed.netloc:
            return {}

        schema_url = f"{parsed.scheme}://{parsed.netloc}/api/integration/deepanalyze/schema"
        try:
            response = requests.get(schema_url, headers={"Accept": "application/json"}, timeout=(3, 10))
            response.raise_for_status()
            payload = response.json()
        except Exception:
            return {}

        if not isinstance(payload, dict):
            return {}
        preset = payload.get("connector_preset") if isinstance(payload.get("connector_preset"), dict) else {}
        source = preset if preset else payload

        patch: Dict[str, Any] = {}
        for key in ["item_path", "request_method", "pull_mode", "auth_mode", "auth_header_name", "remote_profile"]:
            value = source.get(key)
            if value not in (None, "", []):
                patch[key] = value

        for key in ["batch_size", "interval_minutes"]:
            value = source.get(key)
            if value in (None, ""):
                continue
            patch[key] = max(1, _safe_int(value, fallback=1))

        query_fields = _normalize_string_list(source.get("query_fields"), limit=20)
        if query_fields:
            patch["query_fields"] = query_fields
        display_fields = _normalize_string_list(source.get("display_fields"), limit=20)
        if display_fields:
            patch["display_fields"] = display_fields

        request_params = _normalize_request_params(source.get("request_params"))
        if request_params:
            current_params = _normalize_request_params(connector.get("request_params"))
            patch["request_params"] = {**request_params, **current_params}

        return patch

    def _resolve_remote_items(self, connector: Dict[str, Any], payload: Any) -> List[Dict[str, Any]]:
        current_payload = payload
        item_path_segments = _normalize_dot_path(connector.get("item_path") or "items")
        for segment in item_path_segments:
            if isinstance(current_payload, dict) and segment in current_payload:
                current_payload = current_payload.get(segment)
            else:
                current_payload = payload
                break

        if isinstance(current_payload, list):
            raw_items = current_payload
        elif isinstance(current_payload, dict) and isinstance(current_payload.get("items"), list):
            raw_items = current_payload.get("items", [])
        elif isinstance(current_payload, dict) and isinstance(current_payload.get("item"), dict):
            raw_items = [current_payload.get("item")]
        elif isinstance(current_payload, dict):
            raw_items = [current_payload]
        else:
            raw_items = []

        return [item for item in raw_items if isinstance(item, dict)]

    def _build_remote_item_envelope(self, connector: Dict[str, Any], raw_item: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        if not isinstance(raw_item, dict):
            return None

        if isinstance(raw_item.get("item"), dict):
            item_payload = raw_item.get("item")
            analysis_payload = raw_item.get("analysis") if isinstance(raw_item.get("analysis"), dict) else {}
        else:
            analysis_payload = raw_item.get("analysis") if isinstance(raw_item.get("analysis"), dict) else {}
            item_payload = {
                key: value
                for key, value in raw_item.items()
                if key not in {"analysis", "items", "item", "meta"}
            }
        if not isinstance(item_payload, dict) or not item_payload:
            return None
        item_payload = self._normalize_remote_item_payload(connector, item_payload)
        return {
            "source_id": str(raw_item.get("source_id") or connector.get("id") or "remote-fetch").strip() or "remote-fetch",
            "item": item_payload,
            "analysis": analysis_payload,
        }

    def _build_remote_preview_item(self, connector: Dict[str, Any], envelope: Dict[str, Any]) -> Dict[str, Any]:
        item_payload = envelope.get("item") if isinstance(envelope.get("item"), dict) else {}
        analysis_payload = envelope.get("analysis") if isinstance(envelope.get("analysis"), dict) else {}
        attachment_urls = [
            str(value).strip()
            for value in (item_payload.get("attachment_urls") if isinstance(item_payload.get("attachment_urls"), list) else [])
            if str(value).strip()
        ]
        quick_tags = _normalize_string_list(item_payload.get("quick_tags"), limit=12)
        content = _first_non_empty_text(
            item_payload.get("content"),
            item_payload.get("raw_text"),
            item_payload.get("illegal_fact"),
            item_payload.get("penalty_result"),
            item_payload.get("summary"),
        )
        digest = hashlib.sha1(_json_dumps(item_payload).encode("utf-8")).hexdigest()[:16]
        case_key = _first_non_empty_text(
            item_payload.get("case_id"),
            item_payload.get("case_no"),
            item_payload.get("id"),
            digest,
        )
        preview_key = re.sub(r"[^0-9a-zA-Z_-]+", "-", case_key).strip("-_") or "remote"
        preview_id = f"{preview_key}-{digest}"
        return {
            "id": preview_id,
            "source_id": str(envelope.get("source_id") or connector.get("id") or "remote-fetch").strip() or "remote-fetch",
            "title": _first_non_empty_text(
                item_payload.get("title"),
                item_payload.get("case_title"),
                item_payload.get("case_name"),
                item_payload.get("party_name"),
            ) or "未命名案件",
            "summary": _normalize_text_value(
                _first_non_empty_text(
                    item_payload.get("summary"),
                    item_payload.get("raw_text_excerpt"),
                    item_payload.get("illegal_fact"),
                    item_payload.get("penalty_result"),
                    content,
                ),
                limit=220,
            ),
            "content": content,
            "severity": max(1, min(_safe_int(item_payload.get("severity"), fallback=60), 100)),
            "case_no": _first_non_empty_text(item_payload.get("case_no"), item_payload.get("case_id"), item_payload.get("id")),
            "source_url": _first_non_empty_text(item_payload.get("source_url"), item_payload.get("url"), item_payload.get("detail_url")),
            "source_label": _first_non_empty_text(item_payload.get("source_label"), item_payload.get("source_system"), connector.get("name")),
            "case_type": _first_non_empty_text(item_payload.get("case_type")),
            "case_nature": _first_non_empty_text(item_payload.get("case_nature")),
            "customs_level1": _first_non_empty_text(item_payload.get("customs_level1")),
            "customs_level2": _first_non_empty_text(item_payload.get("customs_level2")),
            "publish_date": _first_non_empty_text(item_payload.get("publish_date"), item_payload.get("published_at")),
            "quick_tags": quick_tags,
            "attachment_count": max(len(attachment_urls), _safe_int(item_payload.get("attachment_count"), fallback=0)),
            "attachment_urls": attachment_urls,
            "analysis": analysis_payload,
            "item": item_payload,
        }

    def _extract_remote_items(self, connector: Dict[str, Any], payload: Any) -> List[Dict[str, Any]]:
        raw_items = self._resolve_remote_items(connector, payload)

        batch_size = max(1, _safe_int(connector.get("batch_size"), fallback=1))
        pull_mode = str(connector.get("pull_mode") or "single").strip().lower()
        limit = 1 if pull_mode == "single" else batch_size

        envelopes: List[Dict[str, Any]] = []
        for raw_item in raw_items:
            envelope = self._build_remote_item_envelope(connector, raw_item)
            if not envelope:
                continue
            envelopes.append(envelope)
            if len(envelopes) >= limit:
                break
        return envelopes

    def preview_connector(
        self,
        username: str,
        connector_id: str,
        connector_override: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        connector = self._prepare_fetch_connector(username, connector_id, connector_override=connector_override)
        payload = self._request_remote_connector_payload(connector)
        raw_items = self._resolve_remote_items(connector, payload)

        preview_items: List[Dict[str, Any]] = []
        tag_candidates: List[str] = []
        seen_preview_ids: Dict[str, int] = {}
        for raw_item in raw_items:
            envelope = self._build_remote_item_envelope(connector, raw_item)
            if not envelope:
                continue
            preview_item = self._build_remote_preview_item(connector, envelope)
            preview_id = str(preview_item.get("id") or "").strip()
            if preview_id:
                next_count = seen_preview_ids.get(preview_id, 0)
                if next_count:
                    preview_item["id"] = f"{preview_id}-{next_count + 1}"
                seen_preview_ids[preview_id] = next_count + 1
            preview_items.append(preview_item)
            tag_candidates.extend(preview_item.get("quick_tags") or [])

        payload_meta = payload if isinstance(payload, dict) else {}
        page_size = _safe_int(payload_meta.get("page_size"), fallback=len(preview_items) or 20)
        return {
            "connector": connector,
            "source": str(payload_meta.get("source") or connector.get("name") or connector_id).strip() or connector_id,
            "schema_version": str(payload_meta.get("schema_version") or connector.get("remote_profile") or "").strip(),
            "items": preview_items,
            "total": _safe_int(payload_meta.get("total"), fallback=len(preview_items)),
            "page": max(1, _safe_int(payload_meta.get("page"), fallback=1)),
            "page_size": max(1, page_size),
            "has_more": bool(payload_meta.get("has_more")) if payload_meta else False,
            "next_page": _safe_int(payload_meta.get("next_page"), fallback=0),
            "query_fields": _normalize_string_list(payload_meta.get("query_fields") or connector.get("query_fields"), limit=20),
            "display_fields": _normalize_string_list(payload_meta.get("display_fields") or connector.get("display_fields"), limit=20),
            "available_tags": _top_unique(tag_candidates, limit=24),
            "applied_filters": payload_meta.get("applied_filters") if isinstance(payload_meta.get("applied_filters"), dict) else _normalize_request_params(connector.get("request_params")),
        }

    def run_connector(
        self,
        username: str,
        connector_id: str,
        selected_database_sources: Optional[List[Dict[str, Any]]] = None,
        trigger: str = "manual",
    ) -> Dict[str, Any]:
        config = self.get_config(username)
        connector = self._find_connector(config, connector_id)
        if str(connector.get("type") or "") != "fetch":
            raise ValueError("当前仅支持手动执行拉取型连接器")

        try:
            connector = self._prepare_fetch_connector(username, connector_id)
            payload = self._request_remote_connector_payload(connector)
            envelopes = self._extract_remote_items(connector, payload)
            if not envelopes:
                raise ValueError("远端接口未返回可识别的案件数据")

            item_ids: List[str] = []
            generated_hypotheses = 0
            generated_tasks = 0
            for envelope in envelopes:
                result = self.ingest(
                    username,
                    {
                        **envelope,
                        "selected_database_sources": selected_database_sources or [],
                    },
                )
                item_id = str(result.get("item_id") or "").strip()
                if item_id:
                    item_ids.append(item_id)
                generated_hypotheses += int(result.get("generated_hypotheses") or 0)
                generated_tasks += int(result.get("generated_tasks") or 0)

            next_run_at = (
                datetime.now() + timedelta(minutes=max(1, _safe_int(connector.get("interval_minutes"), fallback=60)))
            ).isoformat(timespec="seconds")
            updated_connector = self._update_connector_runtime_state(
                username,
                connector_id,
                {
                    "last_status": "success",
                    "last_run_at": _now_iso(),
                    "last_message": f"已拉取 {len(item_ids)} 条案件",
                    "last_count": len(item_ids),
                    "next_run_at": next_run_at,
                },
            )
            return {
                "connector": updated_connector,
                "item_ids": item_ids,
                "ingested_count": len(item_ids),
                "generated_hypotheses": generated_hypotheses,
                "generated_tasks": generated_tasks,
                "overview": self.overview(username),
                "trigger": trigger,
            }
        except Exception as exc:
            updated_connector = self._update_connector_runtime_state(
                username,
                connector_id,
                {
                    "last_status": "error",
                    "last_run_at": _now_iso(),
                    "last_message": _truncate_text(str(exc).strip() or "远端拉取失败", limit=180),
                    "last_count": 0,
                },
            )
            raise ValueError(updated_connector.get("last_message") or "远端拉取失败")

    def _iter_case_finding_users(self) -> List[str]:
        users: List[str] = []
        if not self.config_base_dir.exists():
            return ["default"]
        for child in self.config_base_dir.iterdir():
            if not child.is_dir():
                continue
            if (child / "case_finding").exists():
                users.append(child.name)
        normalized_users = sorted({str(user or "").strip() for user in users if str(user or "").strip()})
        if "default" in normalized_users:
            normalized_users.remove("default")
        normalized_users.insert(0, "default")
        return normalized_users

    def _connector_scheduler_loop(self) -> None:
        while not self._scheduler_stop.wait(30):
            for username in self._iter_case_finding_users():
                try:
                    config = self.get_config(username)
                except Exception:
                    continue
                for connector in config.get("source_connectors", []):
                    if not isinstance(connector, dict):
                        continue
                    if str(connector.get("type") or "") != "fetch" or not bool(connector.get("enabled")):
                        continue
                    if not str(connector.get("url") or "").strip():
                        continue
                    interval_minutes = max(5, _safe_int(connector.get("interval_minutes"), fallback=60))
                    last_run_at = _parse_iso_timestamp(connector.get("last_run_at"))
                    if last_run_at and datetime.now() - last_run_at < timedelta(minutes=interval_minutes):
                        continue
                    try:
                        self.run_connector(username, str(connector.get("id") or "").strip(), trigger="scheduler")
                    except Exception:
                        continue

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
                    CASE task.status WHEN 'running' THEN 0 WHEN 'queued' THEN 1 WHEN 'draft' THEN 2 WHEN 'completed' THEN 3 ELSE 4 END,
                    task.priority DESC,
                    task.updated_at DESC
                LIMIT ?
                """,
                (int(limit),),
            ).fetchall()
            return [self._row_to_task(row) for row in rows]
        finally:
            if owns_conn:
                conn.close()

    def enqueue_task(self, username: str, task_id: str, session_id: str = "") -> Dict[str, Any]:
        normalized_session_id = str(session_id or "").strip()
        with self._connect(username) as conn:
            row = conn.execute("SELECT id, status, meta_json, output_path FROM case_tasks WHERE id = ?", (task_id,)).fetchone()
            if not row:
                raise KeyError(task_id)
            current_status = str(row["status"] or "").strip().lower()
            if current_status in {"queued", "running"}:
                raise ValueError("此案件任务已经在队列中，无需重复推入")
            task_meta = _json_loads(row["meta_json"], {}) if isinstance(row["meta_json"], str) else {}
            if not isinstance(task_meta, dict):
                task_meta = {}
            legacy_output_path = str(row["output_path"] or "").strip()
            if legacy_output_path and not str(task_meta.get("plan_output_path") or "").strip():
                task_meta["plan_output_path"] = legacy_output_path
            if normalized_session_id:
                task_meta["source_session_id"] = normalized_session_id
            task_meta.pop("automation_session_id", None)
            task_meta.pop("last_analysis_summary", None)
            task_meta.pop("last_analysis_output_path", None)
            task_meta.pop("last_analysis_run_id", None)
            task_meta.pop("last_analysis_warning", None)
            conn.execute(
                """
                UPDATE case_tasks
                SET status = 'queued',
                    stage = 'queued',
                    progress = 0,
                    progress_label = '已入队，待分析',
                    completed_flag = 0,
                    last_error = '',
                    result_summary = '',
                    report_title = '',
                    output_path = '',
                    delivery_dir = '',
                    artifacts_json = '[]',
                    meta_json = ?,
                    started_at = NULL,
                    completed_at = NULL,
                    updated_at = ?
                WHERE id = ?
                """,
                (_json_dumps(task_meta), _now_iso(), task_id),
            )
            conn.commit()
        try:
            # Opportunistic dispatch keeps enqueue responsive even if background polling is delayed.
            self._dispatch_queued_tasks(username, max_to_start=1)
        except Exception as exc:
            print(f"[CaseFindingQueue] enqueue dispatch failed for {username}/{task_id}: {exc}")
        return {"task_id": task_id, "status": "queued", "overview": self.overview(username)}

    def delete_task(self, username: str, task_id: str) -> Dict[str, Any]:
        with self._connect(username) as conn:
            row = conn.execute(
                "SELECT id, status FROM case_tasks WHERE id = ? LIMIT 1",
                (task_id,),
            ).fetchone()
            if not row:
                raise KeyError(task_id)
            status = str(row["status"] or "").strip().lower()
            if status == "running":
                raise ValueError("任务执行中，暂不可删除")
            conn.execute("DELETE FROM case_tasks WHERE id = ?", (task_id,))
            conn.commit()
        return {
            "task_id": task_id,
            "status": "deleted",
            "overview": self.overview(username),
        }

    def clear_completed_tasks(self, username: str) -> Dict[str, Any]:
        with self._connect(username) as conn:
            rows = conn.execute(
                """
                SELECT id
                FROM case_tasks
                WHERE status = 'completed' OR completed_flag = 1
                """
            ).fetchall()
            task_ids = [str(row["id"] or "").strip() for row in rows if str(row["id"] or "").strip()]
            if task_ids:
                conn.executemany("DELETE FROM case_tasks WHERE id = ?", [(task_id,) for task_id in task_ids])
                conn.commit()
        return {
            "removed_count": len(task_ids),
            "removed_task_ids": task_ids,
            "overview": self.overview(username),
        }

    def _row_to_task(self, row: sqlite3.Row) -> Dict[str, Any]:
        task = dict(row)
        task["report_formats"] = _json_loads(task.pop("report_formats_json", ""), [])
        task["artifacts"] = _json_loads(task.pop("artifacts_json", ""), [])
        task["meta"] = _json_loads(task.pop("meta_json", ""), {})
        task["completed_flag"] = bool(task.get("completed_flag"))
        try:
            task["progress"] = int(task.get("progress") or 0)
        except Exception:
            task["progress"] = 0
        return task

    def _update_task_fields(self, username: str, task_id: str, **fields: Any) -> None:
        if not fields:
            return
        normalized_fields: Dict[str, Any] = {}
        for key, value in fields.items():
            if isinstance(value, bool):
                normalized_fields[key] = int(value)
            elif isinstance(value, (list, dict)) and key.endswith("_json"):
                normalized_fields[key] = _json_dumps(value)
            else:
                normalized_fields[key] = value
        normalized_fields.setdefault("updated_at", _now_iso())
        assignments = ", ".join(f"{column} = ?" for column in normalized_fields.keys())
        params = [normalized_fields[column] for column in normalized_fields.keys()]
        params.append(task_id)
        with self._connect(username) as conn:
            conn.execute(f"UPDATE case_tasks SET {assignments} WHERE id = ?", tuple(params))
            conn.commit()

    def _load_task_execution_bundle(self, username: str, task_id: str) -> Dict[str, Any]:
        with self._connect(username) as conn:
            task_row = conn.execute(
                """
                SELECT task.*, item.title AS case_title, item.summary AS case_summary,
                       item.payload_json AS item_payload_json, item.analysis_json AS item_analysis_json,
                       item.similarity_json AS item_similarity_json, item.source_meta_json AS item_source_meta_json,
                       hyp.title AS hypothesis_title, hyp.rationale AS hypothesis_rationale
                FROM case_tasks task
                LEFT JOIN case_items item ON item.id = task.item_id
                LEFT JOIN case_hypotheses hyp ON hyp.id = task.hypothesis_id
                WHERE task.id = ?
                LIMIT 1
                """,
                (task_id,),
            ).fetchone()
            if not task_row:
                raise KeyError(task_id)
        task = self._row_to_task(task_row)
        return {
            "task": task,
            "item_payload": _json_loads(task.pop("item_payload_json", ""), {}),
            "item_analysis": _json_loads(task.pop("item_analysis_json", ""), {}),
            "item_similarity": _json_loads(task.pop("item_similarity_json", ""), {}),
            "item_source_meta": _json_loads(task.pop("item_source_meta_json", ""), {}),
            "case_title": str(task.get("case_title") or "").strip(),
            "case_summary": str(task.get("case_summary") or "").strip(),
            "hypothesis_title": str(task.get("hypothesis_title") or "").strip(),
            "hypothesis_rationale": str(task.get("hypothesis_rationale") or "").strip(),
        }

    def _requeue_stale_running_tasks(self, username: str) -> None:
        active_ids: Set[str] = set()
        with self._task_runner_lock:
            for thread_key, thread in list(self._active_task_threads.items()):
                if thread.is_alive():
                    if ":" in thread_key:
                        active_ids.add(thread_key.split(":", 1)[1])
                    continue
                self._active_task_threads.pop(thread_key, None)

        with self._connect(username) as conn:
            rows = conn.execute("SELECT id FROM case_tasks WHERE status = 'running'").fetchall()
            now = _now_iso()
            for row in rows:
                task_id = str(row[0] or "").strip()
                if not task_id or task_id in active_ids:
                    continue
                conn.execute(
                    """
                    UPDATE case_tasks
                    SET status = 'queued',
                        stage = 'queued',
                        progress_label = '任务执行中断后重新入队',
                        last_error = CASE
                            WHEN COALESCE(last_error, '') = '' THEN '任务执行中断，已重新入队'
                            ELSE last_error
                        END,
                        updated_at = ?
                    WHERE id = ?
                    """,
                    (now, task_id),
                )
            conn.commit()

    def _claim_queued_task_ids(self, username: str, limit: int) -> List[str]:
        if limit <= 0:
            return []
        now = _now_iso()
        with self._connect(username) as conn:
            rows = conn.execute(
                """
                SELECT id
                FROM case_tasks
                WHERE status = 'queued'
                ORDER BY priority DESC, updated_at ASC
                LIMIT ?
                """,
                (int(limit),),
            ).fetchall()
            task_ids = [str(row[0] or "").strip() for row in rows if str(row[0] or "").strip()]
            for task_id in task_ids:
                conn.execute(
                    """
                    UPDATE case_tasks
                    SET status = 'running',
                        stage = 'preparing',
                        progress = 5,
                        progress_label = '正在准备执行上下文',
                        started_at = COALESCE(started_at, ?),
                        completed_flag = 0,
                        last_error = '',
                        updated_at = ?
                    WHERE id = ?
                    """,
                    (now, now, task_id),
                )
            conn.commit()
        return task_ids

    def _count_running_tasks(self, username: str) -> int:
        with self._connect(username) as conn:
            row = conn.execute("SELECT COUNT(*) FROM case_tasks WHERE status = 'running'").fetchone()
        return int(row[0] or 0) if row else 0

    def _dispatch_queued_tasks(self, username: str, max_to_start: Optional[int] = None) -> int:
        config = self.get_config(username)
        queue_config = config.get("queue") if isinstance(config.get("queue"), dict) else {}
        if not bool(config.get("enabled")) or not bool(queue_config.get("enabled", True)):
            return 0

        self._requeue_stale_running_tasks(username)
        running_count = self._count_running_tasks(username)

        configured_concurrency = int(queue_config.get("concurrency") or 1)
        if str(config.get("execution_mode") or "background").strip().lower() == "foreground":
            configured_concurrency = 1
        available_slots = max(0, configured_concurrency - running_count)
        if max_to_start is not None:
            available_slots = min(available_slots, max(0, int(max_to_start)))
        if available_slots <= 0:
            return 0

        started = 0
        for task_id in self._claim_queued_task_ids(username, available_slots):
            thread_key = f"{_safe_username(username)}:{task_id}"
            worker = threading.Thread(
                target=self._execute_task_pipeline,
                args=(username, task_id),
                name=f"case-finding-task-{task_id}",
                daemon=True,
            )
            with self._task_runner_lock:
                self._active_task_threads[thread_key] = worker
            worker.start()
            started += 1
        return started

    def _task_queue_loop(self) -> None:
        while not self._task_runner_stop.wait(2):
            try:
                usernames = self._iter_case_finding_users()
            except Exception:
                print("[CaseFindingQueue] failed to enumerate users")
                continue
            for username in usernames:
                try:
                    self._dispatch_queued_tasks(username)
                except Exception as exc:
                    print(f"[CaseFindingQueue] queue loop error for {username}: {exc}")
                    continue

    def _build_task_analysis_session_id(self, task_id: str) -> str:
        safe_task_id = _safe_username(task_id)
        return f"case-finding-{safe_task_id}-{time_module.time_ns()}"

    def _resolve_task_session_id(self, task: Dict[str, Any], task_id: str) -> str:
        return self._build_task_analysis_session_id(task_id)

    def _resolve_task_plan_path(self, username: str, task: Dict[str, Any]) -> Optional[Path]:
        task_meta = task.get("meta") if isinstance(task.get("meta"), dict) else {}
        plan_output_path = str(task_meta.get("plan_output_path") or "").strip()
        legacy_output_path = str(task.get("output_path") or "").strip()
        output_path = plan_output_path or legacy_output_path
        if not output_path:
            return None
        candidate = Path(output_path)
        if not candidate.is_absolute():
            candidate = self._user_case_workspace(username) / output_path
        if candidate.exists() and candidate.is_file():
            return candidate
        return None

    def _extract_answer_from_analysis_text(self, text: str) -> str:
        normalized = str(text or "").strip()
        if not normalized:
            return ""
        match = re.search(r"<answer>([\s\S]*?)</answer>", normalized, flags=re.IGNORECASE)
        if match:
            return str(match.group(1) or "").strip()
        return normalized

    def _build_task_analysis_prompt(self, username: str, task_id: str, bundle: Dict[str, Any]) -> str:
        task = bundle.get("task") if isinstance(bundle.get("task"), dict) else {}
        meta = task.get("meta") if isinstance(task.get("meta"), dict) else {}
        item_payload = bundle.get("item_payload") if isinstance(bundle.get("item_payload"), dict) else {}
        item_analysis = bundle.get("item_analysis") if isinstance(bundle.get("item_analysis"), dict) else {}
        item_similarity = bundle.get("item_similarity") if isinstance(bundle.get("item_similarity"), dict) else {}
        source_meta = bundle.get("item_source_meta") if isinstance(bundle.get("item_source_meta"), dict) else {}
        source_context = source_meta.get("source_context") if isinstance(source_meta.get("source_context"), dict) else {}
        schema_lines = source_context.get("schema_lines") if isinstance(source_context.get("schema_lines"), list) else []
        similarity_matches = item_similarity.get("matches") if isinstance(item_similarity.get("matches"), list) else []
        risk_signals = _normalize_string_list(item_analysis.get("risk_signals"), limit=6)
        analysis_targets = _normalize_string_list(item_analysis.get("analysis_targets"), limit=6)
        analysis_plan_titles = _normalize_string_list(meta.get("analysis_plan_titles"), limit=12)
        analysis_plan_prompts = _normalize_string_list(meta.get("analysis_plan_prompts"), limit=12)
        analysis_prompt_draft = str(meta.get("analysis_prompt_draft") or "").strip()
        ingest_mode = str(meta.get("ingest_mode") or "individual").strip() or "individual"

        lines = [
            f"你正在执行自动化以案找案任务（task_id={task_id}）。",
            "请围绕以下案件线索完成深度分析，并给出结构化可执行结论。",
            "本轮必须视为新的单案分析事务：除当前 task_id 明确提供的案件线索、字段依据与待验证候选外，不得引用旧 task plan、旧 generated、旧 deliveries 或其他任务历史产物。",
            "",
            f"案件标题：{task.get('case_title') or item_payload.get('title') or '-'}",
            f"案件摘要：{task.get('case_summary') or item_payload.get('summary') or '-'}",
            f"任务主题：{task.get('title') or '-'}",
            f"核查目标：{task.get('objective') or '-'}",
            f"核查方向：{task.get('target') or '-'}",
            f"优先级：{task.get('priority') or '-'}",
        ]
        if analysis_targets:
            lines.append(f"建议方向：{'、'.join(analysis_targets)}")
        if risk_signals:
            lines.append(f"风险信号：{'；'.join(risk_signals[:3])}")

        if analysis_plan_titles or analysis_plan_prompts:
            lines.extend(["", f"用户确认的分析方案（{ '批量共用方案' if ingest_mode == 'batch' else '逐案方案' }）："])
            plan_count = max(len(analysis_plan_titles), len(analysis_plan_prompts))
            for index in range(plan_count):
                title = analysis_plan_titles[index] if index < len(analysis_plan_titles) else f"方案 {index + 1}"
                prompt = analysis_plan_prompts[index] if index < len(analysis_plan_prompts) else ""
                lines.append(f"{index + 1}. {title}{f'：{prompt}' if prompt else ''}")

        if analysis_prompt_draft:
            lines.extend([
                "",
                "用户确认的任务 Prompt 草稿：",
                analysis_prompt_draft,
                "",
                "执行要求：当默认模板与上述用户确认 Prompt 草稿不一致时，以用户确认内容为准，但仍需严格基于当前任务的数据源与证据生成结论。",
            ])

        if schema_lines:
            lines.extend(["", "可用数据源字段（节选）："])
            for line in schema_lines[:8]:
                lines.append(f"- {line}")

        if similarity_matches:
            lines.extend(["", "相似企业候选（Top）："])
            for match in similarity_matches[:6]:
                name = str(match.get("enterprise_name") or "未知企业").strip() or "未知企业"
                score = int(round(float(match.get("score") or 0)))
                reasons = _normalize_string_list(match.get("reasons"), limit=3)
                lines.append(f"- {name}｜相似度 {score}｜{'；'.join(reasons) or '多维特征重合'}")

        lines.extend([
            "",
            "输出要求：",
            "1. 给出分析过程中的关键发现与证据链；",
            "2. 输出可执行的核查清单（字段、过滤条件、时间窗、判定阈值）；",
            "3. 列出风险结论与处置建议；",
            "4. 最终用 <Answer>...</Answer> 包裹结论。",
        ])
        return "\n".join(lines).strip()

    def _run_task_analysis_session(self, username: str, task_id: str, config: Dict[str, Any]) -> Dict[str, Any]:
        bundle = self._load_task_execution_bundle(username, task_id)
        task = bundle.get("task") if isinstance(bundle.get("task"), dict) else {}
        meta = task.get("meta") if isinstance(task.get("meta"), dict) else {}
        session_id = self._resolve_task_session_id(task, task_id)
        self._clear_analysis_workspace(username, session_id)
        selected_database_sources = _normalize_selected_database_sources(meta.get("selected_database_sources"))
        prompt = self._build_task_analysis_prompt(username, task_id, bundle)
        request_payload = {
            "messages": [{"role": "user", "content": prompt}],
            "workspace": [],
            "session_id": session_id,
            "username": username,
            "strategy": "default",
            "analysis_mode": "deep",
            "temperature": 0.0,
            "report_types": ["md"],
            "selected_database_sources": selected_database_sources,
            "source_selection_explicit": bool(selected_database_sources),
        }
        saved_model_provider = self._load_saved_analysis_model_provider(username)
        if saved_model_provider:
            request_payload["model_provider"] = saved_model_provider

        response = requests.post(
            CASE_FINDING_CHAT_COMPLETIONS_URL,
            json=request_payload,
            timeout=(10, 1800),
            stream=True,
        )
        response.raise_for_status()

        chunks: List[str] = []
        char_count = 0
        next_progress_char = 2400
        queue_config = config.get("queue") if isinstance(config.get("queue"), dict) else {}
        configured_timeout = queue_config.get("analysis_timeout_seconds")
        try:
            timeout_seconds = int(
                configured_timeout
                if configured_timeout not in {None, ""}
                else (os.environ.get("CASE_FINDING_ANALYSIS_MAX_SECONDS", "420") or 420)
            )
        except Exception:
            timeout_seconds = int(os.environ.get("CASE_FINDING_ANALYSIS_MAX_SECONDS", "420") or 420)
        max_seconds = max(60, min(1800, timeout_seconds))
        started_at = time_module.monotonic()
        analysis_timeout_triggered = False
        for raw_line in response.iter_lines(decode_unicode=True):
            if time_module.monotonic() - started_at > max_seconds:
                analysis_timeout_triggered = True
                break
            line = str(raw_line or "").strip()
            if not line:
                continue
            try:
                payload = json.loads(line)
            except Exception:
                continue
            choices = payload.get("choices") if isinstance(payload, dict) else None
            first_choice = choices[0] if isinstance(choices, list) and choices else {}
            delta = first_choice.get("delta") if isinstance(first_choice, dict) else {}
            content = str(delta.get("content") or "") if isinstance(delta, dict) else ""
            if not content:
                continue
            chunks.append(content)
            char_count += len(content)
            if char_count >= next_progress_char:
                progress = max(18, min(68, 18 + char_count // 1800))
                self._update_task_fields(
                    username,
                    task_id,
                    stage="analyzing",
                    progress=progress,
                    progress_label="自动分析进行中",
                )
                next_progress_char += 2400
        response.close()

        analysis_text = "".join(chunks).strip()
        timeout_warning = f"自动分析达到时限 {max_seconds}s，已使用阶段性结果继续导出" if analysis_timeout_triggered else ""
        if not analysis_text:
            if timeout_warning:
                analysis_text = f"<Answer>{timeout_warning}</Answer>"
            else:
                raise ValueError("自动分析未返回有效结果")

        answer_text = self._extract_answer_from_analysis_text(analysis_text)
        analysis_summary = answer_text[:3000] if answer_text else analysis_text[:3000]
        runtime_dir = self._task_runtime_dir(username, task_id)
        analysis_output_path = runtime_dir / "analysis_output.md"
        analysis_output_path.write_text(analysis_text, encoding="utf-8")

        analysis_warning = timeout_warning
        analysis_run_id = ""
        history_api = CASE_FINDING_CHAT_COMPLETIONS_URL.rsplit("/chat/completions", 1)[0] + "/api/analysis/history"
        try:
            history_response = requests.get(
                history_api,
                params={"username": username, "limit": 20},
                timeout=20,
            )
            if history_response.ok:
                history_payload = history_response.json()
                runs = history_payload.get("runs") if isinstance(history_payload, dict) else []
                if isinstance(runs, list):
                    matched = [
                        run for run in runs
                        if isinstance(run, dict) and str(run.get("session_id") or "").strip() == session_id
                    ]
                    if matched:
                        latest = matched[0]
                        analysis_run_id = str(latest.get("run_id") or "")
                        latest_status = str(latest.get("status") or "").strip().lower()
                        latest_message = str(latest.get("last_message") or "").strip()
                        if latest_status in {"failed", "warning"}:
                            analysis_warning = latest_message or analysis_warning or f"分析运行状态：{latest_status}"
        except Exception:
            pass

        return {
            "session_id": session_id,
            "analysis_text": analysis_text,
            "analysis_summary": analysis_summary,
            "analysis_output_path": str(analysis_output_path),
            "analysis_prompt": prompt,
            "analysis_warning": analysis_warning,
            "analysis_run_id": analysis_run_id,
        }

    def _clear_analysis_workspace(self, username: str, session_id: str) -> bool:
        normalized_session_id = _safe_username(session_id)
        if not normalized_session_id:
            return False
        workspace_dir = self.workspace_base_dir / _safe_username(username) / normalized_session_id
        if not workspace_dir.exists() or not workspace_dir.is_dir():
            return False
        for child in workspace_dir.iterdir():
            try:
                if child.is_dir():
                    shutil.rmtree(child, ignore_errors=True)
                else:
                    child.unlink(missing_ok=True)
            except Exception:
                continue
        return True

    def _load_saved_analysis_model_provider(self, username: str) -> Dict[str, Any]:
        path = self._user_settings_path(username, "model_providers.json")
        if not path.exists():
            return {}
        try:
            payload = json.loads(path.read_text(encoding="utf-8"))
        except Exception:
            return {}
        if not isinstance(payload, dict):
            return {}

        roles = payload.get("roles") if isinstance(payload.get("roles"), dict) else {}
        analysis_role = roles.get("analysis") if isinstance(roles.get("analysis"), dict) else {}
        providers = analysis_role.get("providers") if isinstance(analysis_role.get("providers"), list) else payload.get("providers")
        selected_id = str(analysis_role.get("selected_id") or payload.get("selected_id") or "").strip()
        providers = providers if isinstance(providers, list) else []

        if selected_id:
            for provider in providers:
                if isinstance(provider, dict) and str(provider.get("id") or "").strip() == selected_id:
                    return dict(provider)
        for provider in providers:
            if isinstance(provider, dict):
                return dict(provider)
        return {}

    def _build_task_report_markdown(
        self,
        task: Dict[str, Any],
        item_payload: Dict[str, Any],
        item_analysis: Dict[str, Any],
        item_similarity: Dict[str, Any],
        item_source_meta: Dict[str, Any],
        hypothesis_title: str,
        hypothesis_rationale: str,
        report_title: str,
        analysis_summary: str = "",
    ) -> str:
        source_context = item_source_meta.get("source_context") if isinstance(item_source_meta.get("source_context"), dict) else {}
        schema_lines = source_context.get("schema_lines") if isinstance(source_context.get("schema_lines"), list) else []
        target_hints = source_context.get("target_hints") if isinstance(source_context.get("target_hints"), list) else []
        similarity_matches = item_similarity.get("matches") if isinstance(item_similarity.get("matches"), list) else []
        quick_tags = _normalize_string_list(item_payload.get("quick_tags"), limit=8)
        risk_signals = _normalize_string_list(item_analysis.get("risk_signals"), limit=6)
        reference_case_title = str(task.get("case_title") or item_payload.get("title") or "未命名案件").strip() or "未命名案件"
        reference_case_summary = str(task.get("case_summary") or item_payload.get("summary") or "").strip()
        reference_case_no = str(item_payload.get("case_no") or item_payload.get("case_id") or "").strip()
        reference_case_source = str(item_payload.get("source_label") or item_payload.get("source") or "").strip()
        reference_case_severity = str(item_payload.get("severity") or item_analysis.get("severity") or "").strip()

        lines = [
            f"# {report_title}",
            "",
            f"- 生成时间：{_now_iso()}",
            f"- 任务编号：{task.get('id')}",
            f"- 任务主题：{task.get('title')}",
            f"- 分析目标：{task.get('objective')}",
            f"- 当前状态：{task.get('status')}",
            f"- 优先级：{task.get('priority')}",
            "",
            "## 原始参考案件",
            "",
            f"本报告由原始参考案件“{reference_case_title}”触发生成，后续核查目标、相似主体召回和交付报告均应回溯到该案件事实。该关联用于说明本次以案找案任务的来源、边界和证据回溯关系。",
            "",
            f"- 参考案件：{reference_case_title}",
            f"- 案件号：{reference_case_no or '-'}",
            f"- 来源系统：{reference_case_source or '-'}",
            f"- 严重度：{reference_case_severity or '-'}",
            f"- 案件摘要：{reference_case_summary or '-'}",
            "",
            "## 案件背景",
            "",
            f"- 线索标题：{reference_case_title}",
            f"- 摘要：{reference_case_summary or '-'}",
            f"- 案件号：{reference_case_no or '-'}",
            f"- 来源系统：{reference_case_source or '-'}",
            f"- 严重度：{reference_case_severity or '-'}",
        ]
        if quick_tags:
            lines.append(f"- 快速标签：{'、'.join(quick_tags)}")
        if item_payload.get("source_url"):
            lines.append(f"- 来源链接：{item_payload.get('source_url')}")

        lines.extend([
            "",
            "## 任务研判",
            "",
            f"- 核查方向：{task.get('target')}",
            f"- 假设标题：{hypothesis_title or '-'}",
            f"- 假设依据：{hypothesis_rationale or '-'}",
        ])

        analysis_focus = str(item_analysis.get("analysis_focus") or "").strip()
        if analysis_focus:
            lines.append(f"- 分析聚焦：{analysis_focus}")
        if risk_signals:
            lines.append(f"- 风险提示：{'；'.join(risk_signals[:3])}")

        if analysis_summary:
            lines.extend([
                "",
                "## 自动分析要点",
                "",
                analysis_summary.strip(),
            ])

        if schema_lines:
            lines.extend(["", "## 数据字段依据", ""])
            for line in schema_lines[:6]:
                lines.append(f"- {line}")

        if target_hints:
            lines.extend(["", "## 可落地核查提示", ""])
            for hint in target_hints[:5]:
                reason = str((hint or {}).get("reason") or "").strip()
                if reason:
                    lines.append(f"- {reason}")

        if similarity_matches:
            lines.extend(["", "## 初筛相似企业候选（待验证）", ""])
            for match in similarity_matches[:5]:
                name = str(match.get("enterprise_name") or "未知企业").strip() or "未知企业"
                score = int(round(float(match.get("score") or 0)))
                reasons = _normalize_string_list(match.get("reasons"), limit=4)
                lines.append(f"- {name}｜相似度 {score}｜{'；'.join(reasons) or '存在多维特征重合'}")

        lines.extend([
            "",
            "## 建议动作",
            "",
            "- 按当前任务目标补充查询条件、时间窗口和证据链说明。",
            "- 如需转入主分析流程，可直接采用本任务主题与目标继续深挖。",
            "- 完成导出后，可按配置选择单独保存报告或完整项目快照。",
        ])
        return "\n".join(lines).strip() + "\n"

    def _generate_xlsx_report(
        self,
        output_path: Path,
        task: Dict[str, Any],
        item_payload: Dict[str, Any],
        item_analysis: Dict[str, Any],
        item_similarity: Dict[str, Any],
    ) -> bool:
        try:
            import pandas as pd
        except Exception:
            return False

        similarity_rows = []
        for match in item_similarity.get("matches") if isinstance(item_similarity.get("matches"), list) else []:
            similarity_rows.append(
                {
                    "enterprise_name": match.get("enterprise_name"),
                    "score": match.get("score"),
                    "reasons": "；".join(_normalize_string_list(match.get("reasons"), limit=4)),
                }
            )

        with pd.ExcelWriter(output_path) as writer:
            pd.DataFrame([
                {
                    "task_id": task.get("id"),
                    "task_title": task.get("title"),
                    "case_title": task.get("case_title"),
                    "target": task.get("target"),
                    "objective": task.get("objective"),
                    "priority": task.get("priority"),
                    "analysis_focus": item_analysis.get("analysis_focus"),
                }
            ]).to_excel(writer, sheet_name="task_summary", index=False)
            pd.DataFrame([
                {
                    "title": item_payload.get("title"),
                    "summary": item_payload.get("summary"),
                    "case_no": item_payload.get("case_no") or item_payload.get("case_id"),
                    "source": item_payload.get("source_label") or item_payload.get("source"),
                    "severity": item_payload.get("severity"),
                }
            ]).to_excel(writer, sheet_name="case_item", index=False)
            pd.DataFrame(similarity_rows or [{"enterprise_name": "", "score": "", "reasons": ""}]).to_excel(writer, sheet_name="similarity", index=False)
        return True

    def _copy_task_plan_if_needed(self, username: str, task: Dict[str, Any], project_dir: Path) -> None:
        source_path = self._resolve_task_plan_path(username, task)
        if not source_path:
            return
        if not source_path.exists() or not source_path.is_file():
            return
        target_path = project_dir / source_path.name
        shutil.copy2(source_path, target_path)

    def _export_task_deliverables(
        self,
        username: str,
        task_id: str,
        config: Dict[str, Any],
        analysis_summary: str = "",
    ) -> Dict[str, Any]:
        bundle = self._load_task_execution_bundle(username, task_id)
        task = bundle["task"]
        item_payload = bundle["item_payload"] if isinstance(bundle["item_payload"], dict) else {}
        item_analysis = bundle["item_analysis"] if isinstance(bundle["item_analysis"], dict) else {}
        item_similarity = bundle["item_similarity"] if isinstance(bundle["item_similarity"], dict) else {}
        item_source_meta = bundle["item_source_meta"] if isinstance(bundle["item_source_meta"], dict) else {}

        task_subject = task.get("title") or task.get("case_title") or item_payload.get("title") or task_id
        base_name = _timestamped_task_basename(task_subject)
        report_title = str(task.get("report_title") or f"{task_subject}任务报告").strip() or f"{task_subject}任务报告"
        runtime_dir = self._task_runtime_dir(username, task_id)
        delivery_dir = self._task_delivery_dir(username, config, task_id)
        report_formats = _normalize_report_formats(task.get("report_formats") or config.get("outputs", {}).get("report_formats"))
        save_mode = str(task.get("delivery_mode") or config.get("outputs", {}).get("save_mode") or "report_only")
        package_mode = str(task.get("package_mode") or config.get("outputs", {}).get("package_mode") or "separate")

        markdown_text = self._build_task_report_markdown(
            task,
            item_payload,
            item_analysis,
            item_similarity,
            item_source_meta,
            bundle.get("hypothesis_title", ""),
            bundle.get("hypothesis_rationale", ""),
            report_title,
            analysis_summary=analysis_summary,
        )

        report_artifacts: List[Dict[str, Any]] = []
        failures: List[str] = []
        report_output_dir = runtime_dir / "reports"
        report_output_dir.mkdir(parents=True, exist_ok=True)

        try:
            from .agent_utils import generate_report_docx, generate_report_pdf, generate_report_pptx
        except Exception:
            from agent_utils import generate_report_docx, generate_report_pdf, generate_report_pptx  # type: ignore

        for report_format in report_formats:
            report_path = report_output_dir / f"{base_name}.{report_format}"
            success = False
            try:
                if report_format == "md":
                    report_path.write_text(markdown_text, encoding="utf-8")
                    success = True
                elif report_format == "pdf":
                    success = bool(generate_report_pdf(markdown_text, str(report_path), title=report_title))
                elif report_format == "docx":
                    success = bool(generate_report_docx(markdown_text, str(report_path), title=report_title))
                elif report_format == "pptx":
                    success = bool(generate_report_pptx(markdown_text, str(report_path), title=report_title))
                elif report_format == "xlsx":
                    success = self._generate_xlsx_report(report_path, task, item_payload, item_analysis, item_similarity)
            except Exception as exc:
                failures.append(f"{report_format}: {exc}")
                success = False
            if not success:
                failures.append(f"{report_format}: 导出失败")
                continue
            report_artifacts.append(
                {
                    "kind": "report",
                    "format": report_format,
                    "path": str(report_path),
                    "display_path": self._display_path(username, report_path),
                    "size": report_path.stat().st_size if report_path.exists() else 0,
                }
            )

        project_dir: Optional[Path] = None
        project_artifact: Optional[Dict[str, Any]] = None
        if save_mode in {"project_only", "report_and_project"}:
            project_dir = runtime_dir / f"{base_name}_project"
            project_dir.mkdir(parents=True, exist_ok=True)
            (project_dir / "manifest.json").write_text(
                _json_dumps(
                    {
                        "generated_at": _now_iso(),
                        "task": task,
                        "item_payload": item_payload,
                        "item_analysis": item_analysis,
                        "item_similarity": item_similarity,
                    }
                ),
                encoding="utf-8",
            )
            (project_dir / "report.md").write_text(markdown_text, encoding="utf-8")
            self._copy_task_plan_if_needed(username, task, project_dir)
            for artifact in report_artifacts:
                artifact_path = Path(str(artifact.get("path") or ""))
                if artifact_path.exists() and artifact_path.is_file():
                    shutil.copy2(artifact_path, project_dir / artifact_path.name)
            project_artifact = {
                "kind": "project",
                "format": "dir",
                "path": str(project_dir),
                "display_path": self._display_path(username, project_dir),
            }

        delivered_artifacts: List[Dict[str, Any]] = []
        if package_mode == "zip":
            bundle_dir = runtime_dir / f"{base_name}_bundle"
            bundle_dir.mkdir(parents=True, exist_ok=True)
            if save_mode in {"report_only", "report_and_project"}:
                for artifact in report_artifacts:
                    artifact_path = Path(str(artifact.get("path") or ""))
                    if artifact_path.exists() and artifact_path.is_file():
                        shutil.copy2(artifact_path, bundle_dir / artifact_path.name)
            if project_dir and project_dir.exists():
                shutil.copytree(project_dir, bundle_dir / project_dir.name, dirs_exist_ok=True)
            zip_path = delivery_dir / f"{base_name}.zip"
            with zipfile.ZipFile(zip_path, "w", compression=zipfile.ZIP_DEFLATED) as archive:
                for root, _dirs, files in os.walk(bundle_dir):
                    for filename in files:
                        file_path = Path(root) / filename
                        archive.write(file_path, file_path.relative_to(bundle_dir))
            delivered_artifacts.append(
                {
                    "kind": "bundle",
                    "format": "zip",
                    "path": str(zip_path),
                    "display_path": self._display_path(username, zip_path),
                    "size": zip_path.stat().st_size if zip_path.exists() else 0,
                }
            )
        else:
            if save_mode in {"report_only", "report_and_project"}:
                for artifact in report_artifacts:
                    artifact_path = Path(str(artifact.get("path") or ""))
                    if not artifact_path.exists() or not artifact_path.is_file():
                        continue
                    final_path = delivery_dir / artifact_path.name
                    shutil.copy2(artifact_path, final_path)
                    delivered_artifacts.append(
                        {
                            **artifact,
                            "path": str(final_path),
                            "display_path": self._display_path(username, final_path),
                            "size": final_path.stat().st_size if final_path.exists() else 0,
                        }
                    )
            if project_dir and project_artifact:
                final_project_dir = delivery_dir / project_dir.name
                shutil.copytree(project_dir, final_project_dir, dirs_exist_ok=True)
                delivered_artifacts.append(
                    {
                        **project_artifact,
                        "path": str(final_project_dir),
                        "display_path": self._display_path(username, final_project_dir),
                    }
                )

        cleanup_mode = str(task.get("cleanup_mode") or config.get("outputs", {}).get("cleanup_mode") or "runtime_only")
        if cleanup_mode in {"runtime_only", "runtime_and_workspace_outputs"} and runtime_dir.exists():
            shutil.rmtree(runtime_dir, ignore_errors=True)
        if cleanup_mode == "runtime_and_workspace_outputs":
            plan_path = self._resolve_task_plan_path(username, task)
            if plan_path:
                if plan_path.exists() and plan_path.is_file():
                    try:
                        plan_path.unlink()
                    except Exception:
                        pass

        primary_output_path = ""
        for artifact in delivered_artifacts:
            candidate_path = str(artifact.get("display_path") or artifact.get("path") or "").strip()
            if candidate_path:
                primary_output_path = candidate_path
                break

        return {
            "base_name": base_name,
            "report_title": report_title,
            "artifacts": delivered_artifacts,
            "failures": failures,
            "primary_output_path": primary_output_path,
            "delivery_dir": self._display_path(username, delivery_dir),
        }

    def _execute_task_pipeline(self, username: str, task_id: str) -> None:
        thread_key = f"{_safe_username(username)}:{task_id}"
        try:
            config = self.get_config(username)
            self._update_task_fields(
                username,
                task_id,
                status="running",
                stage="analyzing",
                progress=8,
                progress_label="已启动自动分析任务",
            )
            analysis_warning = ""
            try:
                analysis_result = self._run_task_analysis_session(username, task_id, config)
                analysis_warning = str(analysis_result.get("analysis_warning") or "").strip()
            except Exception as analysis_exc:
                analysis_result = {
                    "session_id": "",
                    "analysis_text": "",
                    "analysis_summary": "",
                    "analysis_output_path": "",
                    "analysis_prompt": "",
                    "analysis_warning": str(analysis_exc),
                    "analysis_run_id": "",
                }
                analysis_warning = f"自动分析阶段失败，已降级为模板导出：{analysis_exc}"
                self._update_task_fields(
                    username,
                    task_id,
                    status="running",
                    stage="analyzing",
                    progress=18,
                    progress_label="自动分析失败，正在降级导出",
                    last_error=str(analysis_warning)[:260],
                )
            analysis_summary = str(analysis_result.get("analysis_summary") or "").strip()

            self._update_task_fields(
                username,
                task_id,
                status="running",
                stage="exporting",
                progress=72,
                progress_label="分析完成，正在生成报告与项目快照",
            )

            result = self._export_task_deliverables(
                username,
                task_id,
                config,
                analysis_summary=analysis_summary,
            )
            failures = result.get("failures") if isinstance(result.get("failures"), list) else []
            delivered_artifacts = result.get("artifacts") if isinstance(result.get("artifacts"), list) else []
            task_bundle = self._load_task_execution_bundle(username, task_id)
            task_meta = task_bundle.get("task", {}).get("meta") if isinstance(task_bundle.get("task"), dict) else {}
            if not isinstance(task_meta, dict):
                task_meta = {}
            task_meta["automation_session_id"] = str(analysis_result.get("session_id") or task_meta.get("automation_session_id") or "")
            task_meta["last_analysis_summary"] = analysis_summary[:1200]
            task_meta["last_analysis_output_path"] = str(analysis_result.get("analysis_output_path") or "")
            task_meta["last_analysis_run_id"] = str(analysis_result.get("analysis_run_id") or "")
            task_meta["last_analysis_warning"] = analysis_warning[:240] if analysis_warning else ""

            clear_enabled = bool(config.get("outputs", {}).get("clear_analysis_on_completion", False))
            cleanup_note = ""
            if clear_enabled and delivered_artifacts:
                cleared = self._clear_analysis_workspace(username, str(analysis_result.get("session_id") or ""))
                if cleared:
                    cleanup_note = "；并已按行动设置清空分析工作区"

            summary = f"已生成 {len(delivered_artifacts)} 个交付物{cleanup_note}"
            if analysis_warning:
                summary = f"{summary}；分析阶段告警：{analysis_warning[:120]}"
            if failures:
                summary = f"{summary}，其中 {len(failures)} 项导出失败"
            self._update_task_fields(
                username,
                task_id,
                status="completed" if delivered_artifacts else "failed",
                stage="completed" if delivered_artifacts else "failed",
                progress=100 if delivered_artifacts else 0,
                progress_label="任务已完成" if delivered_artifacts else "任务执行失败",
                completed_at=_now_iso(),
                completed_flag=bool(delivered_artifacts),
                last_error="；".join([str(item) for item in failures[:4]] + ([analysis_warning[:180]] if analysis_warning else [])),
                report_title=result.get("report_title") or "",
                output_path=result.get("primary_output_path") or "",
                delivery_dir=result.get("delivery_dir") or "",
                artifacts_json=delivered_artifacts,
                result_summary=summary,
                meta_json=task_meta,
            )
        except Exception as exc:
            self._update_task_fields(
                username,
                task_id,
                status="failed",
                stage="failed",
                progress=0,
                progress_label="任务执行失败",
                completed_flag=False,
                completed_at=_now_iso(),
                last_error=str(exc)[:300],
                result_summary="任务执行失败",
            )
        finally:
            with self._task_runner_lock:
                self._active_task_threads.pop(thread_key, None)

    def _row_to_item(self, row: sqlite3.Row) -> Dict[str, Any]:
        item = dict(row)
        item["payload"] = _json_loads(item.pop("payload_json", ""), {})
        item["entities"] = _json_loads(item.pop("entities_json", ""), {})
        item["analysis"] = _json_loads(item.pop("analysis_json", ""), {})
        item["similarity"] = _json_loads(item.pop("similarity_json", ""), {})
        item["source_meta"] = _json_loads(item.pop("source_meta_json", ""), {})
        payload = item.get("payload") if isinstance(item.get("payload"), dict) else {}
        item["case_type"] = _normalize_text_value(payload.get("case_type"), limit=120)
        item["case_nature"] = _normalize_text_value(payload.get("case_nature"), limit=120)
        item["customs_level1"] = _normalize_text_value(payload.get("customs_level1"), limit=80)
        item["customs_level2"] = _normalize_text_value(payload.get("customs_level2"), limit=80)
        item["publish_date"] = _normalize_text_value(payload.get("publish_date") or payload.get("published_at"), limit=40)
        item["source_label"] = _normalize_text_value(payload.get("source_label"), limit=120)
        item["quick_tags"] = _normalize_string_list(payload.get("quick_tags"), limit=10)
        attachment_urls = payload.get("attachment_urls") if isinstance(payload.get("attachment_urls"), list) else []
        item["attachment_count"] = len([value for value in attachment_urls if str(value).strip()])
        return item