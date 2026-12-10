"""Real SQLite contracts for durable, isolated offline business knowledge."""

import json
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import sqlite3
import sys
from threading import Event

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))

from business_knowledge import store as store_module  # noqa: E402
from business_knowledge.models import KnowledgeEntry, KnowledgeImportError, ParseResult  # noqa: E402
from business_knowledge.search import MAX_SEARCH_LIMIT  # noqa: E402
from business_knowledge.store import KnowledgeStore  # noqa: E402


CSV_HEADER = "表名,字段名,字段含义,数据类型,代码含义\n"


def source(tmp_path, name="dictionary.csv", meaning="报关单编号"):
    path = tmp_path / name
    path.write_text(CSV_HEADER + f"CUSTOMS_DECL,DECL_ID,{meaning},VARCHAR(18),001=一般贸易\n", encoding="utf-8")
    return path


@pytest.fixture
def populated(tmp_path):
    knowledge = KnowledgeStore(tmp_path / "knowledge")
    imported = knowledge.ingest_file(source(tmp_path), source_path="海关/报关.csv", namespace="海关")
    assert imported["status"] == "imported"
    return knowledge, imported


def test_empty_reads_and_constructor_do_not_create_files(tmp_path):
    root = tmp_path / "empty"
    knowledge = KnowledgeStore(root)
    assert knowledge.search("报关") == []
    assert knowledge.list_documents() == {"documents": [], "total": 0}
    assert knowledge.is_enabled() is True
    assert knowledge.stats()["documents"] == 0
    assert knowledge.stats()["fts_available"] is True
    assert knowledge.delete_document(1) is False
    assert not root.exists()


def test_import_keeps_provenance_and_structured_values(populated):
    knowledge, imported = populated
    hit = knowledge.search("DECL_ID")[0]
    assert hit["document_id"] == imported["document_id"]
    assert hit["source_path"] == "海关/报关.csv" and hit["namespace"] == "海关"
    assert hit["field_name"] == "DECL_ID" and hit["data_type"] == "VARCHAR(18)"
    assert "报关单编号" in hit["description"] and "001" in hit["code_values"]
    document = knowledge.list_documents()["documents"][0]
    assert document["revision"] == 1 and document["status"] == "ready"
    assert len(document["sha256"]) == 64 and document["byte_size"] > 0
    assert document["parser_version"] and document["updated_at"]


def test_scoped_search_matches_the_requested_metadata_dimension(populated):
    knowledge, _ = populated

    table = knowledge.search_scoped("CUSTOMS", "table")[0]
    assert table["table_name"] == "CUSTOMS_DECL" and table["table_field_total"] == 1
    assert knowledge.search_scoped("DECL", "field")[0]["field_name"] == "DECL_ID"
    assert knowledge.search_scoped("报关单", "meaning")[0]["description"] == "报关单编号"
    assert knowledge.search_scoped("001", "definition")[0]["code_values"] == "001=一般贸易"
    assert knowledge.search_scoped("贸易", "rule") == []
    with pytest.raises(ValueError):
        knowledge.search_scoped("DECL", "unknown")


def test_table_structure_preview_filters_only_table_name_and_returns_all_fields(tmp_path):
    path = tmp_path / "preview.csv"
    matching_rows = "".join(
        f"CUSTOMS_DECL,FIELD_{index},字段 {index},VARCHAR(20),\n"
        for index in range(12)
    )
    path.write_text(
        CSV_HEADER + matching_rows + "OTHER_TABLE,OTHER,报关单资料说明,VARCHAR(20),\n",
        encoding="utf-8",
    )
    knowledge = KnowledgeStore(tmp_path / "knowledge")
    knowledge.ingest_file(path, source_path="海关/预览.csv", namespace="海关")

    preview = knowledge.preview_table_records("customs_decl")
    structure = knowledge.preview_table_structure("CUSTOMS_DECL")

    assert preview == {"table_total": 1, "offset": 0, "limit": 10, "tables": [{"table_name": "CUSTOMS_DECL", "field_total": 12}]}
    assert structure is not None and len(structure["fields"]) == 12
    assert {item["table_name"] for item in structure["fields"]} == {"CUSTOMS_DECL"}
    assert knowledge.preview_table_records("报关单") == {"table_total": 0, "offset": 0, "limit": 10, "tables": []}


