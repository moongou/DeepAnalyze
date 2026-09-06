"""Source-scoped business definitions and evidence-preserving relation analysis."""
from __future__ import annotations

from datetime import date
from typing import Mapping, Sequence

import networkx as nx

from .review import evidence_is_traceable


SEMANTIC_PRIORITY = {"confirmed_business": 0, "technical_observation": 1, "historical_norm": 2, "model_inference": 3}
CANDIDATE_RELATIONS = frozenset({"shared_address", "similar_name", "shared_phone", "共用地址", "名称相似"})
ALLOWED_RELATIONS = CANDIDATE_RELATIONS | {"trade", "shipment", "declaration", "ownership", "交易", "运输", "申报", "持股"}


def select_semantic_definitions(definitions: Sequence[Mapping], *, source_id: str, as_of: str) -> list[dict]:
    current = date.fromisoformat(as_of)
    def applicable(item):
        valid_from = date.fromisoformat(item["valid_from"]) if item.get("valid_from") else date.min
        valid_to = date.fromisoformat(item["valid_to"]) if item.get("valid_to") else date.max
        approved = item.get("kind") != "confirmed_business" or item.get("status") == "approved"
        return item.get("source_id") == source_id and valid_from <= current <= valid_to and approved and item.get("status") not in {"revoked", "rejected"}
    candidates = [dict(item) for item in definitions if applicable(item)]
    keys = sorted({item["key"] for item in candidates})
    return [min((item for item in candidates if item["key"] == key),
                key=lambda item: (SEMANTIC_PRIORITY.get(item.get("kind"), 99), -date.fromisoformat(item.get("valid_from") or "0001-01-01").toordinal(), str(item.get("id", "")))) for key in keys]


def _edge(relation, evidence):
    refs = tuple(relation.get("evidence_ids", ()))
    if not refs or any(ref not in evidence or not evidence_is_traceable(evidence[ref]) for ref in refs):
        raise ValueError("关系必须引用具有来源版本及产物校验的证据")
    kind = relation.get("relation")
    if kind not in ALLOWED_RELATIONS:
        raise ValueError("关系类型尚未登记；不能从共址或名称相似推断控制关系")
    if not relation.get("source") or not relation.get("target") or not relation.get("observed_at"):
        raise ValueError("关系需要起点、终点和观察日期")
    date.fromisoformat(relation["observed_at"])
    return (str(relation["source"]), str(relation["target"]),
            {"relation": kind, "evidence_ids": list(refs), "observed_at": relation["observed_at"],
             "classification": "candidate" if kind in CANDIDATE_RELATIONS else "observed"})


def build_evidence_graph(relations: Sequence[Mapping], evidence: Sequence[Mapping]) -> dict:
    """Return a JSON graph; the graph establishes connectivity, never culpability."""
    index = {item["id"]: item for item in evidence}
    edges = [_edge(relation, index) for relation in relations]
    graph = nx.MultiDiGraph(edges)
    components = sorted((sorted(nodes) for nodes in nx.weakly_connected_components(graph)), key=lambda nodes: tuple(nodes))
    return {"nodes": sorted(graph.nodes),
            "edges": [{"source": source, "target": target, **dict(data)} for source, target, data in graph.edges(data=True)],
            "components": components,
            "limitations": ["连通性和候选联系不代表控制关系、共同违法或因果关系"]}
