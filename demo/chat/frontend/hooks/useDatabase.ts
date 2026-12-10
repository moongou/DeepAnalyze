"use client";

import { useState, useCallback, useEffect, useMemo, useRef, type SetStateAction } from "react";
import { useMutation } from "@tanstack/react-query";
import { API_URLS, type ModelProviderConfig } from "@/lib/config";
import { datasetExportOptions, type DatasetExportFormat } from "@/lib/dataset-export";
import { useToast } from "@/hooks/use-toast";
import { getStoredAuthToken } from "@/lib/auth";
import { parseDockerFix, notifyDockerFix } from "@/lib/dockerFix";
import {
  applySavedDbConnection,
  buildDbConnectionEntries,
  changeDbConnectionType,
  connectionConfigForRequest,
  connectionFingerprint,
  createDbConnectionEntry,
  EMPTY_DB_CONFIG,
  getDefaultPort,
  isDbConnectionTested,
  newConnectionId,
  nextConnectionName,
  normalizeDbType,
  removeDbConnectionEntry,
  resolveActiveDbConnection,
  revertDbConnectionEntry,
  savedDbConnectionsFromEntries,
  updateDbConnectionEntry,
  validateConnectionConfig,
  type DbConfig,
  type DbConnectionEntry,
  type SavedDatabaseConnection,
  MAXCOMPUTE_PAGE_SIZES,
} from "@/lib/database-connections";

export {
  normalizeDbType, getDefaultPort, getProtocolDbType, isOdpsType, isDataWorksType, isEndpointStyleDbType,
} from "@/lib/database-connections";

interface UseDatabaseOptions {
  sessionId: string;
  currentUser: string | null;
  modelProviderConfig: ModelProviderConfig;
  onRefreshWorkspace: () => Promise<void>;
}

const MAXCOMPUTE_PAGE_SIZE_KEY = "deepanalyze.maxcompute.pageSize";

function storedMaxComputePageSize(): number {
  try {
    const value = Number(window.localStorage.getItem(MAXCOMPUTE_PAGE_SIZE_KEY));
    return (MAXCOMPUTE_PAGE_SIZES as readonly number[]).includes(value) ? value : 200;
  } catch {
    return 200;
  }
}

export interface MaxComputeTableItem {
  name: string;
  display_name: string;
}

/** 测试连接时记下测的是哪一路、哪一份参数；测试期间改了表单也不会把旧结果算到新参数上。 */
interface DbTestContext {
  connectionId: string;
  dbType: string;
  testedKey: string;
}

