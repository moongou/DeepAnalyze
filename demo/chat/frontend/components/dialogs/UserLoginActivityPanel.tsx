"use client";

import { useEffect, useMemo, useState } from "react";
import { Download, RefreshCw, Save, Search, Trash2 } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { getStoredAuthToken } from "@/lib/auth";
import { API_URLS } from "@/lib/config";
import { isSuperUserUsername } from "@/lib/userRoles";

interface LoginActivityRecord {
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
        const response = await fetch(API_URLS.ADMIN_LOGIN_ACTIVITY, {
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
  }, [currentUser, isSuperUser, reloadToken]);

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
                    <TableRow key={record.username}>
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
        </div>

        <div className="rounded-lg border bg-white p-4 dark:bg-gray-950 space-y-4">
          <div className="flex items-center justify-between gap-3">
            <div>
              <div className="text-sm font-medium">配置快照</div>
              <div className="text-xs text-gray-500 dark:text-gray-400">保存当前系统设置配置，并在后续一键恢复。</div>
            </div>
            <Button variant="outline" size="sm" onClick={onRefreshConfigSnapshots} disabled={isLoadingConfigSnapshots}>
              {isLoadingConfigSnapshots ? <RefreshCw className="mr-2 h-4 w-4 animate-spin" /> : <RefreshCw className="mr-2 h-4 w-4" />}
              刷新
            </Button>
          </div>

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