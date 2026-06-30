from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path
from typing import Any

import requests


STRATEGY_ALIASES = {
    "default": "聚焦诉求",
}

ANALYSIS_MODE_ALIASES = {
    "deep": "full_agent",
    "full": "full_agent",
}


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Run one analysis round against the demo chat backend.")
    parser.add_argument("--backend-url", default="http://127.0.0.1:8200")
    parser.add_argument("--username", default="rfg")
    parser.add_argument("--db-source-id", default="db_postgresql_localhost_5432_postgres_cus")
    parser.add_argument("--suffix", default="analysis")
    parser.add_argument("--strategy", default="default")
    parser.add_argument("--analysis-mode", default="deep")
    parser.add_argument("--temperature", type=float, default=0.0)
    parser.add_argument("--analysis-language", default="zh-CN")
    parser.add_argument("--report-types", default="md,pdf,docx,pptx")
    parser.add_argument("--prompt", required=True)
    return parser.parse_args()


def normalize_strategy(value: str) -> str:
    normalized = str(value or "").strip()
    return STRATEGY_ALIASES.get(normalized, normalized or "聚焦诉求")


def normalize_analysis_mode(value: str) -> str:
    normalized = str(value or "").strip().lower()
    return ANALYSIS_MODE_ALIASES.get(normalized, normalized or "full_agent")


def fetch_json(url: str, **kwargs: Any) -> dict[str, Any]:
    response = requests.get(url, timeout=30, **kwargs)
    response.raise_for_status()
    payload = response.json()
    if not isinstance(payload, dict):
        raise RuntimeError(f"Unexpected JSON payload from {url}: {type(payload).__name__}")
    return payload


def resolve_analysis_provider(base_url: str, username: str) -> dict[str, Any]:
    payload = fetch_json(f"{base_url}/v1/config/models", params={"username": username})
    analysis_role = ((payload.get("roles") or {}).get("analysis") or {}) if isinstance(payload.get("roles"), dict) else {}
    selected_id = str(analysis_role.get("selected_id") or "").strip()
    providers = analysis_role.get("providers") if isinstance(analysis_role.get("providers"), list) else []
    provider = next((item for item in providers if isinstance(item, dict) and item.get("id") == selected_id), None)
    if provider is None:
        raise RuntimeError(f"No selected analysis model provider found for user '{username}'")
    return provider


def resolve_db_source(base_url: str, username: str, source_id: str) -> dict[str, Any]:
    payload = fetch_json(f"{base_url}/v1/config/databases", params={"username": username})
    connections = payload.get("connections") if isinstance(payload.get("connections"), list) else []
    source = next((item for item in connections if isinstance(item, dict) and item.get("id") == source_id), None)
    if source is None:
        raise RuntimeError(f"Database source '{source_id}' not found for user '{username}'")
    return source


def stream_analysis(base_url: str, payload: dict[str, Any]) -> str:
    response = requests.post(
        f"{base_url}/v1/chat/completions",
        json=payload,
        stream=True,
        timeout=(30, 1800),
    )
    response.raise_for_status()

    chunks: list[str] = []
    for raw_line in response.iter_lines(decode_unicode=True):
        if not raw_line:
            continue
        payload_line = json.loads(raw_line)
        choice = (payload_line.get("choices") or [{}])[0]
        delta = (choice.get("delta") or {}).get("content")
        if delta:
            chunks.append(delta)
            print(delta, end="", flush=True)
    print()
    return "".join(chunks)


def build_failure_reason(text: str) -> str | None:
    lowered = text.lower()
    if "filenotfounderror" in lowered or "no such file or directory" in lowered:
        return "analysis contained FileNotFoundError"
    if "模型服务调用失败" in text:
        return "model provider failed during analysis"
    if "repository not found" in lowered:
        return "model provider resolved to missing repository"
    if "traceback (most recent call last)" in lowered:
        return "analysis returned a traceback"
    return None


def main() -> int:
    args = parse_args()
    base_url = str(args.backend_url).rstrip("/")
    username = str(args.username).strip() or "rfg"
    suffix = str(args.suffix).strip() or "analysis"
    report_types = [item.strip() for item in str(args.report_types or "").split(",") if item.strip()]
    if not report_types:
        report_types = ["md", "pdf", "docx", "pptx"]

    session_id = f"session_{suffix}_{int(time.time())}"
    repo_root = Path(__file__).resolve().parents[2]
    session_workspace = repo_root / "demo" / "chat" / "workspace" / username / session_id

    health = requests.get(f"{base_url}/health", timeout=15)
    health.raise_for_status()

    model_provider = resolve_analysis_provider(base_url, username)
    db_source = resolve_db_source(base_url, username, str(args.db_source_id))

    request_payload = {
        "messages": [{"role": "user", "content": args.prompt}],
        "workspace": [],
        "session_id": session_id,
        "username": username,
        "strategy": normalize_strategy(args.strategy),
        "analysis_mode": normalize_analysis_mode(args.analysis_mode),
        "temperature": args.temperature,
        "analysis_language": args.analysis_language,
        "report_types": report_types,
        "model_provider": model_provider,
        "selected_database_sources": [db_source],
        "source_selection_explicit": True,
    }

    print(f"[runner] session_id={session_id}")
    print(f"[runner] model_provider={model_provider.get('id')} db_source={db_source.get('id')}")

    text = stream_analysis(base_url, request_payload)
    session_workspace.mkdir(parents=True, exist_ok=True)
    response_path = session_workspace / "analysis_response.txt"
    response_path.write_text(text, encoding="utf-8")

    generated_dir = session_workspace / "generated"
    generated_files = sorted(path.name for path in generated_dir.glob("*") if path.is_file()) if generated_dir.exists() else []
    summary = {
        "session_id": session_id,
        "chars": len(text),
        "generated_exists": generated_dir.exists(),
        "generated_files": generated_files[:20],
        "response_file": str(response_path),
    }
    print("[runner] summary=" + json.dumps(summary, ensure_ascii=False))

    failure_reason = build_failure_reason(text)
    if failure_reason:
        print(f"[runner] failure={failure_reason}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())