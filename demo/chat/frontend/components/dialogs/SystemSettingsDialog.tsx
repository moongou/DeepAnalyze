"use client";
import { DatasetExportFormat } from "./DatasetExportFormat";
import type { DatasetExportFormat as ExportFormat } from "@/lib/dataset-export";
import { useCallback, useEffect, useMemo, useState } from "react";
import { useToast } from "@/hooks/use-toast";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Switch } from "@/components/ui/switch";
import { Label } from "@/components/ui/label";
import { Textarea } from "@/components/ui/textarea";
import { RadioGroup, RadioGroupItem } from "@/components/ui/radio-group";
import { Dialog, DialogContent, DialogHeader, DialogTitle, DialogDescription, DialogFooter } from "@/components/ui/dialog";
import {
  AlertDialog,
  AlertDialogAction,
  AlertDialogCancel,
  AlertDialogContent,
  AlertDialogDescription,
  AlertDialogFooter,
  AlertDialogHeader,
  AlertDialogTitle,
} from "@/components/ui/alert-dialog";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { ResizablePanelGroup, ResizablePanel, ResizableHandle } from "@/components/ui/resizable";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { API_URLS, MODEL_CONFIG_ROLE_OPTIONS, MODEL_PROVIDER_PRESETS, MODEL_PROVIDER_TYPE_OPTIONS, parseModelHeadersInput, stringifyModelHeaders, isModelProviderEnabled, getModelConnectionDot, getModelProviderFamilyLabel, cloneModelProviderConfig, type ModelConfigRole, type ModelConnectionDot, type ModelProviderConfig, type StartupMode } from "@/lib/config";
import { isSuperUserUsername } from "@/lib/userRoles";
import {
  isDbConnectionDirty,
  isDbConnectionTargetChanged,
  isDbConnectionTested,
  type DbConfig,
  type DbConnectionEntry,
  type SavedDatabaseConnection,
  readModeFromProperties,
  MAXCOMPUTE_PAGE_SIZES,
} from "@/lib/database-connections";
import { Database, RefreshCw, Sparkles, Play, HelpCircle, Search, Plus, Trash2, Pencil, XCircle } from "lucide-react";
import {
  AnalysisHistorySettingsPanel,
  type AnalysisHistoryEvent,
  type AnalysisHistoryRunSummary,
  type AnalysisHistorySettings,
} from "./AnalysisHistorySettingsPanel";
import {
  type DataDictionaryKnowledgeEntry,
} from "./DataDictionarySettingsPanel";
import {
  MarketplaceSettingsPanel,
  type MarketplaceCatalog,
  type MarketplaceInstallOptions,
  type MarketplaceItemType,
  type MarketplaceSkillDraft,
} from "./MarketplaceSettingsPanel";
import { UserLoginActivityPanel } from "./UserLoginActivityPanel";
import { BusinessKnowledgePanel } from "./BusinessKnowledgePanel";
import { ConfirmedDictionaryPanel } from "./ConfirmedDictionaryPanel";
import { CurrentDatabaseKnowledgePanel } from "./CurrentDatabaseKnowledgePanel";
import { DatabaseTablePreview } from "./DatabaseTablePreview";
import { DatabaseKnowledgeReconciliation } from "./DatabaseKnowledgeReconciliation";
import { TableSearchPanel } from "./TableSearchPanel";
import { TableDescriptionPanel } from "./TableDescriptionPanel";
import { TacticsPanel } from "../tactics/TacticsPanel";

import { RuntimeDiagnosticsPanel } from "./RuntimeDiagnosticsPanel";

export type SystemSettingsTab = "model" | "database" | "knowledge" | "history" | "dictionary" | "tactics" | "marketplace" | "loginActivity" | "runtime";


interface CaseFindingReportOutputConfig {
  report_root_dir: string;
  subfolder_template: string;
  filename_template: string;
  task_interval_seconds: number;
  continue_on_failure: boolean;
  environment_check_required: boolean;
}

interface OnyxConfig {
  enabled: boolean;
  base_url: string;
  api_key: string;
  search_path: string;
  has_api_key: boolean;
}

interface DifyConfig {
  enabled: boolean;
  base_url: string;
  api_key: string;
  resource_mode: "auto" | "workflow" | "dataset";
  workflow_id: string;
  dataset_id: string;
  has_api_key: boolean;
}

export interface KnowledgeConnectorConfig {
  id: string;
  type: string;
  label: string;
  description: string;
  category?: string;
  enabled: boolean;
  base_url: string;
  api_key: string;
  has_api_key: boolean;
  search_path: string;
  health_path: string;
  query_path: string;
  workflow_id: string;
  dataset_id: string;
  resource_mode: "auto" | "workflow" | "dataset";
  host: string;
  port: string;
  database: string;
  username: string;
  password: string;
  has_password: boolean;
  collection_name: string;
  index_name: string;
  transport: "http" | "sse" | "stdio";
  notes: string;
}

export interface KnowledgeConnectorDiscoveryOption {
  value: string;
  label: string;
  description?: string;
}

export interface KnowledgeConnectorDiscoveryField {
  label: string;
  options: KnowledgeConnectorDiscoveryOption[];
  placeholder?: string;
  allow_manual_input?: boolean;
}

export type KnowledgeConnectorDiscoveryMap = Record<string, {
  provider?: string;
  fields?: Record<string, KnowledgeConnectorDiscoveryField>;
  message?: string;
}>;

interface ModelTestStatus {
  status: string;
  message: string;
  testedAt: string | null;
  latencyMs?: number | null;
  responseExcerpt?: string;
}

interface ModelRolePanelState {
  config: ModelProviderConfig;
  showRawModelHeaders: boolean;
  modelHeadersInput: string;
  availableModels: string[];
  isFetchingModelList: boolean;
  isTestingModelConnection: boolean;
  modelTestStatus: ModelTestStatus;
  savedModels: ModelProviderConfig[];
  selectedId: string;
}

interface SystemSettingsDialogProps {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  startupMode: StartupMode;
  systemSettingsTab: SystemSettingsTab;
  setSystemSettingsTab: (tab: SystemSettingsTab) => void;
  // Model tab
  modelRoleStates: Record<ModelConfigRole, ModelRolePanelState>;
  setModelProviderConfigByRole: (role: ModelConfigRole, value: React.SetStateAction<ModelProviderConfig>) => void;
  applyModelPresetForRole: (role: ModelConfigRole, presetId: string) => void;
  setShowRawModelHeadersByRole: (role: ModelConfigRole, value: boolean) => void;
  setModelHeadersInputByRole: (role: ModelConfigRole, value: string) => void;
  handleFetchModelListForRole: (role: ModelConfigRole, configOverride?: ModelProviderConfig | null) => void;
  handleTestModelConnectionForRole: (role: ModelConfigRole, configOverride?: ModelProviderConfig | null) => void;
  handleSaveModelConfigForRole: (role: ModelConfigRole) => void;
  handleSaveModelAsForRole: (role: ModelConfigRole, name: string, configOverride?: ModelProviderConfig | null) => Promise<{ ok: boolean; message: string }>;
  handleSaveModelEditForRole: (role: ModelConfigRole, modelId: string, config: ModelProviderConfig) => Promise<{ ok: boolean; message: string }>;
  handleToggleModelEnabledForRole: (role: ModelConfigRole, modelId: string, enabled: boolean) => void;
  handleApplySavedModelForRole: (role: ModelConfigRole, modelId: string) => void;
  handleDeleteSavedModelForRole: (role: ModelConfigRole, modelId: string) => void;
  handleTestSavedModelForRole: (role: ModelConfigRole, modelId: string) => void;
  // Database tab
  dbType: string;
  handleDbTypeChange: (type: string) => void;
  dbConfig: DbConfig;
  setDbConfig: (config: DbConfig) => void;
  getDefaultPort: (type: string) => string;
  availableDatabaseNames: string[];
  isLoadingDatabaseNames: boolean;
  databaseListError: string;
  maxComputeTables: Array<{ name: string; display_name: string }>;
  maxComputeTableTotal: number;
  maxComputeTableMatched: number;
  maxComputeTableOffset: number;
  maxComputeTableLimit: number;
  setMaxComputeTableLimit: (limit: number) => void;
  isLoadingMaxComputeTables: boolean;
  maxComputeTableError: string;
  handleFetchMaxComputeTables: (query?: string, offset?: number) => void;
  dbContextSummary: string;
  dbKnowledgeSummary: string;
  dbKnowledgeUpdatedAt: string | null;
  isLoadingDbContext: boolean;
  handleLoadDbContext: () => void;
  handleFetchDatabaseNames: () => void;
  handleTestConnection: () => void;
  isTestingDb: boolean;
  isDbTested: boolean;
  dbPrompt: string;
  setDbPrompt: (v: string) => void;
  handleGenerateSql: () => void;
  isGeneratingSql: boolean;
  dbGeneratedSql: string;
  setDbGeneratedSql: (v: string) => void;
  dbDatasetName: string;
  setDbDatasetName: (v: string) => void;
  dbExportFormat: ExportFormat;
  setDbExportFormat: (format: ExportFormat) => void;
  dbExecuteMode: "overwrite" | "append";
  setDbExecuteMode: (v: any) => void;
  dbPreviewColumns: string[];
  dbPreviewRows: Record<string, unknown>[];
  dbPreviewRowCount: number;
  dbPreviewTruncated: boolean;
  dbPreviewMaxRows: number;
  handlePreviewSql: () => void;
  isPreviewingDbSql: boolean;
  handleExecuteDbSql: () => void;
  isExecutingDbSql: boolean;
  handleSaveDatabaseConfig: () => void;
  savedDbConnections: SavedDatabaseConnection[];
  selectedDbSourceIds: string[];
  handleToggleSavedDbSourceSelection: (connectionId: string, checked: boolean) => void;
  handleDeleteSavedDbConnection: (connectionId: string) => void;
  deletingDbConnectionId: string | null;
  // 每一路连接各自保存类型和参数；表单显示当前选中的这一路
  dbConnections: DbConnectionEntry[];
  activeDbConnectionId: string;
  handleSelectDbConnection: (connectionId: string) => void;
  handleCreateDbConnection: () => void;
  handleRenameDbConnection: (label: string) => void;
  handleRevertDbConnection: (connectionId: string) => void;
  // Analysis history tab
  analysisHistorySettings: AnalysisHistorySettings;
  setAnalysisHistorySettings: React.Dispatch<React.SetStateAction<AnalysisHistorySettings>>;
  analysisHistoryRuns: AnalysisHistoryRunSummary[];
  analysisHistoryStats: { total: number; completed: number; failed: number; warning: number };
  selectedAnalysisHistoryRun: AnalysisHistoryRunSummary | null;
  analysisHistoryEvents: AnalysisHistoryEvent[];
  isLoadingAnalysisHistory: boolean;
  isLoadingAnalysisHistoryDetail: boolean;
  isSavingAnalysisHistorySettings: boolean;
  isDeletingAnalysisHistory: boolean;
  handleRefreshAnalysisHistory: () => void;
  handleSelectAnalysisHistoryRun: (runId: string) => void;
  handleSaveAnalysisHistorySettings: () => void;
  handleDeleteAnalysisHistorySessions: (sessionIds: string[]) => void;
  configSnapshots: Array<{
    id: string;
    name: string;
    created_at: string;
    updated_at: string;
    file_count: number;
    paths: string[];
  }>;
  isLoadingConfigSnapshots: boolean;
  isSavingConfigSnapshot: boolean;
  loadingConfigSnapshotId: string | null;
  deletingConfigSnapshotId: string | null;
  handleRefreshConfigSnapshots: () => void;
  handleSaveConfigSnapshot: (name?: string) => void;
  handleLoadConfigSnapshot: (snapshotId: string) => void;
  handleDeleteConfigSnapshot: (snapshotId: string) => void;
  // Data dictionary tab
  dataDictionaryEntries: DataDictionaryKnowledgeEntry[];
  dataDictionaryTotal: number;
  isLoadingDataDictionary: boolean;
  isDeletingDataDictionary: boolean;
  isImportingDataDictionary: boolean;
  handleRefreshDataDictionary: () => void;
  handleDeleteDataDictionaryEntries: (ids: string[]) => Promise<void>;
  handleSaveDataDictionaryEntry: (id: string, aiUnderstanding: string) => Promise<void>;
  handleImportDataDictionaryFile: (file: File) => Promise<void>;
  // Knowledge tab
  isLoadingKnowledgeConfig: boolean;
  loadKnowledgeConfig: () => void;
  knowledgeBaseEnabled: boolean;
  setKnowledgeBaseEnabled: (v: boolean) => void;
  yutuRecords: any[];
  currentUser: string | null;
  isRecordingKnowledge: boolean;
  knowledgePreferredView: "html" | "table";
  setKnowledgePreferredView: (v: "html" | "table") => void;
  showKnowledgeHints: boolean;
  setShowKnowledgeHints: (v: boolean) => void;
  autoOpenYutuAfterAnalysis: boolean;
  setAutoOpenYutuAfterAnalysis: (v: boolean) => void;
  externalKnowledgeEnabled: boolean;
  setExternalKnowledgeEnabled: (v: boolean) => void;
  onyxConfig: OnyxConfig;
  setOnyxConfig: React.Dispatch<React.SetStateAction<OnyxConfig>>;
  difyConfig: DifyConfig;
  setDifyConfig: React.Dispatch<React.SetStateAction<DifyConfig>>;
  knowledgeConnectors: KnowledgeConnectorConfig[];
  setKnowledgeConnectors: React.Dispatch<React.SetStateAction<KnowledgeConnectorConfig[]>>;
  knowledgeConnectorDiscovery: KnowledgeConnectorDiscoveryMap;
  knowledgeTestResults: Record<string, { status: string; message: string; tested_at: string | null }>;
  handleTestKnowledgeProvider: (provider: string) => void;
  knowledgeTestTarget: string | null;
  isSavingKnowledgeConfig: boolean;
  handleSaveKnowledgeConfig: () => void;
  knowledgeSettingsLoaded: boolean;
  marketplaceCatalog: MarketplaceCatalog | null;
  isLoadingMarketplace: boolean;
  isMarketplaceActionPending: boolean;
  handleRefreshMarketplace: () => void;
  handleInstallMarketplaceItem: (itemType: MarketplaceItemType, itemId: string, options?: MarketplaceInstallOptions) => void;
  handleUpdateMarketplaceItemStatus: (itemType: MarketplaceItemType, itemId: string, status: "installed" | "disabled") => void;
  handleUninstallMarketplaceItem: (itemType: MarketplaceItemType, itemId: string) => void;
  handleRegisterMarketplaceSkill: (draft: MarketplaceSkillDraft) => void;
}

const DB_TYPES = [
  { id: "mysql", label: "MySQL", icon: "🐬" },
  { id: "gbase", label: "GBase 8a", icon: "🧱" },
  { id: "rds_mysql", label: "阿里云 RDS MySQL", icon: "☁️" },
  { id: "rds_postgresql", label: "阿里云 RDS PostgreSQL", icon: "☁️" },
  { id: "polardb_mysql", label: "PolarDB MySQL", icon: "💠" },
  { id: "polardb_postgresql", label: "PolarDB PostgreSQL", icon: "💠" },
  { id: "analyticdb_mysql", label: "AnalyticDB MySQL / ADS", icon: "📊" },
  { id: "analyticdb_postgresql", label: "AnalyticDB PostgreSQL / ADS", icon: "📊" },
  { id: "mssql", label: "SQL Server", icon: "🪟" },
  { id: "postgresql", label: "PostgreSQL", icon: "🐘" },
  { id: "maxcompute", label: "ODPS / MaxCompute", icon: "☁️" },
  { id: "oracle", label: "Oracle", icon: "🏢" },
  { id: "sqlite", label: "SQLite", icon: "📂" },
  { id: "dataworks", label: "DataWorks API", icon: "🧭" },
  { id: "clickhouse", label: "ClickHouse", icon: "🖱️" },
  { id: "mongodb", label: "MongoDB", icon: "🍃" },
];

const ENDPOINT_STYLE_DB_TYPES = new Set(["maxcompute", "dataworks"]);
const JDBC_PROPERTY_DB_TYPES = new Set(["gbase", "rds_mysql", "rds_postgresql", "polardb_mysql", "polardb_postgresql", "analyticdb_mysql", "analyticdb_postgresql", "clickhouse", "mongodb"]);

const getDbHostLabel = (type: string) => type === "maxcompute" ? "ODPS Endpoint 地址" : type === "dataworks" ? "Region ID" : "主机名 / 地址";
const getDbHostPlaceholder = (type: string) => type === "maxcompute"
  ? "https://service.cn-hangzhou.maxcompute.aliyun.com/api"
  : type === "dataworks"
    ? "cn-hangzhou"
    : "localhost";
const getDbUserLabel = (type: string) => ENDPOINT_STYLE_DB_TYPES.has(type) ? "Access Key ID" : "用户名";
const getDbPasswordLabel = (type: string) => ENDPOINT_STYLE_DB_TYPES.has(type) ? "Access Key Secret" : "密码";
const getDbNameLabel = (type: string) => type === "sqlite" ? "SQLite 文件绝对路径" : type === "maxcompute" ? "ODPS Project 名称" : type === "dataworks" ? "DataWorks Project 名称 / ID" : "数据库名称";

