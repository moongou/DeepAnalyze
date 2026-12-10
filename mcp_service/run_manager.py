"""分析运行管理：排队、子进程、事件日志、取消与产物清单。

每次分析是一个独立子进程（见 ``analysis_worker``）：后端的异常、超时或被强制终止
都不会影响服务本体；取消时连同它派生的代码执行进程一并结束。运行记录保存在
数据目录的 ``service/runs/<run_id>/`` 下，服务重启后仍可查看。
"""
from __future__ import annotations

import base64
import hashlib
import json
import logging
import mimetypes
import os
import re
import secrets
import shutil
import signal
import subprocess
import sys
import threading
import time
from collections import deque
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any
from urllib.parse import quote, unquote, urlsplit

from .agent_bridge import json_safe
from .bootstrap import library_path
from .jsonstore import write_json_atomic

LOG = logging.getLogger(__name__)
ACTIVE_STATUSES = ("queued", "running")
TERMINAL_STATUSES = frozenset({"completed", "failed", "cancelled"})
MAX_WAIT_SECONDS = 50
TAIL_CHARS_DEFAULT = 2000
TAIL_CHARS_MAX = 8000
ANSWER_PREVIEW_LIMIT = 60000
ANSWER_LIMIT_MAX = 200000
CANCEL_GRACE_SECONDS = 10
IMAGE_EMBED_MAX_BYTES = 5 * 1024 * 1024
ARTIFACT_MAX_BYTES = 25 * 1024 * 1024
# 排队上限按并发名额的倍数计，超出即拒绝提交，而不是无限积压。
OUTSTANDING_PER_SLOT = 5
RECENT_EVENTS = 500
SESSION_ID_PATTERN = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,127}")
REPORT_FORMATS = ("md", "pdf", "docx", "pptx", "xlsx")
ARTIFACT_FORMATS = frozenset((*REPORT_FORMATS, "png", "jpg", "jpeg", "csv", "parquet"))
STRATEGIES = ("聚焦诉求", "适度扩展", "广泛延展")
LANGUAGES = ("zh-CN", "en")
WORKSPACE_URL_PREFIX = "/workspace-files/"

FILE_URL = re.compile(r"\((/workspace-files/[^)\s]+)\)")
# 图片链接，后面可以跟标题。
IMAGE_LINK = re.compile(r"!\[([^\]]*)\]\((/workspace-files/[^)\s]+)((?:[ \t]+\"[^\"]*\")?\))")
# 文本里的链接：![说明](地址) 与 [说明](地址)。地址可以用尖括号包住（含空格），后面可以跟标题。
MD_LINK = re.compile(r"(!?\[[^\]\n]*\]\()(<[^>\n]+>|[^)\s\n]+)((?:[ \t]+\"[^\"]*\")?\))")
# 引用式链接的定义行：[名称]: 地址
MD_LINK_DEFINITION = re.compile(r"(?m)^( {0,3}\[[^\]\n]+\]:[ \t]*)(<[^>\n]+>|[^)\s\n]+)")
# 整行只有一张图片、地址没加尖括号却含空格：不合 Markdown 语法，但报告里出现过。
LOOSE_IMAGE_LINE = re.compile(r"(?m)^([ \t]*!\[[^\]\n]*\]\()([^()<>\n]*\s[^()<>\n]*?)\)[ \t]*$")
FENCE_LINE = re.compile(r"^[ \t]*(`{3,}|~{3,})")
LOCAL_HOSTS = ("localhost", "127.0.0.1", "::1")
ANSWER_BLOCK = re.compile(r"<Answer>(.*?)(?:</Answer>|$)", re.S)
TAG_EVENT = re.compile(r"<(/?)(Analyze|Understand|Code|Execute|DataDictionary|TaskTree|TaskProgress|File|Answer)>")
PHASES = {
    "Analyze": "分析问题", "Understand": "理解需求", "Code": "编写代码", "Execute": "执行代码与取数",
    "DataDictionary": "整理数据字典", "TaskTree": "拆解任务", "TaskProgress": "更新任务进度",
    "File": "整理产物", "Answer": "撰写结论",
}
JOURNALED_EVENTS = frozenset({"start", "delta", "error", "cancelled", "done"})
PHASE_IDLE = "处理中"
DEFAULT_WORKER_MODULE = "mcp_service.analysis_worker"
# 实时输出由大量很小的增量组成：读取时把连续的增量合并到这个长度左右，返回的条数才是有界的。
EVENT_CHUNK_CHARS = 4000


class RunError(ValueError):
    """运行不存在、参数无效或当前状态不允许该操作；消息直接返回给调用方。"""


@dataclass
class _Run:
    record: dict[str, Any]
    condition: threading.Condition = field(default_factory=lambda: threading.Condition(threading.RLock()))
    chunks: list[str] = field(default_factory=list)
    tail: str = ""
    length: int = 0
    event_seq: int = 0
    carry: str = ""
    phase_tag: str | None = None
    phase: str = "排队中"
    process: subprocess.Popen | None = None
    cancel_requested: bool = False
    shutting_down: bool = False
    timed_out: bool = False
    error_message: str = ""
    finished_event: bool = False
    output_done: bool = False
    finalizing: bool = False
    recent: deque = field(default_factory=lambda: deque(maxlen=RECENT_EVENTS))

    @property
    def run_id(self) -> str:
        return self.record["run_id"]

    @property
    def text(self) -> str:
        return "".join(self.chunks)

    @property
    def status(self) -> str:
        return self.record["status"]


