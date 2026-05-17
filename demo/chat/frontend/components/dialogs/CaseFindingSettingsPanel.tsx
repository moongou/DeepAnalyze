"use client";

import { useEffect, useMemo, useRef, useState } from "react";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Checkbox } from "@/components/ui/checkbox";
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Progress } from "@/components/ui/progress";
import { Switch } from "@/components/ui/switch";
import { Textarea } from "@/components/ui/textarea";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { Tooltip, TooltipContent, TooltipTrigger } from "@/components/ui/tooltip";
import { API_URLS, type ModelConfigRole, type ModelProviderConfig } from "@/lib/config";
import { ArrowRight, Bot, CalendarClock, CheckCircle2, CircleHelp, Copy, Database, ExternalLink, Eye, FileText, Filter, Inbox, ListChecks, Loader2, PenSquare, PlayCircle, RefreshCw, Save, Search, Send, Settings2, ShieldCheck, Target, Webhook, Workflow } from "lucide-react";

interface CaseFindingConnector {
  id: string;
  name: string;
  type: "webhook" | "fetch" | "manual" | string;
  enabled: boolean;
  endpoint?: string;
  url?: string;
  interval_minutes?: number;
  request_method?: "GET" | "POST" | string;
  pull_mode?: "single" | "batch" | string;
  push_mode?: "single" | string;
  batch_size?: number;
  item_path?: string;
  auth_mode?: "none" | "bearer" | "header" | "shared_token" | string;
  auth_token?: string;
  auth_header_name?: string;
  shared_token?: string;
  remote_profile?: string;
  auto_apply_schema?: boolean;
  request_params?: Record<string, string | number | boolean | string[]>;
  request_body?: Record<string, unknown>;
  query_fields?: string[];
  display_fields?: string[];
  last_status?: string;
  last_run_at?: string;
  last_message?: string;
  last_count?: number;
}

interface CaseFindingConfig {
  enabled: boolean;
  automation_mode: string;
  source_connectors: CaseFindingConnector[];
  queue: {
    enabled: boolean;
    auto_enqueue: boolean;
    concurrency: number;
    approval_required: boolean;
    priority_rule: string;
  };
  outputs: {
    project_prefix: string;
    output_dir: string;
    report_formats: string[];
    reader_platform: string;
    auto_export_plan: boolean;
  };
  analysis_targets: Array<{ id: string; label: string; default_priority: number }>;
}

interface CaseFindingItem {
  id: string;
  title: string;
  summary: string;
  source_id: string;
  status: string;
  severity: number;
  updated_at: string;
  hypothesis_count: number;
  task_count: number;
  case_no?: string;
  source_url?: string;
  source_label?: string;
  case_type?: string;
  case_nature?: string;
  customs_level1?: string;
  customs_level2?: string;
  publish_date?: string;
  quick_tags?: string[];
  attachment_count?: number;
  entities?: Record<string, unknown>;
}

interface CaseFindingSourceTargetHint {
  id: string;
  label: string;
  fields?: string[];
  reason?: string;
}

interface CaseFindingSourceContext {
  source_labels?: string[];
  schema_lines?: string[];
  target_hints?: CaseFindingSourceTargetHint[];
}

interface CaseFindingHypothesis {
  id: string;
  title: string;
  target: string;
  rationale: string;
  objective: string;
  status: string;
}

interface CaseFindingSimilarityMatch {
  enterprise_id?: string;
  enterprise_name?: string;
  score?: number;
  reasons?: string[];
  declaration_count?: number;
  credit_level?: string;
}

interface CaseFindingSimilarity {
  status?: string;
  source_label?: string;
  reason?: string;
  matches?: CaseFindingSimilarityMatch[];
}

interface CaseFindingTask {
  id: string;
  title: string;
  case_title?: string;
  target: string;
  objective: string;
  status: string;
  priority: number;
  output_path?: string;
}

interface CaseFindingOverview {
  items: number;
  hypotheses: number;
  queued_tasks: number;
  draft_tasks: number;
  latest_items: CaseFindingItem[];
  latest_tasks: CaseFindingTask[];
}

interface ManualCaseAnalysisResult {
  title: string;
  summary: string;
  severity: number;
  analysis_focus?: string;
  keywords?: string[];
  dimensions?: string[];
  behavior_features?: string[];
  risk_signals?: string[];
  analysis_targets?: string[];
  recommended_actions?: string[];
  entities?: Record<string, unknown>;
  feature_text?: string;
  analysis_prompt?: string;
  source_context?: CaseFindingSourceContext;
  item?: Record<string, unknown>;
}

interface RemoteCasePreviewItem {
  id: string;
  source_id: string;
  title: string;
  summary: string;
  content?: string;
  severity: number;
  case_no?: string;
  source_url?: string;
  source_label?: string;
  case_type?: string;
  case_nature?: string;
  customs_level1?: string;
  customs_level2?: string;
  publish_date?: string;
  quick_tags?: string[];
  attachment_count?: number;
  attachment_urls?: string[];
  analysis?: Record<string, unknown>;
  item: Record<string, unknown>;
}

interface RemoteCasePreviewResult {
  source?: string;
  schema_version?: string;
  total: number;
  page: number;
  page_size: number;
  has_more?: boolean;
  next_page?: number;
  query_fields?: string[];
  display_fields?: string[];
  available_tags?: string[];
  applied_filters?: Record<string, unknown>;
  items: RemoteCasePreviewItem[];
}

interface CaseReaderState {
  title: string;
  summary?: string;
  content: string;
  sourceUrl?: string;
  tags?: string[];
}

interface CaseFindingItemDetail extends CaseFindingItem {
  created_at: string;
  payload: Record<string, unknown>;
  analysis: ManualCaseAnalysisResult;
  similarity: CaseFindingSimilarity;
  source_meta: {
    source_id?: string;
    source_context?: CaseFindingSourceContext;
    document_store?: Record<string, unknown>;
  };
  hypotheses: CaseFindingHypothesis[];
  tasks: CaseFindingTask[];
}

interface CaseFindingSettingsPanelProps {
  currentUser: string | null;
  reloadToken?: number;
  manualAnalyzeModelConfigs?: Record<ModelConfigRole, ModelProviderConfig> | null;
  selectedDatabaseSources?: Array<unknown>;
  onApplyManualCaseAnalysis?: (analysisPrompt: string) => void;
}

type WorkflowStepId = "source" | "screening" | "ingest" | "analysis";
type SourceMode = "remote" | "manual";

const emptyConfig: CaseFindingConfig = {
  enabled: true,
  automation_mode: "review_first",
  source_connectors: [],
  queue: {
    enabled: true,
    auto_enqueue: true,
    concurrency: 1,
    approval_required: true,
    priority_rule: "severity_then_target",
  },
  outputs: {
    project_prefix: "case-finding",
    output_dir: "generated/case-finding",
    report_formats: ["md", "pdf", "xlsx"],
    reader_platform: "",
    auto_export_plan: true,
  },
  analysis_targets: [],
};

const CUSTOMS_CONNECTOR_PRESET: CaseFindingConnector = {
  id: "customs-admin-cases-fetch",
  name: "Customs-Admin-Cases 案件池",
  type: "fetch",
  enabled: false,
  url: "http://127.0.0.1:8012/api/integration/deepanalyze/cases",
  interval_minutes: 30,
  request_method: "GET",
  pull_mode: "batch",
  batch_size: 10,
  item_path: "items",
  auth_mode: "none",
  auth_token: "",
  auth_header_name: "Authorization",
  remote_profile: "customs-admin-cases-v1",
  auto_apply_schema: true,
  request_params: {
    page: 1,
    page_size: 20,
    include_raw_text: 1,
  },
  query_fields: ["title", "case_id", "case_type", "customs_level1", "quick_tags", "party_name"],
  display_fields: ["case_type", "case_nature", "customs_level1", "quick_tags", "publish_date", "attachment_urls"],
  last_status: "ready",
};

const WORKFLOW_STEPS: Array<{ id: WorkflowStepId; title: string; hint: string }> = [
  { id: "source", title: "选择案源", hint: "远端案件池或人工录入" },
  { id: "screening", title: "筛选查案", hint: "简读、全文、标签与单选多选" },
  { id: "ingest", title: "导入落地", hint: "单案继续或批量入本地" },
  { id: "analysis", title: "核查推进", hint: "相似企业、假设、任务与下游推送" },
];

function HintTooltip({ content }: { content: string }) {
  return (
    <Tooltip>
      <TooltipTrigger asChild>
        <button
          type="button"
          aria-label="查看说明"
          className="inline-flex h-5 w-5 items-center justify-center rounded-full border border-slate-200 text-slate-400 transition hover:border-cyan-300 hover:text-cyan-600 dark:border-slate-700 dark:text-slate-500 dark:hover:border-cyan-700 dark:hover:text-cyan-300"
        >
          <CircleHelp className="h-3.5 w-3.5" />
        </button>
      </TooltipTrigger>
      <TooltipContent side="top" sideOffset={8} className="max-w-[280px] leading-5">
        {content}
      </TooltipContent>
    </Tooltip>
  );
}

const ENTITY_FEATURE_AXES = [
  {
    title: "主体身份",
    detail: "企业名称、统一社会信用代码、收发货人、代理、别名与关联主体。",
  },
  {
    title: "商品维度",
    detail: "HS 编码、品名、规格、涉案商品、归类漂移与异常标签。",
  },
  {
    title: "价格数量",
    detail: "总价、数量、单价、申报频次、同类商品价格偏离与波动。",
  },
  {
    title: "路径口岸",
    detail: "原产地、启运港、到达口岸、贸易路径、绕行与口岸聚集。",
  },
  {
    title: "关系网络",
    detail: "供应商、进口商、代理、信用等级与上下游共同出现关系。",
  },
  {
    title: "时间窗口",
    detail: "申报时间段、连续申报批次、案件发布时间与异常集中窗口。",
  },
];

function formatTime(value?: string) {
  if (!value) return "-";
  const parsed = new Date(value);
  if (Number.isNaN(parsed.getTime())) return value;
  return parsed.toLocaleString("zh-CN", { hour12: false });
}

function statusClass(status: string) {
  const normalized = String(status || "").toLowerCase();
  if (normalized === "queued" || normalized === "new") return "border-cyan-200 bg-cyan-50 text-cyan-700 dark:border-cyan-900 dark:bg-cyan-950/30 dark:text-cyan-300";
  if (normalized === "draft" || normalized === "updated") return "border-amber-200 bg-amber-50 text-amber-700 dark:border-amber-900 dark:bg-amber-950/30 dark:text-amber-300";
  if (normalized === "completed") return "border-emerald-200 bg-emerald-50 text-emerald-700 dark:border-emerald-900 dark:bg-emerald-950/30 dark:text-emerald-300";
  return "border-slate-200 bg-slate-50 text-slate-600 dark:border-slate-700 dark:bg-slate-900 dark:text-slate-300";
}

function connectorIcon(type: string) {
  if (type === "webhook") return <Webhook className="h-4 w-4" />;
  if (type === "fetch") return <CalendarClock className="h-4 w-4" />;
  return <Inbox className="h-4 w-4" />;
}

function stringifyValue(value: unknown) {
  if (Array.isArray(value)) return value.map((item) => String(item || "").trim()).filter(Boolean).join("、");
  if (value && typeof value === "object") return JSON.stringify(value, null, 2);
  return String(value || "").trim();
}

function formatJson(value: unknown) {
  if (value == null) return "{}";
  try {
    return JSON.stringify(value, null, 2);
  } catch {
    return String(value);
  }
}

function normalizeText(value: unknown): string {
  return String(value ?? "").trim();
}

function normalizeStringArray(value: unknown, limit = 8): string[] {
  if (!Array.isArray(value)) return [];
  const result: string[] = [];
  for (const item of value) {
    const text = normalizeText(item);
    if (!text || result.includes(text)) continue;
    result.push(text);
    if (result.length >= limit) break;
  }
  return result;
}

function firstNonEmptyText(...values: unknown[]): string {
  for (const value of values) {
    const text = normalizeText(value);
    if (text) return text;
  }
  return "";
}

function mergePresetConnectors(connectors: CaseFindingConnector[]): { connectors: CaseFindingConnector[]; added: boolean } {
  const normalized = Array.isArray(connectors) ? connectors.map((connector) => ({ ...connector })) : [];
  const preset = {
    ...CUSTOMS_CONNECTOR_PRESET,
    request_params: { ...(CUSTOMS_CONNECTOR_PRESET.request_params || {}) },
    query_fields: [...(CUSTOMS_CONNECTOR_PRESET.query_fields || [])],
    display_fields: [...(CUSTOMS_CONNECTOR_PRESET.display_fields || [])],
  };
  const index = normalized.findIndex((connector) => connector.id === preset.id);
  if (index >= 0) {
    const current = normalized[index];
    normalized[index] = {
      ...preset,
      ...current,
      request_params: {
        ...(preset.request_params || {}),
        ...((current.request_params && typeof current.request_params === "object") ? current.request_params : {}),
      },
      query_fields: current.query_fields?.length ? current.query_fields : preset.query_fields,
      display_fields: current.display_fields?.length ? current.display_fields : preset.display_fields,
    };
    return { connectors: normalized, added: false };
  }
  return { connectors: [preset, ...normalized], added: true };
}

function summarizeCaseGist(text: string, limit = 160): string {
  const cleaned = String(text || "")
    .replace(/\s+/g, "")
    .replace(/第\s*\d+\s*页[，,]?\s*共\s*\d+\s*页/g, "")
    .trim();
  if (!cleaned) return "";
  if (cleaned.length <= limit) return cleaned;
  return `${cleaned.slice(0, limit)}…`;
}

