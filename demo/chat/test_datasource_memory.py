"""数据源记忆（Data Source Memory）单元测试。

覆盖：抽取启发式（正/负样本）、存储往返、去重、ACTIVE/INACTIVE 过滤、删除、
plan 阶段提示生成（含同名多口径标注）、任务结束自动沉淀（绑定到 source_id、跳过重复）。
"""

from __future__ import annotations

import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from datasource_memory import (  # noqa: E402
    DataSourceMemoryStore,
    extract_caliber_rules,
    normalize_rule,
)


def _store(tmp_path) -> DataSourceMemoryStore:
    return DataSourceMemoryStore(lambda username: str(tmp_path / username))


SOURCE = {"id": "db_postgresql_localhost_5432_postgres_cus", "label": "海关库", "db_type": "postgresql"}


# --- extract_caliber_rules ---------------------------------------------------

def test_extract_sql_aggregate_metric():
    text = "我们约定 Sales = SUM(deals.deal_amount) WHERE deal_stage='closed-won' 作为销售口径。"
    rules = extract_caliber_rules(text)
    terms = {r["term"].lower() for r in rules}
    assert "sales" in terms
    sales = next(r for r in rules if r["term"].lower() == "sales")
    assert "SUM(" in sales["sql"].upper()


def test_extract_caliber_phrase():
    text = "营收口径为：按合同签约金额累计，不含税。"
    rules = extract_caliber_rules(text)
    assert any("营收" in r["term"] for r in rules)


def test_extract_an_suffix_pattern():
    text = "营收按完成交易金额算，后续都用这个口径。"
    rules = extract_caliber_rules(text)
    assert any("营收" in r["term"] for r in rules)


def test_extract_skips_plain_prose():
    text = "今天我们聊了聊天气，还讨论了一下下周的安排，没有定义任何指标。"
    assert extract_caliber_rules(text) == []


# --- storage round-trip + dedupe --------------------------------------------

def test_upsert_and_list_roundtrip(tmp_path):
    store = _store(tmp_path)
    rule = {"term": "活跃企业", "definition": "近 30 天有进口申报记录的企业", "kind": "caliber"}
    saved = store.upsert_rule("rfg", SOURCE["id"], rule, source_label=SOURCE["label"], db_type=SOURCE["db_type"])
    assert saved is not None
    rules = store.list_rules("rfg", SOURCE["id"])
    assert len(rules) == 1
    assert rules[0]["term"] == "活跃企业"
    meta = store.get_source_meta("rfg", SOURCE["id"])
    assert meta["source_label"] == "海关库"
    assert meta["rule_count"] == 1


def test_dedupe_same_term_definition_updates(tmp_path):
    store = _store(tmp_path)
    rule = {"term": "活跃企业", "definition": "近 30 天有进口申报记录的企业"}
    first = store.upsert_rule("rfg", SOURCE["id"], rule)
    second = store.upsert_rule("rfg", SOURCE["id"], dict(rule))
    rules = store.list_rules("rfg", SOURCE["id"])
    assert len(rules) == 1
    assert first["id"] == second["id"]


def test_same_term_different_definition_both_kept(tmp_path):
    store = _store(tmp_path)
    store.upsert_rule("rfg", SOURCE["id"], {"term": "销售额", "definition": "按合同签约金额累计统计"})
    store.upsert_rule("rfg", SOURCE["id"], {"term": "销售额", "definition": "按实际到账金额累计统计"})
    rules = store.list_rules("rfg", SOURCE["id"])
    assert len(rules) == 2


# --- ACTIVE / INACTIVE filtering --------------------------------------------

def test_status_toggle_and_active_filter(tmp_path):
    store = _store(tmp_path)
    saved = store.upsert_rule("rfg", SOURCE["id"], {"term": "活跃企业", "definition": "近 30 天有申报的企业"})
    assert store.set_rule_status("rfg", SOURCE["id"], saved["id"], "INACTIVE") is True
    assert store.list_rules("rfg", SOURCE["id"], only_active=True) == []
    assert len(store.list_rules("rfg", SOURCE["id"])) == 1
    assert store.set_rule_status("rfg", SOURCE["id"], saved["id"], "BOGUS") is False


def test_delete_rule(tmp_path):
    store = _store(tmp_path)
    saved = store.upsert_rule("rfg", SOURCE["id"], {"term": "活跃企业", "definition": "近 30 天有申报的企业"})
    assert store.delete_rule("rfg", SOURCE["id"], saved["id"]) is True
    assert store.list_rules("rfg", SOURCE["id"]) == []
    assert store.delete_rule("rfg", SOURCE["id"], saved["id"]) is False


# --- build_memory_prompt -----------------------------------------------------

