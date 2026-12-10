"""模型代码运行期的表目录查询：只读账户目录里的索引文件，不连接数据库、不读 SQLite。

服务在执行 Python 代码前把目录位置放进环境变量 ``DEEPANALYZE_TABLE_CATALOG_DIR``。
没有目录时每个函数都返回一句说明，不抛异常，分析照常进行；返回的都是文本，需要 ``print()`` 才会看到。

检索写法与“数据字典”里的数据表检索相同：模糊匹配；``并且``/``AND``/空格 表示同时满足，
``或者``/``OR``/``|`` 表示任一满足，可用括号分组，``-词`` 排除，``表:``、``字段:``、``释义:`` 限定范围。
"""
from __future__ import annotations

import functools
import json
import os
from pathlib import Path
from typing import Any, Optional

import table_catalog as _tc

DIR_ENV = "DEEPANALYZE_TABLE_CATALOG_DIR"
MAX_KNOWLEDGE_ENTRIES = 50_000
_UNAVAILABLE = "本轮没有本地表目录（未选择支持的数据源，或目录尚未建立）。请用只读小查询核对表和字段。"


def catalog_dir() -> str:
    return str(os.environ.get(DIR_ENV) or "").strip()


def _read_knowledge(directory: str) -> Any:
    path = Path(directory) / _tc.KNOWLEDGE_FILENAME
    try:
        if path.is_file() and not path.is_symlink():
            return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        pass
    return []


@functools.lru_cache(maxsize=2)
def _load(directory: str, _stamp: Optional[tuple]) -> Optional[tuple[Any, list, list]]:
    """（目录, 知识条目, 表描述）。索引文件或知识文件变了都会重新读取。"""
    index = _tc.load_index(Path(directory) / _tc.INDEX_FILENAME)
    if index is None:
        return None
    hints, descriptions = _tc.parse_knowledge(_read_knowledge(directory))
    knowledge = [[hint.table, hint.field, hint.data_type, hint.meaning] for hint in hints[:MAX_KNOWLEDGE_ENTRIES]]
    return _tc.catalog_from_index(index, hints, descriptions), knowledge, descriptions


def _ready() -> Optional[tuple[Any, list, list]]:
    directory = catalog_dir()
    if not directory:
        return None
    stamp = tuple(_tc.file_stamp(Path(directory) / name) for name in (_tc.INDEX_FILENAME, _tc.KNOWLEDGE_FILENAME))
    return _load(directory, stamp)


def _load_knowledge() -> tuple[list, list]:
    """（知识条目, 表描述），每次都读文件，供 search_knowledge 使用。"""
    directory = catalog_dir()
    if not directory:
        return [], []
    hints, descriptions = _tc.parse_knowledge(_read_knowledge(directory))
    return ([[hint.table, hint.field, hint.data_type, hint.meaning] for hint in hints[:MAX_KNOWLEDGE_ENTRIES]],
            descriptions[:MAX_KNOWLEDGE_ENTRIES])


def _render_search(result: dict, keyword: str, limit: int) -> str:
    if not result.get("ok"):
        return f"检索式没有执行：{result.get('error') or '无法识别'}。写法示例：search_tables(\"报关单 并且 字段:company\")。"
    header = [f"检索式理解为：{result['parsed']}；共命中 {result['total']} 张表，列出 {len(result['items'])} 张（未经验证）："]
    for item in result["items"][:limit]:
        reasons = []
        for match in item.get("matches") or ():
            label = match.get("term") or ""
            parts = []
            if match.get("table"):
                parts.append("表名")
            if match.get("fields"):
                parts.append("、".join(str(field).split("：")[0] for field in match["fields"][:6]))
            if match.get("texts"):
                parts.append(str(match["texts"][0]))
            if parts:
                reasons.append(f"{label}→{'；'.join(parts)}")
        facts = [f"{item['column_count']} 字段" if item.get("fields_known") else "字段未知"]
        if item.get("partition_keys"):
            facts.append("分区 " + "、".join(item["partition_keys"]))
        header.append(f"- {item['name']}" + (f"（{item['comment']}）" if item.get("comment") else "")
                      + " | " + " | ".join(facts) + " | " + "；".join(reasons))
    return "\n".join(header)


