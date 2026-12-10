"""表业务描述：取文与出处、模型输出的校验、合并、存储与版本、整理任务、分析时的注入段、接口的账户隔离。"""

from io import BytesIO
import json
from pathlib import Path
import re
import sys
import threading
import time

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from openpyxl import Workbook

sys.path.insert(0, str(Path(__file__).resolve().parent))

from table_descriptions import DescriptionStore, OrganizeBusy, OrganizeService  # noqa: E402
from table_descriptions import api, context, extract, service  # noqa: E402
from table_catalog_service import IndexReaders  # noqa: E402

PREFIX = "/api/table-descriptions"
AUTH = {"Authorization": "Bearer alice-token"}
MD = """# 报关数据表说明

## dwd_cus_decl_d
业务名称：报关单明细表。
本表每一行对应一票报关单的一个商品项，统计报关单数量时必须按 decl_no 去重。
金额单位为美元，金额为 0 表示尚未成交。
字段说明：
- decl_no：报关单号，18 位。
- trade_mode：贸易方式，代码 0110 表示一般贸易。

## dwd_cus_manifest_d
业务名称：舱单表。
一行对应一份舱单，提单号 bill_of_lading_no 必须与报关单的提单号一致。
"""


def _docx(paragraphs, rows=()):
    from docx import Document

    document = Document()
    for text in paragraphs:
        document.add_paragraph(text)
    if rows:
        table = document.add_table(rows=len(rows), cols=len(rows[0]))
        for row, values in zip(table.rows, rows):
            for cell, text in zip(row.cells, values):
                cell.text = text
    buffer = BytesIO()
    document.save(buffer)
    return buffer.getvalue()


def _xlsx(sheet_rows, title="字段字典"):
    book = Workbook()
    sheet = book.active
    sheet.title = title
    for row in sheet_rows:
        sheet.append(row)
    buffer = BytesIO()
    book.save(buffer)
    return buffer.getvalue()


def _fake_model(_owner, system, prompt):
    """按资料里的表名行分表（“## 表名”或以标识符开头的行）：引文取该表后面的第一句原文；
    另编一张资料里没有的表，用来核对校验会把它丢掉。"""
    body = prompt.split("\n\n", 1)[1]
    tables, current = [], None
    for line in body.splitlines():
        header = re.match(r"(?:##\s+)?([A-Za-z_][A-Za-z0-9_]{2,})(.*)$", line)
        if header:
            current = {"name": header.group(1), "business_name": "", "aliases": [], "summary": "", "grain": "",
                       "caliber": "", "caveats": "", "fields": [], "quotes": []}
            tables.append(current)
            if len(header.group(2).strip()) >= 6:
                current["quotes"].append(header.group(2).strip())
        elif current is not None and line.strip():
            if line.startswith("业务名称："):
                current["business_name"] = line[len("业务名称："):].strip("。")
                current["quotes"].append(line)
            elif line.startswith("- "):
                name, _, meaning = line[2:].partition("：")
                current["fields"].append({"name": name.strip(), "meaning": meaning.strip(), "codes": ""})
            elif not current["summary"]:
                current["summary"] = line
                current["quotes"].append(line)
    tables.append({"name": "made_up_table", "business_name": "", "aliases": [], "summary": "资料里没有这张表", "grain": "",
                   "caliber": "", "caveats": "", "fields": [], "quotes": ["资料里没有这张表"]})
    return json.dumps({"tables": tables, "notes": []}, ensure_ascii=False)


def _service(root, generate=_fake_model):
    return OrganizeService(
        lambda owner: DescriptionStore(Path(root) / owner / "table_descriptions"), generate,
        lambda _owner: "测试解析模型", global_limit=4,
    )


@pytest.fixture
def stack(tmp_path):
    def resolve_user(request):
        return {"Bearer alice-token": "alice", "Bearer bob-token": "bob"}.get(request.headers.get("Authorization"))

    sources = {"src-1": ("报关库", ["cus.dwd_cus_decl_d", "dwd_cus_manifest_d", "dwd_cus_decl_d_ext"])}

    def link_resolver(owner, norms):
        found = {}
        for source_id, (label, names) in sources.items():
            for physical in names:
                short = physical.rsplit(".", 1)[-1].casefold()
                for norm in norms:
                    if norm == short:
                        found.setdefault(norm, []).append({"source_id": source_id, "physical": physical, "label": label})
        return found

    def validate_link(owner, source_id, physical):
        if source_id not in sources:
            raise ValueError("数据源不存在或不属于当前账户。")

    app = FastAPI()
    app.include_router(api.create_router(
        lambda owner: tmp_path / owner, resolve_user, _service(tmp_path), link_resolver, validate_link,
        lambda _owner: "测试解析模型",
    ))
    with TestClient(app) as client:
        yield client, tmp_path


def _wait_job(client, job_id, headers=AUTH):
    for _attempt in range(200):
        job = client.get(f"{PREFIX}/jobs/{job_id}", headers=headers).json()["job"]
        if job["status"] not in ("queued", "running"):
            return job
        time.sleep(0.05)
    raise AssertionError("整理任务没有结束")


def _upload_md(client, text=MD, headers=AUTH):
    response = client.post(f"{PREFIX}/documents", files=[("files", ("表说明.md", text.encode("utf-8"), "text/markdown"))], headers=headers)
    assert response.status_code == 200, response.text
    return response.json()["results"][0]["id"]


# ---- 取文与出处 ----