export function useDatabase({ sessionId, currentUser, modelProviderConfig, onRefreshWorkspace }: UseDatabaseOptions) {
  const { toast } = useToast();

  // 统一处理数据库错误：剥离 docker 修复命令标记后 toast，并把修复命令弹窗推给界面
  const reportDbError = useCallback((error: unknown, prefix: string) => {
    const raw = error instanceof Error ? error.message : "未知错误";
    const { cleanMessage, commands } = parseDockerFix(raw);
    toast({ description: `${prefix}: ${cleanMessage}`, variant: "destructive" });
    if (commands.length > 0) {
      notifyDockerFix({ title: prefix, message: cleanMessage, commands });
    }
  }, [toast]);

  const [showDialog, setShowDialog] = useState(false);

  // 每一路连接各自保存类型和参数；表单（dbType / dbConfig）始终显示当前选中的这一路，
  // 换一路连接就是换一份完整参数，不会把别的连接、别的类型的值带过来。
  const [dbConnections, setDbConnections] = useState<DbConnectionEntry[]>([]);
  const [activeDbConnectionId, setActiveDbConnectionId] = useState("");
  const activeDbConnection = useMemo(
    () => resolveActiveDbConnection(dbConnections, activeDbConnectionId),
    [dbConnections, activeDbConnectionId],
  );
  const activeConnectionId = activeDbConnection?.id ?? "";
  // 异步请求回来时，用它判断用户是否还停在这一路连接上
  const activeConnectionIdRef = useRef(activeConnectionId);
  useEffect(() => {
    activeConnectionIdRef.current = activeConnectionId;
  }, [activeConnectionId]);
  const savedDbConnections = useMemo(() => savedDbConnectionsFromEntries(dbConnections), [dbConnections]);
  const dbType = activeDbConnection?.dbType ?? "mysql";
  const dbConfig = activeDbConnection?.config ?? EMPTY_DB_CONFIG;
  const isDbTested = activeDbConnection ? isDbConnectionTested(activeDbConnection) : false;
  const [dbPrompt, setDbPrompt] = useState("");
  const [dbGeneratedSql, setDbGeneratedSql] = useState("");
  const [dbDatasetName, setDbDatasetName] = useState("query_result");
  const [dbExportFormat, setExportFormat] = useState<DatasetExportFormat>("parquet");
  const setDbExportFormat = (format: DatasetExportFormat) => {
    setExportFormat(format);
    if (format === "parquet") setDbExecuteMode("overwrite");
  };
  const [dbExecuteMode, setDbExecuteMode] = useState<"overwrite" | "append">("overwrite");
  const [dbPreviewColumns, setDbPreviewColumns] = useState<string[]>([]);
  const [dbPreviewRows, setDbPreviewRows] = useState<Record<string, unknown>[]>([]);
  const [dbPreviewRowCount, setDbPreviewRowCount] = useState(0);
  const [dbPreviewTruncated, setDbPreviewTruncated] = useState(false);
  const [dbPreviewMaxRows, setDbPreviewMaxRows] = useState(20);
  const [availableDatabaseNames, setAvailableDatabaseNames] = useState<string[]>([]);
  const [isLoadingDatabaseNames, setIsLoadingDatabaseNames] = useState(false);
  const [databaseListError, setDatabaseListError] = useState("");
  const [maxComputeTables, setMaxComputeTables] = useState<MaxComputeTableItem[]>([]);
  const [maxComputeTableTotal, setMaxComputeTableTotal] = useState(0);
  const [maxComputeTableMatched, setMaxComputeTableMatched] = useState(0);
  const [maxComputeTableOffset, setMaxComputeTableOffset] = useState(0);
  const [maxComputeTableLimit, setMaxComputeTableLimitState] = useState(storedMaxComputePageSize);
  // 连接测试成功后会自动刷新表名，那时用到的是旧的回调，所以每页数量从 ref 读最新值。
  const maxComputeTableLimitRef = useRef(storedMaxComputePageSize());
  const setMaxComputeTableLimit = useCallback((limit: number) => {
    const next = (MAXCOMPUTE_PAGE_SIZES as readonly number[]).includes(limit) ? limit : 200;
    maxComputeTableLimitRef.current = next;
    setMaxComputeTableLimitState(next);
    try {
      window.localStorage.setItem(MAXCOMPUTE_PAGE_SIZE_KEY, String(next));
    } catch {
      // 本机存储不可用时，下次打开仍用默认值
    }
  }, []);
  const [isLoadingMaxComputeTables, setIsLoadingMaxComputeTables] = useState(false);
  const [maxComputeTableError, setMaxComputeTableError] = useState("");
  const [dbContextSummary, setDbContextSummary] = useState("");
  const [dbKnowledgeSummary, setDbKnowledgeSummary] = useState("");
  const [dbKnowledgeUpdatedAt, setDbKnowledgeUpdatedAt] = useState<string | null>(null);
  const [dbSchemaGraph, setDbSchemaGraph] = useState<any | null>(null);

  const workspaceFilesRef = useRef<{ name: string }[]>([]);

  useEffect(() => {
    // 切换账户时先清掉上一个账户的连接（含未保存的草稿），新账户的配置加载后再填进来
    setDbConnections([]);
    setActiveDbConnectionId("");
  }, [currentUser]);

  const setDbConfig = useCallback((value: SetStateAction<DbConfig>) => {
    if (!activeConnectionId) {
      // 还没有任何连接时直接在表单里输入：先建一路新连接来承接
      const created = createDbConnectionEntry({ id: newConnectionId(), label: nextConnectionName([]), dbType: "mysql" });
      const nextConfig = typeof value === "function" ? value(created.config) : value;
      setDbConnections((prev) => [...prev, { ...created, config: nextConfig }]);
      setActiveDbConnectionId(created.id);
      return;
    }
    setDbConnections((prev) => updateDbConnectionEntry(prev, activeConnectionId, (entry) => {
      const nextConfig = typeof value === "function" ? value(entry.config) : value;
      return nextConfig === entry.config ? entry : { ...entry, config: nextConfig };
    }));
  }, [activeConnectionId]);

  const handleDbTypeChange = useCallback((nextType: string) => {
    const normalizedNextType = normalizeDbType(nextType);
    if (!activeConnectionId) {
      const created = createDbConnectionEntry({ id: newConnectionId(), label: nextConnectionName([]), dbType: normalizedNextType });
      setDbConnections((prev) => [...prev, created]);
      setActiveDbConnectionId(created.id);
      return;
    }
    // 换类型只换这一路连接自己的参数：另一种数据库从它自己的默认值开始。
    setDbConnections((prev) => updateDbConnectionEntry(prev, activeConnectionId,
      (entry) => changeDbConnectionType(entry, normalizedNextType)));
  }, [activeConnectionId]);

  const selectDbConnection = useCallback((connectionId: string) => {
    setActiveDbConnectionId(connectionId);
  }, []);

  const createDbConnection = useCallback((init: { dbType?: string; label?: string; config?: Record<string, unknown> } = {}) => {
    const entry = createDbConnectionEntry({
      id: newConnectionId(),
      label: init.label ?? nextConnectionName(dbConnections.map((item) => item.label)),
      // 新连接默认沿用当前连接的类型：再配一个同类型的库时只需要填参数
      dbType: init.dbType ?? dbType,
      config: init.config,
    });
    setDbConnections((prev) => [...prev, entry]);
    setActiveDbConnectionId(entry.id);
    return entry;
  }, [dbConnections, dbType]);

  const renameDbConnection = useCallback((label: string) => {
    if (!activeConnectionId) return;
    setDbConnections((prev) => updateDbConnectionEntry(prev, activeConnectionId, (entry) => ({ ...entry, label })));
  }, [activeConnectionId]);

  const revertDbConnection = useCallback((connectionId: string) => {
    setDbConnections((prev) => revertDbConnectionEntry(prev, connectionId));
  }, []);

  const removeDbConnection = useCallback((connectionId: string) => {
    setDbConnections((prev) => removeDbConnectionEntry(prev, connectionId));
  }, []);

  /** 用账户里已保存的连接重建列表（加载配置、切换账户、载入配置快照）。 */
  const replaceDbConnections = useCallback((
    saved: SavedDatabaseConnection[],
    form?: { dbType?: unknown; config?: unknown } | null,
  ) => {
    const next = buildDbConnectionEntries(saved, form);
    setDbConnections(next.entries);
    setActiveDbConnectionId(next.activeId);
  }, []);

  /** 后端保存成功后，把这一条写回列表并选中它。 */
  const markDbConnectionSaved = useCallback((
    saved: SavedDatabaseConnection,
    options: { forkFromId?: string; savedFormKey?: string | null; testedKey?: string | null } = {},
  ) => {
    setDbConnections((prev) => applySavedDbConnection(prev, saved, options));
    setActiveDbConnectionId(saved.id);
  }, []);

  const markDbConnectionTested = useCallback((connectionId: string, testedKey: string | null) => {
    setDbConnections((prev) => updateDbConnectionEntry(prev, connectionId, (entry) => ({ ...entry, testedKey })));
  }, []);

  // 同一份参数这次没测通，才取消它的测试通过状态；别的参数的测试结果不受影响
  const clearDbConnectionTested = useCallback((connectionId: string, testedKey: string) => {
    setDbConnections((prev) => updateDbConnectionEntry(prev, connectionId,
      (entry) => (entry.testedKey === testedKey ? { ...entry, testedKey: null } : entry)));
  }, []);

  const buildPayload = useCallback(() => {
    const normalizedType = normalizeDbType(dbType);
    const validationError = validateConnectionConfig(normalizedType, dbConfig);
    if (validationError) {
      toast({ description: validationError, variant: "destructive" });
      return null;
    }
    return { db_type: normalizedType, config: connectionConfigForRequest(normalizedType, dbConfig) };
  }, [dbType, dbConfig, toast]);

  const fetchDatabaseNames = useCallback(async (options?: { silent?: boolean }) => {
    const normalizedType = normalizeDbType(dbType);
    const host = (dbConfig.host || "").trim() || "localhost";
    const user = (dbConfig.user || "").trim();
    const port = (dbConfig.port || "").trim() || getDefaultPort(normalizedType);
    const database = (dbConfig.database || "").trim();

    if (normalizedType === "sqlite") {
      setAvailableDatabaseNames(database ? [database] : []);
      setDatabaseListError("");
      return;
    }

    // MaxCompute/DataWorks：project 由用户手动填写，无需远程枚举
    if (normalizedType === "maxcompute" || normalizedType === "dataworks") {
      setAvailableDatabaseNames(database ? [database] : []);
      setDatabaseListError("");
      return;
    }

    if (!host || !user) {
      setAvailableDatabaseNames([]);
      setDatabaseListError("");
      return;
    }

    if (port && !/^\d+$/.test(port)) {
      setAvailableDatabaseNames([]);
      setDatabaseListError("端口必须为数字");
      return;
    }

    // 这一批发出去时停在的那一路连接：结果只属于它
    const requesterId = activeConnectionId;
    setIsLoadingDatabaseNames(true);
    setDatabaseListError("");
    try {
      const res = await fetch(API_URLS.DB_LIST, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          db_type: normalizedType,
          config: {
            host,
            port,
            user,
            password: dbConfig.password || "",
            database,
            properties: (dbConfig.properties || "").trim(),
          },
        }),
      });
      const data = await res.json();
      // 用户已经切到别的连接：迟到的库名不放进当前这一路的表单
      if (requesterId !== activeConnectionIdRef.current) return;
      if (!data.success) {
        throw new Error(data.message || data.detail || "无法获取数据库列表");
      }

      const databaseItems: unknown[] = Array.isArray(data.databases) ? data.databases : [];
      const uniqueNames = new Set<string>();
      for (const item of databaseItems) {
        const normalizedName = String(item || "").trim();
        if (normalizedName) {
          uniqueNames.add(normalizedName);
        }
      }
      const names = Array.from(uniqueNames);

      setAvailableDatabaseNames(names);
      setDatabaseListError("");

      const firstDatabaseName = names[0] || "";
      if (!database && firstDatabaseName) {
        // 只补到发请求的那一路，而且仅当它的库名还空着
        setDbConnections((prev) => updateDbConnectionEntry(prev, requesterId, (entry) => (
          (entry.config.database || "").trim() ? entry : { ...entry, config: { ...entry.config, database: firstDatabaseName } }
        )));
      }
    } catch (error) {
      const rawMessage = error instanceof Error ? error.message : "无法获取数据库列表";
      const { cleanMessage, commands } = parseDockerFix(rawMessage);
      if (requesterId !== activeConnectionIdRef.current) return;
      setAvailableDatabaseNames([]);
      setDatabaseListError(cleanMessage);
      if (!options?.silent) {
        toast({ description: `获取数据库列表失败: ${cleanMessage}`, variant: "destructive" });
        if (commands.length > 0) {
          notifyDockerFix({ title: "获取数据库列表失败", message: cleanMessage, commands });
        }
      }
    } finally {
      if (requesterId === activeConnectionIdRef.current) setIsLoadingDatabaseNames(false);
    }
  }, [activeConnectionId, dbType, dbConfig, toast]);

  const fetchMaxComputeTables = useCallback(async (query = "", offset = 0) => {
    const payload = buildPayload();
    if (!payload || normalizeDbType(dbType) !== "maxcompute") return;
    setIsLoadingMaxComputeTables(true);
    setMaxComputeTableError("");
    try {
      const response = await fetch(API_URLS.DB_TABLES, {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          // 按字段名找表要读该账户的表目录，服务端只认令牌里的账户。
          ...(getStoredAuthToken() ? { Authorization: `Bearer ${getStoredAuthToken()}` } : {}),
        },
        body: JSON.stringify({ ...payload, query: query.trim(), offset, limit: maxComputeTableLimitRef.current }),
      });
      const data = await response.json();
      if (!data.success) throw new Error(data.message || "无法读取 MaxCompute 表名");
      setMaxComputeTables(Array.isArray(data.tables) ? data.tables : []);
      setMaxComputeTableTotal(Number(data.total_available || 0));
      setMaxComputeTableMatched(Number(data.total_matched || 0));
      setMaxComputeTableOffset(Number(data.offset || 0));
    } catch (error) {
      const rawMessage = error instanceof Error ? error.message : "无法读取 MaxCompute 表名";
      const { cleanMessage, commands } = parseDockerFix(rawMessage);
      setMaxComputeTables([]);
      setMaxComputeTableError(cleanMessage);
      if (commands.length > 0) {
        notifyDockerFix({ title: "读取 MaxCompute 表失败", message: cleanMessage, commands });
      }
    } finally {
      setIsLoadingMaxComputeTables(false);
    }
  }, [buildPayload, dbType]);

  const testConnectionMutation = useMutation({
    mutationFn: async (context: DbTestContext) => {
      const payload = buildPayload();
      if (!payload) throw new Error("invalid_payload");
      const res = await fetch(API_URLS.DB_TEST, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
      });
      const data = await res.json();
      if (!data.success) {
        throw new Error(data.message || data.detail || "未知错误");
      }
      return data;
    },
    onSuccess: (data, context) => {
      const isMc = normalizeDbType(context.dbType) === "maxcompute";
      let description = "数据库连接测试成功！";
      let variant: "default" | "destructive" | undefined = undefined;

      if (isMc && data.query_ok === true) {
        description = "数据库连接成功，查询取数验证通过！";
      } else if (isMc && data.metadata_readable === false) {
        description = "认证成功，但表元数据读取受限，可能无法读取表与查询数据。";
        variant = "destructive";
      } else if (isMc && data.metadata_readable === true) {
        const rawQueryMessage = data.query_message ? String(data.query_message) : "";
        const { cleanMessage, commands } = parseDockerFix(rawQueryMessage);
        const detail = cleanMessage ? ` ${cleanMessage.slice(0, 160)}` : "";
        description = `连接成功，可读取表元数据，但查询取数验证未通过。${detail}`;
        variant = "destructive";
        if (commands.length > 0) {
          notifyDockerFix({ title: "查询取数验证失败", message: cleanMessage, commands });
        }
      }

      if (!isMc && (data.query_ok === false || data.metadata_readable === false)) {
        description = data.message || "连接可达，但结构读取或查询验证未通过，请检查数据库权限。";
        variant = "destructive";
      }
      toast({ description, variant });
      markDbConnectionTested(context.connectionId, data.query_ok !== false && data.metadata_readable !== false ? context.testedKey : null);
      void fetchDatabaseNames({ silent: true });
      if (isMc) {
        setMaxComputeTableTotal(Number(data.table_count || 0));
        void fetchMaxComputeTables("", 0);
      }
    },
    onError: (error, context) => {
      if (context) {
        clearDbConnectionTested(context.connectionId, context.testedKey);
      }
      if (error.message !== "invalid_payload") {
        reportDbError(error, "连接失败");
      }
    },
  });

  const generateSqlMutation = useMutation({
    mutationFn: async () => {
      const payload = buildPayload();
      if (!payload) throw new Error("invalid_payload");
      const res = await fetch(API_URLS.DB_GENERATE_SQL, {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          ...(getStoredAuthToken() ? { Authorization: `Bearer ${getStoredAuthToken()}` } : {}),
        },
        body: JSON.stringify({
          ...payload,
          prompt: dbPrompt,
          model_provider: modelProviderConfig,
        }),
      });
      const data = await res.json();
      if (!data.success) throw new Error(data.message);
      return data;
    },
    onSuccess: (data) => {
      setDbGeneratedSql(data.sql);
    },
    onError: (error) => {
      reportDbError(error, "生成失败");
    },
  });

  const previewSqlMutation = useMutation({
    mutationFn: async () => {
      const payload = buildPayload();
      if (!payload) throw new Error("invalid_payload");

      const res = await fetch(API_URLS.DB_EXECUTE, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          ...payload,
          sql: dbGeneratedSql,
          preview: true,
          max_rows: 20,
        }),
      });
      const data = await res.json();
      if (!data.success) throw new Error(data.message || data.detail || "未知错误");
      return data;
    },
    onSuccess: (data) => {
      setDbPreviewColumns(Array.isArray(data.columns) ? data.columns : []);
      setDbPreviewRows(Array.isArray(data.rows) ? data.rows : []);
      setDbPreviewRowCount(Number(data.row_count || 0));
      setDbPreviewTruncated(Boolean(data.truncated));
      setDbPreviewMaxRows(Number(data.max_rows || 20));
      toast({
        description: data.truncated
          ? `已预览前 ${data.max_rows} 行结果，可确认后推送为独立数据源。`
          : `SQL 预览成功，共返回 ${data.row_count} 行。`,
      });
    },
    onError: (error) => {
      reportDbError(error, "预览失败");
    },
  });

  const executeSqlMutation = useMutation({
    mutationFn: async () => {
      const payload = buildPayload();
      if (!payload) throw new Error("invalid_payload");

      const exportOptions = datasetExportOptions(dbDatasetName, dbExportFormat, dbExecuteMode);
      const fileName = exportOptions.filename;
      const fileExists = workspaceFilesRef.current.some(f => f.name === fileName);
      if (fileExists && dbExecuteMode === "overwrite") {
        if (!window.confirm(`文件 "${fileName}" 已存在，确定要覆盖它吗？`)) throw new Error("cancelled");
      }

      const res = await fetch(API_URLS.DB_EXECUTE, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          ...payload,
          sql: dbGeneratedSql,
          preview: false,
          max_rows: 20,
          dataset_name: exportOptions.datasetName,
          mode: dbExecuteMode,
          format: exportOptions.format,
          session_id: sessionId,
          username: currentUser || "default",
        }),
      });
      const data = await res.json();
      if (!data.success) throw new Error(data.message || data.detail || "未知错误");
      return data;
    },
    onSuccess: async (data) => {
      toast({ description: `执行成功！结果已保存为 ${data.filename} (${data.row_count} 行)${data.truncated ? "；结果已截断，请缩小筛选范围或使用聚合。" : ""}` });
      setShowDialog(false);
      await onRefreshWorkspace();
    },
    onError: (error) => {
      if (error.message !== "invalid_payload" && error.message !== "cancelled") {
        reportDbError(error, "执行失败");
      }
    },
  });

  const loadDbContextMutation = useMutation({
    mutationFn: async () => {
      const payload = buildPayload();
      if (!payload) throw new Error("invalid_payload");

      const res = await fetch(API_URLS.DB_CONTEXT_LOAD, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          ...payload,
          session_id: sessionId,
          username: currentUser || "default",
        }),
      });
      const data = await res.json();
      if (!data.success) throw new Error(data.message || data.detail || "导入上下文失败");
      return data;
    },
    onSuccess: async (data) => {
      const relationCount = Number(data.relationship_count ?? 0) || 0;
      const summary = relationCount > 0
        ? `已导入 ${data.table_count ?? 0} 张表、${data.column_count ?? 0} 个字段、${relationCount} 条关系到当前上下文`
        : `已导入 ${data.table_count ?? 0} 张表、${data.column_count ?? 0} 个字段到当前上下文`;
      setDbContextSummary(summary);
      const knowledgeSummary = String(data.knowledge_summary || "").trim();
      setDbKnowledgeSummary(knowledgeSummary || summary);

      const loadedAtRaw = String(data.loaded_at || "").trim();
      if (loadedAtRaw) {
        setDbKnowledgeUpdatedAt(loadedAtRaw);
      } else {
        setDbKnowledgeUpdatedAt(new Date().toISOString());
      }

      if (data.already_loaded) {
        toast({
          description: `${data.message || "当前数据库上下文已生成，无需重复导入"}。后续分析将继续使用现有数据库知识库。`,
        });
        return;
      }

      toast({ description: `${summary}。后续分析将自动使用该数据库知识库。` });
      await onRefreshWorkspace();
    },
    onError: (error) => {
      if (error.message !== "invalid_payload") {
        reportDbError(error, "导入数据库上下文失败");
      }
    },
  });

  const loadSchemaGraphMutation = useMutation({
    mutationFn: async () => {
      const payload = buildPayload();
      if (!payload) throw new Error("invalid_payload");

      const res = await fetch(API_URLS.DB_SCHEMA_GRAPH, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
      });
      const data = await res.json();
      if (!data.success) throw new Error(data.message || data.detail || "关系图生成失败");
      return data;
    },
    onSuccess: (data) => {
      setDbSchemaGraph(data.graph || null);
      toast({ description: data.message || "数据库表关系图已生成" });
    },
    onError: (error) => {
      if (error.message !== "invalid_payload") {
        reportDbError(error, "数据库关系图生成失败");
      }
    },
  });

  useEffect(() => {
    setDbSchemaGraph(null);
    setMaxComputeTables([]);
    setMaxComputeTableTotal(0);
    setMaxComputeTableMatched(0);
    setMaxComputeTableOffset(0);
    setMaxComputeTableError("");
  }, [dbConfig, dbType]);

  useEffect(() => {
    testConnectionMutation.reset();
    generateSqlMutation.reset();
    previewSqlMutation.reset();
    executeSqlMutation.reset();
    loadDbContextMutation.reset();
    loadSchemaGraphMutation.reset();
    setDbPrompt("");
    setDbGeneratedSql("");
    setDbDatasetName("query_result");
    setDbExecuteMode("overwrite");
    setDbPreviewColumns([]);
    setDbPreviewRows([]);
    setDbPreviewRowCount(0);
    setDbPreviewTruncated(false);
    setDbContextSummary("");
    setDbKnowledgeSummary("");
    setDbKnowledgeUpdatedAt(null);
    setDbSchemaGraph(null);
  }, [sessionId, currentUser]);

  // 换了一路连接或换了类型：先清掉上一路查到的数据库列表，不让它出现在这一路的表单里
  useEffect(() => {
    setAvailableDatabaseNames([]);
    setDatabaseListError("");
  }, [activeConnectionId, dbType]);

  useEffect(() => {
    const normalizedType = normalizeDbType(dbType);
    if (normalizedType === "sqlite") {
      setAvailableDatabaseNames((dbConfig.database || "").trim() ? [(dbConfig.database || "").trim()] : []);
      setDatabaseListError("");
      return;
    }
    if (normalizedType === "maxcompute" || normalizedType === "dataworks") {
      setAvailableDatabaseNames((dbConfig.database || "").trim() ? [(dbConfig.database || "").trim()] : []);
      setDatabaseListError("");
      return;
    }

    const host = (dbConfig.host || "").trim() || "localhost";
    const user = (dbConfig.user || "").trim();
    const port = (dbConfig.port || "").trim();
    if (!host || !user || (port && !/^\d+$/.test(port))) {
      setAvailableDatabaseNames([]);
      setDatabaseListError(port && !/^\d+$/.test(port) ? "端口必须为数字" : "");
      return;
    }

    const timer = window.setTimeout(() => {
      void fetchDatabaseNames({ silent: true });
    }, 450);

    return () => window.clearTimeout(timer);
  }, [dbType, dbConfig.host, dbConfig.port, dbConfig.user, dbConfig.password, fetchDatabaseNames]);

  const testConnection = useCallback(() => {
    if (testConnectionMutation.isPending) return;
    const testedType = normalizeDbType(dbType);
    const context: DbTestContext = {
      connectionId: activeConnectionId,
      dbType: testedType,
      testedKey: connectionFingerprint(testedType, dbConfig),
    };
    testConnectionMutation.mutate(context);
  }, [testConnectionMutation, dbType, dbConfig, activeConnectionId]);

  const generateSql = useCallback(() => {
    if (!generateSqlMutation.isPending && dbPrompt.trim()) generateSqlMutation.mutate();
  }, [generateSqlMutation, dbPrompt]);

  const previewSql = useCallback(() => {
    if (!previewSqlMutation.isPending && dbGeneratedSql.trim()) previewSqlMutation.mutate();
  }, [previewSqlMutation, dbGeneratedSql]);

  const executeSql = useCallback(() => {
    if (!executeSqlMutation.isPending && dbGeneratedSql.trim()) executeSqlMutation.mutate();
  }, [executeSqlMutation, dbGeneratedSql]);

  const loadDbContext = useCallback(() => {
    if (!loadDbContextMutation.isPending) loadDbContextMutation.mutate();
  }, [loadDbContextMutation]);

  const loadSchemaGraph = useCallback(() => {
    if (!loadSchemaGraphMutation.isPending) loadSchemaGraphMutation.mutate();
  }, [loadSchemaGraphMutation]);

  return {
    showDialog, setShowDialog,
    dbType, setDbType: handleDbTypeChange,
    dbConfig, setDbConfig,
    dbConnections, activeDbConnectionId: activeConnectionId, activeDbConnection, savedDbConnections,
    selectDbConnection, createDbConnection, renameDbConnection, revertDbConnection, removeDbConnection,
    replaceDbConnections, markDbConnectionSaved,
    dbPrompt, setDbPrompt,
    dbGeneratedSql, setDbGeneratedSql,
    dbDatasetName, setDbDatasetName,
    dbExecuteMode, setDbExecuteMode,
    dbExportFormat, setDbExportFormat,
    dbPreviewColumns,
    dbPreviewRows,
    dbPreviewRowCount,
    dbPreviewTruncated,
    dbPreviewMaxRows,
    isTestingDb: testConnectionMutation.isPending,
    isGeneratingSql: generateSqlMutation.isPending,
    isPreviewingDbSql: previewSqlMutation.isPending,
    isExecutingDbSql: executeSqlMutation.isPending,
    isDbTested,
    availableDatabaseNames,
    isLoadingDatabaseNames,
    databaseListError,
    maxComputeTables,
    maxComputeTableTotal,
    maxComputeTableMatched,
    maxComputeTableOffset,
    maxComputeTableLimit,
    setMaxComputeTableLimit,
    isLoadingMaxComputeTables,
    maxComputeTableError,
    dbContextSummary,
    dbKnowledgeSummary,
    dbKnowledgeUpdatedAt,
    dbSchemaGraph,
    testConnection, generateSql, previewSql, executeSql,
    isLoadingDbContext: loadDbContextMutation.isPending,
    loadDbContext,
    isLoadingSchemaGraph: loadSchemaGraphMutation.isPending,
    loadSchemaGraph,
    fetchDatabaseNames,
    fetchMaxComputeTables,
    buildPayload,
    workspaceFilesRef,
  };
}
