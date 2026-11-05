"""Physical Hub resources remain distinct in account-local knowledge snapshots."""
import ast
from copy import deepcopy
from datetime import datetime
import json
from pathlib import Path
import re

import pytest


def hub_config(resource):
    return {"connection_mode": "hub", "hub_resource_id": resource,
            "hub_task": "analysis", "database": "reports"}


def snapshot(resource, label="Shared reports"):
    return {"source_id": "hub_db_" + resource, "source_label": label, "database": "reports",
            "table_count": 1, "column_count": 1, "relationship_count": 0,
            "tables": [{"name": "table_" + resource, "columns": [
                {"name": "code", "type": "character varying", "length": 24}]}]}


@pytest.fixture
def service(tmp_path):
    def load(owner, filename, default=None):
        target = tmp_path / owner / filename
        return json.loads(target.read_text()) if target.exists() else deepcopy(default)

    def save(owner, filename, value):
        target = tmp_path / owner / filename
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(json.dumps(value, ensure_ascii=False))
        return str(target)

    tree = ast.parse(Path(__file__).with_name("backend.py").read_text())
    names = {"upsert_database_knowledge_source", "build_database_knowledge_context",
             "_sync_database_knowledge_source"}
    functions = [node for node in tree.body if isinstance(node, ast.FunctionDef) and node.name in names]
    module = ast.Module(body=[ast.ImportFrom(module="__future__", names=[ast.alias(name="annotations")], level=0),
                             *functions], type_ignores=[])
    context = {"datetime": datetime, "re": re, "normalize_db_type": lambda value: value,
               "_shorten_text": lambda value, max_len: str(value or "")[:max_len],
               "_safe_iso_ts": lambda value: value, "_load_user_config": load, "_save_user_config": save,
               "build_database_context_snapshot": lambda kind, config: snapshot(config.get("hub_resource_id", "local"))}
    exec(compile(ast.fix_missing_locations(module), "<knowledge-identity>", "exec"), context)
    return context, load, save, tmp_path


def test_same_database_name_does_not_merge_distinct_hub_resources(service):
    context, load, _, _ = service
    for resource in ("one", "two"):
        context["upsert_database_knowledge_source"]("alice", "postgresql", hub_config(resource), snapshot(resource))
    sources = load("alice", "database_knowledge_base.json")["sources"]
    assert {source["source_id"] for source in sources} == {"hub_db_one", "hub_db_two"}
    assert {source["hub_resource_id"] for source in sources} == {"one", "two"}


def test_hub_and_local_resources_with_equal_labels_remain_separate(service):
    context, load, _, _ = service
    upsert = context["upsert_database_knowledge_source"]
    upsert("alice", "postgresql", hub_config("one"), snapshot("one"))
    upsert("alice", "postgresql", {"database": "reports"}, {
        **snapshot("local"), "source_id": "local_one"})
    assert len(load("alice", "database_knowledge_base.json")["sources"]) == 2


def test_context_uses_only_selected_stable_hub_id(service):
    context, _, _, _ = service
    for resource in ("one", "two"):
        context["upsert_database_knowledge_source"]("alice", "postgresql", hub_config(resource), snapshot(resource))
    text = context["build_database_knowledge_context"]("alice", "code", preferred_source_ids=["hub_db_one"])
    assert "table_one" in text and "table_two" not in text


def test_missing_or_empty_selection_never_falls_back_to_another_hub_source(service):
    context, _, _, _ = service
    context["upsert_database_knowledge_source"]("alice", "postgresql", hub_config("one"), snapshot("one"))
    build = context["build_database_knowledge_context"]
    assert build("alice", "code", preferred_source_ids=["hub_db_missing"]) == ""
    assert build("alice", "code", preferred_source_ids=[]) == ""
    assert build("alice", "code", preferred_source_labels=["Different source"]) == ""


def test_legacy_local_label_selection_and_update_remain_compatible(service):
    context, load, save, _ = service
    local = {"host": "localhost", "port": "5432", "database": "reports"}
    original = {**snapshot("local", "Local reports"), "source_id": ""}
    context["upsert_database_knowledge_source"]("alice", "postgresql", local, original)
    context["upsert_database_knowledge_source"]("alice", "postgresql", local, original)
    assert len(load("alice", "database_knowledge_base.json")["sources"]) == 1
    save("alice", "database_connections.json", {"connections": [
        {"id": "local_one", "label": "Local reports", "config": local}]})
    text = context["build_database_knowledge_context"]("alice", "code", preferred_source_ids=["local_one"],
                                                     preferred_source_labels=["Local reports"])
    assert "table_local" in text


def test_sync_binds_owned_reference_and_persists_authoritative_dictionary_snapshot(service):
    from confirmed_dictionary_sources import available_snapshots
    context, load, save, root = service
    save("alice", "database_connections.json", {"connections": [{"id": "owned_one", "dbType": "postgresql",
        "label": "Hub account label", "config": hub_config("one")}]})
    save("alice", "current_database_knowledge_sources.json", {"sources": {"old": {"source_id": "old"}}})
    current, entry = context["_sync_database_knowledge_source"]("alice", "postgresql", hub_config("one"))
    assert current["source_id"] == entry["source_id"] == "owned_one"
    assert current["source_label"] == "Hub account label"
    stored = load("alice", "current_database_knowledge_sources.json")["sources"]
    assert "old" in stored and stored["owned_one"]["hub_resource_id"] == "one"
    observed = available_snapshots(root / "alice")
    assert observed[0]["source_id"] == "owned_one"
    assert observed[0]["tables"][0]["columns"][0]["length"] == 24


def test_sync_refuses_unsaved_or_ambiguous_hub_resource(service):
    context, load, save, _ = service
    sync = context["_sync_database_knowledge_source"]
    with pytest.raises(ValueError):
        sync("alice", "postgresql", hub_config("one"))
    assert load("alice", "database_knowledge_base.json", {}) == {}
    save("alice", "database_connections.json", {"connections": [
        {"id": "one", "config": hub_config("one")}, {"id": "duplicate", "config": hub_config("one")}]})
    with pytest.raises(ValueError):
        sync("alice", "postgresql", hub_config("one"))


def test_updating_a_hub_label_keeps_one_resource_and_does_not_mutate_snapshot(service):
    context, load, _, _ = service
    original = snapshot("one")
    expected = deepcopy(original)
    upsert = context["upsert_database_knowledge_source"]
    upsert("alice", "postgresql", hub_config("one"), original)
    upsert("alice", "postgresql", hub_config("one"), {**original, "source_label": "Renamed"})
    assert original == expected
    sources = load("alice", "database_knowledge_base.json")["sources"]
    assert len(sources) == 1 and sources[0]["source_label"] == "Renamed"