def test_reads_word_excel_csv_and_markdown_with_anchors():
    word = extract.read_document("说明.docx", _docx(["报关单说明"], rows=[("dwd_cus_decl_d", "报关单明细表"), ("dwd_cus_manifest_d", "舱单表")]))
    assert [segment["anchor"] for segment in word] == ["paragraph:1", "paragraph:2#L1", "paragraph:2#L2"]
    assert word[1]["text"] == "dwd_cus_decl_d | 报关单明细表"

    book = extract.read_document("字典.xlsx", _xlsx([["表名", "字段名", "含义"], ["dwd_cus_decl_d", "decl_no", "报关单号"]]))
    assert [segment["anchor"] for segment in book] == ["sheet:字段字典:row:1", "sheet:字段字典:row:2"]
    assert book[0]["text"] == "表名 | 字段名 | 含义"

    csv = extract.read_document("字典.csv", "表名,字段\ndwd_cus_decl_d,decl_no\n".encode("utf-8"))
    assert [segment["anchor"] for segment in csv] == ["row:1", "row:2"]
    notes = extract.read_document("说明.md", MD.encode("utf-8"))
    assert [segment["anchor"] for segment in notes][:5] == ["line:1", "line:3", "line:4", "line:5", "line:6"]
    assert notes[0] == {"anchor": "line:1", "text": "# 报关数据表说明"}
    assert notes[3]["text"].startswith("本表每一行")


def test_pdf_and_legacy_word_are_rejected_with_a_hint():
    with pytest.raises(extract.DocumentError, match="不做 PDF 识别"):
        extract.read_document("说明.pdf", b"%PDF-1.4")
    with pytest.raises(extract.DocumentError, match="另存为 .docx"):
        extract.read_document("说明.doc", b"\xd0\xcf\x11\xe0")
    with pytest.raises(extract.DocumentError, match="不支持此格式"):
        extract.read_document("说明.exe", b"MZ")
    with pytest.raises(extract.DocumentError, match="空的"):
        extract.read_document("说明.txt", b"")


def test_oversized_text_is_rejected_instead_of_truncated():
    with pytest.raises(extract.DocumentError, match="12 万字符"):
        extract.read_document("大文件.txt", ("字" * 120_001).encode("utf-8"))
    with pytest.raises(extract.DocumentError, match="没有可读取的文字"):
        extract.read_document("空白.txt", "   \n\n".encode("utf-8"))


def test_chunks_respect_the_limit_and_break_at_headings():
    segments = [{"anchor": f"line:{number}", "text": text} for number, text in enumerate(
        ["## 第一张表", "说明" * 200, "## 第二张表", "内容" * 200], 1)]
    chunks = extract.chunk_segments(segments, 500)
    assert [chunk["segments"][0][0] for chunk in chunks] == ["line:1", "line:3"]
    assert [segment[0] for segment in chunks[0]["segments"]] == ["line:1", "line:2"]
    long_line = [{"anchor": "paragraph:1", "text": "句。" * 600}]
    pieces = extract.chunk_segments(long_line, 300)
    assert all(len(chunk["text"]) <= 500 for chunk in pieces) and len(pieces) == 3
    assert pieces[0]["segments"][0][0] == "paragraph:1#1"


# ---- 模型输出的校验 ----

def test_invented_names_and_paraphrased_quotes_are_dropped():
    text = "dwd_cus_decl_d 报关单明细表。decl_no 报关单号。trade_mode 贸易方式。"
    payload = {"tables": [
        {"name": "dwd_cus_decl_d", "summary": "报关单", "quotes": ["报关单明细表。"],
         "fields": [{"name": "decl_no", "meaning": "报关单号"}, {"name": "decl_no_ext", "meaning": "编的"},
                    {"name": "not_in_text", "meaning": "编的"}]},
        {"name": "not_in_text", "summary": "编的表", "quotes": ["报关单"]},
        {"name": "dwd_cus_manifest_d", "summary": "编的表", "quotes": ["报关单明细表"]},
        {"name": "dwd_cus_decl_d2", "summary": "前后缀不算", "quotes": ["报关单明细表。"]},
        {"name": "trade_mode", "summary": "引文是改写过的", "quotes": ["贸易的方式", "a"]},
        {"name": "dwd_cus_decl_d", "summary": "同一张表写了两遍，第二遍忽略", "quotes": ["报关单明细表。"]},
    ]}
    tables, dropped = extract.validate_tables(payload, text)
    assert [table["name"] for table in tables] == ["dwd_cus_decl_d"]
    assert [field["name"] for field in tables[0]["fields"]] == ["decl_no"]
    assert dropped == {"bad_name": 3, "no_evidence": 1, "bad_field": 2, "bad_quote": 2}


def test_identifier_inside_a_longer_name_does_not_count():
    assert not extract._mentions("decl_no_ext 报关单号", "decl_no")
    assert extract._mentions("按 `DECL_NO` 去重", "decl_no")
    assert extract.normalize_name("`Cus.DWD_Cus_Decl_D`") == "dwd_cus_decl_d"


def test_merge_only_fills_gaps_and_unions_fields_and_evidence():
    first = extract.validate_tables({"tables": [{"name": "t_order", "summary": "订单", "quotes": ["订单表说明文档"],
                                                  "fields": [{"name": "order_no", "meaning": "订单号"}]}]}, "t_order 订单表说明文档 order_no 订单号")[0]
    second = extract.validate_tables({"tables": [{"name": "t_order", "summary": "另一种说法", "grain": "一行一个订单",
                                                   "quotes": ["订单表说明文档", "粒度说明文档"],
                                                   "fields": [{"name": "order_no", "meaning": "重复"}, {"name": "amount", "meaning": "金额"}]}]},
                                     "t_order 订单表说明文档 粒度说明文档 order_no amount 金额")[0]
    first[0]["evidence"] = [{"anchor": "line:1", "quote": "订单表说明文档"}]
    second[0]["evidence"] = [{"anchor": "line:1", "quote": "订单表说明文档"}, {"anchor": "line:2", "quote": "粒度说明文档"}]
    merged = extract.merge_tables({"t_order": first[0]}, second)["t_order"]
    assert merged["summary"] == "订单" and merged["grain"] == "一行一个订单"
    assert [field["name"] for field in merged["fields"]] == ["order_no", "amount"]
    assert merged["fields"][0]["meaning"] == "订单号"
    assert [item["quote"] for item in merged["evidence"]] == ["订单表说明文档", "粒度说明文档"]


