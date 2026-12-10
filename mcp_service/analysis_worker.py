"""单次分析的子进程入口：运行应用的 ``bot_stream``，把输出以事件行写到标准输出。

由 ``run_manager`` 启动。stdout 只承载 JSON 事件行；应用自身的打印全部转入
stderr（保存为 worker.log）。数据源与模型配置由本进程直接从数据目录读取，
密钥不经过参数传递。收到终止信号时按应用自己的方式把任务账本标记为已取消。
"""
from __future__ import annotations

import json
import os
import signal
import sys
import time
import traceback
from pathlib import Path
from typing import Any


class Cancelled(Exception):
    """收到终止信号。"""


_EVENT_STREAM = sys.stdout


def _emit(payload: dict[str, Any]) -> None:
    _EVENT_STREAM.write(json.dumps({"ts": time.time(), **payload}, ensure_ascii=False) + "\n")
    _EVENT_STREAM.flush()


def _cancel_runtime(runtime_ref: dict[str, Any], reason: str) -> None:
    """Same bookkeeping the application does when an analysis stream ends early."""
    runtime = runtime_ref.get("runtime")
    if runtime is not None and not runtime_ref.get("finished"):
        try:
            runtime.cancel(reason)
        except Exception:  # noqa: BLE001 - 取消记账失败不应掩盖原始结果
            pass


def _select_sources(backend: Any, owner: str, source_ids: list[str] | None) -> list[dict[str, Any]]:
    saved = backend._load_user_config(owner, "database_connections.json", {"connections": []})
    connections = [dict(item) for item in saved.get("connections", []) if isinstance(item, dict)]
    if source_ids is None:
        return connections
    wanted = set(source_ids)
    selected = [item for item in connections if str(item.get("id") or "") in wanted]
    missing = wanted - {str(item.get("id") or "") for item in selected}
    if missing:
        raise ValueError(f"数据源不存在：{', '.join(sorted(missing))}")
    return selected


def run(spec: dict[str, Any]) -> int:
    app_dir = os.path.abspath(str(spec["app_dir"]))
    os.chdir(app_dir)
    if app_dir not in sys.path:
        sys.path.insert(0, app_dir)

    def on_signal(_signum: int, _frame: Any) -> None:
        raise Cancelled()

    signal.signal(signal.SIGTERM, on_signal)
    signal.signal(signal.SIGINT, on_signal)

    runtime_ref: dict[str, Any] = {}
    try:
        import backend

        from mcp_service.agent_bridge import resolve_analysis_provider

        owner = str(spec["owner"])
        session_id = str(spec["session_id"])
        messages = [
            {"role": str(item.get("role")), "content": str(item.get("content") or "")}
            for item in spec.get("history") or []
        ]
        messages.append({"role": "user", "content": str(spec["question"])})
        sources = _select_sources(backend, owner, spec.get("data_source_ids"))
        provider = resolve_analysis_provider(backend, owner)
        _emit({
            "type": "start", "session_id": session_id,
            "sources": [str(item.get("label") or item.get("id") or "") for item in sources],
            "model": str((provider or {}).get("model") or ""),
        })
        for delta in backend.bot_stream(
            messages=messages,
            workspace=[],
            session_id=session_id,
            username=owner,
            strategy=str(spec["strategy"]),
            temperature=None,
            analysis_mode="full_agent",
            report_types=list(spec["report_types"]),
            model_provider=provider,
            analysis_language=str(spec["language"]),
            selected_database_sources=sources,
            source_selection_explicit=True,
            knowledge_username=owner,
            task_plan=None,
            task_runtime_ref=runtime_ref,
        ):
            if delta:
                _emit({"type": "delta", "text": delta})
    except Cancelled:
        _cancel_runtime(runtime_ref, "用户已停止本次分析")
        _emit({"type": "cancelled"})
        return 2
    except Exception as error:
        _cancel_runtime(runtime_ref, "分析异常中断，未验收任务保留供恢复")
        _emit({"type": "error", "message": str(error)[:1000] or error.__class__.__name__,
               "detail": traceback.format_exc()[-4000:]})
        return 1
    _cancel_runtime(runtime_ref, "分析连接已结束，未验收任务保留供恢复")
    _emit({"type": "done"})
    return 0


def main(argv: list[str] | None = None) -> int:
    spec_path = (argv if argv is not None else sys.argv[1:])[0]
    spec = json.loads(Path(spec_path).read_text(encoding="utf-8"))
    sys.stdout = sys.stderr
    try:
        code = run(spec)
    except Exception:
        print(traceback.format_exc(), file=sys.stderr)
        _emit({"type": "error", "message": "分析进程启动失败，请查看 worker.log。"})
        code = 1
    # 后端可能留有非守护线程；结果已经发出，直接退出，不让进程滞留。
    _EVENT_STREAM.flush()
    os._exit(code)


if __name__ == "__main__":
    main()