def search_tables(keyword: str = "", domain: str | None = None, limit: int = 20) -> str:
    """按字段名找表。普通写法按相关度排序；带 并且/或者/括号/限定 时按组合检索执行。"""
    try:
        loaded = _ready()
        if loaded is None:
            return _UNAVAILABLE
        if _tc.search_has_operators(keyword):
            return _render_search(_tc.search_catalog(loaded[0], keyword, limit=limit), keyword, limit)
        return _tc.search_tables(loaded[0], keyword, domain=domain, limit=limit)
    except ValueError as error:
        return f"检索式没有执行：{error}。写法示例：search_tables(\"报关单 并且 字段:company\")。"
    except Exception as error:  # 目录读不到不影响分析
        return f"本地表目录读取失败（{type(error).__name__}），请用只读小查询核对表和字段。"


def describe_table(name: str, fields: str | None = None) -> str:
    """列出一张表的全部字段；``fields`` 为子串过滤，只看名称或注释含该子串的字段。"""
    try:
        loaded = _ready()
        if loaded is None:
            return _UNAVAILABLE
        return _tc.describe_table(loaded[0], name, fields)
    except Exception as error:
        return f"本地表目录读取失败（{type(error).__name__}），请用只读小查询核对表和字段。"


def related_tables(name: str, limit: int = 10) -> str:
    """与之有同名同类型字段的表（推断，未验证）。"""
    try:
        loaded = _ready()
        if loaded is None:
            return _UNAVAILABLE
        return _tc.related_tables(loaded[0], name, limit)
    except Exception as error:
        return f"本地表目录读取失败（{type(error).__name__}），请用只读小查询核对表和字段。"


def search_knowledge(keyword: str, limit: int = 20) -> str:
    """离线业务知识里的表、字段释义，以及相关的表业务描述。是参考资料，不是已核验的事实。"""
    try:
        keyword = str(keyword or "").strip()
        if not keyword:
            return "请给出业务词或字段名，例如 search_knowledge(\"报关单号\")。"
        knowledge, descriptions = _load_knowledge()
        if not knowledge and not descriptions:
            return "本轮没有可查的离线业务知识。"
        limit = max(1, min(int(limit or 20), 100))
        tokens = _tc.text_tokens(keyword)
        folded = keyword.casefold()
        scored = []
        for table, field, data_type, meaning in knowledge:
            haystack = f"{table} {field} {meaning}".casefold()
            hits = sum(1 for token in tokens if token in haystack)
            if folded in haystack:
                hits += 3
            if hits:
                scored.append((-hits, str(table or ""), str(field or ""), str(data_type or ""), str(meaning or "")))
        related = []
        for item in descriptions:
            haystack = " ".join((item.name, item.business_name, *item.aliases, item.summary, item.grain, item.caliber,
                                 item.caveats, *(piece for field in item.fields for piece in field))).casefold()
            hits = sum(1 for token in tokens if token in haystack)
            if folded in haystack:
                hits += 3
            if hits:
                related.append((-hits, 0 if item.status == "confirmed" else 1, item))
        if not scored and not related:
            return f"离线业务知识里没有与“{keyword}”相关的条目。"
        chosen = sorted(scored)[:limit]
        lines = []
        if chosen:
            lines.append(f"离线业务知识里与“{keyword}”相关的 {len(chosen)} 条（参考资料，不是已核验的事实；表名须与当前项目的物理表核对）：")
            for _score, table, field, data_type, meaning in chosen:
                lines.append(f"- {table}" + (f".{field}" if field else "") + (f" | {data_type}" if data_type else "")
                             + (f" | {meaning}" if meaning else ""))
        described = sorted(related, key=lambda entry: (entry[0], entry[1], entry[2].name))[:limit]
        if described:
            if lines:
                lines.append("")
            lines.append(f"与“{keyword}”相关的表业务描述 {len(described)} 张（完整内容用 describe_table('表名') 查看；"
                         "只有“已确认”的经过人工核对；表和字段是否可查仍以表目录为准）：")
            for _score, _rank, item in described:
                state = "已确认" if item.status == "confirmed" else "待确认"
                lines.append(f"- {item.name}" + (f"（{item.business_name}）" if item.business_name else "")
                             + f"【{state}】" + (f"：{item.summary[:160]}" if item.summary else ""))
        return "\n".join(lines)
    except Exception as error:
        return f"离线业务知识读取失败（{type(error).__name__}）。"


__all__ = ["search_tables", "describe_table", "related_tables", "search_knowledge", "catalog_dir"]