def test_organize_document_locates_evidence_and_can_be_stopped():
    calls = []

    def generate(system, prompt):
        calls.append(prompt)
        return _fake_model("alice", system, prompt)

    result = extract.organize_document(extract.read_document("说明.md", MD.encode("utf-8")), generate, chunk_chars=800)
    assert [table["name"] for table in result["tables"]] == ["dwd_cus_decl_d", "dwd_cus_manifest_d"]
    declaration = result["tables"][0]
    assert declaration["business_name"] == "报关单明细表" and declaration["grain"] == ""
    assert {field["name"] for field in declaration["fields"]} == {"decl_no", "trade_mode"}
    assert declaration["evidence"] == [{"anchor": "line:4", "quote": "业务名称：报关单明细表。"},
                                       {"anchor": "line:5", "quote": "本表每一行对应一票报关单的一个商品项，统计报关单数量时必须按 decl_no 去重。"}]
    assert result["dropped"] == {"bad_name": 1, "no_evidence": 0, "bad_field": 0, "bad_quote": 0}
    assert len(calls) == 1  # 整份资料不到一块

    with pytest.raises(extract.OrganizeStopped):
        extract.organize_document(extract.read_document("说明.md", MD.encode("utf-8")), generate, should_stop=lambda: True)


# ---- 存储 ----

def test_import_is_deduplicated_by_content(tmp_path):
    store = DescriptionStore(tmp_path)
    first = store.import_document("说明.md", MD.encode("utf-8"))
    again = store.import_document("说明-副本.md", MD.encode("utf-8"))
    assert again["duplicate"] is True and again["id"] == first["id"]
    assert len(store.documents()) == 1 and (tmp_path / "sources" / (first["sha256"] + ".md")).is_file()
    assert [segment["anchor"] for segment in store.document_segments(first["id"])[:3]] == ["line:1", "line:3", "line:4"]
    assert store.segment_text(first["id"], "line:4") == "业务名称：报关单明细表。"
    assert store.segment_text(first["id"], "line:40") == ""
    assert store.delete_document(first["id"]) and store.document(first["id"]) is None
    assert not (tmp_path / "sources" / (first["sha256"] + ".md")).exists()


def _organized_store(tmp_path):
    store = DescriptionStore(tmp_path)
    document = store.import_document("说明.md", MD.encode("utf-8"))
    result = extract.organize_document(store.document_segments(document["id"]), lambda system, prompt: _fake_model("a", system, prompt))
    counts = store.apply_organized(document, result["tables"], result["notes"], result["dropped"], "测试解析模型")
    assert counts == {"created": 2, "updated": 0, "skipped_confirmed": 0}
    return store, document, result


def test_organized_tables_are_drafts_and_confirmed_content_is_never_overwritten(tmp_path):
    store, document, result = _organized_store(tmp_path)
    listing = store.list_tables()
    assert listing["total"] == 2
    declaration = store.get_table(next(item["id"] for item in listing["items"] if item["name"] == "dwd_cus_decl_d"))
    assert declaration["status"] == "draft" and declaration["origin"] == "model" and declaration["version"] == 1
    assert declaration["evidence"][0]["filename"] == "说明.md" and declaration["evidence"][0]["anchor"] == "line:4"
    assert "报关单明细表" in declaration["evidence"][0]["context"]

    # 再次整理：已确认的内容原样保留；草稿只补空缺，内容变了版本号才增加。
    saved = store.update_table(declaration["id"], {**declaration["content"], "summary": "人工改过的摘要"})
    assert saved["status"] == "confirmed" and saved["version"] == 2
    result["tables"][0]["summary"] = "模型的新说法"
    result["tables"][1]["caveats"] = "提单号可能重复"
    counts = store.apply_organized(document, result["tables"], [], {}, "测试解析模型")
    assert counts == {"created": 0, "skipped_confirmed": 1, "updated": 1}
    assert store.get_table(declaration["id"])["content"]["summary"] == "人工改过的摘要"
    manifest = next(item for item in store.list_tables()["items"] if item["name"] == "dwd_cus_manifest_d")
    assert store.get_table(manifest["id"])["content"]["caveats"] == "提单号可能重复"
    assert store.get_table(manifest["id"])["version"] == 2
    assert [version["version"] for version in saved["versions"]] == [2, 1]
    assert len(store.get_table(manifest["id"])["evidence"]) == 2  # 同一份资料的同一条引文不重复记


def test_status_link_restore_and_delete(tmp_path):
    store, _document, _result = _organized_store(tmp_path)
    table_id = store.list_tables()["items"][0]["id"]
    store.set_status(table_id, "confirmed")
    assert store.get_table(table_id)["status"] == "confirmed"
    store.set_status(table_id, "draft")
    assert store.get_table(table_id)["status"] == "draft"
    store.update_table(table_id, {"name": "dwd_cus_decl_d_new", "summary": "改名后的描述"})
    assert store.restore(table_id, 1)["content"]["name"] == "dwd_cus_decl_d"
    assert store.get_table(table_id)["name"] == "dwd_cus_decl_d" and store.get_table(table_id)["version"] == 5
    with pytest.raises(ValueError, match="表名不能为空"):
        store.update_table(table_id, {"name": " "})
    bindings = store.link(table_id, "src-9", "cus.custom_table")
    assert bindings == [{"source_id": "src-9", "physical": "cus.custom_table"}]
    with pytest.raises(ValueError, match="无效"):
        store.link(table_id, "", "custom_table")
    assert store.unlink(table_id, "src-9") == []
    assert store.delete_table(table_id) and store.get_table(table_id) is None
    assert store.delete_table(table_id) is False


