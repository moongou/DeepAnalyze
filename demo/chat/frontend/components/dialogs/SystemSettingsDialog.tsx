"use client";

import { useEffect, useMemo, useState } from "react";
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
import { MODEL_CONFIG_ROLE_OPTIONS, MODEL_PROVIDER_PRESETS, parseModelHeadersInput, type ModelConfigRole, type ModelProviderConfig, type StartupMode } from "@/lib/config";
import { isSuperUserUsername } from "@/lib/userRoles";
import { Database, RefreshCw, Sparkles, Play, ChevronDown, ChevronRight } from "lucide-react";
import {
  AnalysisHistorySettingsPanel,
  type AnalysisHistoryEvent,
  type AnalysisHistoryRunSummary,
  type AnalysisHistorySettings,
} from "./AnalysisHistorySettingsPanel";
import {
  DataDictionarySettingsPanel,
  type DataDictionaryKnowledgeEntry,
} from "./DataDictionarySettingsPanel";
import {
  MarketplaceSettingsPanel,
  type MarketplaceCatalog,
  type MarketplaceInstallOptions,
  type MarketplaceItemType,
  type MarketplaceSkillDraft,
} from "./MarketplaceSettingsPanel";
import { CaseFindingSettingsPanel } from "./CaseFindingSettingsPanel";
import { UserLoginActivityPanel } from "./UserLoginActivityPanel";

export type SystemSettingsTab = "model" | "database" | "knowledge" | "history" | "dictionary" | "marketplace" | "caseFinding" | "loginActivity";

interface DbConfig {
  host: string;
  port: string;
  user: string;
  password: string;
  database: string;
}

interface SavedDatabaseConnection {
  id: string;
  dbType: string;
  label: string;
  config: {
    host?: string;
    port?: string;
    user?: string;
    password?: string;
    database: string;
  };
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
  workflow_id: string;
  has_api_key: boolean;
}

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
  handleFetchModelListForRole: (role: ModelConfigRole) => void;
  handleTestModelConnectionForRole: (role: ModelConfigRole) => void;
  handleSaveModelConfigForRole: (role: ModelConfigRole) => void;
  // Database tab
  dbType: string;
  handleDbTypeChange: (type: string) => void;
  dbConfig: DbConfig;
  setDbConfig: (config: DbConfig) => void;
  getDefaultPort: (type: string) => string;
  availableDatabaseNames: string[];
  isLoadingDatabaseNames: boolean;
  databaseListError: string;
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
  handleApplySavedDbConnection: (connectionId: string) => void;
  handleDeleteSavedDbConnection: (connectionId: string) => void;
  deletingDbConnectionId: string | null;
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
  handleRefreshConfigSnapshots: () => void;
  handleSaveConfigSnapshot: (name?: string) => void;
  handleLoadConfigSnapshot: (snapshotId: string) => void;
  caseFindingConfigReloadToken: number;
  caseFindingManualAnalyzeModelConfigs: Record<ModelConfigRole, ModelProviderConfig>;
  selectedDatabaseSources: Array<unknown>;
  handleApplyManualCaseAnalysis: (analysisPrompt: string) => void;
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
  knowledgeTestResults: Record<string, { status: string; message: string; tested_at: string | null }>;
  handleTestKnowledgeProvider: (provider: "onyx" | "dify" | "all") => void;
  knowledgeTestTarget: "onyx" | "dify" | "all" | null;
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
  { id: "mssql", label: "SQL Server", icon: "🪟" },
  { id: "postgresql", label: "PostgreSQL", icon: "🐘" },
  { id: "oracle", label: "Oracle", icon: "🏢" },
  { id: "sqlite", label: "SQLite", icon: "📂" },
];

