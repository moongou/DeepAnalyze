"""Tiered table catalog: field-name first lookup, evidence, adaptive budgets and resumable indexing."""

import json
import re
from pathlib import Path
import random
import sys
import time

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))

import table_catalog as tc  # noqa: E402
import table_catalog_helper  # noqa: E402
from sql_dataset_artifacts import render_sql_preview  # noqa: E402
from table_catalog_service import IndexReaders, TableCatalogService  # noqa: E402


def _column(name, type_="string", comment="", partition=False):
    return {"name": name, "type": type_, "comment": comment, "is_partition": partition}


def _sample():
    structures = {
        # 表名里没有业务词，字段名对得上。
        "t_main_record": {"comment": "主记录", "columns": [
            _column("decl_no", "string", "报关单号"), _column("decl_count", "bigint", "报关单数量"),
            _column("company_code", "string", "企业编码"), _column("company_name", "string", "企业名称"),
            _column("ds", "string", "业务日期", True),
        ]},
        # 表名像，字段无关。
        "decl_sync_log": {"comment": "同步日志", "columns": [_column("job_id", "bigint"), _column("sync_status"), _column("ds", "string", "", True)]},
        "dwd_cus_decl_d": {"comment": "报关单明细表", "columns": [
            _column("decl_no", "string", "报关单号"), _column("decl_date", "datetime", "申报日期"),
            _column("company_code", "string", "企业编码"), _column("goods_value", "decimal(18,2)", "成交金额"),
            _column("ds", "string", "业务日期", True),
        ]},
        "dim_company": {"comment": "企业基本信息", "columns": [
            _column("company_code", "string", "企业编码"), _column("company_name", "string", "企业名称"),
            _column("credit_code", "string", "统一社会信用代码"), _column("reg_date", "datetime"),
        ]},
        "dim_port": {"comment": "口岸代码表", "columns": [_column("port_code"), _column("port_name"), _column("customs_code")]},
        # 只有名称、数量这类属性字段，与报关单、企业无关。
        "goods_stat": {"comment": "", "columns": [_column("goods_name"), _column("goods_count", "bigint"), _column("cat_name")]},
        "later_table": None,
    }
    return sorted(structures), structures


def _names(candidates):
    return [item.table.name for item in candidates]


# ---- 初判：以字段名为主 ----

def test_candidates_are_ranked_by_field_names_and_carry_matched_fields():
    names, structures = _sample()
    catalog = tc.build_catalog(names, structures)
    terms = tc.tokenize_query("统计报关单数量最多的前10家企业，列出企业名称和报关单数量，绘制条形图")
    chosen = tc.select_candidates(catalog, terms, 10)
    assert chosen, "field names that match the question must produce candidates"
    by_name = {item.table.name: item for item in chosen}
    # 表名不含业务词，靠字段进候选，并写出命中的字段名。
    record = by_name["t_main_record"]
    assert {"decl_no", "decl_count", "company_code", "company_name"} <= set(record.hit_field_names)
    # 只在表名上相似、字段无关的表不进候选。
    assert "decl_sync_log" not in by_name
    # 只沾“名称”“数量”的旁支表不进候选：属性词说明不了表的主题。
    assert "dim_port" not in by_name
    assert "goods_stat" not in by_name
    assert record.concepts == 2  # 报关单、企业
    assert _names(chosen)[0] == "t_main_record"
    # 企业维表只命中一个主题，仍作为可关联的候选列出，但排在后面。
    assert by_name["dim_company"].concepts == 1
    assert _names(chosen).index("dim_company") > _names(chosen).index("dwd_cus_decl_d")


def catalog_for(columns, name="t_status_count", comment=""):
    return tc.build_catalog([name], {name: {"comment": comment, "columns": columns}})


def test_attribute_words_stay_topics_when_nothing_else_names_the_subject():
    # 问题里只有属性词时，它们就是主题，照常能找到表。
    labels = {concept.label: concept for concept in tc.tokenize_query("把数量和名称都列出来").concepts}
    assert labels["数量"].weight == 3 and labels["名称"].weight == 3
    assert _names(tc.select_candidates(catalog_for([_column("status_code"), _column("record_count", "bigint")]),
                                       tc.tokenize_query("状态和数量"), 5)) == ["t_status_count"]
    # 另有主题词时，属性词降为弱线索并排在主题词后面。
    brands = {concept.label: concept for concept in tc.tokenize_query("各品牌的数量").concepts}
    assert brands["品牌"].weight == 3 and brands["数量"].weight == 1
    concepts = tc.tokenize_query("成交金额最高的报关单企业").concepts
    assert [(concept.label, concept.order, concept.weight) for concept in concepts] == [
        ("成交", 0, 3), ("金额", 3, 1), ("报关单", 1, 3), ("企业", 2, 3),
    ]
    names, structures = _sample()
    structures["dim_brand"] = {"comment": "", "columns": [_column("brand_name"), _column("brand_count", "bigint")]}
    catalog = tc.build_catalog(sorted(structures), structures)
    assert _names(tc.select_candidates(catalog, tc.tokenize_query("各品牌的数量"), 5)) == ["dim_brand"]


def test_tables_with_knowledge_rank_first_among_equal_hits():
    names, structures = _sample()
    structures["zz_same_shape"] = {"comment": "主记录另存", "columns": [dict(column) for column in structures["t_main_record"]["columns"]]}
    catalog = tc.build_catalog(sorted(structures), structures, [tc.KnowledgeHint("zz_same_shape", "decl_no", "18 位报关单号")])
    assert _names(tc.select_candidates(catalog, tc.tokenize_query("统计报关单最多的企业"), 5))[0] == "zz_same_shape"


def test_question_words_are_segmented_and_mapped_to_field_abbreviations():
    terms = tc.tokenize_query("企业信用等级怎么查")
    labels = [concept.label for concept in terms.concepts]
    assert labels[:3] == ["企业", "信用", "等级"]
    stems = {stem for concept in terms.concepts for stem in concept.stems}
    assert {"company", "credit", "grade"} <= stems
    # 不打空格、长词被拆开或并在一起，都不丢业务词。
    assert [concept.label for concept in tc.tokenize_query("报关单号对应的账册编号").concepts] == ["报关单", "账册", "编号"]
    assert [concept.label for concept in tc.tokenize_query("按月份统计报关单数量").concepts] == ["月份", "报关单", "数量"]
    assert tc.tokenize_query("继续").empty