function buildAnalysisDirective({
  title,
  caseNo,
  caseType,
  caseNature,
  customsLevel1,
  customsLevel2,
  publishDate,
  quickTags,
  illegalGoods,
  sourceUrl,
  gist,
}: {
  title: string;
  caseNo?: string;
  caseType?: string;
  caseNature?: string;
  customsLevel1?: string;
  customsLevel2?: string;
  publishDate?: string;
  quickTags: string[];
  illegalGoods: string[];
  sourceUrl?: string;
  gist: string;
}): string {
  const anchorLines = [
    `案件：${title}`,
    caseNo ? `编号：${caseNo}` : "",
    [caseType, caseNature].filter(Boolean).join(" / ") ? `类型：${[caseType, caseNature].filter(Boolean).join(" / ")}` : "",
    [customsLevel1, customsLevel2].filter(Boolean).join(" / ") ? `海关：${[customsLevel1, customsLevel2].filter(Boolean).join(" / ")}` : "",
    publishDate ? `发布：${publishDate}` : "",
    quickTags.length ? `标签：${quickTags.join("、")}` : "",
    illegalGoods.length ? `涉案商品：${illegalGoods.join("、")}` : "",
    sourceUrl ? `来源：${sourceUrl}` : "",
  ].filter(Boolean);

  return [
    "请基于以下海关案件锚点，结合当前已连接的业务数据源，开展\"行为—主体\"双向挖掘，重点输出相似企业排序与可验证的违规行为指纹，不要复述案件原文。",
    "",
    "【案件锚点】",
    ...anchorLines,
    gist ? `一句话案情：${gist}` : "",
    "",
    "【分析任务】",
    "1. 涉案主体画像：在数据源中检索该主体的报关/申报/物流/许可记录，刻画时间线、贸易方式、HS 编码、申报口岸、收发货国家及异常信号。",
    "2. 违规行为指纹：把该案抽象成可在 SQL 或向量检索中复用的字段组合（HS + 贸易方式 + 申报单价 + 原产地/目的国 + 报关行 + 申报字段缺失模式 等），并写明每个指纹字段的判定阈值或匹配条件。",
    "3. 相似企业挖掘（核心）：综合主营商品、贸易方式、申报特征、关联方、地址、法定代表人/股东、共用报关行、共用境外交易对手、共用口岸等多维信号，输出相似度从高到低的企业候选清单（不少于 5 家），每行给出：企业名称（或脱敏标识）、相似度评分、命中字段、推断理由。",
    "4. 反向假设：列出 3-5 条可验证假设（H1/H2/…），每条注明用到的表/字段、检索条件、预期样本量级与判定阈值。",
    "5. 风险延伸：判断该行为是否可能扩散到其他商品/口岸/贸易方式，给出可拓展的检索方向。",
    "6. 落地输出：以 Markdown 表格 + 简短推理呈现结果，图表为辅；所有结论必须能回溯到具体数据源字段或检索条件，否则显式标注\"证据不足\"。",
  ].filter((line) => line !== "").join("\n");
}

function buildCaseSourcePrompt(detail: CaseFindingItemDetail): string {
  const payload = detail.payload || {};
  return buildAnalysisDirective({
    title: detail.title,
    caseNo: firstNonEmptyText(detail.case_no, payload["case_no"], payload["case_id"]),
    caseType: firstNonEmptyText(detail.case_type, payload["case_type"]),
    caseNature: firstNonEmptyText(detail.case_nature, payload["case_nature"]),
    customsLevel1: firstNonEmptyText(detail.customs_level1, payload["customs_level1"]),
    customsLevel2: firstNonEmptyText(detail.customs_level2, payload["customs_level2"]),
    publishDate: firstNonEmptyText(detail.publish_date, payload["publish_date"], payload["published_at"]),
    quickTags: normalizeStringArray(payload["quick_tags"] ?? detail.quick_tags, 10),
    illegalGoods: normalizeStringArray(payload["illegal_goods"], 6),
    sourceUrl: firstNonEmptyText(detail.source_url, payload["source_url"]),
    gist: summarizeCaseGist(
      firstNonEmptyText(
        payload["illegal_fact"],
        detail.summary,
        payload["content"],
        payload["raw_text_excerpt"],
        payload["raw_text"],
      ),
    ),
  });
}

function buildPreviewCaseSourcePrompt(item: RemoteCasePreviewItem): string {
  const payload = item.item || {};
  return buildAnalysisDirective({
    title: item.title,
    caseNo: firstNonEmptyText(item.case_no, payload["case_no"], payload["case_id"]),
    caseType: firstNonEmptyText(item.case_type, payload["case_type"]),
    caseNature: firstNonEmptyText(item.case_nature, payload["case_nature"]),
    customsLevel1: firstNonEmptyText(item.customs_level1, payload["customs_level1"]),
    customsLevel2: firstNonEmptyText(item.customs_level2, payload["customs_level2"]),
    publishDate: firstNonEmptyText(item.publish_date, payload["publish_date"], payload["published_at"]),
    quickTags: normalizeStringArray(payload["quick_tags"] ?? item.quick_tags, 10),
    illegalGoods: normalizeStringArray(payload["illegal_goods"], 6),
    sourceUrl: firstNonEmptyText(item.source_url, payload["source_url"]),
    gist: summarizeCaseGist(
      firstNonEmptyText(payload["illegal_fact"], item.summary, item.content, payload["content"], payload["raw_text"]),
    ),
  });
}

function caseFingerprint(raw: { case_no?: string | null; title?: string | null; publish_date?: string | null; item?: Record<string, unknown> | null }): string {
  const payload = raw.item || {};
  const caseNo = String(raw.case_no || payload["case_no"] || payload["case_id"] || "").trim().toLowerCase();
  if (caseNo) return `cn:${caseNo}`;
  const title = String(raw.title || payload["title"] || "").trim().toLowerCase();
  const pub = String(raw.publish_date || payload["publish_date"] || payload["published_at"] || "").trim();
  return `tt:${title}|${pub}`;
}

