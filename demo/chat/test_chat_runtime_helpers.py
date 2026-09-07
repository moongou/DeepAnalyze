import ast
import queue
import threading
import time
from pathlib import Path
from types import SimpleNamespace
from typing import Any, Dict, List, Optional, Tuple


def _load_backend_symbols(*names):
    source = ast.parse(Path(__file__).with_name("backend.py").read_text(encoding="utf-8"))
    requested = set(names)
    if "_effective_user_query_for_context" in requested:
        requested.update({"_runtime_user_message_fragment", "_is_interactive_task_selection_message", "_is_analysis_resume_instruction"})
    if "_build_task_execution_protocol" in requested:
        requested.add("_has_user_task_selection")
    if "_create_llm_stream_with_progress_events" in requested:
        requested.update({"_close_llm_response"})
    if "_create_chat_completion_with_retry" in requested:
        requested.update({"_is_retryable_llm_exception", "_extract_llm_error_status", "_should_drop_llm_request_option"})
    selected = [
        node for node in source.body
        if (isinstance(node, ast.FunctionDef) and node.name in requested)
        or (isinstance(node, ast.ClassDef) and node.name in requested)
    ]
    namespace = {
        "List": List,
        "Dict": Dict,
        "Any": Any,
        "Optional": Optional,
        "datetime": __import__("datetime").datetime,
        "time_module": SimpleNamespace(time=lambda: 1000, monotonic=time.monotonic, sleep=lambda _: None),
        "secrets": SimpleNamespace(token_hex=lambda _: "abcd"),
        "Path": Path,
        "json": __import__("json"),
        "re": __import__("re"),
        "queue": queue,
        "threading": threading,
        "Tuple": Tuple,
        "LLM_STREAM_CONNECT_HEARTBEAT_MAX_SECONDS": 130,
        "LLM_RETRY_MAX_ATTEMPTS": 3,
        "LLM_RETRY_BACKOFF_SECONDS": [0, 0],
        "LLM_RETRYABLE_STATUS_CODES": {429, 500, 502, 503, 504},
        "openai": SimpleNamespace(
            OpenAI=object,
            APIConnectionError=RuntimeError,
            APITimeoutError=TimeoutError,
            RateLimitError=type("RateLimitError", (Exception,), {}),
            InternalServerError=type("InternalServerError", (Exception,), {}),
        ),
        "_sanitize_analysis_history_settings": lambda settings: settings,
        "_get_analysis_history_run_path": lambda username, run_id: str(Path("/tmp") / f"{run_id}.jsonl"),
        "_truncate_history_text": lambda text, max_chars=600: str(text or "")[:max_chars],
        "_upsert_analysis_history_summary": lambda username, summary, max_runs=120: namespace.setdefault("summaries", []).append(dict(summary)),
        "ANALYSIS_HISTORY_DEFAULT_SETTINGS": {"max_runs": 120},
        "INTERACTIVE_TASK_SELECTION_MARKERS": ("用户选择了以下分析任务", "the user selected the following analysis tasks"),
    }
    exec(compile(ast.Module(body=selected, type_ignores=[]), "backend-helper-test", "exec"), namespace)
    return namespace


def test_effective_user_query_keeps_original_goal_with_task_selection():
    namespace = _load_backend_symbols("_effective_user_query_for_context")
    messages = [
        {"role": "user", "content": "请分析山东企业进口特点，并生成 PDF 报告"},
        {"role": "assistant", "content": "<TaskTree>{\"tasks\":[{\"name\":\"总体\"}]}</TaskTree>"},
        {"role": "user", "content": "用户选择了以下分析任务：\n- [1] 总体进口概况\n- [2] 商品结构"},
    ]

    query = namespace["_effective_user_query_for_context"](messages)

    assert "请分析山东企业进口特点" in query
    assert "总体进口概况" in query
    assert query.index("请分析山东企业进口特点") < query.index("用户选择了以下分析任务")


def test_retry_control_message_does_not_replace_business_goal():
    namespace = _load_backend_symbols("_effective_user_query_for_context")
    messages = [
        {"role": "user", "content": "比较山东企业进口价格，排除退运，导出PDF"},
        {"role": "user", "content": "用户选择了以下分析任务：\n- 同类价格比较，按月份分析"},
        {"role": "user", "content": "（系统自动续传）上一次分析在模型生成过程中长时间无响应已中断，请从上一次中断的位置继续完成剩余分析，无需重复已经完成的工作。"},
    ]
    query = namespace["_effective_user_query_for_context"](messages)
    assert "排除退运" in query and "按月份分析" in query
    assert "系统自动续传" not in query