def test_search_finds_tables_by_alias_and_field_meaning(tmp_path):
    store, _document, _result = _organized_store(tmp_path)
    assert store.list_tables("舱单")["total"] == 1
    assert store.list_tables("贸易方式")["total"] == 1
    assert store.list_tables("decl_no")["total"] == 1
    assert store.list_tables("不存在的词")["total"] == 0
    assert store.list_tables("", "confirmed")["total"] == 0
    assert store.stats()["tables"] == {"draft": 2, "confirmed": 0}


def test_export_and_import_round_trip(tmp_path):
    store, _document, _result = _organized_store(tmp_path)
    table_id = store.list_tables()["items"][0]["id"]
    store.update_table(table_id, {**store.get_table(table_id)["content"], "caliber": "按申报日期统计"})
    store.link(table_id, "src-1", "cus.dwd_cus_decl_d")
    payload = store.export()
    other = DescriptionStore(tmp_path / "other")
    assert other.restore_export(payload) == {"created": 2, "updated": 0, "skipped": 0}
    copied = other.get_table(next(item["id"] for item in other.list_tables()["items"] if item["name"] == payload["tables"][0]["name"]))
    assert copied["content"]["caliber"] == "按申报日期统计" and copied["status"] == "confirmed"
    assert copied["bindings"] == [{"source_id": "src-1", "physical": "cus.dwd_cus_decl_d"}]
    assert copied["evidence"] and copied["evidence"][0]["document_id"] == "" and copied["evidence"][0]["context"] == ""
    assert other.restore_export(payload)["skipped"] == 2
    with pytest.raises(ValueError, match="不是表描述的导出文件"):
        other.restore_export({"format": "other"})


def test_deleting_the_document_keeps_evidence_text(tmp_path):
    store, document, _result = _organized_store(tmp_path)
    table = store.get_table(store.list_tables()["items"][0]["id"])
    store.delete_document(document["id"])
    kept = store.get_table(table["id"])
    assert kept["evidence"][0]["filename"] == "说明.md" and kept["evidence"][0]["document_id"] == ""
    assert kept["evidence"][0]["quote"] and kept["evidence"][0]["context"] == ""


# ---- 整理任务 ----

def test_job_stops_after_the_first_model_failure_and_the_rest_can_be_retried(tmp_path):
    calls = []

    def generate(owner, system, prompt):
        calls.append(prompt)
        if len(calls) == 2:
            raise RuntimeError("model down")
        return _fake_model(owner, system, prompt)

    store = DescriptionStore(tmp_path)
    first = store.import_document("一.md", MD.encode("utf-8"))
    second = store.import_document("二.md", MD.encode("utf-8") + "\n补充说明。".encode("utf-8"))
    third = store.import_document("三.md", (MD + "\n补充说明二。").encode("utf-8"))
    jobs = OrganizeService(lambda _owner: store, generate, lambda _owner: "测试解析模型")
    job = jobs.start("alice", [first["id"], second["id"], third["id"]])
    for _attempt in range(400):
        state = store.job(job["id"])
        if state["status"] not in ("queued", "running"):
            break
        time.sleep(0.05)
    assert state["status"] == "failed" and "model down" not in state["error"] and "本批其余资料没有整理" in state["error"]
    assert [item["status"] for item in state["documents"]] == ["done", "failed", "pending"]
    assert store.document(second["id"])["status"] == "failed"
    assert store.document(first["id"])["status"] == "organized"
    assert len(calls) == 2  # 失败后没有继续请求模型

    retry = jobs.start("alice", [second["id"], third["id"]])
    for _attempt in range(400):
        state = store.job(retry["id"])
        if state["status"] not in ("queued", "running"):
            break
        time.sleep(0.05)
    assert state["status"] == "done" and [item["status"] for item in state["documents"]] == ["done", "done"]
    assert store.list_tables()["total"] == 2  # 三份资料说的是同样的两张表


def test_active_job_blocks_a_second_one_and_stale_jobs_are_released(tmp_path):
    release = threading.Event()
    started = threading.Event()

    def generate(owner, system, prompt):
        started.set()
        release.wait(5)
        return _fake_model(owner, system, prompt)

    store = DescriptionStore(tmp_path)
    document = store.import_document("说明.md", MD.encode("utf-8"))
    jobs = OrganizeService(lambda _owner: store, generate, lambda _owner: "测试解析模型")
    job = jobs.start("alice", [document["id"]])
    assert started.wait(5)
    assert store.active_job()["id"] == job["id"]
    with pytest.raises(OrganizeBusy):
        jobs.start("alice", [document["id"]])
    jobs.cancel("alice", job["id"])
    release.set()
    for _attempt in range(200):
        if store.job(job["id"])["status"] not in ("queued", "running"):
            break
        time.sleep(0.05)
    state = store.job(job["id"])
    assert state["status"] in ("cancelled", "done")
    assert store.active_job() is None

    stale = store.create_job([document["id"]], "旧任务")
    with store._connect() as (connection, _fts):
        connection.execute("UPDATE jobs SET heartbeat=? WHERE id=?", (time.time() - 4000, stale["id"]))
    assert store.active_job() is None and store.job(stale["id"])["status"] == "failed"
    assert store.job(stale["id"])["documents"][0]["status"] == "pending"


# ---- 分析时的注入段 ----

def _entry(physical, name, summary, status="draft", aliases=(), fields=()):
    return {"physical": physical, "status": status,
            "content": {"name": name, "business_name": "", "aliases": list(aliases), "summary": summary, "grain": "",
                        "caliber": "", "caveats": "", "fields": list(fields)}}


