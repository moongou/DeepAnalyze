"use client";

import { useEffect, useMemo, useState } from "react";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Textarea } from "@/components/ui/textarea";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { useToast } from "@/hooks/use-toast";
import {
  AppWindow,
  Copy,
  ExternalLink,
  PackageCheck,
  PackagePlus,
  Puzzle,
  RefreshCw,
  ShieldCheck,
  Sparkles,
  Wrench,
} from "lucide-react";

export type MarketplaceItemType = "tool" | "skill";

export interface MarketplaceInstallOptions {
  config?: Record<string, any>;
  permission_scopes?: Record<string, any>;
  approve_high_risk_permissions?: boolean;
  trace_id?: string;
  notes?: string;
}

export interface MarketplaceItem {
  id: string;
  item_type: MarketplaceItemType;
  name: string;
  publisher: string;
  version: string;
  summary: string;
  description: string;
  category: string;
  rating: number;
  downloads: number;
  tags: string[];
  download_url: string;
  docs_url: string;
  homepage_url: string;
  install_hint: string;
  methodology: string;
  installed_by_default: boolean;
  install_status: "available" | "installed" | "disabled";
  is_installed: boolean;
  enabled: boolean;
  installed_at: string | null;
  updated_at: string | null;
  notes: string;
  integration_status?: "ready" | "partial" | "not_ready";
  integration_summary?: string;
  integration_route?: string;
  analysis_ready?: boolean;
  analysis_instruction?: string;
  runtime?: string;
  entrypoint?: string;
  permissions?: string[];
  config_schema?: Record<string, any>;
  install_config?: Record<string, any>;
  install_permission_scopes?: Record<string, any>;
  api_state?: Record<string, any>;
}

export interface MarketplaceInstalledGroup {
  key: MarketplaceItemType;
  label: string;
  count: number;
  items: MarketplaceItem[];
}

export interface MarketplaceCatalog {
  tools: MarketplaceItem[];
  skills: MarketplaceItem[];
  installed: MarketplaceItem[];
  installed_groups: MarketplaceInstalledGroup[];
  categories: {
    tool: string[];
    skill: string[];
  };
  summary: {
    tool_count: number;
    skill_count: number;
    installed_count: number;
    enabled_count: number;
    ready_count: number;
    partial_count: number;
  };
}

export interface MarketplaceSkillDraft {
  name: string;
  publisher: string;
  version: string;
  category: string;
  summary: string;
  description: string;
  download_url: string;
  docs_url: string;
  homepage_url: string;
  methodology: string;
}

interface MarketplaceSettingsPanelProps {
  catalog: MarketplaceCatalog | null;
  isLoading: boolean;
  isActing: boolean;
  onRefresh: () => void;
  onInstall: (itemType: MarketplaceItemType, itemId: string, options?: MarketplaceInstallOptions) => void;
  onUpdateStatus: (itemType: MarketplaceItemType, itemId: string, status: "installed" | "disabled") => void;
  onUninstall: (itemType: MarketplaceItemType, itemId: string) => void;
  onRegisterSkill: (draft: MarketplaceSkillDraft) => void;
}

type ExternalExecutorType = "none" | "http" | "sdk";

interface PermissionScopeDraft {
  enabled: boolean;
  action: string;
  resource: string;
  ttlSec: string;
  allowedDatasetIds: string;
  allowedPaths: string;
  allowedCommands: string;
  allowedModels: string;
  allowedSecretKeys: string;
}

interface SkillInstallDraft {
  externalSkillId: string;
  externalExecutorType: ExternalExecutorType;
  httpEndpoint: string;
  httpHeaders: string;
  httpTimeoutSec: string;
  httpMaxRetries: string;
  httpRetryBackoffSec: string;
  sdkCallable: string;
  sdkScript: string;
  sdkTimeoutSec: string;
  approveHighRiskPermissions: boolean;
  traceId: string;
  notes: string;
  permissionScopeDrafts: Record<string, PermissionScopeDraft>;
}

const SKILL_INSTALL_DRAFT_STORAGE_KEY = "marketplace.skill.install.drafts.v1";

const PERMISSION_DEFAULTS: Record<string, { action: string; resource: string; hint: string }> = {
  "data.read": { action: "read", resource: "dataset", hint: "可限制 allowed_dataset_ids" },
  "data.write": { action: "write", resource: "dataset", hint: "可限制 allowed_dataset_ids 与 allowed_paths" },
  "shell.exec": { action: "exec", resource: "shell", hint: "可限制 allowed_commands" },
  "model.call": { action: "call", resource: "model", hint: "可限制 allowed_models" },
  "secret.read": { action: "read", resource: "secret", hint: "可限制 allowed_secret_keys" },
};

const EMPTY_SKILL_DRAFT: MarketplaceSkillDraft = {
  name: "",
  publisher: "user",
  version: "1.0.0",
  category: "Custom",
  summary: "",
  description: "",
  download_url: "",
  docs_url: "",
  homepage_url: "",
  methodology: "",
};

const splitScopeList = (rawValue: string): string[] => {
  return String(rawValue || "")
    .split(/[\n,]+/)
    .map((item) => item.trim())
    .filter(Boolean);
};

const joinScopeList = (values: unknown): string => {
  if (!Array.isArray(values)) {
    return "";
  }
  return values
    .map((item) => String(item || "").trim())
    .filter(Boolean)
    .join("\n");
};

const emptyPermissionScopeDraft = (permission: string): PermissionScopeDraft => {
  const defaults = PERMISSION_DEFAULTS[permission] || { action: "use", resource: permission.replace(".", "_") || "unknown", hint: "" };
  return {
    enabled: false,
    action: defaults.action,
    resource: defaults.resource,
    ttlSec: "0",
    allowedDatasetIds: "",
    allowedPaths: "",
    allowedCommands: "",
    allowedModels: "",
    allowedSecretKeys: "",
  };
};