def test_no_candidate_without_specific_evidence():
    names, structures = _sample()
    catalog = tc.build_catalog(names, structures)
    assert tc.select_candidates(catalog, tc.tokenize_query("继续"), 10) == []
    text, stats = tc.render_context(catalog, tc.tokenize_query("好的，继续分析"))
    assert stats["candidates"] == 0
    assert "没有从问题或知识里定位到表" in text
    assert "search_tables" in text
    assert "t_main_record" not in text.split("## 候选表")[0].split("## 主题概览")[0]


def test_named_table_is_found_by_full_name_only():
    names, structures = _sample()
    catalog = tc.build_catalog(names, structures)
    chosen = tc.select_candidates(catalog, tc.tokenize_query("dwd_cus_decl_d 这张表的成交金额"), 5)
    assert _names(chosen)[0] == "dwd_cus_decl_d"
    assert tc.describe_table(catalog, "dwd_cus_decl_d_bak").startswith("表目录里没有唯一对应的")


# ---- 物理表与知识表名的对应规则 ----

def test_knowledge_tables_match_physical_tables_only_by_full_name():
    names, structures = _sample()
    structures["dwd_cus_decl_d_bak"] = {"comment": "", "columns": [_column("x"), _column("y")]}
    names = sorted(structures)
    hints = [
        tc.KnowledgeHint("proj_default.dwd_cus_decl_d", "decl_no", "报关单号：18 位"),  # 仅去掉 Project/Schema 前缀后相等
        tc.KnowledgeHint("dwd_cus_decl_d_bak", "x", "备份表"),
        tc.KnowledgeHint("cus_decl", "", "后缀相似，不得对应"),
    ]
    catalog = tc.build_catalog(names, structures, hints)
    matched = {table.name: table.hints for table in catalog.tables if table.hints}
    assert set(matched) == {"dwd_cus_decl_d", "dwd_cus_decl_d_bak"}
    assert [hint.table for hint in catalog.unmatched_hints] == ["cus_decl"]
    text, _stats = tc.render_context(catalog, tc.tokenize_query("报关单号"))
    assert "cus_decl" in text.split("不能在这里取数")[1]


# ---- 二级预算自适应 ----

def _wide_project(count, width):
    structures = {}
    for index in range(count):
        columns = [_column("decl_no"), _column("company_code"), _column("decl_count", "bigint")]
        columns += [_column(f"f{number:03d}_col", "string", "") for number in range(width - 3)]
        structures[f"dwd_wide_{index:02d}"] = {"comment": "宽表", "columns": columns}
    return sorted(structures), structures


def test_detail_budget_lists_all_fields_of_at_most_two_wide_tables():
    names, structures = _wide_project(6, 500)
    catalog = tc.build_catalog(names, structures)
    text, stats = tc.render_context(catalog, tc.tokenize_query("报关单数量最多的企业"))
    blocks = text.split("### ")[1:]
    complete = [block for block in blocks if "另有" not in block]
    assert 1 <= len(complete) <= 2
    assert stats["partial_tables"], "remaining wide tables are truncated with a describe_table hint"
    assert "describe_table(\"dwd_wide_" in text
    assert stats["context_chars"] <= tc.DEFAULT_TOTAL_CHARS + len(tc.RULES_ZH) + len(tc.USAGE_ZH) + 1200
    # 每张列出的表都先详述命中字段。
    assert all("decl_no string ← 报关单" in block for block in blocks)


def test_detail_budget_reaches_twelve_narrow_tables():
    structures = {}
    for index in range(20):
        structures[f"dwd_narrow_{index:02d}"] = {"comment": "", "columns": [
            _column("decl_no"), _column("decl_count", "bigint"), _column("company_code"),
            *[_column(f"c{number}", "string", "") for number in range(7)],
        ]}
    catalog = tc.build_catalog(sorted(structures), structures)
    _text, stats = tc.render_context(catalog, tc.tokenize_query("报关单数量最多的企业"))
    assert stats["detailed_tables"] == 12
    assert stats["partial_tables"] == []


# ---- 规模 ----

def test_first_pass_stays_fast_on_twenty_thousand_tables():
    rng = random.Random(20261210)
    pre = ["decl", "company", "goods", "tax", "port", "ems", "customs", "invoice", "order", "ent", "trade", "fin"]
    noun = ["no", "code", "name", "date", "amount", "count", "flag", "status", "addr", "month", "id"]
    structures = {}
    for index in range(20000):
        width = 500 if index % 200 == 0 else rng.randint(8, 60)
        columns = [_column(f"{rng.choice(pre)}_{rng.choice(noun)}{number}", "string", "") for number in range(width)]
        structures[f"{rng.choice(['ods', 'dwd', 'ads'])}_{rng.choice(['cus', 'trade', 'ent', 'fin'])}_t{index}"] = {
            "comment": "", "columns": columns,
        }
    names = sorted(structures)
    started = time.perf_counter()
    catalog = tc.build_catalog(names, structures)
    build_seconds = time.perf_counter() - started
    terms = tc.tokenize_query("统计报关单数量最多的前10家企业，列出企业名称和报关单数量")
    started = time.perf_counter()
    chosen = tc.select_candidates(catalog, terms, 30)
    assert time.perf_counter() - started < 1.0
    assert len(chosen) == 30 and build_seconds < 20
    started = time.perf_counter()
    _text, stats = tc.render_context(catalog, terms)
    assert time.perf_counter() - started < 1.0
    assert stats["fields_known"] == 20000


# ---- 索引补齐：可续跑、批量结果须抽查 ----