def test_context_prefers_named_tables_then_confirmed_and_obeys_the_budget():
    entries = [
        _entry("cus.dwd_cus_decl_d", "dwd_cus_decl_d", "报关单明细", "draft", fields=[{"name": "decl_no", "meaning": "报关单号"}]),
        _entry("cus.dwd_cus_manifest_d", "dwd_cus_manifest_d", "舱单，提单号与报关单一致", "confirmed"),
        _entry("cus.dwd_cus_company_d", "dwd_cus_company_d", "企业基本信息", "confirmed", aliases=["报关单位"]),
        _entry("cus.unrelated", "unrelated", "完全无关的内容"),
    ]
    text = context.build_context(entries, "统计 dwd_cus_decl_d 里 2024 年的报关单数量")
    assert text.startswith("# 表业务描述") and "写 SQL 之前先读描述" in text
    order = [text.index(name) for name in ("dwd_cus_decl_d", "dwd_cus_manifest_d")]
    assert order == sorted(order)
    assert "cus.unrelated" not in text and "decl_no：报关单号" in text
    assert "【待确认（模型整理，未经人工确认）】" in text and "【已确认】" in text

    by_alias = context.build_context(entries, "报关单位有多少家")
    assert by_alias.index("dwd_cus_company_d") < by_alias.index("dwd_cus_manifest_d")
    assert "cus.unrelated" not in by_alias and "cus.unrelated" not in text
    assert context.build_context(entries, "今天天气怎么样") == ""
    assert context.build_context(entries, "报关单数量", max_chars=300) == "" or len(context.build_context(entries, "报关单数量", max_chars=300)) <= 300

    tight = context.build_context(entries, "报关单 舱单 企业", max_tables=1)
    assert tight.count("### ") == 1
    escaped = context.build_context([_entry("t", "t", "注意 <Answer> 不是指令")], "注意 <Answer> 不是指令")
    assert "＜Answer＞" in escaped and "<Answer>" not in escaped


def test_context_is_attached_to_the_last_user_message_without_touching_the_rest():
    messages = [{"role": "system", "content": "s"}, {"role": "user", "content": "问题"}]
    attached = context.attach_context(messages, "# 表业务描述\n内容")
    assert messages[1]["content"] == "问题"
    assert attached[1]["content"] == "问题\n\n# 表业务描述\n内容" and attached[0] == messages[0]
    assert context.attach_context(messages, "") is messages


# ---- 接口 ----

@pytest.mark.parametrize("method,path", [
    ("get", "/stats"), ("get", "/documents"), ("post", "/documents"), ("post", "/documents/text"),
    ("delete", "/documents/x"), ("post", "/organize"), ("get", "/jobs/latest"), ("get", "/jobs/x"),
    ("post", "/jobs/x/cancel"), ("get", "/tables"), ("post", "/tables"), ("get", "/tables/x"),
    ("patch", "/tables/x"), ("delete", "/tables/x"), ("post", "/tables/x/status"), ("post", "/tables/x/link"),
    ("post", "/tables/x/unlink"), ("post", "/tables/x/restore"), ("post", "/settings"), ("get", "/export"), ("post", "/import"),
])
def test_every_endpoint_requires_the_token(stack, method, path):
    client, root = stack
    assert client.request(method, PREFIX + path).status_code == 401
    assert not (root / "alice").exists() and not (root / "bob").exists()


