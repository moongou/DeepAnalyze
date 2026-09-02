"""Offline business dictionary parsing: fidelity, format detection and limits."""

from contextlib import contextmanager
from pathlib import Path
from dataclasses import FrozenInstanceError
import json
import struct
import subprocess
import sys
from types import SimpleNamespace
import zipfile

import pytest
from docx import Document
from openpyxl import Workbook, load_workbook

sys.path.insert(0, str(Path(__file__).resolve().parent))

from business_knowledge.models import (  # noqa: E402
    KnowledgeEntry, KnowledgeImportError, ParseResult,
)
from business_knowledge.et_conversion import converted_et  # noqa: E402
from business_knowledge import et_conversion  # noqa: E402
from business_knowledge.interpretation import LLMLayoutInterpreter  # noqa: E402
from business_knowledge.parsers import parse_file  # noqa: E402


def _xlsx(tmp_path, rows, name="dictionary.xlsx", sheet="Sheet1"):
    workbook = Workbook()
    worksheet = workbook.active
    worksheet.title = sheet
    for row in rows:
        worksheet.append(row)
    path = tmp_path / name
    workbook.save(path)
    workbook.close()
    return path


def test_parse_contract_is_immutable():
    entry = KnowledgeEntry(kind="field", title="ID", text="字段名: ID")

    with pytest.raises(FrozenInstanceError):
        entry.title = "changed"
    assert ParseResult(entries=(entry,)).entries == (entry,)
    assert KnowledgeImportError("bad input").code == "parse_error"


def test_metadata_and_unknown_columns_are_preserved(tmp_path):
    path = _xlsx(tmp_path, [
        ["销售订单数据字典"],
        ["表名：T_ORDER", "表中文名：销售订单"],
        ["字段名", "字段中文名", "数据类型", "字段定义", "代码枚举", "单位", "精度", "主键", "其他业务口径"],
        ["STATE", "订单状态", "CHAR(3)", "订单当前状态", "001=新建；0=取消", "元", 0, "是", "不得去掉前导零"],
    ])

    result = parse_file(path)

    field = next(item for item in result.entries if item.kind == "field")
    assert (field.table_name, field.field_name, field.data_type) == ("T_ORDER", "STATE", "CHAR(3)")
    assert field.code_values == "001=新建；0=取消"
    assert field.confidence == "explicit"
    assert field.row_number == 4
    assert all(text in field.text for text in ("销售订单", "订单状态", "精度: 0", "单位: 元", "主键: 是", "不得去掉前导零"))


def test_adjacent_metadata_and_code_meaning_headers_are_recognized(tmp_path):
    path = _xlsx(tmp_path, [
        ["表名", "T_ORDER", "表中文名", "订单"],
        ["字段名", "字段含义", "代码含义"],
        ["STATUS", "当前状态", "001=新建"],
    ])

    field = next(item for item in parse_file(path).entries if item.kind == "field")

    assert field.table_name == "T_ORDER"
    assert field.code_values == "001=新建"
    assert "订单" in field.text


def test_explicit_new_table_does_not_fall_back_to_previous_metadata(tmp_path):
    path = _xlsx(tmp_path, [
        ["表名: T_OLD"], ["表名", "字段名", "类型"],
        ["T_NEW", "ID", "INT"], [], [None, "CODE", "TEXT"],
    ])

    fields = tuple(item for item in parse_file(path).entries if item.kind == "field")

    assert tuple(item.table_name for item in fields) == ("T_NEW", "")


def test_merged_table_cells_and_repeated_headers_do_not_cross_tables(tmp_path):
    path = _xlsx(tmp_path, [
        ["表名", "字段名", "类型", "含义"],
        ["T_ONE", "id", "INT", "编号"],
        [None, "code", "CHAR(3)", "代码"],
        ["表名", "字段名", "类型", "含义"],
        ["T_TWO", "id", "BIGINT", "新表编号"],
        [None, "amount", "DECIMAL", "金额"],
        [],
        [None, "orphan", "VARCHAR", "未知表字段"],
    ])

    fields = tuple(item for item in parse_file(path).entries if item.kind == "field")

    assert tuple(item.table_name for item in fields) == ("T_ONE", "T_ONE", "T_TWO", "T_TWO", "")
    assert len(fields) == 5