class FakeSource:
    def __init__(self, structures, batch=None, batch_error=None, slow=0.0, list_delay=0.0, list_error=None):
        self.structures, self.batch, self.batch_error, self.slow = structures, batch, batch_error, slow
        self.list_delay, self.list_error = list_delay, list_error
        self.reads: list[str] = []
        self.batch_calls = 0

    def list_names(self):
        if self.list_delay:
            time.sleep(self.list_delay)
        if self.list_error:
            raise self.list_error
        return sorted(self.structures)

    def read_structure(self, name):
        self.reads.append(name)
        if self.slow:
            time.sleep(self.slow)
        if name not in self.structures:
            raise RuntimeError("no such table")
        return self.structures[name]

    def batch_read(self, names):
        self.batch_calls += 1
        if self.batch_error:
            raise self.batch_error
        return {name: self.batch[name] for name in names if name in self.batch}


def _small_project(count=12):
    return {
        f"t{index:02d}": {"comment": f"表{index}",
                          "columns": [_column("decl_no"), *[_column(f"c{number}", "bigint") for number in range(index)]]}
        for index in range(count)
    }


def test_index_fill_resumes_after_it_is_interrupted(tmp_path):
    source = FakeSource(_small_project(40), slow=0.01)
    path = tmp_path / "index.json"
    first = tc.IndexFiller(path, list_names=source.list_names, read_structure=source.read_structure, time_budget=0.12, save_every=3)
    progress = first.run()
    assert 0 < progress["fields_known"] < progress["total"]
    assert first.index["progress"].get("stopped") == "time budget reached"
    saved = tc.load_index(path)
    assert len(saved["structures"]) == progress["fields_known"]
    # 中断后换一个实例（相当于进程重启）继续，不重读已完成的表。
    source.reads = []
    second = tc.IndexFiller(path, list_names=source.list_names, read_structure=source.read_structure, time_budget=30)
    done = second.run()
    assert done["fields_known"] == done["total"] == 40 and done["coverage"] == 1.0
    assert sorted(source.reads) == sorted(set(names for names in source.structures if names not in saved["structures"]))
    assert second.missing_count() == 0 and second.names_stale() is False


def test_batch_metadata_is_used_only_when_spot_checks_agree(tmp_path):
    project = _small_project(10)
    source = FakeSource(project, batch={name: {"columns": list(value["columns"])} for name, value in project.items()})
    filler = tc.IndexFiller(tmp_path / "index.json", list_names=source.list_names, read_structure=source.read_structure,
                            batch_read=source.batch_read, time_budget=30)
    progress = filler.run()
    assert progress["coverage"] == 1.0
    assert filler.index["progress"]["batch"] == "accepted"
    assert len(source.reads) == 5  # 只直读抽查的 5 张

    # 批量结果与直读不一致：整批丢弃，退回逐张读取。
    wrong = {name: {"columns": list(value["columns"])} for name, value in project.items()}
    wrong["t04"]["columns"] = list(wrong["t04"]["columns"]) + [_column("ghost")]
    source = FakeSource(project, batch=wrong)
    filler = tc.IndexFiller(tmp_path / "other.json", list_names=source.list_names, read_structure=source.read_structure,
                            batch_read=source.batch_read, time_budget=30)
    progress = filler.run()
    assert filler.index["progress"]["batch"] == "rejected"
    assert "spot checks differ" in filler.index["progress"]["batch_error"]
    assert progress["coverage"] == 1.0 and "ghost" not in json.dumps(filler.index["structures"]["t04"])

    # 与已有的实测结构不一致（不用联网就能发现）：同样整批丢弃。
    partial = tc.empty_index({"label": "x"})
    partial["names"] = sorted(project)
    partial["structures"] = {name: tc.index_structure(value) for name, value in list(project.items())[:4]}
    partial["names_fetched_at"] = time.strftime("%Y-%m-%dT%H:%M:%S")
    shifted = {name: {"columns": list(value["columns"])} for name, value in project.items()}
    for name in list(shifted)[:4]:
        shifted[name]["columns"] = list(shifted[name]["columns"]) + [_column("extra")]
    source = FakeSource(project, batch=shifted)
    path = tmp_path / "partial.json"
    tc.write_index(path, partial)
    filler = tc.IndexFiller(path, list_names=source.list_names, read_structure=source.read_structure,
                            batch_read=source.batch_read, time_budget=30, batch_threshold=2)
    assert filler.run()["coverage"] == 1.0
    assert filler.index["progress"]["batch"] == "rejected"
    assert "known tables differ" in filler.index["progress"]["batch_error"]
    assert all("extra" not in json.dumps(value) for value in filler.index["structures"].values())

    # 批量查询不可用：记录原因，逐张补齐。
    source = FakeSource(project, batch_error=RuntimeError("no permission"))
    filler = tc.IndexFiller(tmp_path / "third.json", list_names=source.list_names, read_structure=source.read_structure,
                            batch_read=source.batch_read, time_budget=30)
    assert filler.run()["coverage"] == 1.0
    assert filler.index["progress"]["batch"] == "unavailable"


def test_index_reports_coverage_and_rejects_malformed_files(tmp_path):
    index = tc.empty_index({"label": "x"})
    index["names"] = ["a", "b", "c"]
    index["structures"] = {"a": tc.index_structure({"columns": [_column("x"), _column("y", "bigint", "金额", True)]})}
    assert tc.index_progress(index)["coverage"] == round(1 / 3, 4)
    assert tc.index_progress(index)["failed"] == 0
    tc.write_index(tmp_path / "index.json", index)
    loaded = tc.load_index(tmp_path / "index.json")
    assert loaded["structures"]["a"]["columns"].count("\n") == 1
    assert tc.catalog_from_index(loaded).by_name["a"].partition_keys == ("y",)
    (tmp_path / "broken.json").write_text("{\"names\": 3}", encoding="utf-8")
    assert tc.load_index(tmp_path / "broken.json") is None
    merged = tc.merge_index({**index, "structures": {"a": index["structures"]["a"], "old": index["structures"]["a"]}}, index)
    assert set(merged["structures"]) == {"a", "old"}


# ---- 关联键、模型侧查表 ----

def test_join_keys_need_same_name_and_type_and_skip_generic_columns():
    names, structures = _sample()
    catalog = tc.build_catalog(names, structures)
    joins = {join.name: join for join in tc.infer_join_columns(catalog, ["t_main_record", "dwd_cus_decl_d", "dim_company", "dim_port"])}
    assert joins["company_code"].tables == ("t_main_record", "dwd_cus_decl_d", "dim_company")
    assert "ds" not in joins and "port_code" not in joins
    text = tc.related_tables(catalog, "dim_company")
    assert "company_code string：dwd_cus_decl_d、t_main_record" in text


