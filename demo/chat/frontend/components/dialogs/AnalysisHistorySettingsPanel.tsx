"use client";

import { useEffect, useMemo, useState } from "react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Switch } from "@/components/ui/switch";
import { Activity, AlertTriangle, Clock3, History, Loader2, RefreshCw, ShieldCheck, Trash2, Workflow } from "lucide-react";

export interface AnalysisHistorySettings {
  enabled: boolean;
  capture_stream_progress: boolean;
  capture_prompt_preview: boolean;
  max_runs: number;
  stream_progress_chunk_interval: number;
  stream_progress_char_interval: number;
}

export interface AnalysisHistoryRunSummary {
  run_id: string;
  session_id: string;
  username?: string;
  status: string;
  started_at: string;
  updated_at?: string;
  duration_ms?: number;
  event_count?: number;
  last_stage?: string;
  last_event?: string;
  last_message?: string;
  last_problem?: string;
  stale_idle_ms?: number;
  request_summary?: {
    analysis_mode?: string;
    analysis_language?: string;
    strategy?: string;
    report_types?: string[];
    active_database_sources?: Array<{ label?: string; db_type?: string }>;
    model_provider?: { model?: string; providerType?: string; label?: string; baseUrl?: string };
  };
}

export interface AnalysisHistoryEvent {
  run_id: string;
  sequence: number;
  timestamp: string;
  elapsed_ms?: number;
  stage: string;
  event: string;
  status: string;
  message?: string;
  details?: Record<string, unknown>;
}

interface AnalysisHistoryStats {
  total: number;
  completed: number;
  failed: number;
  warning: number;
}

interface AnalysisHistorySettingsPanelProps {
  settings: AnalysisHistorySettings;
  setSettings: (updater: (prev: AnalysisHistorySettings) => AnalysisHistorySettings) => void;
  runs: AnalysisHistoryRunSummary[];
  stats: AnalysisHistoryStats;
  selectedRun: AnalysisHistoryRunSummary | null;
  events: AnalysisHistoryEvent[];
  isLoading: boolean;
  isLoadingDetail: boolean;
  isSaving: boolean;
  isDeleting?: boolean;
  onRefresh: () => void;
  onSave: () => void;
  onSelectRun: (runId: string) => void;
  onDeleteSessions: (sessionIds: string[]) => void;
}

interface AnalysisEventGroup {
  id: string;
  stage: string;
  stageLabel: string;
  roundLabel: string;
  count: number;
  status: string;
  events: AnalysisHistoryEvent[];
  firstEvent: AnalysisHistoryEvent;
  lastEvent: AnalysisHistoryEvent;
  summary: string;
}

interface RecentSessionSummary {
  sessionId: string;
  latestRun: AnalysisHistoryRunSummary;
  runs: AnalysisHistoryRunSummary[];
  startedAtMs: number;
  summary: string;
}

interface DetailRow {
  label: string;
  value: string;
}

interface FilteredEventGroup {
  group: AnalysisEventGroup;
  events: AnalysisHistoryEvent[];
}

const statusTone: Record<string, string> = {
  completed: "text-emerald-700 bg-emerald-50 border-emerald-200 dark:text-emerald-300 dark:bg-emerald-950/40 dark:border-emerald-900",
  failed: "text-rose-700 bg-rose-50 border-rose-200 dark:text-rose-300 dark:bg-rose-950/40 dark:border-rose-900",
  warning: "text-amber-700 bg-amber-50 border-amber-200 dark:text-amber-300 dark:bg-amber-950/40 dark:border-amber-900",
  running: "text-cyan-700 bg-cyan-50 border-cyan-200 dark:text-cyan-300 dark:bg-cyan-950/40 dark:border-cyan-900",
  info: "text-slate-700 bg-slate-50 border-slate-200 dark:text-slate-300 dark:bg-slate-900 dark:border-slate-800",
};

const stageLabelMap: Record<string, string> = {
  session: "会话流程",
  round: "执行轮次",
  prompt: "提示词装配",
  planner: "任务规划",
  llm: "模型推理",
  code: "代码执行",
  sql: "SQL取数",
  r: "R分析",
  report: "报告整理",
  database: "数据库处理",
  guidance: "过程指导",
  knowledge: "知识注入",
  artifact: "产物整理",
  recovery: "兜底恢复",
  export: "结果导出",
  answer: "结论输出",
};

const detailLabelMap: Record<string, string> = {
  round: "轮次",
  dataset_name: "数据集",
  row_count: "结果行数",
  rows: "结果行数",
  table_count: "表数量",
  column_count: "字段数量",
  model: "模型",
  analysis_mode: "模式",
  analysis_language: "语言",
  report_types: "报告类型",
  message_count: "消息数",
  raw_message_count: "原始消息数",
  retry_count: "重试次数",
  snapshot_file: "快照文件",
  source_label: "数据源",
  file_path: "文件路径",
  artifact_path: "产物路径",
};

const detailIgnoredKeys = new Set(["provider", "messages", "raw_messages", "prompt_preview", "full_prompt", "history", "events", "response", "result"]);
const noiseMarkers = ["stream_progress", "chunk", "token", "heartbeat", "prompt_preview", "prompt_snapshot"];

function getStageLabel(stage?: string) {
  if (!stage) return "未知阶段";
  return stageLabelMap[stage] || stage;
}

