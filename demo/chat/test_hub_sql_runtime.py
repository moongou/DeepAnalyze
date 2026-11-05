"""Hub query publication preserves truncation and never invents empty columns."""
import json
import sys
from types import SimpleNamespace

import pytest

import hub_sql_runtime as runtime


@pytest.fixture
def query(monkeypatch):
    result = {"columns": ["code", "amount"], "rows": [{"code": "001", "amount": "1.230"}],
              "row_count": 1, "truncated": True, "max_rows": 50, "columns_complete": True}
    calls = []
    def fake(*args, **kwargs):
        calls.append((args, kwargs))
        return dict(result)
    monkeypatch.setitem(sys.modules, "hub_database", SimpleNamespace(query=fake))
    return result, calls


def test_analysis_materializes_hub_result_with_honest_limit(tmp_path, query):
    from dataset_artifacts import preview_dataset
    source = {"id": "hub_db_one", "db_type": "postgresql", "label": "Reports", "config": {}}
    text = runtime.execute_analysis("SELECT code, amount FROM t", str(tmp_path), source,
                                    lambda sql: [sql], max_rows=50000)
    assert "[SQL OK]" in text and "truncated=true" in text and "Hub" in text
    target = next((tmp_path / "generated").glob("*.parquet"))
    assert preview_dataset(target)["rows"] == [{"code": "001", "amount": "1.230"}]
    assert query[1][0][1]["max_rows"] == 50000


def test_empty_result_without_field_metadata_fails_without_publishing(tmp_path, query):
    query[0].update(columns=[], rows=[], row_count=0, columns_complete=False)
    with pytest.raises(ValueError, match="字段"):
        runtime.execute_analysis("SELECT * FROM t", str(tmp_path),
                                 {"db_type": "mysql", "config": {}}, lambda sql: [sql])
    assert not list(tmp_path.rglob("*.parquet"))


@pytest.mark.parametrize("format", ["csv", "json", "parquet"])
def test_manual_export_keeps_hub_row_limit(tmp_path, query, format):
    body = {"db_type": "postgresql", "config": {}, "sql": "SELECT * FROM t",
            "format": format, "dataset_name": "report", "username": "alice"}
    result = runtime.execute_manual(body, lambda sql: sql, lambda *args: str(tmp_path))
    assert result["success"] and result["truncated"] is True
    assert result["max_rows"] == 50
    assert (tmp_path / ("report." + format)).exists()
    if format == "json":
        assert json.loads((tmp_path / "report.json").read_text())[0]["code"] == "001"


def test_preview_does_not_create_files_and_uses_server_limit(tmp_path, query):
    response = runtime.execute_manual({"preview": True, "db_type": "mysql", "config": {},
        "sql": "SELECT * FROM t", "max_rows": 10}, lambda sql: sql, lambda *args: str(tmp_path))
    assert response["rows"][0]["code"] == "001"
    assert not list(tmp_path.iterdir())


@pytest.mark.parametrize("body", [{"dataset_name": "../escape"}, {"format": "invalid"},
    {"format": "parquet", "mode": "append"}])
def test_manual_export_rejects_invalid_parameters_before_query(tmp_path, query, body):
    with pytest.raises(ValueError):
        runtime.execute_manual({"db_type": "mysql", "config": {}, "sql": "SELECT 1", **body},
                               lambda sql: sql, lambda *args: str(tmp_path))
    assert query[1] == []


def test_readonly_validation_is_mandatory_before_hub_invocation(tmp_path, query):
    def reject(sql):
        raise ValueError("只读 SQL")
    with pytest.raises(ValueError, match="只读"):
        runtime.execute_manual({"sql": "DELETE FROM t"}, reject, lambda *args: str(tmp_path))
    assert query[1] == []
