"""Small, testable PyODPS helpers used by the web and analysis paths.

The module deliberately depends on PyODPS objects by protocol instead of importing
PyODPS.  This keeps alias selection, pagination and result-reader fallback testable
without network access or credentials.
"""

from dataclasses import dataclass
import re
from typing import Any, Dict, Iterable, Mapping, Optional, Sequence, Tuple


MAX_TABLE_PAGE_SIZE = 500
_IDENTIFIER_PARTS = re.compile(r"[a-z0-9]+")
_PROMPT_PARTS = re.compile(r"[a-z0-9_]{2,}|[\u3400-\u4dbf\u4e00-\u9fff]{2,}", re.IGNORECASE)


@dataclass(frozen=True)
class TableDiscovery:
    names: Tuple[str, ...]
    total_available: int
    total_matched: int
    offset: int
    limit: int


@dataclass(frozen=True)
class TableSelection:
    physical_name: str
    business_name: str = ""
    score: int = 0


@dataclass(frozen=True)
class ReaderResult:
    columns: Tuple[str, ...]
    rows: Tuple[Dict[str, Any], ...]
    truncated: bool
    reader_mode: str
    tunnel_fallback: bool


def _normalized_identifier(value: Any) -> str:
    return "_".join(_IDENTIFIER_PARTS.findall(str(value or "").casefold()))


def _table_name(table: Any) -> str:
    return str(getattr(table, "name", table) or "").strip()


def all_table_names(client: Any, schema: str = "") -> Tuple[str, ...]:
    """Enumerate every readable table name without loading extended metadata."""
    kwargs = {"schema": schema} if str(schema or "").strip() else {}
    names = tuple(
        name for name in (_table_name(table) for table in client.list_tables(**kwargs))
        if name
    )
    return tuple(sorted(dict.fromkeys(names), key=str.casefold))


def discover_tables(
    client: Any, query: str = "", offset: int = 0, limit: int = 50, schema: str = "",
) -> TableDiscovery:
    if isinstance(offset, bool) or not isinstance(offset, int) or offset < 0:
        raise ValueError("table page offset must be a non-negative integer")
    if isinstance(limit, bool) or not isinstance(limit, int) or not 1 <= limit <= MAX_TABLE_PAGE_SIZE:
        raise ValueError("table page size must be between 1 and 500")
    names = all_table_names(client, schema=schema)
    folded_query = str(query or "").strip().casefold()
    matched = names if not folded_query else tuple(name for name in names if folded_query in name.casefold())
    return TableDiscovery(
        names=matched[offset:offset + limit], total_available=len(names), total_matched=len(matched),
        offset=offset, limit=limit,
    )


def match_physical_table_aliases(
    physical_names: Sequence[str], business_names: Sequence[str],
) -> Dict[str, str]:
    """Match exact names after removing only dot-qualified prefixes.

    ``base_data.company_name`` may match ``company_name``.  A longer identifier
    such as ``yljfxfk_base_data_company_name`` must never match merely because it
    ends with the same characters.
    """
    def comparison_name(value: Any) -> str:
        return str(value or "").strip().strip("`\"[]").casefold()

    business_by_name = {
        normalized: str(name).strip()
        for name in business_names
        for normalized in (comparison_name(name),)
        if str(name).strip() and normalized
    }

    def match_one(physical_name: str) -> Tuple[str, str]:
        physical = str(physical_name or "").strip()
        normalized_physical = comparison_name(physical)
        if not physical or not normalized_physical:
            return "", ""
        exact = business_by_name.get(normalized_physical)
        if exact:
            return physical, exact
        if "." in normalized_physical:
            unqualified = normalized_physical.rsplit(".", 1)[-1].strip("`\"[]")
            business = business_by_name.get(unqualified)
            if business:
                return physical, business
        return "", ""

    matches = tuple(match_one(name) for name in physical_names)
    return {physical: business for physical, business in matches if physical and business}


def select_relevant_table_names(
    physical_names: Sequence[str], prompt: str, business_names: Sequence[str] = (), limit: int = 50,
) -> Tuple[TableSelection, ...]:
    if isinstance(limit, bool) or not isinstance(limit, int) or not 1 <= limit <= MAX_TABLE_PAGE_SIZE:
        raise ValueError("table selection limit must be between 1 and 500")
    aliases = match_physical_table_aliases(physical_names, business_names)
    prompt_tokens = tuple(dict.fromkeys(_normalized_identifier(token) for token in _PROMPT_PARTS.findall(str(prompt or ""))))
    ranked = []
    for index, raw_name in enumerate(physical_names):
        physical = str(raw_name or "").strip()
        if not physical:
            continue
        normalized = _normalized_identifier(physical)
        business = aliases.get(physical, "")
        score = 10_000 + len(_normalized_identifier(business)) if business else 0
        score += sum(500 + len(token) for token in prompt_tokens if token and token in normalized)
        ranked.append(TableSelection(physical, business, score - min(index, 1_000_000)))
    return tuple(sorted(ranked, key=lambda item: (-item.score, item.physical_name.casefold())))[:limit]


def _parse_properties(value: Any) -> Dict[str, str]:
    if isinstance(value, Mapping):
        return {str(key).strip(): str(item).strip() for key, item in value.items() if str(key).strip()}
    properties: Dict[str, str] = {}
    for line in str(value or "").splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith("#") or "=" not in stripped:
            continue
        key, item = stripped.split("=", 1)
        if key.strip():
            properties = {**properties, key.strip(): item.strip()}
    return properties


