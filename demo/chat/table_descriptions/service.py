"""表描述的整理任务：后台线程逐份资料调用该账户的解析模型。

模型首次失败即停下本批：已完成的资料保留整理结果，其余保持“未整理”，可以重新发起。
任务状态记在账户的数据库里，页面轮询读取；服务重启后心跳过久的任务按“中断”处理。
"""
from __future__ import annotations

import logging
import threading
from typing import Any, Callable, Optional, Sequence

from .extract import OrganizeError, OrganizeStopped, organize_document
from .store import DescriptionStore

LOG = logging.getLogger(__name__)
STALE_SECONDS = 600.0


class OrganizeBusy(ValueError):
    """已有整理任务在跑；文字直接给用户看。"""


class OrganizeService:
    """``store_for(owner)`` 给出账户的存储；``generate(owner, system, prompt)`` 调用该账户的解析模型；
    ``model_name(owner)`` 给出模型名，只用于显示。"""

    def __init__(
        self, store_for: Callable[[str], DescriptionStore], generate: Callable[[str, str, str], str],
        model_name: Optional[Callable[[str], str]] = None, global_limit: int = 2,
    ):
        self._store_for = store_for
        self._generate = generate
        self._model_name = model_name or (lambda _owner: "")
        self.global_limit = max(1, int(global_limit))
        self._lock = threading.Lock()
        self._running: dict[str, set[str]] = {}
        self._cancel: dict[str, threading.Event] = {}

    def running_count(self) -> int:
        with self._lock:
            return sum(len(jobs) for jobs in self._running.values())

    def start(self, owner: str, document_ids: Sequence[str]) -> dict[str, Any]:
        store = self._store_for(owner)
        active = store.active_job(STALE_SECONDS)
        if active is not None:
            raise OrganizeBusy("已有资料正在整理，请等它结束后再发起。")
        with self._lock:
            if sum(len(jobs) for jobs in self._running.values()) >= self.global_limit:
                raise OrganizeBusy("其他账户正在整理资料，请稍后再试。")
            job = store.create_job(document_ids, self._model_name(owner) or "")
            event = threading.Event()
            self._cancel[job["id"]] = event
            self._running.setdefault(owner, set()).add(job["id"])
            thread = threading.Thread(
                target=self._run, args=(owner, job["id"], event),
                name=f"table-descriptions-{str(job['id'])[:8]}", daemon=True,
            )
            thread.start()
        return store.job(job["id"]) or job

    def cancel(self, owner: str, job_id: str) -> dict[str, Any]:
        store = self._store_for(owner)
        job = store.job(job_id)
        if job is None:
            raise KeyError(job_id)
        event = self._cancel.get(job_id)
        if event is not None:
            event.set()
        return job

    def _model(self, owner: str) -> str:
        try:
            return str(self._model_name(owner) or "")
        except Exception:  # 显示用的名字取不到不影响整理
            return ""

    def _run(self, owner: str, job_id: str, event: threading.Event) -> None:
        store = self._store_for(owner)
        job = store.job(job_id)
        if job is None:
            return
        model = self._model(owner)
        store.update_job(job_id, status="running", model=model, error="")
        done = sum(1 for item in job["documents"] if item["status"] == "done")
        status, error = "done", ""
        try:
            for item in job["documents"]:
                if item["status"] != "pending":
                    continue
                if event.is_set():
                    status = "cancelled"
                    break
                filename = str(item["filename"] or "")
                store.update_job(job_id, current=filename)
                document = store.document(str(item["document_id"] or ""))
                if document is None:
                    store.update_job_document(job_id, item["document_id"], status="missing", error="资料已被删除。")
                    done += 1
                    store.update_job(job_id, done=done)
                    continue
                store.update_job_document(job_id, item["document_id"], status="running", error="")
                state = {"chunks_done": 0, "chunks_total": 0}

                def progress(finished: int, total: int) -> None:
                    state.update(chunks_done=finished, chunks_total=total)
                    store.update_job_document(job_id, item["document_id"], chunks_done=finished, chunks_total=total)
                    store.update_job(job_id, current=filename)

                try:
                    result = organize_document(
                        store.document_segments(document["id"]),
                        lambda system, prompt: self._generate(owner, system, prompt),
                        progress=progress, should_stop=event.is_set,
                    )
                except OrganizeStopped:
                    store.update_job_document(job_id, item["document_id"], status="pending", error="")
                    status = "cancelled"
                    break
                except OrganizeError as failure:
                    reason = str(failure)
                    store.mark_failed(document["id"], reason)
                    store.update_job_document(
                        job_id, item["document_id"], status="failed", error=reason,
                        chunks_done=state["chunks_done"], chunks_total=state["chunks_total"],
                    )
                    status, error = "failed", f"《{filename}》{reason}本批其余资料没有整理，可以稍后重新发起。"
                    break
                except Exception:  # 存储等意外：如实停下，不反复请求模型
                    LOG.exception("Table description organizing failed")
                    reason = "保存整理结果时出错，请检查本机存储空间后重试。"
                    store.mark_failed(document["id"], reason)
                    store.update_job_document(job_id, item["document_id"], status="failed", error=reason)
                    status, error = "failed", f"《{filename}》{reason}"
                    break
                store.apply_organized(
                    document, result["tables"], result["notes"], result["dropped"], model,
                )
                store.update_job_document(
                    job_id, item["document_id"], status="done", tables=len(result["tables"]), dropped=result["dropped"],
                    chunks_done=result["chunks"], chunks_total=result["chunks"], error="",
                )
                done += 1
                store.update_job(job_id, done=done)
            else:
                if event.is_set():
                    status = "cancelled"
        finally:
            store.update_job(job_id, status=status, error=error, current="")
            with self._lock:
                jobs = self._running.get(owner)
                if jobs is not None:
                    jobs.discard(job_id)
                    if not jobs:
                        self._running.pop(owner, None)
                self._cancel.pop(job_id, None)
