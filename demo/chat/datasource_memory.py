"""数据源记忆（Data Source Memory）

把用户在分析对话中对齐过的「业务口径 / 指标定义」结构化地绑定到数据源（而非会话或
聊天历史）。下次同一账号在同一数据源上提问时，在 plan 阶段自动加载这些口径，免去重复
解释，实现「教一次，下次 AI 自己就记得」。

设计要点（对应方法论）：
- 绑定对象是数据源 source_id，不是会话 / 用户的聊天记录。
- 存的是「算法 + 业务定义 + 状态」，不是对话，也不是会过期的答案数字。
- 任务结束提取待审核候选（harvest），plan 阶段只加载已生效口径。
- 同名多口径（如销售口径 / 财务口径）并列保留，提示 Agent 并列计算并交叉校验。

本模块为纯逻辑 + 本地 JSON 持久化，无任何服务副作用，兼容 Python 3.9。
"""

from __future__ import annotations

import json
import os
import re
import time
import uuid
from typing import Any, Callable, Dict, List, Optional, Tuple

DATASOURCE_MEMORY_FILENAME = "datasource_memory.json"
MEMORY_SCHEMA_VERSION = 1

VALID_RULE_KINDS = ("metric", "caliber", "glossary", "filter", "join", "note")
VALID_RULE_STATUS = ("ACTIVE", "INACTIVE")

_MAX_RULES_PER_SOURCE = 60
_MAX_TERM_LEN = 48
_MAX_DEFINITION_LEN = 400
_MIN_DEFINITION_LEN = 6

_AGG_PATTERN = re.compile(
    r"(?:count\s+distinct|sum|count|avg|average|max|min|median|distinct)\s*\(",
    re.IGNORECASE,
)


def _now_iso() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%S", time.gmtime()) + "Z"


def _new_rule_id() -> str:
    return "dsm_" + uuid.uuid4().hex[:12]


def _clean_text(value: Any, limit: int = 400) -> str:
    text = str(value or "").strip()
    text = re.sub(r"\s+", " ", text)
    if len(text) > limit:
        text = text[:limit].rstrip()
    return text


def _normalize_key(value: str) -> str:
    return re.sub(r"\s+", "", str(value or "")).strip().lower()


def _normalize_string_list(value: Any, limit: int = 8) -> List[str]:
    if value is None:
        return []
    if isinstance(value, str):
        items = re.split(r"[、,;；/|]", value)
    elif isinstance(value, (list, tuple)):
        items = [str(item) for item in value]
    else:
        items = [str(value)]
    seen: List[str] = []
    seen_keys = set()
    for item in items:
        cleaned = _clean_text(item, limit=_MAX_TERM_LEN)
        key = _normalize_key(cleaned)
        if not cleaned or key in seen_keys:
            continue
        seen_keys.add(key)
        seen.append(cleaned)
        if len(seen) >= limit:
            break
    return seen


def normalize_rule(rule: Any) -> Optional[Dict[str, Any]]:
    """把任意输入规范化为标准规则结构；非法返回 None。"""
    if not isinstance(rule, dict):
        return None
    term = _clean_text(rule.get("term"), limit=_MAX_TERM_LEN)
    definition = _clean_text(rule.get("definition"), limit=_MAX_DEFINITION_LEN)
    if not term or len(definition) < _MIN_DEFINITION_LEN:
        return None

    kind = str(rule.get("kind") or "caliber").strip().lower()
    if kind not in VALID_RULE_KINDS:
        kind = "caliber"
    status = str(rule.get("status") or "ACTIVE").strip().upper()
    if status not in VALID_RULE_STATUS:
        status = "ACTIVE"

    if rule.get("review_status") == "pending":
        status = "INACTIVE"

    now = _now_iso()
    normalized: Dict[str, Any] = {
        "id": str(rule.get("id") or "").strip() or _new_rule_id(),
        "term": term,
        "aliases": _normalize_string_list(rule.get("aliases"), limit=8),
        "kind": kind,
        "definition": definition,
        "sql": _clean_text(rule.get("sql"), limit=_MAX_DEFINITION_LEN),
        "note": _clean_text(rule.get("note"), limit=200),
        "status": status,
        "origin_session": _clean_text(rule.get("origin_session"), limit=120),
        "created_at": str(rule.get("created_at") or "").strip() or now,
        "updated_at": str(rule.get("updated_at") or "").strip() or now,
        "hit_count": int(rule.get("hit_count") or 0),
        "review_status": str(rule.get("review_status") or "legacy"),
        "provenance": str(rule.get("provenance") or "legacy_manual_or_unclassified"),
        "candidate_source_ids": [str(value)[:200] for value in (rule.get("candidate_source_ids") or [])[:32]],
    }
    return normalized


