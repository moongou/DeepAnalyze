"use client";

import { useCallback, useEffect, useMemo, useState } from "react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";
import { useToast } from "@/hooks/use-toast";
import { getStoredAuthToken } from "@/lib/auth";
import { API_URLS } from "@/lib/config";
import { parseDockerFix, notifyDockerFix } from "@/lib/dockerFix";
import {
  ChevronDown,
  ChevronRight,
  Database,
  Loader2,
  RefreshCw,
  Search,
  Trash2,
} from "lucide-react";

interface KnowledgeColumn {
  name: string;
  type: string;
  comment: string;
  is_partition: boolean;
}

interface KnowledgeTable {
  name: string;
  comment: string;
  column_count: number;
  columns: KnowledgeColumn[];
  error?: string;
}

interface CurrentKnowledge {
  source_label: string;
  project: string;
  endpoint: string;
  refreshed_at: string;
  table_count: number;
  loaded_table_count: number;
  failed_table_count: number;
  column_count: number;
  truncated: boolean;
  max_tables: number;
  tables: KnowledgeTable[];
}

interface SavedDatabaseConnection {
  id: string;
  dbType: string;
  label: string;
  config: Record<string, unknown>;
}

interface CurrentDatabaseKnowledgePanelProps {
  currentUser: string | null;
  savedDbConnections: SavedDatabaseConnection[];
}

function formatDateTime(value?: string) {
  if (!value) return "-";
  const parsed = new Date(value);
  if (Number.isNaN(parsed.getTime())) return value;
  return parsed.toLocaleString("zh-CN", { hour12: false });
}

