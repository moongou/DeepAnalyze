"""Reviewed built-in deterministic capabilities; no dynamically executed code."""
from __future__ import annotations

from types import MappingProxyType


def _skill(identifier, name, entrypoint, inputs, outputs, limitations, cases):
    return MappingProxyType({"id": identifier, "name": name, "version": "1.0.0",
                            "entrypoint": entrypoint, "inputs": inputs, "outputs": outputs,
                            "permissions": ("task_evidence:read",), "limitations": limitations,
                            "cases": cases, "status": "builtin", "rollback": "选择已保存的上一技能版本，不覆盖历史证据"})


BUILTIN_SKILLS = (
    _skill("comparable-price", "可比价格分析", "statistics.compare_prices",
           ("rows", "group_fields"), ("median", "percentile", "below_threshold"),
           ("需确认商品规格与贸易条件", "币种和计量单位必须一致", "不能解释为违法概率"),
           ("同规格价格显著偏低", "反例：单位不同拒绝合组", "边界：样本不足")),
    _skill("persistent-anomaly", "持续性异常分析", "statistics.persistent_anomalies",
           ("object_id", "period", "anomalous"), ("object_id", "periods", "length"),
           ("要求按对象和月份先聚合", "缺失月份会中断持续性"),
           ("跨年连续月份", "反例：间断月份", "边界：同月重复")),
    _skill("join-cardinality", "关联去重校验", "statistics.assess_join_cardinality",
           ("left_rows", "result_rows", "relationship"), ("safe", "inflation_ratio"),
           ("行数不膨胀不代表业务连接正确", "连接键语义需人工确认"),
           ("多对一不膨胀", "反例：一对多重复统计", "边界：空左表")),
    _skill("unit-conversion", "单位换算校验", "statistics.convert_unit",
           ("value", "source", "target"), ("value", "unit", "chain"),
           ("仅登记的同维度单位", "不自动采用汇率"),
           ("万元换亿元", "反例：质量换金额", "边界：非有限值")),
    _skill("counterevidence-review", "反证核查", "review.validate_report",
           ("spec", "steps", "evidence", "findings"), ("status", "issues", "coverage"),
           ("规则只能核对执行和证据绑定", "不能代替业务核查", "未经校准的概率保持关闭"),
           ("反证带有来源", "反例：未开展合理解释检查", "边界：证据失效")),
    _skill("evidence-report", "证据报告编排", "reports.render_report",
           ("spec", "steps", "evidence", "findings", "review"), ("markdown",),
           ("数字仅取自证据指标", "不把模型自由叙述发布为事实"),
           ("八节报告与指标一致", "反例：模型编造数值", "边界：没有发现时保留草稿")),
)


def builtin_skill_catalog() -> list[dict]:
    """Produce fresh JSON-serializable metadata without exposing mutable globals."""
    return [{key: list(value) if isinstance(value, tuple) else value for key, value in item.items()} for item in BUILTIN_SKILLS]