def _rule_dedupe_key(rule: Dict[str, Any]) -> Tuple[str, str]:
    return (_normalize_key(rule.get("term", "")), _normalize_key(rule.get("definition", "")))


# ---------------------------------------------------------------------------
# 启发式口径抽取：只抽「显式、可执行」的业务定义，避免从自然语言里瞎抽。
# ---------------------------------------------------------------------------

def _looks_like_executable_definition(text: str) -> bool:
    if _AGG_PATTERN.search(text):
        return True
    if re.search(r"\bwhere\b|\bgroup\s+by\b|\bjoin\b", text, re.IGNORECASE):
        return True
    # 含「表.字段」引用
    if re.search(r"[A-Za-z_][\w]*\.[A-Za-z_][\w]*", text):
        return True
    # 明确的口径动词（含中文聚合动词，避免漏掉真实业务口径表述）
    if re.search(r"按.+?(?:算|计算|统计|汇总|累计|求和|口径)", text):
        return True
    return False


def _infer_kind(definition: str) -> str:
    lowered = definition.lower()
    if _AGG_PATTERN.search(definition):
        return "metric"
    if "join" in lowered:
        return "join"
    if "where" in lowered or re.search(r"过滤|筛选|排除|仅(?:统计|包含)", definition):
        return "filter"
    return "caliber"


_CONTROL_MESSAGE = re.compile(
    r"^\s*(?:【(?:风调雨顺\s*-\s*过程指导/Side Task|系统续跑|系统恢复)[^】]*】"
    r"|【独立\s*A\s*I\s*(?:续跑|复核)指导[^】]*】"
    r"|(?:系统续跑|系统恢复)\s*[:：]"
    r"|上一轮(?:模型返回了空响应|代码执行结果如下)|任务计划已(?:确认|登记))",
    re.IGNORECASE,
)
_CONTROL_SENTENCE = re.compile(
    r"TaskProgress|TaskTree|(?:最终报告|生成报告|交付报告)(?:前|之前)"
    r"|(?:第[一二三四五六七八九十\d]+)?章(?:须|必须|应当)"
    r"|(?:改为|改用|先用).{0,16}(?:子查询|CTE|代码)"
    r"|(?:下一步|继续|请).{0,30}(?:账本|推进|执行|重试|登记|验收)"
    r"|^\s*(?:[-*#\d.、 ]*)报告\s*(?:按|须|必须|应当)",
    re.IGNORECASE,
)


def _business_definition_text(text: str) -> str:
    """Remove control envelopes before matching; never infer from truncated terms."""
    if _CONTROL_MESSAGE.search(text):
        return ""
    text = re.sub(r"```[^\n]*\n.*?(?:```|\Z)", "\n", text, flags=re.DOTALL)
    text = re.sub(
        r"<(TaskProgress|TaskTree|Code|Execute|ExecutionResult)\b[^>]*>.*?(?:</\1\s*>|\Z)",
        "\n", text, flags=re.IGNORECASE | re.DOTALL,
    )
    text = re.sub(r"</?(?:Analyze|Answer)\b[^>]*>", "\n", text, flags=re.IGNORECASE)
    return "\n".join(
        sentence for sentence in re.split(r"[\n。；;]", text)
        if not _CONTROL_SENTENCE.search(sentence)
    )


def snapshot_business_user_messages(messages: Any) -> Tuple[str, ...]:
    """Copy user text before the execution loop appends internal user-role prompts."""
    return tuple(
        cleaned
        for message in (messages or [])
        if isinstance(message, dict) and message.get("role") == "user"
        for cleaned in (str(message.get("content") or ""),)
        if cleaned.strip() and not _CONTROL_MESSAGE.search(cleaned)
    )