def build_sql_hints(config: Mapping[str, Any]) -> Dict[str, str]:
    properties = _parse_properties(config.get("properties"))
    property_hints = {
        key: value for key, value in properties.items()
        if key.casefold().startswith("odps.")
    }
    explicit = config.get("hints") if isinstance(config.get("hints"), Mapping) else {}
    hints = {"odps.sql.allow.fullscan": "true", **property_hints}
    return {**hints, **{str(key): str(value) for key, value in explicit.items()}}


def build_sql_dialect_guidance(config: Optional[Mapping[str, Any]] = None) -> str:
    """Guide generation without rewriting SQL or changing the connection settings.

    References: Alibaba Cloud MaxCompute date-functions, select-syntax-1 and
    partition-table-overview; DataWorks configure-and-use-scheduling-parameters.
    Only boolean capability declarations enter the prompt, never credentials or
    arbitrary property values. Undeclared flags do not imply a project default.
    """
    hints = build_sql_hints(config or {})
    flags = ("odps.sql.type.system.odps2", "odps.sql.hive.compatible")
    declared = tuple(
        f"{key}={str(hints[key]).casefold()}" for key in flags
        if key in hints and str(hints[key]).casefold() in ("true", "false")
    )
    modes = "、".join(declared) or "未在连接中声明；不能推断项目默认值"
    return "\n".join((
        "【MaxCompute / ODPS SQL 方言】此数据源不是 PostgreSQL。DataWorks 是开发调度入口；其 MaxCompute SQL 节点仍由 MaxCompute 执行。",
        f"连接声明的模式：{modes}。不要自行开启类型系统、Hive 兼容模式或改变项目设置。",
        "日期函数核对参数顺序：DATEADD(date, delta, 'dd')、DATEDIFF(end_date, start_date, 'dd')、DATETRUNC(date, 'mm')。月份增量按业务含义选择 ADD_MONTHS；不要机械照搬 PostgreSQL DATE_TRUNC('month', date)、::type 或 INTERVAL 写法。",
        "使用 CAST(expr AS STRING/BIGINT/DECIMAL(p,s)/DATETIME) 等实际支持的类型并校验源字段；TIMESTAMP 等类型需确认类型模式。代码、HS、企业编号保留字符串和前导零；金额计算明确精度与单位，除法先检查分母为零。",
        "仅使用元数据确认的物理表、字段和 Project/Schema 限定名称。不要套用 PostgreSQL public schema、ILIKE、DISTINCT ON、JSONB 操作符或 generate_series；按本引擎能力重写意图并检查语义，不能简单替换关键字。",
        "按真实分区字段及其类型先限定时间/分区，再做字段投影和服务端聚合；字符串分区值用字符串比较。LIMIT 不代表扫描量受限，也不代表已获得全量数据；禁止为了路径错误改成整库读入内存。",
        "DataWorks 的 ${bizdate}、${参数名} 和 $[...] 是调度参数；直接通过 PyODPS 执行不会自动替换。必须使用本任务已确认的业务日期/参数；不能擅自以今天替换业务日期，缺值应明确询问。",
        "保持受控只读 SELECT/WITH 查询；连接已配置的 hints 由执行器传入，不在 SQL 中拼接 SET、USE、DDL 或多语句。",
        "关联前确认主键与一对多基数；窗口排序使用稳定键，取数截断时标记覆盖限制。失败时依据服务端错误修正相关语法，保留原业务条件，不把语法修正变成口径变更。",
    ))


def _record_mapping(record: Any, columns: Tuple[str, ...]) -> Dict[str, Any]:
    if isinstance(record, Mapping):
        return {column: record.get(column) for column in columns}
    values = getattr(record, "values", None)
    if isinstance(values, Mapping):
        return {column: values.get(column) for column in columns}
    output: Dict[str, Any] = {}
    for index, column in enumerate(columns):
        try:
            value = record[column]
        except Exception:
            try:
                value = record[index]
            except Exception:
                value = None
        output = {**output, column: value}
    return output


def _read_once(instance: Any, kwargs: Mapping[str, Any], max_rows: int) -> Tuple[Tuple[str, ...], Tuple[Dict[str, Any], ...], bool]:
    with instance.open_reader(**dict(kwargs)) as reader:
        schema = getattr(reader, "schema", None)
        columns = tuple(str(getattr(column, "name", column)) for column in (getattr(schema, "columns", ()) or ()))
        rows = []
        for index, record in enumerate(reader):
            if index >= max_rows:
                return columns, tuple(rows), True
            if not columns and isinstance(record, Mapping):
                columns = tuple(str(key) for key in record.keys())
            rows = [*rows, _record_mapping(record, columns)]
        return columns, tuple(rows), False


def read_instance_rows(instance: Any, max_rows: int, prefer_tunnel: Optional[bool] = None) -> ReaderResult:
    """Read a bounded SQL result and fall back when an internal Tunnel is unreachable."""
    if isinstance(max_rows, bool) or not isinstance(max_rows, int) or max_rows < 1:
        raise ValueError("max_rows must be a positive integer")
    attempts = (
        (({"tunnel": True, "limit": True}, "instance_tunnel"), ({"tunnel": False}, "legacy_result"))
        if prefer_tunnel is True else
        (({"tunnel": False}, "legacy_result"),)
        if prefer_tunnel is False else
        (({}, "automatic"), ({"tunnel": False}, "legacy_result"))
    )
    first_error: Optional[Exception] = None
    for attempt_index, (kwargs, mode) in enumerate(attempts):
        try:
            columns, rows, truncated = _read_once(instance, kwargs, max_rows)
            return ReaderResult(columns, rows, truncated, mode, attempt_index > 0)
        except Exception as exc:
            if first_error is None:
                first_error = exc
    assert first_error is not None
    raise first_error
