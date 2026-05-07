"""
Analytics service layer for DeepAnalyze API Server.
Implements dataset registration, quality checks, and multi-depth analysis jobs.
"""

import os
import math
import time
from typing import Any, Dict, List, Optional, Tuple

import numpy as np
import pandas as pd

from models import AnalyticsDatasetRegisterRequest, AnalyticsJobRunRequest
from storage import storage

SUPPORTED_FORMATS = {"csv", "excel", "json", "parquet"}


def _to_native(value: Any) -> Any:
    """Convert numpy/pandas values into JSON-safe native values."""
    if isinstance(value, (np.floating, np.float32, np.float64)):
        if math.isnan(float(value)) or math.isinf(float(value)):
            return None
        return float(value)
    if isinstance(value, (np.integer, np.int32, np.int64)):
        return int(value)
    if isinstance(value, (np.bool_,)):
        return bool(value)
    if pd.isna(value):
        return None
    return value


def _normalize_record(record: Dict[str, Any]) -> Dict[str, Any]:
    return {k: _to_native(v) for k, v in record.items()}


def infer_dataset_format(path: str, explicit_format: Optional[str]) -> str:
    if explicit_format:
        fmt = explicit_format.lower()
        if fmt not in SUPPORTED_FORMATS:
            raise ValueError(f"Unsupported dataset format: {explicit_format}")
        return fmt

    ext = os.path.splitext(path)[1].lower()
    mapping = {
        ".csv": "csv",
        ".xlsx": "excel",
        ".xls": "excel",
        ".json": "json",
        ".parquet": "parquet",
    }
    fmt = mapping.get(ext)
    if not fmt:
        raise ValueError("Cannot infer file format. Please provide format explicitly.")
    return fmt


def load_dataframe(path: str, dataset_format: str) -> pd.DataFrame:
    if dataset_format == "csv":
        return pd.read_csv(path)
    if dataset_format == "excel":
        return pd.read_excel(path)
    if dataset_format == "json":
        return pd.read_json(path)
    if dataset_format == "parquet":
        return pd.read_parquet(path)
    raise ValueError(f"Unsupported dataset format: {dataset_format}")


def _resolve_dataset_source(req: AnalyticsDatasetRegisterRequest) -> Tuple[str, Optional[str]]:
    if req.source_type == "uploaded_file":
        if not req.file_id:
            raise ValueError("file_id is required when source_type=uploaded_file")
        file_obj = storage.get_file(req.file_id)
        if not file_obj:
            raise ValueError(f"Uploaded file not found: {req.file_id}")
        source_path = storage.files[req.file_id].get("filepath")
        if not source_path or not os.path.exists(source_path):
            raise ValueError(f"Uploaded file content not found: {req.file_id}")
        return source_path, req.file_id

    if req.source_type == "local_path":
        if not req.path:
            raise ValueError("path is required when source_type=local_path")
        source_path = os.path.abspath(req.path)
        if not os.path.exists(source_path):
            raise ValueError(f"Local path does not exist: {req.path}")
        return source_path, None

    raise ValueError(f"Unsupported source_type: {req.source_type}")


def _dataset_overview(df: pd.DataFrame) -> Dict[str, Any]:
    row_count = int(df.shape[0])
    column_count = int(df.shape[1])
    numeric_cols = df.select_dtypes(include=[np.number]).columns.tolist()
    category_cols = [c for c in df.columns if c not in numeric_cols]

    return {
        "row_count": row_count,
        "column_count": column_count,
        "columns": [str(c) for c in df.columns.tolist()],
        "numeric_columns": [str(c) for c in numeric_cols],
        "category_columns": [str(c) for c in category_cols],
    }


