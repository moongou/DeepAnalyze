"""Authenticated offline knowledge imports, isolation, limits and lifecycle."""

import asyncio
import gzip
from io import BytesIO
import json
from pathlib import Path
import sqlite3
import sys

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from openpyxl import Workbook

sys.path.insert(0, str(Path(__file__).resolve().parent))

from business_knowledge import api, api_limits  # noqa: E402
from business_knowledge.search import MAX_SEARCH_LIMIT  # noqa: E402
from business_knowledge.store import KnowledgeStore  # noqa: E402
from business_knowledge.interpretation import LLMLayoutInterpreter  # noqa: E402


PREFIX = "/api/business-knowledge"
CSV = (
    "表名,字段名,字段含义,数据类型,代码含义\n"
    "CUSTOMS_DECL,DECL_ID,报关单编号,VARCHAR(18),唯一编号\n"
    "CUSTOMS_DECL,TRADE_MODE,贸易方式,VARCHAR(4),0110=一般贸易\n"
).encode("utf-8")
AUTH = {"Authorization": "Bearer alice-token"}


@pytest.fixture
def service(tmp_path):
    def resolve_user(request):
        return {"Bearer alice-token": "alice", "Bearer bob-token": "bob"}.get(
            request.headers.get("Authorization")
        )

    app = FastAPI()
    app.add_middleware(api.BusinessKnowledgeBodyLimitMiddleware)
    app.include_router(api.create_router(lambda user: tmp_path / user, resolve_user))
    with TestClient(app) as client:
        yield client, tmp_path


def upload(client, files=None, **kwargs):
    return client.post(
        PREFIX + "/import",
        files=files or [("files", ("dictionary.csv", CSV, "text/csv"))],
        headers=AUTH, **kwargs,
    )


@pytest.mark.parametrize("method,path", [
    ("get", "/stats"), ("get", "/documents"), ("get", "/search?q=DECL_ID"),
    ("get", "/table-record-preview?q=CUSTOMS_DECL"),
    ("get", "/table-record-preview/structure?table_name=CUSTOMS_DECL"),
    ("get", "/table-options?q=报关单&source_id=source-1"),
    ("get", "/table-preview?table_id=CUSTOMS_DECL&source_id=source-1"),
    ("post", "/import"), ("post", "/settings"),
    ("delete", "/documents/unknown"), ("get", "/export"), ("post", "/restore"),
])
def test_all_endpoints_require_authentication(service, method, path):
    client, root = service
    assert client.request(method, PREFIX + path).status_code == 401
    assert not (root / "default").exists()


@pytest.mark.parametrize("method,path,payload", [
    ("post", "/reconciliation/runs", {"source_id": "source-1"}),
    ("post", "/reconciliation/full-sync", {"source_id": "source-1"}),
    ("get", "/reconciliation/runs/0123456789abcdef0123456789abcdef", None),
    ("post", "/reconciliation/runs/0123456789abcdef0123456789abcdef/apply", {"finding_ids": ["item-1"]}),
])
def test_reconciliation_endpoints_require_authentication(service, method, path, payload):
    client, root = service
    assert client.request(method, PREFIX + path, json=payload).status_code == 401
    assert not (root / "default").exists()


def test_uploaded_knowledge_belongs_only_to_token_owner(service):
    client, root = service
    response = upload(client, data={"username": "bob", "namespace": "海关"})
    assert response.status_code == 200
    assert response.json()["summary"]["imported"] == 1
    assert client.get(PREFIX + "/stats?username=bob", headers=AUTH).json()["stats"]["documents"] == 1
    other = client.get(PREFIX + "/stats", headers={"Authorization": "Bearer bob-token"})
    assert other.json()["stats"]["documents"] == 0
    assert (root / "alice" / "business_knowledge").exists()