function formatDuration(durationMs?: number) {
  const value = Number(durationMs || 0);
  if (!Number.isFinite(value) || value <= 0) return "-";
  if (value < 1000) return `${value} ms`;
  const seconds = value / 1000;
  if (seconds < 60) return `${seconds.toFixed(1)} s`;
  return `${(seconds / 60).toFixed(1)} min`;
}

function formatDateTime(value?: string) {
  if (!value) return "-";
  const parsed = new Date(value);
  if (Number.isNaN(parsed.getTime())) return value;
  return parsed.toLocaleString("zh-CN", { hour12: false });
}

function parseTimestamp(value?: string) {
  if (!value) return 0;
  const parsed = new Date(value).getTime();
  return Number.isNaN(parsed) ? 0 : parsed;
}

function buildGroupSelectionKey(group: AnalysisEventGroup) {
  return `${group.id}-${group.firstEvent.sequence}`;
}

function computeGroupDurationMs(events: AnalysisHistoryEvent[]) {
  if (events.length === 0) return 0;

  const sumElapsed = events.reduce((total, event) => {
    const value = Number(event.elapsed_ms || 0);
    if (!Number.isFinite(value) || value <= 0) return total;
    return total + value;
  }, 0);

  if (sumElapsed > 0) return sumElapsed;

  const start = parseTimestamp(events[0]?.timestamp);
  const end = parseTimestamp(events[events.length - 1]?.timestamp);
  if (end > start) return end - start;
  return 0;
}

function formatDetailJson(details?: Record<string, unknown>) {
  if (!details || Object.keys(details).length === 0) return "";
  try {
    return JSON.stringify(details, null, 2);
  } catch {
    return "";
  }
}

function truncateText(value: string | undefined, maxLength: number) {
  const text = String(value || "").trim();
  if (!text) return "";
  if (text.length <= maxLength) return text;
  return `${text.slice(0, maxLength)}...`;
}

function getRoundLabel(event: AnalysisHistoryEvent) {
  const round = event.details?.round;
  if (typeof round === "number" || typeof round === "string") {
    return `第 ${String(round)} 轮`;
  }
  return "系统流程";
}

function mergeStatus(current: string, next: string) {
  const priority: Record<string, number> = {
    failed: 5,
    warning: 4,
    running: 3,
    completed: 2,
    info: 1,
  };
  return (priority[next] || 0) >= (priority[current] || 0) ? next : current;
}

function humanizeDetailLabel(key: string) {
  return detailLabelMap[key] || key.replace(/_/g, " ");
}

function summarizePrimitiveList(values: unknown[]) {
  const items = values
    .map((item) => (typeof item === "string" || typeof item === "number" || typeof item === "boolean" ? String(item) : ""))
    .filter(Boolean);
  if (items.length === 0) return "";
  return truncateText(items.slice(0, 4).join(" / "), 140);
}

function summarizeDetailValue(value: unknown): string {
  if (value == null) return "";
  if (typeof value === "string") return truncateText(value, 140);
  if (typeof value === "number" || typeof value === "boolean") return String(value);
  if (Array.isArray(value)) {
    if (value.length === 0) return "";
    return summarizePrimitiveList(value) || `${value.length} 项`;
  }
  if (typeof value === "object") {
    const entries = Object.entries(value as Record<string, unknown>);
    const scalarEntries = entries
      .filter(([, item]) => typeof item === "string" || typeof item === "number" || typeof item === "boolean")
      .map(([key, item]) => `${humanizeDetailLabel(key)}: ${item}`);
    if (scalarEntries.length > 0) {
      return truncateText(scalarEntries.slice(0, 3).join(" · "), 140);
    }
    return `${entries.length} 个字段`;
  }
  return "";
}

function isNoiseEvent(event: AnalysisHistoryEvent) {
  const markerText = `${event.stage} ${event.event}`.toLowerCase();
  return noiseMarkers.some((marker) => markerText.includes(marker));
}

function buildEventGroups(events: AnalysisHistoryEvent[]): AnalysisEventGroup[] {
  const visibleEvents = events.filter((event) => !isNoiseEvent(event));
  if (visibleEvents.length === 0) return [];

  const ordered = [...visibleEvents].sort((left, right) => left.sequence - right.sequence);
  const groups: AnalysisEventGroup[] = [];

  ordered.forEach((event) => {
    const stage = event.stage || "unknown";
    const roundLabel = getRoundLabel(event);
    const groupKey = `${stage}::${roundLabel}`;
    const previous = groups[groups.length - 1];

    if (previous && previous.id === groupKey) {
      previous.events.push(event);
      previous.count += 1;
      previous.status = mergeStatus(previous.status, event.status || "info");
      previous.summary = truncateText(event.message || previous.summary, 100) || previous.summary;
      previous.lastEvent = event;
      return;
    }

    groups.push({
      id: groupKey,
      stage,
      stageLabel: getStageLabel(stage),
      roundLabel,
      count: 1,
      status: event.status || "info",
      events: [event],
      firstEvent: event,
      lastEvent: event,
      summary: truncateText(event.message, 100) || `${getStageLabel(stage)}事件组`,
    });
  });

  return groups;
}

function buildRunMeta(run: AnalysisHistoryRunSummary) {
  const dbSources = run.request_summary?.active_database_sources || [];
  return [
    `模式 ${run.request_summary?.analysis_mode || "-"}`,
    `策略 ${run.request_summary?.strategy || "-"}`,
    `模型 ${run.request_summary?.model_provider?.model || run.request_summary?.model_provider?.label || "-"}`,
    `数据源 ${dbSources.length > 0 ? dbSources.map((item) => item.label || item.db_type).filter(Boolean).join(" / ") : "无数据库"}`,
    `报告 ${(run.request_summary?.report_types || []).join(" / ") || "-"}`,
    `语言 ${run.request_summary?.analysis_language || "-"}`,
    `Provider ${run.request_summary?.model_provider?.providerType || run.request_summary?.model_provider?.label || "-"}`,
  ];
}