def test_upload_organize_review_link_and_isolation_end_to_end(stack):
    client, root = stack
    stats = client.get(f"{PREFIX}/stats", headers=AUTH).json()
    assert stats["stats"]["enabled"] is True and ".pdf" not in stats["formats"] and stats["model"] == "测试解析模型"

    # 上传：一份 Markdown、一份 Word、一个 PDF、一个重复文件。
    files = [
        ("files", ("表说明.md", MD.encode("utf-8"), "text/markdown")),
        ("files", ("word说明.docx", _docx(["dwd_cus_bill_d 汇总表。", "一行对应一个企业的月度汇总。"]), "application/octet-stream")),
        ("files", ("扫描件.pdf", b"%PDF-1.4", "application/pdf")),
    ]
    upload = client.post(f"{PREFIX}/documents", files=files, headers=AUTH).json()
    assert upload["summary"] == {"total": 3, "ok": 2, "failed": 1}
    assert "不做 PDF 识别" in upload["results"][2]["error"]
    duplicate = client.post(f"{PREFIX}/documents", files=[("files", ("表说明.md", MD.encode("utf-8"), "text/markdown"))], headers=AUTH).json()
    assert duplicate["results"][0]["duplicate"] is True

    pasted = client.post(f"{PREFIX}/documents/text", json={"title": "补充/说明", "text": "dwd_cus_fee_d 费用表，一行一笔费用。\n"}, headers=AUTH).json()
    assert pasted["document"]["filename"] == "补充说明.txt"
    ids = [item["id"] for item in upload["results"] if item["ok"]] + [pasted["document"]["id"]]

    job = client.post(f"{PREFIX}/organize", json={"document_ids": ids}, headers=AUTH).json()["job"]
    done = _wait_job(client, job["id"])
    assert done["status"] == "done" and [item["status"] for item in done["documents"]] == ["done"] * 3
    assert client.get(f"{PREFIX}/jobs/latest", headers=AUTH).json()["job"]["id"] == job["id"]

    listing = client.get(f"{PREFIX}/tables", headers=AUTH).json()
    names = {item["name"] for item in listing["items"]}
    assert names == {"dwd_cus_decl_d", "dwd_cus_manifest_d", "dwd_cus_bill_d", "dwd_cus_fee_d"}  # 编造的表没有进来
    declaration = next(item for item in listing["items"] if item["name"] == "dwd_cus_decl_d")
    assert declaration["status"] == "draft" and declaration["linked"] is True
    assert declaration["links"] == [{"source_id": "src-1", "physical": "cus.dwd_cus_decl_d", "label": "报关库", "manual": False}]
    assert client.get(f"{PREFIX}/tables?link=unlinked", headers=AUTH).json()["total"] == 2
    assert client.get(f"{PREFIX}/tables?q=舱单", headers=AUTH).json()["total"] == 1
    assert client.get(f"{PREFIX}/tables?status=bogus", headers=AUTH).status_code == 422

    # 关联由人指定后以人工为准；数据源不属于账户时拒绝。
    fee = next(item for item in listing["items"] if item["name"] == "dwd_cus_fee_d")
    assert client.post(f"{PREFIX}/tables/{fee['id']}/link", json={"source_id": "src-1", "physical": "cus.dwd_cus_fee_d"}, headers=AUTH).status_code == 200
    assert client.post(f"{PREFIX}/tables/{fee['id']}/link", json={"source_id": "other", "physical": "x"}, headers=AUTH).status_code == 422
    linked = client.get(f"{PREFIX}/tables?link=linked", headers=AUTH).json()
    assert {item["name"] for item in linked["items"]} == {"dwd_cus_decl_d", "dwd_cus_manifest_d", "dwd_cus_fee_d"}
    manual = next(item for item in linked["items"] if item["name"] == "dwd_cus_fee_d")
    assert manual["links"][0]["manual"] is True
    assert client.post(f"{PREFIX}/tables/{fee['id']}/unlink", json={"source_id": "src-1"}, headers=AUTH).status_code == 200

    # 人工保存即为已确认；撤销后回到待确认。
    detail = client.get(f"{PREFIX}/tables/{declaration['id']}", headers=AUTH).json()["table"]
    assert detail["evidence"][0]["filename"] == "表说明.md" and "报关单明细表" in detail["evidence"][0]["context"]
    saved = client.patch(f"{PREFIX}/tables/{declaration['id']}", json={**detail["content"], "caliber": "按申报日期"}, headers=AUTH).json()["table"]
    assert saved["status"] == "confirmed" and saved["content"]["caliber"] == "按申报日期" and saved["version"] == 2
    assert client.post(f"{PREFIX}/tables/{declaration['id']}/status", json={"status": "draft"}, headers=AUTH).json()["table"]["status"] == "draft"
    restored = client.post(f"{PREFIX}/tables/{declaration['id']}/restore", json={"version": 2}, headers=AUTH).json()["table"]
    assert restored["content"]["caliber"] == "按申报日期"

    # 手工新建、设置、导出导入。
    created = client.post(f"{PREFIX}/tables", json={"name": "dwd_cus_risk_d", "summary": "风险表"}, headers=AUTH).json()["table"]
    assert created["status"] == "confirmed" and created["origin"] == "manual" and created["linked"] is False
    assert client.post(f"{PREFIX}/tables", json={"name": "dwd_cus_risk_d"}, headers=AUTH).status_code == 422
    assert client.post(f"{PREFIX}/settings", json={"enabled": False, "confirmed_only": True}, headers=AUTH).status_code == 200
    assert client.get(f"{PREFIX}/stats", headers=AUTH).json()["stats"]["confirmed_only"] is True
    exported = client.get(f"{PREFIX}/export", headers=AUTH).json()["export"]
    assert len(exported["tables"]) == 5
    assert client.post(f"{PREFIX}/import", content=json.dumps({"format": "nope"}), headers=AUTH).status_code == 422

    # 账户隔离：另一个令牌看不到这些资料和描述。
    other = {"Authorization": "Bearer bob-token"}
    assert client.get(f"{PREFIX}/tables", headers=other).json()["total"] == 0
    assert client.get(f"{PREFIX}/tables/{declaration['id']}", headers=other).status_code == 404
    assert client.delete(f"{PREFIX}/tables/{declaration['id']}", headers=other).status_code == 404
    assert client.get(f"{PREFIX}/documents", headers=other).json()["documents"] == []
    assert (root / "alice" / "table_descriptions" / "descriptions.sqlite3").is_file()

    # 删除资料后出处仍在，只是不能再对照原文。
    document_id = upload["results"][0]["id"]
    assert client.delete(f"{PREFIX}/documents/{document_id}", headers=AUTH).status_code == 200
    after = client.get(f"{PREFIX}/tables/{declaration['id']}", headers=AUTH).json()["table"]
    assert after["evidence"] and all(item["context"] == "" for item in after["evidence"] if item["filename"] == "表说明.md")
    assert client.delete(f"{PREFIX}/tables/{fee['id']}", headers=AUTH).status_code == 200
    assert client.get(f"{PREFIX}/tables", headers=AUTH).json()["total"] == 4


def test_busy_job_is_reported_and_bad_inputs_are_rejected(stack, monkeypatch):
    client, _root = stack
    assert client.post(f"{PREFIX}/documents", headers=AUTH).status_code == 415
    assert client.post(f"{PREFIX}/documents/text", json={"title": "x", "text": ""}, headers=AUTH).status_code == 422
    assert client.post(f"{PREFIX}/organize", json={"document_ids": ["missing"]}, headers=AUTH).status_code == 404
    assert client.post(f"{PREFIX}/organize", json={"document_ids": []}, headers=AUTH).status_code == 422
    document_id = _upload_md(client)

    def busy(self, owner, document_ids):
        raise OrganizeBusy("已有资料正在整理，请等它结束后再发起。")

    monkeypatch.setattr(service.OrganizeService, "start", busy)
    assert client.post(f"{PREFIX}/organize", json={"document_ids": [document_id]}, headers=AUTH).status_code == 409
    assert client.post(f"{PREFIX}/tables/x/status", json={"status": "weird"}, headers=AUTH).status_code == 422
    assert client.patch(f"{PREFIX}/tables/x", json={"name": "t"}, headers=AUTH).status_code == 404


# ---- 后端接线：直接调用真实后端里的装配函数 ----