const getConnectionSummary = (connection: DbConnectionEntry) => {
  const { dbType, config } = connection;
  if (dbType === "sqlite") return `文件: ${config.database || "(未填写)"}`;
  if (ENDPOINT_STYLE_DB_TYPES.has(dbType)) return `${config.host || "(未填写)"} / ${config.database || "(未填写)"}`;
  return `${config.host || "localhost"}:${config.port || "default"}/${config.database || "(未填写)"}`;
};

const dbConnectionStateBadges = (connection: DbConnectionEntry) => {
  const dirty = isDbConnectionDirty(connection);
  const tone = dirty
    ? "border-amber-300 bg-amber-50 text-amber-800 dark:border-amber-900 dark:bg-amber-950/40 dark:text-amber-200"
    : "border-gray-200 bg-gray-50 text-gray-600 dark:border-gray-700 dark:bg-gray-900 dark:text-gray-300";
  return (
    <>
      <span className={`rounded border px-1.5 py-0.5 ${tone}`}>
        {!connection.saved ? "未保存" : dirty ? "已修改" : "已保存"}
      </span>
      {isDbConnectionTested(connection) ? (
        <span className="rounded border border-emerald-300 bg-emerald-50 px-1.5 py-0.5 text-emerald-700 dark:border-emerald-900 dark:bg-emerald-950/40 dark:text-emerald-300">
          测试通过
        </span>
      ) : null}
    </>
  );
};
const KB_CONNECTORS_WITH_BASE_URL = new Set(["ragflow", "fastgpt", "flowise", "qdrant", "weaviate", "elasticsearch", "generic_http", "mcp", "milvus"]);
const KB_CONNECTORS_WITH_API_KEY = new Set(["ragflow", "fastgpt", "flowise", "qdrant", "weaviate", "elasticsearch", "generic_http", "mcp", "milvus"]);
const KB_CONNECTORS_WITH_HOST_PORT = new Set(["milvus", "pgvector"]);
const KB_CONNECTORS_WITH_DATABASE = new Set(["pgvector"]);
const KB_CONNECTORS_WITH_USERNAME = new Set(["milvus", "pgvector"]);
const KB_CONNECTORS_WITH_PASSWORD = new Set(["milvus", "pgvector"]);
const KB_CONNECTORS_WITH_COLLECTION = new Set(["qdrant", "milvus", "weaviate", "pgvector"]);
const KB_CONNECTORS_WITH_INDEX = new Set(["elasticsearch"]);
const KB_CONNECTORS_WITH_HEALTH_PATH = new Set(["ragflow", "fastgpt", "flowise", "generic_http", "mcp"]);
const KB_CONNECTORS_WITH_QUERY_PATH = new Set(["ragflow", "fastgpt", "flowise", "generic_http", "mcp"]);

const MODEL_DOT_COLORS: Record<ModelConnectionDot, string> = {
  green: "bg-green-500",
  red: "bg-red-500",
  blue: "bg-blue-500",
  gray: "bg-gray-300 dark:bg-gray-600",
};

const MODEL_DOT_LABELS: Record<ModelConnectionDot, string> = {
  green: "已连通且有回传",
  red: "测试失败，无响应",
  blue: "未经测试",
  gray: "尚未测试",
};

interface ModelRecommendationItem {
  modelName: string;
  score: number;
  reasons: string[];
}

interface ModelRecommendationRule {
  keywords: string[];
  score: number;
  reason: string;
}

const MODEL_ROLE_RECOMMENDATION_RULES: Record<ModelConfigRole, {
  summary: string;
  positive: ModelRecommendationRule[];
  negative: ModelRecommendationRule[];
  fallbackReason: string;
}> = {
  analysis: {
    summary: "优先推荐适合主分析、推理和结论生成的对话/指令模型。",
    positive: [
      { keywords: ["chat", "instruct", "assistant"], score: 32, reason: "带有对话或指令跟随特征，适合作为主分析模型" },
      { keywords: ["reason", "thinking", "r1", "sonnet", "opus"], score: 28, reason: "名称显示出推理取向，更适合复杂分析任务" },
      { keywords: ["gpt", "claude", "gemini", "qwen", "glm", "kimi", "doubao", "ernie"], score: 16, reason: "属于通用分析/生成模型家族，适合作为候选主模型" },
      { keywords: ["max", "plus", "pro", "turbo", "flash", "128k", "200k", "32k"], score: 10, reason: "通常具备更强能力或更长上下文，更适合主分析链路" },
    ],
    negative: [
      { keywords: ["embedding", "embed", "rerank", "bge", "e5", "gte", "m3e", "voyage"], score: -90, reason: "更像向量/召回模型，不适合直接承担主分析生成" },
      { keywords: ["tts", "whisper", "speech", "asr"], score: -60, reason: "偏语音能力，不适合作为主分析模型" },
    ],
    fallbackReason: "未命中明显专用特征，按通用生成模型候选保留。",
  },
  vector: {
    summary: "优先推荐适合语义向量、召回和相似度计算的 embedding 模型。",
    positive: [
      { keywords: ["embedding", "embed", "text-embedding"], score: 50, reason: "明确是 embedding 命名，优先用于向量检索" },
      { keywords: ["bge", "e5", "gte", "m3e", "jina", "voyage", "bce"], score: 38, reason: "属于常见向量/检索模型家族，更适合作为向量模型" },
      { keywords: ["multilingual", "large", "base", "small", "v3", "m3"], score: 8, reason: "名称显示为向量系列规格，可作为细分候选" },
    ],
    negative: [
      { keywords: ["chat", "instruct", "assistant", "reason", "sonnet", "opus", "gpt", "claude", "gemini", "qwen-max"], score: -70, reason: "更像对话/推理模型，不宜优先承担向量检索" },
      { keywords: ["ocr", "vision", "vl", "parser", "parse", "pdf"], score: -40, reason: "更偏解析或多模态理解，不是典型向量模型" },
    ],
    fallbackReason: "未命中典型 embedding 特征，保留为兜底候选但建议谨慎使用。",
  },
  parsing: {
    summary: "优先推荐适合 PDF、OCR、图文理解和结构化抽取的解析模型。",
    positive: [
      { keywords: ["vision", "vl", "ocr", "omni", "doc", "document", "pdf", "parser", "parse", "visual"], score: 42, reason: "名称显示具备文档、OCR 或多模态解析取向" },
      { keywords: ["4o", "gemini", "claude", "sonnet", "qwen-vl", "qvq"], score: 24, reason: "常用于复杂文档/多模态理解，适合作为解析候选" },
      { keywords: ["pro", "max", "turbo", "flash"], score: 8, reason: "通常具备更稳定或更快的解析能力，可优先尝试" },
      { keywords: ["gpt", "qwen"], score: 6, reason: "可作为通用解析兜底模型，用于纯文本抽取或半结构化清洗" },
    ],
    negative: [
      { keywords: ["embedding", "embed", "rerank", "bge", "e5", "gte", "m3e", "voyage"], score: -85, reason: "更像向量模型，不适合承担文档解析/OCR" },
      { keywords: ["tts", "whisper", "speech", "asr"], score: -55, reason: "偏语音识别，不适合文档解析链路" },
    ],
    fallbackReason: "未命中明显多模态/解析特征，按通用文本解析兜底候选保留。",
  },
};

function dedupeRecommendationReasons(reasons: string[]): string[] {
  return Array.from(new Set(reasons.map((item) => item.trim()).filter(Boolean)));
}

function buildModelRecommendations(role: ModelConfigRole, models: string[]): ModelRecommendationItem[] {
  const rules = MODEL_ROLE_RECOMMENDATION_RULES[role];
  const uniqueModels = Array.from(new Set(models.map((item) => String(item || "").trim()).filter(Boolean)));

  return uniqueModels
    .map((modelName) => {
      const normalized = modelName.toLowerCase();
      let score = 0;
      const reasons: string[] = [];

      for (const rule of rules.positive) {
        if (rule.keywords.some((keyword) => normalized.includes(keyword.toLowerCase()))) {
          score += rule.score;
          reasons.push(rule.reason);
        }
      }

      for (const rule of rules.negative) {
        if (rule.keywords.some((keyword) => normalized.includes(keyword.toLowerCase()))) {
          score += rule.score;
          reasons.push(rule.reason);
        }
      }

      if (!reasons.length) {
        reasons.push(rules.fallbackReason);
      }

      return {
        modelName,
        score,
        reasons: dedupeRecommendationReasons(reasons),
      } satisfies ModelRecommendationItem;
    })
    .sort((left, right) => right.score - left.score || left.modelName.localeCompare(right.modelName))
    .slice(0, 5);
}

function getRecommendationLevel(score: number) {
  if (score >= 45) return "高度推荐";
  if (score >= 18) return "推荐";
  if (score >= 0) return "可尝试";
  return "谨慎使用";
}

