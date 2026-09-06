"""Validated, versioned contracts for auditable analysis."""
from __future__ import annotations

from typing import Any, Literal, Optional
from pydantic import BaseModel, ConfigDict, Field, model_validator

Identifier = str


class Contract(BaseModel):
    model_config = ConfigDict(frozen=True, extra='forbid', allow_inf_nan=False)


class ConditionExpression(Contract):
    op: Literal['and', 'or', 'not', 'predicate']
    children: tuple['ConditionExpression', ...] = ()
    field: Optional[str] = None
    operator: Optional[Literal['eq', 'ne', 'gt', 'gte', 'lt', 'lte', 'in', 'not_in', 'contains', 'between', 'is_null']] = None
    value: Any = None

    @model_validator(mode='after')
    def valid_expression(self):
        if self.op == 'predicate':
            if not self.field or not self.operator or self.children:
                raise ValueError('谓词需要字段与运算符，且不能包含子条件')
        elif self.field is not None or self.operator is not None or self.value is not None:
            raise ValueError('逻辑节点不能包含谓词字段')
        elif len(self.children) < (1 if self.op == 'not' else 2):
            raise ValueError('逻辑节点缺少子条件')
        elif self.op == 'not' and len(self.children) != 1:
            raise ValueError('NOT 只能包含一个子条件')
        def size(node, depth=1):
            if depth > 12:
                raise ValueError('条件嵌套过深')
            return 1 + sum(size(child, depth + 1) for child in node.children)
        if size(self) > 200:
            raise ValueError('条件数量过多')
        return self


class Constraint(Contract):
    id: str = Field(min_length=1, max_length=128, pattern=r'^[A-Za-z0-9_-]+$')
    text: str = Field(min_length=1, max_length=8000)
    kind: Literal['required', 'exclusion', 'assumption'] = 'required'
    status: Literal['pending', 'verified', 'unavailable'] = 'pending'
    expression: Optional[ConditionExpression] = None


class AnalysisSpec(Contract):
    schema_version: Literal[1] = 1
    goal: str = Field(min_length=1, max_length=50000)
    source_ids: tuple[str, ...] = ()
    constraints: tuple[Constraint, ...] = Field(default=(), max_length=200)
    entity_grain: str = ''
    time_range: str = ''
    metrics: tuple[dict[str, Any], ...] = ()
    joins: tuple[dict[str, Any], ...] = ()
    output_requirements: tuple[str, ...] = ()
    assumptions: tuple[str, ...] = ()
    clarifications: tuple[dict[str, Any], ...] = ()

    @model_validator(mode='after')
    def unique_constraints(self):
        if len({c.id for c in self.constraints}) != len(self.constraints):
            raise ValueError('条件编号重复')
        if len(set(self.source_ids)) != len(self.source_ids):
            raise ValueError('数据源编号重复')
        return self


class PlanStep(Contract):
    id: str = Field(min_length=1, max_length=128, pattern=r'^[A-Za-z0-9_-]+$')
    title: str = Field(min_length=1, max_length=2000)
    depends_on: tuple[str, ...] = ()
    constraint_ids: tuple[str, ...] = ()
    tool: Literal['sql', 'statistics', 'review']
    arguments: dict[str, Any] = Field(default_factory=dict)
    success_criteria: tuple[str, ...] = ()


class EvidenceItem(Contract):
    id: str = Field(min_length=1, max_length=128, pattern=r'^[A-Za-z0-9_-]+$')
    step_id: str = Field(min_length=1, max_length=128, pattern=r'^[A-Za-z0-9_-]+$')
    source_id: str = ''
    source_version: str = ''
    artifact: str = ''
    sha256: str = Field(default='', pattern=r'^(?:[a-f0-9]{64})?$')
    row_count: Optional[int] = Field(default=None, ge=0)
    truncated: bool = False
    summary: str = Field(default='', max_length=50000)
    limitations: tuple[str, ...] = ()
    metrics: dict[str, Any] = Field(default_factory=dict)
    quality: dict[str, Any] = Field(default_factory=dict)
    columns: tuple[str, ...] = ()
    query_hash: str = Field(default='', pattern=r'^(?:[a-f0-9]{64})?$')


class MetricRef(Contract):
    evidence_id: str = Field(min_length=1, max_length=128, pattern=r'^[A-Za-z0-9_-]+$')
    metric: str = Field(min_length=1, max_length=200)


class Finding(Contract):
    id: str = Field(min_length=1, max_length=128, pattern=r'^[A-Za-z0-9_-]+$')
    statement: str = Field(min_length=1, max_length=50000)
    object_refs: tuple[str, ...] = ()
    evidence_ids: tuple[str, ...] = ()
    counter_evidence_ids: tuple[str, ...] = ()
    missing_checks: tuple[str, ...] = ()
    priority: Literal['low', 'medium', 'high'] = 'low'
    probability: None = None
    metric_refs: tuple[MetricRef, ...] = ()
    constraint_ids: tuple[str, ...] = ()
    counterevidence_checked: bool = False
    alternative_explanations: tuple[str, ...] = ()
    scope: Literal['sample', 'all'] = 'sample'


class ReviewFeedback(Contract):
    finding_id: Optional[str] = None
    outcome: Literal['confirmed_issue', 'excluded_issue', 'insufficient_evidence', 'not_reviewed']
    comment: str = Field(default='', max_length=10000)
