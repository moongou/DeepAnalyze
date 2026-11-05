"""Hub dispatch must cover the existing execution and knowledge entry points."""
import ast
from pathlib import Path
import sys
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

CONFIG = {"connection_mode": "hub", "hub_resource_id": "reports", "database": "reporting"}


def function(name, extra=None):
    tree = ast.parse(Path(__file__).with_name("backend.py").read_text())
    node = next(node for node in tree.body if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name == name)
    node.decorator_list = []
    module = ast.Module(body=[ast.ImportFrom(module="__future__", names=[ast.alias(name="annotations")], level=0), node], type_ignores=[])
    def local_engine(*args):
        raise AssertionError("Hub config must never use a local database engine")
    namespace = {"_TABLE_PREVIEW_MAX_ROWS": 10, "_RECONCILIATION_SAMPLE_ROWS": 10, "_FULL_SYNC_MAX_SAMPLE_ROWS": 10,
                 "_NON_SQLALCHEMY_TYPES": set(), "build_db_engine": local_engine,
                 "normalize_db_type": lambda value: value,
                 "get_db_protocol_type": lambda value: value,
                 "_saved_database_preview_source": lambda *args: ("postgresql", CONFIG, "Reports"),
                 **(extra or {})}
    exec(compile(ast.fix_missing_locations(module), "<hub-routing-test>", "exec"), namespace)
    return namespace[name]


@pytest.mark.parametrize("name,method,args", [
    ("build_database_context_snapshot", "snapshot", ("postgresql", CONFIG)),
    ("build_database_schema_graph", "schema_graph", ("postgresql", CONFIG)),
    ("find_database_tables_for_preview", "find_tables", ("alice", "one", "报关单", ("DECL",))),
    ("preview_database_table_rows", "preview_table", ("alice", "one", "public.DECL")),
    ("explore_database_for_reconciliation", "explore", ("alice", "one", 2)),
])
def test_all_metadata_and_preview_functions_dispatch_to_hub(monkeypatch, name, method, args):
    fake = Mock(return_value={"sentinel": "Hub result"})
    monkeypatch.setitem(sys.modules, "hub_database", SimpleNamespace(**{method: fake}))
    assert function(name)(*args) == {"sentinel": "Hub result"}
    assert fake.call_args.args[:2] == ("postgresql", CONFIG)


def test_full_sync_publishes_existing_dictionary_source_and_exposes_sample_failure(monkeypatch):
    records = ({"name": "public.t", "columns": [{"name": "id"}], "sample_state": "unavailable"},)
    monkeypatch.setitem(sys.modules, "hub_database", SimpleNamespace(full_sync_tables=lambda *args: (records, 1)))
    store = SimpleNamespace(sync_database_snapshot=Mock(return_value={"tables_synced": 1}))
    result = function("sync_database_for_knowledge")("alice", "one", 1, store)
    assert result["tables_synced"] == 1 and not result["complete"]
    assert result["failed_tables"] == 1
    assert store.sync_database_snapshot.call_args.args[:2] == ("one", "Reports")


def test_analysis_sql_dispatch_uses_existing_readonly_statement_validator(monkeypatch, tmp_path):
    fake = Mock(return_value="[SQL OK] route=Hub")
    monkeypatch.setitem(sys.modules, "hub_sql_runtime", SimpleNamespace(execute_analysis=fake))
    validate = Mock(return_value=["SELECT 1"])
    result = function("execute_sql_safe", {"_parse_readonly_sql_statements": validate})(
        "SELECT 1", str(tmp_path), {"id": "one", "db_type": "postgresql", "config": CONFIG})
    assert result == "[SQL OK] route=Hub"
    fake.call_args.args[3]("SELECT 1")
    validate.assert_called_once_with("SELECT 1", allow_multiple=True)


def test_runtime_model_provider_retains_selected_hub_task_and_resource(monkeypatch):
    captured = []
    monkeypatch.setitem(sys.modules, "hub_resources", SimpleNamespace(openai_client=lambda **kwargs: captured.append(kwargs) or object()))
    provider = {"hub_task": "parser", "hub_resource_id": "model-two"}
    _, model, normalized = function("get_runtime_llm")(provider)
    assert model == "hub-route"
    assert captured[0]["provider"] == provider
    assert normalized["hub_resource_id"] == "model-two"