def test_model_side_lookup_reads_only_the_index_file(tmp_path, monkeypatch):
    names, structures = _sample()
    index = tc.empty_index({"label": "maxcompute@demo", "schema": "default"})
    index["names"], index["structures"] = names, {name: tc.index_structure(value) for name, value in structures.items() if value}
    tc.write_index(tmp_path / "index.json", index)
    (tmp_path / "knowledge.json").write_text(json.dumps([["dwd_cus_decl_d", "decl_no", "string", "报关单号：18 位"]], ensure_ascii=False), encoding="utf-8")
    import table_catalog_helper as helper

    helper._load.cache_clear()
    monkeypatch.setenv(helper.DIR_ENV, "")
    assert "没有本地表目录" in helper.search_tables("报关单")
    monkeypatch.setenv(helper.DIR_ENV, str(tmp_path))
    assert "t_main_record" in helper.search_tables("报关单 企业")
    assert "共命中" in helper.search_tables("报关单 并且 字段:company")
    assert helper.describe_table("dwd_cus_decl_d", "金额").count("goods_value") == 1
    assert "尚未索引" in helper.describe_table("later_table")
    assert "报关单号：18 位" in helper.search_knowledge("报关单号")
    assert helper.related_tables("dim_company").startswith("与 dim_company")


# ---- 组合检索 ----

def test_boolean_search_supports_and_or_groups_scopes_and_exclusion():
    names, structures = _sample()
    catalog = tc.build_catalog(names, structures)
    search = lambda query, **kwargs: tc.search_catalog(catalog, query, **kwargs)  # noqa: E731
    assert _items(search("报关单并且企业")) == ["dwd_cus_decl_d", "t_main_record"]
    assert set(_items(search("企业 或者 口岸"))) >= {"dim_company", "dim_port", "t_main_record"}
    assert _items(search("表:t_main 并且 字段:decl_no")) == ["t_main_record"]
    assert _items(search("(企业 或 口岸) 并且 -表:dim")) == ["dwd_cus_decl_d", "t_main_record"]
    assert _items(search("字段:decl_no")) == ["dwd_cus_decl_d", "t_main_record"]
    assert search("报关单并且")["error"] == "检索条件不完整：运算符后面缺少检索词"
    assert search("(报关单")["error"] == "括号没有成对"
    assert search("   ")["error"] == "请输入检索词"
    result = search("报关单并且企业")
    assert result["parsed"] == "含 报关单 并且 含 企业" and result["total"] == 2
    match = result["items"][0]["matches"][0]
    assert match["term"] == "报关单" and "decl_no：报关单号" in match["fields"]
    # 同义词扩展：没有中文注释的表，打开扩展时“企业”也能对上 company_*，关掉就不行。
    plain = tc.build_catalog(
        names,
        {name: {"comment": "", "columns": [{**column, "comment": ""} for column in value["columns"]]}
         for name, value in structures.items() if value},
    )
    assert "dim_company" in _items(tc.search_catalog(plain, "企业"))
    assert _items(tc.search_catalog(plain, "企业", expand=False)) == []
    assert _items(tc.search_catalog(plain, "字段:comp")) == ["dim_company", "dwd_cus_decl_d", "t_main_record"]


def _items(result):
    return [item["name"] for item in result["items"]]


def test_catalog_helpers_are_reachable_through_agent_utils_without_eager_import():
    # 模型习惯从 agent_utils 取工具：真实模型写过 from agent_utils import describe_table。
    import agent_utils

    for name in ("search_tables", "describe_table", "related_tables", "search_knowledge"):
        assert getattr(agent_utils, name) is getattr(table_catalog_helper, name)
    with pytest.raises(AttributeError):
        getattr(agent_utils, "not_a_real_helper")


# ---- 回显：字段全部展示，只按宽度调整行数 ----

def test_sql_preview_lists_every_column_and_adapts_rows_to_width():
    wide_columns = [f"col_{number:03d}" for number in range(500)]
    wide_rows = [tuple(f"值{number}-{row}" for number in range(500)) for row in range(8)]
    text, note, stats = render_sql_preview(wide_columns, wide_rows)
    header = text.split("\n")[0]
    assert header.count(" | ") == 499 and "col_499" in header
    assert stats["rows_shown"] == 2 and stats["columns_total"] == 500
    assert len(text.split("\n")) == 3 and "全部 500 个字段、前 2/8 行" in note

    narrow_rows = [(f"企业{index}", index) for index in range(100)]
    text, note, stats = render_sql_preview(["company_name", "decl_count"], narrow_rows)
    assert stats["rows_shown"] == 20 and len(text.split("\n")) == 21
    assert "前 20/100 行" in note

    text, _note, stats = render_sql_preview(["a", "b"], [("x" * 500, None)])
    assert "… | (null)" in text and stats["cell_chars"] == 80
    assert render_sql_preview(["a"], [])[0] == "(query returned no rows)"


# ---- 上下文附加与装配 ----

def test_catalog_context_is_attached_outside_the_data_budget():
    messages = [{"role": "system", "content": "s"}, {"role": "user", "content": "# Instruction\n问题\n\n# Data\nx"},
                {"role": "assistant", "content": "a"}, {"role": "user", "content": "# Instruction\n继续"}]
    attached = tc.attach_table_catalog_context(messages, "# 表目录\n正文")
    assert attached[1]["content"] == messages[1]["content"] and attached[2] == messages[2]
    assert attached[3]["content"].endswith("# Table catalog\n# 表目录\n正文")
    assert tc.attach_table_catalog_context(messages, "") is messages