export function CurrentDatabaseKnowledgePanel({
  currentUser,
  savedDbConnections,
}: CurrentDatabaseKnowledgePanelProps) {
  const { toast } = useToast();
  const username = String(currentUser || "default").trim() || "default";

  const maxComputeConnections = useMemo(
    () =>
      savedDbConnections.filter(
        (connection) => String(connection.dbType || "").toLowerCase() === "maxcompute",
      ),
    [savedDbConnections],
  );

  const [sourceId, setSourceId] = useState("");
  const [knowledge, setKnowledge] = useState<CurrentKnowledge | null>(null);
  const [isLoading, setIsLoading] = useState(false);
  const [isRefreshing, setIsRefreshing] = useState(false);
  const [keyword, setKeyword] = useState("");
  const [expandedTables, setExpandedTables] = useState<Set<string>>(new Set());
  const [expandedAll, setExpandedAll] = useState(false);

  const authHeaders = useMemo<Record<string, string>>(
    (): Record<string, string> => {
      const token = getStoredAuthToken();
      if (!token) return {};
      return { Authorization: `Bearer ${token}` };
    },
    [currentUser],
  );

  const loadKnowledge = useCallback(async () => {
    setIsLoading(true);
    try {
      const res = await fetch(
        `${API_URLS.CONFIG_CURRENT_KNOWLEDGE_GET}?username=${encodeURIComponent(username)}`,
        { headers: authHeaders },
      );
      const data = await res.json();
      setKnowledge(data.success && data.knowledge ? data.knowledge : null);
    } catch {
      setKnowledge(null);
    } finally {
      setIsLoading(false);
    }
  }, [username, authHeaders]);

  useEffect(() => {
    void loadKnowledge();
  }, [loadKnowledge]);

  // 默认选中第一个 MaxCompute 连接
  useEffect(() => {
    if (!sourceId && maxComputeConnections.length > 0) {
      setSourceId(maxComputeConnections[0].id);
    }
  }, [sourceId, maxComputeConnections]);

  const handleRefresh = async () => {
    if (!sourceId) {
      toast({ description: "请先选择要读取的 MaxCompute 数据源", variant: "destructive" });
      return;
    }
    setIsRefreshing(true);
    try {
      const res = await fetch(API_URLS.CONFIG_CURRENT_KNOWLEDGE_REFRESH, {
        method: "POST",
        headers: { "Content-Type": "application/json", ...authHeaders },
        body: JSON.stringify({ username, source_id: sourceId }),
      });
      const data = await res.json();
      if (data.success) {
        setKnowledge(data.knowledge);
        toast({ description: data.message || "已生成当前可用数据知识" });
      } else {
        const rawMessage = data.message || "读取失败";
        const { cleanMessage, commands } = parseDockerFix(rawMessage);
        toast({ description: cleanMessage, variant: "destructive" });
        if (commands.length > 0) {
          notifyDockerFix({ title: "读取数据库字段信息失败", message: cleanMessage, commands });
        }
      }
    } catch (error) {
      toast({
        description: `读取失败: ${error instanceof Error ? error.message : "未知错误"}`,
        variant: "destructive",
      });
    } finally {
      setIsRefreshing(false);
    }
  };

  const handleClear = async () => {
    try {
      const res = await fetch(API_URLS.CONFIG_CURRENT_KNOWLEDGE_DELETE, {
        method: "DELETE",
        headers: { "Content-Type": "application/json", ...authHeaders },
        body: JSON.stringify({ username }),
      });
      const data = await res.json();
      if (data.success) {
        setKnowledge(null);
        toast({ description: "已清空当前可用数据知识" });
      }
    } catch {
      // 忽略清空失败，不打断用户
    }
  };

  const filteredTables = useMemo(() => {
    if (!knowledge) return [];
    const kw = keyword.trim().toLowerCase();
    if (!kw) return knowledge.tables;
    return knowledge.tables.filter((table) => table.name.toLowerCase().includes(kw));
  }, [knowledge, keyword]);

  const toggleTable = (name: string) => {
    setExpandedTables((prev) => {
      const next = new Set(prev);
      if (next.has(name)) {
        next.delete(name);
      } else {
        next.add(name);
      }
      return next;
    });
  };

  const toggleAll = () => {
    if (expandedAll) {
      setExpandedTables(new Set());
      setExpandedAll(false);
    } else {
      setExpandedTables(new Set(filteredTables.map((table) => table.name)));
      setExpandedAll(true);
    }
  };

  return (
    <div className="space-y-4 p-1">
      <div className="rounded-lg border p-4 bg-white dark:bg-gray-950 space-y-3">
        <div>
          <div className="text-sm font-medium">从当前数据库读取字段信息</div>
          <div className="text-xs text-gray-500 dark:text-gray-400">
            直接读取当前账号与项目空间下所有表的数据字段（表名、字段名、类型、注释、分区键），
            形成一份独立于离线知识库的「当前可用数据知识」，最真实地反映当前数据库结构。
          </div>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <Select value={sourceId} onValueChange={setSourceId}>
            <SelectTrigger className="w-[280px]">
              <SelectValue placeholder="选择 MaxCompute 数据源" />
            </SelectTrigger>
            <SelectContent>
              {maxComputeConnections.length === 0 ? (
                <div className="px-2 py-2 text-xs text-gray-500">暂无已保存的 MaxCompute 数据源</div>
              ) : (
                maxComputeConnections.map((connection) => (
                  <SelectItem key={connection.id} value={connection.id}>
                    {connection.label || connection.id}
                  </SelectItem>
                ))
              )}
            </SelectContent>
          </Select>

          <Button
            onClick={handleRefresh}
            disabled={isRefreshing || maxComputeConnections.length === 0}
            size="sm"
          >
            {isRefreshing ? <Loader2 className="mr-1 h-4 w-4 animate-spin" /> : <RefreshCw className="mr-1 h-4 w-4" />}
            从当前数据库读取
          </Button>

          {knowledge ? (
            <Button onClick={handleClear} variant="outline" size="sm">
              <Trash2 className="mr-1 h-4 w-4" />
              清空
            </Button>
          ) : null}
        </div>
      </div>

      {isLoading ? (
        <div className="flex items-center justify-center py-10 text-gray-400">
          <Loader2 className="mr-2 h-4 w-4 animate-spin" />
          加载中...
        </div>
      ) : !knowledge ? (
        <div className="rounded-lg border border-dashed p-8 text-center text-sm text-gray-500 dark:text-gray-400">
          <Database className="mx-auto mb-2 h-8 w-8 text-gray-300" />
          尚未生成当前可用数据知识。请先在上方选择数据源，点击「从当前数据库读取」。
        </div>
      ) : (
        <div className="space-y-4">
          <div className="rounded-lg border p-4 bg-white dark:bg-gray-950">
            <div className="flex flex-wrap items-center gap-x-6 gap-y-2 text-sm">
              <div className="font-medium">{knowledge.source_label}</div>
              <div className="text-gray-500">
                刷新于 {formatDateTime(knowledge.refreshed_at)}
              </div>
            </div>
            <div className="mt-2 flex flex-wrap gap-2 text-xs">
              <span className="rounded bg-blue-50 px-2 py-1 text-blue-700 dark:bg-blue-950 dark:text-blue-300">
                表 {knowledge.table_count} 张
              </span>
              <span className="rounded bg-green-50 px-2 py-1 text-green-700 dark:bg-green-950 dark:text-green-300">
                字段 {knowledge.column_count} 个
              </span>
              {knowledge.failed_table_count > 0 ? (
                <span className="rounded bg-amber-50 px-2 py-1 text-amber-700 dark:bg-amber-950 dark:text-amber-300">
                  读取失败 {knowledge.failed_table_count} 张
                </span>
              ) : null}
              {knowledge.truncated ? (
                <span className="rounded bg-amber-50 px-2 py-1 text-amber-700 dark:bg-amber-950 dark:text-amber-300">
                  已截断（仅读取前 {knowledge.max_tables} 张表）
                </span>
              ) : null}
            </div>
          </div>

          <div className="flex flex-wrap items-center gap-2">
            <div className="relative flex-1 min-w-[200px]">
              <Search className="absolute left-2 top-1/2 h-4 w-4 -translate-y-1/2 text-gray-400" />
              <Input
                value={keyword}
                onChange={(event) => setKeyword(event.target.value)}
                placeholder="按表名搜索..."
                className="pl-8"
              />
            </div>
            <Button variant="outline" size="sm" onClick={toggleAll}>
              {expandedAll ? "收起全部" : "展开全部"}
            </Button>
          </div>

          <div className="rounded-lg border bg-white dark:bg-gray-950 divide-y max-h-[420px] overflow-y-auto">
            {filteredTables.length === 0 ? (
              <div className="p-6 text-center text-sm text-gray-500">未找到匹配的表</div>
            ) : (
              filteredTables.map((table) => {
                const expanded = expandedTables.has(table.name);
                return (
                  <div key={table.name}>
                    <button
                      type="button"
                      onClick={() => toggleTable(table.name)}
                      className="flex w-full items-center gap-2 px-3 py-2 text-left hover:bg-gray-50 dark:hover:bg-gray-900"
                    >
                      {expanded ? (
                        <ChevronDown className="h-4 w-4 shrink-0 text-gray-400" />
                      ) : (
                        <ChevronRight className="h-4 w-4 shrink-0 text-gray-400" />
                      )}
                      <span className="font-mono text-sm">{table.name}</span>
                      <span className="text-xs text-gray-400">{table.column_count} 个字段</span>
                      {table.comment ? (
                        <span className="truncate text-xs text-gray-500">· {table.comment}</span>
                      ) : null}
                      {table.error ? (
                        <span className="ml-auto text-xs text-amber-600">{table.error}</span>
                      ) : null}
                    </button>
                    {expanded && table.error ? (
                      <div className="border-t bg-amber-50 dark:bg-amber-950/30 px-3 py-2 text-xs text-amber-700 dark:text-amber-300">
                        {table.error}
                      </div>
                    ) : expanded && table.columns.length > 0 ? (
                      <div className="border-t bg-gray-50 dark:bg-gray-900/40 px-3 py-2">
                        <table className="w-full text-xs">
                          <thead>
                            <tr className="text-left text-gray-500">
                              <th className="py-1 pr-2 font-medium">字段名</th>
                              <th className="py-1 pr-2 font-medium">类型</th>
                              <th className="py-1 pr-2 font-medium">分区</th>
                              <th className="py-1 font-medium">注释</th>
                            </tr>
                          </thead>
                          <tbody>
                            {table.columns.map((column) => (
                              <tr key={column.name} className="border-t border-gray-100 dark:border-gray-800">
                                <td className="py-1 pr-2 font-mono">{column.name}</td>
                                <td className="py-1 pr-2 text-gray-600 dark:text-gray-400">{column.type}</td>
                                <td className="py-1 pr-2">{column.is_partition ? "是" : ""}</td>
                                <td className="py-1 text-gray-600 dark:text-gray-400">{column.comment}</td>
                              </tr>
                            ))}
                          </tbody>
                        </table>
                      </div>
                    ) : null}
                  </div>
                );
              })
            )}
          </div>
        </div>
      )}
    </div>
  );
}
