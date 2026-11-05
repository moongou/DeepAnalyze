"use client";

import { useState, useCallback, useEffect, useRef } from "react";
import { useMutation } from "@tanstack/react-query";
import { API_URLS, type ModelProviderConfig } from "@/lib/config";
import { datasetExportOptions, type DatasetExportFormat } from "@/lib/dataset-export";
import { useToast } from "@/hooks/use-toast";
import { getStoredAuthToken } from "@/lib/auth";
import { parseDockerFix, notifyDockerFix } from "@/lib/dockerFix";
import { hubDatabasePayload, resourceErrorMessage, type HubVerification } from "@/lib/hub-connections";

interface DbConfig {
  host: string;
  port: string;
  user: string;
  password: string;
  database: string;
  properties?: string;
  region?: string;
  use_env_credentials?: boolean;
  tunnel_endpoint?: string;
  logview_host?: string;
  quota_name?: string;
  endpoint_mode?: string;
  schema?: string;
  connection_mode?: "local" | "hub";
  hub_resource_id?: string;
  hub_task?: string;
}

interface UseDatabaseOptions {
  sessionId: string;
  currentUser: string | null;
  modelProviderConfig: ModelProviderConfig;
  onRefreshWorkspace: () => Promise<void>;
}

export interface MaxComputeTableItem {
  name: string;
  display_name: string;
}

export const normalizeDbType = (type: string): string => {
  const normalized = (type || "").toLowerCase();
  const supported = new Set([
    "mysql", "postgresql", "mssql", "oracle", "sqlite",
    "gbase", "rds_mysql", "rds_postgresql", "polardb_mysql", "polardb_postgresql",
    "analyticdb_mysql", "analyticdb_postgresql", "maxcompute", "dataworks", "clickhouse", "mongodb",
  ]);
  if (supported.has(normalized)) return normalized;
  // Standard aliases
  if (normalized === "postgres") return "postgresql";
  if (normalized === "sqlserver") return "mssql";
  if (["gbase8a", "gbase_8a", "gbase-8a"].includes(normalized)) return "gbase";
  // MaxCompute / ODPS
  if (["odps", "mc", "aliyun_odps"].includes(normalized)) return "maxcompute";
  if (["data_works", "aliyun_dataworks"].includes(normalized)) return "dataworks";
  // MongoDB
  if (normalized === "mongo") return "mongodb";
  // Aliyun RDS / PolarDB / ADS — keep provider identity, backend maps to protocol
  if (["rds", "rds_mysql", "aliyun_rds_mysql"].includes(normalized)) return "rds_mysql";
  if (["rds_postgresql", "rds_pg", "aliyun_rds_postgresql"].includes(normalized)) return "rds_postgresql";
  if (["polardb", "polardb_mysql", "aliyun_polardb_mysql"].includes(normalized)) return "polardb_mysql";
  if (["polardb_pg", "polardb_postgresql", "aliyun_polardb_postgresql"].includes(normalized)) return "polardb_postgresql";
  if (["ads", "analyticdb", "analyticdb_mysql", "adb"].includes(normalized)) return "analyticdb_mysql";
  if (["analyticdb_postgresql", "analyticdb_pg", "adb_pg"].includes(normalized)) return "analyticdb_postgresql";
  return normalized || "mysql";
};

export const getProtocolDbType = (type: string): string => {
  const normalized = normalizeDbType(type);
  if (["gbase", "rds_mysql", "polardb_mysql", "analyticdb_mysql"].includes(normalized)) return "mysql";
  if (["rds_postgresql", "polardb_postgresql", "analyticdb_postgresql"].includes(normalized)) return "postgresql";
  return normalized;
};

export const getDefaultPort = (type: string): string => {
  const map: Record<string, string> = {
    mysql: "3306", gbase: "5258", rds_mysql: "3306", rds_postgresql: "5432",
    polardb_mysql: "3306", polardb_postgresql: "5432",
    analyticdb_mysql: "3306", analyticdb_postgresql: "5432",
    postgresql: "5432", mssql: "1433", oracle: "1521",
    clickhouse: "8123", mongodb: "27017",
    // maxcompute / dataworks use endpoint or region — no port
  };
  return map[normalizeDbType(type)] || map[getProtocolDbType(type)] || "";
};