def quality_checks(df: pd.DataFrame) -> Dict[str, Any]:
    row_count = max(int(df.shape[0]), 1)
    col_count = max(int(df.shape[1]), 1)
    total_cells = row_count * col_count

    missing_cells = int(df.isna().sum().sum())
    completeness = float(max(0.0, 1.0 - (missing_cells / total_cells)))

    duplicate_rows = int(df.duplicated().sum())
    duplicate_ratio = float(duplicate_rows / row_count)

    missing_by_col = (
        df.isna()
        .mean()
        .sort_values(ascending=False)
        .head(20)
        .to_dict()
    )
    missing_by_col = {str(k): round(float(v), 6) for k, v in missing_by_col.items()}

    bad_column_names = [
        str(c) for c in df.columns
        if str(c).strip() == "" or str(c).lower().startswith("unnamed")
    ]

    status = "pass"
    if completeness < 0.9 or duplicate_ratio > 0.2:
        status = "warn"
    if completeness < 0.75:
        status = "fail"

    return {
        "status": status,
        "completeness": round(completeness, 6),
        "duplicate_ratio": round(duplicate_ratio, 6),
        "missing_by_column_top20": missing_by_col,
        "bad_column_names": bad_column_names,
    }


def _numeric_summary(df: pd.DataFrame) -> Dict[str, Any]:
    numeric_df = df.select_dtypes(include=[np.number])
    if numeric_df.empty:
        return {"available": False, "message": "No numeric columns"}

    summary = numeric_df.describe(percentiles=[0.25, 0.5, 0.75]).transpose()
    summary = summary.reset_index().rename(columns={"index": "column"})
    rows = summary.to_dict(orient="records")
    return {
        "available": True,
        "rows": [_normalize_record(r) for r in rows],
    }


def _category_summary(df: pd.DataFrame, top_n: int) -> Dict[str, Any]:
    categorical_cols = [
        c for c in df.columns
        if not pd.api.types.is_numeric_dtype(df[c])
    ]
    if not categorical_cols:
        return {"available": False, "message": "No categorical columns"}

    result: Dict[str, Any] = {}
    for col in categorical_cols[:20]:
        value_counts = df[col].astype("string").fillna("<NA>").value_counts().head(top_n)
        result[str(col)] = [
            {"value": str(idx), "count": int(cnt)} for idx, cnt in value_counts.items()
        ]

    return {"available": True, "top_values": result}


def _correlation_pairs(df: pd.DataFrame) -> Dict[str, Any]:
    numeric_df = df.select_dtypes(include=[np.number])
    if numeric_df.shape[1] < 2:
        return {"available": False, "message": "Need at least two numeric columns"}

    corr = numeric_df.corr(numeric_only=True)
    pairs: List[Dict[str, Any]] = []
    cols = list(corr.columns)
    for i in range(len(cols)):
        for j in range(i + 1, len(cols)):
            val = corr.iloc[i, j]
            if pd.isna(val):
                continue
            pairs.append(
                {
                    "left": str(cols[i]),
                    "right": str(cols[j]),
                    "correlation": float(val),
                    "abs_correlation": abs(float(val)),
                }
            )

    pairs.sort(key=lambda x: x["abs_correlation"], reverse=True)
    for pair in pairs:
        pair.pop("abs_correlation", None)

    return {"available": True, "top_pairs": pairs[:20]}


def _group_by_metrics(df: pd.DataFrame, group_by: List[str]) -> Dict[str, Any]:
    if not group_by:
        return {"available": False, "message": "No group_by columns provided"}

    valid_group = [g for g in group_by if g in df.columns]
    if not valid_group:
        return {"available": False, "message": "None of group_by columns exist in dataset"}

    numeric_cols = df.select_dtypes(include=[np.number]).columns.tolist()
    if not numeric_cols:
        return {"available": False, "message": "No numeric columns for aggregation"}

    agg = df.groupby(valid_group)[numeric_cols].agg(["count", "mean", "sum"]).reset_index()
    agg.columns = [
        "_".join([str(x) for x in col if str(x) != ""]).strip("_")
        for col in agg.columns.to_flat_index()
    ]
    rows = agg.head(200).to_dict(orient="records")
    return {
        "available": True,
        "group_columns": valid_group,
        "rows": [_normalize_record(r) for r in rows],
    }