export function SystemSettingsDialog({
  open, onOpenChange, startupMode, systemSettingsTab, setSystemSettingsTab,
  modelRoleStates, setModelProviderConfigByRole, applyModelPresetForRole,
  setShowRawModelHeadersByRole, setModelHeadersInputByRole,
  handleFetchModelListForRole, handleTestModelConnectionForRole, handleSaveModelConfigForRole,
  handleSaveModelAsForRole, handleSaveModelEditForRole, handleToggleModelEnabledForRole, handleApplySavedModelForRole,
  handleDeleteSavedModelForRole, handleTestSavedModelForRole,
  dbType, handleDbTypeChange, dbConfig, setDbConfig, getDefaultPort,
  availableDatabaseNames, isLoadingDatabaseNames, databaseListError,
  maxComputeTables, maxComputeTableTotal, maxComputeTableMatched, maxComputeTableOffset,
  maxComputeTableLimit, setMaxComputeTableLimit,
  isLoadingMaxComputeTables, maxComputeTableError, handleFetchMaxComputeTables,
  dbContextSummary, dbKnowledgeSummary, dbKnowledgeUpdatedAt,
  isLoadingDbContext, handleLoadDbContext, handleFetchDatabaseNames,
  handleTestConnection, isTestingDb, isDbTested,
  dbPrompt, setDbPrompt, handleGenerateSql, isGeneratingSql,
  dbGeneratedSql, setDbGeneratedSql, dbDatasetName, setDbDatasetName,
  dbExecuteMode, setDbExecuteMode, dbExportFormat, setDbExportFormat,
  dbPreviewColumns, dbPreviewRows, dbPreviewRowCount, dbPreviewTruncated, dbPreviewMaxRows,
  handlePreviewSql, isPreviewingDbSql,
  handleExecuteDbSql, isExecutingDbSql,
  handleSaveDatabaseConfig,
  savedDbConnections, selectedDbSourceIds,
  handleToggleSavedDbSourceSelection, handleDeleteSavedDbConnection,
  deletingDbConnectionId,
  dbConnections, activeDbConnectionId,
  handleSelectDbConnection, handleCreateDbConnection, handleRenameDbConnection, handleRevertDbConnection,
  analysisHistorySettings, setAnalysisHistorySettings,
  analysisHistoryRuns, analysisHistoryStats,
  selectedAnalysisHistoryRun, analysisHistoryEvents,
  isLoadingAnalysisHistory, isLoadingAnalysisHistoryDetail,
  isSavingAnalysisHistorySettings, isDeletingAnalysisHistory,
  handleRefreshAnalysisHistory, handleSelectAnalysisHistoryRun, handleSaveAnalysisHistorySettings, handleDeleteAnalysisHistorySessions,
  configSnapshots, isLoadingConfigSnapshots, isSavingConfigSnapshot, loadingConfigSnapshotId, deletingConfigSnapshotId,
  handleRefreshConfigSnapshots, handleSaveConfigSnapshot, handleLoadConfigSnapshot, handleDeleteConfigSnapshot,
  dataDictionaryEntries, dataDictionaryTotal,
  isLoadingDataDictionary, isDeletingDataDictionary, isImportingDataDictionary,
  handleRefreshDataDictionary, handleDeleteDataDictionaryEntries, handleSaveDataDictionaryEntry, handleImportDataDictionaryFile,
  isLoadingKnowledgeConfig, loadKnowledgeConfig,
  knowledgeBaseEnabled, setKnowledgeBaseEnabled,
  yutuRecords, currentUser, isRecordingKnowledge,
  knowledgePreferredView, setKnowledgePreferredView,
  showKnowledgeHints, setShowKnowledgeHints,
  autoOpenYutuAfterAnalysis, setAutoOpenYutuAfterAnalysis,
  externalKnowledgeEnabled, setExternalKnowledgeEnabled,
  onyxConfig, setOnyxConfig, difyConfig, setDifyConfig,
  knowledgeConnectors, setKnowledgeConnectors, knowledgeConnectorDiscovery,
  knowledgeTestResults, handleTestKnowledgeProvider, knowledgeTestTarget,
  isSavingKnowledgeConfig, handleSaveKnowledgeConfig, knowledgeSettingsLoaded,
  marketplaceCatalog, isLoadingMarketplace, isMarketplaceActionPending,
  handleRefreshMarketplace, handleInstallMarketplaceItem, handleUpdateMarketplaceItemStatus,
  handleUninstallMarketplaceItem, handleRegisterMarketplaceSkill,
}: SystemSettingsDialogProps) {
  const { toast } = useToast();
  const [showOdpsHelp, setShowOdpsHelp] = useState(false);
  // “连接属性”里写的读取方式只用来提示：下拉框选了具体方式后，以选中的为准
  const propertyReadMode = dbType === "maxcompute" ? readModeFromProperties(dbConfig.properties) : "";
  const [maxComputeTableQuery, setMaxComputeTableQuery] = useState("");
  const isSuperUser = isSuperUserUsername(currentUser);

  const [activeModelRole, setActiveModelRole] = useState<ModelConfigRole>("analysis");
  const availablePresets = useMemo(
    () =>
      startupMode === "cpu_only"
        ? MODEL_PROVIDER_PRESETS.filter((preset) => !preset.isLocal)
        : MODEL_PROVIDER_PRESETS,
    [startupMode]
  );
  const activeModelRoleState = modelRoleStates[activeModelRole];
  const activeModelProviderConfig = activeModelRoleState.config;
  const [reportOutputConfig, setReportOutputConfig] = useState<CaseFindingReportOutputConfig>({
    report_root_dir: "deliveries/case-finding",
    subfolder_template: "{date}/{mode}",
    filename_template: "{date}_{task_index}_{task_name}",
    task_interval_seconds: 15,
    continue_on_failure: true,
    environment_check_required: true,
  });
  const [isLoadingReportOutputConfig, setIsLoadingReportOutputConfig] = useState(false);
  const [isSavingReportOutputConfig, setIsSavingReportOutputConfig] = useState(false);
  const [reportOutputMessage, setReportOutputMessage] = useState("");
  const activeModelRecommendations = useMemo(
    () => buildModelRecommendations(activeModelRole, activeModelRoleState.availableModels),
    [activeModelRole, activeModelRoleState.availableModels]
  );
  const [saveAsOpen, setSaveAsOpen] = useState(false);
  const [saveAsName, setSaveAsName] = useState("");
  const [saveAsMessage, setSaveAsMessage] = useState<string | null>(null);
  const [isSavingAs, setIsSavingAs] = useState(false);
  const activeSavedModels = activeModelRoleState.savedModels;
  const enabledSavedModelCount = activeSavedModels.filter((item) => isModelProviderEnabled(item)).length;

  // ===== 编辑态（草稿隔离）：编辑已保存模型时不影响当前启用模型，保存后生效 =====
  const [editingModelId, setEditingModelId] = useState<string | null>(null);
  const [draftConfig, setDraftConfig] = useState<ModelProviderConfig | null>(null);
  const [draftHeadersInput, setDraftHeadersInput] = useState("");
  const [editSaveMessage, setEditSaveMessage] = useState<string | null>(null);
  const [isCommittingEdit, setIsCommittingEdit] = useState(false);

  const exitEditMode = useCallback(() => {
    setEditingModelId(null);
    setDraftConfig(null);
    setDraftHeadersInput("");
    setEditSaveMessage(null);
  }, []);

  const enterEditMode = (modelId: string) => {
    const target = activeSavedModels.find((item) => item.id === modelId);
    if (!target) return;
    setEditingModelId(modelId);
    setDraftConfig(cloneModelProviderConfig(target));
    setDraftHeadersInput(stringifyModelHeaders(target.headers));
    setEditSaveMessage(null);
    setSaveAsOpen(false);
    setSaveAsMessage(null);
  };

  // 表单绑定目标：编辑中绑定草稿副本，平时绑定当前启用配置
  const formConfig = editingModelId && draftConfig ? draftConfig : activeModelProviderConfig;

  const updateFormConfig = (updater: (prev: ModelProviderConfig) => ModelProviderConfig) => {
    if (editingModelId && draftConfig) {
      setDraftConfig((prev) => updater(prev || draftConfig));
      return;
    }
    setModelProviderConfigByRole(activeModelRole, updater);
  };

  // 显示名称校验：必填，且不能与现有已保存模型重名（编辑时排除自身）
  const trimmedFormLabel = formConfig.label.trim();
  const labelDuplicate =
    trimmedFormLabel.length > 0 &&
    activeSavedModels.some(
      (item) =>
        item.id !== editingModelId &&
        String(item.label || "").trim().toLowerCase() === trimmedFormLabel.toLowerCase()
    );
  const labelInvalid = trimmedFormLabel.length === 0 || labelDuplicate;

  // 切换角色 / 关闭对话框时放弃未保存的编辑
  useEffect(() => {
    exitEditMode();
  }, [activeModelRole, exitEditMode]);

  useEffect(() => {
    if (!open) exitEditMode();
  }, [open, exitEditMode]);

  const commitModelSave = async () => {
    const targetLabel = String(
      (editingModelId && draftConfig ? draftConfig.label : activeModelProviderConfig.label) || ""
    ).trim();
    if (!targetLabel) {
      toast({ description: "显示名称为必填项，请填写后再保存。", variant: "destructive", placement: "system" });
      return;
    }
    const duplicate = activeSavedModels.some(
      (item) =>
        item.id !== editingModelId &&
        String(item.label || "").trim().toLowerCase() === targetLabel.toLowerCase()
    );
    if (duplicate) {
      toast({
        description: `显示名称“${targetLabel}”已存在，请使用不重复的名称。`,
        variant: "destructive",
        placement: "system",
      });
      return;
    }
    if (editingModelId && draftConfig) {
      setIsCommittingEdit(true);
      try {
        const result = await handleSaveModelEditForRole(activeModelRole, editingModelId, draftConfig);
        if (result.ok) {
          toast({ description: result.message, placement: "system" });
          exitEditMode();
        } else {
          setEditSaveMessage(result.message);
        }
      } finally {
        setIsCommittingEdit(false);
      }
      return;
    }
    await handleSaveModelConfigForRole(activeModelRole);
  };

  const commitSaveAs = async () => {
    setIsSavingAs(true);
    try {
      const result = await handleSaveModelAsForRole(
        activeModelRole,
        saveAsName,
        editingModelId ? draftConfig : undefined
      );
      setSaveAsMessage(result.message);
      if (result.ok) {
        setSaveAsName("");
        setSaveAsOpen(false);
        exitEditMode();
      }
    } finally {
      setIsSavingAs(false);
    }
  };

  useEffect(() => {
    if (!open || systemSettingsTab !== "database") {
      return;
    }
    let cancelled = false;
    const username = (currentUser || "default").trim() || "default";
    setIsLoadingReportOutputConfig(true);
    fetch(`${API_URLS.CASE_FINDING_REPORT_OUTPUT_CONFIG}?username=${encodeURIComponent(username)}`)
      .then((response) => response.json())
      .then((payload) => {
        if (cancelled || !payload?.success || !payload?.config) {
          return;
        }
        const config = payload.config as Partial<CaseFindingReportOutputConfig>;
        setReportOutputConfig((prev) => ({
          ...prev,
          report_root_dir: String(config.report_root_dir || prev.report_root_dir),
          subfolder_template: String(config.subfolder_template || prev.subfolder_template),
          filename_template: String(config.filename_template || prev.filename_template),
          task_interval_seconds: Number(config.task_interval_seconds ?? prev.task_interval_seconds) || 0,
          continue_on_failure: Boolean(config.continue_on_failure ?? prev.continue_on_failure),
          environment_check_required: Boolean(config.environment_check_required ?? prev.environment_check_required),
        }));
      })
      .catch(() => {
        if (!cancelled) setReportOutputMessage("观天数雨报告输出配置读取失败");
      })
      .finally(() => {
        if (!cancelled) setIsLoadingReportOutputConfig(false);
      });
    return () => {
      cancelled = true;
    };
  }, [currentUser, open, systemSettingsTab]);

  const handleSaveReportOutputConfig = async () => {
    const username = (currentUser || "default").trim() || "default";
    setIsSavingReportOutputConfig(true);
    setReportOutputMessage("");
    try {
      const response = await fetch(API_URLS.CASE_FINDING_REPORT_OUTPUT_CONFIG, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ username, ...reportOutputConfig }),
      });
      const payload = await response.json().catch(() => ({}));
      if (!response.ok || !payload?.success) {
        throw new Error(payload?.detail || payload?.message || "保存失败");
      }
      if (payload.config) {
        const config = payload.config as Partial<CaseFindingReportOutputConfig>;
        setReportOutputConfig((prev) => ({
          ...prev,
          report_root_dir: String(config.report_root_dir || prev.report_root_dir),
          subfolder_template: String(config.subfolder_template || prev.subfolder_template),
          filename_template: String(config.filename_template || prev.filename_template),
          task_interval_seconds: Number(config.task_interval_seconds ?? prev.task_interval_seconds) || 0,
          continue_on_failure: Boolean(config.continue_on_failure ?? prev.continue_on_failure),
          environment_check_required: Boolean(config.environment_check_required ?? prev.environment_check_required),
        }));
      }
      setReportOutputMessage("观天数雨报告输出配置已保存");
    } catch (error) {
      setReportOutputMessage(error instanceof Error ? error.message : "观天数雨报告输出配置保存失败");
    } finally {
      setIsSavingReportOutputConfig(false);
    }
  };

  const formattedDbKnowledgeUpdatedAt = dbKnowledgeUpdatedAt
    ? (() => {
        const parsed = new Date(dbKnowledgeUpdatedAt);
        if (Number.isNaN(parsed.getTime())) {
          return dbKnowledgeUpdatedAt;
        }
        return parsed.toLocaleString("zh-CN", { hour12: false });
      })()
    : "-";

  const updateKnowledgeConnector = <K extends keyof KnowledgeConnectorConfig>(
    connectorId: string,
    key: K,
    value: KnowledgeConnectorConfig[K],
  ) => {
    setKnowledgeConnectors((prev) => prev.map((connector) => (
      connector.id === connectorId ? { ...connector, [key]: value } : connector
    )));
  };

  const getKnowledgeConnectorTestLabel = (connectorId: string) => {
    const connector = knowledgeConnectors.find((item) => item.id === connectorId);
    return connector?.label || connectorId;
  };

  const getKnowledgeDiscoveryField = (connectorId: string, fieldName: string) => {
    return knowledgeConnectorDiscovery[connectorId]?.fields?.[fieldName];
  };

  const [pendingDeleteConnection, setPendingDeleteConnection] = useState<DbConnectionEntry | null>(null);

  const dbTypeMeta = useMemo(() => {
    const typeMap: Record<string, { label: string; icon: string }> = {};
    DB_TYPES.forEach((item) => {
      typeMap[item.id] = { label: item.label, icon: item.icon };
    });
    return typeMap;
  }, []);

  const selectedDbSourceIdSet = useMemo(() => new Set(selectedDbSourceIds), [selectedDbSourceIds]);
  const activeDbConnection = dbConnections.find((item) => item.id === activeDbConnectionId) ?? null;
  const activeSavedDbTypeLabels = useMemo(() => {
    const typeSet = new Set<string>();
    savedDbConnections.forEach((connection) => {
      if (selectedDbSourceIdSet.has(connection.id)) {
        typeSet.add(connection.dbType);
      }
    });
    return Array.from(typeSet)
      .map((type) => dbTypeMeta[type]?.label || type)
      .sort((left, right) => left.localeCompare(right, "zh-CN"));
  }, [dbTypeMeta, savedDbConnections, selectedDbSourceIdSet]);

  useEffect(() => {
    if (!isSuperUser && systemSettingsTab === "loginActivity") {
      setSystemSettingsTab("model");
    }
  }, [isSuperUser, setSystemSettingsTab, systemSettingsTab]);

  return (
    <>
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent className="dialog-page-like max-w-none w-auto h-auto p-0 overflow-hidden flex flex-col">
        <DialogHeader className="px-6 py-4 border-b">
          <DialogTitle className="flex items-center gap-2">
            <Database className="h-5 w-5 text-blue-600" />
            系统设置
          </DialogTitle>
          <DialogDescription>
            统一管理模型配置、数据库连接、知识库、数据字典与分析历史追踪设置。
          </DialogDescription>
        </DialogHeader>
        <div className="flex-1 min-h-0 overflow-hidden px-6 py-4">
          <Tabs value={systemSettingsTab} onValueChange={(value) => setSystemSettingsTab(value as SystemSettingsTab)} className="h-full flex flex-col">
            <TabsList className="flex h-auto w-full flex-wrap justify-start gap-1">
              <TabsTrigger value="model">模型设置</TabsTrigger>
              <TabsTrigger value="database">数据库设置</TabsTrigger>
              <TabsTrigger value="knowledge">知识库设置</TabsTrigger>
              <TabsTrigger value="marketplace">工具与技能</TabsTrigger>
              <TabsTrigger value="dictionary">数据字典</TabsTrigger>
              <TabsTrigger value="tactics">战法库与生成</TabsTrigger>
              <TabsTrigger value="history">分析历史</TabsTrigger>
              <TabsTrigger value="runtime">运行诊断</TabsTrigger>
              {isSuperUser ? <TabsTrigger value="loginActivity">登录管理</TabsTrigger> : null}
            </TabsList>

            <TabsContent value="tactics" className="mt-0 flex-1 min-h-0 overflow-hidden">
              <TacticsPanel key={currentUser || "guest"} currentUser={currentUser} />
            </TabsContent>

            <TabsContent value="runtime" className="mt-4 flex-1 overflow-y-auto">
              <RuntimeDiagnosticsPanel />
            </TabsContent>

            <TabsContent value="model" className="mt-4 flex-1 overflow-y-auto">
              <section className="space-y-4">
                {startupMode === "cpu_only" ? (
                  <div className="rounded-lg border border-amber-300 bg-amber-50 px-4 py-3 text-sm text-amber-900 dark:border-amber-500/40 dark:bg-amber-500/10 dark:text-amber-100">
                    当前服务以 ONLY CPU 模式启动。本地 MLX / vLLM 模型已禁用，请配置远程 API 模型后再开始分析。
                  </div>
                ) : null}

                <div className="rounded-lg border bg-white p-4 dark:bg-gray-950">
                  <div className="flex flex-col gap-3 lg:flex-row lg:items-start lg:justify-between">
                    <div className="space-y-1">
                      <div className="text-sm font-medium">模型角色</div>
                      <div className="text-xs text-gray-500 dark:text-gray-400">
                        分析、向量、解析三类模型分别独立配置与保存。
                      </div>
                    </div>
                    <div className="grid gap-2 sm:grid-cols-3">
                      {MODEL_CONFIG_ROLE_OPTIONS.map((roleOption) => {
                        const active = roleOption.id === activeModelRole;
                        return (
                          <button
                            key={roleOption.id}
                            type="button"
                            onClick={() => setActiveModelRole(roleOption.id)}
                            className={`rounded-lg border px-3 py-2 text-left transition-colors ${active ? "border-cyan-300 bg-cyan-50 text-cyan-900 dark:border-cyan-700 dark:bg-cyan-950/40 dark:text-cyan-100" : "border-slate-200 bg-slate-50 text-slate-700 hover:bg-slate-100 dark:border-slate-800 dark:bg-slate-900/40 dark:text-slate-200 dark:hover:bg-slate-900"}`}
                          >
                            <div className="text-sm font-medium">{roleOption.label}</div>
                            <div className="mt-1 text-[11px] leading-5 opacity-80">{roleOption.description}</div>
                          </button>
                        );
                      })}
                    </div>
                  </div>
                </div>

                <div className="rounded-lg border bg-white p-4 dark:bg-gray-950">
                  <div className="flex flex-col gap-3 lg:flex-row lg:items-start lg:justify-between">
                    <div className="space-y-1">
                      <div className="text-sm font-medium">{MODEL_CONFIG_ROLE_OPTIONS.find((item) => item.id === activeModelRole)?.label || "模型"}配置测试</div>
                      <div className="text-xs text-gray-500 dark:text-gray-400">
                        当前角色独立连通测试、获取模型名称并保存，不影响其他角色。
                      </div>
                    </div>
                    <div className="flex items-center gap-2">
                      <Button
                        variant="outline"
                        size="sm"
                        onClick={() => handleFetchModelListForRole(activeModelRole, editingModelId ? draftConfig : undefined)}
                        disabled={activeModelRoleState.isFetchingModelList}
                      >
                        {activeModelRoleState.isFetchingModelList ? <RefreshCw className="mr-2 h-3 w-3 animate-spin" /> : null}
                        获取模型名称
                      </Button>
                      <Button
                        variant="outline"
                        size="sm"
                        onClick={() => handleTestModelConnectionForRole(activeModelRole, editingModelId ? draftConfig : undefined)}
                        disabled={activeModelRoleState.isTestingModelConnection}
                      >
                        {activeModelRoleState.isTestingModelConnection ? <RefreshCw className="mr-2 h-3 w-3 animate-spin" /> : <Play className="mr-2 h-3 w-3" />}
                        连通测试
                      </Button>
                      <Button size="sm" onClick={commitModelSave} disabled={isCommittingEdit}>
                        {editingModelId ? "保存编辑" : "保存当前模型"}
                      </Button>
                      <Button
                        variant="outline"
                        size="sm"
                        onClick={() => {
                          setSaveAsOpen((prev) => {
                            const next = !prev;
                            if (next) {
                              setSaveAsName(formConfig.label || "");
                            }
                            return next;
                          });
                          setSaveAsMessage(null);
                        }}
                      >
                        <Plus className="mr-2 h-3 w-3" />
                        另存为
                      </Button>
                    </div>
                  </div>
                  <div className="mt-3 grid gap-2 text-xs text-gray-600 dark:text-gray-300 sm:grid-cols-2 xl:grid-cols-4">
                    <div className="rounded-md border bg-gray-50 px-3 py-2 dark:bg-gray-900/30">状态：{activeModelRoleState.modelTestStatus.status}</div>
                    <div className="rounded-md border bg-gray-50 px-3 py-2 dark:bg-gray-900/30">结果：{activeModelRoleState.modelTestStatus.message}</div>
                    <div className="rounded-md border bg-gray-50 px-3 py-2 dark:bg-gray-900/30">响应时间：{typeof activeModelRoleState.modelTestStatus.latencyMs === "number" ? `${activeModelRoleState.modelTestStatus.latencyMs} ms` : "-"}</div>
                    <div className="rounded-md border bg-gray-50 px-3 py-2 dark:bg-gray-900/30">当前模型：{activeModelProviderConfig.model || "-"}</div>
                  </div>
                  <div className="mt-2 grid gap-2 text-xs text-gray-600 dark:text-gray-300 sm:grid-cols-2">
                    <div className="rounded-md border bg-gray-50 px-3 py-2 dark:bg-gray-900/30">测试时间：{activeModelRoleState.modelTestStatus.testedAt || "-"}</div>
                    <div className="rounded-md border bg-gray-50 px-3 py-2 dark:bg-gray-900/30">响应摘录：{activeModelRoleState.modelTestStatus.responseExcerpt || "-"}</div>
                  </div>
                </div>

                {saveAsOpen ? (
                  <div className="rounded-lg border border-dashed border-cyan-200 bg-cyan-50/50 p-3 dark:border-cyan-900 dark:bg-cyan-950/20">
                    <div className="flex flex-col gap-2 sm:flex-row sm:items-center">
                      <Input
                        value={saveAsName}
                        onChange={(e) => {
                          setSaveAsName(e.target.value);
                          setSaveAsMessage(null);
                        }}
                        placeholder="输入独立名称（如：内网 Qwen-Max）"
                        className="sm:max-w-xs"
                        onKeyDown={(e) => {
                          if (e.key === "Enter") {
                            e.preventDefault();
                            void commitSaveAs();
                          }
                        }}
                      />
                      <Button size="sm" disabled={isSavingAs} onClick={() => void commitSaveAs()}>
                        确认另存
                      </Button>
                      <Button variant="ghost" size="sm" onClick={() => setSaveAsOpen(false)}>
                        取消
                      </Button>
                    </div>
                    {saveAsMessage ? (
                      <div className="mt-2 text-xs text-cyan-700 dark:text-cyan-300">{saveAsMessage}</div>
                    ) : null}
                  </div>
                ) : null}

                {editingModelId && draftConfig ? (
                  <div className="rounded-lg border border-amber-200 bg-amber-50/60 p-3 dark:border-amber-900 dark:bg-amber-950/20">
                    <div className="flex flex-col gap-2 sm:flex-row sm:items-center sm:justify-between">
                      <div className="flex items-start gap-2">
                        <Pencil className="mt-0.5 h-4 w-4 shrink-0 text-amber-600 dark:text-amber-300" />
                        <div className="text-xs leading-5 text-amber-800 dark:text-amber-200">
                          正在编辑已保存模型「{draftConfig.label || draftConfig.model || editingModelId}」，修改
                          <span className="font-semibold">保存后生效</span>，不会改变列表顺序；点「取消编辑」可放弃修改。
                        </div>
                      </div>
                      <Button variant="outline" size="sm" onClick={exitEditMode} className="shrink-0">
                        <XCircle className="mr-1.5 h-3 w-3" />
                        取消编辑
                      </Button>
                    </div>
                    {editSaveMessage ? (
                      <div className="mt-2 text-xs text-amber-700 dark:text-amber-300">{editSaveMessage}</div>
                    ) : null}
                  </div>
                ) : null}

                <div className="grid grid-cols-1 gap-3 md:grid-cols-2 xl:grid-cols-3">
                  <div className="space-y-1.5">
                    <Label htmlFor={`model-preset-${activeModelRole}`}>提供商预设</Label>
                    <Select
                      value={formConfig.id}
                      onValueChange={(value) => {
                        // 选择预设 = 起草一份新配置（退出编辑态），不会自动保存进下方列表
                        exitEditMode();
                        if (value === "custom-openai-compatible") {
                          // 自定义兼容接口：重置为空白草稿（不保留上一模型参数），
                          // 下拉保持选中「自定义兼容接口」，焦点跳到显示名称
                          const preset = MODEL_PROVIDER_PRESETS.find((item) => item.id === value);
                          setModelProviderConfigByRole(activeModelRole, {
                            ...(preset ? cloneModelProviderConfig(preset) : ({} as ModelProviderConfig)),
                            baseUrl: "",
                            model: "",
                            apiKey: "",
                            label: "",
                            headers: {},
                            connectionStatus: "untested",
                            testedAt: null,
                          });
                          requestAnimationFrame(() => {
                            document.getElementById(`model-label-${activeModelRole}`)?.focus();
                          });
                          return;
                        }
                        applyModelPresetForRole(activeModelRole, value);
                      }}
                    >
                      <SelectTrigger id={`model-preset-${activeModelRole}`}>
                        <SelectValue placeholder="选择提供商预设" />
                      </SelectTrigger>
                      <SelectContent>
                        {!availablePresets.some((preset) => preset.id === formConfig.id) ? (
                          <SelectItem key={formConfig.id} value={formConfig.id}>
                            {`${getModelProviderFamilyLabel(formConfig)}（已保存配置）`}
                          </SelectItem>
                        ) : null}
                        {availablePresets.map((preset) => (
                          <SelectItem key={preset.id} value={preset.id}>
                            {preset.label}
                          </SelectItem>
                        ))}
                      </SelectContent>
                    </Select>
                    <div className="text-[11px] text-gray-500 dark:text-gray-400">
                      {formConfig.description || "选择预设起草配置；点「保存当前模型 / 另存为」后才会加入已保存列表。"}
                    </div>
                  </div>

                  <div className="space-y-1.5">
                    <Label htmlFor={`model-label-${activeModelRole}`}>
                      <span className="text-red-500">*</span> 显示名称
                    </Label>
                    <Input
                      id={`model-label-${activeModelRole}`}
                      aria-label="显示名称"
                      title="显示名称（必填，且不能与现有名称重名）"
                      value={formConfig.label}
                      placeholder="自定义命名（如：我的内网网关）"
                      className={
                        labelInvalid
                          ? "border-red-500 focus-visible:ring-red-500 dark:border-red-500"
                          : undefined
                      }
                      onChange={(e) =>
                        updateFormConfig((prev) => ({ ...prev, label: e.target.value }))
                      }
                    />
                    <div
                      className={`text-[11px] ${
                        labelInvalid
                          ? "text-red-500 dark:text-red-400"
                          : "text-gray-500 dark:text-gray-400"
                      }`}
                    >
                      {trimmedFormLabel.length === 0
                        ? "显示名称为必填项，请填写。"
                        : labelDuplicate
                          ? "该名称已存在，请使用不重复的名称。"
                          : "列表中的唯一名称；同一预设可多次保存为不同名称的独立模型。"}
                    </div>
                  </div>

                  <div className="space-y-1.5">
                    <Label htmlFor={`model-provider-type-${activeModelRole}`}>Provider 协议类型</Label>
                    <Select
                      value={formConfig.providerType}
                      onValueChange={(value) =>
                        updateFormConfig((prev) => ({ ...prev, providerType: value }))
                      }
                    >
                      <SelectTrigger
                        id={`model-provider-type-${activeModelRole}`}
                        aria-label="Provider 协议类型"
                        title="Provider 协议类型"
                      >
                        <SelectValue placeholder="openai_compatible（默认）" />
                      </SelectTrigger>
                      <SelectContent>
                        {formConfig.providerType &&
                        !MODEL_PROVIDER_TYPE_OPTIONS.some((option) => option.value === formConfig.providerType) ? (
                          <SelectItem key={formConfig.providerType} value={formConfig.providerType}>
                            {`${formConfig.providerType}（${getModelProviderFamilyLabel(formConfig)}）`}
                          </SelectItem>
                        ) : null}
                        {MODEL_PROVIDER_TYPE_OPTIONS.map((option) => (
                          <SelectItem key={option.value} value={option.value}>
                            {option.label}
                          </SelectItem>
                        ))}
                      </SelectContent>
                    </Select>
                  </div>

                  <div className="space-y-1.5">
                    <Label htmlFor={`model-name-${activeModelRole}`}>模型名</Label>
                    <Input
                      id={`model-name-${activeModelRole}`}
                      aria-label="模型名"
                      title="模型名"
                      value={formConfig.model}
                      onChange={(e) =>
                        updateFormConfig((prev) => ({ ...prev, model: e.target.value }))
                      }
                      placeholder="可手动输入模型名称"
                    />
                    {activeModelRoleState.availableModels.length > 0 ? (
                      <Select
                        value={formConfig.model}
                        onValueChange={(value) =>
                          updateFormConfig((prev) => ({ ...prev, model: value }))
                        }
                      >
                        <SelectTrigger id={`model-name-select-${activeModelRole}`}>
                          <SelectValue placeholder="从已获取模型列表中选择" />
                        </SelectTrigger>
                        <SelectContent>
                          {activeModelRoleState.availableModels.map((modelName) => (
                            <SelectItem key={modelName} value={modelName}>
                              {modelName}
                            </SelectItem>
                          ))}
                        </SelectContent>
                      </Select>
                    ) : null}
                    {activeModelRecommendations.length > 0 ? (
                      <div className="rounded-lg border border-cyan-200 bg-cyan-50/70 p-3 dark:border-cyan-900 dark:bg-cyan-950/20">
                        <div className="flex items-start gap-2">
                          <Sparkles className="mt-0.5 h-4 w-4 text-cyan-600 dark:text-cyan-300" />
                          <div className="min-w-0">
                            <div className="text-xs font-semibold text-cyan-900 dark:text-cyan-100">推荐模型列表</div>
                            <div className="mt-1 text-[11px] leading-5 text-cyan-800/90 dark:text-cyan-200/90">
                              {MODEL_ROLE_RECOMMENDATION_RULES[activeModelRole].summary} 点击下方条目即可直接设为当前模型。
                            </div>
                          </div>
                        </div>
                        <div className="mt-3 space-y-2">
                          {activeModelRecommendations.map((recommendation, index) => {
                            const selected = recommendation.modelName === formConfig.model;
                            return (
                              <button
                                key={recommendation.modelName}
                                type="button"
                                onClick={() =>
                                  updateFormConfig((prev) => ({ ...prev, model: recommendation.modelName }))
                                }
                                className={`w-full rounded-lg border px-3 py-2.5 text-left transition-colors ${selected ? "border-cyan-400 bg-white dark:border-cyan-700 dark:bg-slate-900/80" : "border-cyan-100 bg-white/80 hover:border-cyan-300 hover:bg-white dark:border-cyan-950 dark:bg-slate-900/60 dark:hover:border-cyan-800"}`}
                              >
                                <div className="flex items-center justify-between gap-3">
                                  <div className="min-w-0 text-sm font-medium text-slate-900 dark:text-slate-100">
                                    {index + 1}. {recommendation.modelName}
                                  </div>
                                  <div className="shrink-0 rounded-full border border-cyan-200 bg-cyan-50 px-2 py-0.5 text-[10px] font-medium text-cyan-700 dark:border-cyan-900 dark:bg-cyan-950/40 dark:text-cyan-200">
                                    {getRecommendationLevel(recommendation.score)}
                                  </div>
                                </div>
                                <div className="mt-1 text-[11px] leading-5 text-slate-600 dark:text-slate-300">
                                  {recommendation.reasons.join("；")}
                                </div>
                              </button>
                            );
                          })}
                        </div>
                      </div>
                    ) : null}
                    <div className="text-[11px] text-gray-500 dark:text-gray-400">
                      {activeModelRoleState.availableModels.length > 0
                        ? `已获取 ${activeModelRoleState.availableModels.length} 个模型；上方已按当前用途给出推荐顺序，仍可手动输入覆盖。`
                        : "未获取模型列表时可手动输入模型名称；后续拉取结果仅作辅助选择。"}
                    </div>
                  </div>

                  <div className="space-y-1.5 md:col-span-2 xl:col-span-2">
                    <Label htmlFor={`model-base-url-${activeModelRole}`}>Base URL</Label>
                    <Input
                      id={`model-base-url-${activeModelRole}`}
                      aria-label="Base URL"
                      title="Base URL"
                      value={formConfig.baseUrl}
                      onChange={(e) =>
                        updateFormConfig((prev) => ({ ...prev, baseUrl: e.target.value }))
                      }
                    />
                  </div>

                  <div className="space-y-1.5 md:col-span-2 xl:col-span-1">
                    <Label htmlFor={`model-api-key-${activeModelRole}`}>API Key</Label>
                    <Input
                      id={`model-api-key-${activeModelRole}`}
                      aria-label="API Key"
                      title="API Key"
                      type="password"
                      value={formConfig.apiKey}
                      onChange={(e) =>
                        updateFormConfig((prev) => ({ ...prev, apiKey: e.target.value }))
                      }
                    />
                  </div>

                  <div className="space-y-1.5 md:col-span-2 xl:col-span-3">
                    <Label htmlFor={`model-description-${activeModelRole}`}>描述</Label>
                    <Input
                      id={`model-description-${activeModelRole}`}
                      aria-label="模型描述"
                      title="模型描述"
                      value={formConfig.description}
                      onChange={(e) =>
                        updateFormConfig((prev) => ({ ...prev, description: e.target.value }))
                      }
                    />
                  </div>
                </div>

                <div className="rounded-lg border bg-gray-50 p-4 dark:bg-gray-900/30">
                  <div className="flex items-center justify-between">
                    <div>
                      <div className="text-sm font-medium">自定义请求头</div>
                      <div className="text-xs text-gray-500 dark:text-gray-400">
                        用于兼容自定义 OpenAI 接口、网关或厂商额外认证头。
                      </div>
                    </div>
                    <Button variant="outline" size="sm" onClick={() => setShowRawModelHeadersByRole(activeModelRole, !activeModelRoleState.showRawModelHeaders)}>
                      {activeModelRoleState.showRawModelHeaders ? "收起" : "展开"}
                    </Button>
                  </div>
                  {activeModelRoleState.showRawModelHeaders ? (
                    <Textarea
                      value={editingModelId ? draftHeadersInput : activeModelRoleState.modelHeadersInput}
                      onChange={(e) => {
                        const nextValue = e.target.value;
                        if (editingModelId) {
                          setDraftHeadersInput(nextValue);
                          setDraftConfig((prev) =>
                            prev ? { ...prev, headers: parseModelHeadersInput(nextValue) } : prev
                          );
                          return;
                        }
                        setModelHeadersInputByRole(activeModelRole, nextValue);
                        setModelProviderConfigByRole(activeModelRole, (prev) => ({
                          ...prev,
                          headers: parseModelHeadersInput(nextValue),
                        }));
                      }}
                      className="mt-3 min-h-[96px] font-mono text-xs"
                      placeholder={"Authorization: Bearer xxx\nX-Trace-Id: demo"}
                    />
                  ) : null}
                </div>

                <div className="rounded-lg border bg-white p-4 dark:bg-gray-950">
                  <div className="space-y-1">
                    <div className="text-sm font-medium">已保存模型管理</div>
                    <div className="text-xs text-gray-500 dark:text-gray-400">
                      共 {activeSavedModels.length} 个已保存模型，已启用 {enabledSavedModelCount} 个。仅「保存当前模型 / 另存为」会新增条目；列表顺序固定为保存先后，启用、编辑都不会改变排序。
                      <span className="ml-1 inline-flex items-center gap-1.5">
                        <span className="h-2 w-2 rounded-full bg-green-500" />已连通有回传
                        <span className="h-2 w-2 rounded-full bg-red-500" />测试失败
                        <span className="h-2 w-2 rounded-full bg-blue-500" />未经测试
                      </span>
                    </div>
                  </div>

                  {activeSavedModels.length === 0 ? (
                    <div className="mt-3 rounded-md border border-dashed border-slate-200 p-4 text-center text-xs text-gray-500 dark:border-slate-800 dark:text-gray-400">
                      尚未保存任何模型。在上方选择提供商预设并填写参数后，点击「保存当前模型」或「另存为」才会加入本列表；同一提供商（含自定义兼容接口）可反复保存为多个独立命名的模型。
                    </div>
                  ) : (
                    <div className="mt-3 overflow-x-auto">
                      <div className="min-w-[640px] space-y-2">
                        <div className="grid grid-cols-[24px_minmax(110px,0.9fr)_minmax(140px,1.1fr)_minmax(150px,1.2fr)_minmax(60px,auto)_minmax(230px,auto)] items-center gap-x-3 border-b border-slate-200 px-3 pb-1.5 text-[11px] font-medium text-gray-500 dark:border-slate-800 dark:text-gray-400">
                          <span />
                          <span>提供商</span>
                          <span>显示名称</span>
                          <span>模型名称</span>
                          <span className="text-center">启用</span>
                          <span>操作</span>
                        </div>
                        {activeSavedModels.map((saved) => {
                          const dot = getModelConnectionDot(saved);
                          const isSelected = saved.id === activeModelRoleState.selectedId;
                          const isEnabled = isModelProviderEnabled(saved);
                          const isEditing = saved.id === editingModelId;
                          const familyLabel = saved.providerLabel || getModelProviderFamilyLabel(saved);
                          return (
                            <div
                              key={saved.id}
                              onDoubleClick={() => enterEditMode(saved.id)}
                              title="双击进入编辑（不影响当前启用）"
                              className={`grid cursor-pointer grid-cols-[24px_minmax(110px,0.9fr)_minmax(140px,1.1fr)_minmax(150px,1.2fr)_minmax(60px,auto)_minmax(230px,auto)] items-center gap-x-3 rounded-lg border p-3 transition-colors ${
                                isEditing
                                  ? "border-amber-300 bg-amber-50/60 dark:border-amber-800 dark:bg-amber-950/20"
                                  : isSelected
                                    ? "border-cyan-300 bg-cyan-50/60 dark:border-cyan-700 dark:bg-cyan-950/30"
                                    : "border-slate-200 bg-gray-50/60 dark:border-slate-800 dark:bg-slate-900/30"
                              }`}
                            >
                              <span
                                title={MODEL_DOT_LABELS[dot]}
                                className={`h-2.5 w-2.5 shrink-0 rounded-full ${MODEL_DOT_COLORS[dot]}`}
                              />
                              <div className="min-w-0">
                                <div className="truncate text-[13px] text-slate-700 dark:text-slate-300">
                                  {familyLabel}
                                </div>
                                <div className="mt-0.5 truncate text-[10px] text-gray-400 dark:text-gray-500">
                                  {saved.baseUrl || "未配置 Base URL"}
                                </div>
                              </div>
                              <div className="min-w-0">
                                <div className="flex items-center gap-1.5">
                                  <span className="truncate text-sm font-medium text-slate-900 dark:text-slate-100">
                                    {saved.label || saved.model || saved.id}
                                  </span>
                                  {isSelected ? (
                                    <span className="shrink-0 rounded-full bg-cyan-100 px-2 py-0.5 text-[10px] font-medium text-cyan-700 dark:bg-cyan-950/60 dark:text-cyan-200">
                                      当前启用
                                    </span>
                                  ) : null}
                                  {!isEnabled ? (
                                    <span className="shrink-0 rounded-full bg-gray-200 px-2 py-0.5 text-[10px] font-medium text-gray-600 dark:bg-gray-800 dark:text-gray-300">
                                      已停用
                                    </span>
                                  ) : null}
                                </div>
                              </div>
                              <div className="min-w-0">
                                <span className="truncate text-[13px] text-slate-700 dark:text-slate-300">
                                  {saved.model || "-"}
                                </span>
                              </div>
                              <div className="flex items-center justify-center">
                                <Switch
                                  checked={isEnabled}
                                  onCheckedChange={(checked) => handleToggleModelEnabledForRole(activeModelRole, saved.id, checked)}
                                />
                              </div>
                              <div className="flex flex-wrap items-center gap-1.5">
                                <Button
                                  variant="outline"
                                  size="sm"
                                  onClick={() => enterEditMode(saved.id)}
                                >
                                  <Pencil className="mr-1 h-3 w-3" />
                                  编辑
                                </Button>
                                <Button
                                  variant="outline"
                                  size="sm"
                                  onClick={() => handleApplySavedModelForRole(activeModelRole, saved.id)}
                                >
                                  应用并启用
                                </Button>
                                <Button
                                  variant="outline"
                                  size="sm"
                                  onClick={() => handleTestSavedModelForRole(activeModelRole, saved.id)}
                                >
                                  <Play className="mr-1 h-3 w-3" />
                                  测试
                                </Button>
                                <Button
                                  variant="ghost"
                                  size="sm"
                                  className="text-red-600 hover:text-red-700 dark:text-red-400"
                                  onClick={() => handleDeleteSavedModelForRole(activeModelRole, saved.id)}
                                >
                                  <Trash2 className="mr-1 h-3 w-3" />
                                  删除
                                </Button>
                              </div>
                            </div>
                          );
                        })}
                      </div>
                    </div>
                  )}
                </div>
              </section>
            </TabsContent>

            <TabsContent value="database" className="mt-4 min-h-0 flex-1 overflow-hidden">
              <div className="h-full min-h-0 overflow-hidden rounded-lg border">
                <ResizablePanelGroup direction="horizontal" className="h-full min-h-0">
                  <ResizablePanel defaultSize={32} minSize={24} className="min-h-0 overflow-hidden border-r bg-gray-50 dark:bg-gray-900/20">
                    <div className="flex h-full min-h-0 flex-col">
                      <div className="shrink-0 space-y-2 px-4 pb-3 pt-4">
                        <div className="flex items-center justify-between gap-2">
                          <Label className="text-sm font-semibold">数据库连接</Label>
                          <Button size="sm" variant="outline" onClick={handleCreateDbConnection}>
                            <Plus className="mr-1 h-4 w-4" aria-hidden="true" />新建连接
                          </Button>
                        </div>
                        <div className="text-xs text-gray-500 dark:text-gray-400">
                          共 {dbConnections.length} 路，已保存 {savedDbConnections.length} 路，已勾选 {selectedDbSourceIds.length} 路作为分析数据源
                        </div>
                      </div>
                      <div className="min-h-0 flex-1 space-y-2 overflow-y-auto overscroll-contain px-4 pb-4 scrollbar-auto">
                        {dbConnections.length === 0 ? (
                          <div className="rounded-md border border-dashed border-gray-300 dark:border-gray-700 p-3 text-xs leading-5 text-gray-500 dark:text-gray-400">
                            还没有数据库连接。点击“新建连接”，再为这一路连接选择数据库类型、填写参数并测试。
                          </div>
                        ) : (
                          dbConnections.map((connection) => {
                            const selected = selectedDbSourceIdSet.has(connection.id);
                            const active = connection.id === activeDbConnection?.id;
                            const deleting = deletingDbConnectionId === connection.id;
                            const dirty = isDbConnectionDirty(connection);
                            const tested = isDbConnectionTested(connection);
                            const typeInfo = dbTypeMeta[connection.dbType] || {
                              label: connection.dbType.toUpperCase(),
                              icon: "🗂️",
                            };

                            return (
                              <div
                                key={connection.id}
                                role="button"
                                tabIndex={0}
                                aria-pressed={active}
                                onClick={() => handleSelectDbConnection(connection.id)}
                                onKeyDown={(event) => {
                                  if (event.key === "Enter" || event.key === " ") {
                                    event.preventDefault();
                                    handleSelectDbConnection(connection.id);
                                  }
                                }}
                                className={`rounded-md border p-3 transition-colors cursor-pointer ${active ? "border-primary bg-white dark:bg-gray-950" : "border-gray-200 dark:border-gray-800 hover:bg-gray-100 dark:hover:bg-gray-800/60"}`}
                              >
                                <div className="flex items-start justify-between gap-2">
                                  <div className="flex min-w-0 flex-1 items-center gap-2 text-sm font-medium text-gray-800 dark:text-gray-100">
                                    <span aria-hidden="true" className={`h-2 w-2 shrink-0 rounded-full ${dirty ? "bg-amber-500" : tested ? "bg-emerald-500" : "bg-gray-300 dark:bg-gray-600"}`} />
                                    <span className="min-w-0 break-all">{connection.label || "（未命名）"}</span>
                                  </div>
                                  <div className="flex shrink-0 items-start gap-1" onClick={(event) => event.stopPropagation()}>
                                    {connection.saved ? (
                                      <div className="flex flex-col items-center gap-1">
                                        <Switch
                                          aria-label={`将 ${connection.label || "未命名连接"} 用作分析数据源`}
                                          title="用作分析数据源"
                                          checked={selected}
                                          onCheckedChange={(checked) =>
                                            handleToggleSavedDbSourceSelection(connection.id, Boolean(checked))
                                          }
                                        />
                                        <span className="text-[10px] leading-none text-gray-500 dark:text-gray-400">分析数据源</span>
                                      </div>
                                    ) : null}
                                    <Button
                                      size="sm"
                                      variant="ghost"
                                      className="h-8 w-8 p-0"
                                      aria-label={`删除连接 ${connection.label || "未命名连接"}`}
                                      title={deleting ? "删除中..." : "删除"}
                                      disabled={deleting}
                                      onClick={() => setPendingDeleteConnection(connection)}
                                    >
                                      <Trash2 className="h-4 w-4" aria-hidden="true" />
                                    </Button>
                                  </div>
                                </div>
                                <div className="mt-1.5 break-all pl-4 text-xs text-gray-500 dark:text-gray-400">
                                  <span aria-hidden="true">{typeInfo.icon}</span> {typeInfo.label}
                                  <span className="mx-1">·</span>{getConnectionSummary(connection)}
                                </div>
                                <div className="mt-1.5 flex flex-wrap gap-1.5 pl-4 text-[11px]">
                                  {dbConnectionStateBadges(connection)}
                                </div>
                              </div>
                            );
                          })
                        )}
                      </div>
                    </div>
                  </ResizablePanel>

                  <ResizableHandle withHandle />

                  <ResizablePanel defaultSize={80} minSize={50}>
                    <div className="h-full flex flex-col overflow-hidden">
                      <div className="flex-1 overflow-y-auto p-6 space-y-6">
                        {activeDbConnection ? (
                          <section className="space-y-3">
                            <div className="flex flex-wrap items-center justify-between gap-2">
                              <h3 className="text-sm font-semibold flex items-center gap-2">
                                <span className="w-5 h-5 rounded-full bg-blue-100 text-blue-600 flex items-center justify-center text-[10px]">1</span>
                                配置连接信息
                              </h3>
                              <div className="flex items-center gap-2 text-xs text-gray-500 dark:text-gray-400">
                                {dbConnectionStateBadges(activeDbConnection)}
                                {activeDbConnection.saved && isDbConnectionDirty(activeDbConnection) ? (
                                  <Button size="sm" variant="ghost" onClick={() => handleRevertDbConnection(activeDbConnection.id)}>
                                    撤销修改
                                  </Button>
                                ) : null}
                              </div>
                            </div>
                            <div className="grid grid-cols-2 gap-4">
                              <div className="col-span-2 space-y-1.5">
                                <Label htmlFor="system-db-label">连接名称</Label>
                                <Input
                                  id="system-db-label"
                                  value={activeDbConnection.label}
                                  placeholder="给这一路连接起个名字，例如：生产库、测试库"
                                  onChange={(event) => handleRenameDbConnection(event.target.value)}
                                />
                              </div>
                              <div className="col-span-2 space-y-1.5">
                                <Label>数据库类型</Label>
                                <RadioGroup value={dbType} onValueChange={handleDbTypeChange} aria-label="数据库类型" className="grid grid-cols-2 gap-2 lg:grid-cols-3">
                                  {DB_TYPES.map((item) => (
                                    <div key={item.id} className="flex items-center space-x-2 rounded p-2 hover:bg-gray-100 dark:hover:bg-gray-800 transition-colors">
                                      <RadioGroupItem value={item.id} id={`system-${item.id}`} className="border-slate-500 dark:border-slate-400 data-[state=checked]:border-primary" />
                                      <Label htmlFor={`system-${item.id}`} className="flex-1 cursor-pointer flex items-center gap-2 text-xs font-normal">
                                        <span aria-hidden="true">{item.icon}</span>
                                        <span>{item.label}</span>
                                      </Label>
                                    </div>
                                  ))}
                                </RadioGroup>
                              </div>
                            {/* MaxCompute/DataWorks 使用 Endpoint 或 Region，不使用传统端口 */}
                            {ENDPOINT_STYLE_DB_TYPES.has(dbType) ? (
                              <div className="col-span-2 space-y-1.5">
                                <Label htmlFor="system-db-host">{getDbHostLabel(dbType)}</Label>
                                <Input id="system-db-host"
                                  placeholder={getDbHostPlaceholder(dbType)}
                                  value={dbConfig.host}
                                  onChange={(e) => setDbConfig({ ...dbConfig, host: e.target.value })} />
                              </div>
                            ) : (
                              <>
                                <div className="space-y-1.5">
                                  <Label htmlFor="system-db-host">主机名 / 地址</Label>
                                  <Input id="system-db-host" placeholder={getDbHostPlaceholder(dbType)} value={dbConfig.host} onChange={(e) => setDbConfig({ ...dbConfig, host: e.target.value })} />
                                </div>
                                <div className="space-y-1.5">
                                  <Label htmlFor="system-db-port">端口</Label>
                                  <Input id="system-db-port" placeholder={getDefaultPort(dbType)} value={dbConfig.port} onChange={(e) => setDbConfig({ ...dbConfig, port: e.target.value })} />
                                </div>
                              </>
                            )}
                            <div className="space-y-1.5">
                              <Label htmlFor="system-db-user">
                                {getDbUserLabel(dbType)}
                              </Label>
                              <Input id="system-db-user" value={dbConfig.user} disabled={dbType === "maxcompute" && Boolean(dbConfig.use_env_credentials)} onChange={(e) => setDbConfig({ ...dbConfig, user: e.target.value })} />
                            </div>
                            <div className="space-y-1.5">
                              <Label htmlFor="system-db-pass">
                                {getDbPasswordLabel(dbType)}
                              </Label>
                              <Input id="system-db-pass" type="password" value={dbConfig.password} disabled={dbType === "maxcompute" && Boolean(dbConfig.use_env_credentials)} onChange={(e) => setDbConfig({ ...dbConfig, password: e.target.value })} />
                            </div>
                            <div className="col-span-2 space-y-1.5">
                              <Label htmlFor="system-db-name">{getDbNameLabel(dbType)}</Label>
                              {dbType !== "sqlite" && !ENDPOINT_STYLE_DB_TYPES.has(dbType) && availableDatabaseNames.length > 0 ? (
                                <Select
                                  value={dbConfig.database || undefined}
                                  onValueChange={(value) => setDbConfig({ ...dbConfig, database: value })}
                                >
                                  <SelectTrigger id="system-db-name">
                                    <SelectValue placeholder="请选择数据库名称" />
                                  </SelectTrigger>
                                  <SelectContent>
                                    {availableDatabaseNames.map((name) => (
                                      <SelectItem key={name} value={name}>
                                        {name}
                                      </SelectItem>
                                    ))}
                                  </SelectContent>
                                </Select>
                              ) : (
                                <Input id="system-db-name"
                                  placeholder={dbType === "maxcompute" ? "your-odps-project" : dbType === "dataworks" ? "dataworks-project" : undefined}
                                  value={dbConfig.database}
                                  onChange={(e) => setDbConfig({ ...dbConfig, database: e.target.value })} />
                              )}
                              {databaseListError ? <div className="text-xs text-amber-600">数据库列表加载失败：{databaseListError}</div> : null}
                            </div>
                            {JDBC_PROPERTY_DB_TYPES.has(dbType) || ENDPOINT_STYLE_DB_TYPES.has(dbType) ? (
                              <div className="col-span-2 space-y-1.5">
                                <Label htmlFor="system-db-properties">连接属性（可选）</Label>
                                <Textarea
                                  id="system-db-properties"
                                  placeholder={dbType === "maxcompute" ? "use_instance_tunnel=true\nlimit_instance_tunnel=false\nodps.sql.allow.fullscan=true" : "connectionTimeout=5000\nuseSSL=true\nsslmode=require"}
                                  className="min-h-[72px] resize-y font-mono text-xs"
                                  value={dbConfig.properties || ""}
                                  onChange={(e) => setDbConfig({ ...dbConfig, properties: e.target.value })}
                                />
                              </div>
                            ) : null}
                            {dbType === "maxcompute" ? (
                              <div className="col-span-2 rounded-lg border border-cyan-100 bg-cyan-50/50 p-4 dark:border-cyan-900 dark:bg-cyan-950/20">
                                <div className="flex flex-wrap items-center justify-between gap-3">
                                  <div>
                                    <div className="flex items-center gap-2 text-sm font-semibold text-slate-900 dark:text-slate-100">
                                      ODPS / MaxCompute 高级连接
                                      <button type="button" aria-label="查看 ODPS 高级连接说明" title="查看详细说明" onClick={() => setShowOdpsHelp(true)} className="rounded-full text-cyan-700 outline-none transition-colors hover:text-cyan-900 focus-visible:ring-2 focus-visible:ring-cyan-600 dark:text-cyan-300">
                                        <HelpCircle className="h-4 w-4" aria-hidden="true" />
                                      </button>
                                    </div>
                                    <div className="mt-1 text-xs text-slate-500 dark:text-slate-400">支持公网、VPC、自定义 Endpoint 与服务端环境变量凭据。</div>
                                  </div>
                                  <label className="flex items-center gap-2 text-xs text-slate-600 dark:text-slate-300">
                                    <Switch
                                      checked={Boolean(dbConfig.use_env_credentials)}
                                      onCheckedChange={(checked) => setDbConfig({
                                        ...dbConfig,
                                        use_env_credentials: Boolean(checked),
                                        user: checked ? "" : dbConfig.user,
                                        password: checked ? "" : dbConfig.password,
                                      })}
                                    />
                                    使用服务端环境变量凭据
                                  </label>
                                </div>
                                <div className="mt-4 grid gap-3 md:grid-cols-2">
                                  <div className="space-y-1.5">
                                    <Label htmlFor="system-db-reader-mode">结果读取方式</Label>
                                    <Select value={dbConfig.use_instance_tunnel || "auto"} onValueChange={(value) => setDbConfig({ ...dbConfig, use_instance_tunnel: value === "auto" ? "" : value })}>
                                      <SelectTrigger id="system-db-reader-mode"><SelectValue placeholder="选择结果读取方式" /></SelectTrigger>
                                      <SelectContent>
                                        <SelectItem value="auto">自动（优先 Tunnel，失败回退 Result 接口）</SelectItem>
                                        <SelectItem value="false">仅 Result 接口（私网没有 Tunnel 路由时选用）</SelectItem>
                                        <SelectItem value="true">优先 Tunnel（失败回退 Result 接口）</SelectItem>
                                      </SelectContent>
                                    </Select>
                                    <p className="text-xs text-slate-500 dark:text-slate-400">查询结果经 Instance Tunnel 还是旧 Result 接口读取。与 MCP 管理页是同一项设置。</p>
                                    {propertyReadMode !== "" && !dbConfig.use_instance_tunnel ? (
                                      <p className="text-xs text-amber-600">“连接属性”里写了 use_instance_tunnel={propertyReadMode}，当前按它读取；在这里选择后以这里为准。</p>
                                    ) : null}
                                  </div>
                                  <div className="space-y-1.5">
                                    <Label htmlFor="system-db-endpoint-mode">Endpoint 类型</Label>
                                    <Select value={dbConfig.endpoint_mode || "public"} onValueChange={(value) => setDbConfig({ ...dbConfig, endpoint_mode: value })}>
                                      <SelectTrigger id="system-db-endpoint-mode"><SelectValue placeholder="选择 Endpoint 类型" /></SelectTrigger>
                                      <SelectContent>
                                        <SelectItem value="public">公网 Endpoint</SelectItem>
                                        <SelectItem value="vpc">VPC Endpoint</SelectItem>
                                        <SelectItem value="custom">自定义 Endpoint</SelectItem>
                                      </SelectContent>
                                    </Select>
                                  </div>
                                  <div className="space-y-1.5">
                                    <Label htmlFor="system-db-quota">Quota Name（可选）</Label>
                                    <Input id="system-db-quota" value={dbConfig.quota_name || ""} onChange={(event) => setDbConfig({ ...dbConfig, quota_name: event.target.value })} placeholder="默认计算配额" />
                                  </div>
                                  <div className="space-y-1.5">
                                    <Label htmlFor="system-db-schema">Schema（可选）</Label>
                                    <Input id="system-db-schema" value={dbConfig.schema || ""} onChange={(event) => setDbConfig({ ...dbConfig, schema: event.target.value })} placeholder="未启用 Schema 时留空" />
                                  </div>
                                  <div className="space-y-1.5">
                                    <Label htmlFor="system-db-tunnel">Tunnel Endpoint（可选）</Label>
                                    <Input id="system-db-tunnel" value={dbConfig.tunnel_endpoint || ""} onChange={(event) => setDbConfig({ ...dbConfig, tunnel_endpoint: event.target.value })} placeholder="https://dt.cn-hangzhou.maxcompute.aliyun.com" />
                                  </div>
                                  <div className="space-y-1.5">
                                    <Label htmlFor="system-db-logview">Logview Host（可选）</Label>
                                    <Input id="system-db-logview" value={dbConfig.logview_host || ""} onChange={(event) => setDbConfig({ ...dbConfig, logview_host: event.target.value })} placeholder="https://logview.aliyun.com" />
                                  </div>
                                </div>
                              </div>
                            ) : null}
                            {dbType === "maxcompute" && isDbTested ? (
                              <section className="col-span-2 space-y-3 border-t border-cyan-100 pt-4 dark:border-cyan-900" aria-labelledby="maxcompute-table-heading">
                                <div className="flex flex-wrap items-end justify-between gap-3">
                                  <div>
                                    <h4 id="maxcompute-table-heading" className="text-sm font-semibold">已连接的实际物理表</h4>
                                    <p className="mt-1 text-xs text-muted-foreground">Project 共 {maxComputeTableTotal} 张；当前筛选命中 {maxComputeTableMatched} 张。这里显示的名称可直接用于 ODPS SQL。</p>
                                    <p className="mt-1 text-xs text-muted-foreground">关键字同时找表名和字段名（例如输入 decl_no 能列出有这个字段的表）；按字段名找到的表只是线索，使用前请核对。</p>
                                  </div>
                                  <div className="flex min-w-[18rem] gap-2">
                                    <Input aria-label="筛选 MaxCompute 实际物理表" value={maxComputeTableQuery} onChange={(event) => setMaxComputeTableQuery(event.target.value)} onKeyDown={(event) => { if (event.key === "Enter") handleFetchMaxComputeTables(maxComputeTableQuery, 0); }} placeholder="输入完整或部分表名、字段名" />
                                    <Button type="button" variant="outline" onClick={() => handleFetchMaxComputeTables(maxComputeTableQuery, 0)} disabled={isLoadingMaxComputeTables}>
                                      {isLoadingMaxComputeTables ? <RefreshCw className="h-4 w-4 animate-spin" aria-hidden="true" /> : <Search className="h-4 w-4" aria-hidden="true" />}<span className="sr-only">筛选表名</span>
                                    </Button>
                                  </div>
                                </div>
                                {maxComputeTableError ? <p role="alert" className="text-xs text-red-700 dark:text-red-400">{maxComputeTableError}</p> : null}
                                <div className="max-h-52 overflow-auto rounded-md border">
                                  <table className="w-full text-left text-xs">
                                    <thead className="sticky top-0 bg-slate-50 dark:bg-slate-900"><tr><th className="px-3 py-2 font-medium">序号</th><th className="px-3 py-2 font-medium">实际物理表名</th></tr></thead>
                                    <tbody>{maxComputeTables.map((table, index) => <tr key={table.name} className="border-t"><td className="px-3 py-2 text-muted-foreground">{maxComputeTableOffset + index + 1}</td><td className="px-3 py-2 font-mono">{table.display_name || table.name}</td></tr>)}</tbody>
                                  </table>
                                  {!isLoadingMaxComputeTables && maxComputeTables.length === 0 ? <p className="p-3 text-xs text-muted-foreground">没有符合条件的表名。</p> : null}
                                </div>
                                <div className="flex items-center justify-between text-xs text-muted-foreground">
                                  <span>每页 {maxComputeTableLimit} 张。全量同步仅在完整表名相同，或去掉句点前限定前缀后完整相同时关联离线表；长度不同不会自动关联。</span>
                                  <div className="flex flex-wrap items-center gap-2">
                                    <label className="flex items-center gap-1.5">每页
                                      <select aria-label="每页表数" className="h-8 rounded-md border border-input bg-background px-2 text-xs" value={maxComputeTableLimit} onChange={(event) => { const limit = Number(event.target.value); setMaxComputeTableLimit(limit); handleFetchMaxComputeTables(maxComputeTableQuery, 0); }}>
                                        {MAXCOMPUTE_PAGE_SIZES.map((size) => <option key={size} value={size}>{size} 张</option>)}
                                      </select>
                                    </label>
                                    <Button type="button" size="sm" variant="outline" disabled={maxComputeTableOffset <= 0 || isLoadingMaxComputeTables} onClick={() => handleFetchMaxComputeTables(maxComputeTableQuery, Math.max(0, maxComputeTableOffset - maxComputeTableLimit))}>上一页</Button>
                                    <Button type="button" size="sm" variant="outline" disabled={maxComputeTableOffset + maxComputeTables.length >= maxComputeTableMatched || isLoadingMaxComputeTables} onClick={() => handleFetchMaxComputeTables(maxComputeTableQuery, maxComputeTableOffset + maxComputeTableLimit)}>下一页</Button>
                                  </div>
                                </div>
                              </section>
                            ) : null}
                            </div>
                            {activeDbConnection.saved && isDbConnectionTargetChanged(activeDbConnection) ? (
                              <div role="status" className="rounded-md border border-amber-200 bg-amber-50 px-3 py-2 text-xs leading-5 text-amber-900 dark:border-amber-900 dark:bg-amber-950/30 dark:text-amber-100">
                                这一路连接的目标库与已保存的“{activeDbConnection.saved.label}”不同：测试通过或保存时会另存为一路新连接，原连接保持不变。
                              </div>
                            ) : null}
                          <div className="flex flex-wrap gap-2 justify-end">
                            <Button
                              variant="outline"
                              size="sm"
                              onClick={handleLoadDbContext}
                              disabled={isLoadingDbContext}
                            >
                              {isLoadingDbContext ? <RefreshCw className="mr-2 h-3 w-3 animate-spin" /> : null}
                              将当前数据库所有信息作为上下文
                            </Button>
                            <Button variant="outline" size="sm" onClick={handleFetchDatabaseNames} disabled={isLoadingDatabaseNames || dbType === "sqlite" || ENDPOINT_STYLE_DB_TYPES.has(dbType)}>
                              {isLoadingDatabaseNames ? <RefreshCw className="mr-2 h-3 w-3 animate-spin" /> : null}
                              刷新数据库列表
                            </Button>
                            <Button onClick={() => handleSaveDatabaseConfig()}>保存连接</Button>
                            <Button variant="outline" size="sm" onClick={handleTestConnection} disabled={isTestingDb}>
                              {isTestingDb ? <RefreshCw className="mr-2 h-3 w-3 animate-spin" /> : null}
                              测试连接
                            </Button>
                          </div>
                            <div className="rounded-md border border-cyan-200 bg-cyan-50/80 px-3 py-2 text-[11px] leading-5 text-cyan-900 dark:border-cyan-900 dark:bg-cyan-950/30 dark:text-cyan-100">
                              <div className="font-semibold">多数据库与文件协同规则</div>
                              <div className="mt-1">
                                当前已启用类型：{activeSavedDbTypeLabels.length > 0 ? activeSavedDbTypeLabels.join("、") : "未选择已保存数据源"}。可同时勾选多个数据库并上传数据文件；数据库取数时每段 SQL 只命中一个目标库，请在 SQL 顶部使用 `-- source:` 指定来源；上传文件将继续留在工作区，由 Python/R 与数据库结果联合分析。
                              </div>
                            </div>
                          </section>
                        ) : (
                          <div className="flex flex-col items-center gap-3 rounded-lg border border-dashed border-gray-300 dark:border-gray-700 p-10 text-center">
                            <Database className="h-8 w-8 text-gray-400" aria-hidden="true" />
                            <div className="text-sm font-medium text-gray-800 dark:text-gray-100">还没有数据库连接</div>
                            <div className="max-w-md text-xs leading-5 text-gray-500 dark:text-gray-400">
                              每一路连接各自选择数据库类型、填写参数并测试，互不影响；可以配置多路，并给每一路起一个名字。
                            </div>
                            <Button onClick={handleCreateDbConnection}>
                              <Plus className="mr-1 h-4 w-4" aria-hidden="true" />新建连接
                            </Button>
                          </div>
                        )}
                          <DatabaseTablePreview sources={savedDbConnections.map((connection) => ({ id: connection.id, label: connection.label }))} />
                          <DatabaseKnowledgeReconciliation sources={savedDbConnections.map((connection) => ({ id: connection.id, label: connection.label }))} />
                          {dbContextSummary ? (
                            <div className="space-y-1 text-right">
                              <div className="text-xs text-emerald-600 dark:text-emerald-400">{dbContextSummary}</div>
                              {dbKnowledgeSummary ? (
                                <div className="text-xs text-sky-600 dark:text-sky-400">知识库摘要：{dbKnowledgeSummary}</div>
                              ) : null}
                              <div className="text-xs text-gray-500 dark:text-gray-400">最近一次知识库更新时间：{formattedDbKnowledgeUpdatedAt}</div>
                            </div>
                          ) : null}

                        <section className="space-y-3 rounded-lg border border-slate-200 bg-white p-4 dark:border-slate-800 dark:bg-slate-950">
                          <div className="flex flex-wrap items-center justify-between gap-3">
                            <div>
                              <h3 className="text-sm font-semibold flex items-center gap-2">
                                <span className="w-5 h-5 rounded-full bg-emerald-100 text-emerald-700 flex items-center justify-center text-[10px]">2</span>
                                观天数雨报告输出
                              </h3>
                              <div className="mt-1 text-xs text-slate-500 dark:text-slate-400">配置多任务自动报告的最终归档位置、命名规则和队列间隔。</div>
                            </div>
                            {isLoadingReportOutputConfig ? <RefreshCw className="h-4 w-4 animate-spin text-slate-400" /> : null}
                          </div>
                          <div className="grid gap-4 md:grid-cols-2">
                            <div className="space-y-1.5 md:col-span-2">
                              <Label htmlFor="case-report-root">最终报告保存根目录</Label>
                              <Input id="case-report-root" className="font-mono text-sm" value={reportOutputConfig.report_root_dir} onChange={(event) => setReportOutputConfig((prev) => ({ ...prev, report_root_dir: event.target.value }))} placeholder="/opt/deepanalyze/reports/guantianshuyu" />
                              <div className="text-xs text-amber-600 dark:text-amber-400">该目录必须是后端服务可访问目录；浏览器不能静默写入用户本机任意文件夹。</div>
                            </div>
                            <div className="space-y-1.5">
                              <Label htmlFor="case-report-subfolder">子文件夹名称样式</Label>
                              <Input id="case-report-subfolder" className="font-mono text-sm" value={reportOutputConfig.subfolder_template} onChange={(event) => setReportOutputConfig((prev) => ({ ...prev, subfolder_template: event.target.value }))} placeholder="{date}/{mode}" />
                            </div>
                            <div className="space-y-1.5">
                              <Label htmlFor="case-report-filename">文件名称格式</Label>
                              <Input id="case-report-filename" className="font-mono text-sm" value={reportOutputConfig.filename_template} onChange={(event) => setReportOutputConfig((prev) => ({ ...prev, filename_template: event.target.value }))} placeholder="{date}_{task_index}_{task_name}" />
                            </div>
                            <div className="space-y-1.5">
                              <Label htmlFor="case-task-interval">任务间隔秒数</Label>
                              <Input id="case-task-interval" type="number" min={0} max={3600} value={reportOutputConfig.task_interval_seconds} onChange={(event) => setReportOutputConfig((prev) => ({ ...prev, task_interval_seconds: Math.max(0, Number(event.target.value || 0)) }))} />
                            </div>
                            <div className="flex flex-col justify-end gap-3">
                              <label className="flex items-center justify-between gap-3 rounded-md border border-slate-200 px-3 py-2 text-sm dark:border-slate-800">
                                <span>开始下一任务前环境检查</span>
                                <Switch checked={reportOutputConfig.environment_check_required} onCheckedChange={(checked) => setReportOutputConfig((prev) => ({ ...prev, environment_check_required: Boolean(checked) }))} />
                              </label>
                              <label className="flex items-center justify-between gap-3 rounded-md border border-slate-200 px-3 py-2 text-sm dark:border-slate-800">
                                <span>失败后继续下一任务</span>
                                <Switch checked={reportOutputConfig.continue_on_failure} onCheckedChange={(checked) => setReportOutputConfig((prev) => ({ ...prev, continue_on_failure: Boolean(checked) }))} />
                              </label>
                            </div>
                          </div>
                          <div className="flex flex-wrap items-center justify-between gap-3">
                            <div className="text-xs text-slate-500 dark:text-slate-400">可用变量：{"{date}"}、{"{timestamp}"}、{"{mode}"}、{"{batch_name}"}、{"{task_index}"}、{"{task_name}"}、{"{priority}"}。</div>
                            <Button size="sm" onClick={handleSaveReportOutputConfig} disabled={isSavingReportOutputConfig}>
                              {isSavingReportOutputConfig ? <RefreshCw className="mr-2 h-3 w-3 animate-spin" /> : null}
                              保存报告输出配置
                            </Button>
                          </div>
                          {reportOutputMessage ? <div className="text-xs text-slate-600 dark:text-slate-300">{reportOutputMessage}</div> : null}
                        </section>

                        <section className={`space-y-3 transition-opacity ${!isDbTested ? "opacity-50 pointer-events-none" : ""}`}>
                          <h3 className="text-sm font-semibold flex items-center gap-2">
                            <span className="w-5 h-5 rounded-full bg-blue-100 text-blue-600 flex items-center justify-center text-[10px]">3</span>
                            智能生成查询语句
                            {!isDbTested && <span className="text-xs font-normal text-amber-600 ml-2">(请先完成步骤 1 测试连接)</span>}
                          </h3>
                          <div className="space-y-2">
                            <Textarea
                              placeholder="描述您的查询需求，例如：统计过去三个月每个月的进出口额总计，并按月份排序"
                              className="min-h-[80px] resize-none"
                              value={dbPrompt}
                              onChange={(e) => setDbPrompt(e.target.value)}
                            />
                            <div className="flex justify-end">
                              <Button size="sm" className="bg-blue-600 hover:bg-blue-700" onClick={handleGenerateSql} disabled={isGeneratingSql || !dbPrompt.trim()}>
                                {isGeneratingSql ? <RefreshCw className="mr-2 h-3 w-3 animate-spin" /> : <Sparkles className="mr-2 h-3 w-3" />}
                                生成 SQL
                              </Button>
                            </div>
                          </div>
                        </section>

                        <section className={`space-y-3 transition-opacity ${!isDbTested ? "opacity-50 pointer-events-none" : ""}`}>
                          <h3 className="text-sm font-semibold flex items-center gap-2">
                            <span className="w-5 h-5 rounded-full bg-blue-100 text-blue-600 flex items-center justify-center text-[10px]">3</span>
                            预览并执行 SQL
                          </h3>
                          <div className="space-y-2">
                            <Textarea className="min-h-[120px] font-mono text-sm" value={dbGeneratedSql} onChange={(e) => setDbGeneratedSql(e.target.value)} spellCheck={false} />
                            <div className="grid grid-cols-2 gap-4 items-end bg-gray-50 dark:bg-gray-900/40 p-4 rounded-lg border">
                              <div className="space-y-1.5">
                                <Label htmlFor="system-dataset-name">保存为数据集名称</Label>
                                <Input id="system-dataset-name" value={dbDatasetName} onChange={(e) => setDbDatasetName(e.target.value)} />
                                <DatasetExportFormat format={dbExportFormat} onChange={setDbExportFormat} />
                              </div>
                              <div className="space-y-1.5">
                                <Label>执行模式</Label>
                                <Select value={dbExecuteMode} onValueChange={setDbExecuteMode}>
                                  <SelectTrigger>
                                    <SelectValue />
                                  </SelectTrigger>
                                  <SelectContent>
                                    <SelectItem value="overwrite">覆盖现有文件</SelectItem>
                                    <SelectItem value="append" disabled={dbExportFormat === "parquet"}>追加到现有文件</SelectItem>
                                  </SelectContent>
                                </Select>
                              </div>
                            </div>
                            <div className="flex justify-end">
                              <Button
                                variant="outline"
                                size="sm"
                                onClick={handlePreviewSql}
                                disabled={isPreviewingDbSql || !dbGeneratedSql.trim()}
                              >
                                {isPreviewingDbSql ? <RefreshCw className="mr-2 h-3 w-3 animate-spin" /> : <Play className="mr-2 h-3 w-3" />}
                                预览结果样本
                              </Button>
                            </div>
                            {dbPreviewColumns.length > 0 ? (
                              <div className="space-y-2 rounded-lg border bg-white dark:bg-gray-950 p-4">
                                <div className="flex items-center justify-between gap-4 text-xs text-gray-500">
                                  <span>结果样本 {dbPreviewRows.length} 行</span>
                                  <span>
                                    {dbPreviewTruncated
                                      ? `仅展示前 ${dbPreviewMaxRows} 行，可确认后推送为独立数据源`
                                      : `当前预览共 ${dbPreviewRowCount} 行`}
                                  </span>
                                </div>
                                <div className="max-h-56 overflow-auto rounded border">
                                  <table className="min-w-full border-collapse text-xs">
                                    <thead className="sticky top-0 bg-slate-100 dark:bg-slate-900">
                                      <tr>
                                        {dbPreviewColumns.map((column) => (
                                          <th key={column} className="border-b px-3 py-2 text-left font-medium whitespace-nowrap">
                                            {column}
                                          </th>
                                        ))}
                                      </tr>
                                    </thead>
                                    <tbody>
                                      {dbPreviewRows.map((row, rowIndex) => (
                                        <tr key={rowIndex} className="odd:bg-white even:bg-slate-50 dark:odd:bg-gray-950 dark:even:bg-gray-900/60">
                                          {dbPreviewColumns.map((column) => (
                                            <td key={`${rowIndex}-${column}`} className="border-b px-3 py-2 align-top whitespace-nowrap">
                                              {String(row[column] ?? "")}
                                            </td>
                                          ))}
                                        </tr>
                                      ))}
                                    </tbody>
                                  </table>
                                </div>
                              </div>
                            ) : null}
                          </div>
                        </section>
                      </div>

                      <div className="px-6 py-4 border-t bg-gray-50 dark:bg-gray-950 flex justify-end gap-3">
                        <Button
                          className="bg-green-600 hover:bg-green-700 text-white min-w-[120px]"
                          onClick={handleExecuteDbSql}
                          disabled={isExecutingDbSql || !dbGeneratedSql.trim()}
                        >
                          {isExecutingDbSql ? (
                            <>
                              <RefreshCw className="mr-2 h-4 w-4 animate-spin" />
                              正在导入...
                            </>
                          ) : (
                            <>
                              <Play className="mr-2 h-4 w-4" />
                              推送为分析数据源
                            </>
                          )}
                        </Button>
                      </div>
                    </div>
                  </ResizablePanel>
                </ResizablePanelGroup>
              </div>
            </TabsContent>

            <TabsContent value="history" className="mt-0 flex-1 min-h-0 overflow-hidden">
              <AnalysisHistorySettingsPanel
                settings={analysisHistorySettings}
                setSettings={setAnalysisHistorySettings}
                runs={analysisHistoryRuns}
                stats={analysisHistoryStats}
                selectedRun={selectedAnalysisHistoryRun}
                events={analysisHistoryEvents}
                isLoading={isLoadingAnalysisHistory}
                isLoadingDetail={isLoadingAnalysisHistoryDetail}
                isSaving={isSavingAnalysisHistorySettings}
                isDeleting={isDeletingAnalysisHistory}
                onRefresh={handleRefreshAnalysisHistory}
                onSave={handleSaveAnalysisHistorySettings}
                onSelectRun={handleSelectAnalysisHistoryRun}
                onDeleteSessions={handleDeleteAnalysisHistorySessions}
              />
            </TabsContent>

            <TabsContent value="dictionary" className="mt-0 flex-1 min-h-0 overflow-hidden">
              <Tabs defaultValue="offline" className="h-full min-h-0">
                <TabsList className="mt-3 grid w-full grid-cols-5">
                  <TabsTrigger value="tableSearch">数据表检索</TabsTrigger>
                  <TabsTrigger value="tableDescriptions">表描述</TabsTrigger>
                  <TabsTrigger value="offline">离线业务知识库</TabsTrigger>
                  <TabsTrigger value="confirmed">已确认数据字典</TabsTrigger>
                  <TabsTrigger value="current">当前可用数据知识</TabsTrigger>
                </TabsList>
                <TabsContent value="tableSearch" className="min-h-0 overflow-y-auto">
                  <div className="mt-3">
                    <TableSearchPanel
                      key={`table-search:${currentUser || "guest"}`}
                      currentUser={currentUser}
                      savedDbConnections={savedDbConnections}
                    />
                  </div>
                </TabsContent>
                <TabsContent value="tableDescriptions" className="min-h-0 overflow-y-auto">
                  <div className="mt-3">
                    <TableDescriptionPanel
                      key={`table-descriptions:${currentUser || "guest"}`}
                      currentUser={currentUser}
                      savedDbConnections={savedDbConnections}
                    />
                  </div>
                </TabsContent>
                <TabsContent value="offline" className="min-h-0 overflow-y-auto">
                  <BusinessKnowledgePanel currentUser={currentUser} modelProvider={modelRoleStates.parsing.config} />
                </TabsContent>
                <TabsContent value="confirmed" className="min-h-0 overflow-hidden">
                  <ConfirmedDictionaryPanel key={currentUser || "guest"} currentUser={currentUser} />
                </TabsContent>
                <TabsContent value="current" className="min-h-0 overflow-y-auto">
                  <CurrentDatabaseKnowledgePanel
                    key={currentUser || "guest"}
                    currentUser={currentUser}
                    savedDbConnections={savedDbConnections}
                  />
                </TabsContent>
              </Tabs>
            </TabsContent>

            <TabsContent value="knowledge" className="mt-4 flex-1 overflow-y-auto space-y-6">
              <section className="space-y-6">
                <div className="rounded-lg border p-4 bg-white dark:bg-gray-950 space-y-4">
                  <div className="flex items-center justify-between gap-4">
                    <div>
                      <div className="text-sm font-medium">内部知识库（雨途斩棘录）</div>
                      <div className="text-xs text-gray-500 dark:text-gray-400">保留当前 Yutu 注入与右上角独立入口。这里负责正式配置与状态查看。</div>
                    </div>
                    <div className="flex items-center gap-2">
                      {isLoadingKnowledgeConfig ? <RefreshCw className="h-4 w-4 animate-spin text-gray-400" /> : null}
                      <Button variant="outline" size="sm" onClick={loadKnowledgeConfig} disabled={isLoadingKnowledgeConfig}>
                        刷新配置
                      </Button>
                    </div>
                  </div>

                  <div className="grid grid-cols-2 gap-4">
                    <div className="flex items-center justify-between p-4 border rounded-lg">
                      <div>
                        <div className="text-sm font-medium">启用内部知识库</div>
                        <div className="text-xs text-gray-500 dark:text-gray-400">控制当前会话是否继续使用雨途知识注入。</div>
                      </div>
                      <Switch checked={knowledgeBaseEnabled} onCheckedChange={setKnowledgeBaseEnabled} />
                    </div>
                    <div className="rounded-lg border p-4 space-y-2 bg-gray-50 dark:bg-gray-900/30">
                      <div className="text-sm font-medium">当前状态摘要</div>
                      <div className="text-xs text-gray-500 dark:text-gray-400">内部知识库：{knowledgeBaseEnabled ? "已启用" : "已停用"}</div>
                      <div className="text-xs text-gray-500 dark:text-gray-400">雨途记录数：{yutuRecords.length}</div>
                      <div className="text-xs text-gray-500 dark:text-gray-400">当前用户：{isSuperUser ? "超级用户" : "普通用户"}</div>
                      <div className="text-xs text-gray-500 dark:text-gray-400">知识记录中：{isRecordingKnowledge ? "是" : "否"}</div>
                    </div>
                  </div>

                  <div className="grid grid-cols-2 gap-4">
                    <div className="space-y-1.5">
                      <Label>默认知识库视图</Label>
                      <Select value={knowledgePreferredView} onValueChange={(value: "html" | "table") => setKnowledgePreferredView(value)}>
                        <SelectTrigger>
                          <SelectValue />
                        </SelectTrigger>
                        <SelectContent>
                          <SelectItem value="html">HTML 视图</SelectItem>
                          <SelectItem value="table">表格视图</SelectItem>
                        </SelectContent>
                      </Select>
                    </div>
                    <div className="rounded-md border p-3 space-y-3">
                      <div className="flex items-center justify-between gap-3">
                        <div>
                          <div className="text-sm font-medium">显示知识提示</div>
                          <div className="text-[11px] text-gray-500 dark:text-gray-400">仅影响前端提示文案显示。</div>
                        </div>
                        <Switch checked={showKnowledgeHints} onCheckedChange={setShowKnowledgeHints} />
                      </div>
                      <div className="flex items-center justify-between gap-3">
                        <div>
                          <div className="text-sm font-medium">分析后提示打开雨途</div>
                          <div className="text-[11px] text-gray-500 dark:text-gray-400">仅影响界面提示，不强制自动打开。</div>
                        </div>
                        <Switch checked={autoOpenYutuAfterAnalysis} onCheckedChange={setAutoOpenYutuAfterAnalysis} />
                      </div>
                    </div>
                  </div>
                </div>

                <div className="rounded-lg border p-4 bg-white dark:bg-gray-950 space-y-5">
                  <div className="flex items-center justify-between gap-4">
                    <div>
                      <div className="text-sm font-medium">外部知识服务（本地 Docker）</div>
                      <div className="text-xs text-gray-500 dark:text-gray-400">统一管理 Onyx、Dify 以及其他知识库/向量库/HTTP 连接器配置。</div>
                    </div>
                    <div className="flex items-center gap-3">
                      <span className="text-xs text-gray-500 dark:text-gray-400">启用外部知识服务</span>
                      <Switch checked={externalKnowledgeEnabled} onCheckedChange={setExternalKnowledgeEnabled} />
                    </div>
                  </div>

                  <div className="grid grid-cols-1 xl:grid-cols-2 gap-4">
                    <div className="rounded-lg border p-4 space-y-4">
                      <div className="flex items-center justify-between">
                        <div>
                          <div className="text-sm font-medium">Onyx</div>
                          <div className="text-[11px] text-gray-500 dark:text-gray-400">测试服务可达性 + 检索接口。</div>
                        </div>
                        <Switch checked={onyxConfig.enabled} onCheckedChange={(checked) => setOnyxConfig((prev) => ({ ...prev, enabled: checked }))} />
                      </div>
                      <div className="space-y-1.5">
                        <Label>Base URL</Label>
                        <Input value={onyxConfig.base_url} onChange={(e) => setOnyxConfig((prev) => ({ ...prev, base_url: e.target.value }))} placeholder="http://localhost:3000" />
                      </div>
                      <div className="space-y-1.5">
                        <Label>API Key</Label>
                        <Input
                          type="password"
                          value={onyxConfig.api_key}
                          onChange={(e) => setOnyxConfig((prev) => ({ ...prev, api_key: e.target.value, has_api_key: prev.has_api_key || Boolean(e.target.value) }))}
                          placeholder={onyxConfig.has_api_key ? "已保存，留空则保持不变" : "按需填写 API Key"}
                        />
                      </div>
                      <div className="space-y-1.5">
                        <Label>检索路径</Label>
                        <Input value={onyxConfig.search_path} onChange={(e) => setOnyxConfig((prev) => ({ ...prev, search_path: e.target.value }))} placeholder="/api/chat/search" />
                      </div>
                      <div className="rounded-md border bg-gray-50 dark:bg-gray-900/30 p-3 text-xs text-gray-600 dark:text-gray-300 space-y-1">
                        <div>状态：{knowledgeTestResults.onyx?.status || "never_tested"}</div>
                        <div>结果：{knowledgeTestResults.onyx?.message || "尚未测试"}</div>
                        <div>时间：{knowledgeTestResults.onyx?.tested_at || "-"}</div>
                      </div>
                      <div className="flex justify-end">
                        <Button variant="outline" size="sm" onClick={() => handleTestKnowledgeProvider("onyx")} disabled={knowledgeTestTarget !== null || isSavingKnowledgeConfig}>
                          {knowledgeTestTarget === "onyx" ? <RefreshCw className="mr-2 h-3 w-3 animate-spin" /> : null}
                          测试 Onyx
                        </Button>
                      </div>
                    </div>

                    <div className="rounded-lg border p-4 space-y-4">
                      <div className="flex items-center justify-between">
                        <div>
                          <div className="text-sm font-medium">Dify</div>
                          <div className="text-[11px] text-gray-500 dark:text-gray-400">支持 Workflow Token 与 Dataset Token。测试通过后会自动尝试发现可选资源，Dataset 模式可直接以下拉选择 dataset_id。</div>
                        </div>
                        <Switch checked={difyConfig.enabled} onCheckedChange={(checked) => setDifyConfig((prev) => ({ ...prev, enabled: checked }))} />
                      </div>
                      <div className="space-y-1.5">
                        <Label>Base URL</Label>
                        <Input value={difyConfig.base_url} onChange={(e) => setDifyConfig((prev) => ({ ...prev, base_url: e.target.value }))} placeholder="http://localhost 或 http://localhost/v1" />
                      </div>
                      <div className="space-y-1.5">
                        <Label>API Key</Label>
                        <Input
                          type="password"
                          value={difyConfig.api_key}
                          onChange={(e) => setDifyConfig((prev) => ({ ...prev, api_key: e.target.value, has_api_key: prev.has_api_key || Boolean(e.target.value) }))}
                          placeholder={difyConfig.has_api_key ? "已保存，留空则保持不变" : "请输入 Dify API Key"}
                        />
                      </div>
                      <div className="space-y-1.5">
                        <Label>资源模式</Label>
                        <Select value={difyConfig.resource_mode} onValueChange={(value) => setDifyConfig((prev) => ({ ...prev, resource_mode: value as DifyConfig["resource_mode"] }))}>
                          <SelectTrigger>
                            <SelectValue placeholder="选择 Dify 资源模式" />
                          </SelectTrigger>
                          <SelectContent>
                            <SelectItem value="auto">自动识别</SelectItem>
                            <SelectItem value="workflow">Workflow</SelectItem>
                            <SelectItem value="dataset">Dataset</SelectItem>
                          </SelectContent>
                        </Select>
                      </div>
                      <div className="space-y-1.5">
                        <Label>Workflow ID（可选）</Label>
                        <Input value={difyConfig.workflow_id} onChange={(e) => setDifyConfig((prev) => ({ ...prev, workflow_id: e.target.value }))} placeholder="留空时使用 API Key 绑定的默认 Workflow" />
                      </div>
                      <div className="space-y-1.5">
                        <Label>Dataset ID（可选）</Label>
                        {getKnowledgeDiscoveryField("dify", "dataset_id")?.options?.length ? (
                          <div className="space-y-2">
                            <Select
                              value={difyConfig.dataset_id || "__empty__"}
                              onValueChange={(value) => setDifyConfig((prev) => ({ ...prev, dataset_id: value === "__empty__" ? "" : value }))}
                            >
                              <SelectTrigger>
                                <SelectValue placeholder={getKnowledgeDiscoveryField("dify", "dataset_id")?.placeholder || "测试通过后选择 dataset"} />
                              </SelectTrigger>
                              <SelectContent>
                                <SelectItem value="__empty__">自动选择 / 手动填写</SelectItem>
                                {getKnowledgeDiscoveryField("dify", "dataset_id")?.options.map((option) => (
                                  <SelectItem key={option.value} value={option.value}>
                                    {option.label}
                                  </SelectItem>
                                ))}
                              </SelectContent>
                            </Select>
                            <Input value={difyConfig.dataset_id} onChange={(e) => setDifyConfig((prev) => ({ ...prev, dataset_id: e.target.value }))} placeholder="也可手动输入 dataset_id" />
                          </div>
                        ) : (
                          <Input value={difyConfig.dataset_id} onChange={(e) => setDifyConfig((prev) => ({ ...prev, dataset_id: e.target.value }))} placeholder="dataset Token 可留空，测试时自动发现第一个可用数据集" />
                        )}
                      </div>
                      {knowledgeConnectorDiscovery.dify?.message ? (
                        <div className="rounded-md border border-dashed p-3 text-[11px] text-gray-500 dark:text-gray-400">
                          {knowledgeConnectorDiscovery.dify.message}
                        </div>
                      ) : null}
                      <div className="rounded-md border bg-gray-50 dark:bg-gray-900/30 p-3 text-xs text-gray-600 dark:text-gray-300 space-y-1">
                        <div>状态：{knowledgeTestResults.dify?.status || "never_tested"}</div>
                        <div>结果：{knowledgeTestResults.dify?.message || "尚未测试"}</div>
                        <div>时间：{knowledgeTestResults.dify?.tested_at || "-"}</div>
                      </div>
                      <div className="flex justify-end">
                        <Button variant="outline" size="sm" onClick={() => handleTestKnowledgeProvider("dify")} disabled={knowledgeTestTarget !== null || isSavingKnowledgeConfig}>
                          {knowledgeTestTarget === "dify" ? <RefreshCw className="mr-2 h-3 w-3 animate-spin" /> : null}
                          测试 Dify
                        </Button>
                      </div>
                    </div>
                  </div>

                  <div className="space-y-3">
                    <div>
                      <div className="text-sm font-medium">扩展连接器模板</div>
                      <div className="text-xs text-gray-500 dark:text-gray-400">下方展示 RagFlow、FastGPT、Flowise、Qdrant、Milvus、Weaviate、pgvector、Elasticsearch、Generic HTTP 与 MCP Connector。Onyx / Dify 保持在上方单列配置。</div>
                    </div>
                    <div className="grid grid-cols-1 xl:grid-cols-2 gap-4">
                      {knowledgeConnectors.map((connector) => {
                        const testResult = knowledgeTestResults[connector.id];
                        const connectorType = connector.type || connector.id;
                        const databaseDiscoveryField = getKnowledgeDiscoveryField(connector.id, "database");
                        const collectionDiscoveryField = getKnowledgeDiscoveryField(connector.id, "collection_name");
                        const indexDiscoveryField = getKnowledgeDiscoveryField(connector.id, "index_name");
                        return (
                          <div key={connector.id} className="rounded-lg border p-4 space-y-4 bg-gray-50/40 dark:bg-gray-900/20">
                            <div className="flex items-center justify-between gap-4">
                              <div>
                                <div className="text-sm font-medium">{connector.label}</div>
                                <div className="text-[11px] text-gray-500 dark:text-gray-400">{connector.description || "可按需填写连接参数并单独测试。"}</div>
                              </div>
                              <Switch checked={connector.enabled} onCheckedChange={(checked) => updateKnowledgeConnector(connector.id, "enabled", checked)} />
                            </div>

                            {KB_CONNECTORS_WITH_BASE_URL.has(connectorType) ? (
                              <div className="space-y-1.5">
                                <Label>{connectorType === "milvus" ? "REST Base URL（可选）" : "Base URL"}</Label>
                                <Input
                                  value={connector.base_url}
                                  onChange={(e) => updateKnowledgeConnector(connector.id, "base_url", e.target.value)}
                                  placeholder={connectorType === "mcp" ? "http://localhost:8081" : "http://localhost:8080"}
                                />
                              </div>
                            ) : null}

                            {KB_CONNECTORS_WITH_API_KEY.has(connectorType) ? (
                              <div className="space-y-1.5">
                                <Label>API Key</Label>
                                <Input
                                  type="password"
                                  value={connector.api_key}
                                  onChange={(e) => updateKnowledgeConnector(connector.id, "api_key", e.target.value)}
                                  placeholder={connector.has_api_key ? "已保存，留空则保持不变" : "按需填写 API Key"}
                                />
                              </div>
                            ) : null}

                            {KB_CONNECTORS_WITH_HOST_PORT.has(connectorType) ? (
                              <div className="grid grid-cols-2 gap-3">
                                <div className="space-y-1.5">
                                  <Label>Host</Label>
                                  <Input value={connector.host} onChange={(e) => updateKnowledgeConnector(connector.id, "host", e.target.value)} placeholder="localhost" />
                                </div>
                                <div className="space-y-1.5">
                                  <Label>Port</Label>
                                  <Input value={connector.port} onChange={(e) => updateKnowledgeConnector(connector.id, "port", e.target.value)} placeholder="5432" />
                                </div>
                              </div>
                            ) : null}

                            {KB_CONNECTORS_WITH_DATABASE.has(connectorType) ? (
                              <div className="space-y-1.5">
                                <Label>Database</Label>
                                {databaseDiscoveryField?.options?.length ? (
                                  <div className="space-y-2">
                                    <Select value={connector.database || "__empty__"} onValueChange={(value) => updateKnowledgeConnector(connector.id, "database", value === "__empty__" ? "" : value)}>
                                      <SelectTrigger>
                                        <SelectValue placeholder={databaseDiscoveryField.placeholder || "选择数据库"} />
                                      </SelectTrigger>
                                      <SelectContent>
                                        <SelectItem value="__empty__">手动填写</SelectItem>
                                        {databaseDiscoveryField.options.map((option) => (
                                          <SelectItem key={option.value} value={option.value}>{option.label}</SelectItem>
                                        ))}
                                      </SelectContent>
                                    </Select>
                                    <Input value={connector.database} onChange={(e) => updateKnowledgeConnector(connector.id, "database", e.target.value)} placeholder="也可手动输入数据库名" />
                                  </div>
                                ) : (
                                  <Input value={connector.database} onChange={(e) => updateKnowledgeConnector(connector.id, "database", e.target.value)} placeholder="postgres" />
                                )}
                              </div>
                            ) : null}

                            {KB_CONNECTORS_WITH_USERNAME.has(connectorType) ? (
                              <div className="space-y-1.5">
                                <Label>用户名</Label>
                                <Input value={connector.username} onChange={(e) => updateKnowledgeConnector(connector.id, "username", e.target.value)} placeholder="按需填写" />
                              </div>
                            ) : null}

                            {KB_CONNECTORS_WITH_PASSWORD.has(connectorType) ? (
                              <div className="space-y-1.5">
                                <Label>密码</Label>
                                <Input
                                  type="password"
                                  value={connector.password}
                                  onChange={(e) => updateKnowledgeConnector(connector.id, "password", e.target.value)}
                                  placeholder={connector.has_password ? "已保存，留空则保持不变" : "按需填写数据库密码"}
                                />
                              </div>
                            ) : null}

                            {KB_CONNECTORS_WITH_HEALTH_PATH.has(connectorType) ? (
                              <div className="space-y-1.5">
                                <Label>健康检查路径</Label>
                                <Input value={connector.health_path} onChange={(e) => updateKnowledgeConnector(connector.id, "health_path", e.target.value)} placeholder="/health" />
                              </div>
                            ) : null}

                            {KB_CONNECTORS_WITH_QUERY_PATH.has(connectorType) ? (
                              <div className="space-y-1.5">
                                <Label>查询/调用路径</Label>
                                <Input value={connector.query_path} onChange={(e) => updateKnowledgeConnector(connector.id, "query_path", e.target.value)} placeholder="/query" />
                              </div>
                            ) : null}

                            {KB_CONNECTORS_WITH_COLLECTION.has(connectorType) ? (
                              <div className="space-y-1.5">
                                <Label>{connectorType === "pgvector" ? "表 / 集合名" : "集合名（可选）"}</Label>
                                {collectionDiscoveryField?.options?.length ? (
                                  <div className="space-y-2">
                                    <Select value={connector.collection_name || "__empty__"} onValueChange={(value) => updateKnowledgeConnector(connector.id, "collection_name", value === "__empty__" ? "" : value)}>
                                      <SelectTrigger>
                                        <SelectValue placeholder={collectionDiscoveryField.placeholder || "选择集合 / 表"} />
                                      </SelectTrigger>
                                      <SelectContent>
                                        <SelectItem value="__empty__">手动填写</SelectItem>
                                        {collectionDiscoveryField.options.map((option) => (
                                          <SelectItem key={option.value} value={option.value}>{option.label}</SelectItem>
                                        ))}
                                      </SelectContent>
                                    </Select>
                                    <Input value={connector.collection_name} onChange={(e) => updateKnowledgeConnector(connector.id, "collection_name", e.target.value)} placeholder="也可手动输入集合 / 表名" />
                                  </div>
                                ) : (
                                  <Input value={connector.collection_name} onChange={(e) => updateKnowledgeConnector(connector.id, "collection_name", e.target.value)} placeholder="按需填写" />
                                )}
                              </div>
                            ) : null}

                            {KB_CONNECTORS_WITH_INDEX.has(connectorType) ? (
                              <div className="space-y-1.5">
                                <Label>索引名（可选）</Label>
                                {indexDiscoveryField?.options?.length ? (
                                  <div className="space-y-2">
                                    <Select value={connector.index_name || "__empty__"} onValueChange={(value) => updateKnowledgeConnector(connector.id, "index_name", value === "__empty__" ? "" : value)}>
                                      <SelectTrigger>
                                        <SelectValue placeholder={indexDiscoveryField.placeholder || "选择索引"} />
                                      </SelectTrigger>
                                      <SelectContent>
                                        <SelectItem value="__empty__">手动填写</SelectItem>
                                        {indexDiscoveryField.options.map((option) => (
                                          <SelectItem key={option.value} value={option.value}>{option.label}</SelectItem>
                                        ))}
                                      </SelectContent>
                                    </Select>
                                    <Input value={connector.index_name} onChange={(e) => updateKnowledgeConnector(connector.id, "index_name", e.target.value)} placeholder="也可手动输入索引名" />
                                  </div>
                                ) : (
                                  <Input value={connector.index_name} onChange={(e) => updateKnowledgeConnector(connector.id, "index_name", e.target.value)} placeholder="按需填写" />
                                )}
                              </div>
                            ) : null}

                            {knowledgeConnectorDiscovery[connector.id]?.message ? (
                              <div className="rounded-md border border-dashed p-3 text-[11px] text-gray-500 dark:text-gray-400">
                                {knowledgeConnectorDiscovery[connector.id]?.message}
                              </div>
                            ) : null}

                            {connectorType === "mcp" ? (
                              <div className="space-y-1.5">
                                <Label>传输方式</Label>
                                <Select value={connector.transport} onValueChange={(value) => updateKnowledgeConnector(connector.id, "transport", value as KnowledgeConnectorConfig["transport"])}>
                                  <SelectTrigger>
                                    <SelectValue placeholder="选择 MCP 传输方式" />
                                  </SelectTrigger>
                                  <SelectContent>
                                    <SelectItem value="http">HTTP</SelectItem>
                                    <SelectItem value="sse">SSE</SelectItem>
                                    <SelectItem value="stdio">stdio</SelectItem>
                                  </SelectContent>
                                </Select>
                              </div>
                            ) : null}

                            <div className="rounded-md border bg-white dark:bg-gray-950 p-3 text-xs text-gray-600 dark:text-gray-300 space-y-1">
                              <div>状态：{testResult?.status || "never_tested"}</div>
                              <div>结果：{testResult?.message || "尚未测试"}</div>
                              <div>时间：{testResult?.tested_at || "-"}</div>
                            </div>

                            <div className="flex justify-end">
                              <Button variant="outline" size="sm" onClick={() => handleTestKnowledgeProvider(connector.id)} disabled={knowledgeTestTarget !== null || isSavingKnowledgeConfig}>
                                {knowledgeTestTarget === connector.id ? <RefreshCw className="mr-2 h-3 w-3 animate-spin" /> : null}
                                测试 {getKnowledgeConnectorTestLabel(connector.id)}
                              </Button>
                            </div>
                          </div>
                        );
                      })}
                    </div>
                  </div>

                  {showKnowledgeHints ? (
                    <div className="rounded-lg border border-dashed p-4 text-xs text-gray-500 dark:text-gray-400">
                      建议先保存，再分别测试各连接器。保存成功不代表可用，只有测试通过才会更新最近测试状态；Dify dataset Token 在未填写 dataset_id 时会在测试时自动探测第一个可用数据集。
                    </div>
                  ) : null}
                </div>
              </section>
            </TabsContent>

            <TabsContent value="marketplace" className="mt-4 flex-1 overflow-y-auto">
              <MarketplaceSettingsPanel
                catalog={marketplaceCatalog}
                isLoading={isLoadingMarketplace}
                isActing={isMarketplaceActionPending}
                onRefresh={handleRefreshMarketplace}
                onInstall={handleInstallMarketplaceItem}
                onUpdateStatus={handleUpdateMarketplaceItemStatus}
                onUninstall={handleUninstallMarketplaceItem}
                onRegisterSkill={handleRegisterMarketplaceSkill}
              />
            </TabsContent>

            <TabsContent value="loginActivity" className="mt-4 flex-1 overflow-y-auto">
              <UserLoginActivityPanel
                currentUser={currentUser}
                configSnapshots={configSnapshots}
                isLoadingConfigSnapshots={isLoadingConfigSnapshots}
                isSavingConfigSnapshot={isSavingConfigSnapshot}
                loadingConfigSnapshotId={loadingConfigSnapshotId}
                deletingConfigSnapshotId={deletingConfigSnapshotId}
                onRefreshConfigSnapshots={handleRefreshConfigSnapshots}
                onSaveConfigSnapshot={handleSaveConfigSnapshot}
                onLoadConfigSnapshot={handleLoadConfigSnapshot}
                onDeleteConfigSnapshot={handleDeleteConfigSnapshot}
              />
            </TabsContent>
          </Tabs>
        </div>
        <AlertDialog
          open={Boolean(pendingDeleteConnection)}
          onOpenChange={(open) => {
            if (!open) {
              setPendingDeleteConnection(null);
            }
          }}
        >
          <AlertDialogContent>
            <AlertDialogHeader>
              <AlertDialogTitle>确认删除数据库连接？</AlertDialogTitle>
              <AlertDialogDescription>
                {pendingDeleteConnection?.saved
                  ? `将删除连接“${pendingDeleteConnection.label || ""}”，此操作不可撤销。`
                  : `将移除尚未保存的连接“${pendingDeleteConnection?.label || ""}”。`}
              </AlertDialogDescription>
            </AlertDialogHeader>
            <AlertDialogFooter>
              <AlertDialogCancel>取消</AlertDialogCancel>
              <AlertDialogAction asChild>
                <Button
                  variant="destructive"
                  disabled={
                    !pendingDeleteConnection || deletingDbConnectionId === pendingDeleteConnection.id
                  }
                  onClick={async () => {
                    if (!pendingDeleteConnection) {
                      return;
                    }
                    const target = pendingDeleteConnection;
                    await handleDeleteSavedDbConnection(target.id);
                    setPendingDeleteConnection(null);
                  }}
                >
                  {pendingDeleteConnection && deletingDbConnectionId === pendingDeleteConnection.id
                    ? "删除中..."
                    : "确认删除"}
                </Button>
              </AlertDialogAction>
            </AlertDialogFooter>
          </AlertDialogContent>
        </AlertDialog>
        <DialogFooter className="px-6 py-4 border-t justify-between">
          <div className="flex items-center gap-2 text-xs text-gray-500 dark:text-gray-400">
            {systemSettingsTab === "model"
              ? "模型提供商配置编辑中"
              : systemSettingsTab === "database"
                ? activeDbConnection
                  ? `${activeDbConnection.label || "未命名连接"}：${isDbConnectionTested(activeDbConnection) ? "测试通过" : "未测试"}${isDbConnectionDirty(activeDbConnection) ? "（有未保存的修改）" : ""}`
                  : "尚无数据库连接"
                : systemSettingsTab === "dictionary"
                  ? "数据字典：离线知识、已确认融合字典、当前数据库结构"
                : systemSettingsTab === "tactics"
                  ? "战法库：查看、编辑、版本记录、导入导出；审核发布后供分析参考"
                : systemSettingsTab === "history"
                  ? `已加载分析历史 ${analysisHistoryRuns.length} 条`
                : systemSettingsTab === "marketplace"
                  ? `已安装 ${marketplaceCatalog?.summary.installed_count || 0} 项，启用 ${marketplaceCatalog?.summary.enabled_count || 0} 项，已接入 ${marketplaceCatalog?.summary.ready_count || 0} 项`
                : systemSettingsTab === "loginActivity"
                  ? "超级管理员登录审计与使用情况总览"
                : knowledgeSettingsLoaded
                  ? "配置已加载"
                  : "尚未加载配置"}
          </div>
          <div className="flex items-center gap-2">
            {systemSettingsTab === "model" ? (
              <Button onClick={() => void commitModelSave()} disabled={isCommittingEdit}>
                {editingModelId ? "保存编辑" : "保存模型配置"}
              </Button>
            ) : null}
            {systemSettingsTab === "database" ? (
              <Button onClick={() => handleSaveDatabaseConfig()} disabled={!activeDbConnection}>保存数据库配置</Button>
            ) : null}
            {systemSettingsTab === "history" ? (
              <Button onClick={handleSaveAnalysisHistorySettings} disabled={isSavingAnalysisHistorySettings}>
                {isSavingAnalysisHistorySettings ? <RefreshCw className="mr-2 h-4 w-4 animate-spin" /> : null}
                保存历史配置
              </Button>
            ) : null}
            {systemSettingsTab === "knowledge" ? (
              <Button onClick={handleSaveKnowledgeConfig} disabled={isSavingKnowledgeConfig || isLoadingKnowledgeConfig}>
                {isSavingKnowledgeConfig ? <RefreshCw className="mr-2 h-4 w-4 animate-spin" /> : null}
                保存知识库配置
              </Button>
            ) : null}
            <Button variant="outline" onClick={() => onOpenChange(false)}>关闭</Button>
          </div>
        </DialogFooter>
      </DialogContent>
    </Dialog>
    <Dialog open={showOdpsHelp} onOpenChange={setShowOdpsHelp}>
      <DialogContent className="max-h-[85vh] max-w-2xl overflow-y-auto">
        <DialogHeader>
          <DialogTitle>ODPS / MaxCompute 高级连接说明</DialogTitle>
          <DialogDescription>服务 Endpoint 与结果 Tunnel 是两条不同通路。私网环境中测试连接成功，不代表 Tunnel 一定可达。</DialogDescription>
        </DialogHeader>
        <div className="space-y-4 text-sm leading-6">
          <div><strong>ODPS Endpoint 地址</strong><p className="text-muted-foreground">PyODPS 提交 SQL、读取 Project 和元数据所用的服务地址。私网容器应填写本环境实际可达的 VPC/企业专属 Endpoint，不能照抄公网示例。</p></div>
          <div><strong>Project 名称</strong><p className="text-muted-foreground">MaxCompute 项目空间，相当于当前数据源的逻辑数据库。SQL 中的表必须属于该 Project，或具有跨 Project 权限。</p></div>
          <div><strong>Schema</strong><p className="text-muted-foreground">Project 内的可选对象分组。只有项目已启用 Schema 并需要访问非默认 Schema 时才填写；留空使用 Project 默认范围。</p></div>
          <div><strong>Endpoint 类型</strong><p className="text-muted-foreground">用于标记公网、VPC 或自定义部署，方便排错和配置管理；真正生效的是上方填写的 Endpoint 地址。</p></div>
          <div><strong>Tunnel Endpoint</strong><p className="text-muted-foreground">用于高速下载查询结果，可与服务 Endpoint 不同。留空时由 PyODPS 路由；若私网中不可达，系统会回退旧 Result 接口，预览仍可读取少量结果。需要复杂类型或大结果下载时再配置可达的私网 Tunnel。</p></div>
          <div><strong>Quota Name</strong><p className="text-muted-foreground">指定 SQL/Tunnel 使用的计算或传输配额。留空使用 Project 默认配额；只有管理员给出专用配额名称时才填写。</p></div>
          <div><strong>Logview Host</strong><p className="text-muted-foreground">生成任务诊断链接的主机地址，不负责执行 SQL。隔离网络中无法访问 Logview 不影响 SQL 本身，但链接可能打不开。</p></div>
          <div><strong>结果读取方式</strong><p className="text-muted-foreground">查询结果经 Instance Tunnel 还是旧 Result 接口读取。“自动”由 PyODPS 决定并回退；“仅 Result 接口”适合私网没有 Tunnel 路由的情形。与 MCP 管理页“数据源配置”里的同名项是同一项设置，两边改哪边都一样。</p></div>
          <div><strong>使用服务端环境变量凭据</strong><p className="text-muted-foreground">开启后，Access Key Secret 不由浏览器填写或保存，而由后端容器读取 ALIBABA_CLOUD_ACCESS_KEY_ID / ALIBABA_CLOUD_ACCESS_KEY_SECRET（也兼容 ODPS_ACCESS_ID / ODPS_ACCESS_KEY）。适合离线部署和统一密钥管理；容器未注入这些变量时连接会失败。</p></div>
          <div><strong>连接属性</strong><p className="text-muted-foreground">每行 key=value。也可以在这里写 use_instance_tunnel=true / false 指定读取方式，但“结果读取方式”里选了具体方式时以选中的为准。以 odps. 开头的项会作为 SQL hint 传给 MaxCompute，例如 odps.sql.type.system.odps2=true。</p></div>
          <p className="rounded-md bg-cyan-50 p-3 text-xs text-cyan-900 dark:bg-cyan-950/40 dark:text-cyan-100">建议私网预览先不填写 Tunnel Endpoint，也不要强制开启 InstanceTunnel；确认小结果可读后，再按内网管理员提供的 Tunnel 地址启用高速结果下载。</p>
        </div>
        <DialogFooter><Button type="button" onClick={() => setShowOdpsHelp(false)}>知道了</Button></DialogFooter>
      </DialogContent>
    </Dialog>
    </>
  );
}