const buildPermissionScopeDrafts = (item: MarketplaceItem): Record<string, PermissionScopeDraft> => {
  const declaredPermissions = Array.isArray(item.permissions)
    ? item.permissions.map((permission) => String(permission || "").trim()).filter(Boolean)
    : [];
  const sourceScopes = item.install_permission_scopes && typeof item.install_permission_scopes === "object"
    ? item.install_permission_scopes
    : item.api_state?.permission_scopes && typeof item.api_state.permission_scopes === "object"
      ? item.api_state.permission_scopes
      : {};

  const scopeKeys = new Set<string>(declaredPermissions);
  Object.keys(sourceScopes || {}).forEach((permission) => {
    const normalized = String(permission || "").trim();
    if (normalized) {
      scopeKeys.add(normalized);
    }
  });

  const drafts: Record<string, PermissionScopeDraft> = {};
  Array.from(scopeKeys).forEach((permission) => {
    const rawScope = sourceScopes?.[permission];
    const draft = emptyPermissionScopeDraft(permission);

    if (rawScope && typeof rawScope === "object") {
      const scopeObj = rawScope.scope && typeof rawScope.scope === "object" ? rawScope.scope : {};
      draft.enabled = true;
      draft.action = String(rawScope.action || draft.action).trim() || draft.action;
      draft.resource = String(rawScope.resource || draft.resource).trim() || draft.resource;
      draft.ttlSec = String(rawScope.ttl_sec ?? "0");
      draft.allowedDatasetIds = joinScopeList(scopeObj.allowed_dataset_ids || scopeObj.dataset_ids);
      draft.allowedPaths = joinScopeList(scopeObj.allowed_paths);
      draft.allowedCommands = joinScopeList(scopeObj.allowed_commands);
      draft.allowedModels = joinScopeList(scopeObj.allowed_models);
      draft.allowedSecretKeys = joinScopeList(scopeObj.allowed_secret_keys || scopeObj.secret_keys);
    }

    drafts[permission] = draft;
  });

  return drafts;
};

const buildPermissionScopesPayload = (
  drafts: Record<string, PermissionScopeDraft>,
): Record<string, Record<string, any>> => {
  const payload: Record<string, Record<string, any>> = {};

  Object.entries(drafts || {}).forEach(([permission, draft]) => {
    if (!draft?.enabled) {
      return;
    }

    const scope: Record<string, any> = {};
    const datasetIds = splitScopeList(draft.allowedDatasetIds);
    const allowedPaths = splitScopeList(draft.allowedPaths);
    const allowedCommands = splitScopeList(draft.allowedCommands);
    const allowedModels = splitScopeList(draft.allowedModels);
    const allowedSecretKeys = splitScopeList(draft.allowedSecretKeys);

    if (datasetIds.length) {
      scope.allowed_dataset_ids = datasetIds;
    }
    if (allowedPaths.length) {
      scope.allowed_paths = allowedPaths;
    }
    if (allowedCommands.length) {
      scope.allowed_commands = allowedCommands;
    }
    if (allowedModels.length) {
      scope.allowed_models = allowedModels;
    }
    if (allowedSecretKeys.length) {
      scope.allowed_secret_keys = allowedSecretKeys;
    }

    payload[permission] = {
      action: String(draft.action || "").trim() || undefined,
      resource: String(draft.resource || "").trim() || undefined,
      ttl_sec: clampInteger(draft.ttlSec, 0, 0, 604800),
      scope,
    };
  });

  return payload;
};

const buildSkillInstallDraft = (item: MarketplaceItem): SkillInstallDraft => {
  const installConfig = item.install_config && typeof item.install_config === "object" ? item.install_config : {};
  const externalExecutor = installConfig.external_executor && typeof installConfig.external_executor === "object"
    ? installConfig.external_executor
    : {};
  const externalExecutorType = String(externalExecutor.type || "").trim().toLowerCase();
  const headers = externalExecutor.headers && typeof externalExecutor.headers === "object" ? externalExecutor.headers : {};

  return {
    externalSkillId: String(installConfig.external_skill_id || item.id || "").trim(),
    externalExecutorType: externalExecutorType === "http" || externalExecutorType === "sdk" ? externalExecutorType : "none",
    httpEndpoint: String(externalExecutor.endpoint || externalExecutor.url || "").trim(),
    httpHeaders: Object.keys(headers).length ? JSON.stringify(headers, null, 2) : "",
    httpTimeoutSec: String(externalExecutor.timeout_sec ?? "60"),
    httpMaxRetries: String(externalExecutor.max_retries ?? "1"),
    httpRetryBackoffSec: String(externalExecutor.retry_backoff_sec ?? "0.6"),
    sdkCallable: String(externalExecutor.callable || "").trim(),
    sdkScript: String(externalExecutor.script || "").trim(),
    sdkTimeoutSec: String(externalExecutor.timeout_sec ?? "120"),
    approveHighRiskPermissions: false,
    traceId: "",
    notes: "",
    permissionScopeDrafts: buildPermissionScopeDrafts(item),
  };
};