def _wire_backend(monkeypatch, tmp_path):
    import os

    os.environ.setdefault("DEEPANALYZE_DISABLE_FILE_SERVER", "1")
    import backend

    (tmp_path / "configs" / "alice").mkdir(parents=True, exist_ok=True)
    monkeypatch.setattr(backend, "CONFIG_BASE_DIR", str(tmp_path / "configs"))
    project = {
        "dwd_cus_decl_d": {"comment": "报关单明细表", "columns": [
            {"name": "decl_no", "type": "string", "comment": "报关单号"},
            {"name": "goods_value", "type": "decimal", "comment": "成交金额"}]},
        "dwd_cus_manifest_d": {"comment": "舱单表", "columns": [
            {"name": "bill_of_lading_no", "type": "string", "comment": "提单号"}]},
        "cus_ext_info": {"comment": "扩展信息", "columns": [{"name": "ext_no", "type": "string", "comment": "扩展编号"}]},
    }

    def saved(_username, source_id):
        if source_id != "s1":
            raise LookupError("saved source not found")
        return "maxcompute", {"database": "proj"}, "x"

    monkeypatch.setattr(backend, "_saved_database_preview_source", saved)
    original_load = backend._load_user_config
    connections = {"connections": [{"id": "s1", "dbType": "maxcompute", "config": {"database": "proj"}}]}

    def load(username, filename, default=None):
        return connections if filename == "database_connections.json" else original_load(username, filename, default)

    monkeypatch.setattr(backend, "_load_user_config", load)
    monkeypatch.setattr(backend, "_table_catalog_readers_factory", lambda _source: lambda: IndexReaders(
        list_names=lambda: sorted(project), read_structure=lambda name: project[name]))
    monkeypatch.setattr(backend, "_table_catalog_snapshot", lambda _username, _source_id: None)
    return backend, {"id": "s1", "db_type": "maxcompute", "config": {"database": "proj"}}


def test_backend_injects_descriptions_and_resolves_links(tmp_path, monkeypatch):
    backend, saved = _wire_backend(monkeypatch, tmp_path)
    store = backend._table_description_store("alice")
    document = store.import_document("说明.md", MD.encode("utf-8"))
    result = extract.organize_document(
        store.document_segments(document["id"]), lambda system, prompt: _fake_model("alice", system, prompt))
    store.apply_organized(document, result["tables"], result["notes"], result["dropped"], "测试解析模型")
    extension = store.create_table({"name": "customs_extension", "summary": "报关单的扩展信息"})
    store.link(extension["id"], "s1", "cus_ext_info")
    active = [{"id": "s1"}]

    items, stamp = backend.load_table_descriptions("alice")
    assert sorted(item.name for item in items) == ["customs_extension", "dwd_cus_decl_d", "dwd_cus_manifest_d"] and stamp
    # 与分析时的顺序一致：先装配表目录（等后台取回表名），再装配表业务描述。
    outcome = backend.build_table_catalog_context("alice", saved, ["报关单 成交金额"], "zh-CN")
    context = backend.build_table_description_context("alice", active, ["统计 dwd_cus_decl_d 的报关单数量"], "zh-CN")
    assert context.startswith("# 表业务描述") and "### dwd_cus_decl_d【待确认" in context
    assert context.index("dwd_cus_decl_d") < context.index("dwd_cus_manifest_d")
    manual = backend.build_table_description_context("alice", active, ["扩展信息有哪些"], "zh-CN")
    assert "### cus_ext_info（资料里写作 customs_extension）【已确认】" in manual
    english = backend.build_table_description_context("alice", active, ["customs_extension"], "en")
    assert english.startswith("# Table business descriptions")
    assert backend.build_table_description_context("alice", [{"id": "missing"}], ["报关单"], "zh-CN") == ""
    assert backend.build_table_description_context("bob", active, ["报关单"], "zh-CN") == ""  # 另一个账户没有表描述
    assert backend.build_table_description_context("alice", active, ["今天天气怎么样"], "zh-CN") == ""

    # 表目录里也带上了表描述；知识装配把表描述连同它的戳刷新给表目录服务。
    assert "有表业务描述的表 3 张（已确认 1 张）" in outcome["text"] and "业务描述（待确认" in outcome["text"]
    _entries, knowledge_stamp, _search = backend._table_catalog_knowledge("alice")
    assert knowledge_stamp[1] == stamp

    links = backend.table_description_links("alice", ["dwd_cus_decl_d", "customs_extension", "made_up"])
    assert links == {"dwd_cus_decl_d": [{"source_id": "s1", "physical": "dwd_cus_decl_d", "label": "maxcompute@proj"}]}
    backend.validate_table_description_link("alice", "s1", "dwd_cus_decl_d")
    with pytest.raises(ValueError, match="没有这张表"):
        backend.validate_table_description_link("alice", "s1", "made_up")
    with pytest.raises(ValueError, match="不属于当前账户"):
        backend.validate_table_description_link("alice", "other", "dwd_cus_decl_d")

    # 关闭，或设了“仅用已确认”而相关描述都还是待确认：不再注入。
    store.set_enabled(False)
    assert backend.build_table_description_context("alice", active, ["报关单"], "zh-CN") == ""
    store.set_enabled(True)
    store.set_confirmed_only(True)
    assert backend.build_table_description_context("alice", active, ["舱单的提单号"], "zh-CN") == ""  # 待确认的不再注入
    assert "cus_ext_info" in backend.build_table_description_context("alice", active, ["扩展信息"], "zh-CN")