def test_table_structure_candidates_page_in_tens_for_short_fuzzy_queries(tmp_path):
    path = tmp_path / "tables.csv"
    path.write_text(
        CSV_HEADER + "".join("A_TABLE_{:02d},FIELD,字段,VARCHAR(20),\n".format(index) for index in range(12)),
        encoding="utf-8",
    )
    knowledge = KnowledgeStore(tmp_path / "knowledge")
    knowledge.ingest_file(path, source_path="海关/候选表.csv", namespace="海关")

    first = knowledge.preview_table_records("a")
    second = knowledge.preview_table_records("a", offset=10)

    assert first["table_total"] == 12 and len(first["tables"]) == 10
    assert [item["table_name"] for item in second["tables"]] == ["A_TABLE_10", "A_TABLE_11"]


def test_duplicate_hash_skips_parsing_and_does_not_duplicate_rows(tmp_path, populated, monkeypatch):
    knowledge, imported = populated
    monkeypatch.setattr(store_module, "parse_file", lambda _: pytest.fail("unchanged file must not be parsed"))
    repeated = knowledge.ingest_file(tmp_path / "dictionary.csv", "海关/报关.csv", "海关")
    assert repeated["status"] == "unchanged" and repeated["document_id"] == imported["document_id"]
    assert knowledge.stats()["documents"] == 1
    assert knowledge.stats()["entries"] == imported["entry_count"]


def test_changed_document_atomically_replaces_previous_entries(tmp_path, populated):
    knowledge, imported = populated
    changed = source(tmp_path, meaning="唯一替代编码")
    updated = knowledge.ingest_file(changed, "海关/报关.csv", "海关")
    assert updated["status"] == "updated" and updated["document_id"] == imported["document_id"]
    assert knowledge.search("报关单编号") == []
    assert knowledge.search("唯一替代编码")
    assert knowledge.list_documents()["documents"][0]["revision"] == 2


def test_failed_revision_retains_last_success_and_can_be_retried(tmp_path, populated, monkeypatch):
    knowledge, imported = populated
    path = source(tmp_path, meaning="新含义")
    original_parser = store_module.parse_file

    def broken_parser(_):
        raise KnowledgeImportError("文件需要修复", code="parse_error")

    monkeypatch.setattr(store_module, "parse_file", broken_parser)
    failed = knowledge.ingest_file(path, "海关/报关.csv", "海关")
    assert failed["status"] == "failed" and failed["entry_count"] == imported["entry_count"]
    assert any("保留" in warning for warning in failed["warnings"])
    assert knowledge.search("DECL_ID") and knowledge.stats()["failed_documents"] == 1
    assert knowledge.list_documents()["documents"][0]["revision"] == 1
    monkeypatch.setattr(store_module, "parse_file", original_parser)
    assert knowledge.ingest_file(path, "海关/报关.csv", "海关")["status"] == "updated"
    assert knowledge.stats()["failed_documents"] == 0


def test_failed_first_import_and_conversion_status_are_visible_and_retryable(tmp_path, monkeypatch):
    knowledge = KnowledgeStore(tmp_path / "kb")
    path = source(tmp_path)
    original = store_module.parse_file

    def convert(_):
        raise KnowledgeImportError("请转换为xlsx", code="needs_conversion")

    monkeypatch.setattr(store_module, "parse_file", convert)
    failed = knowledge.ingest_file(path)
    assert failed["status"] == "needs_conversion" and failed["entry_count"] == 0
    assert knowledge.list_documents(status="needs_conversion")["total"] == 1
    monkeypatch.setattr(store_module, "parse_file", original)
    assert knowledge.ingest_file(path)["status"] == "imported"


def test_import_is_not_truncated_at_800_entries(tmp_path):
    path = tmp_path / "large.csv"
    rows = tuple(f"BIG_TABLE,COL_{i},第{i}列,VARCHAR(20),001=有效\n" for i in range(1205))
    path.write_text(CSV_HEADER + "".join(rows), encoding="utf-8")
    knowledge = KnowledgeStore(tmp_path / "kb")
    result = knowledge.ingest_file(path)
    assert result["entry_count"] >= 1205
    assert knowledge.stats()["fields"] == 1205
    assert knowledge.search("COL_1204")[0]["field_name"] == "COL_1204"


