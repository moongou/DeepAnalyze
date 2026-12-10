#!/usr/bin/env python3
"""演练用：造一个“旧版应用”的账户配置目录，或把真实的数据库配置改写成容器内可用的副本。不输出任何配置值。

    python config_carry_seed.py synthetic <旧账户目录>
    python config_carry_seed.py real <目标文件> <来源 database_connections.json> <数据库主机名>

synthetic 生成旧网页版保存在 configs/<账户>/ 下的：模型配置、数据源、当前数据库知识（已确认数据字典由它派生）、
数据源业务记忆、知识库设置与两个较早的字典文件、战法库（一条已发布的战法）、表业务描述（一条已确认的描述）。全部是合成数据，不含真实密钥；
业务知识库由调用方用应用自带的导入命令另建。须在应用的 demo/chat 下、把它放进 PYTHONPATH 后执行。
real 把来源文件复制到目标文件，并把指向本机的数据库地址换成给定主机名（容器内访问宿主机上的数据库用）。
"""
from __future__ import annotations

import io
import json
import os
import sys
from pathlib import Path

ODPS_ID = "src-old-odps"
PG_ID = "src-old-pg"
ANALYSIS_ID = "prov-old-analysis"
EMBEDDING_ID = "prov-old-embedding"
TACTIC_TITLE = "持续低价分析"
TACTIC_MARKER = "反证检查：规格差异和贸易条件可能解释价格变化。"
DESCRIPTION_MARKER = "旧版表描述：只统计已结关的报关单。"

SNAPSHOT = {
    "source_id": ODPS_ID,
    "source_label": "旧版生产ODPS",
    "project": "dw_old",
    "endpoint": "http://odps.invalid/api",
    "schema": "",
    "refreshed_at": "2026-01-01T00:00:00",
    "tables": [{
        "name": "KDECLX",
        "comment": "演练用表",
        "columns": [
            {"name": "DECL_NO", "type": "string", "comment": "申报单号"},
            {"name": "DECL_MODE", "type": "string", "comment": "监管方式代码"},
        ],
    }],
}


def write_json(path: Path, payload) -> None:
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")


def provider(identifier: str, label: str, model: str) -> dict:
    return {
        "id": identifier,
        "providerType": "openai",
        "label": label,
        "description": "旧版网页版保存的模型",
        "baseUrl": "http://model.invalid/v1",
        "model": model,
        "apiKey": "sk-synthetic-key-of-the-old-version",
        "supportsOpenAICompatible": True,
        "isLocal": False,
        "headers": {},
        "providerLabel": "OpenAI 兼容接口",
        "enabled": True,
        "connectionStatus": "unknown",
        "testedAt": "",
    }