def test_section_rows_and_headerless_dictionary_regions_are_interpreted(tmp_path):
    path = _xlsx(tmp_path, [
        ["序号", "标准字段名", "字段定义", "可否为空", "字段取值", "备注"],
        [1, "AIRCRAFT_RECORD", "航空器备案"],
        [None, "AIRCRAFT_NO", "VARCHAR2(25)", "N", "", "航空器注册编号"],
        [None, "主键名称", "主键类型", "COLUMNS"],
        [None, "AIRCRAFT_RECORD_PK", "Primary", "AIRCRAFT_NO"],
        [],
        [2, "AIR_AGENT", "代理企业备案"],
        [None, "ORGAN_CODE", "VARCHAR2(30)", "N", "", "组织机构代码"],
    ])

    result = parse_file(path)
    fields = tuple(item for item in result.entries if item.kind == "field")
    constraints = tuple(item for item in result.entries if item.kind == "constraint")

    assert [(item.table_name, item.field_name) for item in fields] == [
        ("AIRCRAFT_RECORD", "AIRCRAFT_NO"), ("AIR_AGENT", "ORGAN_CODE"),
    ]
    assert constraints[0].table_name == "AIRCRAFT_RECORD"
    assert constraints[0].description == "AIRCRAFT_NO"


def test_headerless_table_sections_inherit_the_declared_table(tmp_path):
    path = _xlsx(tmp_path, [
        [None, "PRE_ENTRY_HEAD", "报关单表头"],
        [1, "PRE_ENTRY_ID", "预录入编号", "VARCHAR2(18)", 1, "N"],
        [2, "ENTRY_ID", "海关编号", "VARCHAR2(18)"],
        [],
        [None, "PRE_ENTRY_LIST", "报关单商品项"],
        [1, "G_NO", "商品序号", "NUMBER(22)", 1, "N"],
    ])

    fields = tuple(item for item in parse_file(path).entries if item.kind == "field")

    assert [(item.table_name, item.field_name, item.data_type) for item in fields] == [
        ("PRE_ENTRY_HEAD", "PRE_ENTRY_ID", "VARCHAR2(18)"),
        ("PRE_ENTRY_HEAD", "ENTRY_ID", "VARCHAR2(18)"),
        ("PRE_ENTRY_LIST", "G_NO", "NUMBER(22)"),
    ]


def test_auto_understanding_uses_validated_llm_column_roles_for_ambiguous_layout(tmp_path):
    path = _xlsx(tmp_path, [["甲", "乙", "丙"], ["T_ORDER", "ORDER_ID", "BIGINT"]])
    calls = []

    def completion(system, profile):
        calls.append((system, profile))
        return json.dumps({"sheets": [{
            "sheet_name": "Sheet1", "layout_type": "fields", "header_row": 1,
            "column_roles": {"0": "table_name", "1": "field_name", "2": "data_type"},
            "confidence": 0.92, "reason": "首行为抽象列名，次行为技术标识符",
        }]}, ensure_ascii=False)

    result = parse_file(path, LLMLayoutInterpreter(completion, "test"), "auto")
    field = next(item for item in result.entries if item.kind == "field")

    assert calls and field.table_name == "T_ORDER" and field.field_name == "ORDER_ID"
    assert field.data_type == "BIGINT" and field.confidence == "llm_interpreted"


def test_invalid_llm_layout_falls_back_to_rule_evidence(tmp_path):
    path = _xlsx(tmp_path, [["甲", "乙"], ["值1", "值2"]])
    interpreter = LLMLayoutInterpreter(lambda *_: '{"sheets":[{"sheet_name":"不存在"}]}', "test")

    result = parse_file(path, interpreter, "auto")

    assert all(item.kind == "reference" for item in result.entries)
    assert any("规则解析" in warning for warning in result.warnings)


