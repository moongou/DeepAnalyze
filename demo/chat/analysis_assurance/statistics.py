"""Deterministic, bounded statistics. Scores here are never offence probabilities."""
from __future__ import annotations

from collections import Counter
from decimal import Decimal, InvalidOperation
import json
from typing import Any, Mapping, Sequence


UNIT_FACTORS = {
    "g": ("mass", "0.001"), "kg": ("mass", "1"), "千克": ("mass", "1"),
    "吨": ("mass", "1000"), "t": ("mass", "1000"), "万吨": ("mass", "10000000"),
    "元": ("CNY", "1"), "万元": ("CNY", "10000"), "亿元": ("CNY", "100000000"),
    "件": ("count", "1"), "万件": ("count", "10000"),
}


def decimal_number(value: Any) -> Decimal:
    """Reject booleans, non-finite and extreme input before arithmetic/formatting."""
    try:
        number = Decimal(str(value))
    except (InvalidOperation, ValueError, TypeError) as exc:
        raise ValueError("需要有效数值") from exc
    if isinstance(value, bool) or not number.is_finite() or abs(number.adjusted()) > 100:
        raise ValueError("数值超出支持范围")
    return number


def number_text(value: Decimal) -> str:
    text = format(value, "f")
    return text.rstrip("0").rstrip(".") if "." in text else text


def convert_unit(value: Any, source: str, target: str) -> dict:
    if source not in UNIT_FACTORS or target not in UNIT_FACTORS:
        raise ValueError("未登记的计量单位；币种换算需要单独确认汇率与日期")
    source_dimension, source_factor = UNIT_FACTORS[source]
    target_dimension, target_factor = UNIT_FACTORS[target]
    if source_dimension != target_dimension:
        raise ValueError("不能跨计量维度换算")
    number = decimal_number(value)
    factor = Decimal(source_factor) / Decimal(target_factor)
    converted = number * factor
    return {"value": number_text(converted), "unit": target,
            "chain": f"{number_text(number)} {source} × {number_text(factor)} = {number_text(converted)} {target}"}


def assess_data_quality(rows: Sequence[Mapping], *, required_fields=(), key_fields=(),
                        unit_fields=(), total_rows=None, truncated=False) -> dict:
    count = len(rows)
    if total_rows is not None and (isinstance(total_rows, bool) or not isinstance(total_rows, int) or total_rows < count):
        raise ValueError("总行数必须为不小于样本行数的整数")
    missing = {key: sum(row.get(key) is None or row.get(key) == "" for row in rows) for key in required_fields}
    keys = [json.dumps([row.get(key) for key in key_fields], ensure_ascii=False, sort_keys=True) for row in rows]
    duplicate_rows = len(keys) - len(set(keys)) if key_fields else 0
    units = {key: sorted({str(row[key]) for row in rows if row.get(key) not in (None, "")}) for key in unit_fields}
    conflicts = {key: values for key, values in units.items() if len(values) > 1}
    full = bool(count and total_rows == count and not truncated)
    return {"sample_size": count, "total_rows": total_rows, "missing": missing,
            "duplicate_rows": duplicate_rows, "unit_conflicts": conflicts,
            "coverage": number_text(Decimal(count) / total_rows) if total_rows else None,
            "full_coverage": full, "truncated": bool(truncated),
            "status": "insufficient" if not count else ("warning" if any(missing.values()) or duplicate_rows or conflicts or not full else "passed"),
            "limitations": [] if full else ["仅针对已读取数据；不能据此声称检查全部记录"]}


def assess_join_cardinality(left_rows: int, result_rows: int, relationship: str) -> dict:
    if relationship not in {"one_to_one", "many_to_one", "one_to_many", "many_to_many"}:
        raise ValueError("未知连接基数")
    if any(isinstance(n, bool) or not isinstance(n, int) or n < 0 for n in (left_rows, result_rows)):
        raise ValueError("行数必须为非负整数")
    inflated = result_rows > left_rows
    return {"safe": not inflated and relationship in {"one_to_one", "many_to_one"},
            "inflated": inflated, "inflation_ratio": number_text(Decimal(result_rows) / left_rows) if left_rows else None,
            "relationship": relationship, "limitations": ["一对多或多对多连接应先确定统计粒度，再聚合或去重"] if inflated or relationship in {"one_to_many", "many_to_many"} else []}