/** MaxCompute/ODPS 类型不使用传统 host/port，而是 endpoint URL */
export const isOdpsType = (type: string): boolean => normalizeDbType(type) === "maxcompute";
export const isDataWorksType = (type: string): boolean => normalizeDbType(type) === "dataworks";
export const isEndpointStyleDbType = (type: string): boolean => isOdpsType(type) || isDataWorksType(type);

export function useDatabase({ sessionId, currentUser, modelProviderConfig, onRefreshWorkspace }: UseDatabaseOptions) {
  const { toast } = useToast();

  // 统一处理数据库错误：剥离 docker 修复命令标记后 toast，并把修复命令弹窗推给界面
  const reportDbError = useCallback((error: unknown, prefix: string) => {
    const raw = error instanceof Error ? error.message : "未知错误";
    if (raw === "stale_database_request") return;
    const { cleanMessage, commands } = parseDockerFix(raw);
    toast({ description: `${prefix}: ${cleanMessage}`, variant: "destructive" });
    if (commands.length > 0) {
      notifyDockerFix({ title: prefix, message: cleanMessage, commands });
    }
  }, [toast]);

  const [showDialog, setShowDialog] = useState(false);
  const [dbType, setDbType] = useState("mysql");
  const [dbConfig, setDbConfig] = useState<DbConfig>({
    host: "localhost", port: "3306", user: "root", password: "", database: "", properties: "", region: "",
  });
  const [dbPrompt, setDbPrompt] = useState("");
  const [dbGeneratedSql, setDbGeneratedSql] = useState("");
  const [dbDatasetName, setDbDatasetName] = useState("query_result");
  const [dbExportFormat, setExportFormat] = useState<DatasetExportFormat>("parquet");
  const setDbExportFormat = (format: DatasetExportFormat) => {
    setExportFormat(format);
    if (format === "parquet") setDbExecuteMode("overwrite");
  };
  const [dbExecuteMode, setDbExecuteMode] = useState<"overwrite" | "append">("overwrite");
  const [isDbTested, setIsDbTested] = useState(false);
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
  const [isLoadingMaxComputeTables, setIsLoadingMaxComputeTables] = useState(false);
  const [maxComputeTableError, setMaxComputeTableError] = useState("");
  const [dbContextSummary, setDbContextSummary] = useState("");
  const [dbKnowledgeSummary, setDbKnowledgeSummary] = useState("");
  const [dbKnowledgeUpdatedAt, setDbKnowledgeUpdatedAt] = useState<string | null>(null);
  const [dbSchemaGraph, setDbSchemaGraph] = useState<any | null>(null);

  const workspaceFilesRef = useRef<{ name: string }[]>([]);
  const applyHubVerification = useCallback((verification: HubVerification, configurationIdentity: string) => {
    if (dbConfig.connection_mode !== "hub" || verification.resource_id !== dbConfig.hub_resource_id) return;
    if (!configurationIdentity || verification.configuration_identity !== configurationIdentity) { setIsDbTested(false); return; }
    setIsDbTested(verification.status === "passed" && verification.checks.some(check => check.stage === "query" && check.status === "passed"));
  }, [dbConfig.connection_mode, dbConfig.hub_resource_id]);
  const clearHubVerification = useCallback((resourceId: string) => {
    if (dbConfig.connection_mode === "hub" && resourceId === dbConfig.hub_resource_id) setIsDbTested(false);
  }, [dbConfig.connection_mode, dbConfig.hub_resource_id]);
  const requestScope = JSON.stringify([sessionId, currentUser, dbType, dbConfig, dbGeneratedSql]);
  const requestScopeRef = useRef(requestScope);
  requestScopeRef.current = requestScope;
  const fetchDatabase = useCallback(async (url: string, options: RequestInit) => {
    const scope = requestScopeRef.current;
    const token = getStoredAuthToken();
    if (!token) throw new Error("请先登录后使用数据库连接。");
    const response = await fetch(url, { ...options, headers: {
      ...options.headers, Authorization: `Bearer ${token}`,
    } });
    const data = await response.json();
    if (scope !== requestScopeRef.current) throw new Error("stale_database_request");
    if (!response.ok) throw new Error(resourceErrorMessage(data, "数据库请求失败，请重试。"));
    return { json: async () => data };
  }, []);


  const handleDbTypeChange = useCallback((nextType: string) => {
    const normalizedNextType = normalizeDbType(nextType);
    const previousDefaultPort = getDefaultPort(dbType);
    const nextDefaultPort = getDefaultPort(normalizedNextType);

    setDbType(normalizedNextType);
    setDbConfig((prev) => {
      const currentPort = (prev.port || "").trim();
      const shouldUseNextDefault =
        !currentPort || currentPort === previousDefaultPort || currentPort === "0";
      return {
        ...prev,
        connection_mode: "local", hub_resource_id: undefined, hub_task: undefined,
        port: shouldUseNextDefault ? nextDefaultPort : prev.port,
      };
    });
  }, [dbType]);

  const buildPayload = useCallback(() => {
    const normalizedType = normalizeDbType(dbType);
    if (dbConfig.connection_mode === "hub") {
      try { return hubDatabasePayload(normalizedType, { ...dbConfig }); }
      catch (error) { reportDbError(error, "连接配置无效"); return null; }
    }
    const trimmedDatabase = (dbConfig.database || "").trim();
    if (!trimmedDatabase) {
      toast({
        description: normalizedType === "sqlite" ? "请填写 SQLite 文件路径"
          : normalizedType === "maxcompute" ? "请填写 ODPS / MaxCompute Project 名称"
          : normalizedType === "dataworks" ? "请填写 DataWorks Project 名称或 ID"
          : "请填写数据库名称",
        variant: "destructive",
      });
      return null;
    }
    if (normalizedType === "sqlite") {
      return { db_type: normalizedType, config: { database: trimmedDatabase } };
    }
    // MaxCompute：host → endpoint，database → project，user → access_id，password → access_key
    if (normalizedType === "maxcompute") {
      const endpoint = (dbConfig.host || "").trim();
      if (!endpoint) {
        toast({ description: "请填写 ODPS Endpoint 地址", variant: "destructive" });
        return null;
      }
      return {
        db_type: normalizedType,
        config: { host: endpoint, database: trimmedDatabase,
                  user: (dbConfig.user || "").trim(), password: dbConfig.password || "",
                  properties: (dbConfig.properties || "").trim(),
                  use_env_credentials: Boolean(dbConfig.use_env_credentials),
                  tunnel_endpoint: (dbConfig.tunnel_endpoint || "").trim(),
                  logview_host: (dbConfig.logview_host || "").trim(),
                  quota_name: (dbConfig.quota_name || "").trim(),
                  schema: (dbConfig.schema || "").trim(),
                  endpoint_mode: (dbConfig.endpoint_mode || "public").trim() },
      };
    }
    if (normalizedType === "dataworks") {
      const region = (dbConfig.host || dbConfig.region || "").trim();
      if (!region) {
        toast({ description: "请填写 DataWorks Region ID", variant: "destructive" });
        return null;
      }
      return {
        db_type: normalizedType,
        config: { host: region, region, database: trimmedDatabase,
                  user: (dbConfig.user || "").trim(), password: dbConfig.password || "",
                  properties: (dbConfig.properties || "").trim() },
      };
    }
    const host = (dbConfig.host || "").trim() || "localhost";
    const user = (dbConfig.user || "").trim();
    const port = (dbConfig.port || "").trim() || getDefaultPort(normalizedType);
    if (port && !/^\d+$/.test(port)) {
      toast({ description: "端口必须为数字", variant: "destructive" });
      return null;
    }
    return {
      db_type: normalizedType,
      config: { host, port, user, password: dbConfig.password || "", database: trimmedDatabase,
                properties: (dbConfig.properties || "").trim() },
    };
  }, [dbType, dbConfig, toast]);

  const fetchDatabaseNames = useCallback(async (options?: { silent?: boolean }) => {
    const normalizedType = normalizeDbType(dbType);
    const host = (dbConfig.host || "").trim() || "localhost";
    const user = (dbConfig.user || "").trim();
    const port = (dbConfig.port || "").trim() || getDefaultPort(normalizedType);
    const database = (dbConfig.database || "").trim();

    if (dbConfig.connection_mode === "hub" || normalizedType === "sqlite") {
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

    setIsLoadingDatabaseNames(true);
    setDatabaseListError("");
    try {
      const res = await fetchDatabase(API_URLS.DB_LIST, {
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
        setDbConfig((prev) => ({ ...prev, database: firstDatabaseName }));
      }
    } catch (error) {
      const rawMessage = error instanceof Error ? error.message : "无法获取数据库列表";
      if (rawMessage === "stale_database_request") return;
      const { cleanMessage, commands } = parseDockerFix(rawMessage);
      setAvailableDatabaseNames([]);
      setDatabaseListError(cleanMessage);
      if (!options?.silent) {
        toast({ description: `获取数据库列表失败: ${cleanMessage}`, variant: "destructive" });
        if (commands.length > 0) {
          notifyDockerFix({ title: "获取数据库列表失败", message: cleanMessage, commands });
        }
      }
    } finally {
      setIsLoadingDatabaseNames(false);
    }
  }, [dbType, dbConfig, toast]);

  const fetchMaxComputeTables = useCallback(async (query = "", offset = 0) => {
    const payload = buildPayload();
    if (!payload || normalizeDbType(dbType) !== "maxcompute") return;
    setIsLoadingMaxComputeTables(true);
    setMaxComputeTableError("");
    try {
      const response = await fetchDatabase(API_URLS.DB_TABLES, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ ...payload, query: query.trim(), offset, limit: 50 }),
      });
      const data = await response.json();
      if (!data.success) throw new Error(data.message || "无法读取 MaxCompute 表名");
      setMaxComputeTables(Array.isArray(data.tables) ? data.tables : []);
      setMaxComputeTableTotal(Number(data.total_available || 0));
      setMaxComputeTableMatched(Number(data.total_matched || 0));
      setMaxComputeTableOffset(Number(data.offset || 0));
    } catch (error) {
      const rawMessage = error instanceof Error ? error.message : "无法读取 MaxCompute 表名";
      if (rawMessage === "stale_database_request") return;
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
    onMutate: () => { setIsDbTested(false); },
    mutationFn: async () => {
      const payload = buildPayload();
      if (!payload) throw new Error("invalid_payload");
      const res = await fetchDatabase(API_URLS.DB_TEST, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
      });
      const data = await res.json();
      if (!data.success) {
        throw new Error(resourceErrorMessage(data, "数据库连接测试失败，请检查连接权限。"));
      }
      return data;
    },
    onSuccess: (data) => {
      const isMc = normalizeDbType(dbType) === "maxcompute";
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
      setIsDbTested(data.query_ok !== false && data.metadata_readable !== false && (!data.verification || data.verification.status === "passed"));
      void fetchDatabaseNames({ silent: true });
      if (isMc) {
        setMaxComputeTableTotal(Number(data.table_count || 0));
        void fetchMaxComputeTables("", 0);
      }
    },
    onError: (error) => {
      if (error.message === "stale_database_request") return;
      setIsDbTested(false);
      if (error.message !== "invalid_payload") {
        reportDbError(error, "连接失败");
      }
    },
  });

  const generateSqlMutation = useMutation({
    mutationFn: async () => {
      const payload = buildPayload();
      if (!payload) throw new Error("invalid_payload");
      const res = await fetchDatabase(API_URLS.DB_GENERATE_SQL, {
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

      const res = await fetchDatabase(API_URLS.DB_EXECUTE, {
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

      const res = await fetchDatabase(API_URLS.DB_EXECUTE, {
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

      const res = await fetchDatabase(API_URLS.DB_CONTEXT_LOAD, {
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

      const res = await fetchDatabase(API_URLS.DB_SCHEMA_GRAPH, {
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
    setIsDbTested(false);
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
    setIsDbTested(false);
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

  useEffect(() => {
    const normalizedType = normalizeDbType(dbType);
    if (dbConfig.connection_mode === "hub" || normalizedType === "sqlite") {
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
    if (!testConnectionMutation.isPending) testConnectionMutation.mutate();
  }, [testConnectionMutation]);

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
    applyHubVerification,
    clearHubVerification,
  };
}