def test_backend_uses_the_saved_parsing_model_for_organizing(tmp_path, monkeypatch):
    backend, _saved = _wire_backend(monkeypatch, tmp_path)
    calls = []

    class Choice:
        finish_reason = "stop"
        message = type("Message", (), {"content": '{"tables":[]}'})()

    class Completions:
        def create(self, **kwargs):
            calls.append(kwargs)
            return type("Response", (), {"choices": [Choice()]})()

    inner = type("Inner", (), {"chat": type("Chat", (), {"completions": Completions()})()})()
    client = type("Client", (), {
        "with_options": lambda self, **options: calls.append(options) or inner,
        "close": lambda self: calls.append("closed"),
    })()
    monkeypatch.setattr(backend, "_resolve_saved_model_provider", lambda owner, role: ({"model": "parser-1"}, role))
    monkeypatch.setattr(backend, "get_runtime_llm", lambda config: (client, "parser-1", {}))

    assert backend.complete_table_descriptions("alice", "系统提示", "资料") == '{"tables":[]}'
    assert calls[0] == {"max_retries": 0, "timeout": 120.0}
    assert calls[1]["model"] == "parser-1" and calls[1]["temperature"] == 0
    assert calls[1]["messages"][1]["content"] == "资料" and calls[2] == "closed"
    assert backend._table_description_model_name("alice") == "parser-1"
    Choice.finish_reason = "length"
    with pytest.raises(ValueError, match="没有完整返回"):
        backend.complete_table_descriptions("alice", "系统提示", "资料")
    assert backend._table_description_organizer() is backend._table_description_organizer()


class _Gone(Exception):
    status_code = 410
    body = {"error": {"message": "qwen-demo was retired on June 16, 2026. (ref: 0123456789abcdef0123456789abcdef) key sk-abcdefghijklmnop"}}


def test_model_failure_reason_names_the_cause_without_secrets():
    reason = extract.failure_reason(_Gone("Error code: 410"))
    assert "HTTP 410" in reason and "was retired" in reason and "模型设置" in reason
    assert "sk-" not in reason and "0123456789abcdef" not in reason
    assert "超时" in extract.failure_reason(TimeoutError())
    offline = extract.failure_reason(ConnectionError("https://host/v1?api_key=short-secret-value"))
    assert "连不上" in offline and "short-secret-value" not in offline
    assert "ValueError" in extract.failure_reason(ValueError("whatever https://host/?key=abc"))
    assert extract.safe_reason(None) == "" and extract.safe_reason("字" * 500) == "字" * 200
    assert extract.safe_reason("a  b\n c") == "a b c" and extract.safe_reason("x" * 40) == "<已隐去>"


def test_organize_chunk_reports_why_the_model_call_failed():
    def generate(system, prompt):
        raise _Gone("Error code: 410")

    with pytest.raises(extract.OrganizeError, match="HTTP 410：qwen-demo was retired") as caught:
        extract.organize_chunk("customs_declarations 报关单表。", generate)
    assert "sk-" not in str(caught.value)


def test_search_puts_the_named_table_before_incidental_mentions(tmp_path):
    store, _document, _result = _organized_store(tmp_path)
    manifest = next(item for item in store.all_tables() if item["name"] == "dwd_cus_manifest_d")
    declaration = next(item for item in store.all_tables() if item["name"] == "dwd_cus_decl_d")
    # “报关单”在两张表的文字里都有：业务名里有的排在只在正文里提到的之前；写全表名时排第一；分页按这个顺序切。
    assert [item["name"] for item in store.list_tables("dwd_cus")["items"]] == ["dwd_cus_decl_d", "dwd_cus_manifest_d"]
    assert [item["name"] for item in store.list_tables("dwd_cus_decl_d")["items"]] == ["dwd_cus_decl_d"]
    assert [item["name"] for item in store.list_tables("报关单", limit=1)["items"]] == ["dwd_cus_decl_d"]
    assert [item["name"] for item in store.list_tables("报关单", limit=1, offset=1)["items"]] == ["dwd_cus_manifest_d"]
    assert manifest["name"] != declaration["name"]


def test_manual_links_show_the_source_label_not_its_identifier(tmp_path):
    root = tmp_path / "configs"

    def resolve_user(request):
        return "alice" if request.headers.get("Authorization") == "Bearer alice-token" else None

    app = FastAPI()
    app.include_router(api.create_router(
        lambda owner: root / owner, resolve_user, _service(root),
        lambda owner, norms: {}, lambda owner, source_id, physical: None, lambda owner: "测试解析模型",
        lambda owner, source_id: f"显示名·{source_id}",
    ))
    client = TestClient(app)
    created = client.post(f"{PREFIX}/tables", json={"name": "enterprise_blacklist", "summary": "一行是一家黑名单企业"},
                          headers=AUTH).json()["table"]
    client.post(f"{PREFIX}/tables/{created['id']}/link", json={"source_id": "src-7", "physical": "cus.blacklist"}, headers=AUTH)
    item = client.get(f"{PREFIX}/tables/{created['id']}", headers=AUTH).json()["table"]
    assert item["links"] == [{"source_id": "src-7", "physical": "cus.blacklist", "label": "显示名·src-7", "manual": True}]
    assert item["linked"] is True


def test_context_ignores_generic_request_words_when_choosing_tables():
    entries = [
        _entry("cus.dwd_cus_decl_d", "dwd_cus_decl_d", "报关单明细 declaration lines，一行是一个商品项，金额单位是美元"),
        _entry("cus.dwd_cus_manifest_d", "dwd_cus_manifest_d", "舱单 manifest。到达统计只计已抵港的舱单"),
        _entry("cus.sys_log", "sys_log", "数据信息统计结果汇总，list of all runs"),
    ]

    def chosen(query):
        return re.findall(r"^### (\S+?)【", context.build_context(entries, query), flags=re.M)

    # “统计”“列出”“数量”"show""top"这类说法很多表的描述里都有，不能凭它们把不相关的表带进来
    assert chosen("统计各企业的报关单金额（人民币），列出金额最高的前 5 家企业") == ["cus.dwd_cus_decl_d"]
    assert chosen("Show the TOP 5 companies by declaration amount in CNY") == ["cus.dwd_cus_decl_d"]
    assert chosen("统计一下所有数据的数量") == [] and chosen("show the list of all") == []
    # 点名表、字段仍然算强相关，不受通用词影响
    assert chosen("统计 sys_log 的数量") == ["cus.sys_log"]