def test_same_path_and_table_are_separate_per_namespace(tmp_path):
    knowledge = KnowledgeStore(tmp_path / "kb")
    path = source(tmp_path)
    first = knowledge.ingest_file(path, "schema.csv", "production")
    second = knowledge.ingest_file(path, "schema.csv", "archive")
    assert first["document_id"] != second["document_id"]
    assert {hit["namespace"] for hit in knowledge.search("DECL_ID")} == {"production", "archive"}
    assert {hit["namespace"] for hit in knowledge.search("DECL_ID", namespace="archive")} == {"archive"}
    assert knowledge.stats()["tables"] == 2
    assert knowledge.stats()["namespaces"] == ["archive", "production"]


@pytest.mark.parametrize("query", ["报关", "一般贸易", "001", "decl_id", "DECL_ID", "CUSTOMS_DECL"])
def test_chinese_identifiers_and_leading_zero_codes_are_searchable(populated, query):
    assert populated[0].search(query)


@pytest.mark.parametrize("query", ['"*', "' OR 1=1; DROP TABLE documents;--", "NEAR(*,99999)", 'field:"bad'])
def test_fts_and_sql_syntax_is_only_literal_data(populated, query):
    knowledge, _ = populated
    knowledge.search(query)
    assert knowledge.stats()["documents"] == 1
    assert knowledge.search("不可能匹配的业务火星语") == []


@pytest.mark.parametrize("kwargs", [{"query": "x" * 1001}, {"query": "x", "limit": MAX_SEARCH_LIMIT + 1}, {"query": "x", "limit": 0}])
def test_search_limits_are_validated(tmp_path, kwargs):
    with pytest.raises(ValueError):
        KnowledgeStore(tmp_path / "kb").search(**kwargs)


def test_search_accepts_up_to_the_configured_limit(tmp_path):
    # 单次检索条数上限已放开并可配置（默认 200）。
    knowledge = KnowledgeStore(tmp_path / "kb")
    assert knowledge.search("x", limit=MAX_SEARCH_LIMIT) == []


def test_configuration_persists_and_accounts_do_not_share_knowledge(tmp_path, populated):
    knowledge, _ = populated
    assert knowledge.set_enabled(False) is False
    assert KnowledgeStore(knowledge.root).is_enabled() is False
    assert knowledge.stats()["enabled"] is False
    assert knowledge.search("DECL_ID")  # Manual inspection remains available when context use is disabled.
    isolated = KnowledgeStore(tmp_path / "other-account")
    assert isolated.search("DECL_ID") == [] and isolated.is_enabled() is True
    with pytest.raises(ValueError):
        knowledge.set_enabled("false")


def test_delete_removes_entries_and_fts_without_affecting_other_documents(tmp_path, populated):
    knowledge, imported = populated
    knowledge.ingest_file(source(tmp_path), "second.csv", "other")
    assert knowledge.delete_document(str(imported["document_id"])) is True
    assert knowledge.delete_document(imported["document_id"]) is False
    assert knowledge.delete_document("invalid") is False
    assert knowledge.search("DECL_ID", namespace="海关") == []
    assert knowledge.search("DECL_ID", namespace="other")
    assert knowledge.stats()["documents"] == 1


def test_backup_and_restore_form_a_standalone_portable_file(tmp_path, populated):
    knowledge, _ = populated
    (knowledge.root / "credentials.json").write_text("PRIVATE_ACCOUNT_SECRET", encoding="utf-8")
    knowledge.set_enabled(False)
    backup = knowledge.backup(tmp_path / "portable.sqlite3")
    assert backup.read_bytes().startswith(b"SQLite format 3")
    assert b"PRIVATE_ACCOUNT_SECRET" not in backup.read_bytes()
    assert not Path(str(backup) + "-wal").exists()
    with sqlite3.connect(backup) as connection:
        assert connection.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
    restored = KnowledgeStore(tmp_path / "restored")
    outcome = restored.restore(backup)
    assert outcome["path"] == str(restored.root / "knowledge.sqlite3")
    assert outcome["appended"] == 1 and outcome["overwritten"] == 0
    assert restored.search("DECL_ID")[0]["source_path"] == "海关/报关.csv"
    assert restored.is_enabled() is False
    with pytest.raises(FileExistsError):
        knowledge.backup(backup)
    assert restored.restore(backup)["overwritten"] == 1