def test_import_search_pagination_and_settings(service):
    client, _ = service
    imported = upload(client).json()
    assert imported["summary"] == {
        "total": 1, "imported": 1, "updated": 0, "unchanged": 0,
        "failed": 0, "needs_conversion": 0,
    }
    assert upload(client).json()["summary"]["unchanged"] == 1
    assert client.get(PREFIX + "/stats", headers=AUTH).json()["stats"]["fields"] >= 2
    listed = client.get(PREFIX + "/documents?limit=1&offset=0", headers=AUTH).json()
    assert listed["total"] == 1 and len(listed["documents"]) == 1
    assert client.get(PREFIX + "/documents?offset=1", headers=AUTH).json()["documents"] == []
    found = client.get(PREFIX + "/search?q=DECL_ID", headers=AUTH).json()["results"]
    assert found and "DECL_ID" in json.dumps(found)
    scoped = client.get(PREFIX + "/search?q=DECL&scope=field&limit=50", headers=AUTH).json()["results"]
    assert scoped and scoped[0]["field_name"] == "DECL_ID"
    assert client.get(PREFIX + "/search?q=DECL&scope=unknown", headers=AUTH).status_code == 422
    response = client.post(PREFIX + "/settings", json={"enabled": False}, headers=AUTH)
    assert response.json() == {"success": True, "enabled": False}
    assert client.get(PREFIX + "/stats", headers=AUTH).json()["stats"]["enabled"] is False


def test_table_record_preview_lists_candidates_then_returns_all_selected_table_fields(service):
    client, _ = service
    rows = "".join(
        f"CUSTOMS_DECL,FIELD_{index},字段 {index},VARCHAR(20),\n"
        for index in range(12)
    )
    payload = (
        "表名,字段名,字段含义,数据类型,代码含义\n" + rows
        + "OTHER_TABLE,OTHER,CUSTOMS_DECL 仅出现在字段解释,VARCHAR(20),\n"
    ).encode("utf-8")
    assert upload(client, files=[("files", ("preview.csv", payload, "text/csv"))]).status_code == 200

    response = client.get(PREFIX + "/table-record-preview?q=customs_decl", headers=AUTH)
    structure_response = client.get(PREFIX + "/table-record-preview/structure?table_name=CUSTOMS_DECL", headers=AUTH)

    assert response.status_code == 200
    assert response.json()["table_total"] == 1 and response.json()["limit"] == 10
    assert response.json()["tables"] == [{"table_name": "CUSTOMS_DECL", "field_total": 12}]
    structure = structure_response.json()["structure"]
    assert structure_response.status_code == 200
    assert structure["table_name"] == "CUSTOMS_DECL" and structure["field_total"] == 12
    assert {item["field_name"] for item in structure["fields"]} == {"FIELD_{}".format(index) for index in range(12)}


def test_table_record_preview_pages_all_fuzzy_table_name_candidates(service):
    client, _ = service
    rows = "".join(
        "A_TABLE_{:02d},FIELD,字段,VARCHAR(20),\n".format(index) for index in range(12)
    )
    payload = ("表名,字段名,字段含义,数据类型,代码含义\n" + rows).encode("utf-8")
    assert upload(client, files=[("files", ("tables.csv", payload, "text/csv"))]).status_code == 200

    first = client.get(PREFIX + "/table-record-preview?q=a&offset=0", headers=AUTH).json()
    second = client.get(PREFIX + "/table-record-preview?q=a&offset=10", headers=AUTH).json()

    assert first["table_total"] == 12 and len(first["tables"]) == 10
    assert first["tables"][0]["table_name"] == "A_TABLE_00"
    assert second["offset"] == 10 and [item["table_name"] for item in second["tables"]] == ["A_TABLE_10", "A_TABLE_11"]