def test_auto_understanding_never_overrides_a_high_confidence_sheet(tmp_path):
    path = _xlsx(tmp_path, [["表名", "字段名", "类型"], ["T_GOOD", "ID", "INT"]])
    workbook = load_workbook(path)
    ambiguous = workbook.create_sheet("未知布局")
    ambiguous.append(["甲", "乙", "丙"])
    ambiguous.append(["T_OTHER", "CODE", "CHAR(2)"])
    workbook.save(path)
    workbook.close()

    interpreter = LLMLayoutInterpreter(lambda *_: json.dumps({"sheets": [
        {"sheet_name": "Sheet1", "layout_type": "fields", "header_row": 1,
         "column_roles": {"0": "field_name", "1": "table_name"}, "confidence": 0.99},
        {"sheet_name": "未知布局", "layout_type": "fields", "header_row": 1,
         "column_roles": {"0": "table_name", "1": "field_name", "2": "data_type"}, "confidence": 0.9},
    ]}), "test")

    fields = tuple(item for item in parse_file(path, interpreter, "auto").entries if item.kind == "field")

    assert ("T_GOOD", "ID", "explicit") in {(item.table_name, item.field_name, item.confidence) for item in fields}
    assert ("T_OTHER", "CODE", "llm_interpreted") in {(item.table_name, item.field_name, item.confidence) for item in fields}


@pytest.mark.parametrize("name", ["dictionary.et", "dictionary.xls"])
def test_ooxml_content_is_detected_independently_of_extension(tmp_path, name):
    path = _xlsx(tmp_path, [["表名", "字段名", "类型"], ["T_A", "code", "TEXT"]], name=name)

    result = parse_file(path)

    assert result.detected_format == "ooxml"
    assert result.entries[0].field_name == "code"


def test_unsupported_et_uses_automatic_local_conversion(tmp_path, monkeypatch):
    path = tmp_path / "native.et"
    path.write_bytes(b"WPS native spreadsheet not BIFF or OOXML")
    converted = tmp_path / "converted.xlsx"
    workbook = Workbook()
    worksheet = workbook.active
    worksheet.title = "订单表"
    worksheet.append(["表名", "字段名", "类型"])
    worksheet.append(["T_ET", "code", "TEXT"])
    sheet = workbook.create_sheet("发票表")
    sheet.append(["表名", "字段名", "类型"])
    sheet.append(["T_INVOICE", "invoice_no", "VARCHAR(32)"])
    workbook.save(converted)
    workbook.close()

    @contextmanager
    def fake_conversion(source):
        assert source == path
        yield converted

    monkeypatch.setattr("business_knowledge.parsers.converted_et", fake_conversion)

    result = parse_file(path)

    assert result.detected_format == "et-converted"
    fields = tuple(item for item in result.entries if item.kind == "field")
    assert tuple(item.table_name for item in fields) == ("T_ET", "T_INVOICE")
    assert tuple(item.sheet_name for item in fields) == ("订单表", "发票表")
    assert "自动转换" in "\n".join(result.warnings)


def test_unsupported_et_explains_when_local_converter_is_unavailable(tmp_path, monkeypatch):
    path = tmp_path / "native.et"
    path.write_bytes(b"WPS native spreadsheet not BIFF or OOXML")
    monkeypatch.setattr("business_knowledge.et_conversion._find_executable", lambda: None)

    with pytest.raises(KnowledgeImportError) as error:
        parse_file(path)

    assert error.value.code == "needs_conversion"
    assert "LibreOffice" in str(error.value)