def test_restore_overwrites_identical_sources_and_appends_different_versions(tmp_path):
    backup_store = KnowledgeStore(tmp_path / "backup-store")
    backup_store.ingest_file(source(tmp_path, "same.csv", "完全一致"), "same.csv", "海关")
    backup_store.ingest_file(source(tmp_path, "conflict.csv", "备份版本"), "conflict.csv", "海关")
    backup = backup_store.backup(tmp_path / "portable.sqlite3")

    target = KnowledgeStore(tmp_path / "target")
    target.ingest_file(source(tmp_path, "same-target.csv", "完全一致"), "same.csv", "海关")
    target.ingest_file(source(tmp_path, "same-target.csv", "临时修改"), "same.csv", "海关")
    target.ingest_file(source(tmp_path, "same-target.csv", "完全一致"), "same.csv", "海关")
    target.ingest_file(source(tmp_path, "conflict-target.csv", "当前版本"), "conflict.csv", "海关")

    outcome = target.restore(backup)

    documents = target.list_documents(limit=10)["documents"]
    paths = tuple(item["source_path"] for item in documents)
    same = next(item for item in documents if item["source_path"] == "same.csv")
    assert outcome["overwritten"] == 1 and outcome["appended"] == 1
    assert same["revision"] == 1
    assert "conflict.csv" in paths
    assert any(path.startswith("conflict [备份-") for path in paths)
    assert {hit["description"] for hit in target.search("版本", limit=10)} == {"当前版本", "备份版本"}

    repeated = target.restore(backup)
    assert repeated["overwritten"] == 2 and repeated["appended"] == 0
    assert target.list_documents(limit=10)["total"] == 3


def test_empty_backup_does_not_initialize_source_store(tmp_path):
    knowledge = KnowledgeStore(tmp_path / "empty")
    exported = knowledge.backup(tmp_path / "empty.sqlite3")
    assert exported.exists() and not knowledge.root.exists()
    restored = KnowledgeStore(tmp_path / "restored")
    restored.restore(exported)
    assert restored.stats()["entries"] == 0


def test_restore_rejects_foreign_or_tampered_sqlite_before_writing(tmp_path, populated):
    foreign = tmp_path / "foreign.sqlite3"
    with sqlite3.connect(foreign) as connection:
        connection.execute("CREATE TABLE credentials(secret TEXT)")
    target = KnowledgeStore(tmp_path / "target")
    with pytest.raises(ValueError):
        target.restore(foreign)
    assert not target.root.exists()
    tampered = populated[0].backup(tmp_path / "tampered.sqlite3")
    with sqlite3.connect(tampered) as connection:
        connection.execute("CREATE TRIGGER malicious AFTER DELETE ON documents BEGIN DELETE FROM settings; END")
    with pytest.raises(ValueError):
        target.restore(tampered)
    assert not target.root.exists()


def test_entry_failure_rolls_back_document_and_fts(tmp_path, populated, monkeypatch):
    knowledge, before = populated
    malformed = ParseResult((KnowledgeEntry("field", "new", "new", row_number=-1),))
    monkeypatch.setattr(store_module, "parse_file", lambda _: malformed)
    result = knowledge.ingest_file(source(tmp_path, meaning="changed"), "海关/报关.csv", "海关")
    assert result["status"] == "failed"
    assert knowledge.search("DECL_ID")
    assert knowledge.stats()["entries"] == before["entry_count"]


@pytest.mark.parametrize("namespace,display", [(" ", "ok.csv"), ("x" * 101, "ok.csv"), ("ok", "../secret.csv"), ("ok", "/tmp/secret.csv")])
def test_source_identity_validation_never_reads_display_paths(tmp_path, namespace, display):
    with pytest.raises(ValueError):
        KnowledgeStore(tmp_path / "kb").ingest_file(source(tmp_path), display, namespace)
    assert not (tmp_path / "kb").exists()


def test_parser_version_change_reimports_unchanged_content(tmp_path, populated, monkeypatch):
    knowledge, _ = populated
    monkeypatch.setattr(store_module, "PARSER_VERSION", "next")
    result = knowledge.ingest_file(tmp_path / "dictionary.csv", "海关/报关.csv", "海关")
    assert result["status"] == "updated"
    assert knowledge.list_documents()["documents"][0]["parser_version"] == "next"