export function SystemSettingsDialog({
  open, onOpenChange, startupMode, systemSettingsTab, setSystemSettingsTab,
  modelRoleStates, setModelProviderConfigByRole, applyModelPresetForRole,
  setShowRawModelHeadersByRole, setModelHeadersInputByRole,
  handleFetchModelListForRole, handleTestModelConnectionForRole, handleSaveModelConfigForRole,
  dbType, handleDbTypeChange, dbConfig, setDbConfig, getDefaultPort,
  availableDatabaseNames, isLoadingDatabaseNames, databaseListError,
  dbContextSummary, dbKnowledgeSummary, dbKnowledgeUpdatedAt,
  isLoadingDbContext, handleLoadDbContext, handleFetchDatabaseNames,
  handleTestConnection, isTestingDb, isDbTested,
  dbPrompt, setDbPrompt, handleGenerateSql, isGeneratingSql,
  dbGeneratedSql, setDbGeneratedSql, dbDatasetName, setDbDatasetName,
  dbExecuteMode, setDbExecuteMode,
  dbPreviewColumns, dbPreviewRows, dbPreviewRowCount, dbPreviewTruncated, dbPreviewMaxRows,
  handlePreviewSql, isPreviewingDbSql,
  handleExecuteDbSql, isExecutingDbSql,
  handleSaveDatabaseConfig,
  savedDbConnections, selectedDbSourceIds,
  handleToggleSavedDbSourceSelection, handleApplySavedDbConnection, handleDeleteSavedDbConnection,
  deletingDbConnectionId,
  analysisHistorySettings, setAnalysisHistorySettings,
  analysisHistoryRuns, analysisHistoryStats,
  selectedAnalysisHistoryRun, analysisHistoryEvents,
  isLoadingAnalysisHistory, isLoadingAnalysisHistoryDetail,
  isSavingAnalysisHistorySettings, isDeletingAnalysisHistory,
  handleRefreshAnalysisHistory, handleSelectAnalysisHistoryRun, handleSaveAnalysisHistorySettings, handleDeleteAnalysisHistorySessions,
  configSnapshots, isLoadingConfigSnapshots, isSavingConfigSnapshot, loadingConfigSnapshotId,
  handleRefreshConfigSnapshots, handleSaveConfigSnapshot, handleLoadConfigSnapshot,
  caseFindingConfigReloadToken, caseFindingManualAnalyzeModelConfigs, selectedDatabaseSources, handleApplyManualCaseAnalysis,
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
  knowledgeTestResults, handleTestKnowledgeProvider, knowledgeTestTarget,
  isSavingKnowledgeConfig, handleSaveKnowledgeConfig, knowledgeSettingsLoaded,
  marketplaceCatalog, isLoadingMarketplace, isMarketplaceActionPending,
  handleRefreshMarketplace, handleInstallMarketplaceItem, handleUpdateMarketplaceItemStatus,
  handleUninstallMarketplaceItem, handleRegisterMarketplaceSkill,
}: SystemSettingsDialogProps) {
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

  const formattedDbKnowledgeUpdatedAt = dbKnowledgeUpdatedAt
    ? (() => {
        const parsed = new Date(dbKnowledgeUpdatedAt);
        if (Number.isNaN(parsed.getTime())) {
          return dbKnowledgeUpdatedAt;
        }
        return parsed.toLocaleString("zh-CN", { hour12: false });
      })()
    : "-";

  const [expandedDbGroups, setExpandedDbGroups] = useState<Record<string, boolean>>({});
  const [pendingDeleteConnection, setPendingDeleteConnection] = useState<SavedDatabaseConnection | null>(null);
  const dbGroupStateStorageKey = useMemo(() => {
    const normalizedUser = String(currentUser || "default").trim() || "default";
    return `dbGroupExpandedState:${normalizedUser}`;
  }, [currentUser]);

  const dbTypeMeta = useMemo(() => {
    const typeMap: Record<string, { label: string; icon: string }> = {};
    DB_TYPES.forEach((item) => {
      typeMap[item.id] = { label: item.label, icon: item.icon };
    });
    return typeMap;
  }, []);

  const groupedSavedConnections = useMemo(() => {
    const grouped: Record<string, SavedDatabaseConnection[]> = {};
    savedDbConnections.forEach((connection) => {
      const key = connection.dbType || "unknown";
      if (!grouped[key]) {
        grouped[key] = [];
      }
      grouped[key].push(connection);
    });

    const order = DB_TYPES.map((item) => item.id);
    return Object.entries(grouped).sort((left, right) => {
      const leftIndex = order.indexOf(left[0]);
      const rightIndex = order.indexOf(right[0]);
      const normalizedLeft = leftIndex === -1 ? Number.MAX_SAFE_INTEGER : leftIndex;
      const normalizedRight = rightIndex === -1 ? Number.MAX_SAFE_INTEGER : rightIndex;
      if (normalizedLeft !== normalizedRight) {
        return normalizedLeft - normalizedRight;
      }
      return left[0].localeCompare(right[0]);
    });
  }, [savedDbConnections]);

  const selectedDbSourceIdSet = useMemo(() => new Set(selectedDbSourceIds), [selectedDbSourceIds]);

  const isGroupExpanded = (groupType: string) => {
    if (expandedDbGroups[groupType] !== undefined) {
      return expandedDbGroups[groupType];
    }
    return groupType === dbType;
  };

  const toggleDbGroup = (groupType: string) => {
    setExpandedDbGroups((prev) => {
      const nextValue = !(prev[groupType] ?? groupType === dbType);
      return {
        ...prev,
        [groupType]: nextValue,
      };
    });
  };

  useEffect(() => {
    if (typeof window === "undefined") {
      return;
    }

    try {
      const raw = localStorage.getItem(dbGroupStateStorageKey);
      if (!raw) {
        setExpandedDbGroups({});
        return;
      }

      const parsed = JSON.parse(raw);
      if (!parsed || typeof parsed !== "object" || Array.isArray(parsed)) {
        setExpandedDbGroups({});
        return;
      }

      const normalized: Record<string, boolean> = {};
      Object.entries(parsed as Record<string, unknown>).forEach(([key, value]) => {
        if (typeof value === "boolean") {
          normalized[key] = value;
        }
      });

      setExpandedDbGroups(normalized);
    } catch {
      setExpandedDbGroups({});
    }
  }, [dbGroupStateStorageKey]);

  useEffect(() => {
    if (typeof window === "undefined") {
      return;
    }

    try {
      localStorage.setItem(dbGroupStateStorageKey, JSON.stringify(expandedDbGroups));
    } catch {
      // 忽略浏览器存储异常，保持界面可用
    }
  }, [dbGroupStateStorageKey, expandedDbGroups]);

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
            <TabsList className={`grid w-full max-w-[1280px] ${isSuperUser ? "grid-cols-8" : "grid-cols-7"}`}>
              <TabsTrigger value="model">模型设置</TabsTrigger>
              <TabsTrigger value="database">数据库设置</TabsTrigger>
              <TabsTrigger value="knowledge">知识库设置</TabsTrigger>
              <TabsTrigger value="marketplace">工具与技能</TabsTrigger>
              <TabsTrigger value="dictionary">数据字典</TabsTrigger>
              <TabsTrigger value="caseFinding">以案找案</TabsTrigger>
              <TabsTrigger value="history">分析历史</TabsTrigger>
              {isSuperUser ? <TabsTrigger value="loginActivity">登录管理</TabsTrigger> : null}
            </TabsList>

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
                        onClick={() => handleFetchModelListForRole(activeModelRole)}
                        disabled={activeModelRoleState.isFetchingModelList}
                      >
                        {activeModelRoleState.isFetchingModelList ? <RefreshCw className="mr-2 h-3 w-3 animate-spin" /> : null}
                        获取模型名称
                      </Button>
                      <Button
                        variant="outline"
                        size="sm"
                        onClick={() => handleTestModelConnectionForRole(activeModelRole)}
                        disabled={activeModelRoleState.isTestingModelConnection}
                      >
                        {activeModelRoleState.isTestingModelConnection ? <RefreshCw className="mr-2 h-3 w-3 animate-spin" /> : <Play className="mr-2 h-3 w-3" />}
                        连通测试
                      </Button>
                      <Button size="sm" onClick={() => handleSaveModelConfigForRole(activeModelRole)}>
                        保存当前提供商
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

                <div className="grid grid-cols-1 gap-3 md:grid-cols-2 xl:grid-cols-3">
                  <div className="space-y-1.5">
                    <Label htmlFor={`model-preset-${activeModelRole}`}>提供商预设</Label>
                    <Select value={activeModelProviderConfig.id} onValueChange={(value) => applyModelPresetForRole(activeModelRole, value)}>
                      <SelectTrigger id={`model-preset-${activeModelRole}`}>
                        <SelectValue placeholder="选择提供商预设" />
                      </SelectTrigger>
                      <SelectContent>
                        {availablePresets.map((preset) => (
                          <SelectItem key={preset.id} value={preset.id}>
                            {preset.label}
                          </SelectItem>
                        ))}
                      </SelectContent>
                    </Select>
                    <div className="text-[11px] text-gray-500 dark:text-gray-400">
                      {activeModelProviderConfig.description || "选择预设后可继续微调模型、Base URL 与认证信息。"}
                    </div>
                  </div>

                  <div className="space-y-1.5">
                    <Label htmlFor={`model-provider-type-${activeModelRole}`}>Provider 协议类型</Label>
                    <Input
                      id={`model-provider-type-${activeModelRole}`}
                      value={activeModelProviderConfig.providerType}
                      onChange={(e) =>
                        setModelProviderConfigByRole(activeModelRole, (prev) => ({
                          ...prev,
                          providerType: e.target.value,
                        }))
                      }
                    />
                  </div>

                  <div className="space-y-1.5">
                    <Label htmlFor={`model-label-${activeModelRole}`}>显示名称</Label>
                    <Input
                      id={`model-label-${activeModelRole}`}
                      value={activeModelProviderConfig.label}
                      onChange={(e) =>
                        setModelProviderConfigByRole(activeModelRole, (prev) => ({ ...prev, label: e.target.value }))
                      }
                    />
                  </div>

                  <div className="space-y-1.5">
                    <Label htmlFor={`model-name-${activeModelRole}`}>模型名</Label>
                    <Input
                      id={`model-name-${activeModelRole}`}
                      value={activeModelProviderConfig.model}
                      onChange={(e) =>
                        setModelProviderConfigByRole(activeModelRole, (prev) => ({ ...prev, model: e.target.value }))
                      }
                      placeholder="可手动输入模型名称"
                    />
                    {activeModelRoleState.availableModels.length > 0 ? (
                      <Select
                        value={activeModelProviderConfig.model}
                        onValueChange={(value) =>
                          setModelProviderConfigByRole(activeModelRole, (prev) => ({ ...prev, model: value }))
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
                    <div className="text-[11px] text-gray-500 dark:text-gray-400">
                      {activeModelRoleState.availableModels.length > 0
                        ? `已获取 ${activeModelRoleState.availableModels.length} 个模型；可手动输入覆盖，手填名称优先。`
                        : "未获取模型列表时可手动输入模型名称；后续拉取结果仅作辅助选择。"}
                    </div>
                  </div>

                  <div className="space-y-1.5 md:col-span-2 xl:col-span-2">
                    <Label htmlFor={`model-base-url-${activeModelRole}`}>Base URL</Label>
                    <Input
                      id={`model-base-url-${activeModelRole}`}
                      value={activeModelProviderConfig.baseUrl}
                      onChange={(e) =>
                        setModelProviderConfigByRole(activeModelRole, (prev) => ({ ...prev, baseUrl: e.target.value }))
                      }
                    />
                  </div>

                  <div className="space-y-1.5 md:col-span-2 xl:col-span-1">
                    <Label htmlFor={`model-api-key-${activeModelRole}`}>API Key</Label>
                    <Input
                      id={`model-api-key-${activeModelRole}`}
                      type="password"
                      value={activeModelProviderConfig.apiKey}
                      onChange={(e) =>
                        setModelProviderConfigByRole(activeModelRole, (prev) => ({ ...prev, apiKey: e.target.value }))
                      }
                    />
                  </div>

                  <div className="space-y-1.5 md:col-span-2 xl:col-span-3">
                    <Label htmlFor={`model-description-${activeModelRole}`}>描述</Label>
                    <Input
                      id={`model-description-${activeModelRole}`}
                      value={activeModelProviderConfig.description}
                      onChange={(e) =>
                        setModelProviderConfigByRole(activeModelRole, (prev) => ({ ...prev, description: e.target.value }))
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
                      value={activeModelRoleState.modelHeadersInput}
                      onChange={(e) => {
                        const nextValue = e.target.value;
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
              </section>
            </TabsContent>

            <TabsContent value="database" className="mt-4 flex-1 overflow-y-auto">
              <div className="h-full min-h-0 overflow-hidden rounded-lg border">
                <ResizablePanelGroup direction="horizontal" className="h-full min-h-[560px]">
                  <ResizablePanel defaultSize={20} minSize={15} className="bg-gray-50 dark:bg-gray-900/20 border-r">
                    <div className="p-4 space-y-4">
                      <Label className="text-sm font-semibold">选择数据库类型</Label>
                      <RadioGroup value={dbType} onValueChange={handleDbTypeChange} className="space-y-2">
                        {DB_TYPES.map((item) => (
                          <div key={item.id} className="flex items-center space-x-2 p-2 rounded hover:bg-gray-100 dark:hover:bg-gray-800 transition-colors">
                            <RadioGroupItem value={item.id} id={`system-${item.id}`} />
                            <Label htmlFor={`system-${item.id}`} className="flex-1 cursor-pointer flex items-center gap-2">
                              <span>{item.icon}</span>
                              <span>{item.label}</span>
                            </Label>
                          </div>
                        ))}
                      </RadioGroup>
                    </div>
                  </ResizablePanel>

                  <ResizableHandle withHandle />

                  <ResizablePanel defaultSize={80} minSize={50}>
                    <div className="h-full flex flex-col overflow-hidden">
                      <div className="flex-1 overflow-y-auto p-6 space-y-6">
                        <section className="space-y-3">
                          <h3 className="text-sm font-semibold flex items-center gap-2">
                            <span className="w-5 h-5 rounded-full bg-blue-100 text-blue-600 flex items-center justify-center text-[10px]">1</span>
                            配置连接信息
                          </h3>
                          <div className="grid grid-cols-2 gap-4">
                            <div className="space-y-1.5">
                              <Label htmlFor="system-db-host">主机名 / 地址</Label>
                              <Input id="system-db-host" placeholder="localhost" value={dbConfig.host} onChange={(e) => setDbConfig({ ...dbConfig, host: e.target.value })} />
                            </div>
                            <div className="space-y-1.5">
                              <Label htmlFor="system-db-port">端口</Label>
                              <Input id="system-db-port" placeholder={getDefaultPort(dbType)} value={dbConfig.port} onChange={(e) => setDbConfig({ ...dbConfig, port: e.target.value })} />
                            </div>
                            <div className="space-y-1.5">
                              <Label htmlFor="system-db-user">用户名</Label>
                              <Input id="system-db-user" value={dbConfig.user} onChange={(e) => setDbConfig({ ...dbConfig, user: e.target.value })} />
                            </div>
                            <div className="space-y-1.5">
                              <Label htmlFor="system-db-pass">密码</Label>
                              <Input id="system-db-pass" type="password" value={dbConfig.password} onChange={(e) => setDbConfig({ ...dbConfig, password: e.target.value })} />
                            </div>
                            <div className="col-span-2 space-y-1.5">
                              <Label htmlFor="system-db-name">{dbType === "sqlite" ? "SQLite 文件绝对路径" : "数据库名称"}</Label>
                              {dbType !== "sqlite" && availableDatabaseNames.length > 0 ? (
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
                                <Input id="system-db-name" value={dbConfig.database} onChange={(e) => setDbConfig({ ...dbConfig, database: e.target.value })} />
                              )}
                              {databaseListError ? <div className="text-xs text-amber-600">数据库列表加载失败：{databaseListError}</div> : null}
                            </div>
                          </div>
                          <div className="flex gap-2 justify-end">
                            <Button
                              variant="outline"
                              size="sm"
                              onClick={handleLoadDbContext}
                              disabled={isLoadingDbContext}
                            >
                              {isLoadingDbContext ? <RefreshCw className="mr-2 h-3 w-3 animate-spin" /> : null}
                              将当前数据库所有信息作为上下文
                            </Button>
                            <Button variant="outline" size="sm" onClick={handleFetchDatabaseNames} disabled={isLoadingDatabaseNames || dbType === "sqlite"}>
                              {isLoadingDatabaseNames ? <RefreshCw className="mr-2 h-3 w-3 animate-spin" /> : null}
                              刷新数据库列表
                            </Button>
                            <Button variant="outline" size="sm" onClick={handleTestConnection} disabled={isTestingDb}>
                              {isTestingDb ? <RefreshCw className="mr-2 h-3 w-3 animate-spin" /> : null}
                              测试连接
                            </Button>
                          </div>
                          <div className="rounded-lg border p-4 space-y-3 bg-white dark:bg-gray-950">
                            <div className="flex items-center justify-between">
                              <div>
                                <div className="text-sm font-medium">已保存连接管理</div>
                                <div className="text-xs text-gray-500 dark:text-gray-400">
                                  共 {savedDbConnections.length} 条连接，已勾选 {selectedDbSourceIds.length} 条作为分析数据源
                                </div>
                              </div>
                              <Button size="sm" variant="outline" onClick={handleSaveDatabaseConfig}>
                                保存当前连接
                              </Button>
                            </div>

                            {groupedSavedConnections.length === 0 ? (
                              <div className="text-xs text-gray-500 dark:text-gray-400">
                                当前暂无已保存连接。可先填写上方配置并点击“保存当前连接”。
                              </div>
                            ) : (
                              <div className="space-y-3">
                                {groupedSavedConnections.map(([groupType, connections]) => {
                                  const expanded = isGroupExpanded(groupType);
                                  const selectedCount = connections.filter((item) => selectedDbSourceIdSet.has(item.id)).length;
                                  const typeInfo = dbTypeMeta[groupType] || {
                                    label: groupType.toUpperCase(),
                                    icon: "🗂️",
                                  };

                                  return (
                                    <div key={groupType} className="rounded-md border border-gray-200 dark:border-gray-800 overflow-hidden">
                                      <button
                                        type="button"
                                        onClick={() => toggleDbGroup(groupType)}
                                        className="w-full flex items-center justify-between px-3 py-2 bg-gray-50 dark:bg-gray-900/40 hover:bg-gray-100 dark:hover:bg-gray-900/70 transition-colors"
                                      >
                                        <div className="flex items-center gap-2 text-sm font-medium text-gray-800 dark:text-gray-100">
                                          {expanded ? <ChevronDown className="h-4 w-4" /> : <ChevronRight className="h-4 w-4" />}
                                          <span>{typeInfo.icon}</span>
                                          <span>{typeInfo.label}</span>
                                          <span className="text-xs text-gray-500 dark:text-gray-400">({connections.length})</span>
                                        </div>
                                        <span className="text-xs text-gray-500 dark:text-gray-400">已选 {selectedCount} 条</span>
                                      </button>

                                      {expanded ? (
                                        <div className="p-3 space-y-2 border-t border-gray-200 dark:border-gray-800">
                                          {connections.map((connection) => {
                                            const selected = selectedDbSourceIdSet.has(connection.id);
                                            const deleting = deletingDbConnectionId === connection.id;
                                            const endpointText =
                                              connection.dbType === "sqlite"
                                                ? `文件: ${connection.config.database}`
                                                : `用户: ${connection.config.user || "(未填写)"} | ${connection.config.host || "localhost"}:${connection.config.port || "default"}/${connection.config.database}`;

                                            return (
                                              <div
                                                key={connection.id}
                                                className="rounded-md border border-gray-200 dark:border-gray-800 p-3 space-y-2"
                                              >
                                                <div className="flex items-start justify-between gap-3">
                                                  <div className="min-w-0">
                                                    <div className="text-sm font-medium text-gray-800 dark:text-gray-100 break-all">
                                                      {connection.label}
                                                    </div>
                                                    <div className="text-xs text-gray-500 dark:text-gray-400 mt-1 break-all">
                                                      {endpointText}
                                                    </div>
                                                  </div>
                                                  <Switch
                                                    checked={selected}
                                                    onCheckedChange={(checked) =>
                                                      handleToggleSavedDbSourceSelection(connection.id, Boolean(checked))
                                                    }
                                                  />
                                                </div>
                                                <div className="flex justify-end gap-2">
                                                  <Button
                                                    size="sm"
                                                    variant="outline"
                                                    onClick={() => handleApplySavedDbConnection(connection.id)}
                                                  >
                                                    应用
                                                  </Button>
                                                  <Button
                                                    size="sm"
                                                    variant="destructive"
                                                    onClick={() => setPendingDeleteConnection(connection)}
                                                    disabled={deleting}
                                                  >
                                                    {deleting ? "删除中..." : "删除"}
                                                  </Button>
                                                </div>
                                              </div>
                                            );
                                          })}
                                        </div>
                                      ) : null}
                                    </div>
                                  );
                                })}
                              </div>
                            )}
                          </div>
                          {dbContextSummary ? (
                            <div className="space-y-1 text-right">
                              <div className="text-xs text-emerald-600 dark:text-emerald-400">{dbContextSummary}</div>
                              {dbKnowledgeSummary ? (
                                <div className="text-xs text-sky-600 dark:text-sky-400">知识库摘要：{dbKnowledgeSummary}</div>
                              ) : null}
                              <div className="text-xs text-gray-500 dark:text-gray-400">最近一次知识库更新时间：{formattedDbKnowledgeUpdatedAt}</div>
                            </div>
                          ) : null}
                        </section>

                        <section className={`space-y-3 transition-opacity ${!isDbTested ? "opacity-50 pointer-events-none" : ""}`}>
                          <h3 className="text-sm font-semibold flex items-center gap-2">
                            <span className="w-5 h-5 rounded-full bg-blue-100 text-blue-600 flex items-center justify-center text-[10px]">2</span>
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
                              </div>
                              <div className="space-y-1.5">
                                <Label>执行模式</Label>
                                <Select value={dbExecuteMode} onValueChange={setDbExecuteMode}>
                                  <SelectTrigger>
                                    <SelectValue />
                                  </SelectTrigger>
                                  <SelectContent>
                                    <SelectItem value="overwrite">覆盖现有文件</SelectItem>
                                    <SelectItem value="append">追加到现有文件</SelectItem>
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

            <TabsContent value="dictionary" className="mt-0 flex-1 overflow-hidden">
              <DataDictionarySettingsPanel
                entries={dataDictionaryEntries}
                total={dataDictionaryTotal}
                isLoading={isLoadingDataDictionary}
                isDeleting={isDeletingDataDictionary}
                isImporting={isImportingDataDictionary}
                onRefresh={handleRefreshDataDictionary}
                onDelete={handleDeleteDataDictionaryEntries}
                onSaveUnderstanding={handleSaveDataDictionaryEntry}
                onImportFile={handleImportDataDictionaryFile}
              />
            </TabsContent>

            <TabsContent value="caseFinding" className="mt-0 flex-1 min-h-0 overflow-hidden">
              <CaseFindingSettingsPanel
                currentUser={currentUser}
                reloadToken={caseFindingConfigReloadToken}
                manualAnalyzeModelConfigs={caseFindingManualAnalyzeModelConfigs}
                selectedDatabaseSources={selectedDatabaseSources}
                onApplyManualCaseAnalysis={handleApplyManualCaseAnalysis}
              />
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
                      <div className="text-xs text-gray-500 dark:text-gray-400">正式保存并测试本地 Docker 下的 Onyx 与 Dify Workflow 配置。</div>
                    </div>
                    <div className="flex items-center gap-3">
                      <span className="text-xs text-gray-500 dark:text-gray-400">启用外部知识服务</span>
                      <Switch checked={externalKnowledgeEnabled} onCheckedChange={setExternalKnowledgeEnabled} />
                    </div>
                  </div>

                  <div className="grid grid-cols-2 gap-4">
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
                          <div className="text-sm font-medium">Dify Workflow</div>
                          <div className="text-[11px] text-gray-500 dark:text-gray-400">测试 Workflow API、鉴权和 workflow_id。</div>
                        </div>
                        <Switch checked={difyConfig.enabled} onCheckedChange={(checked) => setDifyConfig((prev) => ({ ...prev, enabled: checked }))} />
                      </div>
                      <div className="space-y-1.5">
                        <Label>Base URL</Label>
                        <Input value={difyConfig.base_url} onChange={(e) => setDifyConfig((prev) => ({ ...prev, base_url: e.target.value }))} placeholder="http://localhost:5000" />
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
                        <Label>Workflow ID</Label>
                        <Input value={difyConfig.workflow_id} onChange={(e) => setDifyConfig((prev) => ({ ...prev, workflow_id: e.target.value }))} placeholder="workflow-xxxx" />
                      </div>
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

                  {showKnowledgeHints ? (
                    <div className="rounded-lg border border-dashed p-4 text-xs text-gray-500 dark:text-gray-400">
                      建议先保存，再分别测试 Onyx 与 Dify。保存成功不代表可用，只有测试通过才会更新最近测试状态。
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
                onRefreshConfigSnapshots={handleRefreshConfigSnapshots}
                onSaveConfigSnapshot={handleSaveConfigSnapshot}
                onLoadConfigSnapshot={handleLoadConfigSnapshot}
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
                将删除连接“{pendingDeleteConnection?.label || ""}”，此操作不可撤销。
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
                ? `数据库测试状态：${isDbTested ? "已通过" : "未测试"}`
                : systemSettingsTab === "dictionary"
                  ? `AI 数据字典理解 ${dataDictionaryTotal} 条`
                : systemSettingsTab === "history"
                  ? `已加载分析历史 ${analysisHistoryRuns.length} 条`
                : systemSettingsTab === "marketplace"
                  ? `已安装 ${marketplaceCatalog?.summary.installed_count || 0} 项，启用 ${marketplaceCatalog?.summary.enabled_count || 0} 项，已接入 ${marketplaceCatalog?.summary.ready_count || 0} 项`
                : systemSettingsTab === "caseFinding"
                  ? "以案找案自动化配置"
                : systemSettingsTab === "loginActivity"
                  ? "超级管理员登录审计与使用情况总览"
                : knowledgeSettingsLoaded
                  ? "配置已加载"
                  : "尚未加载配置"}
          </div>
          <div className="flex items-center gap-2">
            {systemSettingsTab === "model" ? (
              <Button onClick={() => handleSaveModelConfigForRole(activeModelRole)}>保存模型配置</Button>
            ) : null}
            {systemSettingsTab === "database" ? (
              <Button onClick={handleSaveDatabaseConfig}>保存数据库配置</Button>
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
    </>
  );
}