function buildRecentSessions(runs: AnalysisHistoryRunSummary[]): RecentSessionSummary[] {
  if (runs.length === 0) return [];

  const ordered = [...runs].sort((left, right) => parseTimestamp(right.started_at) - parseTimestamp(left.started_at));
  const grouped = new Map<string, AnalysisHistoryRunSummary[]>();

  ordered.forEach((run) => {
    const key = run.session_id || run.run_id;
    const bucket = grouped.get(key);
    if (bucket) {
      bucket.push(run);
    } else {
      grouped.set(key, [run]);
    }
  });

  return Array.from(grouped.entries())
    .map(([sessionId, sessionRuns]) => ({
      sessionId,
      latestRun: sessionRuns[0],
      runs: sessionRuns,
      startedAtMs: parseTimestamp(sessionRuns[0].started_at),
      summary: truncateText(sessionRuns[0].last_problem || sessionRuns[0].last_message || "无额外说明", 90) || "无额外说明",
    }))
    .sort((left, right) => right.startedAtMs - left.startedAtMs)
}

function pushDetailRow(rows: DetailRow[], label: string, value: string) {
  const normalizedLabel = label.trim();
  const normalizedValue = value.trim();
  if (!normalizedLabel || !normalizedValue) return;
  if (rows.some((row) => row.label === normalizedLabel && row.value === normalizedValue)) return;
  rows.push({ label: normalizedLabel, value: normalizedValue });
}

function buildImportantDetailRows(event: AnalysisHistoryEvent): DetailRow[] {
  const details = event.details;
  if (!details || typeof details !== "object") return [];

  const rows: DetailRow[] = [];
  const detailObject = details as Record<string, unknown>;
  const provider = detailObject.provider;
  if (provider && typeof provider === "object") {
    const providerObject = provider as Record<string, unknown>;
    pushDetailRow(
      rows,
      "模型服务",
      truncateText(
        [providerObject.label, providerObject.providerType, providerObject.model]
          .map((item) => String(item || "").trim())
          .filter(Boolean)
          .join(" / "),
        140,
      ) || "",
    );
    pushDetailRow(rows, "接口地址", truncateText(String(providerObject.baseUrl || ""), 140) || "");
  }

  const activeSources = detailObject.active_database_sources;
  if (Array.isArray(activeSources)) {
    const sourceSummary = activeSources
      .map((item) => {
        if (!item || typeof item !== "object") return "";
        const source = item as Record<string, unknown>;
        return String(source.label || source.db_type || "").trim();
      })
      .filter(Boolean)
      .join(" / ");
    pushDetailRow(rows, "数据源", truncateText(sourceSummary, 140) || "");
  }

  ["round", "analysis_mode", "analysis_language", "dataset_name", "row_count", "rows", "table_count", "column_count", "message_count", "raw_message_count", "retry_count", "source_label", "snapshot_file", "file_path", "artifact_path", "report_types", "model"].forEach((key) => {
    const summary = summarizeDetailValue(detailObject[key]);
    if (summary) {
      pushDetailRow(rows, humanizeDetailLabel(key), summary);
    }
  });

  Object.entries(detailObject).forEach(([key, value]) => {
    if (detailIgnoredKeys.has(key)) return;
    if (rows.length >= 6) return;
    if (detailLabelMap[key]) return;
    const summary = summarizeDetailValue(value);
    if (summary) {
      pushDetailRow(rows, humanizeDetailLabel(key), summary);
    }
  });

  return rows.slice(0, 6);
}