export function CaseFindingSettingsPanel({
  currentUser,
  reloadToken = 0,
  manualAnalyzeModelConfigs,
  selectedDatabaseSources = [],
  onApplyManualCaseAnalysis,
}: CaseFindingSettingsPanelProps) {
  const username = currentUser || "default";
  const [config, setConfig] = useState<CaseFindingConfig>(emptyConfig);
  const [overview, setOverview] = useState<CaseFindingOverview | null>(null);
  const [sourceMode, setSourceMode] = useState<SourceMode>("remote");
  const [workflowStep, setWorkflowStep] = useState<WorkflowStepId>("source");
  const [isLoading, setIsLoading] = useState(false);
  const [isSaving, setIsSaving] = useState(false);
  const [isIngesting, setIsIngesting] = useState(false);
  const [isPreviewingRemote, setIsPreviewingRemote] = useState(false);
  const [isImportingRemoteCases, setIsImportingRemoteCases] = useState(false);
  const [runningConnectorId, setRunningConnectorId] = useState<string | null>(null);
  const [isManualCaseDialogOpen, setIsManualCaseDialogOpen] = useState(false);
  const [manualCaseInput, setManualCaseInput] = useState("");
  const [isAnalyzingManualCase, setIsAnalyzingManualCase] = useState(false);
  const [manualAnalysis, setManualAnalysis] = useState<ManualCaseAnalysisResult | null>(null);
  const [manualFeatureText, setManualFeatureText] = useState("");
  const [message, setMessage] = useState("");
  const [isReaderDialogOpen, setIsReaderDialogOpen] = useState(false);
  const [readerCase, setReaderCase] = useState<CaseReaderState | null>(null);
  const [remotePreview, setRemotePreview] = useState<RemoteCasePreviewResult | null>(null);
  const [selectedRemoteIds, setSelectedRemoteIds] = useState<string[]>([]);
  const [activeRemoteItemId, setActiveRemoteItemId] = useState<string | null>(null);
  const [remoteImportProgress, setRemoteImportProgress] = useState({ completed: 0, total: 0 });
  const [itemQuery, setItemQuery] = useState("");
  const [searchedItems, setSearchedItems] = useState<CaseFindingItem[]>([]);
  const [isSearchingItems, setIsSearchingItems] = useState(false);
  const [selectedItemId, setSelectedItemId] = useState<string | null>(null);
  const [selectedItemDetail, setSelectedItemDetail] = useState<CaseFindingItemDetail | null>(null);
  const [isLoadingItemDetail, setIsLoadingItemDetail] = useState(false);
  const [runtimeOrigin, setRuntimeOrigin] = useState("");
  const importedFingerprintsRef = useRef<Set<string>>(new Set());
  const [copiedConnectorId, setCopiedConnectorId] = useState<string | null>(null);

  const enabledConnectorCount = useMemo(
    () => config.source_connectors.filter((connector) => connector.enabled).length,
    [config.source_connectors],
  );

  const activeFetchConnector = useMemo(
    () => config.source_connectors.find((connector) => connector.id === CUSTOMS_CONNECTOR_PRESET.id)
      || config.source_connectors.find((connector) => connector.type === "fetch")
      || null,
    [config.source_connectors],
  );

  const webhookConnector = useMemo(
    () => config.source_connectors.find((connector) => connector.type === "webhook") || null,
    [config.source_connectors],
  );

  const persistConfig = async (nextConfig: CaseFindingConfig) => {
    const response = await fetch(API_URLS.CASE_FINDING_CONFIG, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ username, config: nextConfig }),
    });
    const payload = await response.json().catch(() => ({}));
    if (!response.ok || payload?.success === false) {
      throw new Error(payload?.detail || payload?.message || "配置保存失败");
    }
    const normalized = { ...emptyConfig, ...(payload.config || nextConfig) };
    const merged = mergePresetConnectors(Array.isArray(normalized.source_connectors) ? normalized.source_connectors : []);
    return { ...normalized, source_connectors: merged.connectors };
  };

  const displayItems = useMemo(
    () => (itemQuery.trim() ? searchedItems : overview?.latest_items || []),
    [itemQuery, overview?.latest_items, searchedItems],
  );

  const remotePreviewItems = useMemo(() => remotePreview?.items || [], [remotePreview]);

  const activeRemoteItem = useMemo(
    () => remotePreviewItems.find((item) => item.id === activeRemoteItemId) || remotePreviewItems[0] || null,
    [activeRemoteItemId, remotePreviewItems],
  );

  const selectedRemoteItems = useMemo(
    () => remotePreviewItems.filter((item) => selectedRemoteIds.includes(item.id)),
    [remotePreviewItems, selectedRemoteIds],
  );

  const selectedRemoteTags = useMemo(
    () => normalizeStringArray(activeFetchConnector?.request_params?.tags ?? [], 12),
    [activeFetchConnector?.request_params?.tags],
  );

  const currentFeatureClues = useMemo(() => {
    const payload = sourceMode === "remote"
      ? (activeRemoteItem?.item || {})
      : (manualAnalysis?.item || {});
    const values = [
      firstNonEmptyText(payload["enterprise"], payload["party_name"], payload["importer"]),
      firstNonEmptyText(payload["commodity"], payload["goods_name"]),
      firstNonEmptyText(payload["hs_code"]),
      firstNonEmptyText(payload["origin"], payload["origin_country"], payload["customs_level1"]),
      firstNonEmptyText(payload["port"], payload["customs_level2"], payload["port_of_discharge"]),
      ...normalizeStringArray(payload["quick_tags"], 4),
    ].filter(Boolean);
    return Array.from(new Set(values)).slice(0, 8);
  }, [activeRemoteItem?.item, manualAnalysis?.item, sourceMode]);

  const buildWebhookGuide = (connector: CaseFindingConnector) => {
    const endpoint = `${runtimeOrigin || "<当前系统地址>"}${connector.endpoint || "/v1/case-finding/ingest"}`;
    const pushInterval = Math.max(1, Number(connector.interval_minutes || 15));
    const sharedToken = String(connector.shared_token || "").trim();
    const tokenLine = sharedToken
      ? `2. 请求头添加 x-casefinding-token: ${sharedToken}，并在请求体中保留 connector_token 字段。`
      : "2. 如需鉴权，请先在这里填写共享令牌；若留空，则无需额外请求头。";
    return [
      `请在案源数据库项目中新增一个定时任务或 AI 执行指令：每隔 ${pushInterval} 分钟，仅推送 1 条尚未发送的新案件到本系统。`,
      `1. 使用 HTTP POST 调用 ${endpoint}`,
      tokenLine,
      `3. 每次请求体使用以下 JSON 结构，source_id 固定为 ${connector.id}：`,
      JSON.stringify(
        {
          username,
          source_id: connector.id,
          connector_token: sharedToken || "<可选共享令牌>",
          item: {
            title: "案件标题",
            summary: "案件摘要",
            case_no: "案件编号",
            source_url: "https://source-system/cases/123",
            enterprise: "涉案企业",
            commodity: "涉案商品",
            hs_code: "12345678",
            origin: "原产地",
            port: "口岸",
            severity: 72,
          },
          analysis: {
            analysis_focus: "可选，外部系统已知的核查重点",
            analysis_targets: ["价格异常"],
            risk_signals: ["可选，风险信号"],
          },
        },
        null,
        2,
      ),
      "4. 本系统会在入库后自动按当前已连接的数据源字段与定义，生成以案找案目标、假设和任务。",
    ].join("\n");
  };

  const loadItemDetail = async (itemId: string) => {
    setSelectedItemId(itemId);
    setIsLoadingItemDetail(true);
    try {
      const response = await fetch(`${API_URLS.CASE_FINDING_ITEMS}/${encodeURIComponent(itemId)}?username=${encodeURIComponent(username)}`);
      const payload = await response.json().catch(() => ({}));
      if (!response.ok || payload?.success === false) {
        throw new Error(payload?.detail || payload?.message || "案件详情加载失败");
      }
      setSelectedItemDetail(payload.item || null);
    } catch (error) {
      setMessage(error instanceof Error ? error.message : "案件详情加载失败");
    } finally {
      setIsLoadingItemDetail(false);
    }
  };

  const loadOverview = async () => {
    setIsLoading(true);
    setMessage("");
    try {
      const response = await fetch(`${API_URLS.CASE_FINDING_OVERVIEW}?username=${encodeURIComponent(username)}`);
      const payload = await response.json().catch(() => ({}));
      if (!response.ok || payload?.success === false) {
        throw new Error(payload?.detail || payload?.message || "以案找案状态加载失败");
      }
      const normalized = { ...emptyConfig, ...(payload.config || {}) };
      const merged = mergePresetConnectors(Array.isArray(normalized.source_connectors) ? normalized.source_connectors : []);
      const nextConfig = { ...normalized, source_connectors: merged.connectors };
      setConfig(nextConfig);
      setOverview(payload.overview || null);
      if (merged.added) {
        setMessage("已自动补齐 Customs 连接器预设，可直接拉取案件数据");
        try {
          const persisted = await persistConfig(nextConfig);
          setConfig(persisted);
        } catch {
          // 配置落盘失败不阻断面板加载，用户可手动点击保存配置。
        }
      }
      const latestItemId = payload?.overview?.latest_items?.[0]?.id;
      const detailItemId = selectedItemId || latestItemId;
      if (detailItemId && !itemQuery.trim()) {
        void loadItemDetail(detailItemId);
      }
    } catch (error) {
      setMessage(error instanceof Error ? error.message : "以案找案状态加载失败");
    } finally {
      setIsLoading(false);
    }
  };

  useEffect(() => {
    if (typeof window !== "undefined") {
      setRuntimeOrigin(window.location.origin);
    }
  }, []);

  useEffect(() => {
    if (!remotePreviewItems.length) {
      setActiveRemoteItemId(null);
      return;
    }
    setActiveRemoteItemId((current) => (
      current && remotePreviewItems.some((item) => item.id === current)
        ? current
        : remotePreviewItems[0].id
    ));
  }, [remotePreviewItems]);

  useEffect(() => {
    void loadOverview();
  }, [reloadToken, username]);

  useEffect(() => {
    let cancelled = false;
    const loadImportedFingerprints = async () => {
      try {
        const response = await fetch(
          `${API_URLS.CASE_FINDING_ITEMS}?username=${encodeURIComponent(username)}&limit=500`,
        );
        if (!response.ok) return;
        const payload = await response.json().catch(() => ({}));
        if (cancelled) return;
        const items = Array.isArray(payload?.items) ? payload.items : [];
        const set = new Set<string>();
        for (const it of items) {
          const fp = caseFingerprint({
            case_no: it?.case_no,
            title: it?.title,
            publish_date: it?.publish_date,
            item: (it?.payload && typeof it.payload === "object") ? it.payload : null,
          });
          set.add(fp);
        }
        importedFingerprintsRef.current = set;
      } catch {
        // silently ignore: dedupe is best-effort
      }
    };
    void loadImportedFingerprints();
    return () => {
      cancelled = true;
    };
  }, [reloadToken, username]);

  useEffect(() => {
    const normalizedQuery = itemQuery.trim();
    if (!normalizedQuery) {
      setSearchedItems([]);
      setIsSearchingItems(false);
      return;
    }
    let cancelled = false;
    const timer = window.setTimeout(async () => {
      setIsSearchingItems(true);
      try {
        const response = await fetch(
          `${API_URLS.CASE_FINDING_ITEMS}?username=${encodeURIComponent(username)}&limit=20&q=${encodeURIComponent(normalizedQuery)}`,
        );
        const payload = await response.json().catch(() => ({}));
        if (!response.ok || payload?.success === false) {
          throw new Error(payload?.detail || payload?.message || "案件搜索失败");
        }
        if (!cancelled) {
          setSearchedItems(Array.isArray(payload?.items) ? payload.items : []);
        }
      } catch (error) {
        if (!cancelled) {
          setMessage(error instanceof Error ? error.message : "案件搜索失败");
        }
      } finally {
        if (!cancelled) {
          setIsSearchingItems(false);
        }
      }
    }, 260);
    return () => {
      cancelled = true;
      window.clearTimeout(timer);
    };
  }, [itemQuery, username]);

  const saveConfig = async () => {
    setIsSaving(true);
    setMessage("");
    try {
      const merged = mergePresetConnectors(config.source_connectors);
      const persisted = await persistConfig({ ...config, source_connectors: merged.connectors });
      setConfig(persisted);
      setMessage("以案找案配置已保存");
    } catch (error) {
      setMessage(error instanceof Error ? error.message : "配置保存失败");
    } finally {
      setIsSaving(false);
    }
  };

  const analyzeManualCase = async () => {
    const normalizedContent = manualCaseInput.trim();
    if (!normalizedContent) {
      setMessage("请先输入案件原文再提交");
      return;
    }
    if (normalizedContent.length > 10000) {
      setMessage("案件原文最多支持 10000 字");
      return;
    }

    setIsAnalyzingManualCase(true);
    setMessage("");
    try {
      const response = await fetch(API_URLS.CASE_FINDING_MANUAL_ANALYZE, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          username,
          content: normalizedContent,
          selected_database_sources: selectedDatabaseSources,
          model_provider: manualAnalyzeModelConfigs?.vector || undefined,
          role_providers: manualAnalyzeModelConfigs || undefined,
        }),
      });
      const payload = await response.json().catch(() => ({}));
      if (!response.ok || payload?.success === false) {
        throw new Error(payload?.detail || payload?.message || "案件内容解析失败");
      }
      const nextAnalysis = payload?.analysis && typeof payload.analysis === "object" ? payload.analysis as ManualCaseAnalysisResult : null;
      setManualAnalysis(nextAnalysis);
      setManualFeatureText(String(payload?.feature_text || nextAnalysis?.feature_text || ""));
      setIsManualCaseDialogOpen(false);
      setWorkflowStep("screening");
      setMessage(payload?.message || "案件内容已解析为案件要素及行为特征");
    } catch (error) {
      setMessage(error instanceof Error ? error.message : "案件内容解析失败");
    } finally {
      setIsAnalyzingManualCase(false);
    }
  };

  const ingestPayload = async () => {
    if (!manualAnalysis?.item) {
      setMessage("请先提交案件内容，生成案件要素及行为特征");
      return;
    }

    setIsIngesting(true);
    setMessage("");
    try {
      const response = await fetch(API_URLS.CASE_FINDING_INGEST, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          username,
          source_id: "manual-text",
          item: manualAnalysis.item,
          analysis: manualAnalysis,
          selected_database_sources: selectedDatabaseSources,
        }),
      });
      const payload = await response.json().catch(() => ({}));
      if (!response.ok || payload?.success === false) {
        throw new Error(payload?.detail || payload?.message || "案件线索入库失败");
      }
      setOverview(payload.overview || null);
      if (payload?.item_id) {
        void loadItemDetail(String(payload.item_id));
      }
      const similarityMatches = Array.isArray(payload?.similarity?.matches) ? payload.similarity.matches : [];
      const similaritySummary = similarityMatches
        .slice(0, 3)
        .map((item: Record<string, unknown>) => String(item.enterprise_name || "").trim())
        .filter(Boolean)
        .join("、");
      const docStoreStatus = String(payload?.document_store?.status || "").trim();
      const docStoreMessage = docStoreStatus === "stored" ? "已写入文档库" : "文档库未接通";
      const similarityMessage = similaritySummary ? `，优先比对企业：${similaritySummary}` : "";
      setMessage(`已入库，生成假设 ${payload.generated_hypotheses || 0} 条、任务 ${payload.generated_tasks || 0} 条，${docStoreMessage}${similarityMessage}`);
      const nextAnalysisPrompt = String(payload?.analysis_prompt || manualAnalysis.analysis_prompt || "").trim();
      if (nextAnalysisPrompt) {
        onApplyManualCaseAnalysis?.(nextAnalysisPrompt);
      }
      setWorkflowStep("analysis");
    } catch (error) {
      setMessage(error instanceof Error ? error.message : "案件线索入库失败");
    } finally {
      setIsIngesting(false);
    }
  };

  const previewRemoteCases = async (connectorOverride?: CaseFindingConnector | null) => {
    const connector = connectorOverride || activeFetchConnector;
    if (!connector) {
      setMessage("未找到可用的远端案件连接器");
      return;
    }

    setIsPreviewingRemote(true);
    setMessage("");
    try {
      const response = await fetch(`${API_URLS.CASE_FINDING_CONNECTORS}/${encodeURIComponent(connector.id)}/preview`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ username, connector }),
      });
      const payload = await response.json().catch(() => ({}));
      if (!response.ok || payload?.success === false) {
        throw new Error(payload?.detail || payload?.message || "远端案件预览失败");
      }
      if (payload?.connector && typeof payload.connector === "object") {
        updateConnector(connector.id, payload.connector as Partial<CaseFindingConnector>);
      }
      setRemotePreview({
        source: String(payload?.source || ""),
        schema_version: String(payload?.schema_version || ""),
        total: Number(payload?.total || 0),
        page: Number(payload?.page || 1),
        page_size: Number(payload?.page_size || 20),
        has_more: Boolean(payload?.has_more),
        next_page: Number(payload?.next_page || 0),
        query_fields: Array.isArray(payload?.query_fields) ? payload.query_fields : [],
        display_fields: Array.isArray(payload?.display_fields) ? payload.display_fields : [],
        available_tags: Array.isArray(payload?.available_tags) ? payload.available_tags : [],
        applied_filters: payload?.applied_filters && typeof payload.applied_filters === "object" ? payload.applied_filters : {},
        items: Array.isArray(payload?.items) ? payload.items as RemoteCasePreviewItem[] : [],
      });
      setSelectedRemoteIds([]);
      setRemoteImportProgress({ completed: 0, total: 0 });
      setWorkflowStep("screening");
      setMessage(`已获取 ${Array.isArray(payload?.items) ? payload.items.length : 0} 条远端案件，可继续筛选、查看全文或多选导入`);
    } catch (error) {
      setRemotePreview(null);
      setSelectedRemoteIds([]);
      setMessage(error instanceof Error ? error.message : "远端案件预览失败");
    } finally {
      setIsPreviewingRemote(false);
    }
  };

  const runConnector = async (connector: CaseFindingConnector) => {
    setRunningConnectorId(connector.id);
    setMessage("");

    const invokeRun = async () => {
      const response = await fetch(`${API_URLS.CASE_FINDING_CONNECTORS}/${encodeURIComponent(connector.id)}/run`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          username,
          selected_database_sources: selectedDatabaseSources,
        }),
      });
      const payload = await response.json().catch(() => ({}));
      if (!response.ok || payload?.success === false) {
        throw new Error(payload?.detail || payload?.message || "远端案件拉取失败");
      }
      return payload;
    };

    try {
      let payload: any;
      try {
        payload = await invokeRun();
      } catch (error) {
        const messageText = error instanceof Error ? error.message : "远端案件拉取失败";
        if (messageText.includes("连接器") && messageText.includes("不存在")) {
          const merged = mergePresetConnectors(config.source_connectors);
          const persisted = await persistConfig({ ...config, source_connectors: merged.connectors });
          setConfig(persisted);
          payload = await invokeRun();
        } else {
          throw error;
        }
      }

      if (payload?.connector && typeof payload.connector === "object") {
        updateConnector(connector.id, payload.connector as Partial<CaseFindingConnector>);
      }
      setOverview(payload.overview || null);
      if (Array.isArray(payload?.item_ids) && payload.item_ids[0]) {
        void loadItemDetail(String(payload.item_ids[0]));
      }
      setWorkflowStep("analysis");
      setMessage(`已从远端拉取 ${payload.ingested_count || 0} 条案件，新增假设 ${payload.generated_hypotheses || 0} 条、任务 ${payload.generated_tasks || 0} 条`);
    } catch (error) {
      setMessage(error instanceof Error ? error.message : "远端案件拉取失败");
    } finally {
      setRunningConnectorId(null);
    }
  };

  const copyConnectorGuide = async (connector: CaseFindingConnector) => {
    try {
      await navigator.clipboard.writeText(buildWebhookGuide(connector));
      setCopiedConnectorId(connector.id);
      setMessage("外部项目推送说明已复制");
      window.setTimeout(() => setCopiedConnectorId((current) => (current === connector.id ? null : current)), 1500);
    } catch {
      setMessage("复制失败，请手动复制说明文本");
    }
  };

  const updateConnector = (connectorId: string, patch: Partial<CaseFindingConnector>) => {
    setConfig((prev) => ({
      ...prev,
      source_connectors: prev.source_connectors.map((connector) =>
        connector.id === connectorId ? { ...connector, ...patch } : connector,
      ),
    }));
  };

  const updateConnectorRequestParam = (connectorId: string, key: string, value: string | number | boolean | string[]) => {
    setConfig((prev) => ({
      ...prev,
      source_connectors: prev.source_connectors.map((connector) => {
        if (connector.id !== connectorId) return connector;
        const currentParams = (connector.request_params && typeof connector.request_params === "object")
          ? connector.request_params
          : {};
        const nextParams: Record<string, string | number | boolean | string[]> = { ...currentParams };
        if (value === "" || value == null) {
          delete nextParams[key];
        } else {
          nextParams[key] = value;
        }
        return { ...connector, request_params: nextParams };
      }),
    }));
  };

  const setFetchConnectorRequestParam = (key: string, value: string | number | boolean | string[]) => {
    if (!activeFetchConnector) return;
    updateConnectorRequestParam(activeFetchConnector.id, key, value);
  };

  const toggleRemoteSelection = (itemId: string, forceChecked?: boolean) => {
    setSelectedRemoteIds((prev) => {
      const exists = prev.includes(itemId);
      const shouldSelect = typeof forceChecked === "boolean" ? forceChecked : !exists;
      if (shouldSelect) {
        return exists ? prev : [...prev, itemId];
      }
      return prev.filter((value) => value !== itemId);
    });
    setWorkflowStep("ingest");
  };

  const toggleSelectAllRemoteCases = () => {
    if (!remotePreviewItems.length) return;
    if (selectedRemoteIds.length === remotePreviewItems.length) {
      setSelectedRemoteIds([]);
      return;
    }
    setSelectedRemoteIds(remotePreviewItems.map((item) => item.id));
    setWorkflowStep("ingest");
  };

  const openCaseReader = (payload: CaseReaderState) => {
    setReaderCase(payload);
    setIsReaderDialogOpen(true);
  };

  const applyRemoteCaseAsSource = (item: RemoteCasePreviewItem) => {
    if (!onApplyManualCaseAnalysis) {
      setMessage("当前入口未挂载下游回调，暂无法推送案件文本");
      return;
    }
    onApplyManualCaseAnalysis(buildPreviewCaseSourcePrompt(item));
    setMessage("已将远端案件作为案情输入推送到下一环节");
  };

  const importRemoteCases = async (items: RemoteCasePreviewItem[]) => {
    if (!items.length) {
      setMessage("请先勾选至少 1 条远端案件");
      return;
    }

    const seenThisRound = new Set<string>();
    const duplicates: RemoteCasePreviewItem[] = [];
    const itemsToImport: RemoteCasePreviewItem[] = [];
    for (const item of items) {
      const fp = caseFingerprint(item);
      if (importedFingerprintsRef.current.has(fp) || seenThisRound.has(fp)) {
        duplicates.push(item);
        continue;
      }
      seenThisRound.add(fp);
      itemsToImport.push(item);
    }

    if (!itemsToImport.length) {
      const tip = duplicates.length === 1
        ? `该案《${duplicates[0].title}》已在本地池中，已跳过重复导入。`
        : `所选 ${items.length} 条案件均已在本地池中，已跳过重复导入。`;
      setMessage(tip);
      return;
    }
    if (duplicates.length) {
      setMessage(`检测到 ${duplicates.length} 条重复案件，已自动跳过，仅导入剩余 ${itemsToImport.length} 条。`);
    }

    setIsImportingRemoteCases(true);
    setRemoteImportProgress({ completed: 0, total: itemsToImport.length });

    let importedCount = 0;
    let failedCount = 0;
    let generatedHypotheses = 0;
    let generatedTasks = 0;
    let lastImportedItemId = "";

    try {
      for (let index = 0; index < itemsToImport.length; index += 1) {
        const item = itemsToImport[index];
        try {
          const response = await fetch(API_URLS.CASE_FINDING_INGEST, {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({
              username,
              source_id: activeFetchConnector?.id || item.source_id || "remote-preview",
              item: item.item,
              analysis: item.analysis,
              selected_database_sources: selectedDatabaseSources,
            }),
          });
          const payload = await response.json().catch(() => ({}));
          if (!response.ok || payload?.success === false) {
            throw new Error(payload?.detail || payload?.message || `案件导入失败：${item.title}`);
          }
          importedCount += 1;
          generatedHypotheses += Number(payload?.generated_hypotheses || 0);
          generatedTasks += Number(payload?.generated_tasks || 0);
          lastImportedItemId = String(payload?.item_id || lastImportedItemId);
          importedFingerprintsRef.current.add(caseFingerprint(item));
        } catch {
          failedCount += 1;
        } finally {
          setRemoteImportProgress({ completed: index + 1, total: itemsToImport.length });
        }
      }

      await loadOverview();
      if (lastImportedItemId) {
        void loadItemDetail(lastImportedItemId);
      }
      setWorkflowStep("analysis");
      const skipNote = duplicates.length ? `（跳过 ${duplicates.length} 条重复）` : "";
      setMessage(`已导入 ${importedCount} 条案件${skipNote}，失败 ${failedCount} 条，新增假设 ${generatedHypotheses} 条、任务 ${generatedTasks} 条`);
    } finally {
      setIsImportingRemoteCases(false);
    }
  };

  const detailSourceContext = selectedItemDetail?.source_meta?.source_context || selectedItemDetail?.analysis?.source_context;
  const detailSimilarityMatches = Array.isArray(selectedItemDetail?.similarity?.matches) ? selectedItemDetail?.similarity?.matches : [];
  const selectedEntities = selectedItemDetail?.entities || selectedItemDetail?.analysis?.entities || {};
  const selectedPayload = selectedItemDetail?.payload && typeof selectedItemDetail.payload === "object" ? selectedItemDetail.payload : {};
  const detailCaseNo = firstNonEmptyText(selectedItemDetail?.case_no, selectedPayload["case_no"], selectedPayload["case_id"]);
  const detailCaseType = firstNonEmptyText(selectedItemDetail?.case_type, selectedPayload["case_type"]);
  const detailCaseNature = firstNonEmptyText(selectedItemDetail?.case_nature, selectedPayload["case_nature"]);
  const detailCustomsLevel1 = firstNonEmptyText(selectedItemDetail?.customs_level1, selectedPayload["customs_level1"]);
  const detailCustomsLevel2 = firstNonEmptyText(selectedItemDetail?.customs_level2, selectedPayload["customs_level2"]);
  const detailPublishDate = firstNonEmptyText(selectedItemDetail?.publish_date, selectedPayload["publish_date"], selectedPayload["published_at"]);
  const detailQuickTags = normalizeStringArray(selectedPayload["quick_tags"] ?? selectedItemDetail?.quick_tags, 12);
  const detailAttachmentUrls = normalizeStringArray(selectedPayload["attachment_urls"], 12);
  const detailAttachmentCount = Math.max(
    0,
    Number(selectedPayload["attachment_count"] ?? selectedItemDetail?.attachment_count ?? detailAttachmentUrls.length) || 0,
  );
  const detailSourceUrl = firstNonEmptyText(selectedItemDetail?.source_url, selectedPayload["source_url"]);
  const detailContent = firstNonEmptyText(
    selectedPayload["content"],
    selectedPayload["raw_text"],
    selectedPayload["illegal_fact"],
    selectedItemDetail?.summary,
  );
  const workflowIndex = Math.max(0, WORKFLOW_STEPS.findIndex((step) => step.id === workflowStep));

  const applySelectedCaseAsSource = () => {
    if (!selectedItemDetail) {
      setMessage("请先选择案件后再推送到下一环节");
      return;
    }
    if (!onApplyManualCaseAnalysis) {
      setMessage("当前入口未挂载下游回调，暂无法推送案件文本");
      return;
    }
    const prompt = buildCaseSourcePrompt(selectedItemDetail);
    onApplyManualCaseAnalysis(prompt);
    setMessage("已将选中案件作为文本来源推送到下一环节");
  };

  return (
    <div className="flex h-full min-h-0 flex-col overflow-hidden">
      <div className="shrink-0 px-1 pb-4">
        <div className="overflow-hidden rounded-[28px] border border-slate-200 bg-[radial-gradient(circle_at_top_left,_rgba(8,145,178,0.18),_transparent_34%),radial-gradient(circle_at_top_right,_rgba(245,158,11,0.14),_transparent_28%),linear-gradient(135deg,#ffffff_0%,#f8fafc_48%,#ecfeff_100%)] dark:border-slate-800 dark:bg-[radial-gradient(circle_at_top_left,_rgba(6,182,212,0.22),_transparent_32%),radial-gradient(circle_at_top_right,_rgba(245,158,11,0.12),_transparent_24%),linear-gradient(135deg,#020617_0%,#0f172a_48%,#082f49_100%)]">
          <div className="p-4 sm:p-5">
            <div className="flex flex-col gap-4 xl:flex-row xl:items-start xl:justify-between">
              <div className="max-w-4xl min-w-0 flex-1">
                <div className="flex items-center gap-2 text-xs font-semibold uppercase tracking-[0.28em] text-cyan-700 dark:text-cyan-300">
                  <Workflow className="h-4 w-4" />
                  飓风行动
                </div>
                <div className="mt-3 flex items-center gap-2">
                  <div className="text-2xl font-semibold leading-tight text-slate-900 dark:text-slate-50 sm:text-3xl">
                    筛案、读案、识案、破案
                  </div>
                  <HintTooltip content="可从远端案件池按标签和字段筛选案件，也可人工录入案情。可单条、批量导入后自动形成面向数据库的核查目标、相似企业候选、待验证假设与任务队列。" />
                </div>
              </div>
              <div className="w-full xl:max-w-[560px] space-y-3">
                <div className="flex flex-wrap justify-end gap-2">
                  <Button variant="outline" size="sm" onClick={loadOverview} disabled={isLoading}>
                    {isLoading ? <Loader2 className="mr-2 h-3.5 w-3.5 animate-spin" /> : <RefreshCw className="mr-2 h-3.5 w-3.5" />}
                    刷新
                  </Button>
                  <Button size="sm" onClick={saveConfig} disabled={isSaving}>
                    {isSaving ? <Loader2 className="mr-2 h-3.5 w-3.5 animate-spin" /> : <Save className="mr-2 h-3.5 w-3.5" />}
                    保存设置
                  </Button>
                </div>
                <div className="grid grid-cols-2 gap-2 xl:grid-cols-4">
                  <div className="rounded-2xl border border-white/70 bg-white/80 px-3 py-2.5 shadow-sm backdrop-blur dark:border-slate-800/80 dark:bg-slate-950/60">
                    <div className="flex items-center gap-1.5 text-[10px] font-medium uppercase tracking-[0.14em] text-slate-500 dark:text-slate-400">
                      <Inbox className="h-3.5 w-3.5 text-cyan-600" />
                      本地案件
                    </div>
                    <div className="mt-1.5 flex items-baseline justify-between gap-2">
                      <span className="text-xl font-semibold leading-none text-slate-900 dark:text-slate-50">{overview?.items || 0}</span>
                      <span className="text-[10px] text-slate-500 dark:text-slate-400">已入池</span>
                    </div>
                  </div>
                  <div className="rounded-2xl border border-white/70 bg-white/80 px-3 py-2.5 shadow-sm backdrop-blur dark:border-slate-800/80 dark:bg-slate-950/60">
                    <div className="flex items-center gap-1.5 text-[10px] font-medium uppercase tracking-[0.14em] text-slate-500 dark:text-slate-400">
                      <Workflow className="h-3.5 w-3.5 text-cyan-600" />
                      待验证假设
                    </div>
                    <div className="mt-1.5 flex items-baseline justify-between gap-2">
                      <span className="text-xl font-semibold leading-none text-slate-900 dark:text-slate-50">{overview?.hypotheses || 0}</span>
                      <span className="text-[10px] text-slate-500 dark:text-slate-400">待核查</span>
                    </div>
                  </div>
                  <div className="rounded-2xl border border-white/70 bg-white/80 px-3 py-2.5 shadow-sm backdrop-blur dark:border-slate-800/80 dark:bg-slate-950/60">
                    <div className="flex items-center gap-1.5 text-[10px] font-medium uppercase tracking-[0.14em] text-slate-500 dark:text-slate-400">
                      <ListChecks className="h-3.5 w-3.5 text-cyan-600" />
                      队列任务
                    </div>
                    <div className="mt-1.5 flex items-baseline justify-between gap-2">
                      <span className="text-xl font-semibold leading-none text-slate-900 dark:text-slate-50">{overview?.queued_tasks || 0}</span>
                      <span className="text-[10px] text-slate-500 dark:text-slate-400">已排队</span>
                    </div>
                  </div>
                  <div className="rounded-2xl border border-white/70 bg-white/80 px-3 py-2.5 shadow-sm backdrop-blur dark:border-slate-800/80 dark:bg-slate-950/60">
                    <div className="flex items-center gap-1.5 text-[10px] font-medium uppercase tracking-[0.14em] text-slate-500 dark:text-slate-400">
                      <Settings2 className="h-3.5 w-3.5 text-cyan-600" />
                      已启用来源
                    </div>
                    <div className="mt-1.5 flex items-baseline justify-between gap-2">
                      <span className="text-xl font-semibold leading-none text-slate-900 dark:text-slate-50">{enabledConnectorCount}</span>
                      <span className="text-[10px] text-slate-500 dark:text-slate-400">当前接入</span>
                    </div>
                  </div>
                </div>
              </div>
            </div>

            {message ? (
              <div className="mt-4 rounded-2xl border border-cyan-200 bg-cyan-50/90 px-4 py-3 text-xs leading-6 text-cyan-800 dark:border-cyan-900 dark:bg-cyan-950/40 dark:text-cyan-200">
                {message}
              </div>
            ) : null}

            <div className="mt-5 grid grid-cols-2 gap-2 sm:grid-cols-4">
              {WORKFLOW_STEPS.map((step, index) => {
                const isActive = workflowStep === step.id;
                const isDone = index < workflowIndex;
                const palette = [
                  { idle: "border-sky-200 bg-sky-50/70 hover:bg-sky-50", active: "border-sky-400 bg-sky-100 shadow-sm ring-1 ring-sky-300", done: "border-sky-300 bg-sky-50", numIdle: "border-sky-200 bg-white text-sky-700", numActive: "border-sky-400 bg-white text-sky-700", text: "text-sky-900" },
                  { idle: "border-amber-200 bg-amber-50/70 hover:bg-amber-50", active: "border-amber-400 bg-amber-100 shadow-sm ring-1 ring-amber-300", done: "border-amber-300 bg-amber-50", numIdle: "border-amber-200 bg-white text-amber-700", numActive: "border-amber-400 bg-white text-amber-700", text: "text-amber-900" },
                  { idle: "border-emerald-200 bg-emerald-50/70 hover:bg-emerald-50", active: "border-emerald-400 bg-emerald-100 shadow-sm ring-1 ring-emerald-300", done: "border-emerald-300 bg-emerald-50", numIdle: "border-emerald-200 bg-white text-emerald-700", numActive: "border-emerald-400 bg-white text-emerald-700", text: "text-emerald-900" },
                  { idle: "border-violet-200 bg-violet-50/70 hover:bg-violet-50", active: "border-violet-400 bg-violet-100 shadow-sm ring-1 ring-violet-300", done: "border-violet-300 bg-violet-50", numIdle: "border-violet-200 bg-white text-violet-700", numActive: "border-violet-400 bg-white text-violet-700", text: "text-violet-900" },
                ][index] || { idle: "", active: "", done: "", numIdle: "", numActive: "", text: "" };
                const cardClass = isActive ? palette.active : isDone ? palette.done : palette.idle;
                const numClass = isActive ? palette.numActive : isDone ? palette.numActive : palette.numIdle;
                return (
                  <button
                    key={step.id}
                    type="button"
                    onClick={() => setWorkflowStep(step.id)}
                    title={step.hint}
                    aria-label={`${step.title}，${step.hint}`}
                    className={`rounded-xl border px-3 py-2.5 text-left transition ${cardClass}`}
                  >
                    <div className="flex items-center gap-2.5">
                      <div className={`flex h-7 w-7 shrink-0 items-center justify-center rounded-full border text-[11px] font-semibold ${numClass}`}>
                        {isDone ? <CheckCircle2 className="h-3.5 w-3.5" /> : String(index + 1).padStart(2, "0")}
                      </div>
                      <div className="min-w-0 flex-1">
                        <div className={`truncate text-sm font-semibold ${palette.text}`}>{step.title}</div>
                      </div>
                      {isActive ? (
                        <span className="shrink-0 rounded-full bg-white/80 px-1.5 py-0.5 text-[10px] font-medium text-slate-700">当前</span>
                      ) : null}
                    </div>
                  </button>
                );
              })}
            </div>
          </div>
        </div>
      </div>

      <Dialog open={isManualCaseDialogOpen} onOpenChange={setIsManualCaseDialogOpen}>
        <DialogContent className="max-w-3xl">
          <DialogHeader>
            <DialogTitle>人工录入案情</DialogTitle>
            <DialogDescription>
              请输入或粘贴案件原文，最长支持 10000 字。系统会抽取案件要素、行为特征、风险信号与建议分析方向，随后进入下一步落地核查。
            </DialogDescription>
          </DialogHeader>
          <div className="space-y-3">
            <Textarea
              value={manualCaseInput}
              onChange={(event) => setManualCaseInput(event.target.value.slice(0, 10000))}
              className="min-h-[320px] text-sm leading-6"
              placeholder="请输入案件原文，例如案件描述、查发线索、举报材料或历史案情摘要。"
            />
            <div className="flex items-center justify-between text-xs text-slate-500 dark:text-slate-400">
              <span>支持清空后重新填写，再次提交会覆盖当前案件要素及行为特征。</span>
              <span>{manualCaseInput.length}/10000</span>
            </div>
          </div>
          <DialogFooter className="gap-2 sm:justify-between">
            <Button variant="outline" onClick={() => setManualCaseInput("")}>清空重填</Button>
            <div className="flex items-center gap-2">
              <Button variant="outline" onClick={() => setIsManualCaseDialogOpen(false)} disabled={isAnalyzingManualCase}>取消</Button>
              <Button onClick={analyzeManualCase} disabled={isAnalyzingManualCase || manualCaseInput.trim().length === 0}>
                {isAnalyzingManualCase ? <Loader2 className="mr-2 h-4 w-4 animate-spin" /> : <Send className="mr-2 h-4 w-4" />}
                提交解析
              </Button>
            </div>
          </DialogFooter>
        </DialogContent>
      </Dialog>

      <Dialog open={isReaderDialogOpen} onOpenChange={setIsReaderDialogOpen}>
        <DialogContent
          className="flex flex-col overflow-hidden p-6"
          style={{ width: "66vw", height: "66vh", maxWidth: "none" }}
        >
          <DialogHeader className="shrink-0 pr-8">
            <DialogTitle>{readerCase?.title || "案件全文"}</DialogTitle>
            <DialogDescription>{readerCase?.summary || "可在此完整阅读案情，再决定是否导入或推送到下一环节。"}</DialogDescription>
          </DialogHeader>
          <div className="flex min-h-0 flex-1 flex-col gap-3 overflow-hidden">
            {readerCase?.tags?.length ? (
              <div className="flex flex-wrap gap-2">
                {readerCase.tags.map((tag) => (
                  <Badge key={tag} variant="outline">{tag}</Badge>
                ))}
              </div>
            ) : null}
            <div className="min-h-0 flex-1 overflow-y-auto rounded-2xl border border-slate-200 bg-white px-4 py-3 text-sm leading-7 text-slate-700 whitespace-pre-wrap dark:border-slate-800 dark:bg-gray-950 dark:text-slate-200">
              {readerCase?.content || "暂无可读取的正文。"}
            </div>
            {readerCase?.sourceUrl ? (
              <div className="flex shrink-0 justify-end">
                <Button variant="outline" size="sm" asChild>
                  <a href={readerCase.sourceUrl} target="_blank" rel="noreferrer">
                    <ExternalLink className="mr-2 h-3.5 w-3.5" />
                    查看原始来源
                  </a>
                </Button>
              </div>
            ) : null}
          </div>
        </DialogContent>
      </Dialog>

      <div className="min-h-0 flex-1 overflow-y-auto pb-4 pr-1">
        <div className="space-y-4">
          <section className="space-y-4">
            {workflowStep === "source" ? (
            <div className="rounded-2xl border border-cyan-300 bg-cyan-50/40 p-4 shadow-sm dark:border-cyan-800 dark:bg-cyan-950/20">
              <div className="flex items-start justify-between gap-3">
                <div>
                  <div className="flex items-center gap-3 text-sm font-semibold text-slate-900 dark:text-slate-100">
                    <span className="flex h-9 w-9 items-center justify-center rounded-full border border-cyan-200 bg-cyan-50 text-xs font-semibold text-cyan-700 dark:border-cyan-800 dark:bg-cyan-950/40 dark:text-cyan-300">01</span>
                    案源入口
                    <HintTooltip content="先确定进入远端案件池还是人工录案渠道。切换后，下方内容会按渠道完全重排。" />
                  </div>
                </div>
                <Badge variant="outline">{sourceMode === "remote" ? "远端渠道" : "人工渠道"}</Badge>
              </div>

              <div className="mt-4 grid gap-3 sm:grid-cols-2">
                <button
                  type="button"
                  onClick={() => {
                    setSourceMode("remote");
                    setWorkflowStep("source");
                  }}
                  title="按标签、字段、海关和案件类别筛选远端案件。"
                  className={`rounded-2xl border px-4 py-3 text-left transition ${sourceMode === "remote" ? "border-cyan-300 bg-white shadow-sm dark:border-cyan-800 dark:bg-slate-950/70" : "border-slate-200 bg-white/75 dark:border-slate-800 dark:bg-slate-950/40"}`}
                >
                  <div className="flex items-center gap-2 text-sm font-semibold text-slate-900 dark:text-slate-100">
                    <CalendarClock className="h-4 w-4 text-cyan-600" />
                    远端案件池
                  </div>
                </button>
                <button
                  type="button"
                  onClick={() => {
                    setSourceMode("manual");
                    setWorkflowStep("source");
                  }}
                  title="手动粘贴案情原文，生成结构化线索并继续推进。"
                  className={`rounded-2xl border px-4 py-3 text-left transition ${sourceMode === "manual" ? "border-cyan-300 bg-white shadow-sm dark:border-cyan-800 dark:bg-slate-950/70" : "border-slate-200 bg-white/75 dark:border-slate-800 dark:bg-slate-950/40"}`}
                >
                  <div className="flex items-center gap-2 text-sm font-semibold text-slate-900 dark:text-slate-100">
                    <PenSquare className="h-4 w-4 text-cyan-600" />
                    人工录入案情
                  </div>
                </button>
              </div>

              <div className="mt-4 grid gap-4 lg:grid-cols-[minmax(0,1.15fr)_minmax(0,0.85fr)]">
                <div className="rounded-2xl border border-slate-200 bg-slate-50/80 p-4 dark:border-slate-800 dark:bg-slate-900/50">
                  {sourceMode === "remote" ? (
                    activeFetchConnector ? (
                      <div className="space-y-4">
                        <div>
                          <Label className="text-xs">案件接口地址</Label>
                          <Input
                            className="mt-1 h-9"
                            value={activeFetchConnector.url || ""}
                            onChange={(event) => updateConnector(activeFetchConnector.id, { url: event.target.value })}
                            placeholder="http://localhost:8012/api/integration/deepanalyze/cases"
                          />
                        </div>
                        <div className="grid gap-3 sm:grid-cols-2">
                          <div>
                            <Label className="text-xs">关键词</Label>
                            <Input
                              className="mt-1 h-9"
                              value={String(activeFetchConnector.request_params?.query || "")}
                              onChange={(event) => setFetchConnectorRequestParam("query", event.target.value)}
                              placeholder="标题、案件号、正文关键词"
                            />
                          </div>
                          <div>
                            <Label className="text-xs">直属海关</Label>
                            <Input
                              className="mt-1 h-9"
                              value={String(activeFetchConnector.request_params?.customs_level1 || "")}
                              onChange={(event) => setFetchConnectorRequestParam("customs_level1", event.target.value)}
                              placeholder="例如：广州海关"
                            />
                          </div>
                          <div>
                            <Label className="text-xs">案件类别</Label>
                            <Input
                              className="mt-1 h-9"
                              value={String(activeFetchConnector.request_params?.case_type || "")}
                              onChange={(event) => setFetchConnectorRequestParam("case_type", event.target.value)}
                              placeholder="案件类别"
                            />
                          </div>
                          <div>
                            <Label className="text-xs">案件性质</Label>
                            <Input
                              className="mt-1 h-9"
                              value={String(activeFetchConnector.request_params?.case_nature || "")}
                              onChange={(event) => setFetchConnectorRequestParam("case_nature", event.target.value)}
                              placeholder="案件性质"
                            />
                          </div>
                          <div>
                            <Label className="text-xs">标签筛选</Label>
                            <Input
                              className="mt-1 h-9"
                              value={selectedRemoteTags.join(",")}
                              onChange={(event) => setFetchConnectorRequestParam("tags", event.target.value)}
                              placeholder="如 has_attachment,price_risk"
                            />
                          </div>
                          <div>
                            <Label className="text-xs">每页条数</Label>
                            <Input
                              className="mt-1 h-9"
                              type="number"
                              min={1}
                              max={200}
                              value={String(activeFetchConnector.request_params?.page_size || 20)}
                              onChange={(event) => setFetchConnectorRequestParam("page_size", Math.min(200, Math.max(1, Number(event.target.value || 20))))}
                            />
                          </div>
                          <div>
                            <Label className="text-xs">页码</Label>
                            <Input
                              className="mt-1 h-9"
                              type="number"
                              min={1}
                              value={String(activeFetchConnector.request_params?.page || remotePreview?.page || 1)}
                              onChange={(event) => setFetchConnectorRequestParam("page", Math.max(1, Number(event.target.value || 1)))}
                            />
                          </div>
                          <div>
                            <Label className="text-xs">正文模式</Label>
                            <Select
                              value={String(activeFetchConnector.request_params?.include_raw_text ?? 1)}
                              onValueChange={(value) => setFetchConnectorRequestParam("include_raw_text", value)}
                            >
                              <SelectTrigger className="mt-1 h-9"><SelectValue /></SelectTrigger>
                              <SelectContent>
                                <SelectItem value="1">返回正文全文</SelectItem>
                                <SelectItem value="0">仅返回摘要</SelectItem>
                              </SelectContent>
                            </Select>
                          </div>
                        </div>

                        {remotePreview?.available_tags?.length ? (
                          <div>
                            <div className="mb-2 flex items-center gap-2 text-xs font-medium text-slate-600 dark:text-slate-300">
                              <Filter className="h-3.5 w-3.5 text-cyan-600" />
                              当前结果内可点选标签
                            </div>
                            <div className="flex flex-wrap gap-2">
                              {remotePreview.available_tags.map((tag) => {
                                const isActive = selectedRemoteTags.includes(tag);
                                const nextTags = isActive
                                  ? selectedRemoteTags.filter((value) => value !== tag)
                                  : [...selectedRemoteTags, tag];
                                return (
                                  <button
                                    key={tag}
                                    type="button"
                                    onClick={() => setFetchConnectorRequestParam("tags", nextTags)}
                                    className={`rounded-full border px-3 py-1 text-[11px] transition ${isActive ? "border-cyan-300 bg-cyan-50 text-cyan-700 dark:border-cyan-800 dark:bg-cyan-950/40 dark:text-cyan-200" : "border-slate-200 bg-white text-slate-600 dark:border-slate-700 dark:bg-slate-950 dark:text-slate-300"}`}
                                  >
                                    {tag}
                                  </button>
                                );
                              })}
                            </div>
                          </div>
                        ) : null}

                        {(remotePreview?.query_fields?.length || remotePreview?.display_fields?.length || activeFetchConnector.query_fields?.length || activeFetchConnector.display_fields?.length) ? (
                          <div className="rounded-2xl border border-slate-200 bg-white px-4 py-3 text-xs leading-6 text-slate-600 dark:border-slate-800 dark:bg-slate-950 dark:text-slate-300">
                            <div>推荐查询字段：{(remotePreview?.query_fields || activeFetchConnector.query_fields || []).join("、") || "-"}</div>
                            <div className="mt-1">推荐展示字段：{(remotePreview?.display_fields || activeFetchConnector.display_fields || []).join("、") || "-"}</div>
                          </div>
                        ) : null}

                        <div className="flex flex-wrap gap-2">
                          <Button onClick={() => void previewRemoteCases()} disabled={isPreviewingRemote || !activeFetchConnector.url?.trim()}>
                            {isPreviewingRemote ? <Loader2 className="mr-2 h-3.5 w-3.5 animate-spin" /> : <Search className="mr-2 h-3.5 w-3.5" />}
                            查询案件
                          </Button>
                          <Button variant="outline" onClick={() => void runConnector(activeFetchConnector)} disabled={runningConnectorId === activeFetchConnector.id || !activeFetchConnector.url?.trim()}>
                            {runningConnectorId === activeFetchConnector.id ? <Loader2 className="mr-2 h-3.5 w-3.5 animate-spin" /> : <PlayCircle className="mr-2 h-3.5 w-3.5" />}
                            按配置直接拉取
                          </Button>
                          <Button variant="outline" onClick={saveConfig} disabled={isSaving}>
                            <Save className="mr-2 h-3.5 w-3.5" />
                            保存筛选
                          </Button>
                        </div>

                        {remotePreview ? (
                          <div className="flex flex-wrap items-center justify-between gap-2 rounded-2xl border border-slate-200 bg-white px-4 py-3 text-xs text-slate-600 dark:border-slate-800 dark:bg-slate-950 dark:text-slate-300">
                            <div>
                              当前第 {remotePreview.page} 页，共 {remotePreview.total} 条，源 {remotePreview.source || activeFetchConnector.name}
                            </div>
                            <div className="flex gap-2">
                              <Button
                                variant="outline"
                                size="sm"
                                onClick={() => {
                                  const nextPage = Math.max(1, Number(remotePreview.page || 1) - 1);
                                  const nextConnector = {
                                    ...activeFetchConnector,
                                    request_params: {
                                      ...(activeFetchConnector.request_params || {}),
                                      page: nextPage,
                                    },
                                  };
                                  updateConnector(activeFetchConnector.id, { request_params: nextConnector.request_params });
                                  void previewRemoteCases(nextConnector);
                                }}
                                disabled={isPreviewingRemote || Number(remotePreview.page || 1) <= 1}
                              >
                                上一页
                              </Button>
                              <Button
                                variant="outline"
                                size="sm"
                                onClick={() => {
                                  const nextPage = Math.max(1, Number(remotePreview.next_page || Number(remotePreview.page || 1) + 1));
                                  const nextConnector = {
                                    ...activeFetchConnector,
                                    request_params: {
                                      ...(activeFetchConnector.request_params || {}),
                                      page: nextPage,
                                    },
                                  };
                                  updateConnector(activeFetchConnector.id, { request_params: nextConnector.request_params });
                                  void previewRemoteCases(nextConnector);
                                }}
                                disabled={isPreviewingRemote || !remotePreview.has_more}
                              >
                                下一页
                              </Button>
                            </div>
                          </div>
                        ) : null}
                      </div>
                    ) : (
                      <div className="rounded-2xl border border-dashed border-slate-300 p-6 text-sm text-slate-500 dark:border-slate-700 dark:text-slate-400">
                        暂未找到可用的拉取型连接器，请先保存或刷新配置。
                      </div>
                    )
                  ) : (
                    <div className="space-y-4">
                      <div className="rounded-2xl border border-slate-200 bg-white p-4 dark:border-slate-800 dark:bg-slate-950">
                        <div className="flex items-start justify-between gap-3">
                          <div>
                            <div className="flex items-center gap-2 text-sm font-medium text-slate-900 dark:text-slate-100">
                              案情录入台
                              <HintTooltip content="把举报材料、查发纪要、行政处罚案情或历史案件摘要粘贴进去，再进入下一步做结构化提炼。" />
                            </div>
                          </div>
                          <Button variant="outline" size="sm" onClick={() => setIsManualCaseDialogOpen(true)}>
                            <PenSquare className="mr-2 h-3.5 w-3.5" />
                            {manualCaseInput.trim() ? "编辑案情" : "录入案情"}
                          </Button>
                        </div>
                        <div className="mt-3 rounded-2xl border border-slate-200 bg-slate-50 px-4 py-3 text-xs leading-6 text-slate-600 dark:border-slate-800 dark:bg-slate-900 dark:text-slate-300 whitespace-pre-wrap">
                          {manualCaseInput.trim()
                            ? `${manualCaseInput.slice(0, 640)}${manualCaseInput.length > 640 ? "\n\n..." : ""}`
                            : "尚未录入案件原文。点击上方按钮后可粘贴全文并进入结构化解析。"}
                        </div>
                        <div className="mt-4 flex flex-wrap gap-2">
                          <Button onClick={analyzeManualCase} disabled={isAnalyzingManualCase || manualCaseInput.trim().length === 0}>
                            {isAnalyzingManualCase ? <Loader2 className="mr-2 h-3.5 w-3.5 animate-spin" /> : <Send className="mr-2 h-3.5 w-3.5" />}
                            提交解析
                          </Button>
                          <Button variant="outline" onClick={() => setIsManualCaseDialogOpen(true)}>
                            继续编辑
                          </Button>
                        </div>
                      </div>

                      <div className="rounded-2xl border border-slate-200 bg-white p-4 dark:border-slate-800 dark:bg-slate-950">
                        <div className="flex items-center gap-2 text-sm font-medium text-slate-900 dark:text-slate-100">
                          <Target className="h-4 w-4 text-cyan-600" />
                          解析结果预告
                        </div>
                        <div className="mt-3 text-xs leading-6 text-slate-600 dark:text-slate-300">
                          {manualAnalysis?.analysis_targets?.length
                            ? `建议优先方向：${manualAnalysis.analysis_targets.join("、")}`
                            : `当前已连接 ${selectedDatabaseSources.length || 0} 个业务数据源；提交解析后，这里会出现可落地的核查方向与数据字段依据。`}
                        </div>
                      </div>
                    </div>
                  )}
                </div>

                <div className="space-y-4">
                  <div className="rounded-2xl border border-slate-200 bg-white p-4 dark:border-slate-800 dark:bg-gray-950">
                    <div className="flex items-center justify-between gap-3">
                      <div>
                        <div className="flex items-center gap-2 text-sm font-medium text-slate-900 dark:text-slate-100">
                          执行策略
                          <HintTooltip content="总开关控制是否自动落地，执行方式只在开启后生效。关闭后仍可人工筛选、阅读与导入。" />
                        </div>
                      </div>
                      <div className="flex items-center gap-2 rounded-full border border-slate-200 px-3 py-1.5 text-xs text-slate-600 dark:border-slate-800 dark:text-slate-300">
                        自动化落地
                        <Switch checked={config.enabled} onCheckedChange={(checked) => setConfig((prev) => ({ ...prev, enabled: Boolean(checked) }))} />
                      </div>
                    </div>
                    {!config.enabled ? (
                      <div className="mt-3 rounded-xl border border-dashed border-slate-300 px-3 py-2 text-xs text-slate-500 dark:border-slate-700 dark:text-slate-400">
                        当前仅保留人工筛选、阅读与导入，不会自动入队或自动导出任务单。
                      </div>
                    ) : null}
                    <div className={`mt-4 grid gap-3 sm:grid-cols-2 ${!config.enabled ? "opacity-60" : ""}`}>
                      <div>
                        <Label className="text-xs">执行方式</Label>
                        <Select value={config.automation_mode} onValueChange={(value) => setConfig((prev) => ({ ...prev, automation_mode: value }))}>
                          <SelectTrigger className="mt-1 h-9" disabled={!config.enabled}><SelectValue /></SelectTrigger>
                          <SelectContent>
                            <SelectItem value="review_first">人工复核后入队</SelectItem>
                            <SelectItem value="auto_queue">自动入队</SelectItem>
                            <SelectItem value="full_auto">自动入队并导出</SelectItem>
                          </SelectContent>
                        </Select>
                      </div>
                      <div>
                        <Label className="text-xs">队列并发</Label>
                        <Input className="mt-1 h-9" type="number" min={1} max={8} value={config.queue.concurrency} disabled={!config.enabled} onChange={(event) => setConfig((prev) => ({ ...prev, queue: { ...prev.queue, concurrency: Math.max(1, Number(event.target.value || 1)) } }))} />
                      </div>
                      <div className="sm:col-span-2">
                        <Label className="text-xs">输出目录</Label>
                        <Input className="mt-1 h-9" value={config.outputs.output_dir} disabled={!config.enabled} onChange={(event) => setConfig((prev) => ({ ...prev, outputs: { ...prev.outputs, output_dir: event.target.value } }))} />
                      </div>
                    </div>
                    <div className="mt-4 grid gap-2 text-xs">
                      <label className="flex items-center justify-between rounded-xl border border-slate-200 px-3 py-2 dark:border-slate-800">
                        自动入队
                        <Switch checked={config.queue.auto_enqueue} disabled={!config.enabled} onCheckedChange={(checked) => setConfig((prev) => ({ ...prev, queue: { ...prev.queue, auto_enqueue: Boolean(checked) } }))} />
                      </label>
                      <label className="flex items-center justify-between rounded-xl border border-slate-200 px-3 py-2 dark:border-slate-800">
                        自动输出任务单
                        <Switch checked={config.outputs.auto_export_plan} disabled={!config.enabled} onCheckedChange={(checked) => setConfig((prev) => ({ ...prev, outputs: { ...prev.outputs, auto_export_plan: Boolean(checked) } }))} />
                      </label>
                    </div>
                  </div>

                  {sourceMode === "remote" && webhookConnector ? (
                    <div className="rounded-2xl border border-slate-200 bg-white p-4 dark:border-slate-800 dark:bg-gray-950">
                      <div className="flex items-center gap-2 text-sm font-medium text-slate-900 dark:text-slate-100">
                        <Webhook className="h-4 w-4 text-cyan-600" />
                        外部逐案推送入口
                        <HintTooltip content="当外部系统希望逐条把案件推到当前工作台时，可使用共享令牌与固定入口地址。" />
                      </div>
                      <Input className="mt-3 h-9" value={webhookConnector.endpoint || "/v1/case-finding/ingest"} readOnly />
                      <Input className="mt-3 h-9" value={webhookConnector.shared_token || ""} onChange={(event) => updateConnector(webhookConnector.id, { shared_token: event.target.value })} placeholder="共享令牌，可选但建议配置" />
                      <div className="mt-3 flex justify-end">
                        <Button variant="outline" size="sm" onClick={() => void copyConnectorGuide(webhookConnector)}>
                          <Copy className="mr-2 h-3.5 w-3.5" />
                          {copiedConnectorId === webhookConnector.id ? "已复制说明" : "复制推送说明"}
                        </Button>
                      </div>
                    </div>
                  ) : null}
                </div>
              </div>

              <div className="mt-4 flex justify-end">
                <Button
                  variant="ghost"
                  size="sm"
                  onClick={() => setWorkflowStep("screening")}
                  disabled={sourceMode === "remote" ? remotePreviewItems.length === 0 : !manualAnalysis}
                >
                  下一步：筛选与阅读
                  <ArrowRight className="ml-2 h-4 w-4" />
                </Button>
              </div>
            </div>
            ) : null}

            {workflowStep === "screening" ? (
            <div className="rounded-2xl border border-cyan-300 bg-cyan-50/40 p-4 shadow-sm dark:border-cyan-800 dark:bg-cyan-950/20">
              <div className="flex items-start justify-between gap-3">
                <div>
                  <div className="flex items-center gap-3 text-sm font-semibold text-slate-900 dark:text-slate-100">
                    <span className="flex h-9 w-9 items-center justify-center rounded-full border border-cyan-200 bg-cyan-50 text-xs font-semibold text-cyan-700 dark:border-cyan-800 dark:bg-cyan-950/40 dark:text-cyan-300">02</span>
                    筛选与阅读案情
                    <HintTooltip content="支持简要阅读、全文弹窗阅读，以及按标签、类别、海关等方式筛出目标案件。" />
                  </div>
                </div>
                <Badge variant="outline">{sourceMode === "remote" ? `已选 ${selectedRemoteIds.length}` : manualAnalysis ? "已完成解析" : "待解析"}</Badge>
              </div>

              {sourceMode === "remote" ? (
                remotePreviewItems.length === 0 ? (
                  <div className="mt-4 rounded-2xl border border-dashed border-slate-300 p-6 text-sm text-slate-500 dark:border-slate-700 dark:text-slate-400">
                    先在上一步点击“查询案件”，即可在这里查看列表、勾选案件、阅读全文并进入下一步。
                  </div>
                ) : (
                  <div className="mt-4 grid gap-4 xl:grid-cols-[minmax(0,0.92fr)_minmax(0,1.08fr)]">
                    <div className="space-y-3">
                      <div className="flex flex-wrap items-center justify-between gap-2 rounded-2xl border border-slate-200 bg-slate-50 px-4 py-3 text-xs text-slate-600 dark:border-slate-800 dark:bg-slate-900 dark:text-slate-300">
                        <div>
                          当前页 {remotePreview?.page || 1}，共 {remotePreview?.total || remotePreviewItems.length} 条
                        </div>
                        <div className="flex gap-2">
                          <Button variant="outline" size="sm" onClick={toggleSelectAllRemoteCases}>
                            {selectedRemoteIds.length === remotePreviewItems.length ? "清空勾选" : "全选当前页"}
                          </Button>
                          <Badge variant="outline">已勾选 {selectedRemoteIds.length}</Badge>
                        </div>
                      </div>
                      <div className="max-h-[560px] space-y-3 overflow-y-auto pr-1">
                        {remotePreviewItems.map((item) => {
                          const isActive = activeRemoteItem?.id === item.id;
                          const isChecked = selectedRemoteIds.includes(item.id);
                          return (
                            <div key={item.id} className={`rounded-2xl border p-3 transition ${isActive ? "border-cyan-300 bg-cyan-50 dark:border-cyan-800 dark:bg-cyan-950/30" : "border-slate-200 bg-white dark:border-slate-800 dark:bg-gray-950"}`}>
                              <div className="flex items-start gap-3">
                                <Checkbox checked={isChecked} onCheckedChange={(checked) => toggleRemoteSelection(item.id, Boolean(checked))} className="mt-1" />
                                <button type="button" onClick={() => { setActiveRemoteItemId(item.id); setWorkflowStep("screening"); }} className="min-w-0 flex-1 text-left">
                                  <div className="flex items-start justify-between gap-3">
                                    <div className="min-w-0">
                                      <div className="truncate text-sm font-semibold text-slate-900 dark:text-slate-100" title={item.title}>{item.title}</div>
                                      <div className="mt-1 line-clamp-3 text-xs leading-6 text-slate-500 dark:text-slate-400">{item.summary}</div>
                                    </div>
                                    <Badge variant="outline">严重度 {item.severity}</Badge>
                                  </div>
                                  <div className="mt-3 flex flex-wrap gap-1.5 text-[11px] text-slate-500 dark:text-slate-400">
                                    {item.case_type ? <Badge variant="outline">类别 {item.case_type}</Badge> : null}
                                    {item.case_nature ? <Badge variant="outline">性质 {item.case_nature}</Badge> : null}
                                    {item.customs_level1 ? <Badge variant="outline">海关 {item.customs_level1}</Badge> : null}
                                    {item.quick_tags?.slice(0, 3).map((tag) => <Badge key={`${item.id}-${tag}`} variant="outline">{tag}</Badge>)}
                                    {Number(item.attachment_count || 0) > 0 ? <Badge variant="outline">附件 {item.attachment_count}</Badge> : null}
                                  </div>
                                </button>
                              </div>
                            </div>
                          );
                        })}
                      </div>
                    </div>

                    <div className="rounded-2xl border border-slate-200 bg-slate-50/80 p-4 dark:border-slate-800 dark:bg-slate-900/60">
                      {activeRemoteItem ? (
                        <div className="space-y-4">
                          <div>
                            <div className="flex flex-wrap items-start justify-between gap-3">
                              <div className="min-w-0">
                                <div className="text-sm font-semibold text-slate-900 dark:text-slate-100">{activeRemoteItem.title}</div>
                                <div className="mt-2 text-xs leading-6 text-slate-600 dark:text-slate-300">{activeRemoteItem.summary}</div>
                              </div>
                              <Badge variant="outline">{activeRemoteItem.source_label || activeRemoteItem.source_id}</Badge>
                            </div>
                            <div className="mt-3 flex flex-wrap gap-2 text-[11px] text-slate-500 dark:text-slate-400">
                              {activeRemoteItem.case_no ? <Badge variant="outline">案件号 {activeRemoteItem.case_no}</Badge> : null}
                              {activeRemoteItem.publish_date ? <Badge variant="outline">发布日期 {activeRemoteItem.publish_date}</Badge> : null}
                              {activeRemoteItem.customs_level2 ? <Badge variant="outline">二级海关 {activeRemoteItem.customs_level2}</Badge> : null}
                              {activeRemoteItem.quick_tags?.map((tag) => <Badge key={`preview-tag-${tag}`} variant="outline">{tag}</Badge>)}
                            </div>
                          </div>

                          <div className="flex flex-wrap gap-2">
                            <Button
                              size="sm"
                              onClick={() => openCaseReader({
                                title: activeRemoteItem.title,
                                summary: activeRemoteItem.summary,
                                content: activeRemoteItem.content || activeRemoteItem.summary,
                                sourceUrl: activeRemoteItem.source_url,
                                tags: activeRemoteItem.quick_tags,
                              })}
                            >
                              <Eye className="mr-2 h-3.5 w-3.5" />
                              查看全文
                            </Button>
                            <Button size="sm" variant="outline" onClick={() => void importRemoteCases([activeRemoteItem])} disabled={isImportingRemoteCases}>
                              <Inbox className="mr-2 h-3.5 w-3.5" />
                              单案导入并继续
                            </Button>
                            {onApplyManualCaseAnalysis ? (
                              <Button size="sm" variant="outline" onClick={() => applyRemoteCaseAsSource(activeRemoteItem)}>
                                <Send className="mr-2 h-3.5 w-3.5" />
                                推送下一环节
                              </Button>
                            ) : null}
                          </div>

                          <div className="grid gap-2 sm:grid-cols-2">
                            {activeRemoteItem.case_type ? (
                              <div className="rounded-xl border border-slate-200 bg-white px-3 py-2 dark:border-slate-800 dark:bg-gray-950">
                                <div className="text-[10px] text-slate-500 dark:text-slate-400">案件类别</div>
                                <div className="mt-1 text-xs leading-5 text-slate-700 dark:text-slate-200">{activeRemoteItem.case_type}</div>
                              </div>
                            ) : null}
                            {activeRemoteItem.case_nature ? (
                              <div className="rounded-xl border border-slate-200 bg-white px-3 py-2 dark:border-slate-800 dark:bg-gray-950">
                                <div className="text-[10px] text-slate-500 dark:text-slate-400">案件性质</div>
                                <div className="mt-1 text-xs leading-5 text-slate-700 dark:text-slate-200">{activeRemoteItem.case_nature}</div>
                              </div>
                            ) : null}
                            {activeRemoteItem.customs_level1 ? (
                              <div className="rounded-xl border border-slate-200 bg-white px-3 py-2 dark:border-slate-800 dark:bg-gray-950">
                                <div className="text-[10px] text-slate-500 dark:text-slate-400">海关一级</div>
                                <div className="mt-1 text-xs leading-5 text-slate-700 dark:text-slate-200">{activeRemoteItem.customs_level1}</div>
                              </div>
                            ) : null}
                            {Number(activeRemoteItem.attachment_count || 0) > 0 ? (
                              <div className="rounded-xl border border-slate-200 bg-white px-3 py-2 dark:border-slate-800 dark:bg-gray-950">
                                <div className="text-[10px] text-slate-500 dark:text-slate-400">附件数量</div>
                                <div className="mt-1 text-xs leading-5 text-slate-700 dark:text-slate-200">{activeRemoteItem.attachment_count}</div>
                              </div>
                            ) : null}
                          </div>

                          <div>
                            <div className="mb-2 text-[11px] font-medium uppercase tracking-[0.18em] text-slate-500 dark:text-slate-400">案情简读</div>
                            <div className="max-h-[280px] overflow-y-auto rounded-2xl border border-slate-200 bg-white px-4 py-3 text-xs leading-6 text-slate-700 dark:border-slate-800 dark:bg-gray-950 dark:text-slate-200 whitespace-pre-wrap">
                              {activeRemoteItem.content || activeRemoteItem.summary}
                            </div>
                          </div>
                        </div>
                      ) : (
                        <div className="flex min-h-[320px] items-center justify-center text-sm text-slate-500 dark:text-slate-400">请选择左侧案件查看详情。</div>
                      )}
                    </div>
                  </div>
                )
              ) : (
                <div className="mt-4 grid gap-4 xl:grid-cols-[minmax(0,0.94fr)_minmax(0,1.06fr)]">
                  <div className="rounded-2xl border border-slate-200 bg-slate-50/80 p-4 dark:border-slate-800 dark:bg-slate-900/60">
                    <div className="text-sm font-medium text-slate-900 dark:text-slate-100">结构化案情摘要</div>
                    <Textarea className="mt-3 min-h-[360px] text-xs leading-6" value={manualFeatureText} readOnly placeholder="提交解析后，这里会展示案件要素、行为特征与风险信号。" />
                  </div>
                  <div className="space-y-4">
                    <div className="rounded-2xl border border-slate-200 bg-white p-4 dark:border-slate-800 dark:bg-gray-950">
                      <div className="text-sm font-medium text-slate-900 dark:text-slate-100">建议方向与风险信号</div>
                      <div className="mt-3 flex flex-wrap gap-2">
                        {(manualAnalysis?.analysis_targets || []).map((item) => <Badge key={item} variant="outline">{item}</Badge>)}
                        {(manualAnalysis?.risk_signals || []).map((item) => <Badge key={item} variant="outline">{item}</Badge>)}
                        {!(manualAnalysis?.analysis_targets?.length || manualAnalysis?.risk_signals?.length) ? (
                          <span className="text-xs text-slate-500 dark:text-slate-400">提交解析后，这里会展示重点方向与风险信号。</span>
                        ) : null}
                      </div>
                    </div>
                    <div className="rounded-2xl border border-slate-200 bg-white p-4 dark:border-slate-800 dark:bg-gray-950">
                      <div className="text-sm font-medium text-slate-900 dark:text-slate-100">当前数据源字段依据</div>
                      <div className="mt-3 space-y-2">
                        {(manualAnalysis?.source_context?.schema_lines || []).slice(0, 4).map((line) => (
                          <div key={line} className="rounded-xl border border-slate-200 bg-slate-50 px-3 py-2 text-xs leading-6 text-slate-600 dark:border-slate-800 dark:bg-slate-900 dark:text-slate-300">{line}</div>
                        ))}
                        {!(manualAnalysis?.source_context?.schema_lines || []).length ? (
                          <div className="text-xs text-slate-500 dark:text-slate-400">当前未生成数据源字段依据。通常在选定数据库连接后，解析结果会自动带出可落地的目标提示。</div>
                        ) : null}
                      </div>
                    </div>
                  </div>
                </div>
              )}

              <div className="mt-4 flex justify-end">
                <Button
                  variant="ghost"
                  size="sm"
                  onClick={() => setWorkflowStep("ingest")}
                  disabled={sourceMode === "remote" ? (!remotePreviewItems.length && !selectedRemoteIds.length) : !manualAnalysis?.item}
                >
                  下一步：导入与落地
                  <ArrowRight className="ml-2 h-4 w-4" />
                </Button>
              </div>
            </div>
            ) : null}

            {workflowStep === "ingest" ? (
            <div className="rounded-2xl border border-cyan-300 bg-cyan-50/40 p-4 shadow-sm dark:border-cyan-800 dark:bg-cyan-950/20">
              <div className="flex items-start justify-between gap-3">
                <div>
                  <div className="flex items-center gap-3 text-sm font-semibold text-slate-900 dark:text-slate-100">
                    <span className="flex h-9 w-9 items-center justify-center rounded-full border border-cyan-200 bg-cyan-50 text-xs font-semibold text-cyan-700 dark:border-cyan-800 dark:bg-cyan-950/40 dark:text-cyan-300">03</span>
                    导入本地并落地目标
                    <HintTooltip content="可以单案继续、批量导入到本地，也可以直接把案情推送到下一环节做深入分析。" />
                  </div>
                </div>
                <Badge variant="outline">{sourceMode === "remote" ? `${selectedRemoteItems.length} 条待导入` : manualAnalysis?.item ? "可入库" : "待解析"}</Badge>
              </div>

              <div className="mt-4 grid gap-4 lg:grid-cols-[minmax(0,0.92fr)_minmax(0,1.08fr)]">
                <div className="rounded-2xl border border-slate-200 bg-slate-50/80 p-4 dark:border-slate-800 dark:bg-slate-900/60">
                  {sourceMode === "remote" ? (
                    <div className="space-y-4">
                      <div className="text-sm font-medium text-slate-900 dark:text-slate-100">已选案件</div>
                      <div className="max-h-[240px] space-y-2 overflow-y-auto pr-1">
                        {selectedRemoteItems.length ? selectedRemoteItems.map((item) => (
                          <div key={`selected-${item.id}`} className="rounded-xl border border-slate-200 bg-white px-3 py-2 text-xs leading-6 text-slate-700 dark:border-slate-800 dark:bg-gray-950 dark:text-slate-200">
                            <div className="font-medium">{item.title}</div>
                            <div className="mt-1 text-slate-500 dark:text-slate-400">{item.summary}</div>
                          </div>
                        )) : (
                          <div className="rounded-2xl border border-dashed border-slate-300 p-5 text-sm text-slate-500 dark:border-slate-700 dark:text-slate-400">
                            先在上一步勾选目标案件，再进入批量导入或单案继续。
                          </div>
                        )}
                      </div>

                      {isImportingRemoteCases ? (
                        <div className="rounded-2xl border border-slate-200 bg-white px-4 py-3 dark:border-slate-800 dark:bg-gray-950">
                          <div className="flex items-center justify-between gap-3 text-xs text-slate-500 dark:text-slate-400">
                            <span>导入进度</span>
                            <span>{remoteImportProgress.completed}/{remoteImportProgress.total}</span>
                          </div>
                          <Progress className="mt-3" value={remoteImportProgress.total ? (remoteImportProgress.completed / remoteImportProgress.total) * 100 : 0} />
                        </div>
                      ) : null}

                      <div className="flex flex-wrap gap-2">
                        <Button onClick={() => void importRemoteCases(selectedRemoteItems)} disabled={isImportingRemoteCases || !selectedRemoteItems.length}>
                          <Inbox className="mr-2 h-3.5 w-3.5" />
                          批量导入本地
                        </Button>
                        <Button variant="outline" onClick={() => activeRemoteItem ? void importRemoteCases([activeRemoteItem]) : undefined} disabled={isImportingRemoteCases || !activeRemoteItem}>
                          <ArrowRight className="mr-2 h-3.5 w-3.5" />
                          导入当前案件
                        </Button>
                        {activeRemoteItem && onApplyManualCaseAnalysis ? (
                          <Button variant="outline" onClick={() => applyRemoteCaseAsSource(activeRemoteItem)}>
                            <Send className="mr-2 h-3.5 w-3.5" />
                            直接推送下一环节
                          </Button>
                        ) : null}
                      </div>
                    </div>
                  ) : (
                    <div className="space-y-4">
                      <div className="text-sm font-medium text-slate-900 dark:text-slate-100">人工案情落地</div>
                      <Textarea className="min-h-[240px] text-xs leading-6" value={manualFeatureText} readOnly placeholder="提交解析后，这里会出现结构化案情摘要。" />
                      <div className="flex flex-wrap gap-2">
                        <Button onClick={ingestPayload} disabled={isIngesting || !manualAnalysis?.item}>
                          {isIngesting ? <Loader2 className="mr-2 h-3.5 w-3.5 animate-spin" /> : <Inbox className="mr-2 h-3.5 w-3.5" />}
                          入库并生成任务
                        </Button>
                        <Button variant="outline" onClick={() => setIsManualCaseDialogOpen(true)}>
                          <PenSquare className="mr-2 h-3.5 w-3.5" />
                          返回修改案情
                        </Button>
                      </div>
                    </div>
                  )}
                </div>

                <div className="rounded-2xl border border-slate-200 bg-white p-4 dark:border-slate-800 dark:bg-gray-950">
                  <div className="flex items-center gap-2 text-sm font-medium text-slate-900 dark:text-slate-100">
                    <Target className="h-4 w-4 text-cyan-600" />
                    如何定位可能存在走私违规的企业实体
                  </div>
                  <div className="mt-2 text-xs leading-6 text-slate-500 dark:text-slate-400">
                    工作台会优先围绕以下特征轴，在当前已连接数据库中寻找与案件高度相似的企业主体、上下游与代理链路。
                  </div>
                  <div className="mt-4 grid gap-3 sm:grid-cols-2">
                    {ENTITY_FEATURE_AXES.map((axis) => (
                      <div key={axis.title} className="rounded-2xl border border-slate-200 bg-slate-50 px-4 py-3 dark:border-slate-800 dark:bg-slate-900/60">
                        <div className="text-sm font-medium text-slate-900 dark:text-slate-100">{axis.title}</div>
                        <div className="mt-1 text-xs leading-6 text-slate-600 dark:text-slate-300">{axis.detail}</div>
                      </div>
                    ))}
                  </div>

                  <div className="mt-4 rounded-2xl border border-cyan-200 bg-cyan-50 px-4 py-3 dark:border-cyan-900 dark:bg-cyan-950/30">
                    <div className="text-xs font-medium uppercase tracking-[0.18em] text-cyan-700 dark:text-cyan-300">当前案情已识别抓手</div>
                    <div className="mt-3 flex flex-wrap gap-2">
                      {currentFeatureClues.length ? currentFeatureClues.map((item) => <Badge key={item} variant="outline">{item}</Badge>) : <span className="text-xs text-cyan-800 dark:text-cyan-200">导入或解析后，这里会列出当前案件中已识别的主体、商品、路径与标签抓手。</span>}
                    </div>
                  </div>

                  {manualAnalysis?.source_context?.target_hints?.length ? (
                    <div className="mt-4 space-y-2">
                      {manualAnalysis.source_context.target_hints.slice(0, 4).map((hint) => (
                        <div key={`${hint.id}-${hint.label}`} className="rounded-xl border border-slate-200 bg-slate-50 px-3 py-2 text-xs leading-6 text-slate-600 dark:border-slate-800 dark:bg-slate-900 dark:text-slate-300">
                          {hint.reason || hint.label}
                        </div>
                      ))}
                    </div>
                  ) : null}
                </div>
              </div>
            </div>
            ) : null}
          </section>

          <section className="space-y-4">
            {workflowStep === "analysis" ? (
            <>
            <div className="rounded-2xl border border-cyan-300 bg-cyan-50/40 p-4 shadow-sm dark:border-cyan-800 dark:bg-cyan-950/20">
              <div className="flex items-start justify-between gap-3">
                <div>
                  <div className="flex items-center gap-3 text-sm font-semibold text-slate-900 dark:text-slate-100">
                    <span className="flex h-9 w-9 items-center justify-center rounded-full border border-cyan-200 bg-cyan-50 text-xs font-semibold text-cyan-700 dark:border-cyan-800 dark:bg-cyan-950/40 dark:text-cyan-300">04</span>
                    本地核查与下一环节
                    <HintTooltip content="导入成功后，案件会进入本地线索池；这里可继续阅读全文、查看相似企业、核查字段依据，并把案件文本推送到后续分析流程。" />
                  </div>
                </div>
                <div className="flex flex-wrap gap-2">
                  {selectedItemDetail && detailContent ? (
                    <Button
                      variant="outline"
                      size="sm"
                      onClick={() => openCaseReader({
                        title: selectedItemDetail.title,
                        summary: selectedItemDetail.summary,
                        content: detailContent,
                        sourceUrl: detailSourceUrl,
                        tags: detailQuickTags,
                      })}
                    >
                      <Eye className="mr-2 h-3.5 w-3.5" />
                      查看全文
                    </Button>
                  ) : null}
                  <Button variant="outline" size="sm" onClick={loadOverview} disabled={isLoading}>
                    <RefreshCw className="mr-2 h-3.5 w-3.5" />
                    刷新本地
                  </Button>
                </div>
              </div>

              <div className="mt-3 grid gap-3 xl:grid-cols-[minmax(0,0.8fr)_minmax(0,1.2fr)]">
                <div className="space-y-3">
                  <div className="relative">
                    <Search className="pointer-events-none absolute left-3 top-1/2 h-3.5 w-3.5 -translate-y-1/2 text-slate-400" />
                    <Input className="h-9 pl-8 pr-10 text-xs" value={itemQuery} onChange={(event) => setItemQuery(event.target.value)} placeholder="搜索标题、摘要、案件号、类别、海关或快速标签" />
                    {isSearchingItems ? <Loader2 className="absolute right-3 top-1/2 h-3.5 w-3.5 -translate-y-1/2 animate-spin text-slate-400" /> : null}
                  </div>
                  <div className="max-h-[520px] space-y-2 overflow-y-auto pr-1">
                    {displayItems.length === 0 ? (
                      <div className="rounded-lg border border-dashed border-slate-300 p-4 text-sm text-slate-500 dark:border-slate-700 dark:text-slate-400">
                        {itemQuery.trim() ? "未找到匹配案件。" : "暂无案件线索。"}
                      </div>
                    ) : displayItems.map((item) => (
                      <button
                        key={item.id}
                        type="button"
                        onClick={() => void loadItemDetail(item.id)}
                        className={`w-full rounded-lg border p-3 text-left transition ${selectedItemId === item.id ? "border-cyan-300 bg-cyan-50 dark:border-cyan-900 dark:bg-cyan-950/30" : "border-slate-200 bg-white dark:border-slate-800 dark:bg-gray-950"}`}
                      >
                        <div className="flex items-start justify-between gap-3">
                          <div className="min-w-0">
                            <div className="truncate text-xs font-semibold text-slate-900 dark:text-slate-100" title={item.title}>{item.title}</div>
                            <div className="mt-1 line-clamp-2 text-[11px] leading-5 text-slate-500 dark:text-slate-400">{item.summary}</div>
                          </div>
                          <span className={`shrink-0 rounded-full border px-2 py-0.5 text-[10px] ${statusClass(item.status)}`}>{item.status}</span>
                        </div>
                        <div className="mt-2 flex flex-wrap gap-1.5 text-[10px] text-slate-500 dark:text-slate-400">
                          <span className="rounded-full border border-slate-200 px-2 py-0.5 dark:border-slate-700">严重度 {item.severity}</span>
                          <span className="rounded-full border border-slate-200 px-2 py-0.5 dark:border-slate-700">假设 {item.hypothesis_count}</span>
                          <span className="rounded-full border border-slate-200 px-2 py-0.5 dark:border-slate-700">任务 {item.task_count}</span>
                          {item.case_type ? <span className="rounded-full border border-slate-200 px-2 py-0.5 dark:border-slate-700">类别 {item.case_type}</span> : null}
                          {item.customs_level1 ? <span className="rounded-full border border-slate-200 px-2 py-0.5 dark:border-slate-700">海关 {item.customs_level1}</span> : null}
                          {item.quick_tags?.slice(0, 2).map((tag) => (
                            <span key={`${item.id}-${tag}`} className="rounded-full border border-slate-200 px-2 py-0.5 dark:border-slate-700">标签 {tag}</span>
                          ))}
                          {Number(item.attachment_count || 0) > 0 ? <span className="rounded-full border border-slate-200 px-2 py-0.5 dark:border-slate-700">附件 {item.attachment_count}</span> : null}
                          <span className="rounded-full border border-slate-200 px-2 py-0.5 dark:border-slate-700">{formatTime(item.updated_at)}</span>
                        </div>
                      </button>
                    ))}
                  </div>
                </div>
                <div className="min-h-[360px] rounded-lg border border-slate-200 bg-slate-50 p-3 dark:border-slate-800 dark:bg-slate-900/60">
                  {isLoadingItemDetail ? (
                    <div className="flex h-full min-h-[320px] items-center justify-center text-sm text-slate-500 dark:text-slate-400"><Loader2 className="mr-2 h-4 w-4 animate-spin" />案件详情加载中</div>
                  ) : !selectedItemDetail ? (
                    <div className="flex h-full min-h-[320px] items-center justify-center text-sm text-slate-500 dark:text-slate-400">请选择左侧案件查看详细信息。</div>
                  ) : (
                    <div className="space-y-4">
                      <div>
                        <div className="flex items-start justify-between gap-3">
                          <div className="min-w-0">
                            <div className="text-sm font-semibold text-slate-900 dark:text-slate-100">{selectedItemDetail.title}</div>
                            <div className="mt-1 text-xs leading-6 text-slate-600 dark:text-slate-300">{selectedItemDetail.summary}</div>
                          </div>
                          <span className={`shrink-0 rounded-full border px-2 py-0.5 text-[10px] ${statusClass(selectedItemDetail.status)}`}>{selectedItemDetail.status}</span>
                        </div>
                        <div className="mt-2 flex flex-wrap gap-1.5 text-[10px] text-slate-500 dark:text-slate-400">
                          <span className="rounded-full border border-slate-200 px-2 py-0.5 dark:border-slate-700">来源 {selectedItemDetail.source_id}</span>
                          <span className="rounded-full border border-slate-200 px-2 py-0.5 dark:border-slate-700">严重度 {selectedItemDetail.severity}</span>
                          {detailCaseNo ? <span className="rounded-full border border-slate-200 px-2 py-0.5 dark:border-slate-700">案件号 {detailCaseNo}</span> : null}
                          {detailCaseType ? <span className="rounded-full border border-slate-200 px-2 py-0.5 dark:border-slate-700">类别 {detailCaseType}</span> : null}
                          {detailCustomsLevel1 ? <span className="rounded-full border border-slate-200 px-2 py-0.5 dark:border-slate-700">海关 {detailCustomsLevel1}</span> : null}
                          {detailQuickTags.slice(0, 3).map((tag) => (
                            <span key={`detail-tag-${tag}`} className="rounded-full border border-slate-200 px-2 py-0.5 dark:border-slate-700">标签 {tag}</span>
                          ))}
                          <span className="rounded-full border border-slate-200 px-2 py-0.5 dark:border-slate-700">更新时间 {formatTime(selectedItemDetail.updated_at)}</span>
                        </div>
                        <div className="mt-3 flex flex-wrap items-center gap-2">
                          <Button size="sm" onClick={applySelectedCaseAsSource}>
                            <Send className="mr-2 h-3.5 w-3.5" />
                            推送下一环节
                          </Button>
                          {detailContent ? (
                            <Button
                              variant="outline"
                              size="sm"
                              onClick={() => openCaseReader({
                                title: selectedItemDetail.title,
                                summary: selectedItemDetail.summary,
                                content: detailContent,
                                sourceUrl: detailSourceUrl,
                                tags: detailQuickTags,
                              })}
                            >
                              <Eye className="mr-2 h-3.5 w-3.5" />
                              查看全文
                            </Button>
                          ) : null}
                          {detailSourceUrl ? (
                            <Button variant="outline" size="sm" asChild>
                              <a href={detailSourceUrl} target="_blank" rel="noreferrer">
                                <FileText className="mr-2 h-3.5 w-3.5" />
                                查看来源链接
                              </a>
                            </Button>
                          ) : null}
                        </div>
                      </div>

                      {(detailCaseType || detailCaseNature || detailCustomsLevel1 || detailCustomsLevel2 || detailPublishDate || detailAttachmentCount > 0) ? (
                        <div>
                          <div className="mb-1 text-[11px] font-medium uppercase tracking-wide text-slate-500 dark:text-slate-400">案件来源扩展字段</div>
                          <div className="grid gap-2 sm:grid-cols-2">
                            {detailCaseType ? (
                              <div className="rounded-md border border-slate-200 bg-white px-3 py-2 dark:border-slate-800 dark:bg-gray-950">
                                <div className="text-[10px] text-slate-500 dark:text-slate-400">案件类别</div>
                                <div className="mt-1 text-xs leading-5 text-slate-700 dark:text-slate-200">{detailCaseType}</div>
                              </div>
                            ) : null}
                            {detailCaseNature ? (
                              <div className="rounded-md border border-slate-200 bg-white px-3 py-2 dark:border-slate-800 dark:bg-gray-950">
                                <div className="text-[10px] text-slate-500 dark:text-slate-400">案件性质</div>
                                <div className="mt-1 text-xs leading-5 text-slate-700 dark:text-slate-200">{detailCaseNature}</div>
                              </div>
                            ) : null}
                            {detailCustomsLevel1 ? (
                              <div className="rounded-md border border-slate-200 bg-white px-3 py-2 dark:border-slate-800 dark:bg-gray-950">
                                <div className="text-[10px] text-slate-500 dark:text-slate-400">海关一级分类</div>
                                <div className="mt-1 text-xs leading-5 text-slate-700 dark:text-slate-200">{detailCustomsLevel1}</div>
                              </div>
                            ) : null}
                            {detailCustomsLevel2 ? (
                              <div className="rounded-md border border-slate-200 bg-white px-3 py-2 dark:border-slate-800 dark:bg-gray-950">
                                <div className="text-[10px] text-slate-500 dark:text-slate-400">海关二级分类</div>
                                <div className="mt-1 text-xs leading-5 text-slate-700 dark:text-slate-200">{detailCustomsLevel2}</div>
                              </div>
                            ) : null}
                            {detailPublishDate ? (
                              <div className="rounded-md border border-slate-200 bg-white px-3 py-2 dark:border-slate-800 dark:bg-gray-950">
                                <div className="text-[10px] text-slate-500 dark:text-slate-400">发布日期</div>
                                <div className="mt-1 text-xs leading-5 text-slate-700 dark:text-slate-200">{detailPublishDate}</div>
                              </div>
                            ) : null}
                            {detailAttachmentCount > 0 ? (
                              <div className="rounded-md border border-slate-200 bg-white px-3 py-2 dark:border-slate-800 dark:bg-gray-950">
                                <div className="text-[10px] text-slate-500 dark:text-slate-400">附件数量</div>
                                <div className="mt-1 text-xs leading-5 text-slate-700 dark:text-slate-200">{detailAttachmentCount}</div>
                              </div>
                            ) : null}
                          </div>
                        </div>
                      ) : null}

                      {selectedItemDetail.analysis?.analysis_focus ? (
                        <div>
                          <div className="mb-1 text-[11px] font-medium uppercase tracking-wide text-slate-500 dark:text-slate-400">分析聚焦</div>
                          <div className="rounded-md border border-slate-200 bg-white px-3 py-2 text-xs leading-6 text-slate-700 dark:border-slate-800 dark:bg-gray-950 dark:text-slate-200">{selectedItemDetail.analysis.analysis_focus}</div>
                        </div>
                      ) : null}

                      {Object.keys(selectedEntities).length > 0 ? (
                        <div>
                          <div className="mb-1 text-[11px] font-medium uppercase tracking-wide text-slate-500 dark:text-slate-400">关键要素</div>
                          <div className="grid gap-2 sm:grid-cols-2">
                            {Object.entries(selectedEntities).map(([key, value]) => (
                              <div key={key} className="rounded-md border border-slate-200 bg-white px-3 py-2 dark:border-slate-800 dark:bg-gray-950">
                                <div className="text-[10px] text-slate-500 dark:text-slate-400">{key}</div>
                                <div className="mt-1 text-xs leading-5 text-slate-700 dark:text-slate-200">{stringifyValue(value)}</div>
                              </div>
                            ))}
                          </div>
                        </div>
                      ) : null}

                      {detailSourceContext?.schema_lines?.length ? (
                        <div>
                          <div className="mb-1 text-[11px] font-medium uppercase tracking-wide text-slate-500 dark:text-slate-400">当前数据源字段依据</div>
                          <div className="space-y-2">
                            {detailSourceContext.schema_lines.map((line) => (
                              <div key={line} className="rounded-md border border-slate-200 bg-white px-3 py-2 text-xs leading-6 text-slate-700 dark:border-slate-800 dark:bg-gray-950 dark:text-slate-200">{line}</div>
                            ))}
                          </div>
                        </div>
                      ) : null}

                      {detailSourceContext?.target_hints?.length ? (
                        <div>
                          <div className="mb-1 text-[11px] font-medium uppercase tracking-wide text-slate-500 dark:text-slate-400">数据源限定后的分析目标</div>
                          <div className="space-y-2">
                            {detailSourceContext.target_hints.map((hint) => (
                              <div key={`${hint.id}-${hint.label}`} className="rounded-md border border-cyan-200 bg-cyan-50 px-3 py-2 text-xs leading-6 text-cyan-800 dark:border-cyan-900 dark:bg-cyan-950/30 dark:text-cyan-200">
                                {hint.reason || hint.label}
                              </div>
                            ))}
                          </div>
                        </div>
                      ) : null}

                      {detailSimilarityMatches.length ? (
                        <div>
                          <div className="mb-1 text-[11px] font-medium uppercase tracking-wide text-slate-500 dark:text-slate-400">相似企业候选</div>
                          <div className="space-y-2">
                            {detailSimilarityMatches.slice(0, 5).map((match) => (
                              <div key={`${match.enterprise_id || match.enterprise_name}-${match.score}`} className="rounded-md border border-slate-200 bg-white px-3 py-2 dark:border-slate-800 dark:bg-gray-950">
                                <div className="flex items-center justify-between gap-2 text-xs font-medium text-slate-800 dark:text-slate-100">
                                  <span>{match.enterprise_name || "未知企业"}</span>
                                  <span>相似度 {Math.round(Number(match.score || 0))}</span>
                                </div>
                                {match.reasons?.length ? <div className="mt-1 text-[11px] leading-5 text-slate-600 dark:text-slate-300">{match.reasons.join("；")}</div> : null}
                              </div>
                            ))}
                          </div>
                        </div>
                      ) : null}

                      {selectedItemDetail.hypotheses?.length ? (
                        <div>
                          <div className="mb-1 text-[11px] font-medium uppercase tracking-wide text-slate-500 dark:text-slate-400">待验证假设</div>
                          <div className="space-y-2">
                            {selectedItemDetail.hypotheses.slice(0, 4).map((hypothesis) => (
                              <div key={hypothesis.id} className="rounded-md border border-slate-200 bg-white px-3 py-2 dark:border-slate-800 dark:bg-gray-950">
                                <div className="flex items-center justify-between gap-2 text-xs font-medium text-slate-800 dark:text-slate-100">
                                  <span>{hypothesis.title}</span>
                                  <span className={`rounded-full border px-2 py-0.5 text-[10px] ${statusClass(hypothesis.status)}`}>{hypothesis.status}</span>
                                </div>
                                <div className="mt-1 text-[11px] leading-5 text-slate-600 dark:text-slate-300">{hypothesis.objective}</div>
                              </div>
                            ))}
                          </div>
                        </div>
                      ) : null}

                      {selectedItemDetail.tasks?.length ? (
                        <div>
                          <div className="mb-1 text-[11px] font-medium uppercase tracking-wide text-slate-500 dark:text-slate-400">任务清单</div>
                          <div className="space-y-2">
                            {selectedItemDetail.tasks.slice(0, 4).map((task) => (
                              <div key={task.id} className="rounded-md border border-slate-200 bg-white px-3 py-2 dark:border-slate-800 dark:bg-gray-950">
                                <div className="flex items-center justify-between gap-2 text-xs font-medium text-slate-800 dark:text-slate-100">
                                  <span>{task.title}</span>
                                  <span className={`rounded-full border px-2 py-0.5 text-[10px] ${statusClass(task.status)}`}>{task.status}</span>
                                </div>
                                <div className="mt-1 text-[11px] leading-5 text-slate-600 dark:text-slate-300">{task.objective}</div>
                              </div>
                            ))}
                          </div>
                        </div>
                      ) : null}

                      {detailContent ? (
                        <div>
                          <div className="mb-1 text-[11px] font-medium uppercase tracking-wide text-slate-500 dark:text-slate-400">原始案件正文</div>
                          <div className="max-h-[180px] overflow-y-auto rounded-md border border-slate-200 bg-white px-3 py-2 text-xs leading-6 text-slate-700 dark:border-slate-800 dark:bg-gray-950 dark:text-slate-200 whitespace-pre-wrap">{detailContent}</div>
                        </div>
                      ) : null}

                      <div>
                        <div className="mb-1 flex items-center gap-2 text-[11px] font-medium uppercase tracking-wide text-slate-500 dark:text-slate-400"><FileText className="h-3.5 w-3.5" />原始结构化载荷</div>
                        <pre className="max-h-[220px] overflow-auto rounded-md bg-slate-950 p-3 text-[11px] leading-5 text-slate-100">{formatJson(selectedItemDetail.payload)}</pre>
                      </div>
                    </div>
                  )}
                </div>
              </div>
            </div>

            <div className="rounded-2xl border border-slate-200 bg-white p-4 shadow-sm dark:border-slate-800 dark:bg-gray-950">
              <div className="flex items-center gap-2 text-sm font-medium text-slate-900 dark:text-slate-100"><FileText className="h-4 w-4 text-cyan-600" />任务队列与落地目标</div>
              <div className="mt-3 space-y-2">
                {(overview?.latest_tasks || []).length === 0 ? (
                  <div className="rounded-lg border border-dashed border-slate-300 p-4 text-sm text-slate-500 dark:border-slate-700 dark:text-slate-400">暂无自动生成任务。</div>
                ) : overview?.latest_tasks.map((task) => (
                  <div key={task.id} className="rounded-lg border border-slate-200 p-3 dark:border-slate-800">
                    <div className="flex items-start justify-between gap-3">
                      <div className="min-w-0">
                        <div className="truncate text-xs font-semibold text-slate-900 dark:text-slate-100" title={task.title}>{task.title}</div>
                        <div className="mt-1 truncate text-[11px] text-slate-500 dark:text-slate-400" title={task.case_title}>{task.case_title || "未关联案件标题"}</div>
                      </div>
                      <span className={`shrink-0 rounded-full border px-2 py-0.5 text-[10px] ${statusClass(task.status)}`}>{task.status}</span>
                    </div>
                    <div className="mt-2 line-clamp-2 text-[11px] leading-5 text-slate-600 dark:text-slate-300">{task.objective}</div>
                    <div className="mt-2 flex flex-wrap gap-1.5 text-[10px] text-slate-500 dark:text-slate-400">
                      <span className="rounded-full border border-slate-200 px-2 py-0.5 dark:border-slate-700">{task.target}</span>
                      <span className="rounded-full border border-slate-200 px-2 py-0.5 dark:border-slate-700">优先级 {task.priority}</span>
                      {task.output_path ? <span className="max-w-full truncate rounded-full border border-slate-200 px-2 py-0.5 dark:border-slate-700" title={task.output_path}>{task.output_path}</span> : null}
                    </div>
                  </div>
                ))}
              </div>
            </div>
            </>
            ) : null}
          </section>
        </div>
      </div>
    </div>
  );
}