def _coalesce_deltas(events: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Merge consecutive ``delta`` events into chunks of roughly EVENT_CHUNK_CHARS characters.

    Readers only append the text, so the split points do not matter to them; a chunk carries the
    ``seq`` of its last member, which keeps it usable as the cursor for the next read.
    """
    merged: list[dict[str, Any]] = []
    for event in events:
        text = event.get("text") or ""
        previous = merged[-1] if merged else None
        if event.get("type") == "delta" and text and previous is not None \
                and previous.get("type") == "delta" and len(previous["text"]) < EVENT_CHUNK_CHARS:
            previous["text"] += text
            previous["seq"] = event["seq"]
            continue
        merged.append(dict(event))
    return merged


# 自上次有任务通过验收（或被判定受阻、跳过）之后，连续执行达到这个次数就提示可能停滞。
STALL_EXECUTIONS = 8
RESOLVING_EVENTS = frozenset({"task_completed", "task_blocked", "task_skipped"})


def _seconds_since(moment: Any, now: float) -> int:
    try:
        return max(0, int(now - datetime.fromisoformat(str(moment).replace("Z", "+00:00")).timestamp()))
    except (TypeError, ValueError):
        return 0


def _stall_metrics(ledger: dict[str, Any], *, now: float | None = None) -> dict[str, int]:
    """Executions since the last task was resolved, and how long ago that was.

    The application's protocol lets the model redo a task every round while its acceptance
    never passes; the task then only alternates between in_progress and awaiting_review, so
    the task statuses alone do not show it. Count the executions recorded in between.
    """
    now = time.time() if now is None else now
    executions, anchor = 0, None
    for event in ledger.get("events") or []:
        anchor = anchor or event.get("at")
        kind = event.get("kind")
        if kind in RESOLVING_EVENTS:
            executions, anchor = 0, event.get("at") or anchor
        elif kind == "execution_recorded":
            executions += 1
    return {"executions_since_progress": executions, "seconds_since_progress": _seconds_since(anchor, now)}


def _stall_hint(tasks: dict[str, Any]) -> str:
    """Sentence appended to the status hint of an active run that keeps redoing without any task passing."""
    if tasks.get("executions_since_progress", 0) < STALL_EXECUTIONS or tasks.get("all_completed"):
        return ""
    minutes = round(tasks.get("seconds_since_progress", 0) / 60)
    return (
        f" 自上次有任务通过验收或被判定受阻以来，已连续执行 {tasks['executions_since_progress']} 次"
        f"（约 {minutes} 分钟），当前待验收 {tasks.get('awaiting_review', 0)} 项、受阻 {tasks.get('blocked', 0)} 项："
        "模型给出的验收条件可能无法满足。可调用 cancel_analysis 停止，已生成的报告与产物仍可取回。"
    )


def _completion_hint(tasks: dict[str, Any] | None) -> str:
    """Hint for a finished run. The application ends its flow cleanly even when no plan was ever registered."""
    if tasks and tasks.get("total"):
        return "分析完成；调用 get_analysis_result 取回答复与报告。"
    return (
        "流程已结束，但没有登记任何任务：模型给出的任务计划没有通过应用自己的校验，实际没有执行分析。"
        "可重新提交，或更换分析模型后再试。"
    )


class RunManager:
    def __init__(self, services: Any):
        self.services = services
        self.root = Path(services.settings.runs_dir)
        self._lock = threading.RLock()
        self._runs: dict[str, _Run] = {}
        self._closed = False
        # 测试接缝：换成一个不依赖模型与数据库的子进程模块；生产环境不设置该变量。
        self.worker_module = os.environ.get("DEEPANALYZE_MCP_WORKER_MODULE") or DEFAULT_WORKER_MODULE
        self._load_existing()

    # ---- 持久化 ----

    def _dir(self, run_id: str) -> Path:
        return self.root / run_id

    def _save(self, run: _Run) -> None:
        write_json_atomic(
            self._dir(run.run_id) / "run.json",
            {**run.record, "events": run.event_seq, "phase": run.phase},
        )

    def _load_existing(self) -> None:
        for path in sorted(self.root.glob("*/run.json")):
            try:
                record = json.loads(path.read_text(encoding="utf-8"))
                run = _Run(record=record)
                run_id = record["run_id"]
            except (OSError, ValueError, KeyError):
                LOG.warning("忽略无法读取的运行记录：%s", path)
                continue
            run.event_seq = int(record.get("events") or 0)
            run.phase = str(record.get("phase") or run.phase)
            if record.get("status") in ACTIVE_STATUSES:
                # 上次服务退出时仍在进行：进程已不存在，如实标记为中断。
                run.record["status"] = "failed"
                run.record["error"] = {"message": "服务重启，本次分析被中断；可在同一会话重新提交。"}
                run.record["finished_at"] = time.time()
                run.phase = "已中断"
                self._save(run)
            self._runs[run_id] = run

    # ---- 提交与调度 ----

    def create(self, *, question: str, history: list[dict], session_id: str, data_source_ids: list[str] | None,
               report_types: list[str], strategy: str, language: str) -> dict[str, Any]:
        settings = self.services.settings
        limit = settings.max_concurrent_runs * OUTSTANDING_PER_SLOT
        run_id = "r-" + secrets.token_hex(6)
        now = time.time()
        with self._lock:
            outstanding = sum(1 for run in self._runs.values() if run.status in ACTIVE_STATUSES)
            if outstanding >= limit:
                raise RunError(f"排队或运行中的分析已达上限（{limit} 个），请等待其中一部分结束后再提交。")
            record = {
                "run_id": run_id,
                "session_id": session_id or f"mcp-{secrets.token_hex(8)}",
                "question": question,
                "history_messages": len(history),
                "options": {"data_source_ids": data_source_ids, "report_types": report_types,
                            "strategy": strategy, "language": language},
                "status": "queued", "phase": "排队中",
                "created_at": now, "started_at": None, "finished_at": None,
                "error": None, "answer_md": None, "artifacts": [], "events": 0,
            }
            run = _Run(record=record)
            self._runs[run_id] = run
            write_json_atomic(self._dir(run_id) / "spec.json", {
                "run_id": run_id, "session_id": record["session_id"], "owner": settings.owner,
                "app_dir": self.services.app_dir, "question": question, "history": history,
                "data_source_ids": data_source_ids, "report_types": report_types,
                "strategy": strategy, "language": language,
            })
            self._save(run)
        LOG.info("分析已提交：%s（会话 %s）", run_id, record["session_id"])
        self._start_next()
        return {
            "run_id": run_id, "session_id": record["session_id"], "status": "queued", "created_at": now,
            "next": "用 get_analysis_status 轮询（可传 wait_seconds 长轮询），结束后用 get_analysis_result 取回结果。",
        }

    def _start_next(self) -> None:
        with self._lock:
            if self._closed:
                return
            running = sum(1 for run in self._runs.values() if run.status == "running")
            queued = sorted(
                (run for run in self._runs.values() if run.status == "queued"),
                key=lambda run: run.record["created_at"],
            )
            for run in queued:
                if running >= self.services.settings.max_concurrent_runs:
                    break
                self._launch(run)
                running += 1

    def _launch(self, run: _Run) -> None:
        run.record["status"] = "running"
        run.record["started_at"] = time.time()
        run.phase = "启动中"
        self._save(run)

        settings = self.services.settings
        env = dict(getattr(self.services, "backend_environ", None) or os.environ)
        # 子进程从发布根目录导入本包，从应用目录导入后端。
        release_root = Path(self.services.app_dir).resolve().parent.parent
        existing = env.get("PYTHONPATH", "")
        env["PYTHONPATH"] = str(release_root) + (os.pathsep + existing if existing else "")
        env["DEEPANALYZE_MCP_DATA_DIR"] = settings.data_dir
        env["PYTHONUNBUFFERED"] = "1"
        # 随包的系统运行库（libgomp）必须对分析进程可见，否则 lightgbm、numba 无法加载。
        compat = library_path(env)
        if compat:
            env["LD_LIBRARY_PATH"] = compat
        spec_path = self._dir(run.run_id) / "spec.json"
        try:
            # stderr 是后端自身的日志；stdout 只承载结构化事件行。
            with open(self._dir(run.run_id) / "worker.log", "ab") as log_handle:
                run.process = subprocess.Popen(  # noqa: S603 - 固定参数列表，不经过 shell
                    [sys.executable, "-u", "-m", self.worker_module, str(spec_path)],
                    cwd=self.services.app_dir, env=env, stdin=subprocess.DEVNULL,
                    stdout=subprocess.PIPE, stderr=log_handle, start_new_session=True,
                )
        except OSError as error:
            run.record["status"] = "failed"
            run.record["finished_at"] = time.time()
            run.record["error"] = {"message": f"无法启动分析进程：{error}"}
            self._save(run)
            LOG.exception("无法启动分析进程：%s", run.run_id)
            return
        threading.Thread(target=self._read_output, args=(run,), daemon=True, name=f"run-read-{run.run_id}").start()
        threading.Thread(target=self._wait, args=(run,), daemon=True, name=f"run-wait-{run.run_id}").start()

    # ---- 子进程输出 ----

    def _read_output(self, run: _Run) -> None:
        stream = run.process.stdout
        try:
            with open(self._dir(run.run_id) / "events.jsonl", "ab") as journal:
                for raw in stream:
                    try:
                        event = json.loads(raw.decode("utf-8", errors="replace"))
                    except ValueError:
                        continue
                    line = self._absorb(run, event)
                    if line is not None:
                        journal.write((json.dumps(line, ensure_ascii=False) + "\n").encode("utf-8"))
        except Exception:
            LOG.exception("读取分析进程输出失败：%s", run.run_id)
        finally:
            with run.condition:
                run.output_done = True
                run.condition.notify_all()
            stream.close()

    def _absorb(self, run: _Run, event: dict[str, Any]) -> dict[str, Any] | None:
        """Apply one worker event to the run state; return the journal line when it is worth keeping."""
        kind = str(event.get("type") or "")
        with run.condition:
            if kind == "delta":
                delta = str(event.get("text") or "")
                if not delta:
                    return None
                run.chunks.append(delta)
                run.length += len(delta)
                run.tail = (run.tail + delta)[-TAIL_CHARS_MAX:]
                self._update_phase(run, delta)
            elif kind == "error":
                run.error_message = str(event.get("message") or "分析失败。")[:1000]
            elif kind == "done":
                run.finished_event = True
            elif kind not in ("start", "cancelled"):
                return None
            run.event_seq += 1
            line: dict[str, Any] = {"seq": run.event_seq, "ts": event.get("ts"), "type": kind}
            if kind == "delta":
                line["text"] = event["text"]
            else:
                line.update({
                    key: (value[:4000] if isinstance(value, str) else value)
                    for key, value in event.items() if key not in ("type", "ts")
                })
            run.recent.append(line)
            run.condition.notify_all()
        return line

    def _update_phase(self, run: _Run, delta: str) -> None:
        buffer = run.carry + delta
        for match in TAG_EVENT.finditer(buffer):
            if match.group(1):
                # 标签闭合后到下一个标签之间的输出（推理、工具结果）没有归属，统称处理中。
                if run.phase_tag == match.group(2):
                    run.phase_tag, run.phase = None, PHASE_IDLE
            else:
                run.phase_tag = match.group(2)
                run.phase = PHASES.get(run.phase_tag, run.phase)
        # 标签可能跨两次输出被拆开，保留末尾尚未闭合的 "<..." 片段。
        tail = buffer[-16:]
        cut = tail.rfind("<")
        run.carry = tail[cut:] if cut >= 0 and ">" not in tail[cut:] else ""

    def _wait(self, run: _Run) -> None:
        process = run.process
        timeout_seconds = self.services.settings.run_timeout_minutes * 60
        deadline = time.monotonic() + timeout_seconds if timeout_seconds else None
        while True:
            try:
                exit_code = process.wait(timeout=5 if deadline else None)
                break
            except subprocess.TimeoutExpired:
                if deadline and time.monotonic() > deadline:
                    with run.condition:
                        first = not run.timed_out
                        run.timed_out = True
                    if first:
                        LOG.warning("分析超过 %s 分钟未完成，正在终止：%s", timeout_seconds // 60, run.run_id)
                        self._terminate(process)
        # 进程退出后，等输出读取线程处理完管道里剩余的事件，再汇总产物。
        with run.condition:
            wait_until = time.monotonic() + 5
            while not run.output_done and time.monotonic() < wait_until:
                run.condition.wait(timeout=0.1)
        self._finalize(run, exit_code)

    @staticmethod
    def _terminate(process: subprocess.Popen | None, *, force: bool = False) -> None:
        if process is None or process.poll() is not None:
            return
        # 按进程组结束：连同分析派生的代码执行子进程一起。
        try:
            os.killpg(process.pid, signal.SIGKILL if force else signal.SIGTERM)
        except OSError:
            pass

    def _kill_later(self, run: _Run) -> None:
        timer = threading.Timer(
            CANCEL_GRACE_SECONDS, self._terminate, args=(run.process,), kwargs={"force": True},
        )
        timer.daemon = True
        timer.start()

    # ---- 结束与汇总 ----

    def _finalize(self, run: _Run, exit_code: int) -> None:
        with run.condition:
            if run.status in TERMINAL_STATUSES or run.finalizing:
                return
            run.finalizing = True
            cancel_requested, timed_out = run.cancel_requested, run.timed_out
            shutting_down, error_message = run.shutting_down, run.error_message
            finished_event, text = run.finished_event, run.text
            run_id = run.run_id
        # 哈希较大的产物可能耗时，放在锁外进行。
        artifacts = self._collect_artifacts(run, text)
        try:
            (self._dir(run_id) / "output.md").write_text(text, encoding="utf-8")
        except OSError:
            LOG.exception("保存分析输出失败：%s", run_id)

        if cancel_requested:
            status = "cancelled"
            message = "服务停止，本次分析被中断。" if shutting_down else "用户已停止本次分析。"
        elif timed_out:
            status = "failed"
            message = f"超过 {self.services.settings.run_timeout_minutes} 分钟未完成，已终止。"
        elif error_message:
            status, message = "failed", error_message
        elif exit_code == 0 and finished_event:
            status, message = "completed", ""
        else:
            status = "failed"
            message = f"分析进程异常退出（退出码 {exit_code}），请查看服务日志。"

        with run.condition:
            record = run.record
            record.update({
                "status": status, "exit_code": exit_code, "finished_at": time.time(),
                "error": {"message": message} if status == "failed" else None,
                "answer_md": extract_answer(text), "artifacts": artifacts,
            })
            run.phase = "已结束" if status == "completed" else "已终止"
            self._save(run)
            run.condition.notify_all()
        LOG.info("分析结束：%s %s", run_id, status)
        self._start_next()

    def _collect_artifacts(self, run: _Run, text: str) -> list[dict[str, Any]]:
        workspace = self.services.settings.workspace_dir.resolve()
        generated = workspace / self.services.settings.owner / run.record["session_id"] / "generated"
        started = run.record.get("started_at") or 0
        candidates: set[Path] = set()
        # 应用在 <File> 块中列出的文件是权威清单；再补上本次运行新生成或改写的报告与图表。
        # 没有后缀的文件是应用为调用技能临时生成的辅助脚本（如 markdown2pdf），不是交付物。
        for url in FILE_URL.findall(text):
            candidate = (workspace / unquote(url[len(WORKSPACE_URL_PREFIX):])).resolve()
            if workspace in candidate.parents and candidate.is_file() and candidate.suffix:
                candidates.add(candidate)
        if generated.is_dir():
            for path in generated.rglob("*"):
                try:
                    fresh = path.is_file() and path.suffix.lower().lstrip(".") in ARTIFACT_FORMATS \
                        and path.stat().st_mtime >= started - 1
                except OSError:
                    continue
                if fresh:
                    candidates.add(path.resolve())

        def order(item: Path) -> tuple[int, str]:
            suffix = item.suffix.lower().lstrip(".")
            return (REPORT_FORMATS.index(suffix) if suffix in REPORT_FORMATS else len(REPORT_FORMATS), item.name.casefold())

        artifacts = []
        for path in sorted(candidates, key=order):
            try:
                stat, digest = path.stat(), file_sha256(path)
            except OSError:
                continue
            artifacts.append({
                "name": path.name, "format": path.suffix.lower().lstrip("."),
                "bytes": stat.st_size, "sha256": digest, "modified": stat.st_mtime,
                "path": path.relative_to(workspace).as_posix(),
            })
        return artifacts

    # ---- 查询 ----

    def _get(self, run_id: str) -> _Run:
        run = self._runs.get(str(run_id or ""))
        if run is None:
            raise RunError("运行不存在，请核对 run_id。")
        return run

    def session_exists(self, session_id: str) -> bool:
        with self._lock:
            return any(run.record.get("session_id") == session_id for run in self._runs.values())

    def summary(self) -> dict[str, int]:
        with self._lock:
            statuses = [run.status for run in self._runs.values()]
        return {
            "total": len(statuses), "running": statuses.count("running"), "queued": statuses.count("queued"),
            "active": sum(status in ACTIVE_STATUSES for status in statuses),
        }

    def list(self, *, limit: int = 20, status: str | None = None) -> list[dict[str, Any]]:
        with self._lock:
            runs = list(self._runs.values())
        if status:
            runs = [run for run in runs if run.status == status]
        runs.sort(key=lambda run: run.record["created_at"], reverse=True)
        return [self._brief(run) for run in runs[:max(1, min(limit, 200))]]

    def _brief(self, run: _Run) -> dict[str, Any]:
        record = run.record
        with run.condition:
            phase, events = run.phase, run.event_seq
        return {
            "run_id": run.run_id, "session_id": record["session_id"],
            "question": str(record.get("question") or "")[:200], "status": run.status, "phase": phase,
            "created_at": record["created_at"], "started_at": record.get("started_at"),
            "finished_at": record.get("finished_at"), "events": events,
            "error": (record.get("error") or {}).get("message", ""),
            "artifacts": len(record.get("artifacts") or []),
        }

    def status(self, run_id: str, *, wait_seconds: int = 0, tail_chars: int = TAIL_CHARS_DEFAULT) -> dict[str, Any]:
        """Snapshot of a run; blocks up to ``wait_seconds`` while it is still active."""
        run = self._get(run_id)
        deadline = time.monotonic() + min(max(int(wait_seconds or 0), 0), MAX_WAIT_SECONDS)
        with run.condition:
            while run.status in ACTIVE_STATUSES and time.monotonic() < deadline:
                run.condition.wait(timeout=max(0.05, deadline - time.monotonic()))
            record = dict(run.record)
            status, phase, events, length = run.status, run.phase, run.event_seq, run.length
            tail = run.tail[-max(200, min(int(tail_chars or TAIL_CHARS_DEFAULT), TAIL_CHARS_MAX)):]
        summary = self._task_summary(record["session_id"]) if status in ACTIVE_STATUSES or status == "completed" else None
        now = time.time()
        started, ended = record.get("started_at"), record.get("finished_at")
        if status in ACTIVE_STATUSES:
            hint = f"分析进行中；可再次调用并传 wait_seconds（最长 {MAX_WAIT_SECONDS} 秒）等待。" + _stall_hint(summary or {})
        elif status == "completed":
            hint = _completion_hint(summary)
        else:
            hint = (record.get("error") or {}).get("message", "分析已终止。")
        return {
            "run_id": run.run_id, "session_id": record["session_id"], "status": status, "phase": phase,
            "question": record["question"], "created_at": record["created_at"],
            "started_at": started, "finished_at": ended,
            "elapsed_seconds": int((ended or now) - (started or now)),
            "events": events, "output_chars": length, "tasks": summary, "output_tail": tail,
            "error": record.get("error"), "hint": hint,
        }

    def _task_summary(self, session_id: str) -> dict[str, Any] | None:
        """Progress from the application's own task ledger, when a task plan exists."""
        agent = self.services.agent
        if agent is None:
            return None
        try:
            from task_execution import ledger_summary

            ledger = agent.backend.TASK_EXECUTION_STORE.load(agent.owner, session_id)
            if not ledger:
                return None
            summary = ledger_summary(ledger)
            active_id = summary.get("active_task_id")
            summary["active_task"] = next(
                (task.get("name") for task in ledger.get("tasks", []) if task.get("id") == active_id), None,
            )
            summary.update(_stall_metrics(ledger))
            return json_safe(summary)
        except Exception:
            return None

    def events(self, run_id: str, *, after_seq: int = 0, wait_seconds: float = 0, limit: int = 2000) -> dict[str, Any]:
        """Events newer than ``after_seq``, waiting briefly for the first one (console live view)."""
        run = self._get(run_id)
        after = max(int(after_seq or 0), 0)
        deadline = time.monotonic() + max(0.0, min(float(wait_seconds or 0), MAX_WAIT_SECONDS))
        with run.condition:
            while run.event_seq <= after and run.status in ACTIVE_STATUSES and time.monotonic() < deadline:
                run.condition.wait(timeout=max(0.05, deadline - time.monotonic()))
            recent = [event for event in run.recent if event["seq"] > after]
            first_recent = run.recent[0]["seq"] if run.recent else run.event_seq + 1
            latest, status = run.event_seq, run.status
        older = [] if after + 1 >= first_recent else self._journal_events(run, after, first_recent)
        limit = max(int(limit or 1), 1)
        events = _coalesce_deltas([*older, *recent])
        # seq 是继续读取的游标：被条数上限截断时指向最后返回的那一条，否则就是最新事件。
        return {
            "events": events[:limit], "seq": events[limit - 1]["seq"] if len(events) > limit else latest,
            "latest": latest, "status": status,
        }

    def _journal_events(self, run: _Run, after_seq: int, upper_bound: int) -> list[dict[str, Any]]:
        events = []
        try:
            with open(self._dir(run.run_id) / "events.jsonl", "r", encoding="utf-8") as journal:
                for raw in journal:
                    try:
                        event = json.loads(raw)
                    except ValueError:
                        continue
                    if after_seq < int(event.get("seq", 0)) < upper_bound:
                        events.append(event)
                    elif int(event.get("seq", 0)) >= upper_bound:
                        break
        except OSError:
            return []
        return events

    def result(self, run_id: str, *, embed_images: bool = True, max_chars: int = ANSWER_PREVIEW_LIMIT) -> dict[str, Any]:
        run = self._get(run_id)
        with run.condition:
            record = dict(run.record)
        if record["status"] in ACTIVE_STATUSES:
            raise RunError("分析尚未结束，请继续用 get_analysis_status 轮询。")
        limit = max(1000, min(int(max_chars or ANSWER_PREVIEW_LIMIT), ANSWER_LIMIT_MAX))
        workspace = self.services.settings.workspace_dir
        report_path = formal_report_path(record.get("artifacts") or [])
        # 相对地址先按报告所在目录找，再按会话目录找；没有 Markdown 报告时只按会话目录找。
        base_dirs = [workspace / self.services.settings.owner / record["session_id"]]
        if report_path:
            base_dirs.insert(0, (workspace / str(report_path).lstrip("/")).parent)
        answer = resolve_session_links(record.get("answer_md"), workspace, base_dirs[-1], base_dirs)
        report_md, report_name = self._read_report(report_path)
        report_md = resolve_session_links(report_md, workspace, base_dirs[-1], base_dirs)
        if embed_images:
            answer = embed_workspace_images(answer, workspace)
            report_md = embed_workspace_images(report_md, workspace)
        truncated = False
        if answer and len(answer) > limit:
            answer, truncated = answer[:limit], True
        if report_md and len(report_md) > limit:
            report_md, truncated = report_md[:limit], True
        return {
            "run_id": run.run_id, "session_id": record["session_id"], "status": record["status"],
            "finished_at": record.get("finished_at"),
            "answer_md": answer, "report_md": report_md, "report_name": report_name, "truncated": truncated,
            # 无后缀的文件是应用生成的辅助脚本，不是交付物；旧记录里可能已收进，读取时同样略过。
            "artifacts": [{key: item[key] for key in ("name", "format", "bytes", "sha256", "path")}
                          for item in record.get("artifacts") or [] if item.get("format")],
            "error": record.get("error"),
        }

    def _read_report(self, relative: str | None) -> tuple[str | None, str | None]:
        if not relative:
            return None, None
        path = self._inside_workspace(relative)
        if path is None or not path.is_file():
            return None, None
        try:
            return path.read_text(encoding="utf-8", errors="replace"), path.name
        except OSError:
            return None, None

    def _inside_workspace(self, relative: str) -> Path | None:
        # 调用方给的都是产物清单里的原始路径（查询参数、路径参数则已被框架解码过一次）。
        workspace = self.services.settings.workspace_dir.resolve()
        candidate = (workspace / str(relative).lstrip("/")).resolve()
        return candidate if workspace in candidate.parents else None

    def _artifact_entry(self, run: _Run, key: str) -> dict[str, Any]:
        with run.condition:
            artifacts = list(run.record.get("artifacts") or [])
        matches = [item for item in artifacts if item.get("path") == key]
        if not matches:
            named = [item for item in artifacts if item.get("name") == key]
            if len(named) > 1:
                raise RunError("有多个同名产物，请用产物的 path 取回。")
            matches = named
        if not matches:
            raise RunError("产物不存在，请用 get_analysis_result 查看产物清单。")
        return matches[0]

    def artifact_path(self, run_id: str, key: str) -> Path:
        """Locate one artifact file of a run, selected by path or by unique name."""
        item = self._artifact_entry(self._get(run_id), key)
        path = self._inside_workspace(item["path"])
        if path is None or not path.is_file():
            raise RunError("产物文件已不存在。")
        return path

    def artifact(self, run_id: str, key: str) -> dict[str, Any]:
        """One artifact of a run as base64, for returning through the MCP endpoint."""
        run = self._get(run_id)
        item = self._artifact_entry(run, key)
        path = self._inside_workspace(item["path"])
        if path is None or not path.is_file():
            raise RunError("产物文件已不存在。")
        size = path.stat().st_size
        if size > ARTIFACT_MAX_BYTES:
            raise RunError(
                f"文件超过 {ARTIFACT_MAX_BYTES // (1024 * 1024)} MB，无法通过 MCP 返回；请在管理页的运行记录中下载。"
            )
        return {
            "name": item["name"], "format": item["format"], "bytes": size, "sha256": item["sha256"],
            "mime": guess_mime(item["name"]),
            "content_base64": base64.b64encode(path.read_bytes()).decode("ascii"),
        }

    def cancel(self, run_id: str) -> dict[str, Any]:
        run = self._get(run_id)
        with run.condition:
            if run.status in TERMINAL_STATUSES:
                raise RunError("该分析已经结束。")
            run.cancel_requested = True
            if run.status == "queued":
                run.record["status"] = "cancelled"
                run.record["finished_at"] = time.time()
                run.phase = "已取消"
                self._save(run)
                run.condition.notify_all()
                status = "cancelled"
            else:
                self._terminate(run.process)
                self._kill_later(run)
                status = "cancelling"
        LOG.info("取消分析：%s（%s）", run_id, status)
        self._start_next()
        return {"run_id": run_id, "status": status}

    def delete(self, run_id: str) -> None:
        run = self._get(run_id)
        if run.status in ACTIVE_STATUSES:
            raise RunError("运行中的分析不能删除，请先取消。")
        with self._lock:
            self._runs.pop(run_id, None)
        # 只删除运行记录；工作区中的报告属于会话数据，保留。
        shutil.rmtree(self._dir(run_id), ignore_errors=True)

    def close(self) -> None:
        """Service shutdown: stop every analysis process and record the interruption."""
        with self._lock:
            self._closed = True
            active = [run for run in self._runs.values() if run.status in ACTIVE_STATUSES]
        for run in active:
            with run.condition:
                run.shutting_down = True
                run.cancel_requested = True
                if run.status == "queued":
                    run.record["status"] = "cancelled"
                    run.record["finished_at"] = time.time()
                    run.phase = "已取消"
                    self._save(run)
                    run.condition.notify_all()
            self._terminate(run.process)
        for run in active:
            process = run.process
            if process is None:
                continue
            try:
                process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                self._terminate(process, force=True)
                try:
                    process.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    pass


def extract_answer(text: str) -> str | None:
    """Content of the last complete <Answer> block written by the agent."""
    blocks = [match.group(1).strip() for match in ANSWER_BLOCK.finditer(text)]
    return blocks[-1] if blocks and blocks[-1] else None


def file_sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def guess_mime(name: str) -> str:
    return mimetypes.guess_type(name)[0] or "application/octet-stream"


def embed_workspace_images(markdown: str | None, workspace: Path) -> str | None:
    """Turn relative /workspace-files image links into data URIs so the text is self-contained."""
    if not markdown:
        return markdown
    root = workspace.resolve()

    def replace(match: re.Match) -> str:
        candidate = (root / unquote(match.group(2)[len(WORKSPACE_URL_PREFIX):])).resolve()
        try:
            if root not in candidate.parents or not candidate.is_file() \
                    or candidate.stat().st_size > IMAGE_EMBED_MAX_BYTES:
                return match.group(0)
            data = base64.b64encode(candidate.read_bytes()).decode("ascii")
        except OSError:
            return match.group(0)
        return f"![{match.group(1)}](data:{guess_mime(candidate.name)};base64,{data}{match.group(3)})"

    return IMAGE_LINK.sub(replace, markdown)


def formal_report_path(artifacts: list[dict[str, Any]]) -> str | None:
    """正式报告对应的 Markdown 产物。

    应用收尾报告时以本轮最新 PDF 的同名 Markdown 为正式源，这里沿用同一条规则。分析中途常把结果表
    另存成一个 .md（内容是一张数据表），它的文件名按字母序往往排在报告前面，所以不能取“第一个 .md”。
    没有 PDF 时取文件名含“报告”或“report”的，再退到最大的一个。
    """
    def weight(item: dict[str, Any]) -> tuple[int, float]:
        return int(item.get("bytes") or 0), float(item.get("modified") or 0)

    documents = [item for item in artifacts if item.get("format") == "md" and item.get("path")]
    if not documents:
        return None
    newest_pdf = max(
        (item for item in artifacts if item.get("format") == "pdf" and item.get("path")),
        key=weight, default=None,
    )
    if newest_pdf:
        stem = Path(str(newest_pdf.get("name") or "")).stem.casefold()
        same_stem = [item for item in documents if Path(str(item.get("name") or "")).stem.casefold() == stem]
        if same_stem:
            return max(same_stem, key=weight)["path"]
    named = [item for item in documents if re.search(r"报告|report", str(item.get("name") or ""), re.I)]
    return max(named or documents, key=weight)["path"]


def _split_fences(text: str) -> list[tuple[str, bool]]:
    """按围栏代码块（``` 或 ~~~）把文本切段；没闭合的代码块一直延伸到文末。"""
    parts: list[tuple[str, bool]] = []
    buffer: list[str] = []
    fence: str | None = None
    for line in text.splitlines(keepends=True):
        mark = FENCE_LINE.match(line)
        if fence is None:
            if mark:
                parts.append(("".join(buffer), False))
                buffer, fence = [line], mark.group(1)
            else:
                buffer.append(line)
            continue
        buffer.append(line)
        # 结束围栏与开始围栏是同一种字符、长度不短于它，后面不再跟别的内容。
        rest = mark.group(0).rstrip()[len(mark.group(1)):] if mark else "x"
        if mark and mark.group(1)[0] == fence[0] and len(mark.group(1)) >= len(fence) and not rest.strip():
            parts.append(("".join(buffer), True))
            buffer, fence = [], None
    parts.append(("".join(buffer), False))
    return [(segment, fenced) for segment, fenced in parts if segment]


def resolve_session_links(
    markdown: str | None, workspace: Path, session_dir: Path, base_dirs: list[Path],
) -> str | None:
    """把指向本次会话内现有文件的链接改写成 /workspace-files/…。

    应用生成的报告有三种写法引用自己产出的图表：相对报告所在目录（``图表.png``）、相对会话目录
    （``generated/图表.png``）、执行代码时拿到的本机绝对路径；旧版本还写过 localhost 文件服务的地址。
    管理页只认 /workspace-files/…，经 MCP 取结果时也只内嵌这种图片，所以读取时统一改写。
    只在目标文件确实存在、且位于本次会话目录之内时改写；外部地址、不存在的文件、代码块里的
    示例原样保留，不替不存在的目标猜目录。
    """
    if not markdown:
        return markdown
    root = session_dir.resolve()
    files_root = workspace.resolve()

    def locate(reference: str) -> Path | None:
        parsed = urlsplit(reference)
        if parsed.scheme in ("http", "https"):
            # 旧版本的本机文件服务地址：路径本身相对工作区根目录。
            if parsed.hostname not in LOCAL_HOSTS or not parsed.path.startswith(WORKSPACE_URL_PREFIX):
                return None
            candidates = [files_root / unquote(parsed.path[len(WORKSPACE_URL_PREFIX):])]
        elif parsed.scheme in ("", "file"):
            if parsed.netloc:
                return None
            relative = unquote(parsed.path)
            if not relative:
                return None
            candidates = [Path(relative)] if relative.startswith("/") else [base / relative for base in base_dirs]
        else:
            return None
        for candidate in candidates:
            try:
                resolved = candidate.resolve()
                if root in resolved.parents and resolved.is_file():
                    return resolved
            except OSError:
                continue
        return None

    def url_for(found: Path) -> str:
        return WORKSPACE_URL_PREFIX + quote(found.relative_to(files_root).as_posix(), safe="/")

    def rewrite(segment: str) -> str:
        def destination(raw: str) -> str:
            return raw[1:-1] if raw.startswith("<") and raw.endswith(">") else raw

        def replace(match: re.Match) -> str:
            # 行内代码里的示例不改。
            line_start = segment.rfind("\n", 0, match.start()) + 1
            if segment.count("`", line_start, match.start()) % 2:
                return match.group(0)
            reference = destination(match.group(2))
            if reference.startswith(WORKSPACE_URL_PREFIX):
                return match.group(0)
            found = locate(reference)
            return match.group(0) if found is None else f"{match.group(1)}{url_for(found)}{match.group(3)}"

        def replace_definition(match: re.Match) -> str:
            reference = destination(match.group(2))
            if reference.startswith(WORKSPACE_URL_PREFIX):
                return match.group(0)
            found = locate(reference)
            return match.group(0) if found is None else f"{match.group(1)}{url_for(found)}"

        def replace_loose(match: re.Match) -> str:
            found = locate(match.group(2).strip())
            return match.group(0) if found is None else f"{match.group(1)}{url_for(found)})"

        return LOOSE_IMAGE_LINE.sub(
            replace_loose, MD_LINK_DEFINITION.sub(replace_definition, MD_LINK.sub(replace, segment)))

    return "".join(segment if fenced else rewrite(segment) for segment, fenced in _split_fences(markdown))