def test_build_memory_prompt_includes_rules(tmp_path):
    store = _store(tmp_path)
    store.upsert_rule("rfg", SOURCE["id"], {"term": "销售额", "definition": "SUM(deals.amount) WHERE stage='won'", "kind": "metric"})
    prompt = store.build_memory_prompt("rfg", [SOURCE], language="zh-CN")
    assert "数据源记忆" in prompt
    assert "销售额" in prompt


def test_build_memory_prompt_flags_multi_caliber(tmp_path):
    store = _store(tmp_path)
    store.upsert_rule("rfg", SOURCE["id"], {"term": "销售额", "definition": "按合同签约金额累计统计"})
    store.upsert_rule("rfg", SOURCE["id"], {"term": "销售额", "definition": "按实际到账金额累计统计"})
    prompt = store.build_memory_prompt("rfg", [SOURCE], language="zh-CN")
    assert "多套口径" in prompt
    assert "销售额" in prompt


def test_build_memory_prompt_only_active(tmp_path):
    store = _store(tmp_path)
    saved = store.upsert_rule("rfg", SOURCE["id"], {"term": "活跃企业", "definition": "近 30 天有申报记录"})
    store.set_rule_status("rfg", SOURCE["id"], saved["id"], "INACTIVE")
    prompt = store.build_memory_prompt("rfg", [SOURCE], language="zh-CN")
    assert prompt == ""


# --- harvest_from_session ----------------------------------------------------

def test_harvest_binds_to_source_and_skips_duplicates(tmp_path):
    store = _store(tmp_path)
    text = "Sales = SUM(deals.deal_amount) WHERE deal_stage='closed-won'。营收口径为：按合同签约金额累计。"
    first = store.harvest_from_session("rfg", [SOURCE], text, origin_session="sess-1")
    assert first, "首轮应沉淀出至少一条规则"
    assert all(item["source_id"] == SOURCE["id"] for item in first)
    # 再次用相同文本沉淀，应全部命中已存在口径而跳过
    second = store.harvest_from_session("rfg", [SOURCE], text, origin_session="sess-2")
    assert second == []


def test_normalize_rule_requires_term_and_definition():
    assert normalize_rule({"term": "", "definition": "x" * 10}) is None
    assert normalize_rule({"term": "x", "definition": "短"}) is None
    assert normalize_rule({"term": "活跃企业", "definition": "近 30 天有申报记录"}) is not None


def test_harvest_only_creates_inactive_candidates(tmp_path):
    store = _store(tmp_path)
    rows = store.harvest_from_session('rfg', [SOURCE], 'Sales = SUM(deals.amount)', 'session1')
    assert rows and all(row['status'] == 'INACTIVE' for row in rows)
    assert rows[0]['review_status'] == 'pending'
    assert store.build_memory_prompt('rfg', [SOURCE]) == ''


def test_multisource_harvest_never_duplicates_unattributed_rules(tmp_path):
    store = _store(tmp_path)
    other = {'id': 'db2'}
    rows = store.harvest_from_session('rfg', [SOURCE, other], 'Sales = SUM(deals.amount)')
    assert len(rows) == 1
    assert rows[0]['source_id'] == '__unassigned__'
    assert not store.list_rules('rfg', SOURCE['id'])
    assert not store.list_rules('rfg', 'db2')


def test_harvest_does_not_deactivate_existing_manual_rule(tmp_path):
    store = _store(tmp_path)
    store.upsert_rule('rfg', SOURCE['id'], {'term':'Sales', 'definition':'SUM(deals.amount)'})
    store.harvest_from_session('rfg', [SOURCE], 'Sales = SUM(deals.amount)')
    assert store.list_rules('rfg', SOURCE['id'], only_active=True)


def test_pending_candidates_cannot_be_activated_through_legacy_methods(tmp_path):
    store = _store(tmp_path)
    row = store.harvest_from_session('rfg', [SOURCE], 'Sales = SUM(deals.amount)')[0]
    assert not store.set_rule_status('rfg', SOURCE['id'], row['id'], 'ACTIVE')
    assert not store.upsert_rule('rfg', SOURCE['id'], {
        'id':row['id'], 'term':row['term'], 'definition':row['definition'], 'status':'ACTIVE'})
    assert not store.build_memory_prompt('rfg', [SOURCE])


def test_extra_rule_explicit_source_binding_is_respected(tmp_path):
    store = _store(tmp_path)
    rows = store.harvest_from_session('rfg', [SOURCE, {'id':'db2'}], '', extra_rules=[
        {'term':'金额', 'definition':'按完成交易金额汇总统计', 'source_id':'db2'}])
    assert len(rows) == 1 and rows[0]['source_id'] == 'db2'
    assert not store.list_rules('rfg', SOURCE['id'])