def test_et_converter_runs_soffice_in_an_isolated_temp_profile(tmp_path, monkeypatch):
    source = tmp_path / "业务表.et"
    source.write_bytes(b"WPS native spreadsheet")
    observed = {}

    def fake_run(command, **kwargs):
        observed["command"] = tuple(command)
        observed["kwargs"] = kwargs
        output_dir = Path(command[command.index("--outdir") + 1])
        _xlsx(output_dir, [["表名", "字段名", "类型"], ["T_ET", "code", "TEXT"]], name="source.xlsx")
        return subprocess.CompletedProcess(command, 0)

    monkeypatch.setattr("business_knowledge.et_conversion.shutil.which", lambda name: "/usr/bin/soffice" if name == "soffice" else None)
    monkeypatch.setattr("business_knowledge.et_conversion.subprocess.run", fake_run)
    monkeypatch.setattr(et_conversion, "sys", SimpleNamespace(platform="linux"))

    with converted_et(source) as converted:
        assert converted.name == "source.xlsx"
        assert converted.read_bytes().startswith(b"PK\x03\x04")

    command = observed["command"]
    assert command[0] == "/usr/bin/soffice"
    assert "--headless" in command
    assert {"--nologo", "--nodefault", "--nolockcheck", "--norestore"}.issubset(command)
    assert command[command.index("--convert-to") + 1] == "xlsx"
    assert any(value.startswith("-env:UserInstallation=file://") for value in command)
    assert str(source) not in command
    assert observed["kwargs"]["env"]["SAL_USE_VCLPLUGIN"] == "svp"
    assert {key: value for key, value in observed["kwargs"].items() if key != "env"} == {
        "stdin": subprocess.DEVNULL,
        "stdout": subprocess.DEVNULL,
        "stderr": subprocess.DEVNULL,
        "shell": False,
        "timeout": 45,
        "check": False,
    }


def test_et_converter_uses_launch_services_on_macos_to_avoid_direct_appkit_startup(tmp_path, monkeypatch):
    source = tmp_path / "业务表.et"
    source.write_bytes(b"WPS native spreadsheet")
    observed = {}

    def fake_run(command, **kwargs):
        observed["command"] = tuple(command)
        observed["kwargs"] = kwargs
        output_dir = Path(command[command.index("--outdir") + 1])
        _xlsx(output_dir, [["表名", "字段名", "类型"], ["T_ET", "code", "TEXT"]], name="source.xlsx")
        return subprocess.CompletedProcess(command, 0)

    monkeypatch.setattr("business_knowledge.et_conversion.shutil.which", lambda _: "/opt/homebrew/bin/soffice")
    monkeypatch.setattr("business_knowledge.et_conversion.subprocess.run", fake_run)
    monkeypatch.setattr(et_conversion, "sys", SimpleNamespace(platform="darwin"), raising=False)

    with converted_et(source) as converted:
        assert converted.name == "source.xlsx"

    command = observed["command"]
    assert command[0] == "/usr/bin/open"
    assert {"-n", "-W", "-g", "--args", "--headless", "--nologo", "--nodefault", "--nolockcheck", "--norestore"}.issubset(command)
    assert "-F" not in command
    assert command[command.index("-a") + 1] == "LibreOffice"
    assert "SAL_USE_VCLPLUGIN=svp" not in command
    assert "SAL_DISABLE_OPENCL=1" in command
    assert any(value.startswith("HOME=") for value in command)
    assert observed["kwargs"]["env"].get("SAL_USE_VCLPLUGIN") is None


@pytest.mark.parametrize("mode", ["failed", "timeout", "no_output"])
def test_et_converter_never_reports_unsuccessful_conversion_as_importable(tmp_path, monkeypatch, mode):
    source = tmp_path / "unreadable.et"
    source.write_bytes(b"WPS native spreadsheet")
    monkeypatch.setattr("business_knowledge.et_conversion.shutil.which", lambda _: "/usr/bin/soffice")

    def fake_run(command, **kwargs):
        if mode == "timeout":
            raise subprocess.TimeoutExpired(command, kwargs["timeout"])
        if mode == "failed":
            return subprocess.CompletedProcess(command, 1)
        return subprocess.CompletedProcess(command, 0)

    monkeypatch.setattr("business_knowledge.et_conversion.subprocess.run", fake_run)

    with pytest.raises(KnowledgeImportError) as error:
        with converted_et(source):
            pass

    assert error.value.code == "needs_conversion"


def test_unknown_headers_are_references_with_warning(tmp_path):
    path = _xlsx(tmp_path, [["注意事项", "执行条件"], ["核查金额单位", "大于0"]])

    result = parse_file(path)

    assert result.warnings
    assert all(item.kind == "reference" for item in result.entries)
    assert "核查金额单位" in "\n".join(item.text for item in result.entries)
    assert not any(item.table_name for item in result.entries)


def test_only_technical_sheet_names_may_be_inferred(tmp_path):
    path = _xlsx(tmp_path, [["字段名", "类型"], ["ID", "INT"]], sheet="T_ORDER")

    result = parse_file(path)

    assert result.entries[0].table_name == "T_ORDER"
    assert result.entries[0].confidence == "inferred"
    assert result.warnings