def _time_trend(df: pd.DataFrame, time_column: Optional[str], target_column: Optional[str]) -> Dict[str, Any]:
    if not time_column or time_column not in df.columns:
        return {"available": False, "message": "time_column is missing or invalid"}

    local_df = df.copy()
    local_df[time_column] = pd.to_datetime(local_df[time_column], errors="coerce")
    local_df = local_df.dropna(subset=[time_column])
    if local_df.empty:
        return {"available": False, "message": "No valid datetime rows"}

    metric = target_column
    if not metric or metric not in local_df.columns or not pd.api.types.is_numeric_dtype(local_df[metric]):
        numeric_cols = local_df.select_dtypes(include=[np.number]).columns.tolist()
        if not numeric_cols:
            return {"available": False, "message": "No numeric target for trend"}
        metric = numeric_cols[0]

    trend = (
        local_df
        .set_index(time_column)[metric]
        .resample("D")
        .mean()
        .dropna()
        .reset_index()
    )
    if trend.empty:
        return {"available": False, "message": "Trend result is empty"}

    rows = trend.tail(200).to_dict(orient="records")
    rows = [_normalize_record(r) for r in rows]
    return {
        "available": True,
        "time_column": time_column,
        "metric": metric,
        "points": rows,
    }


def _anomaly_scan(df: pd.DataFrame) -> Dict[str, Any]:
    numeric_df = df.select_dtypes(include=[np.number])
    if numeric_df.empty:
        return {"available": False, "message": "No numeric columns"}

    findings: List[Dict[str, Any]] = []
    for col in numeric_df.columns[:30]:
        series = numeric_df[col].dropna()
        if series.shape[0] < 5:
            continue
        std = float(series.std())
        if std == 0:
            continue
        zscore = ((series - float(series.mean())) / std).abs()
        count = int((zscore > 3).sum())
        ratio = count / max(int(series.shape[0]), 1)
        if count > 0:
            findings.append(
                {
                    "column": str(col),
                    "anomaly_count": count,
                    "anomaly_ratio": round(float(ratio), 6),
                }
            )

    findings.sort(key=lambda x: x["anomaly_ratio"], reverse=True)
    return {
        "available": True,
        "findings": findings[:20],
    }


def _format_ratio(value: Any) -> str:
    try:
        return f"{float(value) * 100:.1f}%"
    except (TypeError, ValueError):
        return "N/A"


def _append_bullet_section(lines: List[str], heading: str, items: List[str]) -> None:
    filtered = [item for item in items if item]
    if not filtered:
        return
    lines.extend([heading, ""])
    for item in filtered:
        lines.append(f"- {item}")
    lines.append("")


