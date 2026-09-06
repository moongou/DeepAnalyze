"""Offline grading must never turn missing work into a passing business result."""
import json
import subprocess
import sys
from pathlib import Path

import pytest

from analysis_assurance.evaluation import (
    compare_baseline, evaluate, load_cases, run_builtin, validate_cases,
)


VERSIONS = {"model": "offline", "prompt": "p1", "knowledge": "k1", "skill": "s1"}
ROOT = Path(__file__).resolve().parents[2]


def case(case_id="s1"):
    return {"id": case_id, "kind": "synthetic", "title": "单位精确换算", "category": "units",
            "call": "convert_unit", "arguments": {"value": "2", "source": "kg", "target": "g"},
            "checks": [{"path": ["result", "value"], "equals": "2000"}]}


def test_cases_include_40_synthetic_and_20_unreviewed_scenarios():
    cases = load_cases()
    assert len([c for c in cases if c["kind"] == "synthetic"]) == 40
    scenarios = [c for c in cases if c["kind"] == "scenario"]
    assert len(scenarios) == 20
    assert all(c["expert_status"] == "pending" and not c["probability_sample"] for c in scenarios)
    assert all(c["checks"] and c["call"] for c in cases if c["kind"] == "synthetic")


def test_only_actual_observations_can_pass():
    result = evaluate([case()], {}, VERSIONS)
    assert result["summary"]["not_executed"] == 1
    assert result["summary"]["automatic_pass_rate"] is None
    good = evaluate([case()], {"s1": {"result": {"value": "2000"}}}, VERSIONS)
    assert good["summary"]["automatic_pass_rate"] == 1.0
    bad = evaluate([case()], {"s1": {"result": {"value": "2"}}}, VERSIONS)
    assert bad["results"][0]["status"] == "failed"


def test_pending_scenarios_are_not_business_or_probability_samples():
    scenario = next(c for c in load_cases() if c["kind"] == "scenario")
    result = evaluate([case(), scenario], {"s1": {"result": {"value": "2000"}}, scenario["id"]: {"status": "passed"}}, VERSIONS)
    assert result["summary"]["needs_expert_review"] == 1
    assert result["summary"]["automatic_pass_rate"] == 1.0
    assert result["business_pass_rate"] is None
    assert result["probability_sample_count"] == 0


def test_missing_paths_and_bool_number_confusion_do_not_pass():
    changed = {**case(), "checks": [{"path": ["result", "value"], "equals": 1}]}
    assert evaluate([changed], {"s1": {"result": {"value": True}}}, VERSIONS)["summary"]["failed"] == 1
    assert evaluate([case()], {"s1": {"result": {}}}, VERSIONS)["summary"]["failed"] == 1


def test_validation_rejects_duplicate_ids_arbitrary_calls_and_missing_provenance():
    with pytest.raises(ValueError): validate_cases([case(), case()])
    with pytest.raises(ValueError): validate_cases([{**case(), "call": "os.system"}])
    with pytest.raises(ValueError): evaluate([case()], {}, {"model": "offline"})
    with pytest.raises(ValueError): evaluate([case()], {"unknown": {}}, VERSIONS)


def test_baseline_comparison_requires_identical_case_definition():
    baseline = evaluate([case()], {"s1": {"result": {"value": "2000"}}}, VERSIONS)
    current = evaluate([case()], {"s1": {"result": {"value": "0"}}}, {**VERSIONS, "prompt": "p2"})
    comparison = compare_baseline(current, baseline)
    assert comparison["regressions"] == ["s1"]
    assert comparison["version_changes"] == {"prompt": {"before": "p1", "after": "p2"}}
    changed = evaluate([{**case(), "title": "changed contract"}], {}, VERSIONS)
    assert compare_baseline(changed, baseline)["incomparable"] == ["s1"]


def test_builtin_executes_real_unit_implementation_and_records_failures():
    observations = run_builtin([case()])
    assert observations["s1"]["result"]["value"] == "2000"
    wrong = {**case(), "arguments": {"value": "2", "source": "kg", "target": "元"}}
    assert run_builtin([wrong])["s1"]["error_type"] == "ValueError"


def test_cli_exit_codes_and_json_output(tmp_path):
    cases_file = tmp_path / "cases.json"
    cases_file.write_text(json.dumps([case()]))
    command = [sys.executable, str(ROOT / "scripts/evaluate_analysis_assurance.py"), "--cases", str(cases_file)]
    incomplete = subprocess.run(command, capture_output=True, text=True)
    assert incomplete.returncode == 3
    assert json.loads(incomplete.stdout)["summary"]["not_executed"] == 1
    passed = subprocess.run([*command, "--run"], capture_output=True, text=True)
    assert passed.returncode == 0
    observations = tmp_path / "observations.json"
    observations.write_text(json.dumps({"s1": {"result": {"value": "0"}}}))
    assert subprocess.run([*command, "--observations", str(observations)], capture_output=True).returncode == 1
    cases_file.write_text("bad json")
    assert subprocess.run(command, capture_output=True).returncode == 2