const normalizeEndpointInput = (rawValue: string): { value: string; changed: boolean } => {
  let value = String(rawValue || "").trim();
  const original = value;
  value = value.replace(/^https?:\/\//i, (prefix) => prefix.toLowerCase());
  if (value.startsWith("//")) {
    value = `https:${value}`;
  } else if (value && !/^https?:\/\//i.test(value) && /\./.test(value)) {
    value = `https://${value}`;
  }
  return { value, changed: value !== original };
};

const normalizeCallableInput = (rawValue: string): { value: string; changed: boolean } => {
  const value = String(rawValue || "").trim();
  if (!value || value.includes(":") || value.endsWith(".py")) {
    return { value, changed: false };
  }
  const lastDot = value.lastIndexOf(".");
  if (lastDot <= 0 || lastDot >= value.length - 1) {
    return { value, changed: false };
  }
  return {
    value: `${value.slice(0, lastDot)}:${value.slice(lastDot + 1)}`,
    changed: true,
  };
};

const parseHeadersInput = (rawText: string): { headers: Record<string, string>; error: string } => {
  const text = String(rawText || "").trim();
  if (!text) {
    return { headers: {}, error: "" };
  }

  try {
    const parsed = JSON.parse(text);
    if (parsed && typeof parsed === "object" && !Array.isArray(parsed)) {
      const headers: Record<string, string> = {};
      Object.entries(parsed as Record<string, unknown>).forEach(([key, value]) => {
        const normalizedKey = String(key || "").trim();
        if (normalizedKey) {
          headers[normalizedKey] = String(value ?? "");
        }
      });
      return { headers, error: "" };
    }
  } catch {
    // ignore and try Key: Value lines
  }

  const headers: Record<string, string> = {};
  const lines = text.split(/\r?\n/).map((line) => line.trim()).filter(Boolean);
  for (const line of lines) {
    const splitIndex = line.indexOf(":");
    if (splitIndex <= 0) {
      return {
        headers: {},
        error: "HTTP 头格式错误：请使用 JSON 对象，或每行 `Header: Value`。",
      };
    }
    const key = line.slice(0, splitIndex).trim();
    const value = line.slice(splitIndex + 1).trim();
    if (!key) {
      return {
        headers: {},
        error: "HTTP 头格式错误：Header 名称不能为空。",
      };
    }
    headers[key] = value;
  }
  return { headers, error: "" };
};

const clampInteger = (rawValue: string, fallback: number, min: number, max: number): number => {
  const parsed = Number.parseInt(String(rawValue || "").trim(), 10);
  if (!Number.isFinite(parsed)) {
    return fallback;
  }
  return Math.max(min, Math.min(max, parsed));
};

const clampFloat = (rawValue: string, fallback: number, min: number, max: number): number => {
  const parsed = Number.parseFloat(String(rawValue || "").trim());
  if (!Number.isFinite(parsed)) {
    return fallback;
  }
  return Math.max(min, Math.min(max, parsed));
};

export function MarketplaceSettingsPanel({
  catalog,
  isLoading,
  isActing,
  onRefresh,
  onInstall,
  onUpdateStatus,
  onUninstall,
  onRegisterSkill,
}: MarketplaceSettingsPanelProps) {
  const { toast } = useToast();
  const [activeTab, setActiveTab] = useState<"tool" | "skill" | "installed">("tool");
  const [query, setQuery] = useState("");
  const [selectedCategory, setSelectedCategory] = useState<string>("all");
  const [showRegisterForm, setShowRegisterForm] = useState(false);
  const [draft, setDraft] = useState<MarketplaceSkillDraft>(EMPTY_SKILL_DRAFT);
  const [expandedInstallSkillId, setExpandedInstallSkillId] = useState<string | null>(null);
  const [installDrafts, setInstallDrafts] = useState<Record<string, SkillInstallDraft>>({});

  useEffect(() => {
    if (typeof window === "undefined") {
      return;
    }
    try {
      const raw = window.localStorage.getItem(SKILL_INSTALL_DRAFT_STORAGE_KEY);
      if (!raw) {
        return;
      }
      const parsed = JSON.parse(raw);
      if (parsed && typeof parsed === "object") {
        setInstallDrafts(parsed as Record<string, SkillInstallDraft>);
      }
    } catch {
      // ignore invalid local drafts
    }
  }, []);

  useEffect(() => {
    if (typeof window === "undefined") {
      return;
    }
    try {
      window.localStorage.setItem(SKILL_INSTALL_DRAFT_STORAGE_KEY, JSON.stringify(installDrafts));
    } catch {
      // ignore storage errors
    }
  }, [installDrafts]);

  const activeCategories = activeTab === "tool"
    ? (catalog?.categories.tool || [])
    : activeTab === "skill"
      ? (catalog?.categories.skill || [])
      : [];

  const filteredItems = useMemo(() => {
    const source = activeTab === "tool"
      ? (catalog?.tools || [])
      : activeTab === "skill"
        ? (catalog?.skills || [])
        : (catalog?.installed || []);
    const normalizedQuery = query.trim().toLowerCase();
    return source.filter((item) => {
      const haystack = [
        item.name,
        item.publisher,
        item.summary,
        item.description,
        item.category,
        ...(item.tags || []),
      ]
        .join(" ")
        .toLowerCase();
      const matchesQuery = !normalizedQuery || haystack.includes(normalizedQuery);
      const matchesCategory =
        selectedCategory === "all" ||
        activeTab === "installed" ||
        item.category === selectedCategory;
      return matchesQuery && matchesCategory;
    });
  }, [activeTab, catalog?.installed, catalog?.skills, catalog?.tools, query, selectedCategory]);

  const handleCopy = async (value: string, label: string) => {
    try {
      await navigator.clipboard.writeText(value);
      toast({ description: `${label}已复制` });
    } catch {
      toast({ description: `${label}复制失败`, variant: "destructive" });
    }
  };

  const openUrl = (url: string) => {
    if (!url) {
      return;
    }
    window.open(url, "_blank", "noopener,noreferrer");
  };

  const resetDraft = () => {
    setDraft(EMPTY_SKILL_DRAFT);
    setShowRegisterForm(false);
  };

  const handleRegister = () => {
    if (!draft.name.trim()) {
      toast({ description: "请先填写技能名称", variant: "destructive" });
      return;
    }
    onRegisterSkill({
      ...draft,
      name: draft.name.trim(),
      publisher: draft.publisher.trim() || "user",
      category: draft.category.trim() || "Custom",
      version: draft.version.trim() || "1.0.0",
    });
    resetDraft();
  };

  const getInstallDraft = (item: MarketplaceItem): SkillInstallDraft => {
    const base = buildSkillInstallDraft(item);
    const existing = installDrafts[item.id];
    if (!existing) {
      return base;
    }
    return {
      ...base,
      ...existing,
      permissionScopeDrafts: {
        ...base.permissionScopeDrafts,
        ...(existing.permissionScopeDrafts || {}),
      },
    };
  };

  const ensureInstallDraft = (item: MarketplaceItem): SkillInstallDraft => {
    const existingRaw = installDrafts[item.id];
    if (existingRaw) {
      const existing = getInstallDraft(item);
      setInstallDrafts((previous) => ({
        ...previous,
        [item.id]: existing,
      }));
      return existing;
    }
    const initial = buildSkillInstallDraft(item);
    setInstallDrafts((previous) => ({ ...previous, [item.id]: initial }));
    return initial;
  };

  const updateInstallDraft = (itemId: string, patch: Partial<SkillInstallDraft>) => {
    setInstallDrafts((previous) => {
      const current = previous[itemId];
      if (!current) {
        return previous;
      }
      return {
        ...previous,
        [itemId]: {
          ...current,
          ...patch,
        },
      };
    });
  };

  const updatePermissionScopeDraft = (
    itemId: string,
    permission: string,
    patch: Partial<PermissionScopeDraft>,
  ) => {
    setInstallDrafts((previous) => {
      const current = previous[itemId];
      if (!current) {
        return previous;
      }
      const currentScope = current.permissionScopeDrafts?.[permission] || emptyPermissionScopeDraft(permission);
      return {
        ...previous,
        [itemId]: {
          ...current,
          permissionScopeDrafts: {
            ...current.permissionScopeDrafts,
            [permission]: {
              ...currentScope,
              ...patch,
            },
          },
        },
      };
    });
  };

  const applyInstallDraftSmartFix = (item: MarketplaceItem) => {
    const current = ensureInstallDraft(item);
    const endpointNormalized = normalizeEndpointInput(current.httpEndpoint);
    const callableNormalized = normalizeCallableInput(current.sdkCallable);

    const next: SkillInstallDraft = {
      ...current,
      httpEndpoint: endpointNormalized.value,
      sdkCallable: callableNormalized.value,
      httpTimeoutSec: String(clampInteger(current.httpTimeoutSec, 60, 3, 300)),
      httpMaxRetries: String(clampInteger(current.httpMaxRetries, 1, 0, 5)),
      httpRetryBackoffSec: String(clampFloat(current.httpRetryBackoffSec, 0.6, 0.05, 5)),
      sdkTimeoutSec: String(clampInteger(current.sdkTimeoutSec, 120, 3, 300)),
    };
    setInstallDrafts((previous) => ({ ...previous, [item.id]: next }));
    toast({ description: "已执行智能纠错：URL/Callable 和超时参数已自动规范化" });
  };

  const installSkillWithConfig = (item: MarketplaceItem, forceMetadataOnly = false) => {
    const current = ensureInstallDraft(item);
    const next = { ...current };
    const errors: string[] = [];
    const notices: string[] = [];
    const config: Record<string, any> = {};
    const permissionScopesPayload = buildPermissionScopesPayload(next.permissionScopeDrafts || {});

    if (next.externalSkillId.trim()) {
      config.external_skill_id = next.externalSkillId.trim();
    }

    const executorType: ExternalExecutorType = forceMetadataOnly ? "none" : next.externalExecutorType;

    if (executorType === "http") {
      const endpointNormalized = normalizeEndpointInput(next.httpEndpoint);
      next.httpEndpoint = endpointNormalized.value;
      if (endpointNormalized.changed) {
        notices.push("已自动补全 HTTP endpoint 协议")
      }
      if (!next.httpEndpoint) {
        errors.push("请填写 HTTP endpoint")
      } else {
        try {
          const parsed = new URL(next.httpEndpoint);
          if (!["http:", "https:"].includes(parsed.protocol)) {
            errors.push("HTTP endpoint 仅支持 http/https 协议")
          }
        } catch {
          errors.push("HTTP endpoint 不是有效 URL")
        }
      }

      const parsedHeaders = parseHeadersInput(next.httpHeaders);
      if (parsedHeaders.error) {
        errors.push(parsedHeaders.error)
      }

      const timeoutSec = clampInteger(next.httpTimeoutSec, 60, 3, 300);
      const maxRetries = clampInteger(next.httpMaxRetries, 1, 0, 5);
      const retryBackoffSec = clampFloat(next.httpRetryBackoffSec, 0.6, 0.05, 5);

      next.httpTimeoutSec = String(timeoutSec);
      next.httpMaxRetries = String(maxRetries);
      next.httpRetryBackoffSec = String(retryBackoffSec);

      config.external_executor = {
        type: "http",
        endpoint: next.httpEndpoint,
        timeout_sec: timeoutSec,
        max_retries: maxRetries,
        retry_backoff_sec: retryBackoffSec,
      };
      if (Object.keys(parsedHeaders.headers).length) {
        config.external_executor.headers = parsedHeaders.headers;
      }
    }

    if (executorType === "sdk") {
      const callableNormalized = normalizeCallableInput(next.sdkCallable);
      next.sdkCallable = callableNormalized.value;
      if (callableNormalized.changed) {
        notices.push("已自动将 callable 规范为 module:function")
      }

      const timeoutSec = clampInteger(next.sdkTimeoutSec, 120, 3, 300);
      next.sdkTimeoutSec = String(timeoutSec);

      if (!next.sdkCallable && !next.sdkScript.trim()) {
        errors.push("SDK 模式至少需要填写 callable 或 script 其一")
      }

      config.external_executor = {
        type: "sdk",
        timeout_sec: timeoutSec,
      };
      if (next.sdkCallable) {
        config.external_executor.callable = next.sdkCallable;
      }
      if (next.sdkScript.trim()) {
        config.external_executor.script = next.sdkScript.trim();
      }
    }

    setInstallDrafts((previous) => ({ ...previous, [item.id]: next }));

    if (errors.length) {
      toast({
        description: errors[0],
        variant: "destructive",
      });
      return;
    }

    if (notices.length) {
      toast({ description: notices.join("；") });
    }

    onInstall(item.item_type, item.id, {
      config,
      permission_scopes: permissionScopesPayload,
      approve_high_risk_permissions: next.approveHighRiskPermissions,
      trace_id: next.traceId.trim(),
      notes: next.notes.trim(),
    });
    setExpandedInstallSkillId(null);
  };

  const renderSkillInstallForm = (item: MarketplaceItem) => {
    if (item.item_type !== "skill" || expandedInstallSkillId !== item.id) {
      return null;
    }

    const installDraft = getInstallDraft(item);
    const showHttp = installDraft.externalExecutorType === "http";
    const showSdk = installDraft.externalExecutorType === "sdk";
    const declaredPermissions = Array.isArray(item.permissions)
      ? item.permissions.map((permission) => String(permission || "").trim()).filter(Boolean)
      : [];

    return (
      <div className="mt-3 space-y-3 rounded-md border border-slate-200/80 bg-slate-50/70 p-3" data-testid={`skill-install-form-${item.id}`}>
        <div className="flex items-center justify-between gap-2">
          <div>
            <p className="text-xs font-semibold text-slate-700">External Executor 配置（可选）</p>
            <p className="text-[11px] text-slate-500">不配置时按元数据安装；配置后可执行 HTTP / SDK 运行时。</p>
          </div>
          <Badge variant="outline" className="text-[11px]">{item.integration_status === "ready" ? "已就绪" : "待配置"}</Badge>
        </div>

        <div className="grid gap-3 md:grid-cols-2">
          <div className="space-y-1">
            <label className="text-[11px] font-medium text-slate-600">external_skill_id</label>
            <Input
              data-testid={`external-skill-id-${item.id}`}
              value={installDraft.externalSkillId}
              onChange={(event) => updateInstallDraft(item.id, { externalSkillId: event.target.value })}
              placeholder="默认使用 skill_id，可按需覆盖"
            />
          </div>
          <div className="space-y-1">
            <label className="text-[11px] font-medium text-slate-600">trace_id（可选）</label>
            <Input
              data-testid={`external-trace-id-${item.id}`}
              value={installDraft.traceId}
              onChange={(event) => updateInstallDraft(item.id, { traceId: event.target.value })}
              placeholder="用于安装审计链路追踪"
            />
          </div>
        </div>

        <div className="space-y-1">
          <label className="text-[11px] font-medium text-slate-600">执行模式</label>
          <Select
            value={installDraft.externalExecutorType}
            onValueChange={(value) => updateInstallDraft(item.id, { externalExecutorType: value as ExternalExecutorType })}
          >
            <SelectTrigger data-testid={`external-executor-type-${item.id}`}>
              <SelectValue placeholder="选择执行模式" />
            </SelectTrigger>
            <SelectContent>
              <SelectItem value="none">仅安装元数据（metadata-only）</SelectItem>
              <SelectItem value="http">HTTP 执行器</SelectItem>
              <SelectItem value="sdk">SDK callable/script</SelectItem>
            </SelectContent>
          </Select>
        </div>

        {showHttp ? (
          <div className="space-y-3 rounded border border-slate-200 bg-white p-3">
            <div className="space-y-1">
              <label className="text-[11px] font-medium text-slate-600">HTTP endpoint</label>
              <Input
                data-testid={`external-http-endpoint-${item.id}`}
                value={installDraft.httpEndpoint}
                onChange={(event) => updateInstallDraft(item.id, { httpEndpoint: event.target.value })}
                placeholder="例如 https://api.example.com/skill/run"
              />
            </div>
            <div className="space-y-1">
              <label className="text-[11px] font-medium text-slate-600">HTTP headers（JSON 或每行 Key: Value）</label>
              <Textarea
                data-testid={`external-http-headers-${item.id}`}
                value={installDraft.httpHeaders}
                onChange={(event) => updateInstallDraft(item.id, { httpHeaders: event.target.value })}
                placeholder={'{"Authorization": "Bearer xxxx"}'}
                className="min-h-[82px]"
              />
            </div>
            <div className="grid gap-3 md:grid-cols-3">
              <div className="space-y-1">
                <label className="text-[11px] font-medium text-slate-600">timeout_sec</label>
                <Input
                  data-testid={`external-http-timeout-${item.id}`}
                  value={installDraft.httpTimeoutSec}
                  onChange={(event) => updateInstallDraft(item.id, { httpTimeoutSec: event.target.value })}
                />
              </div>
              <div className="space-y-1">
                <label className="text-[11px] font-medium text-slate-600">max_retries</label>
                <Input
                  data-testid={`external-http-retries-${item.id}`}
                  value={installDraft.httpMaxRetries}
                  onChange={(event) => updateInstallDraft(item.id, { httpMaxRetries: event.target.value })}
                />
              </div>
              <div className="space-y-1">
                <label className="text-[11px] font-medium text-slate-600">retry_backoff_sec</label>
                <Input
                  data-testid={`external-http-backoff-${item.id}`}
                  value={installDraft.httpRetryBackoffSec}
                  onChange={(event) => updateInstallDraft(item.id, { httpRetryBackoffSec: event.target.value })}
                />
              </div>
            </div>
          </div>
        ) : null}

        {showSdk ? (
          <div className="space-y-3 rounded border border-slate-200 bg-white p-3">
            <div className="space-y-1">
              <label className="text-[11px] font-medium text-slate-600">callable（module:function）</label>
              <Input
                data-testid={`external-sdk-callable-${item.id}`}
                value={installDraft.sdkCallable}
                onChange={(event) => updateInstallDraft(item.id, { sdkCallable: event.target.value })}
                placeholder="例如 integrations.crm_executor:run"
              />
            </div>
            <div className="space-y-1">
              <label className="text-[11px] font-medium text-slate-600">script（可选，二选一）</label>
              <Textarea
                data-testid={`external-sdk-script-${item.id}`}
                value={installDraft.sdkScript}
                onChange={(event) => updateInstallDraft(item.id, { sdkScript: event.target.value })}
                placeholder="可写入一次性 Python script"
                className="min-h-[96px] font-mono text-xs"
              />
            </div>
            <div className="space-y-1">
              <label className="text-[11px] font-medium text-slate-600">timeout_sec</label>
              <Input
                data-testid={`external-sdk-timeout-${item.id}`}
                value={installDraft.sdkTimeoutSec}
                onChange={(event) => updateInstallDraft(item.id, { sdkTimeoutSec: event.target.value })}
              />
            </div>
          </div>
        ) : null}

        {declaredPermissions.length ? (
          <div className="space-y-3 rounded border border-slate-200 bg-white p-3" data-testid={`permission-scopes-${item.id}`}>
            <div>
              <p className="text-xs font-semibold text-slate-700">Permission Scopes 可视化编辑器</p>
              <p className="text-[11px] text-slate-500">只对勾选权限生效。范围值支持逗号或换行分隔。</p>
            </div>

            <div className="space-y-3">
              {declaredPermissions.map((permission) => {
                const scopeDraft = installDraft.permissionScopeDrafts?.[permission] || emptyPermissionScopeDraft(permission);
                const hint = PERMISSION_DEFAULTS[permission]?.hint || "可选范围约束";
                return (
                  <div key={permission} className="rounded border border-slate-200 p-2">
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <div>
                        <div className="text-xs font-semibold text-slate-700">{permission}</div>
                        <div className="text-[11px] text-slate-500">{hint}</div>
                      </div>
                      <label className="flex items-center gap-2 text-xs text-slate-700">
                        <input
                          data-testid={`permission-scope-enable-${item.id}-${permission}`}
                          type="checkbox"
                          checked={scopeDraft.enabled}
                          onChange={(event) => updatePermissionScopeDraft(item.id, permission, { enabled: event.target.checked })}
                        />
                        启用范围限制
                      </label>
                    </div>

                    {scopeDraft.enabled ? (
                      <div className="mt-2 grid gap-2 md:grid-cols-3">
                        <Input
                          data-testid={`permission-scope-action-${item.id}-${permission}`}
                          value={scopeDraft.action}
                          onChange={(event) => updatePermissionScopeDraft(item.id, permission, { action: event.target.value })}
                          placeholder="action"
                        />
                        <Input
                          data-testid={`permission-scope-resource-${item.id}-${permission}`}
                          value={scopeDraft.resource}
                          onChange={(event) => updatePermissionScopeDraft(item.id, permission, { resource: event.target.value })}
                          placeholder="resource"
                        />
                        <Input
                          data-testid={`permission-scope-ttl-${item.id}-${permission}`}
                          value={scopeDraft.ttlSec}
                          onChange={(event) => updatePermissionScopeDraft(item.id, permission, { ttlSec: event.target.value })}
                          placeholder="ttl_sec"
                        />

                        {(permission === "data.read" || permission === "data.write") ? (
                          <Textarea
                            data-testid={`permission-scope-datasets-${item.id}-${permission}`}
                            value={scopeDraft.allowedDatasetIds}
                            onChange={(event) => updatePermissionScopeDraft(item.id, permission, { allowedDatasetIds: event.target.value })}
                            placeholder="allowed_dataset_ids（逗号或换行分隔）"
                            className="min-h-[72px] md:col-span-2"
                          />
                        ) : null}
                        {permission === "data.write" ? (
                          <Textarea
                            data-testid={`permission-scope-paths-${item.id}-${permission}`}
                            value={scopeDraft.allowedPaths}
                            onChange={(event) => updatePermissionScopeDraft(item.id, permission, { allowedPaths: event.target.value })}
                            placeholder="allowed_paths（逗号或换行分隔）"
                            className="min-h-[72px] md:col-span-1"
                          />
                        ) : null}
                        {permission === "shell.exec" ? (
                          <Textarea
                            data-testid={`permission-scope-commands-${item.id}-${permission}`}
                            value={scopeDraft.allowedCommands}
                            onChange={(event) => updatePermissionScopeDraft(item.id, permission, { allowedCommands: event.target.value })}
                            placeholder="allowed_commands（逗号或换行分隔）"
                            className="min-h-[72px] md:col-span-3"
                          />
                        ) : null}
                        {permission === "model.call" ? (
                          <Textarea
                            data-testid={`permission-scope-models-${item.id}-${permission}`}
                            value={scopeDraft.allowedModels}
                            onChange={(event) => updatePermissionScopeDraft(item.id, permission, { allowedModels: event.target.value })}
                            placeholder="allowed_models（逗号或换行分隔）"
                            className="min-h-[72px] md:col-span-3"
                          />
                        ) : null}
                        {permission === "secret.read" ? (
                          <Textarea
                            data-testid={`permission-scope-secrets-${item.id}-${permission}`}
                            value={scopeDraft.allowedSecretKeys}
                            onChange={(event) => updatePermissionScopeDraft(item.id, permission, { allowedSecretKeys: event.target.value })}
                            placeholder="allowed_secret_keys（逗号或换行分隔）"
                            className="min-h-[72px] md:col-span-3"
                          />
                        ) : null}
                      </div>
                    ) : null}
                  </div>
                );
              })}
            </div>
          </div>
        ) : null}

        <div className="grid gap-3 md:grid-cols-2">
          <label className="flex items-center gap-2 rounded border border-slate-200 bg-white px-2 py-2 text-xs text-slate-600">
            <input
              type="checkbox"
              checked={installDraft.approveHighRiskPermissions}
              onChange={(event) => updateInstallDraft(item.id, { approveHighRiskPermissions: event.target.checked })}
            />
            自动批准高风险权限（谨慎使用）
          </label>
          <Input
            data-testid={`external-install-notes-${item.id}`}
            value={installDraft.notes}
            onChange={(event) => updateInstallDraft(item.id, { notes: event.target.value })}
            placeholder="安装备注（可选）"
          />
        </div>

        <div className="flex flex-wrap justify-end gap-2">
          <Button type="button" size="sm" variant="outline" onClick={() => applyInstallDraftSmartFix(item)} disabled={isActing} data-testid={`external-install-smart-fix-${item.id}`}>
            智能纠错
          </Button>
          <Button type="button" size="sm" variant="outline" onClick={() => installSkillWithConfig(item, true)} disabled={isActing} data-testid={`external-install-metadata-${item.id}`}>
            跳过执行器安装
          </Button>
          <Button type="button" size="sm" onClick={() => installSkillWithConfig(item, false)} disabled={isActing} data-testid={`external-install-save-${item.id}`}>
            保存配置并安装
          </Button>
        </div>
      </div>
    );
  };

  const renderCardActions = (item: MarketplaceItem) => {
    const primaryDocUrl = item.docs_url || item.homepage_url || item.download_url;
    const supportsExternalConfig = item.item_type === "skill";

    if (!item.is_installed) {
      return (
        <div className="flex flex-wrap gap-2 pt-2">
          {item.download_url ? (
            <Button type="button" size="sm" variant="outline" onClick={() => handleCopy(item.download_url, `${item.name} 下载链接`)}>
              <Copy className="h-3.5 w-3.5" />
              复制下载链接
            </Button>
          ) : null}
          {primaryDocUrl ? (
            <Button type="button" size="sm" variant="outline" onClick={() => openUrl(primaryDocUrl)}>
              <ExternalLink className="h-3.5 w-3.5" />
              打开文档
            </Button>
          ) : null}
          {supportsExternalConfig ? (
            <Button
              type="button"
              size="sm"
              variant="outline"
              data-testid={`marketplace-config-install-${item.id}`}
              onClick={() => {
                ensureInstallDraft(item);
                setExpandedInstallSkillId((previous) => (previous === item.id ? null : item.id));
              }}
              disabled={isActing}
            >
              配置安装
            </Button>
          ) : null}
          <Button type="button" size="sm" onClick={() => onInstall(item.item_type, item.id)} disabled={isActing} data-testid={`marketplace-quick-install-${item.id}`}>
            <PackagePlus className="h-3.5 w-3.5" />
            {supportsExternalConfig ? "快速安装" : "安装"}
          </Button>
        </div>
      );
    }

    return (
      <div className="flex flex-wrap gap-2 pt-2">
        {item.download_url ? (
          <Button type="button" size="sm" variant="outline" onClick={() => handleCopy(item.download_url, `${item.name} 下载链接`)}>
            <Copy className="h-3.5 w-3.5" />
            复制下载链接
          </Button>
        ) : null}
        {primaryDocUrl ? (
          <Button type="button" size="sm" variant="outline" onClick={() => openUrl(primaryDocUrl)}>
            <ExternalLink className="h-3.5 w-3.5" />
            打开文档
          </Button>
        ) : null}
        {item.install_status === "disabled" ? (
          <Button type="button" size="sm" onClick={() => onUpdateStatus(item.item_type, item.id, "installed")} disabled={isActing}>
            <ShieldCheck className="h-3.5 w-3.5" />
            启用
          </Button>
        ) : (
          <Button type="button" size="sm" variant="outline" onClick={() => onUpdateStatus(item.item_type, item.id, "disabled")} disabled={isActing}>
            停用
          </Button>
        )}
        <Button
          type="button"
          size="sm"
          variant="outline"
          onClick={() => {
            if (window.confirm(`确认卸载 ${item.name} 吗？该操作会移除本地安装状态。`)) {
              onUninstall(item.item_type, item.id);
            }
          }}
          disabled={isActing}
        >
          卸载
        </Button>
      </div>
    );
  };

  const renderMarketplaceCard = (item: MarketplaceItem) => {
    const installLabel =
      item.install_status === "installed"
        ? "已安装"
        : item.install_status === "disabled"
          ? "已停用"
          : "未安装";
    const integrationLabel =
      item.integration_status === "ready"
        ? "已接入分析链"
        : item.integration_status === "partial"
          ? "部分接入"
          : "待接入";
    const integrationClassName =
      item.integration_status === "ready"
        ? "bg-emerald-50 text-emerald-700 dark:bg-emerald-500/10 dark:text-emerald-300"
        : item.integration_status === "partial"
          ? "bg-amber-50 text-amber-700 dark:bg-amber-500/10 dark:text-amber-200"
          : "bg-rose-50 text-rose-700 dark:bg-rose-500/10 dark:text-rose-200";

    return (
      <div key={`${item.item_type}:${item.id}`} className="rounded-xl border bg-white p-4 shadow-sm dark:bg-gray-950">
        <div className="flex items-start justify-between gap-3">
          <div className="space-y-1">
            <div className="flex items-center gap-2">
              <div className="text-sm font-semibold text-gray-900 dark:text-gray-50">{item.name}</div>
              <span className="rounded-full bg-sky-50 px-2 py-0.5 text-[11px] font-medium text-sky-700 dark:bg-sky-500/10 dark:text-sky-300">
                {item.category}
              </span>
              <span className={`rounded-full px-2 py-0.5 text-[11px] font-medium ${item.is_installed ? "bg-emerald-50 text-emerald-700 dark:bg-emerald-500/10 dark:text-emerald-300" : "bg-gray-100 text-gray-600 dark:bg-gray-800 dark:text-gray-300"}`}>
                {installLabel}
              </span>
              <span className={`rounded-full px-2 py-0.5 text-[11px] font-medium ${integrationClassName}`}>
                {integrationLabel}
              </span>
            </div>
            <div className="text-xs text-gray-500 dark:text-gray-400">
              {item.publisher} · {item.version} · {item.rating} 星 · {item.downloads} 下载
            </div>
          </div>
          <div className="flex items-center gap-2 text-xs text-gray-500 dark:text-gray-400">
            {item.item_type === "tool" ? <Wrench className="h-4 w-4" /> : <Puzzle className="h-4 w-4" />}
            {item.item_type === "tool" ? "Tool Market" : "Skill Market"}
          </div>
        </div>

        <div className="mt-3 space-y-2 text-sm text-gray-700 dark:text-gray-300">
          <p>{item.summary}</p>
          <p className="text-xs text-gray-500 dark:text-gray-400">{item.description}</p>
          {item.install_hint ? (
            <div className="rounded-lg border border-dashed bg-gray-50 px-3 py-2 text-xs text-gray-600 dark:border-gray-800 dark:bg-gray-900/40 dark:text-gray-300">
              安装提示：{item.install_hint}
            </div>
          ) : null}
          {item.methodology ? (
            <div className="rounded-lg border border-dashed bg-amber-50 px-3 py-2 text-xs text-amber-800 dark:border-amber-500/20 dark:bg-amber-500/10 dark:text-amber-200">
              方法学映射：{item.methodology}
            </div>
          ) : null}
          {item.integration_summary ? (
            <div className="rounded-lg border border-dashed bg-cyan-50 px-3 py-2 text-xs text-cyan-900 dark:border-cyan-500/20 dark:bg-cyan-500/10 dark:text-cyan-100">
              分析衔接：{item.integration_summary}
              {item.analysis_instruction ? <div className="mt-1 text-[11px] opacity-80">使用规则：{item.analysis_instruction}</div> : null}
            </div>
          ) : null}
          <div className="rounded-lg border bg-gray-50 px-3 py-2 text-xs font-mono break-all text-gray-600 dark:bg-gray-900/30 dark:text-gray-300">
            下载连接：{item.download_url || "未提供"}
          </div>
          {item.tags?.length ? (
            <div className="flex flex-wrap gap-2 pt-1">
              {item.tags.map((tag) => (
                <span key={tag} className="rounded-full border px-2 py-0.5 text-[11px] text-gray-500 dark:text-gray-300">
                  {tag}
                </span>
              ))}
            </div>
          ) : null}
          {item.notes ? (
            <div className="rounded-lg border border-dashed bg-slate-50 px-3 py-2 text-xs text-slate-700 dark:border-slate-800 dark:bg-slate-900/40 dark:text-slate-200">
              安装备注：{item.notes}
            </div>
          ) : null}
          {item.api_state?.status ? (
            <div className="rounded-lg border border-dashed bg-violet-50 px-3 py-2 text-xs text-violet-800 dark:border-violet-500/20 dark:bg-violet-500/10 dark:text-violet-200">
              API 安装态：{String(item.api_state.status)}
            </div>
          ) : null}
        </div>

        {renderSkillInstallForm(item)}

        {renderCardActions(item)}
      </div>
    );
  };

  return (
    <div className="space-y-4">
      <div className="grid gap-4 md:grid-cols-3">
        <button
          type="button"
          onClick={() => setActiveTab("tool")}
          className={`rounded-xl border p-4 text-left transition ${activeTab === "tool" ? "border-sky-300 bg-sky-50 dark:border-sky-500/30 dark:bg-sky-500/10" : "bg-white dark:bg-gray-950"}`}
        >
          <div className="flex items-center justify-between">
            <div>
              <div className="text-sm font-semibold">Tool Market</div>
              <div className="mt-1 text-2xl font-bold">{catalog?.summary.tool_count || 0}</div>
            </div>
            <AppWindow className="h-5 w-5 text-sky-600" />
          </div>
          <div className="mt-2 text-xs text-gray-500 dark:text-gray-400">对标受控页工具市场，集中管理导出、浏览器、多模态和办公工具入口。</div>
        </button>

        <button
          type="button"
          onClick={() => setActiveTab("skill")}
          className={`rounded-xl border p-4 text-left transition ${activeTab === "skill" ? "border-emerald-300 bg-emerald-50 dark:border-emerald-500/30 dark:bg-emerald-500/10" : "bg-white dark:bg-gray-950"}`}
        >
          <div className="flex items-center justify-between">
            <div>
              <div className="text-sm font-semibold">Skill Market</div>
              <div className="mt-1 text-2xl font-bold">{catalog?.summary.skill_count || 0}</div>
            </div>
            <Sparkles className="h-5 w-5 text-emerald-600" />
          </div>
          <div className="mt-2 text-xs text-gray-500 dark:text-gray-400">沉淀 SQL-first、规模路由、证据链和报告架构等可复用分析方法学。</div>
        </button>

        <button
          type="button"
          onClick={() => setActiveTab("installed")}
          className={`rounded-xl border p-4 text-left transition ${activeTab === "installed" ? "border-amber-300 bg-amber-50 dark:border-amber-500/30 dark:bg-amber-500/10" : "bg-white dark:bg-gray-950"}`}
        >
          <div className="flex items-center justify-between">
            <div>
              <div className="text-sm font-semibold">Installed</div>
              <div className="mt-1 text-2xl font-bold">{catalog?.summary.installed_count || 0}</div>
            </div>
            <PackageCheck className="h-5 w-5 text-amber-600" />
          </div>
          <div className="mt-2 text-xs text-gray-500 dark:text-gray-400">查看已安装项、启停状态和下载来源，形成统一安装态清单。</div>
        </button>
      </div>

      <div className="rounded-xl border bg-white p-4 shadow-sm dark:bg-gray-950">
        <div className="flex flex-col gap-3 lg:flex-row lg:items-center lg:justify-between">
          <Tabs value={activeTab} onValueChange={(value) => setActiveTab(value as "tool" | "skill" | "installed")}>
            <TabsList className="grid w-full grid-cols-3 lg:w-[340px]">
              <TabsTrigger value="tool">Tool Market</TabsTrigger>
              <TabsTrigger value="skill">Skill Market</TabsTrigger>
              <TabsTrigger value="installed">Installed</TabsTrigger>
            </TabsList>
          </Tabs>
          <div className="flex flex-wrap items-center gap-2">
            <Button type="button" variant="outline" size="sm" onClick={onRefresh} disabled={isLoading || isActing}>
              {isLoading ? <RefreshCw className="h-3.5 w-3.5 animate-spin" /> : <RefreshCw className="h-3.5 w-3.5" />}
              刷新
            </Button>
            {activeTab === "skill" ? (
              <Button type="button" size="sm" variant="outline" onClick={() => setShowRegisterForm((prev) => !prev)}>
                <PackagePlus className="h-3.5 w-3.5" />
                {showRegisterForm ? "收起登记" : "登记技能"}
              </Button>
            ) : null}
          </div>
        </div>

        <div className="mt-4 grid gap-3 md:grid-cols-[minmax(0,1fr)_220px]">
          <Input value={query} onChange={(event) => setQuery(event.target.value)} placeholder={activeTab === "installed" ? "搜索已安装项、方法学或下载链接..." : "搜索名称、发布者、描述或标签..."} />
          <Select value={selectedCategory} onValueChange={setSelectedCategory}>
            <SelectTrigger>
              <SelectValue placeholder="全部分类" />
            </SelectTrigger>
            <SelectContent>
              <SelectItem value="all">全部分类</SelectItem>
              {activeCategories.map((category) => (
                <SelectItem key={category} value={category}>
                  {category}
                </SelectItem>
              ))}
            </SelectContent>
          </Select>
        </div>

        {activeTab === "skill" && showRegisterForm ? (
          <div className="mt-4 rounded-xl border bg-gray-50 p-4 dark:bg-gray-900/30">
            <div className="grid gap-3 md:grid-cols-2">
              <div className="space-y-1.5">
                <Label>技能名称</Label>
                <Input value={draft.name} onChange={(event) => setDraft((prev) => ({ ...prev, name: event.target.value }))} placeholder="如：Custom Fraud Heuristic" />
              </div>
              <div className="space-y-1.5">
                <Label>发布者</Label>
                <Input value={draft.publisher} onChange={(event) => setDraft((prev) => ({ ...prev, publisher: event.target.value }))} />
              </div>
              <div className="space-y-1.5">
                <Label>版本</Label>
                <Input value={draft.version} onChange={(event) => setDraft((prev) => ({ ...prev, version: event.target.value }))} />
              </div>
              <div className="space-y-1.5">
                <Label>分类</Label>
                <Input value={draft.category} onChange={(event) => setDraft((prev) => ({ ...prev, category: event.target.value }))} placeholder="Custom / SQL / Risk" />
              </div>
              <div className="space-y-1.5 md:col-span-2">
                <Label>摘要</Label>
                <Input value={draft.summary} onChange={(event) => setDraft((prev) => ({ ...prev, summary: event.target.value }))} placeholder="一句话说明技能价值" />
              </div>
              <div className="space-y-1.5 md:col-span-2">
                <Label>详细描述</Label>
                <Textarea value={draft.description} onChange={(event) => setDraft((prev) => ({ ...prev, description: event.target.value }))} className="min-h-[84px]" />
              </div>
              <div className="space-y-1.5 md:col-span-2">
                <Label>方法学说明</Label>
                <Textarea value={draft.methodology} onChange={(event) => setDraft((prev) => ({ ...prev, methodology: event.target.value }))} className="min-h-[84px]" placeholder="这个技能把什么分析方法固化下来？" />
              </div>
              <div className="space-y-1.5 md:col-span-2">
                <Label>下载链接</Label>
                <Input value={draft.download_url} onChange={(event) => setDraft((prev) => ({ ...prev, download_url: event.target.value }))} />
              </div>
              <div className="space-y-1.5">
                <Label>文档链接</Label>
                <Input value={draft.docs_url} onChange={(event) => setDraft((prev) => ({ ...prev, docs_url: event.target.value }))} />
              </div>
              <div className="space-y-1.5">
                <Label>主页链接</Label>
                <Input value={draft.homepage_url} onChange={(event) => setDraft((prev) => ({ ...prev, homepage_url: event.target.value }))} />
              </div>
            </div>
            <div className="mt-4 flex justify-end gap-2">
              <Button type="button" variant="outline" size="sm" onClick={resetDraft}>取消</Button>
              <Button type="button" size="sm" onClick={handleRegister} disabled={isActing}>登记到 Skill Market</Button>
            </div>
          </div>
        ) : null}

        <Tabs value={activeTab} onValueChange={(value) => setActiveTab(value as "tool" | "skill" | "installed")} className="mt-4">
          <TabsContent value="tool" className="mt-0">
            {filteredItems.length ? (
              <div className="grid gap-4 xl:grid-cols-2">{filteredItems.map(renderMarketplaceCard)}</div>
            ) : (
              <div className="rounded-xl border border-dashed p-8 text-center text-sm text-gray-500 dark:text-gray-400">未找到匹配的工具。</div>
            )}
          </TabsContent>

          <TabsContent value="skill" className="mt-0">
            {catalog?.skills.length ? (
              filteredItems.length ? (
                <div className="grid gap-4 xl:grid-cols-2">{filteredItems.map(renderMarketplaceCard)}</div>
              ) : (
                <div className="rounded-xl border border-dashed p-8 text-center text-sm text-gray-500 dark:text-gray-400">未找到匹配的技能。</div>
              )
            ) : (
              <div className="rounded-xl border border-dashed p-8 text-center text-sm text-gray-500 dark:text-gray-400">暂无技能，可通过上方“登记技能”添加自定义技能。</div>
            )}
          </TabsContent>

          <TabsContent value="installed" className="mt-0 space-y-4">
            {(catalog?.installed_groups || []).some((group) => group.count > 0) ? (
              (catalog?.installed_groups || [])
                .filter((group) => group.count > 0)
                .map((group) => {
                  const visibleItems = group.items.filter((item) => filteredItems.some((candidate) => candidate.id === item.id && candidate.item_type === item.item_type));
                  if (!visibleItems.length) {
                    return null;
                  }
                  return (
                    <div key={group.key} className="space-y-3 rounded-xl border p-4">
                      <div className="text-sm font-semibold text-gray-900 dark:text-gray-50">{group.label}</div>
                      <div className="grid gap-4 xl:grid-cols-2">{visibleItems.map(renderMarketplaceCard)}</div>
                    </div>
                  );
                })
            ) : (
              <div className="rounded-xl border border-dashed p-8 text-center text-sm text-gray-500 dark:text-gray-400">当前暂无已安装项。</div>
            )}
          </TabsContent>
        </Tabs>
      </div>
    </div>
  );
}