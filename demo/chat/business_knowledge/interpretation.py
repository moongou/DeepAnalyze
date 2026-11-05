"""Bounded LLM layout classification with strict, evidence-only output validation."""

from __future__ import annotations

from dataclasses import dataclass, field
import hashlib
import json
import logging
from typing import Any, Callable, Dict, Iterable, Mapping, Tuple

from .models import LayoutHint


LOGGER = logging.getLogger(__name__)
PROMPT_VERSION = "1"
MAX_PROFILE_CHARS = 24_000
MAX_PROFILE_ROWS_PER_SHEET = 18
MAX_PROFILE_CELL_CHARS = 240
ALLOWED_LAYOUTS = frozenset(("fields", "table_directory", "comparison", "reference"))
ALLOWED_ROLES = frozenset((
    "ordinal", "table_name", "table_description", "field_name", "data_type", "description",
    "code_values", "nullable", "default_value", "primary_key", "length", "precision", "scale",
    "byte_length", "virtual", "version", "change_type", "row_count", "constraint_name",
    "constraint_type", "constraint_columns", "ignore",
))


class InterpretationError(ValueError):
    pass


def _cell(value: str) -> str:
    value = str(value or "")
    return value if len(value) <= MAX_PROFILE_CELL_CHARS else value[:MAX_PROFILE_CELL_CHARS - 1] + "…"