def percentile(values: Sequence, q: Any) -> str:
    numbers, quantile = sorted(decimal_number(value) for value in values), decimal_number(q)
    if not numbers or not 0 <= quantile <= 1:
        raise ValueError("分位数要求非空样本且 q 位于 0 到 1")
    position = Decimal(len(numbers) - 1) * quantile
    lower = int(position)
    upper = min(lower + 1, len(numbers) - 1)
    return number_text(numbers[lower] + (numbers[upper] - numbers[lower]) * (position - lower))


def _price_result(row, peers, price_field, minimum_group_size, ratio):
    value = decimal_number(row[price_field])
    if value < 0:
        raise ValueError("价格不能为负数")
    if len(peers) < minimum_group_size:
        return {"id": str(row.get("id", "")), "status": "insufficient", "sample_size": len(peers)}
    median = Decimal(percentile(peers, "0.5"))
    return {"id": str(row.get("id", "")), "status": "computed", "sample_size": len(peers),
            "price": number_text(value), "median": number_text(median),
            "percentile": number_text(Decimal(sum(peer < value for peer in peers)) / len(peers)),
            "threshold": number_text(median * ratio), "below_threshold": value < median * ratio,
            "interpretation": "异常筛查结果；需核对规格、品质、贸易条件、季节性及合理解释"}


def compare_prices(rows: Sequence[Mapping], *, group_fields: Sequence[str], price_field="price",
                   minimum_group_size=3, threshold_ratio="0.8") -> list[dict]:
    if not {"currency", "unit"}.issubset(group_fields):
        raise ValueError("可比组必须包含 currency 和 unit，其他可比条件由已确认口径指定")
    ratio = decimal_number(threshold_ratio)
    if minimum_group_size < 2 or not 0 < ratio < 1:
        raise ValueError("样本数至少为 2，阈值比例应在 0 与 1 之间")
    if any(any(row.get(field) in (None, "") for field in (*group_fields, price_field)) for row in rows):
        raise ValueError("价格或可比组字段缺失，不能默认为同组")
    groups = {tuple(row[field] for field in group_fields) for row in rows}
    peers = {group: tuple(decimal_number(row[price_field]) for row in rows if tuple(row[field] for field in group_fields) == group) for group in groups}
    return [_price_result(row, peers[tuple(row[field] for field in group_fields)], price_field, minimum_group_size, ratio) for row in rows]


def threshold_sensitivity(values: Sequence, thresholds: Sequence) -> list[dict]:
    numbers = tuple(decimal_number(value) for value in values)
    return [{"threshold": number_text(decimal_number(threshold)),
             "count": sum(value < decimal_number(threshold) for value in numbers),
             "sample_size": len(numbers)} for threshold in thresholds]


def _month_index(period: str) -> int:
    try:
        year, month = (int(part) for part in period.split("-"))
    except (ValueError, AttributeError) as exc:
        raise ValueError("月份格式应为 YYYY-MM") from exc
    if not 1 <= month <= 12 or not 1900 <= year <= 9999 or f"{year:04d}-{month:02d}" != period:
        raise ValueError("月份格式应为 YYYY-MM")
    return year * 12 + month - 1


def _consecutive_groups(months):
    if not months:
        return []
    breaks = [0] + [index for index in range(1, len(months)) if months[index][0] != months[index - 1][0] + 1] + [len(months)]
    return [months[start:end] for start, end in zip(breaks, breaks[1:])]


def persistent_anomalies(records: Sequence[Mapping], *, minimum_periods=3) -> list[dict]:
    if not isinstance(minimum_periods, int) or isinstance(minimum_periods, bool) or minimum_periods < 2:
        raise ValueError("持续性分析至少需要两个连续月份")
    identities = [(str(row["object_id"]), _month_index(row["period"])) for row in records]
    if len(identities) != len(set(identities)):
        raise ValueError("同一对象同月有多条记录，请先按确认口径聚合")
    if any(type(row.get("anomalous")) is not bool for row in records):
        raise ValueError("异常标识必须为布尔值")
    objects = sorted({str(row["object_id"]) for row in records})
    groups = [(obj, _consecutive_groups(sorted((_month_index(row["period"]), row["period"]) for row in records if str(row["object_id"]) == obj and row["anomalous"]))) for obj in objects]
    return [{"object_id": obj, "periods": [month for _, month in group], "length": len(group)} for obj, ranges in groups for group in ranges if len(group) >= minimum_periods]