def test_service_builds_context_from_snapshot_then_fills_missing_fields(tmp_path):
    project = _small_project(6)
    snapshot = {"source_id": "s1", "source_label": "maxcompute@p", "refreshed_at": "2026-12-01T00:00:00",
                "tables": [{"name": name, "comment": value["comment"], "columns": value["columns"]} for name, value in list(project.items())[:2]]}
    source = FakeSource(project)
    service = TableCatalogService(wait_seconds=3.0, live_tables=2)
    factory = lambda: IndexReaders(list_names=source.list_names, read_structure=source.read_structure)  # noqa: E731
    result = service.context(
        config_root=tmp_path, source={"id": "s1", "db_type": "maxcompute", "config": {"database": "p"}},
        queries=["t00 这张表的字段"], english=False, readers_factory=factory, snapshot=snapshot,
        knowledge_entries=[], knowledge_stamp=None,
    )
    assert result.status in {"ready", "building"} and result.text.startswith("## 找表规则")
    assert "# 表目录（maxcompute@p）" in result.text and "共 6 张表" in result.text
    assert result.stats["candidates"] >= 1 and result.stats["candidate_names"][0] == "t00"
    assert result.helper_dir.startswith(str(tmp_path / "table_catalog"))
    deadline = time.time() + 10
    while service.progress(config_root=tmp_path, source={"id": "s1", "db_type": "maxcompute", "config": {"database": "p"}},
                           readers_factory=factory, snapshot=None, knowledge_entries=[])["running"] and time.time() < deadline:
        time.sleep(0.1)
    progress = service.progress(config_root=tmp_path, source={"id": "s1", "db_type": "maxcompute", "config": {"database": "p"}},
                                readers_factory=factory, snapshot=snapshot, knowledge_entries=[])
    assert progress["progress"]["coverage"] == 1.0
    found = service.search(config_root=tmp_path, source={"id": "s1", "db_type": "maxcompute", "config": {"database": "p"}},
                           query="字段:decl_no", readers_factory=factory, snapshot=snapshot, knowledge_entries=[])
    assert found["ok"] and set(_items(found)) == set(project)


def test_snapshot_tables_are_not_reported_as_the_whole_project(tmp_path):
    project = _small_project(6)
    snapshot = {"source_id": "s1", "source_label": "maxcompute@p", "refreshed_at": "2026-12-01T00:00:00",
                "tables": [{"name": name, "comment": value["comment"], "columns": value["columns"]} for name, value in list(project.items())[:2]]}
    source = {"id": "s1", "db_type": "maxcompute", "config": {"database": "p"}}

    # 取表名比装配慢：快照带来的两张表不能被当成整个项目，要先等后台把表名取回来；
    # 字段还在逐张读，覆盖率要如实写成一部分。
    slow = FakeSource(project, list_delay=0.4, slow=0.3)
    result = TableCatalogService(wait_seconds=3.0).context(
        config_root=tmp_path, source=source, queries=["t00 这张表的字段"], english=False,
        readers_factory=lambda: IndexReaders(list_names=slow.list_names, read_structure=slow.read_structure),
        snapshot=snapshot, knowledge_entries=[], knowledge_stamp=None,
    )
    assert "共 6 张表" in result.text and re.search(r"已知 [23] / 6 张", result.text) and result.status == "building"

    # 表名取不到时如实说明：只覆盖之前载入过结构的表。
    broken = FakeSource(project, list_error=RuntimeError("no permission"))
    result = TableCatalogService(wait_seconds=3.0).context(
        config_root=tmp_path, source={**source, "id": "s2"}, queries=["t00 这张表的字段"], english=False,
        readers_factory=lambda: IndexReaders(list_names=broken.list_names, read_structure=broken.read_structure),
        snapshot=snapshot, knowledge_entries=[], knowledge_stamp=None,
    )
    assert "共 2 张表" in result.text and "表名清单没有取到（no permission）" in result.text and result.status == "building"


def test_service_reports_building_before_names_exist_and_never_raises(tmp_path):
    source = FakeSource(_small_project(3))
    service = TableCatalogService(wait_seconds=0.0)
    factory = lambda: IndexReaders(list_names=source.list_names, read_structure=source.read_structure)  # noqa: E731
    source_of = {"id": "s2", "db_type": "maxcompute", "config": {"database": "p"}}
    result = service.context(config_root=tmp_path, source=source_of, queries=["报关单"], english=False,
                             readers_factory=factory, snapshot=None, knowledge_entries=[])
    assert result.status == "building" and "后台建立" in result.text and result.helper_dir == ""
    broken = lambda: (_ for _ in ()).throw(RuntimeError("connection lost"))  # noqa: E731
    result = TableCatalogService(wait_seconds=0.0).context(
        config_root=tmp_path, source=source_of, queries=["报关单"], english=False,
        readers_factory=broken, snapshot=None, knowledge_entries=[])
    assert result.status == "error" and result.text == ""
    assert service.context(config_root=tmp_path, source=source_of, queries=["q"], english=True,
                           readers_factory=None, snapshot=None, knowledge_entries=[]).status == "disabled"
    assert service.search(config_root=tmp_path, source=source_of, query="x", readers_factory=None, snapshot=None,
                          knowledge_entries=[])["ok"] is False


def test_source_identity_ignores_credentials_but_follows_the_database():
    from table_catalog_service import source_display_label, source_identity

    first = {"id": "s", "db_type": "maxcompute", "config": {"endpoint": "https://e", "database": "proj", "password": "a"}}
    rotated = {**first, "config": {**first["config"], "password": "b"}}
    moved = {**first, "config": {**first["config"], "database": "other"}}
    assert source_identity(first) == source_identity(rotated) != source_identity(moved)
    # 给人看的名字只到项目，不带连接标签里的账号标识。
    assert source_display_label({**first, "label": "maxcompute@account@host:proj"}) == "maxcompute@proj"


@pytest.mark.parametrize("query", ["报关单 并且 企业", "a AND b", "a OR b", "(a)", "-a", "表:a", "NOT a"])
def test_search_parser_round_trips_common_writings(query):
    assert tc.describe_search(tc.parse_search(query))
    assert tc.search_has_operators(query) is True
    assert tc.search_has_operators("报关单 企业") is False


# ---- 后端接线：直接调用真实后端里的装配函数与接口 ----