def test_table_options_map_chinese_knowledge_to_a_saved_source_and_preview_only_ten_rows(tmp_path):
    calls = []

    def resolve_user(request):
        return "alice" if request.headers.get("Authorization") == "Bearer alice-token" else None

    def find_tables(username, source_id, query, known_table_names):
        calls.append(("find", username, source_id, query, known_table_names))
        return [{
            "id": "CUSTOMS_DECL", "table_name": "CUSTOMS_DECL", "schema": "",
            "display_name": "CUSTOMS_DECL", "comment": "报关单表头", "match_sources": ["离线业务知识"],
        }]

    def preview_table(username, source_id, table_id):
        calls.append(("preview", username, source_id, table_id))
        return {
            "source_id": source_id, "source_label": "海关库", "table_id": table_id,
            "display_name": "CUSTOMS_DECL", "columns": ["DECL_ID", "TRADE_MODE"],
            "rows": [{"DECL_ID": str(index), "TRADE_MODE": "0110"} for index in range(12)],
            "row_limit": 10,
        }

    app = FastAPI()
    app.include_router(api.create_router(
        lambda user: tmp_path / user, resolve_user,
        find_tables=find_tables, preview_table=preview_table,
    ))
    with TestClient(app) as client:
        assert upload(client).status_code == 200
        options = client.get(PREFIX + "/table-options?q=报关单&source_id=source-1", headers=AUTH)
        preview = client.get(PREFIX + "/table-preview?table_id=CUSTOMS_DECL&source_id=source-1", headers=AUTH)

    assert options.json()["tables"][0]["table_name"] == "CUSTOMS_DECL"
    assert preview.status_code == 200
    assert len(preview.json()["preview"]["rows"]) == 10
    assert calls[0] == ("find", "alice", "source-1", "报关单", ("CUSTOMS_DECL",))
    assert calls[1] == ("preview", "alice", "source-1", "CUSTOMS_DECL")


def test_database_reconciliation_requires_confirmation_before_appending_observed_schema(tmp_path):
    calls = []

    def resolve_user(request):
        return "alice" if request.headers.get("Authorization") == "Bearer alice-token" else None

    def explore_database(username, source_id, sample_rows):
        calls.append((username, source_id, sample_rows))
        return {
            "source_id": source_id, "source_label": "生产报关库", "tables_available": 1, "table_limit": 50,
            "tables": [{
                "name": "CUSTOMS_DECL", "table_name": "CUSTOMS_DECL", "comment": "报关单表头", "sample_rows": 20,
                "columns": [{"name": "DECL_ID", "type": "VARCHAR(24)", "nullable": False, "is_pk": True,
                             "comment": "申报编号", "profile": {"null_count": 0, "distinct_count": 20}}],
                "foreign_keys": [],
            }],
        }

    app = FastAPI()
    app.include_router(api.create_router(
        lambda user: tmp_path / user, resolve_user, explore_database=explore_database,
    ))
    with TestClient(app) as client:
        assert upload(client).status_code == 200
        before = client.get(PREFIX + "/documents", headers=AUTH).json()["total"]
        created = client.post(PREFIX + "/reconciliation/runs", json={"source_id": "source-1"}, headers=AUTH)
        assert created.status_code == 200
        report = created.json()["report"]
        assert report["status"] == "pending" and client.get(PREFIX + "/documents", headers=AUTH).json()["total"] == before
        proposal = next(item for item in report["findings"] if item["action"] == "append_observation")
        applied = client.post(
            PREFIX + "/reconciliation/runs/{}/apply".format(report["id"]),
            json={"finding_ids": [proposal["id"]]}, headers=AUTH,
        )
        after = client.get(PREFIX + "/documents", headers=AUTH).json()["total"]

    assert calls == [("alice", "source-1", 10)]
    assert applied.status_code == 200 and applied.json()["result"]["applied"] == 1
    assert after == before + 1