def test_chinese_titles_and_sheet1_are_not_database_table_names(tmp_path):
    path = _xlsx(tmp_path, [["字段名", "类型"], ["ID", "INT"]], name="订单数据字典.xlsx", sheet="订单表说明")

    result = parse_file(path)

    assert result.entries[0].table_name == ""
    assert result.warnings


@pytest.mark.parametrize("suffix", [".xlsx", ".et"])
def test_multiple_sheets_keep_their_own_table_context(tmp_path, suffix):
    path = _xlsx(tmp_path, [["表名: T_A"], ["字段名", "类型"], ["ID", "INT"]])
    from openpyxl import load_workbook
    workbook = load_workbook(path)
    sheet = workbook.create_sheet("Sheet2")
    sheet.append(["字段名", "类型"])
    sheet.append(["CODE", "TEXT"])
    workbook.save(path)
    workbook.close()
    if suffix == ".et":
        target = path.with_suffix(suffix)
        path.replace(target)
        path = target

    result = parse_file(path)

    fields = tuple(item for item in result.entries if item.kind == "field")
    assert tuple(item.table_name for item in fields) == ("T_A", "")
    assert tuple(item.sheet_name for item in fields) == ("Sheet1", "Sheet2")


def test_spreadsheet_with_legacy_sized_row_extent_is_imported(tmp_path):
    """A table may begin below the old 50,000-row threshold in legacy ET files."""
    workbook = Workbook()
    worksheet = workbook.active
    worksheet.cell(row=50_001, column=1, value="表名")
    worksheet.cell(row=50_001, column=2, value="字段名")
    worksheet.cell(row=50_001, column=3, value="类型")
    worksheet.cell(row=50_002, column=1, value="T_LEGACY")
    worksheet.cell(row=50_002, column=2, value="LEGACY_ID")
    worksheet.cell(row=50_002, column=3, value="VARCHAR(32)")
    path = tmp_path / "legacy-extent.xlsx"
    workbook.save(path)
    workbook.close()

    fields = tuple(item for item in parse_file(path).entries if item.kind == "field")

    assert len(fields) == 1
    assert fields[0].table_name == "T_LEGACY"
    assert fields[0].field_name == "LEGACY_ID"
    assert fields[0].row_number == 50_002


def test_formula_is_not_evaluated_or_silently_discarded(tmp_path):
    path = _xlsx(tmp_path, [["表名", "字段名", "代码枚举"], ["T_A", "CODE", "=1+1"]])

    result = parse_file(path)

    assert "=1+1" in result.entries[0].text
    assert any("公式" in warning for warning in result.warnings)


def test_csv_preserves_zero_and_leading_zero_codes(tmp_path):
    path = tmp_path / "dictionary.csv"
    path.write_text("表名,字段名,数据类型,代码枚举,精度\nT_A,CODE,CHAR(3),001,0\n", encoding="utf-8-sig")

    result = parse_file(path)

    assert result.entries[0].code_values == "001"
    assert "精度: 0" in result.entries[0].text


def test_legacy_json_dictionary_keeps_extra_semantics(tmp_path):
    path = tmp_path / "data_dictionary.json"
    path.write_text(json.dumps({"entries": [{
        "table": "T_A", "field": "AMT", "data_type": "DECIMAL(18,2)",
        "ai_understanding": "含税金额", "code_explanation": "以分存储", "analysis_usage": "求和前转元",
    }]}, ensure_ascii=False), encoding="utf-8")

    result = parse_file(path)

    assert result.entries[0].table_name == "T_A"
    assert result.entries[0].description == "含税金额"
    assert "以分存储" in result.entries[0].text
    assert "求和前转元" in result.entries[0].text


def test_docx_preserves_paragraphs_and_tables_as_business_rules(tmp_path):
    path = tmp_path / "业务规范.docx"
    document = Document()
    document.add_paragraph("订单金额为含税成交金额。")
    table = document.add_table(rows=1, cols=2)
    table.cell(0, 0).text = "核查规则"
    table.cell(0, 1).text = "状态001必须关联企业编号"
    document.save(path)

    result = parse_file(path)

    assert result.detected_format == "docx"
    assert all(item.kind == "rule" for item in result.entries)
    assert all(text in "\n".join(item.text for item in result.entries) for text in ("含税成交金额", "状态001", "企业编号"))


