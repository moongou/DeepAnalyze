"""Only real, bounded SQL artifacts can become evidence."""
from pathlib import Path

import pytest

from analysis_assurance.tools import materialize_sql_result, run_workspace


def test_sql_error_cannot_become_evidence(tmp_path):
    with pytest.raises(ValueError, match="查询未成功"):
        materialize_sql_result("[SQL Error]: secret", tmp_path, "s1", "db1")


def test_artifact_escape_is_rejected(tmp_path):
    outside = tmp_path.parent / "private.csv"
    outside.write_text("value\n1\n")
    with pytest.raises(ValueError):
        materialize_sql_result("[SQL OK] rows=1, truncated=false\n[SQL Output] ../private.csv", tmp_path, "s1", "db1")


def test_sql_csv_preserves_codes_and_computes_hash(tmp_path):
    target = tmp_path / "generated" / "rows.csv"
    target.parent.mkdir()
    target.write_text("code,value\n001,3\n002,4\n")
    result = materialize_sql_result(
        "[SQL OK] rows=2, truncated=true\n[SQL Output] generated/rows.csv", tmp_path, "s1", "db1")
    assert result["rows"][0]["code"] == "001"
    assert result["row_count"] == 2
    assert result["truncated"] is True
    assert len(result["sha256"]) == 64
    assert result["limitations"]


def test_workspace_does_not_use_untrusted_owner_as_path(tmp_path):
    a = run_workspace(tmp_path, "alice", "run_123")
    b = run_workspace(tmp_path, "bob", "run_123")
    assert a != b
    with pytest.raises(ValueError):
        run_workspace(tmp_path, "alice", "../private")