def test_full_database_sync_writes_a_current_snapshot_without_replacing_uploaded_sources(tmp_path):
    calls = []

    def resolve_user(request):
        return "alice" if request.headers.get("Authorization") == "Bearer alice-token" else None

    def sync_database(username, source_id, sample_rows, store):
        calls.append((username, source_id, sample_rows))
        return store.sync_database_snapshot(source_id, "生产报关库", ({
            "name": "CUSTOMS_DECL", "table_name": "CUSTOMS_DECL", "comment": "报关单表头",
            "sample_rows": 1, "sample_state": "read", "primary_key": ["DECL_ID"],
            "columns": [{"name": "DECL_ID", "type": "VARCHAR(24)", "nullable": False, "is_pk": True, "comment": "申报编号"}],
            "foreign_keys": [], "unique_constraints": [], "indexes": [],
        },), sample_rows, 1) | {"failed_tables": 0, "failed_table_examples": [], "complete": True}

    app = FastAPI()
    app.include_router(api.create_router(
        lambda user: tmp_path / user, resolve_user, sync_database=sync_database,
    ))
    with TestClient(app) as client:
        assert upload(client).status_code == 200
        result = client.post(PREFIX + "/reconciliation/full-sync", json={"source_id": "source-1", "sample_rows": 1}, headers=AUTH)
        documents = client.get(PREFIX + "/documents?limit=10", headers=AUTH).json()["documents"]
        found = client.get(PREFIX + "/search?q=DECL_ID", headers=AUTH).json()["results"]

    assert result.status_code == 200 and result.json()["sync"]["fields_synced"] == 1
    assert calls == [("alice", "source-1", 1)]
    assert any(item["source_path"].endswith("/current.json") for item in documents)
    assert any(item["confidence"] == "database_observed" for item in found)


def test_export_cleans_only_temporary_copy_and_delete_is_scoped(service, monkeypatch):
    client, root = service
    identifier = upload(client).json()["results"][0]["document_id"]
    export_dir = root / "exports"
    export_dir.mkdir()
    monkeypatch.setattr(api.tempfile, "tempdir", str(export_dir))
    (root / "alice" / "credentials.json").write_text("TOP_SECRET", encoding="utf-8")
    response = client.get(PREFIX + "/export", headers=AUTH)
    assert response.status_code == 200 and response.content.startswith(b"\x1f\x8b")
    assert b"TOP_SECRET" not in response.content
    assert response.headers["content-type"].startswith("application/gzip")
    assert "attachment" in response.headers["content-disposition"]
    assert list(export_dir.iterdir()) == []
    backup = root / "backup.sqlite3.gz"
    backup.write_bytes(response.content)
    assert gzip.decompress(response.content).startswith(b"SQLite format 3")
    other = {"Authorization": "Bearer bob-token"}
    assert client.delete(PREFIX + "/documents/" + str(identifier), headers=other).status_code == 404
    assert client.delete(PREFIX + "/documents/" + str(identifier), headers=AUTH).status_code == 200
    assert client.delete(PREFIX + "/documents/" + str(identifier), headers=AUTH).status_code == 404
    assert client.get(PREFIX + "/stats", headers=AUTH).json()["stats"]["documents"] == 0


def test_restore_merges_uploaded_sqlite_without_overwriting_different_source_versions(service):
    client, _ = service
    original = upload(client)
    assert original.json()["summary"]["imported"] == 1
    backup = client.get(PREFIX + "/export", headers=AUTH).content
    changed = "表名,字段名,字段含义,数据类型\nCUSTOMS_DECL,DECL_ID,当前版本,VARCHAR(18)\n".encode("utf-8")
    response = upload(client, files=[("files", ("dictionary.csv", changed, "text/csv"))])
    assert response.json()["summary"]["updated"] == 1

    restored = client.post(
        PREFIX + "/restore", files={"backup": ("business-knowledge.sqlite3.gz", backup, "application/gzip")}, headers=AUTH,
    )

    assert restored.status_code == 200
    assert restored.json()["restore"]["appended"] == 1
    listed = client.get(PREFIX + "/documents?limit=10", headers=AUTH).json()["documents"]
    assert any(item["source_path"].startswith("dictionary [备份-") for item in listed)
    descriptions = {hit["description"] for hit in client.get(PREFIX + "/search?q=DECL_ID&limit=10", headers=AUTH).json()["results"]}
    assert {"当前版本", "报关单编号"}.issubset(descriptions)