def _load_backend(monkeypatch, tmp_path):
    import os

    os.environ.setdefault("DEEPANALYZE_DISABLE_FILE_SERVER", "1")
    import backend  # Imported lazily: the application registers optional integrations at import time.

    (tmp_path / "configs" / "alice").mkdir(parents=True)
    monkeypatch.setattr(backend, "CONFIG_BASE_DIR", str(tmp_path / "configs"))
    return backend


class _FakeSource:
    def __init__(self, project):
        self.project, self.reads = project, []

    def list_names(self):
        return sorted(self.project)

    def read_structure(self, name):
        self.reads.append(name)
        return self.project[name]


def _wire_backend(backend, monkeypatch, project):
    source = _FakeSource(project)
    source.real_factory = backend._table_catalog_readers_factory
    monkeypatch.setattr(backend, "_table_catalog_readers_factory", lambda _source: lambda: IndexReaders(
        list_names=source.list_names, read_structure=source.read_structure))
    monkeypatch.setattr(backend, "_table_catalog_snapshot", lambda _username, _source_id: None)
    monkeypatch.setattr(backend, "_table_catalog_knowledge", lambda _username: ([], (), None))

    def saved(_username, source_id):
        if source_id != "s-glue":
            raise LookupError("saved source not found")
        return "maxcompute", {"database": "proj"}, "x"

    monkeypatch.setattr(backend, "_saved_database_preview_source", saved)
    original_load = backend._load_user_config
    connections = {"connections": [{"id": "s-glue", "dbType": "maxcompute", "config": {"database": "proj"}}]}

    def load(username, filename, default=None):
        return connections if filename == "database_connections.json" else original_load(username, filename, default)

    monkeypatch.setattr(backend, "_load_user_config", load)
    return source


def test_backend_glue_returns_a_dict_and_fills_the_index(tmp_path, monkeypatch):
    backend = _load_backend(monkeypatch, tmp_path)
    project = _small_project(5)
    source = _wire_backend(backend, monkeypatch, project)
    saved = {"id": "s-glue", "db_type": "maxcompute", "config": {"database": "proj"}}

    outcome = backend.build_table_catalog_context("alice", saved, ["t03 这张表的字段"], "zh-CN")
    assert set(outcome) == {"text", "stats", "status", "helper_dir"}
    assert outcome["status"] in {"ready", "building"} and outcome["text"].startswith("## 找表规则")
    assert outcome["stats"]["candidate_names"][0] == "t03" and outcome["helper_dir"].endswith("table_catalog") is False
    assert [item["id"] for item in backend._table_catalog_sources_for_analysis("alice", [{"id": "s-glue"}])] == ["s-glue"]
    assert backend._table_catalog_sources_for_analysis("alice", [{"id": "missing"}]) == []
    # 真实的工厂：默认只接管 MaxCompute，关系型数据库源不建目录，调用方保持原路径。
    assert source.real_factory({"id": "x", "db_type": "postgresql", "config": {}}) is None
    assert callable(source.real_factory({"id": "s", "db_type": "maxcompute", "config": {}}))

    # Python 代码前缀：把目录位置和查表函数放进模型代码的命名空间。
    prelude = backend._table_catalog_python_prelude(outcome["helper_dir"])
    assert "from table_catalog_helper import search_tables" in prelude and outcome["helper_dir"] in prelude
    assert backend._table_catalog_python_prelude("") == ""
    import os

    previous = os.environ.get("DEEPANALYZE_TABLE_CATALOG_DIR")
    namespace = {}
    try:
        exec(compile(prelude, "<prelude>", "exec"), namespace)  # noqa: S102
        assert os.environ["DEEPANALYZE_TABLE_CATALOG_DIR"] == outcome["helper_dir"]
        assert callable(namespace["search_tables"])
    finally:
        os.environ.pop("DEEPANALYZE_TABLE_CATALOG_DIR", None) if previous is None else os.environ.__setitem__(
            "DEEPANALYZE_TABLE_CATALOG_DIR", previous)


def test_backend_table_listing_searches_field_names_for_the_saved_connection(tmp_path, monkeypatch):
    import asyncio

    backend = _load_backend(monkeypatch, tmp_path)
    project = _small_project(4)
    _wire_backend(backend, monkeypatch, project)
    backend.build_table_catalog_context("alice", {"id": "s-glue", "db_type": "maxcompute", "config": {"database": "proj"}},
                                        ["t00"], "zh-CN")

    class Client:
        def list_tables(self, **_kwargs):
            return [type("Table", (), {"name": name})() for name in sorted(project)]

    monkeypatch.setattr(backend, "_build_maxcompute_client", lambda _config: Client())
    body = {"db_type": "maxcompute", "config": {"database": "proj"}, "offset": 0, "limit": 50}
    # 没有账户信息（匿名请求）：只按表名找，字段 c2 对不上任何表名。
    anonymous = asyncio.run(backend.list_database_tables({**body, "query": "c2"}))
    assert anonymous["success"] and anonymous["tables"] == [] and anonymous["field_search"] is False
    # 进程内调用带账户，且连接与该账户保存的是同一个库：关键字同时按字段名找。
    scoped = asyncio.run(backend.list_database_tables({**body, "query": "c2"}, owner="alice"))
    assert [item["name"] for item in scoped["tables"]] == ["t03"] and scoped["field_search"] is True
    # 连接指向别的库：不借用该账户的表目录。
    other = asyncio.run(backend.list_database_tables({**body, "query": "c2", "config": {"database": "other"}}, owner="alice"))
    assert other["tables"] == [] and other["field_search"] is False
    plain = asyncio.run(backend.list_database_tables({**body, "query": ""}, owner="alice"))
    assert plain["total_matched"] == 4 and plain["limit"] == 50