def test_pagination_and_status_filters_return_correct_totals(tmp_path):
    knowledge = KnowledgeStore(tmp_path / "kb")
    path = source(tmp_path)
    for index in range(3):
        knowledge.ingest_file(path, f"{index}.csv", "one")
    assert len(knowledge.list_documents(limit=2)["documents"]) == 2
    assert knowledge.list_documents(limit=2, offset=2)["total"] == 3
    assert len(knowledge.list_documents(limit=2, offset=2)["documents"]) == 1
    assert knowledge.list_documents(namespace="two")["total"] == 0


def test_concurrent_first_imports_share_one_atomic_document_revision(tmp_path):
    knowledge = KnowledgeStore(tmp_path / "kb")
    path = source(tmp_path)
    with ThreadPoolExecutor(max_workers=4) as workers:
        results = tuple(workers.map(lambda _: knowledge.ingest_file(path), range(8)))
    assert sum(result["status"] == "imported" for result in results) == 1
    assert sum(result["status"] == "unchanged" for result in results) == 7
    assert knowledge.stats()["documents"] == 1
    assert knowledge.list_documents()["documents"][0]["revision"] == 1


def test_search_uses_fts_index_and_primary_key_lookups(populated):
    from business_knowledge.search import _HIT_SELECT

    knowledge, _ = populated
    with sqlite3.connect(knowledge.db_path) as database:
        plan = database.execute(
            "EXPLAIN QUERY PLAN " + _HIT_SELECT + " AND d.namespace=? ORDER BY entry_fts.rank LIMIT ?",
            ('"decl_id"', "海关", 10),
        ).fetchall()
    details = tuple(row[3].lower() for row in plan)
    assert any("virtual table index" in detail for detail in details)
    assert not any(detail.startswith(("scan e", "scan d")) and "entry_fts" not in detail for detail in details)


def test_failed_import_records_attempted_parser_version_and_file_size(tmp_path):
    knowledge = KnowledgeStore(tmp_path / "kb")
    path = tmp_path / "invalid.xlsx"
    path.write_bytes(b"not-an-excel-file")
    assert knowledge.ingest_file(path)["status"] == "failed"
    document = knowledge.list_documents()["documents"][0]
    assert document["parser_version"] == store_module.PARSER_VERSION
    assert document["byte_size"] == path.stat().st_size


def test_source_symlinks_and_file_size_limit_do_not_replace_ready_content(tmp_path, populated, monkeypatch):
    knowledge, _ = populated
    link = tmp_path / "link.csv"
    link.symlink_to(tmp_path / "dictionary.csv")
    assert knowledge.ingest_file(link, "海关/报关.csv", "海关")["status"] == "failed"
    monkeypatch.setattr(store_module, "MAX_FILE_BYTES", 4)
    result = knowledge.ingest_file(tmp_path / "dictionary.csv", "海关/报关.csv", "海关")
    assert result["status"] == "failed" and knowledge.search("DECL_ID")


def test_backup_reads_consistent_content_from_open_wal_writer(tmp_path, populated):
    knowledge, _ = populated
    with sqlite3.connect(knowledge.db_path) as writer:
        writer.execute("PRAGMA journal_mode=WAL")
        writer.execute("INSERT INTO settings(key,value) VALUES('wal-proof','committed')")
        writer.commit()
        assert Path(str(knowledge.db_path) + "-wal").exists()
        backup = knowledge.backup(tmp_path / "wal-copy.sqlite3")
    with sqlite3.connect(backup) as restored:
        assert restored.execute("SELECT value FROM settings WHERE key='wal-proof'").fetchone()[0] == "committed"
    assert not Path(str(backup) + "-wal").exists()


def test_read_during_first_database_initialization_treats_it_as_empty(tmp_path, monkeypatch):
    from business_knowledge import schema

    knowledge = KnowledgeStore(tmp_path / "kb")
    path = source(tmp_path)
    started, resume = Event(), Event()
    initialize = schema._initialize

    def paused_initialize(connection):
        started.set()
        assert resume.wait(5)
        initialize(connection)

    monkeypatch.setattr(schema, "_initialize", paused_initialize)
    with ThreadPoolExecutor(max_workers=1) as workers:
        result = workers.submit(knowledge.ingest_file, path)
        assert started.wait(5)
        try:
            observed = knowledge.stats()
        finally:
            resume.set()
        assert result.result(timeout=5)["status"] == "imported"
    assert observed["documents"] == 0