def test_xlsx_upload_preserves_folder_identity_and_namespace(service):
    client, _ = service
    workbook = Workbook()
    for row in (("表名", "字段名", "字段含义", "数据类型"), ("TAX", "TAX_ID", "税单编号", "VARCHAR(20)")):
        workbook.active.append(row)
    content = BytesIO()
    workbook.save(content)
    response = upload(
        client, files=[("files", ("tax.xlsx", content.getvalue()))],
        data={"namespace": "税务", "relative_paths": json.dumps(["税务/税单/tax.xlsx"])},
    )
    assert response.status_code == 200
    result = response.json()["results"][0]
    assert result["source_path"] == "税务/税单/tax.xlsx" and result["namespace"] == "税务"
    assert result["status"] == "imported"
    assert client.get(PREFIX + "/documents?namespace=missing", headers=AUTH).json()["total"] == 0


def test_browser_auto_import_uses_parsing_model_layout_and_never_accepts_extracted_values(tmp_path):
    workbook = Workbook()
    workbook.active.append(["甲", "乙", "丙"])
    workbook.active.append(["T_ORDER", "ORDER_ID", "BIGINT"])
    content = BytesIO()
    workbook.save(content)
    workbook.close()
    providers = []

    def factory(config):
        providers.append(config)
        return LLMLayoutInterpreter(lambda *_: json.dumps({"sheets": [{
            "sheet_name": "Sheet", "layout_type": "fields", "header_row": 1,
            "column_roles": {"0": "table_name", "1": "field_name", "2": "data_type"},
            "confidence": 0.95,
        }]}), "api-test")

    app = FastAPI()
    app.include_router(api.create_router(
        lambda user: tmp_path / user,
        lambda request: "alice" if request.headers.get("Authorization") == "Bearer alice-token" else None,
        factory,
    ))
    with TestClient(app) as client:
        response = upload(
            client, files=[("files", ("ambiguous.xlsx", content.getvalue()))],
            data={"understanding": "auto", "model_provider": json.dumps({
                "baseUrl": "http://127.0.0.1:8000/v1", "model": "parser",
            })},
        )
        hits = client.get(PREFIX + "/search?q=ORDER_ID", headers=AUTH).json()["results"]

    assert response.status_code == 200 and providers[0]["model"] == "parser"
    assert hits[0]["table_name"] == "T_ORDER" and hits[0]["confidence"] == "llm_interpreted"


def test_browser_auto_import_falls_back_when_parsing_model_configuration_is_invalid(tmp_path):
    workbook = Workbook()
    workbook.active.append(["未知列甲", "未知列乙"])
    workbook.active.append(["值甲", "值乙"])
    content = BytesIO()
    workbook.save(content)
    workbook.close()

    def broken_factory(_config):
        raise ValueError("private configuration detail")

    app = FastAPI()
    app.include_router(api.create_router(
        lambda user: tmp_path / user,
        lambda request: "alice" if request.headers.get("Authorization") == "Bearer alice-token" else None,
        broken_factory,
    ))
    with TestClient(app) as client:
        response = upload(
            client, files=[("files", ("ambiguous.xlsx", content.getvalue()))],
            data={"understanding": "auto", "model_provider": "{}"},
        )

    result = response.json()["results"][0]
    assert response.status_code == 200 and result["status"] == "imported"
    assert any("规则解析" in warning for warning in result["warnings"])
    assert "private configuration detail" not in response.text


def test_one_bad_file_does_not_cancel_other_files(service):
    client, _ = service
    response = upload(client, files=[
        ("files", ("good.csv", CSV)), ("files", ("empty.csv", b"")),
        ("files", ("program.exe", b"MZ")), ("files", ("invalid.xlsx", b"not a workbook")),
    ])
    assert response.status_code == 200
    summary = response.json()["summary"]
    assert summary["total"] == 4 and summary["imported"] == 1 and summary["failed"] == 3
    assert all(result["error"] for result in response.json()["results"][1:])