def synthetic(root: Path) -> int:
    root.mkdir(parents=True, exist_ok=True)
    analysis = [provider(ANALYSIS_ID, "旧版分析模型", "old-analysis-model"), provider("prov-old-backup", "旧版备用模型", "old-backup-model")]
    embedding = provider(EMBEDDING_ID, "旧版向量模型", "old-embedding-model")
    write_json(root / "model_providers.json", {
        "providers": [*analysis, embedding],
        "selected_id": ANALYSIS_ID,
        "roles": {
            "analysis": {"providers": analysis, "selected_id": ANALYSIS_ID},
            "vector": {"providers": [embedding], "selected_id": EMBEDDING_ID},
        },
    })
    write_json(root / "database_connections.json", {"connections": [
        {"id": ODPS_ID, "dbType": "maxcompute", "label": "旧版生产ODPS", "config": {
            "host": "http://odps.invalid/api", "port": "", "database": "dw_old", "user": "synthetic-access-key-id",
            "password": "synthetic-access-key-secret", "properties": "", "region": "", "use_env_credentials": False,
            "tunnel_endpoint": "http://dt.invalid", "logview_host": "", "quota_name": "", "endpoint_mode": "", "schema": ""}},
        {"id": PG_ID, "dbType": "postgresql", "label": "旧版报关库", "config": {
            "host": "db.invalid", "port": "5432", "database": "cus", "user": "synthetic-reader", "password": "synthetic-password",
            "properties": "", "region": "", "schema": "", "endpoint_mode": ""}},
    ]})
    write_json(root / "current_database_knowledge.json", SNAPSHOT)
    write_json(root / "current_database_knowledge_sources.json", {"sources": {ODPS_ID: SNAPSHOT}})
    write_json(root / "knowledge_settings.json", {
        "knowledge_base_enabled": True, "providers_enabled": True,
        "internal_preferences": {"preferred_view": "html", "show_hints": True, "auto_open_yutu_after_analysis": False},
    })
    write_json(root / "database_knowledge_base.json", {"sources": []})
    write_json(root / "data_dictionary_knowledge_base.json", {"entries": []})

    # 与旧版应用一样：看过一次“已确认数据字典”之后，账户目录下才有这个库。
    from confirmed_dictionary_sources import ensure_dictionary
    ensure_dictionary(root, ODPS_ID)

    from datasource_memory import DataSourceMemoryStore
    memory = DataSourceMemoryStore(lambda username: str(root))
    rule = memory.upsert_rule(
        "oldacct", ODPS_ID,
        {"term": "报关单", "definition": "一份报关单对应一个申报单号，统计报关单数量时按申报单号去重。"},
        source_label="旧版生产ODPS", db_type="maxcompute",
    )
    if not rule:
        raise SystemExit("数据源业务记忆的规则没有被保存")

    from docx import Document
    from tactics.documents import add_source
    from tactics.store import TacticsStore

    tactics = TacticsStore(root / "tactics")
    document = Document()
    document.add_paragraph("持续低价分析：先核对单位、币种和可比商品，再验证低价是否持续。")
    document.add_paragraph(TACTIC_MARKER)
    stream = io.BytesIO()
    document.save(stream)
    source = add_source(tactics, "旧版价格方法.docx", stream.getvalue())
    tactic = tactics.create({
        "title": TACTIC_TITLE, "kind": "tactic", "source_ids": [source["id"]],
        "content": f"## 适用条件\n可比商品价格分析。\n## 反证检查\n{TACTIC_MARKER}\n## 来源\n[source:{source['id']} paragraph:2]",
    })
    tactics.publish(tactic["id"])

    # 旧版应用整理过表业务描述时，账户目录下有这个库（原件目录 + SQLite）。这里直接建一条已确认的描述。
    from table_descriptions import DescriptionStore

    descriptions = DescriptionStore(root / "table_descriptions")
    descriptions.create_table({
        "name": "KDECLX", "business_name": "报关单表头", "aliases": [], "summary": DESCRIPTION_MARKER,
        "grain": "一行是一票报关单", "caliber": "", "caveats": "", "fields": [],
    })

    created = sorted(path.name for path in root.iterdir() if path.name not in ("business_knowledge", "table_descriptions"))
    print("已生成旧版账户的配置：", "、".join(created), "、tactics/（1 条已发布的战法）")
    return 0


def real(target: Path, source: Path, host: str) -> int:
    data = json.loads(source.read_text(encoding="utf-8"))
    changed = 0
    for item in data.get("connections") or []:
        config = item.get("config") if isinstance(item, dict) else None
        if not isinstance(config, dict):
            continue
        for key in ("host", "endpoint"):
            if str(config.get(key) or "") in ("localhost", "127.0.0.1", "::1"):
                config[key] = host
                changed += 1
    target.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    os.chmod(target, 0o600)
    print(f"已生成容器内可用的副本：{len(data.get('connections') or [])} 个数据源，其中 {changed} 个把本机地址换成了 {host}")
    return 0


def main(argv: list[str]) -> int:
    if len(argv) >= 3 and argv[1] == "synthetic":
        return synthetic(Path(argv[2]))
    if len(argv) == 5 and argv[1] == "real":
        return real(Path(argv[2]), Path(argv[3]), argv[4])
    print(__doc__)
    return 64


if __name__ == "__main__":
    sys.exit(main(sys.argv))