def _render_report(job_result: Dict[str, Any]) -> str:
    overview = job_result.get("overview", {})
    quality = job_result.get("quality", {})
    depth = job_result.get("depth")
    numeric_summary = job_result.get("numeric_summary", {})
    category_summary = job_result.get("category_summary", {})
    correlation = job_result.get("correlation", {})
    group_by = job_result.get("group_by", {})
    trend = job_result.get("time_trend", {})
    anomaly = job_result.get("anomaly_scan", {})

    row_count = overview.get("row_count", "N/A")
    column_count = overview.get("column_count", "N/A")
    numeric_count = len(overview.get("numeric_columns", []))
    category_count = len(overview.get("category_columns", []))
    completeness = quality.get("completeness")
    duplicate_ratio = quality.get("duplicate_ratio")

    lines = ["# DeepAnalyze Analytics Report", ""]

    summary_points = [
        f"本次 {depth or 'standard'} 深度分析覆盖 {row_count} 行、{column_count} 列数据，其中包含 {numeric_count} 个数值字段与 {category_count} 个分类型字段。",
        f"当前数据质量状态为 {quality.get('status', 'N/A')}，完整度 {_format_ratio(completeness)}，重复率 {_format_ratio(duplicate_ratio)}。",
    ]
    top_pairs = correlation.get("top_pairs", []) if correlation.get("available") else []
    if top_pairs:
        lead_pair = top_pairs[0]
        summary_points.append(
            f"相关性最显著的字段组合为 {lead_pair.get('left')} 与 {lead_pair.get('right')}，相关系数约为 {lead_pair.get('correlation', 'N/A'):.3f}。"
        )
    findings = anomaly.get("findings", []) if anomaly.get("available") else []
    if findings:
        lead_finding = findings[0]
        summary_points.append(
            f"异常扫描显示 {lead_finding.get('column')} 的异常占比最高，约为 {_format_ratio(lead_finding.get('anomaly_ratio'))}。"
        )
    _append_bullet_section(lines, "## 执行摘要", summary_points[:4])

    _append_bullet_section(lines, "## 数据概览与分析口径", [
        f"数据集共识别 {column_count} 个字段：数值字段 {numeric_count} 个，非数值字段 {category_count} 个。",
        f"本次分析深度为 {depth or 'standard'}，已根据可用数据自动启用数值统计、类别分布、相关性、分组聚合、时间趋势和异常扫描等模块。",
        "工作流报告采用增强版结构输出：先给执行摘要，再给正式分析正文、证据链和下一步建议，便于 API 主链与交付导出保持一致。",
    ])

    key_findings = [
        f"数据质量检查结果为 {quality.get('status', 'N/A')}，完整度 {_format_ratio(completeness)}，重复率 {_format_ratio(duplicate_ratio)}。",
    ]
    if numeric_summary.get("available"):
        key_findings.append(f"已生成 {len(numeric_summary.get('rows', []))} 个数值字段的统计摘要，可用于识别均值、波动区间和异常跨度。")
    if category_summary.get("available"):
        key_findings.append(f"已生成 {len(category_summary.get('top_values', {}))} 个分类型字段的 Top 值分布，可用于定位主要类别和结构性集中现象。")
    if group_by.get("available"):
        key_findings.append(f"已按 {', '.join(group_by.get('group_columns', []))} 执行分组聚合，输出 {len(group_by.get('rows', []))} 条聚合结果。")
    _append_bullet_section(lines, "## 关键指标与总体发现", key_findings)

    evidence_lines: List[str] = []
    if top_pairs:
        for pair in top_pairs[:3]:
            evidence_lines.append(
                f"相关性证据：{pair.get('left')} 与 {pair.get('right')} 的相关系数为 {pair.get('correlation', 0.0):.3f}。"
            )
    elif correlation.get("message"):
        evidence_lines.append(f"相关性分析未展开：{correlation.get('message')}")

    if trend.get("available"):
        evidence_lines.append(
            f"趋势证据：基于时间字段 {trend.get('time_column')} 对指标 {trend.get('metric')} 生成了 {len(trend.get('points', []))} 个时间点。"
        )
    elif trend.get("message"):
        evidence_lines.append(f"趋势分析未展开：{trend.get('message')}")

    if findings:
        for finding in findings[:3]:
            evidence_lines.append(
                f"异常证据：{finding.get('column')} 检测到 {finding.get('anomaly_count')} 条异常记录，异常占比 {_format_ratio(finding.get('anomaly_ratio'))}。"
            )
    elif anomaly.get("message"):
        evidence_lines.append(f"异常扫描未展开：{anomaly.get('message')}")

    if group_by.get("available") and group_by.get("rows"):
        sample_row = group_by.get("rows", [])[0]
        evidence_lines.append(f"分组证据：首条聚合结果样本为 {sample_row}。")
    _append_bullet_section(lines, "## 专题分析与证据链", evidence_lines)

    recommendations: List[str] = []
    try:
        if completeness is not None and float(completeness) < 0.95:
            recommendations.append("优先处理缺失率较高的字段，再进入更细粒度的业务结论解释，避免样本缺口放大偏差。")
    except (TypeError, ValueError):
        pass
    try:
        if duplicate_ratio is not None and float(duplicate_ratio) > 0.05:
            recommendations.append("对重复记录进行去重或来源核验，避免总体规模、均值和聚类判断受到重复样本干扰。")
    except (TypeError, ValueError):
        pass
    if not trend.get("available"):
        recommendations.append("如果需要时间序列洞察，建议补充可解析的时间字段和目标指标，以启用趋势段落与波动解释。")
    if not top_pairs:
        recommendations.append("如果需要建立变量之间的联动解释，建议补充更多数值字段或确认字段类型，以提升相关性分析有效性。")
    if not recommendations:
        recommendations.append("当前自动分析链路已形成可交付摘要，下一步可围绕高相关字段、异常字段和重点分组继续做业务解释与图表深化。")
    _append_bullet_section(lines, "## 建议与下一步", recommendations)

    delivered_items = [
        "已完成数据概览与质量扫描。",
        f"已输出 workflow 自动摘要 Markdown，可直接被 analysis workflow 和 export 主链复用。",
    ]
    if numeric_summary.get("available"):
        delivered_items.append("已完成数值统计摘要。")
    if category_summary.get("available"):
        delivered_items.append("已完成类别分布摘要。")
    if top_pairs:
        delivered_items.append("已完成相关性证据提取。")
    if trend.get("available"):
        delivered_items.append("已完成时间趋势聚合。")
    if findings:
        delivered_items.append("已完成异常扫描。")
    _append_bullet_section(lines, "## 完成的工作与交付清单", delivered_items)

    return "\n".join(lines).strip() + "\n"