def extract_caliber_rules(text: str, limit: int = 12) -> List[Dict[str, Any]]:
    """从一段对话 / 分析文本中抽取业务口径候选规则（保守、高置信）。"""
    if not text:
        return []
    text = _business_definition_text(text)
    candidates: List[Dict[str, Any]] = []

    def _push(term: str, definition: str, kind: Optional[str] = None, sql: str = "") -> None:
        term_clean = _clean_text(term, limit=_MAX_TERM_LEN)
        def_clean = _clean_text(definition, limit=_MAX_DEFINITION_LEN)
        if not term_clean or len(def_clean) < _MIN_DEFINITION_LEN:
            return
        if not _looks_like_executable_definition(def_clean) and not sql:
            return
        candidates.append({
            "term": term_clean,
            "definition": def_clean,
            "kind": kind or _infer_kind(def_clean),
            "sql": _clean_text(sql, limit=_MAX_DEFINITION_LEN),
        })

    # 形如 "Sales = SUM(deals.deal_amount) WHERE ..." / "X = COUNT(...)"
    for match in re.finditer(
        r"([\w\u4e00-\u9fff（）()/·\-]{1,40}?)\s*[=＝]\s*"
        r"((?:count\s+distinct|sum|count|avg|average|max|min|median)\s*\([^\n;]{1,300}?\)"
        r"(?:\s+where\s+[^\n;]{1,200})?)",
        text,
        re.IGNORECASE,
    ):
        _push(match.group(1), match.group(2), kind="metric", sql=match.group(2))

    # 形如 "营收口径：..." / "X 的口径为 ..." / "X 口径是 ..."
    for match in re.finditer(
        r"([\w\u4e00-\u9fff（）()/·\-]{1,40}?)\s*的?口径(?:定义)?\s*(?:为|是|按|:|：)\s*"
        r"([^\n。；;]{6,300})",
        text,
    ):
        _push(match.group(1), match.group(2))

    # 形如 "X 定义为 ..." / "X 界定为 ..." / "X defined as ..."
    for match in re.finditer(
        r"([\w\u4e00-\u9fff（）()/·\-]{1,40}?)\s*"
        r"(?:定义为|界定为|的定义是|is\s+defined\s+as|defined\s+as)\s*"
        r"([^\n。；;]{6,300})",
        text,
        re.IGNORECASE,
    ):
        _push(match.group(1), match.group(2))

    # 形如 "营收按完成交易金额算" / "X 按 Y 计算 / 统计"
    for match in re.finditer(
        r"([\w\u4e00-\u9fff]{2,40}?)\s*(?:一律|此后|后续)?\s*按\s*([^\n。；;]{2,200}?)\s*(?:算|计算|统计|口径)",
        text,
    ):
        _push(match.group(1), "按" + _clean_text(match.group(2), limit=200) + "计算", kind="caliber")

    # 去重（按 term+definition）
    deduped: List[Dict[str, Any]] = []
    seen = set()
    for cand in candidates:
        key = (_normalize_key(cand["term"]), _normalize_key(cand["definition"]))
        if key in seen:
            continue
        seen.add(key)
        deduped.append(cand)
        if len(deduped) >= limit:
            break
    return deduped


# ---------------------------------------------------------------------------
# 存储 + CRUD + 注入 + 沉淀
# ---------------------------------------------------------------------------