def test_confirmed_interactive_protocol_is_execution_only():
    namespace = _load_backend_symbols("_build_task_execution_protocol")
    prompt = namespace["_build_task_execution_protocol"]('interactive', [
        {'role': 'user', 'content': '用户选择了以下分析任务：价格分析'},
        {'role': 'user', 'content': '继续'},
    ])
    assert '已确认' in prompt
    assert '尚未选择' not in prompt
    assert '不要' in prompt and 'TaskTree' in prompt


def test_analysis_history_terminal_status_survives_post_processing_log(tmp_path):
    namespace = _load_backend_symbols("AnalysisHistoryRecorder")
    summaries = []
    namespace["_get_analysis_history_run_path"] = lambda username, run_id: str(tmp_path / f"{run_id}.jsonl")
    namespace["_upsert_analysis_history_summary"] = lambda username, summary, max_runs=120: summaries.append(dict(summary))

    recorder = namespace["AnalysisHistoryRecorder"](
        username="alice",
        session_id="session",
        settings={"enabled": True, "max_runs": 120},
        request_summary={},
    )
    recorder.finalize("completed", "done")
    recorder.log("session", "datasource_memory_deposited", status="running", message="harvested")

    assert summaries[-1]["status"] == "completed"
    assert summaries[-1]["last_event"] == "datasource_memory_deposited"


def test_llm_create_progress_has_deadline():
    namespace = _load_backend_symbols("_create_llm_stream_with_progress_events")
    namespace["time_module"] = SimpleNamespace(monotonic=iter([0, 2]).__next__)

    def never_returns(_cancel_event):
        time.sleep(0.05)

    events = namespace["_create_llm_stream_with_progress_events"](
        never_returns,
        interval=0.001,
        max_wait_seconds=1,
    )

    try:
        next(events)
    except TimeoutError as exc:
        assert "within 1 seconds" in str(exc)
    else:
        raise AssertionError("expected timeout")


def test_llm_create_late_result_is_closed_after_generator_cancel():
    namespace = _load_backend_symbols("_create_llm_stream_with_progress_events")
    started = threading.Event()
    release = threading.Event()
    closed = threading.Event()

    class Response:
        def close(self):
            closed.set()

    def delayed_response(_cancel_event):
        started.set()
        release.wait(timeout=2)
        return Response()

    events = namespace["_create_llm_stream_with_progress_events"](
        delayed_response,
        interval=0.001,
        max_wait_seconds=5,
    )

    first_event = next(events)
    assert first_event[0] == "progress"
    assert started.wait(timeout=1)
    events.close()
    release.set()
    assert closed.wait(timeout=1)


def test_llm_retry_does_not_drop_options_for_timeout():
    namespace = _load_backend_symbols("_create_chat_completion_with_retry")
    calls = []

    class Client:
        class Chat:
            class Completions:
                def create(self, **kwargs):
                    calls.append(dict(kwargs))
                    raise TimeoutError("request timeout")
            completions = Completions()
        chat = Chat()

    try:
        namespace["_create_chat_completion_with_retry"](
            Client(),
            {"model": "m", "messages": [], "stream_options": {"include_usage": True}},
        )
    except TimeoutError:
        pass
    else:
        raise AssertionError("expected timeout")

    assert len(calls) == 3
    assert all("stream_options" in call for call in calls)


def test_llm_retry_drops_options_only_for_unsupported_parameter_error():
    namespace = _load_backend_symbols("_create_chat_completion_with_retry")
    calls = []

    class BadRequest(Exception):
        status_code = 400

    class Client:
        class Chat:
            class Completions:
                def create(self, **kwargs):
                    calls.append(dict(kwargs))
                    if "stream_options" in kwargs:
                        raise BadRequest("unknown parameter: stream_options")
                    return "ok"
            completions = Completions()
        chat = Chat()

    result = namespace["_create_chat_completion_with_retry"](
        Client(),
        {"model": "m", "messages": [], "stream_options": {"include_usage": True}},
    )

    assert result == "ok"
    assert "stream_options" in calls[0]
    assert "stream_options" not in calls[1]


def test_llm_retry_stops_before_next_attempt_when_cancelled_during_backoff():
    namespace = _load_backend_symbols("_create_chat_completion_with_retry")
    calls = []
    cancel_event = threading.Event()

    class Retryable(Exception):
        status_code = 500

    class Client:
        class Chat:
            class Completions:
                def create(self, **kwargs):
                    calls.append(dict(kwargs))
                    cancel_event.set()
                    raise Retryable("service unavailable")
            completions = Completions()
        chat = Chat()

    try:
        namespace["_create_chat_completion_with_retry"](
            Client(),
            {"model": "m", "messages": []},
            cancel_event=cancel_event,
        )
    except TimeoutError as exc:
        assert "cancelled" in str(exc)
    else:
        raise AssertionError("expected cancellation")

    assert len(calls) == 1
