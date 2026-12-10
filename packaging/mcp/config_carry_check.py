#!/usr/bin/env python3
"""演练用：核对一个账户配置目录能否被新版读取配置所用的函数读到。只打印数量与是否成立，不打印配置值。

    python config_carry_check.py <账户目录>

须在应用的 demo/chat 下、把它放进 PYTHONPATH 后执行。对“旧版账户目录”与“复制后的新账户目录”做的是同一组核对：
模型配置与数据源读得出，已确认数据字典能按字段注释命中，数据源业务记忆的口径可读，已发布的战法能进入分析参考，
已确认的表业务描述按原状态读得到，其余几个配置文件可解析。任何一项不成立时退出码为 1。
"""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path

ODPS_ID = "src-old-odps"
PG_ID = "src-old-pg"
TACTIC_TITLE = "持续低价分析"
TACTIC_MARKER = "反证检查：规格差异和贸易条件可能解释价格变化。"
DESCRIPTION_MARKER = "旧版表描述：只统计已结关的报关单。"


def main(argv: list[str]) -> int:
    if len(argv) != 2:
        print(__doc__)
        return 64
    root = Path(argv[1])
    failed = 0

    def check(ok: bool, label: str, detail: str) -> None:
        nonlocal failed
        failed += not ok
        print(f"{'通过' if ok else '失败'}  {label}：{detail}")

    models = json.loads((root / "model_providers.json").read_text(encoding="utf-8"))
    roles = models.get("roles") or {}
    analysis = roles.get("analysis") or {}
    providers = analysis.get("providers") or []
    selected = [item for item in providers if item.get("id") == analysis.get("selected_id")]
    check(len(selected) == 1, "模型配置", f"角色 {','.join(sorted(roles))}；分析模型 {len(providers)} 个，已选用 {len(selected)} 个")

    connections = json.loads((root / "database_connections.json").read_text(encoding="utf-8")).get("connections") or []
    ids = {str(item.get("id")) for item in connections}
    check({ODPS_ID, PG_ID} <= ids, "数据源", f"{len(connections)} 个")

    from confirmed_dictionary_sources import available_snapshots, ensure_dictionary

    snapshots = {item["source_id"] for item in available_snapshots(root)}
    store, _ = ensure_dictionary(root, ODPS_ID)
    hit = store.fields(ODPS_ID, "KDECLX", q="申报单号", limit=5)
    check(ODPS_ID in snapshots and hit.get("total", 0) >= 1, "已确认数据字典",
          f"结构快照 {len(snapshots)} 份并对应到已保存的数据源；按注释查到 {hit.get('total', 0)} 个字段")

    from datasource_memory import DataSourceMemoryStore

    rules = DataSourceMemoryStore(lambda username: str(root)).list_rules("any-account", ODPS_ID, only_active=True)
    check(len(rules) >= 1, "数据源业务记忆", f"{len(rules)} 条可用口径，按数据源标识读取，与账户名无关")

    from tactics.store import build_tactics_context

    context = build_tactics_context(root / "tactics", TACTIC_TITLE)
    check(TACTIC_MARKER in context, "已发布的战法", f"进入分析参考的内容 {len(context)} 字")

    from table_descriptions import DescriptionStore

    descriptions = DescriptionStore(root / "table_descriptions")
    carried = descriptions.list_tables("KDECLX", limit=5)
    kept = [item for item in carried["items"]
            if item["name"] == "KDECLX" and item["status"] == "confirmed" and DESCRIPTION_MARKER in item["summary"]]
    check(len(kept) == 1, "表业务描述",
          f"共 {carried['total']} 条，已确认的那条按原状态读到；原件目录 {'在' if (root / 'table_descriptions' / 'sources').is_dir() else '不在'}")

    parsed = 0
    for name in ("knowledge_settings.json", "database_knowledge_base.json", "data_dictionary_knowledge_base.json",
                 "current_database_knowledge.json", "current_database_knowledge_sources.json"):
        if (root / name).is_file():
            json.loads((root / name).read_text(encoding="utf-8"))
            parsed += 1
    check(parsed == 5, "其余配置文件可解析", f"{parsed} 个")
    readable = os.access(root / "business_knowledge", os.R_OK | os.X_OK) if (root / "business_knowledge").is_dir() else True
    check(readable, "业务知识库目录可读", "当前进程可以进入并读取" if readable else "当前进程读不了")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
