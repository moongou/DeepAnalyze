import { useCallback, useEffect, useState } from "react";
import { Download, RefreshCw, Square, Trash2 } from "lucide-react";
import { api, errorMessage, fileUrl } from "../lib/api";
import { formatBytes, formatDuration, formatTime, statusLabel, statusTone } from "../lib/format";
import type { RunBrief, RunEvent, RunResult, RunStatus } from "../lib/types";
import { Badge, Button, Card, EmptyState, Notice, PageHeader } from "../components/ui";
import { Markdown } from "../components/Markdown";

/** 按游标读完一次运行的全部事件：单页有条数上限，长分析的过程会超过一页。 */
async function loadAllEvents(runId: string): Promise<RunEvent[]> {
  const collected: RunEvent[] = [];
  let cursor = 0;
  for (let page = 0; page < 100; page += 1) {
    const resp = await api.get<{ events: RunEvent[]; seq: number; latest: number }>(
      `/runs/${encodeURIComponent(runId)}/events?after=${cursor}&limit=5000`,
    );
    const events = resp.events ?? [];
    collected.push(...events);
    if (events.length === 0 || resp.seq >= resp.latest) break;
    cursor = resp.seq;
  }
  return collected;
}

export function RunsView({
  initialRunId,
  onClearInitial,
}: {
  initialRunId?: string;
  onClearInitial?: () => void;
}) {
  const [runs, setRuns] = useState<RunBrief[]>([]);
  const [selectedId, setSelectedId] = useState(initialRunId ?? "");
  const [status, setStatus] = useState<RunStatus | null>(null);
  const [result, setResult] = useState<RunResult | null>(null);
  const [events, setEvents] = useState<RunEvent[]>([]);
  const [viewMode, setViewMode] = useState<"report" | "answer" | "stream">("report");
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  const loadList = useCallback(async () => {
    setLoading(true);
    setError("");
    try {
      const resp = await api.get<{ runs: RunBrief[] }>("/runs?limit=50");
      setRuns(resp.runs ?? []);
      setSelectedId((prev) => prev || resp.runs?.[0]?.run_id || "");
    } catch (err) {
      setError(errorMessage(err));
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void loadList();
  }, [loadList]);

  useEffect(() => {
    if (initialRunId) {
      setSelectedId(initialRunId);
      onClearInitial?.();
    }
  }, [initialRunId, onClearInitial]);

  const loadDetail = useCallback(async (runId: string) => {
    if (!runId) {
      setStatus(null);
      setResult(null);
      setEvents([]);
      return;
    }
    setError("");
    try {
      const [s, ev] = await Promise.all([
        api.get<RunStatus>(`/runs/${encodeURIComponent(runId)}`),
        loadAllEvents(runId),
      ]);
      setStatus(s);
      setEvents(ev);
      if (s.status === "completed" || s.status === "failed" || s.status === "cancelled") {
        const res = await api.get<RunResult>(`/runs/${encodeURIComponent(runId)}/result`);
        setResult(res);
      } else {
        setResult(null);
      }
    } catch (err) {
      setError(errorMessage(err));
    }
  }, []);

  useEffect(() => {
    void loadDetail(selectedId);
  }, [selectedId, loadDetail]);

  async function handleCancel(runId: string) {
    setBusy(true);
    setError("");
    try {
      await api.post(`/runs/${encodeURIComponent(runId)}/cancel`);
      await Promise.all([loadList(), loadDetail(runId)]);
    } catch (err) {
      setError(errorMessage(err));
    } finally {
      setBusy(false);
    }
  }

  async function handleDelete(runId: string) {
    if (!window.confirm("确定删除该条运行记录吗？（工作区原文件不受影响）")) return;
    setBusy(true);
    setError("");
    try {
      await api.delete(`/runs/${encodeURIComponent(runId)}`);
      if (selectedId === runId) setSelectedId("");
      await loadList();
    } catch (err) {
      setError(errorMessage(err));
    } finally {
      setBusy(false);
    }
  }

  const streamText = events
    .filter((ev) => ev.type === "delta" && ev.text)
    .map((ev) => ev.text)
    .join("");

  return (
    <div className="space-y-5">
      <PageHeader
        title="分析运行记录"
        description="查看经由 MCP 发起的历史分析、实时进度、完整报告与下载产物文件。"
        actions={
          <Button
            size="sm"
            onClick={() => {
              void loadList();
              if (selectedId) void loadDetail(selectedId);
            }}
            disabled={loading}
          >
            <RefreshCw className={`h-3.5 w-3.5 ${loading ? "animate-spin" : ""}`} />
            刷新
          </Button>
        }
      />

      {error ? <Notice tone="error">{error}</Notice> : null}

      <div className="grid gap-4 lg:grid-cols-12">
        <div className="lg:col-span-4">
          <Card title={`记录列表（${runs.length}）`}>
            {runs.length === 0 ? (
              <EmptyState text="暂无分析运行记录。" />
            ) : (
              <div className="max-h-[680px] overflow-y-auto scroll-thin space-y-2">
                {runs.map((item) => (
                  <button
                    key={item.run_id}
                    type="button"
                    onClick={() => setSelectedId(item.run_id)}
                    className={`w-full rounded-md border p-2.5 text-left text-xs transition-colors cursor-pointer ${
                      selectedId === item.run_id ? "border-foreground bg-secondary" : "bg-background hover:bg-secondary/50"
                    }`}
                  >
                    <div className="flex items-center justify-between gap-2">
                      <span className="font-mono font-medium">{item.run_id}</span>
                      <Badge tone={statusTone(item.status)}>{statusLabel(item.status)}</Badge>
                    </div>
                    <div className="mt-1.5 line-clamp-2 text-foreground">{item.question}</div>
                    <div className="mt-1.5 flex items-center justify-between text-[11px] text-muted-foreground">
                      <span>{formatTime(item.created_at)}</span>
                      <span>产物 {item.artifacts}</span>
                    </div>
                  </button>
                ))}
              </div>
            )}
          </Card>
        </div>

        <div className="lg:col-span-8 space-y-4">
          {!status ? (
            <Card>
              <EmptyState text="从左侧选择一条运行记录查看详情与报告。" />
            </Card>
          ) : (
            <>
              <Card
                title={`运行详情：${status.run_id}`}
                description={`会话：${status.session_id} · 阶段：${status.phase} · 耗时：${formatDuration(status.elapsed_seconds)}`}
                actions={
                  <div className="flex gap-2">
                    {status.status === "running" || status.status === "queued" ? (
                      <Button size="sm" variant="danger" onClick={() => void handleCancel(status.run_id)} disabled={busy}>
                        <Square className="h-3.5 w-3.5" />
                        取消运行
                      </Button>
                    ) : (
                      <Button size="sm" variant="ghost" onClick={() => void handleDelete(status.run_id)} disabled={busy}>
                        <Trash2 className="h-3.5 w-3.5 text-destructive" />
                        删除记录
                      </Button>
                    )}
                  </div>
                }
              >
                <div className="space-y-2 text-xs">
                  <div className="flex flex-wrap items-center gap-2">
                    <Badge tone={statusTone(status.status)}>{statusLabel(status.status)}</Badge>
                    {status.tasks ? (
                      <Badge>
                        任务 {status.tasks.completed}/{status.tasks.total}
                        {status.tasks.active_task ? ` · ${status.tasks.active_task}` : ""}
                      </Badge>
                    ) : null}
                    <span className="text-muted-foreground">事件 {status.events}</span>
                  </div>
                  <div className="rounded-md border bg-background p-2.5 whitespace-pre-wrap">{status.question}</div>
                  {status.error ? <Notice tone="error">{status.error.message}</Notice> : null}
                  {/* 流程走完但一个任务都没登记：模型的任务计划没有通过应用校验，实际没有执行分析。 */}
                  {status.status === "completed" && !status.tasks?.total ? (
                    <Notice tone="warn">{status.hint}</Notice>
                  ) : null}
                </div>
              </Card>

              {result && result.artifacts.length > 0 ? (
                <Card title={`生成产物（${result.artifacts.length}）`}>
                  <div className="grid gap-2 sm:grid-cols-2">
                    {result.artifacts.map((art) => (
                      <div
                        key={art.path}
                        className="flex items-center justify-between gap-2 rounded-md border bg-background px-3 py-2 text-xs"
                      >
                        <div className="min-w-0">
                          <div className="truncate font-medium" title={art.name}>
                            {art.name}
                          </div>
                          <div className="text-[11px] text-muted-foreground">
                            {art.format} · {formatBytes(art.bytes)}
                          </div>
                        </div>
                        <a
                          href={fileUrl(art.path, true)}
                          className="inline-flex h-7 shrink-0 items-center gap-1 rounded border bg-secondary px-2 text-xs hover:opacity-90"
                        >
                          <Download className="h-3.5 w-3.5" />
                          下载
                        </a>
                      </div>
                    ))}
                  </div>
                </Card>
              ) : null}

              <Card
                title="分析内容"
                actions={
                  <div className="flex gap-1.5">
                    <Button size="sm" variant={viewMode === "report" ? "primary" : "secondary"} onClick={() => setViewMode("report")}>
                      正式报告
                    </Button>
                    <Button size="sm" variant={viewMode === "answer" ? "primary" : "secondary"} onClick={() => setViewMode("answer")}>
                      最终答复
                    </Button>
                    <Button size="sm" variant={viewMode === "stream" ? "primary" : "secondary"} onClick={() => setViewMode("stream")}>
                      原始过程流
                    </Button>
                  </div>
                }
              >
                {viewMode === "report" ? (
                  result?.report_md ? (
                    <Markdown content={result.report_md} />
                  ) : (
                    <EmptyState text="本次运行没有生成独立的 Markdown 报告，请切换到“最终答复”查看。" />
                  )
                ) : viewMode === "answer" ? (
                  result?.answer_md ? (
                    <Markdown content={result.answer_md} />
                  ) : (
                    <EmptyState text="尚未产生最终答复。" />
                  )
                ) : (
                  <pre className="max-h-[540px] overflow-auto scroll-thin whitespace-pre-wrap break-words rounded-md border bg-background p-3 font-mono text-xs leading-5">
                    {streamText || status.output_tail || "暂无过程输出。"}
                  </pre>
                )}
              </Card>
            </>
          )}
        </div>
      </div>
    </div>
  );
}