export function AnalysisHistorySettingsPanel({
  settings,
  setSettings,
  runs,
  stats,
  selectedRun,
  events,
  isLoading,
  isLoadingDetail,
  isSaving,
  isDeleting,
  onRefresh,
  onSave,
  onSelectRun,
  onDeleteSessions,
}: AnalysisHistorySettingsPanelProps) {
  const [activeMoreSessionId, setActiveMoreSessionId] = useState<string | null>(null);
  const [selectedGroupKey, setSelectedGroupKey] = useState<string | null>(null);
  const [detailKeyword, setDetailKeyword] = useState("");
  const [selectedSessionIds, setSelectedSessionIds] = useState<string[]>([]);

  const recentSessions = useMemo(() => buildRecentSessions(runs), [runs]);
  const groupedEvents = useMemo(() => buildEventGroups(events), [events]);
  const visibleEventCount = useMemo(() => groupedEvents.reduce((total, group) => total + group.events.length, 0), [groupedEvents]);
  const selectedSession = useMemo(() => {
    if (!selectedRun) return recentSessions[0] || null;
    return recentSessions.find((item) => item.sessionId === (selectedRun.session_id || selectedRun.run_id)) || recentSessions[0] || null;
  }, [recentSessions, selectedRun]);
  const allSessionIds = useMemo(() => recentSessions.map((item) => item.sessionId), [recentSessions]);
  const allSessionsSelected = allSessionIds.length > 0 && selectedSessionIds.length === allSessionIds.length;

  useEffect(() => {
    if (!selectedRun && recentSessions[0]) {
      onSelectRun(recentSessions[0].latestRun.run_id);
    }
  }, [recentSessions, selectedRun, onSelectRun]);

  useEffect(() => {
    const availableSessionIds = new Set(allSessionIds);
    setSelectedSessionIds((previous) => previous.filter((sessionId) => availableSessionIds.has(sessionId)));
  }, [allSessionIds]);

  useEffect(() => {
    if (!activeMoreSessionId) return;
    if (!allSessionIds.includes(activeMoreSessionId)) {
      setActiveMoreSessionId(null);
    }
  }, [activeMoreSessionId, allSessionIds]);

  const filteredGroups = useMemo<FilteredEventGroup[]>(() => {
    const keyword = detailKeyword.trim().toLowerCase();
    const filterEvents = (eventList: AnalysisHistoryEvent[]) => eventList.filter((event) => {
      const detailJson = formatDetailJson(event.details as Record<string, unknown> | undefined);
      const haystack = [event.event, event.stage, event.status, event.message, detailJson]
        .map((item) => String(item || "").toLowerCase())
        .join("\n");
      return haystack.includes(keyword);
    });

    return groupedEvents
      .map((group) => ({
        group,
        events: keyword ? filterEvents(group.events) : group.events,
      }))
      .filter((item) => item.events.length > 0);
  }, [groupedEvents, detailKeyword]);

  const filteredEventCount = useMemo(
    () => filteredGroups.reduce((total, item) => total + item.events.length, 0),
    [filteredGroups],
  );

  useEffect(() => {
    if (filteredGroups.length === 0) {
      setSelectedGroupKey(null);
      return;
    }

    setSelectedGroupKey((previous) => {
      if (previous && filteredGroups.some((item) => buildGroupSelectionKey(item.group) === previous)) {
        return previous;
      }
      return buildGroupSelectionKey(filteredGroups[0].group);
    });
  }, [filteredGroups]);

  const currentGroupEntry = useMemo(() => {
    if (filteredGroups.length === 0) return null;
    if (!selectedGroupKey) return filteredGroups[0];
    return filteredGroups.find((item) => buildGroupSelectionKey(item.group) === selectedGroupKey) || filteredGroups[0];
  }, [filteredGroups, selectedGroupKey]);

  const currentGroup = currentGroupEntry?.group || null;
  const selectedGroupEvents = currentGroupEntry?.events || [];
  const currentGroupDurationMs = useMemo(() => computeGroupDurationMs(selectedGroupEvents), [selectedGroupEvents]);

  const toggleSessionSelection = (sessionId: string) => {
    setSelectedSessionIds((previous) => (
      previous.includes(sessionId)
        ? previous.filter((item) => item !== sessionId)
        : [...previous, sessionId]
    ));
  };

  const toggleAllSessions = () => {
    setSelectedSessionIds(allSessionsSelected ? [] : allSessionIds);
  };

  const handleDeleteSelectedSessions = () => {
    if (selectedSessionIds.length === 0) return;
    if (typeof window !== "undefined") {
      const confirmed = window.confirm(`确认删除已选中的 ${selectedSessionIds.length} 个 session 吗？对应 run 记录与明细文件会一并移除。`);
      if (!confirmed) return;
    }
    onDeleteSessions(selectedSessionIds);
  };

  return (
    <div className="flex h-full min-h-0 flex-col gap-4 overflow-hidden">
      <section className="shrink-0 overflow-hidden rounded-xl border border-slate-200 bg-white dark:border-slate-800 dark:bg-gray-950">
        <div className="flex flex-wrap items-start justify-between gap-3 border-b border-slate-200 bg-[linear-gradient(120deg,rgba(15,23,42,1),rgba(8,47,73,0.96))] px-4 py-3 text-white dark:border-slate-800">
          <div className="min-w-0">
            <div className="flex items-center gap-2 text-sm font-semibold">
              <History className="h-4 w-4" />
              分析历史与过程追踪
            </div>
            <div className="mt-1 text-xs leading-5 text-cyan-100/90">
              session 可直接多选删除；右侧保留关键阶段摘要和重要 details，非关键噪声默认收起。
            </div>
          </div>
          <div className="flex flex-wrap items-center justify-end gap-2">
            <div className="flex flex-wrap gap-2 text-[11px] text-slate-600 dark:text-slate-300">
              <span className="inline-flex items-center gap-1 rounded-full border border-slate-200 bg-slate-50 px-2.5 py-1 dark:border-slate-700 dark:bg-slate-900"><Activity className="h-3.5 w-3.5" /> 总 run {stats.total}</span>
              <span className="inline-flex items-center gap-1 rounded-full border border-emerald-200 bg-emerald-50 px-2.5 py-1 text-emerald-700 dark:border-emerald-900 dark:bg-emerald-950/30 dark:text-emerald-300"><ShieldCheck className="h-3.5 w-3.5" /> 完成 {stats.completed}</span>
              <span className="inline-flex items-center gap-1 rounded-full border border-amber-200 bg-amber-50 px-2.5 py-1 text-amber-700 dark:border-amber-900 dark:bg-amber-950/30 dark:text-amber-300"><AlertTriangle className="h-3.5 w-3.5" /> 警告 {stats.warning}</span>
              <span className="inline-flex items-center gap-1 rounded-full border border-rose-200 bg-rose-50 px-2.5 py-1 text-rose-700 dark:border-rose-900 dark:bg-rose-950/30 dark:text-rose-300"><Clock3 className="h-3.5 w-3.5" /> 失败 {stats.failed}</span>
            </div>
            <Button variant="secondary" size="sm" onClick={onRefresh} disabled={isLoading}>
              {isLoading ? <Loader2 className="mr-2 h-3.5 w-3.5 animate-spin" /> : <RefreshCw className="mr-2 h-3.5 w-3.5" />}
              刷新记录
            </Button>
            <Button size="sm" onClick={onSave} disabled={isSaving}>
              {isSaving ? <Loader2 className="mr-2 h-3.5 w-3.5 animate-spin" /> : null}
              保存设置
            </Button>
          </div>
        </div>

        <div className="space-y-3 px-4 py-3">
          <div className="grid gap-2 md:grid-cols-2 xl:grid-cols-6">
            <div className="flex h-12 items-center justify-between gap-3 rounded-lg border border-slate-200 bg-slate-50/80 px-3 dark:border-slate-800 dark:bg-slate-900/40" title="启用详细记录，保存 run 与关键事件">
              <div className="truncate text-[11px] font-semibold text-slate-900 dark:text-slate-100">启用详细记录 · 保存关键事件</div>
              <Switch checked={settings.enabled} onCheckedChange={(checked) => setSettings((prev) => ({ ...prev, enabled: Boolean(checked) }))} />
            </div>
            <div className="flex h-12 items-center justify-between gap-3 rounded-lg border border-slate-200 bg-slate-50/80 px-3 dark:border-slate-800 dark:bg-slate-900/40" title="记录流式进度，仅用于排查卡顿">
              <div className="truncate text-[11px] font-semibold text-slate-900 dark:text-slate-100">记录流式进度 · 排查卡顿</div>
              <Switch checked={settings.capture_stream_progress} onCheckedChange={(checked) => setSettings((prev) => ({ ...prev, capture_stream_progress: Boolean(checked) }))} />
            </div>
            <div className="flex h-12 items-center justify-between gap-3 rounded-lg border border-slate-200 bg-slate-50/80 px-3 dark:border-slate-800 dark:bg-slate-900/40" title="提示词预览，只在提示词排错时开启">
              <div className="truncate text-[11px] font-semibold text-slate-900 dark:text-slate-100">提示词预览 · 排错时开启</div>
              <Switch checked={settings.capture_prompt_preview} onCheckedChange={(checked) => setSettings((prev) => ({ ...prev, capture_prompt_preview: Boolean(checked) }))} />
            </div>
            <div className="flex h-12 items-center gap-2 rounded-lg border border-slate-200 bg-slate-50/80 px-3 dark:border-slate-800 dark:bg-slate-900/40">
              <Label htmlFor="analysis-history-max-runs" className="shrink-0 text-[11px] font-semibold text-slate-900 dark:text-slate-100">保留 run</Label>
              <Input id="analysis-history-max-runs" aria-label="保留 run 数量" title="保留 run 数量" className="ml-auto h-7 w-20 text-xs" type="number" min={10} value={settings.max_runs} onChange={(event) => setSettings((prev) => ({ ...prev, max_runs: Math.max(10, Number(event.target.value || prev.max_runs)) }))} />
            </div>
            <div className="flex h-12 items-center gap-2 rounded-lg border border-slate-200 bg-slate-50/80 px-3 dark:border-slate-800 dark:bg-slate-900/40">
              <Label htmlFor="analysis-history-chunk-interval" className="shrink-0 text-[11px] font-semibold text-slate-900 dark:text-slate-100">chunk 间隔</Label>
              <Input id="analysis-history-chunk-interval" aria-label="流式 chunk 间隔" title="流式 chunk 间隔" className="ml-auto h-7 w-20 text-xs" type="number" min={5} value={settings.stream_progress_chunk_interval} onChange={(event) => setSettings((prev) => ({ ...prev, stream_progress_chunk_interval: Math.max(5, Number(event.target.value || prev.stream_progress_chunk_interval)) }))} />
            </div>
            <div className="flex h-12 items-center gap-2 rounded-lg border border-slate-200 bg-slate-50/80 px-3 dark:border-slate-800 dark:bg-slate-900/40">
              <Label htmlFor="analysis-history-char-interval" className="shrink-0 text-[11px] font-semibold text-slate-900 dark:text-slate-100">字符间隔</Label>
              <Input id="analysis-history-char-interval" aria-label="流式字符间隔" title="流式字符间隔" className="ml-auto h-7 w-20 text-xs" type="number" min={200} value={settings.stream_progress_char_interval} onChange={(event) => setSettings((prev) => ({ ...prev, stream_progress_char_interval: Math.max(200, Number(event.target.value || prev.stream_progress_char_interval)) }))} />
            </div>
          </div>
        </div>
      </section>

      <section className="grid min-h-0 flex-1 gap-4 xl:grid-cols-[280px_250px_minmax(0,1fr)]">
        <div className="flex min-h-0 flex-col rounded-lg border border-slate-200 bg-white dark:border-slate-800 dark:bg-gray-950">
          <div className="flex items-center justify-between gap-3 border-b border-slate-200 px-4 py-3 dark:border-slate-800">
            <div className="text-sm font-medium text-slate-900 dark:text-slate-100">Session 列表</div>
            <div className="flex items-center gap-2">
              {recentSessions.length > 0 ? (
                <Button variant="ghost" size="sm" className="h-7 px-2 text-[11px]" onClick={toggleAllSessions}>
                  {allSessionsSelected ? "清空" : "全选"}
                </Button>
              ) : null}
              <Button
                variant="outline"
                size="sm"
                className="h-7 px-2 text-[11px] border-rose-200 text-rose-700 hover:bg-rose-50 dark:border-rose-900 dark:text-rose-300"
                onClick={handleDeleteSelectedSessions}
                disabled={selectedSessionIds.length === 0 || Boolean(isDeleting)}
              >
                {isDeleting ? <Loader2 className="mr-1 h-3.5 w-3.5 animate-spin" /> : <Trash2 className="mr-1 h-3.5 w-3.5" />}
                删除
              </Button>
              {isLoading ? <Loader2 className="h-4 w-4 animate-spin text-slate-400" /> : null}
            </div>
          </div>

          <div className="flex-1 min-h-0 space-y-2 overflow-y-auto p-2">
            {recentSessions.length === 0 ? (
              <div className="text-xs leading-6 text-slate-500 dark:text-slate-400">暂无分析历史。启用后，从下一次分析开始会持续记录关键过程。</div>
            ) : (
              recentSessions.map((session) => {
                const active = selectedSession?.sessionId === session.sessionId;
                const checked = selectedSessionIds.includes(session.sessionId);
                const run = session.latestRun;
                const sessionMeta = buildRunMeta(run);
                const completedFlag = run.status === "completed" ? "true" : "false";
                const showMore = activeMoreSessionId === session.sessionId;

                return (
                  <div
                    key={session.sessionId}
                    onClick={() => onSelectRun(run.run_id)}
                    className={`w-full cursor-pointer rounded-md border p-2 text-left transition-colors ${active ? "border-cyan-400 bg-cyan-50 dark:border-cyan-800 dark:bg-cyan-950/20" : "border-slate-200 hover:border-cyan-300 dark:border-slate-800 dark:hover:border-cyan-900"}`}
                  >
                    <div className="flex items-start gap-2">
                      <input
                        type="checkbox"
                        checked={checked}
                        onChange={() => toggleSessionSelection(session.sessionId)}
                        onClick={(event) => event.stopPropagation()}
                        className="mt-0.5 h-4 w-4 rounded border-slate-300 text-cyan-600 focus:ring-cyan-500"
                        aria-label={`选择 ${session.sessionId}`}
                      />
                      <div className="min-w-0 flex-1">
                        <div className="flex items-start justify-between gap-2">
                          <div className="min-w-0 flex-1 text-left">
                            <div className="truncate text-[11px] font-semibold text-slate-900 dark:text-slate-100" title={session.sessionId}>
                              {truncateText(session.sessionId, 34) || session.sessionId}
                            </div>
                          </div>
                          <span className={`shrink-0 rounded-full border px-1.5 py-0.5 text-[10px] ${statusTone[run.status] || statusTone.info}`}>{run.status === "waiting_input" ? "待选择任务" : run.status}</span>
                        </div>

                        <div className="mt-1 text-[10px] text-slate-500 dark:text-slate-400">时间 {formatDateTime(run.started_at)}</div>
                        <div className="mt-1 flex flex-wrap gap-1 text-[10px] text-slate-500 dark:text-slate-400">
                          <span className="rounded-full border border-slate-200 px-1.5 py-0.5 dark:border-slate-700">completed {completedFlag}</span>
                          <span className="rounded-full border border-slate-200 px-1.5 py-0.5 dark:border-slate-700">耗时 {formatDuration(run.duration_ms)}</span>
                        </div>

                        <div className="mt-1.5 flex items-center justify-between gap-2">
                          <div className="text-[10px] text-slate-500 dark:text-slate-400">{session.runs.length} 次 run</div>
                          <Button
                            type="button"
                            variant="outline"
                            size="sm"
                            className="h-6 px-1.5 text-[10px]"
                            onClick={(event) => {
                              event.stopPropagation();
                              setActiveMoreSessionId(showMore ? null : session.sessionId);
                            }}
                          >
                            更多
                          </Button>
                        </div>

                        {showMore ? (
                          <div className="mt-2 rounded-md border border-slate-200 bg-white p-2 dark:border-slate-700 dark:bg-slate-900/40" onClick={(event) => event.stopPropagation()}>
                            <div className="text-[11px] font-medium text-slate-700 dark:text-slate-200">运行元信息</div>
                            {run.username ? (
                              <div className="mt-1.5 text-[10px] text-slate-600 dark:text-slate-300">
                                发起用户：<span className="font-medium text-slate-800 dark:text-slate-100">{run.username}</span>
                              </div>
                            ) : null}
                            <div className="mt-1.5 grid gap-1 text-[10px] text-slate-500 dark:text-slate-400">
                              {sessionMeta.map((item) => (
                                <span key={item} className="truncate rounded-full border border-slate-200 bg-slate-50 px-2 py-0.5 dark:border-slate-700 dark:bg-slate-900" title={item}>
                                  {item}
                                </span>
                              ))}
                            </div>
                            <div className="mt-1.5 max-h-20 overflow-y-auto rounded-md border border-slate-200 bg-slate-50/80 px-2 py-1.5 text-[10px] leading-5 text-slate-700 dark:border-slate-700 dark:bg-slate-900/50 dark:text-slate-200">
                              {run.last_problem || run.last_message || session.summary || "暂无重要提示"}
                            </div>
                          </div>
                        ) : null}
                      </div>
                    </div>
                  </div>
                );
              })
            )}
          </div>
        </div>

        <div className="flex min-h-0 flex-col overflow-hidden rounded-lg border border-slate-200 bg-white dark:border-slate-800 dark:bg-gray-950">
          <div className="border-b border-slate-200 px-3 py-3 dark:border-slate-800">
            <div className="flex items-center gap-2 text-sm font-medium text-slate-900 dark:text-slate-100">
              <Workflow className="h-4 w-4 text-cyan-600" />
              阶段时间轴
            </div>
            <div className="mt-1 text-[11px] text-slate-500 dark:text-slate-400">按阶段紧凑浏览，快速定位耗时与异常状态。</div>
          </div>

          <div className="flex-1 min-h-0 overflow-y-auto p-2">
            {!selectedRun ? (
              <div className="flex h-full items-center justify-center px-3 text-center text-xs leading-6 text-slate-500 dark:text-slate-400">先在左侧选择一个 session。</div>
            ) : groupedEvents.length === 0 ? (
              <div className="flex h-full items-center justify-center px-3 text-center text-xs leading-6 text-slate-500 dark:text-slate-400">当前 run 没有可读的关键事件，可按需提高追踪粒度。</div>
            ) : filteredGroups.length === 0 ? (
              <div className="flex h-full items-center justify-center px-3 text-center text-xs leading-6 text-slate-500 dark:text-slate-400">没有匹配到阶段，请调整关键词。</div>
            ) : (
              <div className="relative pl-4">
                <div className="pointer-events-none absolute bottom-2 left-[7px] top-1 w-px bg-slate-200 dark:bg-slate-700" />
                <div className="space-y-2">
                  {filteredGroups.map(({ group, events: groupEvents }) => {
                    const groupKey = buildGroupSelectionKey(group);
                    const active = selectedGroupKey === groupKey;
                    const stageDurationMs = computeGroupDurationMs(groupEvents);
                    const firstVisibleEvent = groupEvents[0];

                    return (
                      <button
                        key={groupKey}
                        type="button"
                        onClick={() => setSelectedGroupKey(groupKey)}
                        className={`relative w-full rounded-md border px-2.5 py-2 pl-5 text-left transition-colors ${active ? "border-cyan-400 bg-cyan-50 dark:border-cyan-800 dark:bg-cyan-950/20" : "border-slate-200 bg-white hover:border-cyan-300 dark:border-slate-800 dark:bg-gray-950 dark:hover:border-cyan-900"}`}
                      >
                        <span className={`absolute left-[1px] top-3 h-3 w-3 rounded-full border-2 ${active ? "border-cyan-600 bg-white dark:border-cyan-400 dark:bg-slate-950" : "border-slate-400 bg-white dark:border-slate-500 dark:bg-slate-900"}`} />
                        <div className="flex items-start justify-between gap-2">
                          <div className="min-w-0">
                            <div className="truncate text-[11px] font-semibold text-slate-900 dark:text-slate-100">{group.stageLabel}</div>
                            <div className="mt-0.5 text-[10px] text-slate-500 dark:text-slate-400">{group.roundLabel} · 序号 {firstVisibleEvent.sequence}</div>
                          </div>
                          <span className={`shrink-0 rounded-full border px-1.5 py-0.5 text-[10px] ${statusTone[group.status] || statusTone.info}`}>{group.status}</span>
                        </div>
                        <div className="mt-1 flex flex-wrap gap-1 text-[10px] text-slate-500 dark:text-slate-400">
                          <span className="rounded-full border border-slate-200 px-1.5 py-0.5 dark:border-slate-700">耗时 {formatDuration(stageDurationMs)}</span>
                          <span className="rounded-full border border-slate-200 px-1.5 py-0.5 dark:border-slate-700">{groupEvents.length} 条</span>
                        </div>
                      </button>
                    );
                  })}
                </div>
              </div>
            )}
          </div>
        </div>

        <div className="flex min-h-0 flex-col overflow-hidden rounded-lg border border-slate-200 bg-white dark:border-slate-800 dark:bg-gray-950">
          <div className="border-b border-slate-200 px-4 py-3 dark:border-slate-800">
            <div className="flex flex-wrap items-start justify-between gap-3">
              <div className="min-w-0 flex-1">
                <div className="flex min-w-0 flex-wrap items-center gap-2 text-sm font-medium text-slate-900 dark:text-slate-100">
                  <Workflow className="h-4 w-4 shrink-0 text-cyan-600" />
                  <span className="min-w-0 break-all">
                    {selectedRun ? `关键阶段详情（${selectedRun.session_id}）` : "选择左侧 session 查看关键阶段详情"}
                  </span>
                  {selectedRun ? <span className={`shrink-0 rounded-full border px-2 py-0.5 text-[10px] ${statusTone[selectedRun.status] || statusTone.info}`}>{selectedRun.status}</span> : null}
                </div>
                <div className="mt-1 text-xs text-slate-500 dark:text-slate-400">
                  按关键阶段直接展示具体信息，向下滚动查看完整过程。当前显示 {filteredEventCount} / {visibleEventCount} 条关键事件。
                </div>
              </div>

              <div className="w-full shrink-0 xl:w-[240px]">
                <Input aria-label="分析历史事件过滤" title="分析历史事件过滤" value={detailKeyword} onChange={(event) => setDetailKeyword(event.target.value)} placeholder="按事件名、消息或 details 过滤" className="h-8" />
              </div>
            </div>
          </div>

          <div className="flex min-h-0 flex-1 overflow-hidden bg-slate-50/80 p-4 dark:bg-slate-950/70">
            {isLoadingDetail ? (
              <div className="flex h-full w-full items-center justify-center text-sm text-slate-500"><Loader2 className="mr-2 h-4 w-4 animate-spin" />正在加载运行明细...</div>
            ) : !selectedRun ? (
              <div className="flex h-full w-full items-center justify-center text-sm text-slate-500">请先在左侧选择一个最近 session。</div>
            ) : groupedEvents.length === 0 ? (
              <div className="flex h-full w-full items-center justify-center text-sm text-slate-500">当前 run 没有可读的关键事件。若需要排查流式细节，可开启更高粒度记录。</div>
            ) : filteredGroups.length === 0 ? (
              <div className="flex h-full w-full items-center justify-center text-sm text-slate-500">没有匹配到事件，请调整关键词。</div>
            ) : (
              <div className="flex min-h-0 w-full flex-col overflow-hidden rounded-lg border border-slate-200 bg-white dark:border-slate-800 dark:bg-gray-950">
                <div className="border-b border-slate-200 px-3 py-3 dark:border-slate-800">
                  {currentGroup ? (
                    <>
                      <div className="flex items-center justify-between gap-2">
                        <div className="text-sm font-medium text-slate-900 dark:text-slate-100">
                          {currentGroup.stageLabel}
                          {selectedGroupEvents.length > 1 ? ` · ${selectedGroupEvents.length} 条事件` : ""}
                        </div>
                        <span className={`rounded-full border px-2 py-0.5 text-[10px] ${statusTone[currentGroup.status] || statusTone.info}`}>{currentGroup.status}</span>
                      </div>
                      <div className="mt-1 text-[10px] text-slate-500 dark:text-slate-400">
                        {currentGroup.roundLabel} · 序号 {selectedGroupEvents[0]?.sequence || "-"}-{selectedGroupEvents[selectedGroupEvents.length - 1]?.sequence || "-"} · 阶段耗时 {formatDuration(currentGroupDurationMs)}
                      </div>
                    </>
                  ) : (
                    <div className="text-sm text-slate-500">请选择一个阶段</div>
                  )}
                </div>

                <div className="flex-1 space-y-3 overflow-y-scroll p-3 [scrollbar-gutter:stable]">
                  {selectedGroupEvents.length === 0 ? (
                    <div className="rounded-lg border border-dashed border-slate-300 p-4 text-sm text-slate-500 dark:border-slate-700 dark:text-slate-400">当前阶段暂无可展示事件。</div>
                  ) : (
                    selectedGroupEvents.map((event) => {
                      const detailRows = buildImportantDetailRows(event);
                      const detailJson = formatDetailJson(event.details as Record<string, unknown> | undefined);
                      return (
                        <div key={`${event.run_id}-${event.sequence}`} className="rounded-lg border border-slate-200 bg-white p-3 shadow-sm dark:border-slate-800 dark:bg-gray-950">
                          <div className="flex items-center justify-between gap-3">
                            <div className="flex min-w-0 items-center gap-2">
                              <span className="inline-flex h-6 min-w-6 items-center justify-center rounded-full bg-slate-900 px-2 text-[10px] text-white">{event.sequence}</span>
                              <span className="truncate text-xs font-medium text-slate-900 dark:text-slate-100">{event.event}</span>
                            </div>
                            <div className="flex shrink-0 items-center gap-2">
                              <span className={`rounded-full border px-2 py-0.5 text-[10px] ${statusTone[event.status] || statusTone.info}`}>{event.status}</span>
                              <span className="text-[10px] text-slate-500 dark:text-slate-400">耗时 {formatDuration(event.elapsed_ms)}</span>
                            </div>
                          </div>
                          <div className="mt-2 flex flex-wrap gap-3 text-[10px] text-slate-500 dark:text-slate-400">
                            <span>{formatDateTime(event.timestamp)}</span>
                            <span>{getRoundLabel(event)}</span>
                          </div>
                          {event.message ? <div className="mt-2 whitespace-pre-wrap text-sm leading-6 text-slate-800 dark:text-slate-200">{event.message}</div> : null}
                          {detailRows.length > 0 ? (
                            <div className="mt-3 grid gap-2 md:grid-cols-2">
                              {detailRows.map((row) => (
                                <div key={`${event.sequence}-${row.label}-${row.value}`} className="rounded-lg border border-slate-200 bg-slate-50/70 px-3 py-2 dark:border-slate-700 dark:bg-slate-900/50">
                                  <div className="text-[10px] uppercase tracking-[0.08em] text-slate-500 dark:text-slate-400">{row.label}</div>
                                  <div className="mt-1 text-[12px] leading-5 text-slate-800 dark:text-slate-200">{row.value}</div>
                                </div>
                              ))}
                            </div>
                          ) : null}
                          {detailJson ? (
                            <details className="mt-3 rounded-md border border-slate-200 bg-slate-50/70 p-2 text-[11px] dark:border-slate-700 dark:bg-slate-900/50">
                              <summary className="cursor-pointer select-none text-[11px] text-slate-600 dark:text-slate-300">查看原始 details JSON</summary>
                              <pre className="mt-2 overflow-auto rounded-md bg-slate-950 p-3 text-[11px] leading-5 text-cyan-100">{detailJson}</pre>
                            </details>
                          ) : null}
                        </div>
                      );
                    })
                  )}
                </div>
              </div>
            )}
          </div>
        </div>
      </section>
    </div>
  );
}