@pytest.mark.parametrize("suffix", [".txt", ".md"])
def test_plain_rules_are_decoded_offline(tmp_path, suffix):
    path = tmp_path / ("规范" + suffix)
    path.write_bytes("金额汇总前必须核对币种".encode("gb18030"))

    result = parse_file(path)

    assert result.entries[0].kind == "rule"
    assert "核对币种" in result.entries[0].text


@pytest.mark.parametrize("name,content,code", [
    ("broken.xlsx", b"not a workbook", "invalid_file"),
    ("wrong.pdf", b"document", "unsupported"),
    ("empty.csv", b"", "invalid_file"),
    ("bad.json", b"{invalid}", "invalid_file"),
])
def test_bad_files_have_actionable_error_codes(tmp_path, name, content, code):
    path = tmp_path / name
    path.write_bytes(content)

    with pytest.raises(KnowledgeImportError) as error:
        parse_file(path)

    assert error.value.code == code


def test_zip_expansion_bomb_is_rejected_before_ooxml_loading(tmp_path):
    path = tmp_path / "bomb.xlsx"
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("xl/workbook.xml", "0" * (2 * 1024 * 1024))

    with pytest.raises(KnowledgeImportError) as error:
        parse_file(path)

    assert error.value.code == "limit_exceeded"


def test_xml_entities_are_rejected_before_document_loading(tmp_path):
    path = tmp_path / "entities.docx"
    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr("word/document.xml", '<!DOCTYPE x [<!ENTITY secret SYSTEM "file:///etc/passwd">]><x>&secret;</x>')

    with pytest.raises(KnowledgeImportError) as error:
        parse_file(path)

    assert error.value.code == "invalid_file"


