"use client";

import { useEffect, useMemo, useRef, useState } from "react";
import { Download, RefreshCw, Save, Search, Trash2, Upload } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { getStoredAuthToken } from "@/lib/auth";
import { API_URLS } from "@/lib/config";
import { isSuperUserUsername } from "@/lib/userRoles";

interface LoginActivityRecord {
  activity_timeline?: Array<{
    bucket: string;
    label: string;
    successful_login_count: number;
    failed_login_count: number;
    analysis_run_count: number;
    total_activity: number;
  }>;
  username: string;
  is_superuser: boolean;
  successful_login_count: number;
  failed_login_count: number;
  last_login_at: string;
  last_attempt_at: string;
  last_ip: string;
  last_user_agent: string;
  project_count: number;
  last_project_at: string;
  analysis_run_count: number;
  last_analysis_at: string;
  recent_activity_at: string;
}

interface LoginActivitySummary {
  total_users: number;
  active_users_last_7_days: number;
  total_successful_logins: number;
  total_failed_logins: number;
}

interface ConfigSnapshotSummary {
  id: string;
  name: string;
  created_at: string;
  updated_at: string;
  file_count: number;
  paths: string[];
}

type SortKey =
  | "username"
  | "successful_login_count"
  | "failed_login_count"
  | "last_login_at"
  | "project_count"
  | "analysis_run_count"
  | "recent_activity_at";

function formatDateTime(value: string): string {
  if (!value) {
    return "-";
  }
  const parsed = new Date(value);
  if (Number.isNaN(parsed.getTime())) {
    return value;
  }
  return parsed.toLocaleString("zh-CN", { hour12: false });
}

function escapeCsvValue(value: unknown): string {
  const text = String(value ?? "");
  if (!text.includes(",") && !text.includes("\n") && !text.includes('"')) {
    return text;
  }
  return `"${text.replace(/"/g, '""')}"`;
}

function formatTimelineBucketDate(bucket: string): string {
  if (!bucket) {
    return "-";
  }
  const parsed = new Date(`${bucket}T00:00:00`);
  if (Number.isNaN(parsed.getTime())) {
    return bucket;
  }
  return parsed.toLocaleDateString("zh-CN", {
    year: "numeric",
    month: "2-digit",
    day: "2-digit",
  });
}

function getTimelineTickStep(total: number): number {
  if (total <= 10) {
    return 1;
  }
  return Math.max(1, Math.ceil(total / 7));
}

interface UserLoginActivityPanelProps {
  currentUser: string | null;
  configSnapshots: ConfigSnapshotSummary[];
  isLoadingConfigSnapshots: boolean;
  isSavingConfigSnapshot: boolean;
  loadingConfigSnapshotId: string | null;
  deletingConfigSnapshotId: string | null;
  onRefreshConfigSnapshots: () => void;
  onSaveConfigSnapshot: (name?: string) => void;
  onLoadConfigSnapshot: (snapshotId: string) => void;
  onDeleteConfigSnapshot: (snapshotId: string) => void;
}