@pytest.mark.parametrize("relative_path", [
    "../secret.csv", "/tmp/secret.csv", "x/../../secret.csv", "C:\\secret.csv",
    "C:secret.csv", "x\\..\\secret.csv", "x\x00.csv", "", "//server/share/file.csv",
])
def test_rejects_unsafe_relative_paths_without_importing(service, relative_path):
    client, _ = service
    assert upload(client, data={"relative_paths": json.dumps([relative_path])}).status_code == 422
    assert client.get(PREFIX + "/stats", headers=AUTH).json()["stats"]["documents"] == 0


@pytest.mark.parametrize("relative_paths", ["not-json", "{}", "[]", '[1]', '["a.csv", "b.csv"]'])
def test_validates_relative_path_schema(service, relative_paths):
    client, _ = service
    assert upload(client, data={"relative_paths": relative_paths}).status_code == 422


@pytest.mark.parametrize("payload", [{}, {"enabled": "false"}, {"enabled": 1}, {"enabled": True, "username": "bob"}])
def test_settings_requires_a_strict_boolean_schema(service, payload):
    client, _ = service
    assert client.post(PREFIX + "/settings", json=payload, headers=AUTH).status_code == 422


@pytest.mark.parametrize("path", [
    "/documents?limit=101", "/documents?offset=-1", "/documents?status=unknown",
    "/search?q=", "/search?q=" + "x" * 1001, "/documents?namespace=" + "x" * 101,
])
def test_query_parameters_are_bounded(service, path):
    client, _ = service
    assert client.get(PREFIX + path, headers=AUTH).status_code == 422


def test_search_accepts_up_to_the_configured_limit(service):
    # 单次检索条数上限已放开并可配置（默认 200），超过上限仍然拒绝。
    client, _ = service
    accepted = client.get(PREFIX + f"/search?q=x&limit={MAX_SEARCH_LIMIT}", headers=AUTH)
    assert accepted.status_code == 200
    assert client.get(PREFIX + f"/search?q=x&limit={MAX_SEARCH_LIMIT + 1}", headers=AUTH).status_code == 422


def test_request_file_and_file_count_limits_are_enforced(service, monkeypatch):
    client, _ = service
    monkeypatch.setattr(api_limits, "MAX_FILE_BYTES", 8)
    assert upload(client).status_code == 413
    monkeypatch.setattr(api_limits, "MAX_FILES_PER_BATCH", 1)
    assert upload(client, files=[("files", ("a.csv", b"1")), ("files", ("b.csv", b"1"))]).status_code == 413
    monkeypatch.setattr(api_limits, "MAX_REQUEST_BYTES", 100)
    assert upload(client).status_code == 413


def test_upload_requires_multipart_and_namespace_is_bounded(service):
    client, _ = service
    assert client.post(PREFIX + "/import", data={"files": "data"}, headers=AUTH).status_code == 415
    assert upload(client, data={"namespace": "x" * 101}).status_code == 422
    assert upload(client, data={"namespace": " "}).status_code == 422


@pytest.mark.parametrize("username", ["", ".", "..", "../alice", "a/b", "a\\b", "C:alice", "a\x00b"])
def test_invalid_authenticated_username_cannot_select_a_directory(tmp_path, username):
    app = FastAPI()
    app.include_router(api.create_router(lambda user: tmp_path / user, lambda request: username))
    with TestClient(app) as client:
        assert client.get(PREFIX + "/stats").status_code == 401
    assert list(tmp_path.iterdir()) == []


def test_resolver_errors_do_not_disclose_internal_paths(tmp_path):
    def broken_resolver(request):
        raise ValueError("/private/token/secret")

    app = FastAPI()
    app.include_router(api.create_router(lambda user: tmp_path / user, broken_resolver))
    with TestClient(app) as client:
        response = client.get(PREFIX + "/stats")
    assert response.status_code == 401 and "/private" not in response.text


