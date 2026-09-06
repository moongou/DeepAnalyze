"""Deterministic analysis and evidence gates; no model/network required."""
from copy import deepcopy

import pytest

from analysis_assurance.statistics import (
    assess_data_quality, assess_join_cardinality, compare_prices,
    convert_unit, percentile, persistent_anomalies, threshold_sensitivity,
)
from analysis_assurance.semantics import build_evidence_graph, select_semantic_definitions
from analysis_assurance.review import validate_report
from analysis_assurance.reports import render_report
from analysis_assurance.skills import BUILTIN_SKILLS


def fixture_evidence():
    return [{"id": "E1", "source_id": "db1", "step_id": "S1", "status": "verified",
             "artifact_hash": "a" * 64, "query": "select count(*) from items",
             "snapshot_id": "snap1", "metrics": {"count": "10"}, "limitations": []}]


def fixture_inputs():
    spec = {"goal": "核查数量", "constraints": [{"id": "C1", "text": "核查数量"}]}
    steps = [{"id": "S1", "status": "completed", "constraint_ids": ["C1"], "evidence_ids": ["E1"]}]
    findings = [{"id": "F1", "title": "数量核查", "evidence_ids": ["E1"],
                 "constraint_ids": ["C1"], "metric_refs": [{"evidence_id": "E1", "metric": "count"}],
                 "counterevidence_checked": True, "counterevidence": [],
                 "alternative_explanations": ["已核对去重口径"], "limitations": []}]
    return spec, steps, fixture_evidence(), findings


def test_unit_conversion_has_exact_chain():
    result = convert_unit("1.25", "万吨", "kg")
    assert result["value"] == "12500000"
    assert "10000000" in result["chain"]
    assert convert_unit("100000000", "元", "亿元")["value"] == "1"


@pytest.mark.parametrize("value,source,target", [("NaN", "kg", "g"), ("Infinity", "元", "万元"), (1, "kg", "元"), (1, "USD", "元"), (True, "kg", "g")])
def test_invalid_or_cross_dimension_conversion_is_rejected(value, source, target):
    with pytest.raises(ValueError):
        convert_unit(value, source, target)


def test_quality_reports_missing_duplicate_units_and_partial_coverage():
    rows = [{"id": "001", "v": None, "unit": "kg"}, {"id": "001", "v": "2", "unit": "g"}]
    old = deepcopy(rows)
    result = assess_data_quality(rows, required_fields=["v"], key_fields=["id"], unit_fields=["unit"], total_rows=10, truncated=True)
    assert result["missing"]["v"] == 1
    assert result["duplicate_rows"] == 1
    assert result["unit_conflicts"]["unit"] == ["g", "kg"]
    assert result["coverage"] == "0.2"
    assert not result["full_coverage"] and rows == old


def test_empty_data_cannot_claim_full_coverage():
    assert assess_data_quality([])["full_coverage"] is False
    assert assess_data_quality([])["status"] == "insufficient"


def test_join_check_detects_inflation_and_missing_keys():
    assert assess_join_cardinality(10, 20, "many_to_one")["safe"] is False
    assert assess_join_cardinality(10, 20, "one_to_many")["safe"] is False
    assert assess_join_cardinality(10, 10, "many_to_one")["safe"] is True


def test_prices_never_mix_units_or_unmatched_comparable_groups():
    rows = [{"id": str(i), "price": p, "hs": "001", "currency": "CNY", "unit": "kg"} for i, p in enumerate([5, 10, 10, 10])]
    result = compare_prices(rows, group_fields=["hs", "currency", "unit"], minimum_group_size=3)
    assert result[0]["below_threshold"] is True
    assert result[0]["median"] == "10"
    assert result[0]["percentile"] == "0"
    assert compare_prices(rows[:1], group_fields=["hs", "currency", "unit"])[0]["status"] == "insufficient"
    with pytest.raises(ValueError):
        compare_prices(rows, group_fields=["hs"])


def test_persistence_requires_consecutive_calendar_months():
    records = [{"object_id": "A", "period": month, "anomalous": True} for month in ["2025-12", "2026-01", "2026-03"]]
    assert persistent_anomalies(records, minimum_periods=3) == []
    assert persistent_anomalies(records, minimum_periods=2)[0]["periods"] == ["2025-12", "2026-01"]


def test_quantiles_and_sensitivity_are_deterministic():
    assert percentile([1, 3, 5], "0.5") == "3"
    assert threshold_sensitivity([1, 3, 5], [2, 4]) == [{"threshold": "2", "count": 1, "sample_size": 3}, {"threshold": "4", "count": 2, "sample_size": 3}]
    with pytest.raises(ValueError):
        percentile([], "0.5")


def test_relation_graph_requires_actual_evidence_and_never_infers_control():
    edge = {"source": "A", "target": "B", "relation": "shared_address", "evidence_ids": ["E1"], "observed_at": "2026-01-01"}
    graph = build_evidence_graph([edge], fixture_evidence())
    assert graph["edges"][0]["classification"] == "candidate"
    assert graph["edges"][0]["relation"] == "shared_address"
    with pytest.raises(ValueError):
        build_evidence_graph([{**edge, "evidence_ids": ["missing"]}], fixture_evidence())


def test_semantics_prioritizes_reviewed_business_meaning_and_expiry():
    definitions = [{"id": "a", "key": "unit", "source_id": "db1", "kind": "model_inference", "value": "g"},
                   {"id": "b", "key": "unit", "source_id": "db1", "kind": "confirmed_business", "value": "kg", "status": "approved"},
                   {"id": "c", "key": "unit", "source_id": "db1", "kind": "confirmed_business", "value": "t", "status": "approved", "valid_to": "2020-01-01"}]
    assert select_semantic_definitions(definitions, source_id="db1", as_of="2026-01-01")[0]["id"] == "b"


def test_report_validates_execution_provenance_and_metric_binding():
    args = fixture_inputs()
    assert validate_report(*args)["status"] == "verified"
    evidence = [{**args[2][0], "artifact_hash": ""}]
    assert validate_report(args[0], args[1], evidence, args[3])["status"] == "draft"


@pytest.mark.parametrize("change,expected", [
    ({"evidence_ids": ["missing"]}, "draft"),
    ({"metric_refs": [{"evidence_id": "E1", "metric": "invented"}]}, "draft"),
    ({"counterevidence_checked": False}, "conditional"),
    ({"probability": "0.9"}, "draft"),
    ({"scope": "all"}, "draft"),
])
def test_report_gate_blocks_unsupported_findings(change, expected):
    spec, steps, evidence, findings = fixture_inputs()
    limited = [{**evidence[0], "truncated": True}] if "scope" in change else evidence
    assert validate_report(spec, steps, limited, [{**findings[0], **change}])["status"] == expected


def test_report_does_not_repeat_model_numbers_as_validated_facts():
    spec, steps, evidence, findings = fixture_inputs()
    result = render_report(spec, steps, evidence, [{**findings[0], "claim": "共发现999家违法企业"}], {"status": "verified"})
    assert "999" not in result
    assert "count：10" in result
    assert result.count("\n## ") == 8


def test_six_builtin_skills_include_cases_and_boundaries():
    assert len(BUILTIN_SKILLS) == 6
    assert all(skill["cases"] and skill["limitations"] and skill["permissions"] for skill in BUILTIN_SKILLS)
