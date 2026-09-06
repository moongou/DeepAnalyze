"""Trusted boundary between existing SQL execution and the evidence ledger."""
import csv
import hashlib
import itertools
import re
from pathlib import Path

MAX_ARTIFACT_BYTES = 128 * 1024 * 1024
MAX_MATERIALIZED_ROWS = 50_000
MAX_CONTEXT_ROWS = 8


def run_workspace(root: Path, owner: str, run_id: str) -> Path:
    if not re.fullmatch(r"[A-Za-z0-9_-]{1,100}", run_id):
        raise ValueError("任务标识无效")
    owner_key = hashlib.sha256(owner.encode()).hexdigest()
    path = Path(root).resolve() / owner_key / run_id
    path.mkdir(parents=True, exist_ok=True)
    return path


def checked_artifact(workspace: Path, relative: str) -> Path:
    root = workspace.resolve()
    path = (root / relative).resolve()
    if not path.is_relative_to(root) or path == root or not path.is_file():
        raise ValueError("证据文件不在本任务目录内")
    if path.stat().st_size > MAX_ARTIFACT_BYTES:
        raise ValueError("证据文件超过处理上限")
    return path


def materialize_sql_result(output: str, workspace: Path, step_id: str, source_id: str) -> dict:
    if not output.startswith("[SQL OK]") or "[SQL Error]" in output:
        raise ValueError("查询未成功，不能登记为证据；请检查数据源或SQL。")
    names = re.findall(r"^\[SQL Output\]\s*(.+)$", output, re.M)
    if len(names) != 1:
        raise ValueError("每个分析步骤必须只执行一条查询")
    path = checked_artifact(workspace, names[0].strip())
    with path.open(encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle)
        if not reader.fieldnames or len(reader.fieldnames) != len(set(reader.fieldnames)):
            raise ValueError("查询结果必须有不重复的字段名")
        rows = list(itertools.islice(reader, MAX_MATERIALIZED_ROWS + 1))
        columns = list(reader.fieldnames)
    if len(rows) > MAX_MATERIALIZED_ROWS:
        raise ValueError("查询物化行数超限，请先聚合或缩小范围")
    truncated = "truncated=true" in output
    return {
        "id": f"ev_{step_id}", "step_id": step_id, "source_id": source_id,
        "artifact": path.relative_to(workspace.resolve()).as_posix(),
        "sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
        "row_count": len(rows), "truncated": truncated, "columns": columns,
        "rows": rows, "preview": rows[:MAX_CONTEXT_ROWS],
        "summary": f"已实际执行只读查询，返回 {len(rows)} 行、{len(columns)} 个字段。",
        "limitations": ["结果达到物化上限，不能代表全部数据。"] if truncated else [],
        "metrics": {"row_count": len(rows), "column_count": len(columns)},
    }