def test_rate_limit_is_per_user_and_returns_retry_after(service, monkeypatch):
    client, _ = service
    monkeypatch.setattr(api_limits, "READ_REQUESTS_PER_MINUTE", 2)
    assert client.get(PREFIX + "/stats", headers=AUTH).status_code == 200
    assert client.get(PREFIX + "/stats", headers=AUTH).status_code == 200
    limited = client.get(PREFIX + "/stats", headers=AUTH)
    assert limited.status_code == 429 and int(limited.headers["retry-after"]) > 0
    assert client.get(PREFIX + "/stats", headers={"Authorization": "Bearer bob-token"}).status_code == 200


def test_store_failure_is_reported_without_exposing_details(service, monkeypatch):
    client, _ = service

    def broken_stats(self):
        raise OSError("/private/secret.sqlite")

    monkeypatch.setattr(KnowledgeStore, "stats", broken_stats)
    response = client.get(PREFIX + "/stats", headers=AUTH)
    assert response.status_code == 503 and "/private" not in response.text


def test_chunked_body_limit_works_without_content_length(monkeypatch):
    monkeypatch.setattr(api_limits, "MAX_REQUEST_BYTES", 5)
    sent = ()
    chunks = iter((b"abc", b"def"))

    async def receive():
        chunk = next(chunks)
        return {"type": "http.request", "body": chunk, "more_body": chunk == b"abc"}

    async def send(message):
        nonlocal sent
        sent = (*sent, message)

    async def app(scope, receive, send):
        await receive()
        await receive()

    scope = {"type": "http", "method": "POST", "path": PREFIX + "/import", "headers": []}
    asyncio.run(api.BusinessKnowledgeBodyLimitMiddleware(app)(scope, receive, send))
    assert sent[0]["status"] == 413


def test_body_middleware_does_not_change_existing_analysis_endpoints(monkeypatch):
    monkeypatch.setattr(api_limits, "MAX_REQUEST_BYTES", 1)
    app = FastAPI()
    app.add_middleware(api.BusinessKnowledgeBodyLimitMiddleware)

    @app.post("/api/analysis")
    async def analysis():
        return {"success": True}

    with TestClient(app) as client:
        assert client.post("/api/analysis", content=b"existing analysis input").status_code == 200


def test_anonymous_upload_is_rejected_before_multipart_parsing(service, monkeypatch):
    client, _ = service

    async def unexpected_parse(request):
        raise AssertionError("anonymous body must not be parsed")

    monkeypatch.setattr(api, "_upload_form", unexpected_parse)
    response = client.post(PREFIX + "/import", files=[("files", ("dictionary.csv", CSV))])
    assert response.status_code == 401


def test_real_chunked_multipart_is_rejected_with_413(service, monkeypatch):
    client, _ = service
    monkeypatch.setattr(api_limits, "MAX_REQUEST_BYTES", 180)
    body = (
        b'--boundary\r\nContent-Disposition: form-data; name="files"; filename="sample.csv"\r\n'
        b'Content-Type: text/csv\r\n\r\n' + CSV + b"\r\n--boundary--\r\n"
    )
    chunks = (body[index:index + 50] for index in range(0, len(body), 50))
    response = client.post(
        PREFIX + "/import", content=chunks,
        headers={**AUTH, "Content-Type": "multipart/form-data; boundary=boundary"},
    )
    assert response.status_code == 413
    assert client.get(PREFIX + "/stats", headers=AUTH).json()["stats"]["documents"] == 0


def test_stream_copy_bounds_files_even_without_size_metadata(tmp_path, monkeypatch):
    from starlette.datastructures import UploadFile
    from fastapi import HTTPException

    monkeypatch.setattr(api_limits, "MAX_FILE_BYTES", 5)
    file = UploadFile(BytesIO(b"oversized"), filename="unknown.csv")
    with pytest.raises(HTTPException) as error:
        api._copy_upload(file, tmp_path / "copy.csv")
    assert error.value.status_code == 413