def test_candidates_take_turns_between_table_name_families():
    # 两万张表里常有几百张名字只差后缀、字段雷同的表：名额不能被一个家族占满，否则名字不同的表永远露不了面。
    structures = {}
    for index in range(60):
        structures[f"dwd_cus_decl_detail_df_{index}"] = {"comment": "", "columns": [
            _column("decl_no", "string", "报关单号"), _column("company_code", "string", "企业编码"), _column("ds", "string", "", True),
        ]}
    structures["customs_declarations"] = {"comment": "", "columns": [
        _column("declaration_no", "string", "报关单号"), _column("company_name", "string", "企业名称"),
    ]}
    catalog = tc.build_catalog(sorted(structures), structures)
    chosen = tc.select_candidates(catalog, tc.tokenize_query("统计报关单最多的企业"), 30)
    names = _names(chosen)
    assert "customs_declarations" in names
    assert sum(1 for name in names if name.startswith("dwd_cus_decl_detail")) == 29
    # 家族很多时与按得分取前 N 张一致：每个家族本来最多一张。
    many = {f"t_family_{index}_x": {"comment": "", "columns": [_column("decl_no", "string", "报关单号")]} for index in range(50)}
    catalog = tc.build_catalog(sorted(many), many)
    plain = sorted(many, key=str.casefold)[:30]
    assert sorted(_names(tc.select_candidates(catalog, tc.tokenize_query("报关单"), 30))) == plain
    assert tc.name_family("proj.dwd_cus_decl_detail_df") == ("cus", "decl")
    assert tc.name_family("DimCompanyInfo") == ("company", "info")
    assert tc.name_family("t12345") == ("t12345",)


def test_tables_whose_structure_the_user_loaded_rank_first():
    names, structures = _sample()
    structures["zz_same_shape"] = {"comment": "主记录另存", "columns": [dict(column) for column in structures["t_main_record"]["columns"]]}
    index = tc.empty_index()
    tc.index_apply_snapshot(index, {
        "refreshed_at": "2026-12-10T10:00:00", "tables": [
            {"name": "zz_same_shape", "columns": structures["zz_same_shape"]["columns"]}, {"name": "gone_table", "columns": []},
        ],
    })
    index["names"], index["structures"] = sorted(structures), {name: tc.index_structure(value) for name, value in structures.items()}
    catalog = tc.catalog_from_index(index)
    assert index["loaded"] == ["zz_same_shape"]  # 快照里已不存在的表不算
    assert catalog.locate("zz_same_shape").loaded and not catalog.locate("t_main_record").loaded
    assert _names(tc.select_candidates(catalog, tc.tokenize_query("统计报关单最多的企业"), 5))[0] == "zz_same_shape"
    text, _stats = tc.render_context(catalog, tc.tokenize_query("统计报关单最多的企业"))
    assert "已载入过结构" in text


# ---- 表业务描述 ----

def _description(name, **kwargs):
    return tc.TableDescription(name=name, **kwargs)


def test_descriptions_attach_only_by_full_name_or_manual_binding():
    names = ["cus.dwd_cus_decl_d", "dwd_cus_manifest_d", "dwd_cus_decl_d_ext"]
    attached = tc.attach_descriptions(names, [
        _description("DWD_CUS_DECL_D", status="confirmed"),               # 去掉前缀后唯一对应
        _description("cus.dwd_cus_manifest_d"),                            # 完整名称相等
        _description("made_up_table"),                                     # 没有这张物理表
        _description("customs_extension", physical="DWD_CUS_DECL_D_EXT"),  # 人工关联到名字不同的物理表
        _description("decl_d"),                                            # 后缀相似不算
        _description("dwd_cus_manifest_d", status="confirmed"),            # 同样对得上时，已确认的优先
    ])
    assert set(attached) == {"cus.dwd_cus_decl_d", "dwd_cus_manifest_d", "dwd_cus_decl_d_ext"}
    assert attached["cus.dwd_cus_decl_d"].status == "confirmed"
    assert attached["dwd_cus_manifest_d"].status == "confirmed"
    assert attached["dwd_cus_decl_d_ext"].name == "customs_extension"
    assert tc.attach_descriptions(["a.t_x", "b.t_x"], [_description("t_x")]) == {}  # 去掉前缀后不唯一：不猜
    assert tc.attach_descriptions(["t_x"], [_description("other", physical="missing")]) == {}
    bound = [_description("customs_extension", bindings={"s1": "cus.dwd_cus_decl_d_ext"})]
    assert tc.for_source(bound, "s1")[0].physical == "cus.dwd_cus_decl_d_ext"
    assert tc.for_source(bound, "s2")[0].physical == ""


def test_descriptions_enter_the_index_and_reach_the_prompt():
    names, structures = _sample()
    description = _description(
        "dwd_cus_decl_d", business_name="报关单明细", aliases=("进口报关单",), summary="一票报关单的一个商品项一行。",
        grain="商品项粒度", caliber="按申报日期统计，金额单位为美元", caveats="金额为 0 表示尚未成交",
        fields=(("goods_value", "成交金额", "美元"), ("decl_date", "申报日期", "")), status="confirmed",
    )
    catalog = tc.build_catalog(names, structures, (), descriptions=[
        description, _description("dim_company", business_name="企业基本信息", summary="一户企业一行，记录企业的基本信息。"),
    ])
    table = catalog.locate("dwd_cus_decl_d")
    assert table.description is description
    assert table.field_notes == {"goods_value": ("成交金额", "美元"), "decl_date": ("申报日期", "")}
    assert catalog.coverage()["with_description"] == 2 and catalog.coverage()["confirmed_descriptions"] == 1
    assert catalog.locate("dim_port").description is None

    # 用业务词也能找到表：描述里的词进了检索索引。
    candidates = tc.select_candidates(catalog, tc.tokenize_query("商品项粒度是什么"))
    assert "dwd_cus_decl_d" in [item.table.name for item in candidates]
    text, _stats = tc.render_context(catalog, tc.tokenize_query("报关单 企业"))
    assert "有表业务描述的表 2 张（已确认 1 张）" in text
    assert "有表描述（已确认）" in text and "有表描述（待确认）" in text
    assert "业务描述（已确认），业务名：报关单明细" in text and "粒度：商品项粒度" in text
    assert "0. 候选表或用户点名的表带有「业务描述」" in text
    english, _stats = tc.render_context(catalog, tc.tokenize_query("报关单 成交金额"), english=True)
    assert "Business description (confirmed)" in english

    detail = tc.describe_table(catalog, "dwd_cus_decl_d", "goods")
    assert "业务描述（已确认；资料里写作 dwd_cus_decl_d；别名：进口报关单）" in detail
    assert "摘要：一票报关单的一个商品项一行。" in detail and "口径：按申报日期统计，金额单位为美元" in detail
    assert "- goods_value decimal：成交金额（代码：美元）" in detail
    assert "字段释义：goods_value：成交金额（代码：美元）；decl_date：申报日期" in detail
    assert "业务描述" not in tc.describe_table(catalog, "dim_port")
    found = tc.search_catalog(catalog, "释义:商品项")
    assert [item["name"] for item in found["items"]] == ["dwd_cus_decl_d"]
    assert found["items"][0]["described"] is True and found["items"][0]["business_name"] == "报关单明细"