def _representative_rows(rows: Tuple[Tuple[int, Tuple[str, ...]], ...]) -> Tuple[dict, ...]:
    nonempty = tuple((number, values) for number, values in rows if any(values))
    if len(nonempty) <= MAX_PROFILE_ROWS_PER_SHEET:
        selected = nonempty
    else:
        head = nonempty[:10]
        step = max(1, len(nonempty) // 8)
        spread = tuple(nonempty[index] for index in range(10, len(nonempty), step))[:8]
        selected = (*head, *spread)
    return tuple({"row": number, "cells": [_cell(value) for value in values]} for number, values in selected)


def workbook_profile(source_name: str, sheets: Iterable[Tuple[str, Tuple[Tuple[int, Tuple[str, ...]], ...]]]) -> dict:
    payload = {
        "source_name": source_name,
        "sheets": [
            {
                "sheet_name": name,
                "row_count": len(rows),
                "max_columns": max((len(values) for _, values in rows), default=0),
                "sample_rows": list(_representative_rows(rows)),
            }
            for name, rows in sheets
        ],
    }
    serialized = json.dumps(payload, ensure_ascii=False)
    if len(serialized) <= MAX_PROFILE_CHARS:
        return payload
    compact = {**payload, "sheets": [
        {**sheet, "sample_rows": sheet["sample_rows"][:8]} for sheet in payload["sheets"]
    ]}
    serialized = json.dumps(compact, ensure_ascii=False)
    if len(serialized) > MAX_PROFILE_CHARS:
        compact = {**compact, "sheets": compact["sheets"][:32]}
    return compact


def _integer(value: Any, label: str, minimum: int = 0) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value < minimum:
        raise InterpretationError(f"{label} 必须是整数。")
    return value


def _hint(raw: Mapping[str, Any], sheet_limits: Mapping[str, Tuple[int, int]]) -> LayoutHint:
    sheet_name = str(raw.get("sheet_name") or "")
    if sheet_name not in sheet_limits:
        raise InterpretationError("模型返回了不存在的工作表。")
    row_count, max_columns = sheet_limits[sheet_name]
    header_row = _integer(raw.get("header_row", 0), "header_row")
    if header_row > row_count:
        raise InterpretationError("模型返回的表头行超出工作表范围。")
    layout_type = str(raw.get("layout_type") or "fields")
    if layout_type not in ALLOWED_LAYOUTS:
        raise InterpretationError("模型返回了不支持的布局类型。")
    raw_roles = raw.get("column_roles") or {}
    if not isinstance(raw_roles, Mapping):
        raise InterpretationError("column_roles 必须是对象。")
    roles = []
    for raw_index, raw_role in raw_roles.items():
        try:
            index = int(raw_index)
        except (TypeError, ValueError) as error:
            raise InterpretationError("列序号必须是整数。") from error
        role = str(raw_role or "")
        if not 0 <= index < max_columns or role not in ALLOWED_ROLES:
            raise InterpretationError("模型返回了越界列或不支持的列角色。")
        roles.append((index, role))
    confidence = raw.get("confidence", 0.0)
    if isinstance(confidence, bool) or not isinstance(confidence, (int, float)) or not 0 <= confidence <= 1:
        raise InterpretationError("confidence 必须介于 0 和 1。")
    reason = str(raw.get("reason") or "")[:500]
    return LayoutHint(sheet_name, header_row, tuple(sorted(roles)), layout_type, float(confidence), reason)


def validate_hints(payload: Any, profile: Mapping[str, Any]) -> Tuple[LayoutHint, ...]:
    if not isinstance(payload, Mapping) or not isinstance(payload.get("sheets"), list):
        raise InterpretationError("模型应返回包含 sheets 数组的 JSON 对象。")
    limits = {
        sheet["sheet_name"]: (int(sheet["row_count"]), int(sheet["max_columns"]))
        for sheet in profile.get("sheets", [])
    }
    hints = tuple(_hint(item, limits) for item in payload["sheets"] if isinstance(item, Mapping))
    return tuple(hint for hint in hints if hint.confidence >= 0.55 and hint.column_roles)


SYSTEM_PROMPT = """你是数据库结构资料的布局解释器。只判断表格布局和列角色，不提取、补写或改写任何业务值。
返回严格 JSON：{"sheets":[{"sheet_name":"原名","layout_type":"fields|table_directory|comparison|reference","header_row":整数或0,"column_roles":{"0":"ordinal"},"confidence":0到1,"reason":"简短依据"}]}。
允许角色仅有 ordinal, table_name, table_description, field_name, data_type, description, code_values, nullable, default_value, primary_key, length, precision, scale, byte_length, virtual, version, change_type, row_count, constraint_name, constraint_type, constraint_columns, ignore。
空白表名单元格可能继承上一非空表名；单独一行也可能声明后续字段所属表。不要把示例单元格内容放入输出。证据不足时用 reference 或低置信度。"""


@dataclass
class LLMLayoutInterpreter:
    completion: Callable[[str, str], str]
    cache_key: str
    _disabled_error: str = field(default="", init=False, repr=False)
    _cache: Dict[str, Tuple[LayoutHint, ...]] = field(default_factory=dict, init=False, repr=False)

    def interpret(self, profile: Mapping[str, Any]) -> Tuple[LayoutHint, ...]:
        if self._disabled_error:
            raise InterpretationError(self._disabled_error)
        prompt = json.dumps(profile, ensure_ascii=False, separators=(",", ":"))
        fingerprint = hashlib.sha256(prompt.encode("utf-8")).hexdigest()
        if fingerprint in self._cache:
            return self._cache[fingerprint]
        try:
            raw = self.completion(SYSTEM_PROMPT, prompt)
            payload = json.loads(raw)
            hints = validate_hints(payload, profile)
        except Exception as error:
            self._disabled_error = "智能理解模型调用或 JSON 校验失败，本批后续文件改用规则解析。"
            LOGGER.warning("LLM layout interpretation disabled for current batch", exc_info=True)
            raise InterpretationError(self._disabled_error) from error
        self._cache[fingerprint] = hints
        return hints


def openai_interpreter(config: Mapping[str, Any]) -> LLMLayoutInterpreter:
    from hub_resources import get_hub, openai_client
    route = get_hub().resolve('llm.chat', task='parser')
    resource_id = str(config.get('hub_resource_id') or '')
    selected = route['primary']
    if resource_id:
        selected = next((item for item in route.get('candidates', ())
                         if item.get('resource_id') == resource_id and item.get('eligible') is True), None)
        if selected is None:
            raise InterpretationError('所选 Hub 解析模型不可用，请刷新并重新选择。')
    base_url = 'agent-resource-hub:' + str(selected['resource_id'])
    model = str(selected.get('model_name') or 'hub-route')
    client = openai_client(task='parser', provider={
        'hub_task': 'parser', 'hub_resource_id': resource_id,
    })

    def complete(system: str, prompt: str) -> str:
        response = client.chat.completions.create(
            model=model,
            messages=({"role": "system", "content": system}, {"role": "user", "content": prompt}),
            temperature=0,
            response_format={"type": "json_object"},
            timeout=90,
        )
        content = response.choices[0].message.content
        if not isinstance(content, str) or not content.strip():
            raise InterpretationError("智能理解模型没有返回 JSON。")
        return content

    identity = json.dumps({"base_url": base_url, "model": model, "prompt": PROMPT_VERSION}, sort_keys=True)
    return LLMLayoutInterpreter(complete, hashlib.sha256(identity.encode("utf-8")).hexdigest()[:16])