def test_unexpected_import_error_is_redacted_and_batch_continues(service, monkeypatch):
    client, _ = service
    original = KnowledgeStore.ingest_file

    def ingest_file(self, path, source_path="", namespace="default"):
        if source_path == "broken.csv":
            raise OSError("/private/secret/internal.sqlite")
        return original(self, path, source_path=source_path, namespace=namespace)

    monkeypatch.setattr(KnowledgeStore, "ingest_file", ingest_file)
    response = upload(client, files=[
        ("files", ("broken.csv", CSV)), ("files", ("good.csv", CSV)),
    ])
    assert response.status_code == 200
    assert response.json()["summary"]["failed"] == 1
    assert response.json()["summary"]["imported"] == 1
    assert "/private" not in response.text


def test_invalid_and_oversized_json_settings_are_rejected(service):
    client, _ = service
    assert client.post(PREFIX + "/settings", content=b"{}", headers=AUTH).status_code == 422
    headers = {**AUTH, "Content-Type": "application/json"}
    assert client.post(PREFIX + "/settings", content=b"not-json", headers=headers).status_code == 422
    assert client.post(PREFIX + "/settings", content=b"x" * 4097, headers=headers).status_code == 413


def test_export_failure_cleans_temporary_directory(service, monkeypatch):
    client, root = service
    export_dir = root / "exports"
    export_dir.mkdir()
    monkeypatch.setattr(api.tempfile, "tempdir", str(export_dir))

    def broken_backup(self, destination):
        raise OSError("/private/secret.sqlite")

    monkeypatch.setattr(KnowledgeStore, "backup", broken_backup)
    response = client.get(PREFIX + "/export", headers=AUTH)
    assert response.status_code == 503 and "/private" not in response.text
    assert list(export_dir.iterdir()) == []


def test_import_requests_have_an_independent_user_quota(service, monkeypatch):
    client, _ = service
    monkeypatch.setattr(api_limits, "IMPORT_REQUESTS_PER_MINUTE", 1)
    assert upload(client).status_code == 200
    assert upload(client).status_code == 429
    assert client.get(PREFIX + "/stats", headers=AUTH).status_code == 200


def test_rate_limiter_reclaims_expired_users_and_serializes_concurrent_requests(monkeypatch):
    from concurrent.futures import ThreadPoolExecutor
    from unittest.mock import patch
    from fastapi import HTTPException

    monkeypatch.setattr(api_limits, "MAX_RATE_KEYS", 1)
    limiter = api_limits.make_rate_limiter()
    with patch.object(api_limits.time, "monotonic", side_effect=(0, 0, 61)):
        limiter("alice", 10)
        with pytest.raises(HTTPException) as error:
            limiter("bob", 10)
        assert error.value.status_code == 429
        limiter("bob", 10)
    concurrent_limiter = api_limits.make_rate_limiter()

    def attempt(_):
        try:
            concurrent_limiter("alice", 5)
            return True
        except HTTPException:
            return False

    with ThreadPoolExecutor(max_workers=8) as pool:
        assert sum(pool.map(attempt, range(30))) == 5


@pytest.mark.parametrize("content_length", ["-1", "invalid", "1" * 21])
def test_invalid_content_length_is_rejected_before_processing(service, content_length):
    client, _ = service
    headers = {**AUTH, "Content-Length": content_length}
    assert client.post(PREFIX + "/import", content=b"", headers=headers).status_code == 400


def test_upload_temp_copy_preserves_safe_original_basename():
    from types import SimpleNamespace

    def ingest(path, **kwargs):
        assert path.name == "CUSTOMS.csv"
        return {"status": "imported"}

    store = SimpleNamespace(ingest_file=ingest)
    file = api.UploadFile(BytesIO(CSV), filename="tables/CUSTOMS.csv")
    assert api._ingest_upload(store, file, "tables/CUSTOMS.csv", "default")["status"] == "imported"