def register_dataset(req: AnalyticsDatasetRegisterRequest) -> Dict[str, Any]:
    source_path, file_id = _resolve_dataset_source(req)
    dataset_format = infer_dataset_format(source_path, req.format)

    df = load_dataframe(source_path, dataset_format)
    overview = _dataset_overview(df)

    dataset = storage.create_dataset(
        {
            "name": req.name,
            "source_type": req.source_type,
            "path": source_path,
            "file_id": file_id,
            "format": dataset_format,
            "status": "ready",
            "row_count": overview["row_count"],
            "column_count": overview["column_count"],
            "description": req.description,
            "metadata": req.metadata,
        }
    )
    return dataset


def run_analysis_job(req: AnalyticsJobRunRequest) -> Dict[str, Any]:
    dataset = storage.get_dataset(req.dataset_id)
    if not dataset:
        raise ValueError(f"Dataset not found: {req.dataset_id}")

    source_path = dataset.get("path")
    if not source_path or not os.path.exists(source_path):
        raise ValueError(f"Dataset file is unavailable: {req.dataset_id}")

    job = storage.create_analytics_job(
        {
            "dataset_id": req.dataset_id,
            "depth": req.depth,
            "status": "running",
        }
    )
    job_id = job["id"]

    started_at = int(time.time())
    try:
        df = load_dataframe(source_path, dataset["format"])
        result: Dict[str, Any] = {
            "depth": req.depth,
            "overview": _dataset_overview(df),
            "quality": quality_checks(df),
        }

        if req.depth in {"standard", "deep"}:
            result["numeric_summary"] = _numeric_summary(df)
            result["category_summary"] = _category_summary(df, req.top_n_categories)
            result["correlation"] = _correlation_pairs(df)
            result["group_by"] = _group_by_metrics(df, req.group_by)

        if req.depth == "deep":
            result["time_trend"] = _time_trend(df, req.time_column, req.target_column)
            result["anomaly_scan"] = _anomaly_scan(df)

        result["report_markdown"] = _render_report(result)

        storage.update_analytics_job(
            job_id,
            {
                "status": "completed",
                "finished_at": int(time.time()),
                "duration_seconds": int(time.time()) - started_at,
                "result": result,
            },
        )
    except Exception as exc:
        storage.update_analytics_job(
            job_id,
            {
                "status": "failed",
                "finished_at": int(time.time()),
                "duration_seconds": int(time.time()) - started_at,
                "error": str(exc),
                "result": {},
            },
        )

    updated = storage.get_analytics_job(job_id)
    if not updated:
        raise ValueError("Job state lost")
    return updated