export function UserLoginActivityPanel({
  currentUser,
  configSnapshots,
  isLoadingConfigSnapshots,
  isSavingConfigSnapshot,
  loadingConfigSnapshotId,
  deletingConfigSnapshotId,
  onRefreshConfigSnapshots,
  onSaveConfigSnapshot,
  onLoadConfigSnapshot,
  onDeleteConfigSnapshot,
}: UserLoginActivityPanelProps) {
  const isSuperUser = isSuperUserUsername(currentUser);
  const [records, setRecords] = useState<LoginActivityRecord[]>([]);
  const [summary, setSummary] = useState<LoginActivitySummary>({
    total_users: 0,
    active_users_last_7_days: 0,
    total_successful_logins: 0,
    total_failed_logins: 0,
  });
  const [search, setSearch] = useState("");
  const [sortKey, setSortKey] = useState<SortKey>("recent_activity_at");
  const [sortDirection, setSortDirection] = useState<"asc" | "desc">("desc");
  const [isLoading, setIsLoading] = useState(false);
  const [error, setError] = useState("");
  const [reloadToken, setReloadToken] = useState(0);
  const [snapshotName, setSnapshotName] = useState("");
  const [selectedUsername, setSelectedUsername] = useState("");
  const [activityMonths, setActivityMonths] = useState<1 | 2 | 3>(1);
  const [hoveredTimelineIndex, setHoveredTimelineIndex] = useState<number | null>(null);
  const [isExportingConfig, setIsExportingConfig] = useState(false);
  const [isImportingConfig, setIsImportingConfig] = useState(false);
  const importFileRef = useRef<HTMLInputElement | null>(null);

  const handleExportConfig = async () => {
    const authToken = getStoredAuthToken();
    if (!authToken) {
      window.alert("登录凭证不存在，请重新登录后再导出配置");
      return;
    }
    setIsExportingConfig(true);
    try {
      const response = await fetch(API_URLS.CONFIG_EXPORT, {
        cache: "no-store",
        headers: { Authorization: `Bearer ${authToken}` },
      });
      if (!response.ok) {
        throw new Error(`导出失败（HTTP ${response.status}）`);
      }
      const payload = await response.json();
      const blob = new Blob([JSON.stringify(payload, null, 2)], { type: "application/json" });
      const url = URL.createObjectURL(blob);
      const link = document.createElement("a");
      link.href = url;
      link.download = `deepanalyze-config-${new Date().toISOString().slice(0, 10)}.json`;
      document.body.appendChild(link);
      link.click();
      document.body.removeChild(link);
      URL.revokeObjectURL(url);
    } catch (exportError) {
      window.alert(exportError instanceof Error ? exportError.message : "导出失败");
    } finally {
      setIsExportingConfig(false);
    }
  };

  const handleImportConfigFile = async (event: React.ChangeEvent<HTMLInputElement>) => {
    const file = event.target.files?.[0];
    event.target.value = "";
    if (!file) {
      return;
    }
    const authToken = getStoredAuthToken();
    if (!authToken) {
      window.alert("登录凭证不存在，请重新登录后再导入配置");
      return;
    }
    setIsImportingConfig(true);
    try {
      const text = await file.text();
      let parsed: unknown;
      try {
        parsed = JSON.parse(text);
      } catch {
        throw new Error("所选文件不是有效的 JSON");
      }
      const response = await fetch(API_URLS.CONFIG_IMPORT, {
        method: "POST",
        cache: "no-store",
        headers: {
          Authorization: `Bearer ${authToken}`,
          "Content-Type": "application/json",
        },
        body: JSON.stringify(parsed),
      });
      const data = await response.json().catch(() => ({}));
      if (!response.ok) {
        throw new Error(data.detail || `导入失败（HTTP ${response.status}）`);
      }
      const restored = Array.isArray(data.restored) ? data.restored : [];
      window.alert(`已从本地文件恢复 ${restored.length} 项配置。`);
      onRefreshConfigSnapshots();
    } catch (importError) {
      window.alert(importError instanceof Error ? importError.message : "导入失败");
    } finally {
      setIsImportingConfig(false);
    }
  };

  useEffect(() => {
    if (!isSuperUser || !currentUser) {
      setRecords([]);
      setError("");
      return;
    }

    let cancelled = false;
    const loadRecords = async () => {
      setIsLoading(true);
      setError("");
      try {
        const authToken = getStoredAuthToken();
        if (!authToken) {
          throw new Error("登录凭证不存在，请重新登录后再查看登录管理");
        }
        const response = await fetch(`${API_URLS.ADMIN_LOGIN_ACTIVITY}?months=${activityMonths}`, {
          cache: "no-store",
          headers: {
            Authorization: `Bearer ${authToken}`,
          },
        });
        const data = await response.json().catch(() => ({}));
        if (!response.ok) {
          throw new Error(data.detail || "加载登录管理失败");
        }
        if (!cancelled) {
          setRecords(Array.isArray(data.records) ? data.records : []);
          setSummary({
            total_users: Number(data.summary?.total_users || 0),
            active_users_last_7_days: Number(data.summary?.active_users_last_7_days || 0),
            total_successful_logins: Number(data.summary?.total_successful_logins || 0),
            total_failed_logins: Number(data.summary?.total_failed_logins || 0),
          });
        }
      } catch (loadError) {
        if (!cancelled) {
          setError(loadError instanceof Error ? loadError.message : "加载登录管理失败");
        }
      } finally {
        if (!cancelled) {
          setIsLoading(false);
        }
      }
    };

    void loadRecords();
    return () => {
      cancelled = true;
    };
  }, [activityMonths, currentUser, isSuperUser, reloadToken]);

  const filteredRecords = useMemo(() => {
    const keyword = search.trim().toLowerCase();
    const base = keyword
      ? records.filter((record) => {
          const fields = [record.username, record.last_ip, record.last_user_agent];
          return fields.some((field) => String(field || "").toLowerCase().includes(keyword));
        })
      : records;

    const sorted = [...base].sort((left, right) => {
      const direction = sortDirection === "asc" ? 1 : -1;
      if (sortKey === "username") {
        return left.username.localeCompare(right.username, "zh-CN") * direction;
      }
      if (sortKey === "successful_login_count" || sortKey === "failed_login_count" || sortKey === "project_count" || sortKey === "analysis_run_count") {
        return ((left[sortKey] as number) - (right[sortKey] as number)) * direction;
      }
      const leftTs = left[sortKey] ? new Date(left[sortKey]).getTime() : 0;
      const rightTs = right[sortKey] ? new Date(right[sortKey]).getTime() : 0;
      return (leftTs - rightTs) * direction;
    });
    return sorted;
  }, [records, search, sortDirection, sortKey]);

  useEffect(() => {
    if (filteredRecords.length === 0) {
      if (selectedUsername) {
        setSelectedUsername("");
      }
      return;
    }
    if (!filteredRecords.some((record) => record.username === selectedUsername)) {
      setSelectedUsername(filteredRecords[0].username);
    }
  }, [filteredRecords, selectedUsername]);

  const selectedRecord = useMemo(() => {
    if (!selectedUsername) {
      return filteredRecords[0] || null;
    }
    return filteredRecords.find((record) => record.username === selectedUsername) || filteredRecords[0] || null;
  }, [filteredRecords, selectedUsername]);

  const selectedTimeline = selectedRecord?.activity_timeline || [];
  const hasTimelineActivity = useMemo(
    () => selectedTimeline.some((item) => Number(item.total_activity || 0) > 0),
    [selectedTimeline],
  );
  const timelineMax = useMemo(() => {
    const values = selectedTimeline.flatMap((item) => [
      Number(item.successful_login_count || 0),
      Number(item.failed_login_count || 0),
      Number(item.analysis_run_count || 0),
    ]);
    return Math.max(1, ...values);
  }, [selectedTimeline]);
  const yAxisTicks = useMemo(() => {
    const maxValue = Math.max(1, timelineMax);
    return Array.from({ length: 5 }, (_item, index) => Math.round((maxValue / 4) * (4 - index)));
  }, [timelineMax]);
  const timelineTickStep = useMemo(() => getTimelineTickStep(selectedTimeline.length), [selectedTimeline.length]);
  const timelineChartWidth = useMemo(() => Math.max(720, selectedTimeline.length * 18), [selectedTimeline.length]);
  const hoveredTimelineItem = hoveredTimelineIndex !== null ? selectedTimeline[hoveredTimelineIndex] || null : null;

  useEffect(() => {
    setHoveredTimelineIndex(null);
  }, [activityMonths, selectedUsername, selectedTimeline.length]);

  const handleSort = (nextKey: SortKey) => {
    if (sortKey === nextKey) {
      setSortDirection((current) => (current === "asc" ? "desc" : "asc"));
      return;
    }
    setSortKey(nextKey);
    setSortDirection(nextKey === "username" ? "asc" : "desc");
  };

  const exportCsv = () => {
    const rows = [
      ["用户名", "角色", "成功登录次数", "失败登录次数", "最近成功登录", "最近登录尝试", "最后登录 IP", "项目数", "分析次数", "最近活动", "最后终端信息"],
      ...filteredRecords.map((record) => [
        record.username,
        record.is_superuser ? "超级管理员" : "普通用户",
        record.successful_login_count,
        record.failed_login_count,
        record.last_login_at,
        record.last_attempt_at,
        record.last_ip,
        record.project_count,
        record.analysis_run_count,
        record.recent_activity_at,
        record.last_user_agent,
      ]),
    ];
    const csv = rows
      .map((row) => row.map((cell) => escapeCsvValue(cell)).join(","))
      .join("\n");
    const blob = new Blob([`\ufeff${csv}`], { type: "text/csv;charset=utf-8;" });
    const url = window.URL.createObjectURL(blob);
    const link = document.createElement("a");
    link.href = url;
    link.download = `login-activity-${new Date().toISOString().slice(0, 19).replace(/[:T]/g, "-")}.csv`;
    link.click();
    window.URL.revokeObjectURL(url);
  };

  if (!isSuperUser) {
    return (
      <div className="rounded-lg border border-dashed p-6 text-sm text-gray-500 dark:text-gray-400">
        仅超级管理员可查看登录管理。
      </div>
    );
  }

  return (
    <section className="space-y-4">
      <div className="grid grid-cols-4 gap-4">
        <div className="rounded-lg border bg-white p-4 dark:bg-gray-950">
          <div className="text-xs text-gray-500 dark:text-gray-400">用户总数</div>
          <div className="mt-2 text-2xl font-semibold">{summary.total_users}</div>
        </div>
        <div className="rounded-lg border bg-white p-4 dark:bg-gray-950">
          <div className="text-xs text-gray-500 dark:text-gray-400">近 7 天活跃</div>
          <div className="mt-2 text-2xl font-semibold">{summary.active_users_last_7_days}</div>
        </div>
        <div className="rounded-lg border bg-white p-4 dark:bg-gray-950">
          <div className="text-xs text-gray-500 dark:text-gray-400">成功登录总数</div>
          <div className="mt-2 text-2xl font-semibold text-emerald-600 dark:text-emerald-400">{summary.total_successful_logins}</div>
        </div>
        <div className="rounded-lg border bg-white p-4 dark:bg-gray-950">
          <div className="text-xs text-gray-500 dark:text-gray-400">失败登录总数</div>
          <div className="mt-2 text-2xl font-semibold text-rose-600 dark:text-rose-400">{summary.total_failed_logins}</div>
        </div>
      </div>

      <div className="grid gap-4 xl:grid-cols-[minmax(0,1.45fr)_minmax(320px,0.9fr)]">
        <div className="rounded-lg border bg-white p-4 dark:bg-gray-950 space-y-4">
          <div className="flex items-center justify-between gap-3">
            <div>
              <div className="text-sm font-medium">登录管理</div>
              <div className="text-xs text-gray-500 dark:text-gray-400">支持查询、排序和导出，包含登录次数、最近时间、项目与分析使用情况。</div>
            </div>
            <div className="flex items-center gap-2">
              <Button variant="outline" size="sm" onClick={() => setReloadToken((value) => value + 1)} disabled={isLoading}>
                {isLoading ? <RefreshCw className="mr-2 h-4 w-4 animate-spin" /> : <RefreshCw className="mr-2 h-4 w-4" />}
                刷新
              </Button>
              <Button variant="outline" size="sm" onClick={exportCsv} disabled={filteredRecords.length === 0}>
                <Download className="mr-2 h-4 w-4" />
                导出 CSV
              </Button>
            </div>
          </div>

          <div className="flex items-center gap-2">
            <div className="relative flex-1">
              <Search className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-gray-400" />
              <Input
                value={search}
                onChange={(event) => setSearch(event.target.value)}
                placeholder="按用户名、IP 或终端信息搜索"
                className="pl-9"
              />
            </div>
            <div className="text-xs text-gray-500 dark:text-gray-400">当前 {filteredRecords.length} / {records.length} 条</div>
          </div>

          {error ? (
            <div className="rounded-md border border-rose-200 bg-rose-50 px-3 py-2 text-sm text-rose-700 dark:border-rose-500/40 dark:bg-rose-500/10 dark:text-rose-200">
              {error}
            </div>
          ) : null}

          <div className="rounded-lg border overflow-hidden">
            <Table>
              <TableHeader>
                <TableRow>
                  <TableHead><button className="font-medium" onClick={() => handleSort("username")}>用户名</button></TableHead>
                  <TableHead>角色</TableHead>
                  <TableHead><button className="font-medium" onClick={() => handleSort("successful_login_count")}>成功登录</button></TableHead>
                  <TableHead><button className="font-medium" onClick={() => handleSort("failed_login_count")}>失败登录</button></TableHead>
                  <TableHead><button className="font-medium" onClick={() => handleSort("last_login_at")}>最近成功登录</button></TableHead>
                  <TableHead><button className="font-medium" onClick={() => handleSort("project_count")}>项目数</button></TableHead>
                  <TableHead><button className="font-medium" onClick={() => handleSort("analysis_run_count")}>分析次数</button></TableHead>
                  <TableHead><button className="font-medium" onClick={() => handleSort("recent_activity_at")}>最近活动</button></TableHead>
                  <TableHead>最后登录 IP</TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {filteredRecords.length > 0 ? (
                  filteredRecords.map((record) => (
                    <TableRow
                      key={record.username}
                      className={`cursor-pointer ${selectedRecord?.username === record.username ? "bg-cyan-50/70 dark:bg-cyan-950/20" : ""}`}
                      onClick={() => setSelectedUsername(record.username)}
                    >
                      <TableCell className="font-medium">{record.username}</TableCell>
                      <TableCell>
                        <span className={`rounded-full px-2 py-1 text-xs ${record.is_superuser ? "bg-amber-100 text-amber-700 dark:bg-amber-500/15 dark:text-amber-200" : "bg-slate-100 text-slate-700 dark:bg-slate-800 dark:text-slate-200"}`}>
                          {record.is_superuser ? "超级管理员" : "普通用户"}
                        </span>
                      </TableCell>
                      <TableCell>{record.successful_login_count}</TableCell>
                      <TableCell>{record.failed_login_count}</TableCell>
                      <TableCell>{formatDateTime(record.last_login_at)}</TableCell>
                      <TableCell>{record.project_count}</TableCell>
                      <TableCell>{record.analysis_run_count}</TableCell>
                      <TableCell>{formatDateTime(record.recent_activity_at)}</TableCell>
                      <TableCell title={record.last_user_agent || "-"}>{record.last_ip || "-"}</TableCell>
                    </TableRow>
                  ))
                ) : (
                  <TableRow>
                    <TableCell colSpan={9} className="py-8 text-center text-sm text-gray-500 dark:text-gray-400">
                      {isLoading ? "正在加载登录记录..." : "暂无匹配的登录记录"}
                    </TableCell>
                  </TableRow>
                )}
              </TableBody>
            </Table>
          </div>

          <div className="rounded-lg border bg-slate-50/70 p-4 dark:bg-slate-900/30">
            <div className="flex flex-wrap items-start justify-between gap-3">
              <div>
                <div className="text-sm font-medium">用户活动趋势</div>
                <div className="text-xs text-gray-500 dark:text-gray-400">
                  选中上方某位用户后，查看其近 {activityMonths} 个月登录与分析活跃变化。
                </div>
              </div>
              {selectedRecord ? (
                <div className="flex flex-wrap items-center justify-end gap-2 text-[11px]">
                  <div className="flex rounded-full border border-slate-200 bg-white p-0.5 dark:border-slate-800 dark:bg-gray-950">
                    {[1, 2, 3].map((months) => (
                      <button
                        key={months}
                        type="button"
                        onClick={() => setActivityMonths(months as 1 | 2 | 3)}
                        className={`rounded-full px-2.5 py-1 transition ${activityMonths === months ? "bg-orange-600 text-white shadow-sm" : "text-slate-500 hover:bg-slate-50 dark:text-slate-300 dark:hover:bg-slate-900"}`}
                      >
                        {months}个月
                      </button>
                    ))}
                  </div>
                  <span className="rounded-full border border-orange-200 bg-orange-50 px-2.5 py-1 text-orange-700 dark:border-orange-900 dark:bg-orange-950/30 dark:text-orange-300">成功登录 {selectedRecord.successful_login_count}</span>
                  <span className="rounded-full border border-rose-200 bg-rose-50 px-2.5 py-1 text-rose-700 dark:border-rose-900 dark:bg-rose-950/30 dark:text-rose-300">失败尝试 {selectedRecord.failed_login_count}</span>
                  <span className="rounded-full border border-indigo-200 bg-indigo-50 px-2.5 py-1 text-indigo-700 dark:border-indigo-900 dark:bg-indigo-950/30 dark:text-indigo-300">分析运行 {selectedRecord.analysis_run_count}</span>
                </div>
              ) : null}
            </div>

            {!selectedRecord ? (
              <div className="mt-4 rounded-lg border border-dashed p-4 text-sm text-gray-500 dark:text-gray-400">暂无可展示的用户活动。</div>
            ) : (
              <div className="mt-4 space-y-3">
                <div className="text-sm font-medium text-slate-900 dark:text-slate-100">{selectedRecord.username}</div>
                <div className="flex flex-wrap items-center gap-3 text-[11px] text-slate-500 dark:text-slate-400">
                  <span className="inline-flex items-center gap-1"><span className="h-2.5 w-2.5 rounded-full bg-orange-500" />成功登录</span>
                  <span className="inline-flex items-center gap-1"><span className="h-2.5 w-2.5 rounded-full bg-rose-500" />失败尝试</span>
                  <span className="inline-flex items-center gap-1"><span className="h-2.5 w-2.5 rounded-full bg-indigo-500" />分析运行</span>
                </div>
                <div className="rounded-xl border bg-white px-3 py-4 dark:bg-gray-950">
                  {hasTimelineActivity ? (
                    <div className="grid grid-cols-[44px_minmax(0,1fr)] gap-2">
                      <div className="flex h-44 flex-col justify-between py-8 pr-1 text-right text-[10px] tabular-nums text-slate-400 dark:text-slate-500">
                        {yAxisTicks.map((tick, index) => <span key={`${tick}-${index}`}>{tick}</span>)}
                      </div>
                      <div className="min-w-0 overflow-x-auto pb-1">
                        <div
                          className="relative min-w-max rounded-xl bg-[linear-gradient(180deg,rgba(148,163,184,0.12)_0,rgba(148,163,184,0.06)_1px,transparent_1px,transparent_25%)] px-2 pb-1 pt-8 dark:bg-[linear-gradient(180deg,rgba(71,85,105,0.38)_0,rgba(71,85,105,0.22)_1px,transparent_1px,transparent_25%)]"
                          style={{ width: `${timelineChartWidth}px` }}
                          onMouseLeave={() => setHoveredTimelineIndex(null)}
                        >
                          {hoveredTimelineItem ? (
                            <div
                              className="pointer-events-none absolute inset-y-0 z-10"
                              style={{
                                left: `${(((hoveredTimelineIndex ?? 0) + 0.5) / Math.max(selectedTimeline.length, 1)) * 100}%`,
                                transform: "translateX(-50%)",
                              }}
                            >
                              <div className="absolute left-1/2 top-0 -translate-x-1/2 whitespace-nowrap rounded-full bg-slate-950 px-2.5 py-1 text-[10px] font-medium text-white shadow-lg dark:bg-slate-100 dark:text-slate-900">
                                {formatTimelineBucketDate(hoveredTimelineItem.bucket)}
                              </div>
                              <div className="absolute bottom-6 left-1/2 top-7 -translate-x-1/2 border-l border-dashed border-slate-400/80 dark:border-slate-500/90" />
                            </div>
                          ) : null}
                          <div className="grid h-44 items-end gap-1.5" style={{ gridTemplateColumns: `repeat(${selectedTimeline.length}, minmax(0, 1fr))` }}>
                            {selectedTimeline.map((item, index) => {
                              const successHeight = Number(item.successful_login_count || 0) > 0 ? Math.max((Number(item.successful_login_count || 0) / timelineMax) * 124, 8) : 0;
                              const failedHeight = Number(item.failed_login_count || 0) > 0 ? Math.max((Number(item.failed_login_count || 0) / timelineMax) * 124, 8) : 0;
                              const analysisHeight = Number(item.analysis_run_count || 0) > 0 ? Math.max((Number(item.analysis_run_count || 0) / timelineMax) * 124, 8) : 0;
                              const showTick = index === 0 || index === selectedTimeline.length - 1 || index % timelineTickStep === 0;
                              const isHovered = hoveredTimelineIndex === index;
                              return (
                                <button
                                  key={item.bucket}
                                  type="button"
                                  onMouseEnter={() => setHoveredTimelineIndex(index)}
                                  onFocus={() => setHoveredTimelineIndex(index)}
                                  onBlur={() => setHoveredTimelineIndex((current) => (current === index ? null : current))}
                                  className="flex min-w-0 flex-col items-center gap-2 text-left outline-none"
                                  aria-label={`${formatTimelineBucketDate(item.bucket)}，成功登录 ${item.successful_login_count}，失败尝试 ${item.failed_login_count}，分析运行 ${item.analysis_run_count}`}
                                >
                                  <div className={`flex h-32 w-full items-end justify-center gap-1 rounded-lg border px-1 py-2 shadow-sm transition-colors ${isHovered ? "border-slate-300 bg-slate-50 ring-1 ring-slate-200 dark:border-slate-600 dark:bg-slate-900/80 dark:ring-slate-700" : "border-transparent bg-white/70 ring-1 ring-slate-100 dark:bg-slate-950/60 dark:ring-slate-800"}`}>
                                    <span className="w-2.5 rounded-sm bg-orange-500" style={{ height: `${successHeight}px` }} />
                                    <span className="w-2.5 rounded-sm bg-rose-500" style={{ height: `${failedHeight}px` }} />
                                    <span className="w-2.5 rounded-sm bg-indigo-500" style={{ height: `${analysisHeight}px` }} />
                                  </div>
                                  <div className={`h-5 text-[10px] ${showTick ? "text-slate-500 dark:text-slate-400" : "text-transparent select-none"}`}>{item.label}</div>
                                </button>
                              );
                            })}
                          </div>
                        </div>
                      </div>
                    </div>
                  ) : (
                    <div className="rounded-lg border border-dashed p-4 text-center text-sm text-slate-500 dark:text-slate-400">近 {activityMonths} 个月暂无登录或分析活跃记录。</div>
                  )}
                </div>
              </div>
            )}
          </div>
        </div>

        <div className="rounded-lg border bg-white p-4 dark:bg-gray-950 space-y-4">
          <div className="flex items-center justify-between gap-3">
            <div>
              <div className="text-sm font-medium">配置快照</div>
              <div className="text-xs text-gray-500 dark:text-gray-400">保存当前系统设置配置，并在后续一键恢复；也可导出到本地文件或从本地文件加载。</div>
            </div>
            <div className="flex items-center gap-2">
              <Button variant="outline" size="sm" onClick={handleExportConfig} disabled={isExportingConfig}>
                {isExportingConfig ? <RefreshCw className="mr-2 h-4 w-4 animate-spin" /> : <Download className="mr-2 h-4 w-4" />}
                导出到本地
              </Button>
              <Button variant="outline" size="sm" onClick={() => importFileRef.current?.click()} disabled={isImportingConfig}>
                {isImportingConfig ? <RefreshCw className="mr-2 h-4 w-4 animate-spin" /> : <Upload className="mr-2 h-4 w-4" />}
                从本地导入
              </Button>
              <Button variant="outline" size="sm" onClick={onRefreshConfigSnapshots} disabled={isLoadingConfigSnapshots}>
                {isLoadingConfigSnapshots ? <RefreshCw className="mr-2 h-4 w-4 animate-spin" /> : <RefreshCw className="mr-2 h-4 w-4" />}
                刷新
              </Button>
            </div>
          </div>
          <input
            ref={importFileRef}
            type="file"
            accept="application/json,.json"
            className="hidden"
            onChange={handleImportConfigFile}
          />

          <div className="space-y-2 rounded-lg border border-slate-200 bg-slate-50 p-3 dark:border-slate-800 dark:bg-slate-900/40">
            <Input
              value={snapshotName}
              onChange={(event) => setSnapshotName(event.target.value)}
              placeholder="可选：输入快照名称"
            />
            <Button
              className="w-full"
              onClick={() => {
                const nextName = snapshotName.trim();
                onSaveConfigSnapshot(nextName || undefined);
                if (nextName) {
                  setSnapshotName("");
                }
              }}
              disabled={isSavingConfigSnapshot}
            >
              {isSavingConfigSnapshot ? <RefreshCw className="mr-2 h-4 w-4 animate-spin" /> : <Save className="mr-2 h-4 w-4" />}
              保存配置
            </Button>
            <div className="text-[11px] leading-5 text-gray-500 dark:text-gray-400">
              会保存已持久化配置，并附带当前模型、数据库、知识库与历史设置的界面状态。
            </div>
          </div>

          <div className="space-y-2">
            {configSnapshots.length === 0 ? (
              <div className="rounded-lg border border-dashed p-4 text-sm text-gray-500 dark:border-gray-700 dark:text-gray-400">
                {isLoadingConfigSnapshots ? "正在加载配置快照..." : "暂无配置快照"}
              </div>
            ) : configSnapshots.map((snapshot) => (
              <div key={snapshot.id} className="rounded-lg border border-slate-200 p-3 dark:border-slate-800">
                <div className="flex items-start justify-between gap-3">
                  <div className="min-w-0">
                    <div className="truncate text-sm font-medium text-slate-900 dark:text-slate-100" title={snapshot.name}>{snapshot.name}</div>
                    <div className="mt-1 text-[11px] text-slate-500 dark:text-slate-400">{formatDateTime(snapshot.updated_at || snapshot.created_at)}</div>
                  </div>
                  <div className="flex items-center gap-2">
                    <Button
                      size="sm"
                      variant="outline"
                      onClick={() => onLoadConfigSnapshot(snapshot.id)}
                      disabled={loadingConfigSnapshotId === snapshot.id || deletingConfigSnapshotId === snapshot.id}
                    >
                      {loadingConfigSnapshotId === snapshot.id ? <RefreshCw className="mr-2 h-4 w-4 animate-spin" /> : null}
                      加载
                    </Button>
                    <Button
                      size="sm"
                      variant="outline"
                      onClick={() => {
                        if (typeof window !== "undefined" && !window.confirm(`确定删除配置快照“${snapshot.name}”吗？`)) {
                          return;
                        }
                        onDeleteConfigSnapshot(snapshot.id);
                      }}
                      disabled={loadingConfigSnapshotId === snapshot.id || deletingConfigSnapshotId === snapshot.id}
                    >
                      {deletingConfigSnapshotId === snapshot.id ? <RefreshCw className="mr-2 h-4 w-4 animate-spin" /> : <Trash2 className="mr-2 h-4 w-4" />}
                      删除
                    </Button>
                  </div>
                </div>
                <div className="mt-2 text-[11px] text-slate-500 dark:text-slate-400">覆盖文件 {snapshot.file_count} 个</div>
                <div className="mt-2 flex flex-wrap gap-1.5">
                  {snapshot.paths.slice(0, 3).map((path) => (
                    <span key={path} className="rounded-full border border-slate-200 px-2 py-0.5 text-[10px] text-slate-500 dark:border-slate-700 dark:text-slate-400">
                      {path}
                    </span>
                  ))}
                  {snapshot.paths.length > 3 ? (
                    <span className="rounded-full border border-slate-200 px-2 py-0.5 text-[10px] text-slate-500 dark:border-slate-700 dark:text-slate-400">
                      +{snapshot.paths.length - 3}
                    </span>
                  ) : null}
                </div>
              </div>
            ))}
          </div>
        </div>
      </div>
    </section>
  );
}