def test_knowledge_file_v2_carries_descriptions_and_v1_still_reads():
    description = _description("dwd_cus_decl_d", summary="报关单明细", fields=(("decl_no", "报关单号", ""),), status="confirmed")
    payload = tc.knowledge_payload([tc.KnowledgeHint("dwd_cus_decl_d", "decl_no", "报关单号", "string")], [description])
    assert payload["version"] == 2 and payload["entries"] == [["dwd_cus_decl_d", "decl_no", "string", "报关单号"]]
    hints, descriptions = tc.parse_knowledge(payload)
    assert hints == [tc.KnowledgeHint("dwd_cus_decl_d", "decl_no", "报关单号", "string")]
    assert descriptions[0].name == "dwd_cus_decl_d" and descriptions[0].status == "confirmed"
    assert descriptions[0].fields == (("decl_no", "报关单号", ""),)
    legacy_hints, legacy_descriptions = tc.parse_knowledge([["dwd_cus_decl_d", "decl_no", "string", "报关单号"]])
    assert len(legacy_hints) == 1 and legacy_descriptions == []
    assert tc.parse_knowledge("garbage") == ([], [])


def test_model_side_lookup_shows_descriptions(tmp_path, monkeypatch):
    names, structures = _sample()
    index = tc.empty_index({"label": "maxcompute@demo", "schema": "default"})
    index["names"], index["structures"] = names, {name: tc.index_structure(value) for name, value in structures.items() if value}
    tc.write_index(tmp_path / "index.json", index)
    description = _description("dwd_cus_decl_d", business_name="报关单明细", summary="一票报关单的一个商品项一行。",
                               fields=(("goods_value", "成交金额", "美元"),), status="confirmed")
    knowledge = tmp_path / "knowledge.json"
    knowledge.write_text(json.dumps([["dwd_cus_decl_d", "decl_no", "string", "报关单号：18 位"]], ensure_ascii=False), encoding="utf-8")
    import table_catalog_helper as helper

    monkeypatch.setenv(helper.DIR_ENV, str(tmp_path))
    assert "业务描述" not in helper.describe_table("dwd_cus_decl_d")  # 第 1 版知识文件：只有释义

    knowledge.write_text(json.dumps(tc.knowledge_payload([], [description]), ensure_ascii=False), encoding="utf-8")
    text = helper.describe_table("dwd_cus_decl_d", "金额")
    assert "业务描述（已确认；资料里写作 dwd_cus_decl_d）" in text
    assert "- goods_value decimal：成交金额（代码：美元）" in text
    found = helper.search_knowledge("商品项")
    assert "相关的表业务描述 1 张" in found
    assert "dwd_cus_decl_d（报关单明细）【已确认】：一票报关单的一个商品项一行。" in found


def test_service_carries_descriptions_into_context_and_knowledge_file(tmp_path):
    from table_catalog_service import index_directory

    names, structures = _sample()
    snapshot = {"source_id": "s1", "source_label": "maxcompute@p", "refreshed_at": "2026-12-01T00:00:00",
                "tables": [{"name": name, "comment": value["comment"], "columns": value["columns"]}
                           for name, value in structures.items() if value]}
    source = FakeSource(structures)
    service = TableCatalogService(wait_seconds=0.5, live_tables=1)
    settings = {
        "config_root": tmp_path, "source": {"id": "s1", "db_type": "maxcompute", "config": {"database": "p"}},
        "readers_factory": lambda: IndexReaders(list_names=source.list_names, read_structure=source.read_structure),
        "snapshot": snapshot, "knowledge_entries": [],
    }
    result = service.context(queries=["报关单 成交金额"], english=False, knowledge_stamp=None, **settings)
    assert "有表描述" not in result.text

    service.set_descriptions(tmp_path, [
        _description("dwd_cus_decl_d", business_name="报关单明细", summary="一票报关单的一个商品项一行。",
                     fields=(("goods_value", "成交金额", "美元"),), status="confirmed"),
    ], "stamp-1")
    result = service.context(queries=["报关单 成交金额"], english=False, knowledge_stamp=None, **settings)
    assert "有表业务描述的表 1 张（已确认 1 张）" in result.text
    assert "业务描述（已确认），业务名：报关单明细" in result.text
    # “数据表检索”页的概览也报有表描述的表数
    assert service.progress(**settings)["descriptions"] == {"with_description": 1, "confirmed_descriptions": 1}
    payload = json.loads((index_directory(tmp_path, settings["source"]) / tc.KNOWLEDGE_FILENAME).read_text(encoding="utf-8"))
    assert payload["version"] == 2 and payload["descriptions"][0][0] == "dwd_cus_decl_d"

    # 人工关联：描述里的名字与物理表不同，按人的指定对应。
    service.set_descriptions(tmp_path, [_description("customs_extension", summary="口岸扩展说明", bindings={"s1": "dim_port"})], "stamp-2")
    described = service.describe(name="dim_port", **settings)
    assert described["ok"] and described["description"]["summary"] == "口岸扩展说明"
    found = service.search(query="释义:口岸扩展", **settings)
    assert [item["name"] for item in found["items"]] == ["dim_port"]
    assert "表描述：口岸扩展说明" in found["items"][0]["matches"][0]["texts"]
    service.context(queries=["口岸"], english=False, knowledge_stamp=None, **settings)
    payload = json.loads((index_directory(tmp_path, settings["source"]) / tc.KNOWLEDGE_FILENAME).read_text(encoding="utf-8"))
    assert payload["descriptions"][0][9] == "dim_port"
