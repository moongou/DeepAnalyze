"""Publish bounded Hub SQL results through the existing artifact pipeline."""
from __future__ import annotations

import csv
import json
import re
from datetime import datetime
from pathlib import Path
from uuid import uuid4

from sql_dataset_artifacts import materialize_sql_dataset, sql_artifact_notes


def _query(db_type, config, sql, max_rows):
    from hub_database import query
    result = query(db_type, config, sql, max_rows=max_rows)
    if not result.get("columns") or result.get("columns_complete") is False:
        raise ValueError("Hub 未返回可确认的结果字段；请使用显式字段查询，不能生成无字段数据集。")
    return result


def execute_analysis(sql, workspace_dir, source, validate_statements, max_rows=50000):
    statements = validate_statements(sql)
    outputs = []
    for statement in statements:
        result = _query(source.get("db_type") or source.get("dbType"), source["config"], statement, max_rows)
        columns = result["columns"]
        rows = tuple(tuple(row.get(name) for name in columns) for row in result["rows"])
        label = str(source.get("label") or source.get("id") or "Hub")
        segment = re.sub(r"[^A-Za-z0-9_-]", "_", label)[:48] or "hub"
        filename = f"sql_result_{segment}_{datetime.now():%Y%m%d_%H%M%S}_{uuid4().hex[:8]}.parquet"
        target = Path(workspace_dir) / "generated" / filename
        artifact = materialize_sql_dataset(rows, columns, target,
            source_id=source.get("id", ""), dialect=source.get("db_type") or source.get("dbType"),
            sql=statement, truncated=result["truncated"])
        preview = "\n".join(" | ".join(str(value)[:80] for value in row[:12]) for row in rows[:8])
        outputs = [*outputs, (
            f"[SQL OK] source={label}, route=Hub, rows={len(rows)}, columns={len(columns)}, "
            f"truncated={str(result['truncated']).lower()}\n"
            f"[SQL Output] generated/{Path(artifact['output_path']).name}\n"
            f"{sql_artifact_notes(artifact)}"
            f"[SQL Columns] {', '.join(columns)}\n"
            f"[SQL Preview Note] Hub 单次最多返回 {result['max_rows']} 行；truncated=true 时仅为部分结果，不能称完整明细。\n"
            f"[Dataset Transport] {result.get('type_warning', 'Hub JSON 传输；精确金额或长代码请在 SQL 中显式转为文本。')}\n"
            f"[SQL Preview]\n{' | '.join(columns[:12])}\n{preview or '(query returned no rows)'}"
        )]
    return "\n\n".join(outputs)


def _export_parameters(body):
    format = body.get("format", "csv")
    mode = body.get("mode", "overwrite")
    name = str(body.get("dataset_name", "query_result"))
    if format not in {"csv", "json", "parquet"} or mode not in {"overwrite", "append"}:
        raise ValueError("不支持的数据格式或保存模式。")
    if format == "parquet" and mode == "append":
        raise ValueError("Parquet 暂不支持追加保存。")
    if not name or Path(name).name != name or name in {".", ".."}:
        raise ValueError("数据集名称必须为文件名。")
    return format, mode, name


def _save(result, target, format, mode):
    columns, rows = result["columns"], result["rows"]
    if format == "parquet":
        from dataset_artifacts import write_dataset
        write_dataset(tuple(tuple(row.get(name) for name in columns) for row in rows), columns,
                      target, {"route": "hub", "truncated": result["truncated"]}, csv_compat=False)
        return
    if format == "json":
        previous = json.loads(target.read_text(encoding="utf-8")) if mode == "append" and target.exists() else []
        target.write_text(json.dumps([*previous, *rows], ensure_ascii=False, default=str, indent=2), encoding="utf-8")
        return
    append = mode == "append" and target.exists()
    if append:
        with target.open(encoding="utf-8-sig", newline="") as stream:
            if next(csv.reader(stream), []) != columns:
                raise ValueError("追加数据的字段与已有 CSV 不一致。")
    with target.open("a" if append else "w", encoding="utf-8-sig", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=columns)
        if not append:
            writer.writeheader()
        writer.writerows(rows)


def execute_manual(body, validate_sql, workspace_for):
    format, mode, name = _export_parameters(body)
    sql = validate_sql(body.get("sql") or "")
    result = _query(body.get("db_type"), body.get("config", {}), sql, body.get("max_rows", 20))
    response = {"success": True, "columns": result["columns"], "rows": result["rows"],
                "row_count": result["row_count"], "truncated": result["truncated"],
                "max_rows": result["max_rows"], "connection_mode": "hub",
                "native_types_preserved": False,
                "type_warning": result.get("type_warning", "Hub JSON 传输；精确金额或长代码请在 SQL 中显式转为文本。"),
                "message": "Hub 查询成功；达到单次上限时请缩小条件或使用聚合查询。"}
    if body.get("preview"):
        return {**response, "preview": True}
    target = Path(workspace_for(body.get("session_id", "default"), body.get("username", "default"))) / f"{name}.{format}"
    target.parent.mkdir(parents=True, exist_ok=True)
    _save(result, target, format, mode)
    return {**response, "filename": target.name}