class DataSourceMemoryStore:
    """每用户一个 datasource_memory.json，内部按 source_id 分组保存口径规则。"""

    def __init__(self, config_dir_for_user: Callable[[str], str]):
        self._config_dir_for_user = config_dir_for_user

    def _path(self, username: str) -> str:
        return os.path.join(self._config_dir_for_user(username), DATASOURCE_MEMORY_FILENAME)

    def load(self, username: str) -> Dict[str, Any]:
        path = self._path(username)
        data: Dict[str, Any] = {"version": MEMORY_SCHEMA_VERSION, "sources": {}}
        if os.path.exists(path):
            try:
                with open(path, "r", encoding="utf-8") as handle:
                    loaded = json.load(handle)
                if isinstance(loaded, dict):
                    data["version"] = int(loaded.get("version") or MEMORY_SCHEMA_VERSION)
                    sources = loaded.get("sources")
                    if isinstance(sources, dict):
                        data["sources"] = sources
            except Exception:
                pass
        return data

    def save(self, username: str, data: Dict[str, Any]) -> str:
        path = self._path(username)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        payload = {
            "version": MEMORY_SCHEMA_VERSION,
            "sources": data.get("sources", {}) if isinstance(data, dict) else {},
        }
        with open(path, "w", encoding="utf-8") as handle:
            json.dump(payload, handle, ensure_ascii=False, indent=2)
        return path

    # -- queries ------------------------------------------------------------

    def list_rules(
        self,
        username: str,
        source_id: str,
        only_active: bool = False,
    ) -> List[Dict[str, Any]]:
        source_id = str(source_id or "").strip()
        if not source_id:
            return []
        data = self.load(username)
        bucket = data.get("sources", {}).get(source_id) or {}
        rules = [normalize_rule(rule) for rule in bucket.get("rules", [])]
        rules = [rule for rule in rules if rule]
        if only_active:
            rules = [rule for rule in rules if rule["status"] == "ACTIVE"]
        return rules

    def get_source_meta(self, username: str, source_id: str) -> Dict[str, Any]:
        data = self.load(username)
        bucket = data.get("sources", {}).get(str(source_id or "").strip()) or {}
        return {
            "source_label": str(bucket.get("source_label") or ""),
            "db_type": str(bucket.get("db_type") or ""),
            "rule_count": len(bucket.get("rules", []) or []),
        }

    # -- mutations ----------------------------------------------------------

    def upsert_rule(
        self,
        username: str,
        source_id: str,
        rule: Dict[str, Any],
        source_label: Optional[str] = None,
        db_type: Optional[str] = None,
    ) -> Optional[Dict[str, Any]]:
        source_id = str(source_id or "").strip()
        normalized = normalize_rule(rule)
        if not source_id or not normalized:
            return None

        data = self.load(username)
        sources = data.setdefault("sources", {})
        bucket = sources.setdefault(source_id, {"source_label": "", "db_type": "", "rules": []})
        if source_label:
            bucket["source_label"] = str(source_label).strip()
        if db_type:
            bucket["db_type"] = str(db_type).strip()
        existing_rules: List[Dict[str, Any]] = bucket.setdefault("rules", [])

        target_key = _rule_dedupe_key(normalized)
        matched_index = None
        for idx, current in enumerate(existing_rules):
            current_norm = normalize_rule(current)
            if not current_norm:
                continue
            if str(current_norm["id"]) == str(normalized["id"]):
                matched_index = idx
                break
            if _rule_dedupe_key(current_norm) == target_key:
                matched_index = idx
                normalized["id"] = current_norm["id"]
                normalized["created_at"] = current_norm["created_at"]
                normalized["hit_count"] = current_norm["hit_count"]
                break

        if (matched_index is not None and existing_rules[matched_index].get("review_status") == "pending"
                and normalized["status"] == "ACTIVE"):
            return None
        normalized["updated_at"] = _now_iso()
        if matched_index is not None:
            existing_rules[matched_index] = normalized
        else:
            existing_rules.append(normalized)

        # 限制每数据源规则数量，淘汰最旧的 INACTIVE 规则
        if len(existing_rules) > _MAX_RULES_PER_SOURCE:
            existing_rules.sort(key=lambda item: (item.get("status") == "ACTIVE", item.get("updated_at", "")))
            del existing_rules[: len(existing_rules) - _MAX_RULES_PER_SOURCE]

        self.save(username, data)
        return normalized

    def set_rule_status(self, username: str, source_id: str, rule_id: str, status: str) -> bool:
        status = str(status or "").strip().upper()
        if status not in VALID_RULE_STATUS:
            return False
        data = self.load(username)
        bucket = data.get("sources", {}).get(str(source_id or "").strip()) or {}
        changed = False
        for rule in bucket.get("rules", []):
            if str(rule.get("id")) == str(rule_id):
                if rule.get("review_status") == "pending" and status == "ACTIVE":
                    return False
                rule["status"] = status
                rule["updated_at"] = _now_iso()
                changed = True
                break
        if changed:
            self.save(username, data)
        return changed

    def delete_rule(self, username: str, source_id: str, rule_id: str) -> bool:
        data = self.load(username)
        bucket = data.get("sources", {}).get(str(source_id or "").strip())
        if not isinstance(bucket, dict):
            return False
        before = len(bucket.get("rules", []))
        bucket["rules"] = [rule for rule in bucket.get("rules", []) if str(rule.get("id")) != str(rule_id)]
        if len(bucket["rules"]) == before:
            return False
        self.save(username, data)
        return True

    # -- plan-stage injection ----------------------------------------------

    def build_memory_prompt(
        self,
        username: str,
        sources: List[Dict[str, Any]],
        language: str = "zh-CN",
    ) -> str:
        """为本轮已选数据源生成「plan 阶段自动加载」的口径提示段落。"""
        if not sources:
            return ""
        rendered_lines: List[str] = []
        multi_caliber_terms: List[str] = []
        for source in sources:
            source_id = str((source or {}).get("id") or "").strip()
            if not source_id:
                continue
            label = str((source or {}).get("label") or "").strip() or source_id
            rules = self.list_rules(username, source_id, only_active=True)
            if not rules:
                continue
            # 统计同名多口径
            term_groups: Dict[str, int] = {}
            for rule in rules:
                term_groups[_normalize_key(rule["term"])] = term_groups.get(_normalize_key(rule["term"]), 0) + 1
            for rule in rules:
                tag = rule["term"]
                if rule.get("note"):
                    tag = f"{rule['term']}·{rule['note']}" if len(rule["note"]) <= 12 else rule["term"]
                detail = rule["sql"] or rule["definition"]
                suffix = f"（{rule['note']}）" if rule.get("note") and rule["note"] not in tag else ""
                rendered_lines.append(f"- [{label}] [{tag}] {detail}{suffix}")
                if term_groups.get(_normalize_key(rule["term"]), 0) > 1 and rule["term"] not in multi_caliber_terms:
                    multi_caliber_terms.append(rule["term"])

        if not rendered_lines:
            return ""

        if str(language or "").lower().startswith("en"):
            header = (
                "\n\n**Data source memory (business calibers bound to this data source, auto-loaded)**:"
                "\nThe following metric/caliber definitions were previously confirmed by the user on this data source. "
                "In the plan stage, adopt them directly and do NOT re-explore schema just to rediscover them. "
                "Apply each metric strictly by its bound definition."
            )
            multi_hint = ""
            if multi_caliber_terms:
                multi_hint = (
                    "\n- Multiple calibers exist for: "
                    + ", ".join(multi_caliber_terms)
                    + ". Compute them in parallel and cross-validate; never silently pick one."
                )
        else:
            header = (
                "\n\n**数据源记忆（已绑定到本数据源的业务口径，自动加载）**："
                "\n以下指标 / 口径定义是你此前在本数据源上与用户确认过的，请在 plan 阶段直接采用，"
                "不要为重新发现它们而再次从零探查 schema；遇到同名指标时严格按绑定定义执行。"
            )
            multi_hint = ""
            if multi_caliber_terms:
                multi_hint = (
                    "\n- 以下指标存在多套口径："
                    + "、".join(multi_caliber_terms)
                    + "。请并列计算并交叉校验，不要二选一臆断。"
                )

        return header + "\n" + "\n".join(rendered_lines) + multi_hint

    # -- auto harvest after a finished task ---------------------------------

    def harvest_from_session(
        self,
        username: str,
        sources: List[Dict[str, Any]],
        conversation_text: str,
        origin_session: str = "",
        extra_rules: Optional[List[Dict[str, Any]]] = None,
    ) -> List[Dict[str, Any]]:
        """提取未审核候选；混合对话不视作人工确认，多源不推断归属。"""
        valid_sources = tuple(source for source in sources if str((source or {}).get("id") or "").strip())
        if not valid_sources:
            return []
        harvested = [*extract_caliber_rules(conversation_text or ""), *(extra_rules or [])]
        known_ids = tuple(str(source["id"]) for source in valid_sources)
        stored: List[Dict[str, Any]] = []
        for candidate in harvested:
            if not isinstance(candidate, dict):
                continue
            explicit = str(candidate.get("source_id") or "").strip()
            source_id = explicit if explicit in known_ids else (
                known_ids[0] if len(known_ids) == 1 and not explicit else "__unassigned__")
            rule = normalize_rule({
                **candidate, "status": "INACTIVE", "review_status": "pending",
                "origin_session": origin_session,
                "provenance": "mixed_conversation_unverified",
                "candidate_source_ids": list(known_ids),
            })
            if not rule:
                continue
            existing = {_rule_dedupe_key(item) for item in self.list_rules(username, source_id)}
            if _rule_dedupe_key(rule) in existing:
                continue
            source = next((item for item in valid_sources if str(item["id"]) == source_id), {})
            saved = self.upsert_rule(username, source_id, rule,
                                     source_label=source.get("label"), db_type=source.get("db_type"))
            if saved:
                stored = [*stored, {"source_id": source_id, **saved}]
        return stored
