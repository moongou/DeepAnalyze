"""PostgreSQL-specific guidance for generated analysis SQL."""

_POSTGRES_TYPES = frozenset({"postgres", "postgresql"})

_ZH_GUIDANCE = """【PostgreSQL SQL 自检】
- JOIN、子查询和 CTE 中可能重名的列使用对应表或关系的别名限定，核对别名作用域，不猜测列来源。
- PostgreSQL 不支持 DISTINCT 聚合窗口，例如 COUNT(DISTINCT ...) OVER (...)。仅对整个分区的统计，可按原 PARTITION BY 键和过滤条件先用 GROUP BY/CTE 聚合，再连接回原行。保持原始行数与粒度，检查连接重复；分区键为 NULL 时采用符合原语义的空值安全匹配，COUNT(DISTINCT ...) 忽略 NULL。带排序或滑动窗口帧时，须另行实现并核对原窗口帧，不能直接套用全分区聚合。
- 聚合查询的未聚合表达式须满足 GROUP BY 或合法函数依赖；汇总量可在明确粒度的独立层预聚合后连接。核对过滤条件、空值、连接行数和分母；不要盲目添加 GROUP BY 或聚合，避免改变业务粒度。"""

_EN_GUIDANCE = """PostgreSQL SQL checks:
- Qualify potentially ambiguous columns with their table or relation alias in joins, subqueries and CTEs. Check alias scope; do not guess a column's source.
- PostgreSQL does not support DISTINCT aggregate windows such as COUNT(DISTINCT ...) OVER (...). For whole-partition aggregates only, group in a CTE by the original PARTITION BY keys with the original filters, then join back to the original rows. Preserve row counts and grain, check join multiplicity, and use null-safe key matching when required by the original semantics. COUNT(DISTINCT ...) ignores NULL. Ordered or sliding window frames require a separate implementation that preserves the original frame; a whole-partition aggregate is not equivalent.
- Non-aggregated expressions in an aggregate query must satisfy GROUP BY or a valid functional dependency. Pre-aggregate totals in a separate layer at an explicit grain before joining. Check filters, NULLs, join counts and denominators; do not add GROUP BY or aggregates blindly and change the business grain."""


def build_postgres_sql_guidance(db_type: object, language: str = "zh-CN") -> str:
    """Return bounded guidance for PostgreSQL only; leave other dialects untouched."""
    if not isinstance(db_type, str) or db_type.strip().lower() not in _POSTGRES_TYPES:
        return ""
    if isinstance(language, str) and language.lower().startswith("en"):
        return _EN_GUIDANCE
    return _ZH_GUIDANCE