def test_native_doc_without_antiword_requires_conversion(tmp_path, monkeypatch):
    path = tmp_path / "business.doc"
    path.write_bytes(b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1" + b"old word document")
    monkeypatch.setattr("business_knowledge.documents.shutil.which", lambda _: None)

    with pytest.raises(KnowledgeImportError) as error:
        parse_file(path)

    assert error.value.code == "needs_conversion"


@pytest.mark.parametrize("suffix", [".xls", ".et"])
def test_real_biff_workbook_is_read_without_office(tmp_path, suffix):
    def record(code, content):
        return struct.pack("<HH", code, len(content)) + content

    rows = (("table", "field", "type", "codes"), ("T_ORDER", "STATE", "CHAR(3)", "001"))
    cells = b"".join(
        record(4, struct.pack("<HH3sB", row_index, column, b"\0\0\0", len(value)) + value.encode("ascii"))
        for row_index, row in enumerate(rows) for column, value in enumerate(row)
    )
    path = tmp_path / ("legacy" + suffix)
    path.write_bytes(record(9, struct.pack("<HH", 2, 0x10)) + record(0x42, struct.pack("<H", 1252)) + cells + record(10, b""))

    result = parse_file(path)

    assert result.detected_format == "biff"
    assert result.entries[0].table_name == "T_ORDER"
    assert result.entries[0].code_values == "001"


@pytest.mark.parametrize("suffix", [".xls", ".et"])
def test_biff_numeric_code_display_formats_preserve_leading_zeros(tmp_path, suffix):
    # Synthetic BIFF8 fixture generated with xlwt 1.3.0; no runtime/test dependency on xlwt.
    fixture = Path(__file__).parent / "fixtures" / "business_knowledge" / "legacy_codes.xls"
    path = tmp_path / ("numeric_codes" + suffix)
    path.write_bytes(fixture.read_bytes())

    result = parse_file(path)

    assert tuple(item.code_values for item in result.entries) == ("001", "000", "-001")


def test_malformed_ooxml_has_a_safe_error(tmp_path):
    path = _xlsx(tmp_path, [["字段名", "类型"], ["ID", "INT"]])
    with zipfile.ZipFile(path) as archive:
        members = tuple((name, archive.read(name)) for name in archive.namelist())
    with zipfile.ZipFile(path, "w") as archive:
        for name, content in members:
            archive.writestr(name, b"<broken" if name == "xl/workbook.xml" else content)

    with pytest.raises(KnowledgeImportError) as error:
        parse_file(path)

    assert error.value.code == "invalid_file"


@pytest.mark.parametrize("body,expected", [
    ("print('业务金额须核对币种')", "doc"),
    ("raise SystemExit(1)", "needs_conversion"),
    ("import time; time.sleep(2)", "needs_conversion"),
    ("print('x' * 1024)", "limit_exceeded"),
])
def test_legacy_doc_conversion_is_bounded(tmp_path, monkeypatch, body, expected):
    executable = tmp_path / "antiword-test"
    executable.write_text("#!{}\n{}\n".format(sys.executable, body), encoding="utf-8")
    executable.chmod(0o700)
    path = tmp_path / "business.doc"
    path.write_bytes(b"legacy document")
    monkeypatch.setattr("business_knowledge.documents.shutil.which", lambda _: str(executable))
    if "sleep" in body:
        monkeypatch.setattr("business_knowledge.documents.ANTIWORD_TIMEOUT_SECONDS", 0.4)
    monkeypatch.setattr("business_knowledge.documents.ANTIWORD_MAX_OUTPUT_BYTES", 128)

    if expected == "doc":
        result = parse_file(path)
        assert "核对币种" in result.entries[0].text
    else:
        with pytest.raises(KnowledgeImportError) as error:
            parse_file(path)
        assert error.value.code == expected


@pytest.mark.parametrize("constant,limit", [("MAX_ROWS", 1), ("MAX_COLUMNS", 2), ("MAX_CELL_CHARS", 3), ("MAX_TEXT_CHARS", 5)])
def test_import_limits_fail_instead_of_reporting_partial_success(tmp_path, monkeypatch, constant, limit):
    path = _xlsx(tmp_path, [["表名", "字段名", "类型"], ["T_ORDER", "STATE", "CHAR(3)"]])
    monkeypatch.setattr("business_knowledge.safety." + constant, limit)

    with pytest.raises(KnowledgeImportError) as error:
        parse_file(path)

    assert error.value.code == "limit_exceeded"


@pytest.mark.parametrize("suffix,expected", [(".et", "needs_conversion"), (".xls", "invalid_file")])
def test_unreadable_ole_spreadsheets_have_explicit_status(tmp_path, suffix, expected):
    path = tmp_path / ("native" + suffix)
    path.write_bytes(b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1" + bytes(512))

    with pytest.raises(KnowledgeImportError) as error:
        parse_file(path)

    assert error.value.code == expected


def test_physical_identifier_columns_are_not_joined_with_display_names(tmp_path):
    path = _xlsx(tmp_path, [
        ["表名", "表英文名", "字段名称", "字段代码", "数据类型"],
        ["订单表", "T_ORDER", "订单状态", "STATUS", "CHAR(3)"],
    ])

    field = parse_file(path).entries[0]

    assert field.table_name == "T_ORDER"
    assert field.field_name == "STATUS"
    assert field.description == "订单状态"
    assert "订单表" in field.text


def test_docx_with_only_empty_table_does_not_import_separator_artifacts(tmp_path):
    path = tmp_path / "empty.docx"
    document = Document()
    document.add_table(rows=1, cols=2)
    document.save(path)

    with pytest.raises(KnowledgeImportError) as error:
        parse_file(path)

    assert error.value.code == "invalid_file"


def test_repeated_long_headers_are_bounded_before_materializing_all_rows(tmp_path, monkeypatch):
    from business_knowledge.tabular import parse_rows
    monkeypatch.setattr("business_knowledge.safety.MAX_TEXT_CHARS", 100)

    with pytest.raises(KnowledgeImportError) as error:
        parse_rows(iter(((1, ("字段名", "类型", "很长的列名称" * 10)), (2, ("ID", "INT", "x")), (3, ("CODE", "TEXT", "y")))), "", "dict.csv")

    assert error.value.code == "limit_exceeded"
