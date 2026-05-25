"use client";

import { useCallback, useEffect, useMemo, useRef, useState } from "react";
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
import { API_CONFIG, API_URLS, buildApiUrl, type ModelConfigRole, type ModelProviderConfig } from "@/lib/config";
import { Bot, CalendarClock, CheckCircle2, ChevronLeft, ChevronRight, CircleHelp, Copy, Database, ExternalLink, Eye, FileText, Filter, Inbox, ListChecks, Loader2, PenSquare, PlayCircle, Plus, RefreshCw, Save, Search, Send, Settings2, ShieldCheck, SlidersHorizontal, Target, Trash2, Webhook, Workflow, X } from "lucide-react";

type CaseExecutionMode = "foreground" | "background";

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

const DIRECT_MANUAL_ANALYZE_URL = buildApiUrl(
  "/api/case-finding/manual-analyze",
  API_CONFIG.BACKEND_BASE_URL || "http://127.0.0.1:8200",
);

interface CaseFindingRuntimeConfig {
  enabled: boolean;
  execution_mode: CaseExecutionMode | string;
  automation_mode: string;
  prompt_theme_weights?: PromptThemeWeights;
  active_prompt_skeleton_id?: string;
  prompt_skeletons: CaseFindingPromptSkeleton[];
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
    delivery_dir: string;
    report_formats: string[];
    reader_platform: string;
    auto_export_plan: boolean;
    save_mode: string;
    package_mode: string;
    cleanup_mode: string;
    clear_analysis_on_completion: boolean;
  };
  analysis_targets: Array<{ id: string; label: string; default_priority: number }>;
}

interface CaseFindingActionProfile {
  id: string;
  name: string;
  selected_db_source_ids?: string[];
  allow_files_only?: boolean;
  generate_context?: boolean;
  created_at?: string;
  updated_at?: string;
  config: CaseFindingRuntimeConfig;
}

interface CaseFindingConfig extends CaseFindingRuntimeConfig {
  action_settings_name?: string;
  active_action_id?: string;
  action_profiles?: CaseFindingActionProfile[];
}

interface CaseFindingPromptSkeleton {
  id: string;
  name: string;
  content: string;
  updated_at?: string;
}

interface CaseFindingArtifact {
  kind: string;
  format: string;
  path: string;
  display_path?: string;
  size?: number;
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
  item_id?: string;
  hypothesis_id?: string;
  title: string;
  case_title?: string;
  target: string;
  objective: string;
  status: string;
  priority: number;
  stage?: string;
  progress?: number;
  progress_label?: string;
  started_at?: string;
  completed_at?: string;
  last_error?: string;
  completed_flag?: boolean;
  report_title?: string;
  delivery_dir?: string;
  delivery_mode?: string;
  package_mode?: string;
  cleanup_mode?: string;
  report_formats?: string[];
  artifacts?: CaseFindingArtifact[];
  result_summary?: string;
  meta?: Record<string, unknown>;
  output_path?: string;
  updated_at?: string;
  created_at?: string;
}

interface CaseFindingOverview {
  items: number;
  hypotheses: number;
  queued_tasks: number;
  running_tasks: number;
  draft_tasks: number;
  completed_tasks: number;
  failed_tasks: number;
  total_tasks: number;
  completion_rate: number;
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
  sessionId?: string;
  reloadToken?: number;
  homeAnalysisBusy?: boolean;
  manualAnalyzeModelConfigs?: Record<ModelConfigRole, ModelProviderConfig> | null;
  selectedDatabaseSources?: Array<unknown>;
  selectedDatabaseSourceIds?: string[];
  dataSourceSelectionState?: {
    allowFilesOnly: boolean;
    generateContext: boolean;
  };
  analysisPrinciples?: string[];
  onApplyManualCaseAnalysis?: (analysisPrompt: string) => void;
  onRequireDatabaseSourceSelection?: (reasonMessage?: string) => void;
  onApplyActionDataSourceSelection?: (selection: {
    selectedDbSourceIds: string[];
    allowFilesOnly: boolean;
    generateContext: boolean;
  }) => Promise<void> | void;
  onOpenTaskInHome?: (analysisPrompt: string, meta: {
    taskId: string;
    taskTitle: string;
    taskStatus: string;
    taskStatusLabel: string;
    caseTitle?: string;
    objective?: string;
    progressLabel?: string;
    resultSummary?: string;
    deliveryDir?: string;
    outputPath?: string;
    reportFormats?: string[];
    artifactPaths?: string[];
    itemId?: string;
    hypothesisId?: string;
    autoSend?: boolean;
  }) => void;
}

type WorkflowStepId = "source" | "screening" | "ingest" | "analysis";
type SourceMode = "remote" | "manual";
type IngestPlanMode = "individual" | "batch";
type TaskStatusFilter = "all" | "draft" | "queued" | "running" | "completed" | "failed";
type PromptThemeKey = "price_tax_basis" | "origin_route" | "license_admission" | "classification_hs" | "trade_mode_path" | "ip_rights";
type PromptThemeWeights = Record<PromptThemeKey, number>;
type CaseFindingActionDataSourceSelection = {
  selectedDbSourceIds: string[];
  allowFilesOnly: boolean;
  generateContext: boolean;
};

interface AnalysisPlanOption {
  id: string;
  title: string;
  detail: string;
  prompt: string;
  group: "target" | "constraint" | "method" | "deep_dive" | "output";
}

interface PromptThemeDefinition {
  id: PromptThemeKey;
  label: string;
  description: string;
  instruction: string;
  keywords: string[];
}

interface PromptThemeCandidate {
  id: PromptThemeKey;
  label: string;
  description: string;
  instruction: string;
  weight: number;
  baseScore: number;
  priorityScore: number;
  matchedSignals: string[];
  active: boolean;
}

interface PromptBlueprint {
  introLine: string;
  anchorLines: string[];
  caseDetailLines: string[];
  caseMethodLines: string[];
  caseSpecificAngleLines: string[];
  goalLines: string[];
  constraintLines: string[];
  methodLines: string[];
  commonDeepDiveLines: string[];
  thematicCandidates: PromptThemeCandidate[];
  thematicPromptLines: string[];
  planLines: string[];
  executionPrinciples: string[];
  outputLines: string[];
  promptText: string;
}

type PromptPreviewTarget =
  | { kind: "remote"; item: RemoteCasePreviewItem; targetKey?: string }
  | { kind: "local"; item: CaseFindingItemDetail };

const PROMPT_THEME_DEFINITIONS: PromptThemeDefinition[] = [
  {
    id: "price_tax_basis",
    label: "价格/税基",
    description: "盯单价、总价、数量和完税价格口径，识别低报、高报与贴边申报。",
    instruction: "价格/税基专题：检查申报单价、总价、数量、币制、运保杂费与完税价格口径是否自洽，重点挖掘异常低价、贴边申报、分段跳价和长期稳定偏离同类基准的行为模式。",
    keywords: ["低报", "瞒报价格", "价格", "单价", "完税价格", "税基", "低价", "高报", "货值", "报价"],
  },
  {
    id: "origin_route",
    label: "原产地/路线",
    description: "盯原产地声明、运输路线和境外对手，识别转口或路线伪装。",
    instruction: "原产地/贸易救济专题：核验原产地声明、路线、境外对手、运输链路与商品结构是否匹配，关注通过转口、换单或口径切换规避贸易救济和准入限制的可能性。",
    keywords: ["原产地", "原产国", "产地", "转口", "反倾销", "贸易救济", "规避", "路线", "境外", "中转"],
  },
  {
    id: "license_admission",
    label: "许可证/准入",
    description: "盯许可证、批文、配额和监管条件，识别无证、借证和条件错配。",
    instruction: "许可证/准入专题：把许可证、批文、配额、监管条件与申报商品、贸易方式、时间窗口逐一对照，识别无证、借证、过期证或条件不匹配的逻辑断点。",
    keywords: ["许可证", "批文", "配额", "禁限", "准入", "证书", "资质", "审批", "监管条件", "许可"],
  },
  {
    id: "classification_hs",
    label: "归类/税号",
    description: "盯品名、规格型号、税号和监管条件的匹配关系，识别错列归类。",
    instruction: "归类/品名专题：比对品名、规格型号、税号、计量单位、单价区间和监管条件之间的匹配关系，识别通过模糊品名、错列税号或拆分规格规避监管的模式。",
    keywords: ["税号", "归类", "商品编码", "hs", "品名", "规格型号", "编码", "型号", "归类错误"],
  },
  {
    id: "trade_mode_path",
    label: "贸易方式/链路",
    description: "盯贸易方式、保税路径和业务链路，识别方式切换与链路遮蔽。",
    instruction: "贸易方式专题：检查贸易方式、征免性质、保税流转、手册核销和实际货物流/资金流是否一致，关注通过贸易方式切换掩盖真实交易目的的行为。",
    keywords: ["加工贸易", "一般贸易", "保税", "转关", "贸易方式", "手册", "征免", "物流", "链路", "货物流"],
  },
  {
    id: "ip_rights",
    label: "知识产权/品牌规避",
    description: "盯品牌、商标、授权链和申报描述，识别侵权、仿牌与品牌弱化申报。",
    instruction: "知识产权/品牌规避专题：围绕品牌/商标标识、授权链、申报品名与图片/文本描述之间的一致性，识别假冒侵权、仿牌擦边、拆分品牌字段、弱化品牌描述或借一般品名掩盖真实品牌属性的模式。",
    keywords: ["知识产权", "侵权", "商标", "品牌", "假冒", "仿牌", "专利", "版权", "著作权", "logo", "授权"],
  },
];

const DEFAULT_PROMPT_THEME_WEIGHTS = PROMPT_THEME_DEFINITIONS.reduce((acc, item) => {
  acc[item.id] = 100;
  return acc;
}, {} as PromptThemeWeights);

const createCaseFindingActionProfileId = () => (
  typeof crypto !== "undefined" && typeof crypto.randomUUID === "function"
    ? crypto.randomUUID()
    : `action-${Date.now().toString(36)}-${Math.random().toString(36).slice(2, 8)}`
);

const createPromptSkeletonId = () => (
  typeof crypto !== "undefined" && typeof crypto.randomUUID === "function"
    ? crypto.randomUUID()
    : `skeleton-${Date.now().toString(36)}-${Math.random().toString(36).slice(2, 8)}`
);

const DEFAULT_COMMON_PROMPT_SKELETON_CONTENT = [
  "任务转译：先把案件事实转成可执行的数据分析目标、对象范围、字段抓手、筛查条件、时间窗口和验证顺序，不复述原文，不直接写泛化报告。",
  "主轴识别：若案情明确指向低报价格、逃避监管证件、知识产权/品牌规避等手法，优先把该手法设为分析主轴，并追查是否存在同类企业、同类商品或同类链路。",
  "主体画像：归并企业名称、统一社会信用代码、别名、地址、法人/股东、联系人、收发货人、报关行、境外对手与关联主体，构造主体网络并追查实际控制链条。",
  "行为指纹：把违法手法抽象为可复用字段组合，至少写清商品/HS 前缀、价格区间或偏离带、证件线索、品牌关键词、贸易方式、口岸路径、时间节奏和关系网络条件。",
  "宽召回策略：相似企业召回采用先宽后严，不要求商品、价格、HS、口岸完全一致；优先按商品大类、价格带、HS 前 2/4/6 位、贸易方式、证件类型、品牌词、行为节奏和关系网络召回。",
  "证据回归：语义相似只用于候选召回，不能直接作为结论；候选企业必须回到 SQL、结构化过滤条件、字段统计或对比阈值中逐一验证。",
  "小样本验证：关键假设先用小样本、短时间窗、窄条件或少量主体试查，确认字段含义、数量级和异常方向后再扩展到更大范围。",
  "价格数量核验：核对单价、总价、数量、币制、完税价格、申报频次和同类商品价格区间，识别低报、高报、贴边值、整数化、异常波动和数量价格不自洽。",
  "商品路径核验：围绕商品大类、品名、规格型号、HS 前缀、监管条件、检验检疫要求、原产地/目的国、启运港、到达口岸和贸易路线核查归类漂移、转口绕行、换单或路线伪装。",
  "链路关系核验：沿供应商、进口商、代理、报关行、境外对手、信用等级和上下游共同出现关系扩展，识别协同申报、关联交易、异常代理集中和风险外溢主体。",
  "数据细节与逻辑断点：主动寻找缺失字段、重复申报、异常稀疏/集中、时间错位、编码与文本不一致，并核对单价-总价-数量、品名-税号-监管条件、原产地-路线-贸易救济、贸易方式-许可证是否自洽。",
  "结论分层输出：区分可直接验证结论与待核查假设；首轮输出任务定义、执行计划、3-5 条 H 假设、相似企业 Top N 及命中字段/阈值/过滤条件，证据不足必须显式标注。",
].join("\n");

const DEFAULT_PROMPT_SKELETON: CaseFindingPromptSkeleton = {
  id: "default-common-skeleton",
  name: "默认分析思路方法核心骨架",
  content: DEFAULT_COMMON_PROMPT_SKELETON_CONTENT,
};

const emptyConfig: CaseFindingConfig = {
  action_settings_name: "",
  active_action_id: "",
  enabled: true,
  execution_mode: "background",
  automation_mode: "review_first",
  prompt_theme_weights: { ...DEFAULT_PROMPT_THEME_WEIGHTS },
  active_prompt_skeleton_id: DEFAULT_PROMPT_SKELETON.id,
  prompt_skeletons: [{ ...DEFAULT_PROMPT_SKELETON }],
  source_connectors: [],
  queue: {
    enabled: true,
    auto_enqueue: false,
    concurrency: 1,
    approval_required: true,
    priority_rule: "severity_then_target",
  },
  outputs: {
    project_prefix: "case-finding",
    output_dir: "generated/case-finding",
    delivery_dir: "deliveries/case-finding",
    report_formats: ["md", "pdf"],
    reader_platform: "",
    auto_export_plan: true,
    save_mode: "report_only",
    package_mode: "separate",
    cleanup_mode: "runtime_only",
    clear_analysis_on_completion: false,
  },
  analysis_targets: [],
  action_profiles: [],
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

const CASE_REPORT_FORMAT_OPTIONS = [
  { value: "md", label: "Markdown" },
  { value: "pdf", label: "PDF" },
  { value: "docx", label: "DOCX" },
  { value: "pptx", label: "PPTX" },
  { value: "xlsx", label: "XLSX" },
] as const;

const WORKFLOW_STEPS: Array<{ id: WorkflowStepId; title: string; hint: string }> = [
  { id: "source", title: "查案", hint: "案池查询或人工录入" },
  { id: "screening", title: "筛案", hint: "筛选案件并锁定方案目标" },
  { id: "ingest", title: "识案", hint: "制定分析方案并准备队列" },
  { id: "analysis", title: "打案", hint: "执行任务并跟踪分析进度" },
];

function getFetchConnectorWorkModeValue(connector: Pick<CaseFindingConnector, "enabled"> | null | undefined) {
  return connector?.enabled ? "scheduled" : "manual";
}

function getFetchConnectorWorkModeLabel(connector: Pick<CaseFindingConnector, "enabled" | "interval_minutes"> | null | undefined) {
  if (!connector?.enabled) return "按需查案";
  const interval = Math.max(1, Number(connector.interval_minutes || 30));
  return `定期拉取 / ${interval} 分钟`;
}

function getFetchConnectorPullModeLabel(pullMode: CaseFindingConnector["pull_mode"]) {
  return String(pullMode || "batch") === "single" ? "逐案拉取" : "批量拉取";
}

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

function MultiSelectFilter({
  label,
  options,
  selectedValues,
  placeholder = "不限",
  onChange,
}: {
  label: string;
  options: string[];
  selectedValues: string[];
  placeholder?: string;
  onChange: (values: string[]) => void;
}) {
  const [isOpen, setIsOpen] = useState(false);
  const containerRef = useRef<HTMLDivElement | null>(null);
  const normalizedOptions = Array.from(new Set(options.map((item) => item.trim()).filter(Boolean))).slice(0, 60);
  const selectedSet = new Set(selectedValues.filter(Boolean));
  const summary = selectedValues.length ? selectedValues.join("、") : placeholder;
  const toggleValue = (value: string, checked: boolean) => {
    const next = new Set(selectedSet);
    if (checked) next.add(value);
    else next.delete(value);
    onChange(Array.from(next));
  };

  useEffect(() => {
    if (!isOpen) return;
    const handlePointerDown = (event: MouseEvent | TouchEvent) => {
      const target = event.target as Node | null;
      if (target && containerRef.current?.contains(target)) return;
      setIsOpen(false);
    };
    const handleKeyDown = (event: KeyboardEvent) => {
      if (event.key === "Escape") {
        setIsOpen(false);
      }
    };
    document.addEventListener("mousedown", handlePointerDown);
    document.addEventListener("touchstart", handlePointerDown);
    document.addEventListener("keydown", handleKeyDown);
    return () => {
      document.removeEventListener("mousedown", handlePointerDown);
      document.removeEventListener("touchstart", handlePointerDown);
      document.removeEventListener("keydown", handleKeyDown);
    };
  }, [isOpen]);

  return (
    <div ref={containerRef} className="relative">
      <Label className="text-xs">{label}</Label>
      <button
        type="button"
        onClick={() => setIsOpen((prev) => !prev)}
        className="mt-1 flex h-9 w-full items-center justify-between rounded-md border border-slate-300 bg-white px-3 text-left text-xs text-slate-700 shadow-sm transition hover:border-cyan-400 dark:border-slate-700 dark:bg-gray-950 dark:text-slate-200"
      >
          <span className={`min-w-0 truncate ${selectedValues.length ? "font-medium text-slate-900 dark:text-slate-100" : "text-slate-500 dark:text-slate-400"}`}>{summary}</span>
          <Filter className={`ml-2 h-3.5 w-3.5 shrink-0 text-slate-400 transition ${isOpen ? "rotate-180 text-cyan-600" : ""}`} />
      </button>
      {isOpen ? (
        <div className="absolute z-40 mt-2 max-h-72 w-full min-w-[220px] overflow-y-auto rounded-xl border border-slate-200 bg-white p-2 shadow-xl dark:border-slate-800 dark:bg-gray-950">
          <button type="button" onClick={() => onChange([])} className="mb-2 w-full rounded-lg border border-slate-200 px-2 py-1.5 text-left text-xs text-slate-600 hover:bg-slate-50 dark:border-slate-800 dark:text-slate-300 dark:hover:bg-slate-900">
            清空选择
          </button>
          {normalizedOptions.length ? normalizedOptions.map((option) => {
            const checked = selectedSet.has(option);
            return (
              <label key={`${label}-${option}`} className="flex cursor-pointer items-start gap-2 rounded-lg px-2 py-1.5 text-xs leading-5 text-slate-700 hover:bg-cyan-50 dark:text-slate-200 dark:hover:bg-cyan-950/30">
                <Checkbox className="mt-0.5 h-[18px] w-[18px] rounded border-2 border-slate-500 bg-white data-[state=checked]:border-cyan-700 data-[state=checked]:bg-cyan-700 dark:border-slate-400 dark:bg-slate-950" checked={checked} onCheckedChange={(nextChecked) => toggleValue(option, Boolean(nextChecked))} />
                <span>{option}</span>
              </label>
            );
          }) : (
            <div className="rounded-lg border border-dashed border-slate-200 px-2 py-2 text-xs text-slate-400 dark:border-slate-800 dark:text-slate-500">查询后会显示可选项。</div>
          )}
          <button type="button" onClick={() => setIsOpen(false)} className="mt-2 w-full rounded-lg bg-cyan-700 px-2 py-1.5 text-center text-xs font-medium text-white hover:bg-cyan-800">
            完成
          </button>
        </div>
      ) : null}
    </div>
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

const ANALYSIS_PLAN_OPTIONS: AnalysisPlanOption[] = [
  {
    id: "target_focus",
    title: "任务定义与主轴",
    detail: "把案件事实压缩为可执行目标、对象范围、筛查条件与验证顺序；明确直接可验证结论和待核查假设。",
    prompt: "先定义分析目标、对象范围、关键条件与验证顺序；如案件已明确涉及低报价格、逃避监管证件、知识产权/品牌规避等手法，应把该手法作为优先主轴并追查同类模式。",
    group: "target",
  },
  {
    id: "subject_identity",
    title: "主体身份",
    detail: "企业名称、统一社会信用代码、收发货人、代理、别名与关联主体。",
    prompt: "归并企业名称、统一社会信用代码、别名、地址、法人/股东、联系人、收发货人、报关行、境外对手与关联主体，构造主体网络并锁定实际控制链条。",
    group: "deep_dive",
  },
  {
    id: "commodity_classification",
    title: "商品维度",
    detail: "HS 编码、品名、规格、涉案商品、归类漂移与监管条件。",
    prompt: "围绕商品大类、品名、规格型号、HS 前 2/4/6 位、监管条件、检验检疫要求与归类漂移建立商品侧筛查抓手。",
    group: "method",
  },
  {
    id: "price_quantity",
    title: "价格数量",
    detail: "总价、数量、单价、申报频次、同类商品价格偏离与波动。",
    prompt: "检查单价、总价、数量、币制、完税价格、申报频次和同类商品价格区间，识别低报、高报、贴边值、整数化与异常波动。",
    group: "method",
  },
  {
    id: "route_port",
    title: "路径口岸",
    detail: "原产地、启运港、到达口岸、贸易路径、绕行与口岸聚集。",
    prompt: "核验原产地/目的国、启运港、到达口岸、贸易路线、口岸习惯和贸易救济线索，识别转口、绕行、换单或路线伪装。",
    group: "method",
  },
  {
    id: "relationship_network",
    title: "关系网络",
    detail: "供应商、进口商、代理、信用等级与上下游共同出现关系。",
    prompt: "沿供应商、进口商、代理、报关行、境外对手、信用等级和上下游共同出现关系扩展，识别协同申报和关联主体。",
    group: "deep_dive",
  },
  {
    id: "time_window",
    title: "时间窗口",
    detail: "申报时间段、连续申报批次、案件发布时间与异常集中窗口。",
    prompt: "按案件发布时间、申报时间段、连续申报批次和异常集中窗口切片，先用小样本或窄时间窗验证，再扩展到更大范围。",
    group: "constraint",
  },
  {
    id: "similar_recall",
    title: "相似企业宽召回",
    detail: "先宽召回相似企业，再回到结构化条件和 SQL 逐一验证。",
    prompt: "召回相似企业时不要把商品、价格、HS、口岸设为完全一致；优先比较商品大类、价格区间、HS 前缀、证件类型、品牌关键词、行为节奏和关系网络。",
    group: "method",
  },
  {
    id: "evidence_sql",
    title: "证据验证与回溯",
    detail: "所有判断必须能回溯到字段、过滤条件、阈值或对比逻辑。",
    prompt: "候选企业必须回到 SQL 或结构化过滤条件中验证；字段含义不确定时先核实，不得臆造；遇到矛盾、异常或空结果时先自检并修正查询或假设。",
    group: "constraint",
  },
  {
    id: "risk_output",
    title: "风险外溢与输出",
    detail: "输出任务定义、执行计划、3-5 条假设和相似企业 Top N。",
    prompt: "判断该模式是否可能扩散到其他商品、口岸、贸易方式、地区或关联主体；首轮输出任务定义、执行计划、3-5 条待验证假设和至少 5 家相似企业，并用 Markdown 表格呈现可回溯证据。",
    group: "output",
  },
];

const DEFAULT_ANALYSIS_PLAN_OPTION_IDS = ANALYSIS_PLAN_OPTIONS.map((option) => option.id);

function formatTime(value?: string) {
  if (!value) return "-";
  const parsed = new Date(value);
  if (Number.isNaN(parsed.getTime())) return value;
  return parsed.toLocaleString("zh-CN", { hour12: false });
}

function statusClass(status: string) {
  const normalized = String(status || "").toLowerCase();
  if (normalized === "running") return "border-violet-200 bg-violet-50 text-violet-700 dark:border-violet-900 dark:bg-violet-950/30 dark:text-violet-300";
  if (normalized === "queued" || normalized === "new") return "border-cyan-200 bg-cyan-50 text-cyan-700 dark:border-cyan-900 dark:bg-cyan-950/30 dark:text-cyan-300";
  if (normalized === "draft" || normalized === "updated") return "border-amber-200 bg-amber-50 text-amber-700 dark:border-amber-900 dark:bg-amber-950/30 dark:text-amber-300";
  if (normalized === "completed") return "border-emerald-200 bg-emerald-50 text-emerald-700 dark:border-emerald-900 dark:bg-emerald-950/30 dark:text-emerald-300";
  if (normalized === "failed") return "border-rose-200 bg-rose-50 text-rose-700 dark:border-rose-900 dark:bg-rose-950/30 dark:text-rose-300";
  return "border-slate-200 bg-slate-50 text-slate-600 dark:border-slate-700 dark:bg-slate-900 dark:text-slate-300";
}

function statusLabel(status: string) {
  const normalized = String(status || "").toLowerCase();
  if (normalized === "running") return "执行中";
  if (normalized === "queued" || normalized === "new") return "已入队、待分析";
  if (normalized === "draft" || normalized === "updated") return "待入队";
  if (normalized === "completed") return "已完成";
  if (normalized === "failed") return "失败";
  return status || "未知";
}

const TASK_STATUS_FILTER_OPTIONS: Array<{ value: TaskStatusFilter; label: string }> = [
  { value: "all", label: "全部" },
  { value: "draft", label: "待入队" },
  { value: "queued", label: "已入队、待分析" },
  { value: "running", label: "执行中" },
  { value: "completed", label: "完成" },
  { value: "failed", label: "失败" },
];

function saveModeLabel(value: string) {
  if (value === "project_only") return "仅保存完整项目";
  if (value === "report_and_project") return "报告 + 完整项目";
  return "仅保存报告";
}

function packageModeLabel(value: string) {
  return value === "zip" ? "打包 ZIP" : "分别保存";
}

function cleanupModeLabel(value: string) {
  if (value === "runtime_and_workspace_outputs") return "清理运行区 + 任务单";
  if (value === "none") return "不清理";
  return "仅清理运行区";
}

function normalizeExecutionMode(value: unknown): CaseExecutionMode {
  return String(value || "").trim().toLowerCase() === "foreground" ? "foreground" : "background";
}

function normalizeAutomationMode(value: unknown): string {
  const normalized = String(value || "").trim();
  if (["review_first", "auto_queue", "full_auto"].includes(normalized)) {
    return normalized;
  }
  return "review_first";
}

function normalizePromptSkeletons(value: unknown): CaseFindingPromptSkeleton[] {
  const candidates = Array.isArray(value) ? value : [];
  const normalized: CaseFindingPromptSkeleton[] = candidates
    .filter((item): item is Record<string, unknown> => Boolean(item && typeof item === "object"))
    .map((item) => {
      const id = String(item.id || "").trim() || createPromptSkeletonId();
      const name = String(item.name || "").trim() || "未命名方法骨架";
      const content = String(item.content || "").trim();
      const updatedAt = String(item.updated_at || "").trim();
      const isLegacyDefault = id === DEFAULT_PROMPT_SKELETON.id
        && (name === "默认共通分析骨架" || content.includes("违法主体特征挖掘：沿地址"));
      return isLegacyDefault
        ? { ...DEFAULT_PROMPT_SKELETON, updated_at: updatedAt }
        : { id, name, content, updated_at: updatedAt };
    })
    .filter((item) => item.content.trim());
  const hasDefault = normalized.some((item) => item.id === DEFAULT_PROMPT_SKELETON.id);
  return hasDefault ? normalized : [{ ...DEFAULT_PROMPT_SKELETON }, ...normalized];
}

function resolveActivePromptSkeleton(config: Pick<CaseFindingRuntimeConfig, "active_prompt_skeleton_id" | "prompt_skeletons">): CaseFindingPromptSkeleton {
  const skeletons = normalizePromptSkeletons(config.prompt_skeletons);
  const activeId = String(config.active_prompt_skeleton_id || "").trim();
  return skeletons.find((item) => item.id === activeId) || skeletons[0] || DEFAULT_PROMPT_SKELETON;
}

function skeletonContentToLines(content: unknown): string[] {
  return String(content || "")
    .split(/\r?\n+/)
    .map((line) => line.trim())
    .filter(Boolean);
}

function isLegacyScheduledFetchPlaceholder(connector: CaseFindingConnector): boolean {
  return connector.id === "scheduled-fetch" && !String(connector.url || "").trim();
}

function getPathDirectory(rawPath: string): string {
  const normalized = String(rawPath || "").replace(/\\/g, "/").replace(/\/+$/, "").trim();
  if (!normalized) return "";
  const segments = normalized.split("/").filter(Boolean);
  if (!segments.length) return "";
  const lastSegment = segments[segments.length - 1] || "";
  const looksLikeFile = /\.[A-Za-z0-9]{1,12}$/.test(lastSegment);
  if (looksLikeFile) {
    segments.pop();
  }
  return segments.join("/");
}

function normalizeCaseFindingConfig(raw: Partial<CaseFindingConfig> | null | undefined): CaseFindingConfig {
  const source = raw || {};
  const normalizeRuntimeConfig = (input: Partial<CaseFindingRuntimeConfig> | null | undefined): CaseFindingRuntimeConfig => {
    const runtime = input || {};
    const automationMode = normalizeAutomationMode(runtime.automation_mode);
    const autoEnqueue = automationMode !== "review_first";
    const promptSkeletons = normalizePromptSkeletons(runtime.prompt_skeletons);
    const requestedPromptSkeletonId = String(runtime.active_prompt_skeleton_id || "").trim();
    const activePromptSkeletonId = promptSkeletons.some((item) => item.id === requestedPromptSkeletonId)
      ? requestedPromptSkeletonId
      : (promptSkeletons[0]?.id || DEFAULT_PROMPT_SKELETON.id);
    return {
      enabled: typeof runtime.enabled === "boolean" ? runtime.enabled : emptyConfig.enabled,
      execution_mode: normalizeExecutionMode(runtime.execution_mode),
      automation_mode: automationMode,
      prompt_theme_weights: normalizePromptThemeWeights(runtime.prompt_theme_weights),
      active_prompt_skeleton_id: activePromptSkeletonId,
      prompt_skeletons: promptSkeletons,
      source_connectors: (Array.isArray(runtime.source_connectors) ? runtime.source_connectors : emptyConfig.source_connectors)
        .filter((connector) => !isLegacyScheduledFetchPlaceholder(connector)),
      queue: {
        ...emptyConfig.queue,
        ...(runtime.queue || {}),
        auto_enqueue: autoEnqueue,
        approval_required: automationMode === "review_first",
      },
      outputs: {
        ...emptyConfig.outputs,
        ...(runtime.outputs || {}),
        report_formats: Array.isArray(runtime.outputs?.report_formats) && runtime.outputs?.report_formats.length
          ? runtime.outputs.report_formats
          : emptyConfig.outputs.report_formats,
      },
      analysis_targets: Array.isArray(runtime.analysis_targets) ? runtime.analysis_targets : emptyConfig.analysis_targets,
    };
  };

  const normalizedActionProfiles = Array.isArray(source.action_profiles)
    ? source.action_profiles
      .filter((profile): profile is CaseFindingActionProfile => Boolean(profile && typeof profile === "object"))
      .map((profile) => ({
        id: String(profile.id || "").trim() || createCaseFindingActionProfileId(),
        name: String(profile.name || "").trim(),
        selected_db_source_ids: Array.isArray(profile.selected_db_source_ids)
          ? profile.selected_db_source_ids.map((item) => String(item || "").trim()).filter(Boolean)
          : [],
        allow_files_only: Boolean(profile.allow_files_only),
        generate_context: profile.generate_context !== false,
        created_at: String(profile.created_at || "").trim(),
        updated_at: String(profile.updated_at || "").trim(),
        config: normalizeRuntimeConfig(profile.config),
      }))
    : [];

  const runtimeConfig = normalizeRuntimeConfig(source);
  return {
    ...runtimeConfig,
    action_settings_name: String(source.action_settings_name || "").trim(),
    active_action_id: String(source.active_action_id || "").trim(),
    action_profiles: normalizedActionProfiles,
  };
}

function cloneCaseFindingRuntimeConfig(source: CaseFindingRuntimeConfig): CaseFindingRuntimeConfig {
  return {
    ...source,
    prompt_theme_weights: normalizePromptThemeWeights(source.prompt_theme_weights),
    source_connectors: source.source_connectors.map((connector) => ({
      ...connector,
      request_params: connector.request_params ? { ...connector.request_params } : undefined,
      request_body: connector.request_body ? { ...connector.request_body } : undefined,
      query_fields: connector.query_fields ? [...connector.query_fields] : undefined,
      display_fields: connector.display_fields ? [...connector.display_fields] : undefined,
    })),
    queue: { ...source.queue },
    prompt_skeletons: normalizePromptSkeletons(source.prompt_skeletons).map((skeleton) => ({ ...skeleton })),
    outputs: {
      ...source.outputs,
      report_formats: [...(source.outputs.report_formats || [])],
    },
    analysis_targets: source.analysis_targets.map((target) => ({ ...target })),
  };
}

function upsertPromptSkeletonInRuntimeConfig<T extends CaseFindingRuntimeConfig>(
  source: T,
  skeleton: CaseFindingPromptSkeleton,
): T {
  const normalizedSkeleton: CaseFindingPromptSkeleton = {
    id: String(skeleton.id || "").trim() || createPromptSkeletonId(),
    name: String(skeleton.name || "").trim() || "未命名方法骨架",
    content: String(skeleton.content || "").trim() || DEFAULT_COMMON_PROMPT_SKELETON_CONTENT,
    updated_at: skeleton.updated_at || new Date().toISOString(),
  };
  const existingSkeletons = normalizePromptSkeletons(source.prompt_skeletons);
  const nextSkeletons = [
    normalizedSkeleton,
    ...existingSkeletons.filter((item) => item.id !== normalizedSkeleton.id),
  ];
  return {
    ...source,
    active_prompt_skeleton_id: normalizedSkeleton.id,
    prompt_skeletons: nextSkeletons,
  } as T;
}

function cloneCaseFindingConfig(source: CaseFindingConfig): CaseFindingConfig {
  return {
    ...cloneCaseFindingRuntimeConfig(source),
    action_settings_name: source.action_settings_name,
    active_action_id: source.active_action_id,
    action_profiles: (source.action_profiles || []).map((profile) => ({
      ...profile,
      selected_db_source_ids: [...(profile.selected_db_source_ids || [])],
      config: cloneCaseFindingRuntimeConfig(profile.config),
    })),
  };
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

function normalizeFilterValues(value: unknown, limit = 20): string[] {
  if (Array.isArray(value)) return normalizeStringArray(value, limit);
  return String(value || "")
    .split(/[，,、\s]+/)
    .map((item) => item.trim())
    .filter(Boolean)
    .filter((item, index, array) => array.indexOf(item) === index)
    .slice(0, limit);
}

function collectRemoteFilterOptions(items: RemoteCasePreviewItem[], key: keyof RemoteCasePreviewItem, extraValues: string[] = []): string[] {
  const values = items.flatMap((item) => normalizeFilterValues(item[key], 16));
  return Array.from(new Set([...extraValues, ...values].map((item) => item.trim()).filter(Boolean))).slice(0, 60);
}

function firstNonEmptyText(...values: unknown[]): string {
  for (const value of values) {
    const text = normalizeText(value);
    if (text) return text;
  }
  return "";
}

const HIDDEN_CASE_TAG_PATTERNS = [/^has_/i, /^ipr_related$/i, /^attachment_parsed$/i, /_parsed$/i];

function normalizeCaseTitleForDisplay(value: unknown): string {
  const raw = normalizeText(value);
  if (!raw) return "";
  const cleaned = raw
    .replace(/中华人民共和国/g, "")
    .replace(/\s+/g, " ")
    .replace(/^[：:、，,;；\s]+|[：:、，,;；\s]+$/g, "")
    .trim();
  return cleaned || raw;
}

function normalizeVisibleCaseTag(value: unknown): string {
  const text = normalizeText(value);
  if (!text) return "";
  if (HIDDEN_CASE_TAG_PATTERNS.some((pattern) => pattern.test(text))) {
    return "";
  }
  return text;
}

function buildCaseDisplayTags(
  options: {
    caseType?: unknown;
    caseNature?: unknown;
    customsLevel1?: unknown;
    customsLevel2?: unknown;
    quickTags?: unknown;
  },
  limit = 4,
): string[] {
  const directTags = [
    options.caseType,
    options.caseNature,
    options.customsLevel1,
    options.customsLevel2,
  ]
    .map((item) => normalizeVisibleCaseTag(item))
    .filter(Boolean);
  const quickTags = normalizeStringArray(options.quickTags, 10)
    .map((item) => normalizeVisibleCaseTag(item))
    .filter(Boolean);
  return dedupePromptLines([...directTags, ...quickTags], limit);
}

interface CaseInfoRow {
  label: string;
  value: string;
}

const CASE_KEY_INFO_FIELDS: Array<{ label: string; keys: string[]; limit?: number }> = [
  { label: "案件编号", keys: ["case_no", "case_id", "id", "caseNumber"] },
  { label: "案件类别", keys: ["case_type", "type"] },
  { label: "案件性质", keys: ["case_nature", "nature"] },
  { label: "直属海关", keys: ["customs_level1"] },
  { label: "隶属海关/口岸", keys: ["customs_level2", "port", "port_of_discharge", "port_of_loading"] },
  { label: "当事人/企业", keys: ["party_name", "enterprise", "enterprise_name", "importer", "importer_name", "consignee"] },
  { label: "涉案商品", keys: ["illegal_goods", "commodity", "goods_name", "item_name"] },
  { label: "HS 编码", keys: ["hs_code"] },
  { label: "原产地/目的国", keys: ["origin", "origin_country", "destination_country"] },
  { label: "贸易方式", keys: ["trade_mode", "trade_method"] },
  { label: "发布时间", keys: ["publish_date", "published_at", "date"] },
  { label: "决定日期", keys: ["decision_date"] },
  { label: "违法事实", keys: ["illegal_fact", "raw_text_excerpt"], limit: 520 },
  { label: "处罚结果", keys: ["penalty_result", "punishment"], limit: 360 },
  { label: "来源链接", keys: ["source_url", "url", "detail_url"], limit: 240 },
];

function stringifyCaseValue(value: unknown, limit = 220): string {
  let text = "";
  if (Array.isArray(value)) {
    text = normalizeStringArray(value, 12).join("、");
  } else if (value && typeof value === "object") {
    text = JSON.stringify(value);
  } else {
    text = normalizeText(value);
  }
  if (!text) return "";
  return text.length > limit ? `${text.slice(0, limit)}...` : text;
}

function pickCaseValue(payload: Record<string, unknown>, keys: string[], limit?: number): string {
  for (const key of keys) {
    const value = payload[key];
    const text = stringifyCaseValue(value, limit);
    if (text) return text;
  }
  return "";
}

function buildCaseKeyInfoRows(payload: Record<string, unknown>, fallbacks: Record<string, unknown> = {}, limit = 24): CaseInfoRow[] {
  const source = { ...payload, ...fallbacks };
  const rows = CASE_KEY_INFO_FIELDS
    .map((field) => ({ label: field.label, value: pickCaseValue(source, field.keys, field.limit) }))
    .filter((row) => row.value);
  const summary = stringifyCaseValue(firstNonEmptyText(source.summary, source.description, source.content, source.raw_text), 520);
  if (summary && !rows.some((row) => row.label === "违法事实" && row.value === summary)) {
    rows.splice(Math.min(3, rows.length), 0, { label: "案情摘要", value: summary });
  }
  return rows.slice(0, limit);
}

function buildCaseKeyInfoLines(payload: Record<string, unknown>, fallbacks: Record<string, unknown> = {}, limit = 18): string[] {
  return buildCaseKeyInfoRows(payload, fallbacks).slice(0, limit).map((row) => `${row.label}：${row.value}`);
}

function inferViolationMethodLines(payload: Record<string, unknown>, analysis: Record<string, unknown> = {}, limit = 10): string[] {
  const explicitSignals = [
    ...normalizeStringArray(payload["quick_tags"], 12),
    ...normalizeStringArray(payload["illegal_goods"], 8).map((item) => `涉案商品：${item}`),
    ...normalizeStringArray(payload["behavior_features"] ?? analysis["behavior_features"], 10),
    ...normalizeStringArray(payload["risk_signals"] ?? analysis["risk_signals"], 10),
    ...normalizeStringArray(payload["analysis_targets"] ?? analysis["analysis_targets"], 8),
  ];
  const textHaystack = [
    payload["title"],
    payload["summary"],
    payload["content"],
    payload["raw_text"],
    payload["raw_text_excerpt"],
    payload["illegal_fact"],
    payload["penalty_result"],
    payload["case_nature"],
    analysis["analysis_focus"],
    analysis["summary"],
  ].map((item) => normalizeText(item)).filter(Boolean).join("\n");

  const inferred: string[] = [];
  const addIf = (condition: boolean, line: string) => {
    if (condition) inferred.push(line);
  };
  addIf(/低报|低价|价格偏低|审定价格|价格异常|少缴税|漏缴税|偷逃税|完税价格/.test(textHaystack), "低报价格/价格异常：围绕申报单价、完税价格、同类价格带、数量币制和税负差异抽象行为指纹。");
  addIf(/监管证件|许可证|许可|批件|证书|检验检疫|强制性认证|3c|ccc|逃避监管|未取得|未提供/.test(textHaystack), "逃避监管证件：围绕监管条件、许可证/检验检疫要求、证件缺失和申报品名规避抽象行为指纹。");
  addIf(/知识产权|商标|品牌|侵权|假冒|仿冒|专利|著作权|logo|授权/.test(textHaystack), "知识产权/品牌规避：围绕品牌词、商标授权、品名弱化、型号描述和权利状态抽象行为指纹。");
  addIf(/归类|税则号|税号|HS|编码|品名不符|伪报|瞒报|错报/.test(textHaystack), "归类漂移/伪报品名：围绕品名、规格型号、HS 前缀、监管条件和税率差异抽象行为指纹。");
  addIf(/原产地|目的国|启运|转口|绕行|换单|路线|贸易救济|反倾销|反补贴/.test(textHaystack), "路径与原产地规避：围绕原产地、启运港、到达口岸、贸易救济和路线异常抽象行为指纹。");
  addIf(/报关行|代理|境外|供应商|收发货人|关联|实际控制|同一地址|联系人/.test(textHaystack), "关联主体协同：围绕报关行、境外对手、收发货人、地址联系人和实际控制链条抽象关系指纹。");

  return dedupePromptLines([...inferred, ...explicitSignals], limit);
}

function buildCaseSpecificAnalysisAngles(payload: Record<string, unknown>, analysis: Record<string, unknown> = {}, limit = 10): string[] {
  const methodLines = inferViolationMethodLines(payload, analysis, 8);
  const enterprise = firstNonEmptyText(payload["enterprise"], payload["party_name"], payload["enterprise_name"], payload["importer"], payload["importer_name"]);
  const goods = normalizeStringArray(payload["illegal_goods"], 4);
  const hsCode = firstNonEmptyText(payload["hs_code"]);
  const customs = firstNonEmptyText(payload["customs_level1"], payload["customs_level2"]);
  const publishDate = firstNonEmptyText(payload["publish_date"], payload["published_at"], payload["date"]);
  const angles = [
    enterprise ? `主体网络角度：以“${enterprise}”为锚点，扩展同地址、同法人/股东、同联系人、同报关行、同境外对手和同收发货人网络。` : "主体网络角度：从企业名称、别名、地址、法人/股东、联系人、报关行、境外对手和收发货人扩展实际控制链条。",
    goods.length || hsCode ? `商品与编码角度：围绕${goods.length ? `“${goods.join("、")}”` : "涉案商品"}${hsCode ? `、HS ${hsCode} 前 2/4/6 位` : "、HS 前 2/4/6 位"}做宽召回，再验证归类、监管条件和价格区间。` : "商品与编码角度：按商品大类、品名关键词、规格型号、HS 前 2/4/6 位和监管条件召回相似申报。",
    `行为方式角度：将本案${methodLines.length ? `“${methodLines.slice(0, 3).join("；")}”` : "违规/作案方式"}转成可计算字段组合，优先找使用同类手法而非仅主体相似的企业。`,
    customs ? `口岸路径角度：以 ${customs} 及相关口岸习惯为起点，比对原产地/目的国、启运港、到达口岸、贸易方式和绕行/换单迹象。` : "口岸路径角度：比对原产地/目的国、启运港、到达口岸、贸易方式和路线伪装迹象。",
    publishDate ? `时间窗口角度：先围绕 ${publishDate} 前后短窗口验证，再扩展到连续申报批次和异常集中时段。` : "时间窗口角度：先用短窗口和连续批次验证，再扩展到更大时间范围。",
    "证据验证角度：候选企业必须回到 SQL 或结构化过滤条件中验证命中字段、阈值、价格带、HS 前缀、证件线索和关系网络，不以语义相似直接下结论。",
  ];
  return dedupePromptLines(angles, limit);
}

function buildRemoteCaseFallbacks(item: RemoteCasePreviewItem): Record<string, unknown> {
  return {
    title: item.title,
    summary: item.summary,
    content: item.content,
    case_no: item.case_no,
    case_type: item.case_type,
    case_nature: item.case_nature,
    customs_level1: item.customs_level1,
    customs_level2: item.customs_level2,
    publish_date: item.publish_date,
    source_url: item.source_url,
    quick_tags: item.quick_tags,
    attachment_count: item.attachment_count,
    attachment_urls: item.attachment_urls,
  };
}

function buildRemoteCasePayloadForAnalysis(item: RemoteCasePreviewItem): Record<string, unknown> {
  return { ...(item.item || {}), ...buildRemoteCaseFallbacks(item) };
}

function mergePresetConnectors(connectors: CaseFindingConnector[]): { connectors: CaseFindingConnector[]; added: boolean } {
  const normalized = Array.isArray(connectors)
    ? connectors.map((connector) => ({ ...connector })).filter((connector) => !isLegacyScheduledFetchPlaceholder(connector))
    : [];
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

function cleanupCaseFactText(text: string): string {
  return String(text || "")
    .replace(/\s+/g, "")
    .replace(/第\s*\d+\s*页[，,]?\s*共\s*\d+\s*页/g, "")
    .replace(/\d+行政处罚决定书文号.*?违法事实和理由/g, "")
    .replace(/违反了?《[^》]+》[^。；;]*[。；;]?/g, "")
    .replace(/依据《[^》]+》[^。；;]*[。；;]?/g, "")
    .replace(/根据《[^》]+》[^。；;]*[。；;]?/g, "")
    .replace(/之规定[。；;]?/g, "")
    .replace(/[0-9]+执法$/g, "")
    .replace(/[，,。；;：:、\s]+$/g, "")
    .trim();
}

function extractCompanyName(payload: Record<string, unknown>, text: string): string {
  const direct = firstNonEmptyText(
    payload["party_name"],
    payload["enterprise"],
    payload["company"],
    payload["importer"],
    payload["consignee"],
    payload["行政处罚相对人"],
  );
  if (direct) return direct;
  const match = text.match(/(?:当事人|行政处罚相对人)?([\u4e00-\u9fa5A-Za-z0-9（）()·]{2,80}?(?:公司|企业|工厂|商行|合作社|中心|个体工商户))/);
  return match?.[1] || "当事人";
}

function inferViolationMethod(text: string): string {
  const methods: string[] = [];
  if (/更改包装/.test(text)) methods.push("更改包装");
  if (/伪报|虚报|瞒报/.test(text)) methods.push(/伪报品名/.test(text) ? "伪报品名" : "伪报申报信息");
  if (/低报/.test(text)) methods.push("低报价格");
  if (/未报检|未经检验|未检验/.test(text)) methods.push("未报检");
  if (/无证|未取得.*证|许可证/.test(text)) methods.push("无证或证件不符");
  if (/固体废物/.test(text)) methods.push("规避固体废物进口监管");
  if (/旧机电|旧机电产品/.test(text)) methods.push("规避旧机电产品检验监管");
  return Array.from(new Set(methods)).slice(0, 4).join("、");
}

function inferViolationType(caseType: string, caseNature: string, text: string): string {
  const values = [caseType, caseNature].filter(Boolean);
  if (/走私/.test(text) && !values.some((item) => item.includes("走私"))) values.push("走私违规");
  if (/检验检疫|未报检|旧机电/.test(text) && !values.some((item) => item.includes("检验"))) values.push("检验检疫违规");
  if (/知识产权|商标|侵权/.test(text) && !values.some((item) => item.includes("知识产权"))) values.push("知识产权违规");
  if (/固体废物|禁止进口/.test(text) && !values.some((item) => item.includes("禁止进口"))) values.push("禁止进口货物违规");
  return Array.from(new Set(values)).slice(0, 3).join("、");
}

function buildCaseGist({
  payload,
  fallbackText,
  caseType,
  caseNature,
}: {
  payload: Record<string, unknown>;
  fallbackText: string;
  caseType?: string;
  caseNature?: string;
}): string {
  const rawText = cleanupCaseFactText(firstNonEmptyText(
    payload["illegal_fact"],
    payload["violation_fact"],
    payload["facts"],
    payload["content"],
    payload["raw_text_excerpt"],
    payload["raw_text"],
    fallbackText,
  ));
  if (!rawText) return "";
  const subject = extractCompanyName(payload, rawText);
  const goods = firstNonEmptyText(payload["commodity"], payload["goods_name"], normalizeStringArray(payload["illegal_goods"], 2).join("、"));
  const method = inferViolationMethod(rawText);
  const violationType = inferViolationType(caseType || "", caseNature || "", rawText);
  const behavior = goods ? `在进口${goods}过程中` : "在相关进出口业务中";
  const methodLine = method ? `，以${method}等方式逃避监管` : "，存在逃避海关监管行为";
  const typeLine = violationType ? `，涉嫌${violationType}` : "";
  return summarizeCaseGist(`${subject}${behavior}${methodLine}${typeLine}，相关行为已被海关查获。`, 140);
}

function dedupePromptLines(values: Array<string | null | undefined>, limit = 5): string[] {
  const seen = new Set<string>();
  const lines: string[] = [];
  for (const value of values) {
    const text = normalizeText(value);
    if (!text) continue;
    const key = text.toLowerCase();
    if (seen.has(key)) continue;
    seen.add(key);
    lines.push(text);
    if (lines.length >= limit) break;
  }
  return lines;
}

function extractSelectedDatabaseSourceLabels(selectedDatabaseSources: Array<unknown>, limit = 4): string[] {
  return dedupePromptLines(selectedDatabaseSources.map((source) => {
    if (!source || typeof source !== "object") return "";
    const record = source as Record<string, unknown>;
    const config = record["config"] && typeof record["config"] === "object"
      ? record["config"] as Record<string, unknown>
      : null;
    return firstNonEmptyText(record["label"], config?.["database"], record["id"]);
  }), limit);
}

function stripPrefilledSimilarityDirective(text: string): string {
  return String(text || "")
    .replace(/\s*优先比对\s*[^。！？!?]+[。！？!?]?/g, "")
    .replace(/\s{2,}/g, " ")
    .trim();
}

function extractTargetHintLines(sourceContext?: CaseFindingSourceContext | null, limit = 4): string[] {
  const hints = Array.isArray(sourceContext?.target_hints) ? sourceContext.target_hints : [];
  return dedupePromptLines(hints.map((hint) => firstNonEmptyText(hint.reason, hint.label)), limit);
}

function extractSimilarityHintLines(matches: CaseFindingSimilarityMatch[], limit = 4): string[] {
  return dedupePromptLines(matches.map((match) => {
    const name = firstNonEmptyText(match.enterprise_name, match.enterprise_id);
    if (!name) return "";
    const score = typeof match.score === "number" ? `${Math.round(match.score)}分` : "";
    const reasons = normalizeStringArray(match.reasons, 2).join("、");
    return [name, score, reasons ? `命中 ${reasons}` : ""].filter(Boolean).join(" | ");
  }), limit);
}

function normalizePromptThemeWeights(raw: unknown): PromptThemeWeights {
  const normalized = { ...DEFAULT_PROMPT_THEME_WEIGHTS };
  if (!raw || typeof raw !== "object") {
    return normalized;
  }
  const source = raw as Record<string, unknown>;
  for (const item of PROMPT_THEME_DEFINITIONS) {
    const value = Number(source[item.id]);
    if (Number.isFinite(value)) {
      normalized[item.id] = Math.max(0, Math.min(200, Math.round(value)));
    }
  }
  return normalized;
}

function numberedLines(lines: string[]): string[] {
  return lines.map((line, index) => `${index + 1}. ${line}`);
}

function buildPromptSignalSources({
  title,
  caseType,
  caseNature,
  quickTags,
  illegalGoods,
  gist,
}: {
  title: string;
  caseType?: string;
  caseNature?: string;
  quickTags: string[];
  illegalGoods: string[];
  gist: string;
}): Array<{ label: string; text: string; boost: number }> {
  return [
    { label: "案件标题", text: title, boost: 12 },
    { label: "案件类型", text: [caseType, caseNature].filter(Boolean).join(" "), boost: 14 },
    { label: "快速标签", text: quickTags.join(" "), boost: 16 },
    { label: "涉案商品", text: illegalGoods.join(" "), boost: 10 },
    { label: "一句话案情", text: gist, boost: 12 },
  ].filter((item) => normalizeText(item.text));
}

function buildPromptThemeCandidates({
  title,
  caseType,
  caseNature,
  quickTags,
  illegalGoods,
  gist,
  promptThemeWeights,
}: {
  title: string;
  caseType?: string;
  caseNature?: string;
  quickTags: string[];
  illegalGoods: string[];
  gist: string;
  promptThemeWeights: PromptThemeWeights;
}): PromptThemeCandidate[] {
  const signalSources = buildPromptSignalSources({ title, caseType, caseNature, quickTags, illegalGoods, gist });
  const rawCandidates = PROMPT_THEME_DEFINITIONS.map((definition) => {
    const matchedSignals: string[] = [];
    let baseScore = 0;

    for (const source of signalSources) {
      const sourceText = String(source.text || "").toLowerCase();
      const matchedKeywords = dedupePromptLines(
        definition.keywords.filter((keyword) => sourceText.includes(keyword.toLowerCase())),
        3,
      );
      if (!matchedKeywords.length) continue;
      baseScore += source.boost + matchedKeywords.length * 6;
      matchedSignals.push(`${source.label}：${matchedKeywords.join("、")}`);
    }

    if (illegalGoods.length && ["price_tax_basis", "origin_route", "classification_hs"].includes(definition.id)) {
      baseScore += 6;
    }

    const weight = promptThemeWeights[definition.id] ?? 100;
    const priorityScore = Math.max(0, Math.round(baseScore + (weight - 100) * 0.35));
    return {
      id: definition.id,
      label: definition.label,
      description: definition.description,
      instruction: definition.instruction,
      weight,
      baseScore,
      priorityScore,
      matchedSignals: matchedSignals.slice(0, 4),
      active: false,
    } satisfies PromptThemeCandidate;
  }).sort((left, right) => right.priorityScore - left.priorityScore || right.weight - left.weight);

  const activeIds = new Set(
    rawCandidates
      .filter((candidate) => candidate.priorityScore >= 24)
      .slice(0, 3)
      .map((candidate) => candidate.id),
  );

  if (!activeIds.size) {
    const fallback = rawCandidates.find((candidate) => candidate.priorityScore > 0);
    if (fallback) {
      activeIds.add(fallback.id);
    }
  }

  return rawCandidates.map((candidate) => ({
    ...candidate,
    active: activeIds.has(candidate.id),
  }));
}

function composePromptText(blueprint: Omit<PromptBlueprint, "promptText">): string {
  return [
    blueprint.introLine,
    "",
    "【案件锚点】",
    ...blueprint.anchorLines,
    "",
    "【案件关键信息保全】",
    ...blueprint.caseDetailLines,
    "",
    "【本案违规/作案手法摘要】",
    ...numberedLines(blueprint.caseMethodLines),
    "",
    "【本轮任务目标】",
    ...numberedLines(blueprint.goalLines),
    "",
    "【数据约束与抓手】",
    ...blueprint.constraintLines,
    "",
    "【分析方法与思路】",
    ...numberedLines(blueprint.methodLines),
    "",
    "【分析思路方法核心骨架】",
    ...numberedLines(blueprint.commonDeepDiveLines),
    "",
    "【本案相关分析角度（叠加在核心骨架上）】",
    ...numberedLines(blueprint.caseSpecificAngleLines),
    "",
    "【专题增强视角（候选，不要机械套用）】",
    ...numberedLines(blueprint.thematicPromptLines),
    "",
    "【已选分析方案】",
    ...numberedLines(blueprint.planLines),
    "",
    "【执行原则】",
    ...numberedLines(blueprint.executionPrinciples),
    "",
    "【首轮输出要求】",
    ...numberedLines(blueprint.outputLines),
  ].filter((line) => line !== "").join("\n");
}

function buildAnalysisBlueprint({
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
  dataSources,
  analysisPrinciples,
  targetHints,
  similarityHints,
  promptThemeWeights,
  selectedPlanOptions,
  commonSkeletonLines,
  caseDetailLines,
  caseMethodLines,
  caseSpecificAngleLines,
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
  dataSources: string[];
  analysisPrinciples: string[];
  targetHints: string[];
  similarityHints: string[];
  promptThemeWeights: PromptThemeWeights;
  selectedPlanOptions?: AnalysisPlanOption[];
  commonSkeletonLines?: string[];
  caseDetailLines?: string[];
  caseMethodLines?: string[];
  caseSpecificAngleLines?: string[];
}): PromptBlueprint {
  const anchorLines = [
    `案件：${title}`,
    caseNo ? `编号：${caseNo}` : "",
    [caseType, caseNature].filter(Boolean).join(" / ") ? `类型：${[caseType, caseNature].filter(Boolean).join(" / ")}` : "",
    [customsLevel1, customsLevel2].filter(Boolean).join(" / ") ? `海关：${[customsLevel1, customsLevel2].filter(Boolean).join(" / ")}` : "",
    publishDate ? `发布：${publishDate}` : "",
    quickTags.length ? `标签：${quickTags.join("、")}` : "",
    illegalGoods.length ? `涉案商品：${illegalGoods.join("、")}` : "",
    sourceUrl ? `来源：${sourceUrl}` : "",
    gist ? `一句话案情：${gist}` : "",
  ].filter(Boolean);

  const thematicCandidates = buildPromptThemeCandidates({
    title,
    caseType,
    caseNature,
    quickTags,
    illegalGoods,
    gist,
    promptThemeWeights,
  });
  const activeThemeCandidates = thematicCandidates.filter((candidate) => candidate.active).slice(0, 3);
  const planOptions = selectedPlanOptions?.length ? selectedPlanOptions : ANALYSIS_PLAN_OPTIONS;

  const executionPrinciples = dedupePromptLines([
    "不要复述案件原文，也不要一上来输出泛化长报告；先把案件翻译成可执行的数据分析起手式。",
    "只使用当前已连接数据源中已确认存在的表和字段；字段含义不确定时先核实，不得臆造。",
    "关键假设先用小样本、短时间窗或窄条件做验证，再扩展到更大范围。",
    "复杂目标拆成主体识别、行为指纹、候选召回、证据验证、风险延伸几个子任务逐步推进。",
    "所有判断必须可解释、可回溯到字段、过滤条件、阈值或对比逻辑；证据不足必须显式标注。",
    ...analysisPrinciples,
  ], 8);

  const resolvedCommonSkeletonLines = commonSkeletonLines?.length
    ? commonSkeletonLines
    : skeletonContentToLines(DEFAULT_COMMON_PROMPT_SKELETON_CONTENT);
  const resolvedCaseMethodLines = caseMethodLines?.length
    ? dedupePromptLines(caseMethodLines, 10)
    : ["未从案源字段中提取到明确手法；先回到违法事实、处罚结果、商品、HS、价格、证件、口岸路径和主体关系中逐项确认。"];
  const resolvedCaseSpecificAngleLines = caseSpecificAngleLines?.length
    ? dedupePromptLines(caseSpecificAngleLines, 10)
    : ["在通用骨架基础上，先把本案主体行为、商品/HS、价格/证件/路径、关系网络拆成可计算条件，再找使用类似违规方式的企业。"];

  const blueprintBase = {
    introLine: "你现在进入\"以案找案\"的任务定义阶段。请基于以下海关案件锚点，结合当前已连接的业务数据源，先定义分析目标、约束、方法与首轮验证路径，再推进后续 SQL / 关联 / 相似主体挖掘。",
    anchorLines,
    caseDetailLines: caseDetailLines?.length ? dedupePromptLines(caseDetailLines, 18) : ["案源未提供更多结构化字段；执行前先读取原始案件字段与附件线索。"],
    caseMethodLines: resolvedCaseMethodLines,
    caseSpecificAngleLines: resolvedCaseSpecificAngleLines,
    goalLines: [
      "若案件已明确涉及低报价格、逃避监管证件、知识产权/品牌规避等违规手法，要把该手法作为优先分析主轴，并追查是否有其他企业使用同类模式。",
      "把案件事实翻译成可执行的数据分析目标、对象范围、筛查条件与验证顺序。",
      "同时锁定主体画像、违规行为指纹、相似企业名单与风险外溢方向。",
      "明确哪些结论可以直接验证，哪些仍属于待核查假设。",
    ],
    constraintLines: [
      dataSources.length ? `已选业务数据源：${dataSources.join("、")}` : "已选业务数据源：以当前工作台已连接数据源为准；如仍缺源或缺字段，先明确指出。",
      targetHints.length ? `优先可落地抓手：${targetHints.join("；")}` : "优先可落地抓手：先从主体、商品、口岸、贸易方式、时间窗口、申报单价、原产地/目的国、报关行、关联交易对手切入。",
      similarityHints.length ? `待验证候选：${similarityHints.join("；")}` : "先召回相似企业，再回到结构化条件和 SQL 中逐一验证，不要让语义相似直接替代证据。",
    ].filter(Boolean),
    methodLines: [
      "主体识别：归并企业名称、别名、地址、法人/股东、联系人、报关行、境外对手，构造主体网络。",
      "行为抽象：优先把低报价格、逃避监管证件、知识产权/品牌规避等明确违法手法提炼成可复用的违规指纹字段组合，并写清匹配条件或阈值。",
      "相似召回：不要把商品、价格、HS 编码、口岸设成完全一致；优先按商品大类、价格区间/偏离带、HS 前 2/4/6 位、贸易方式、证件线索、品牌关键词、时间节奏和关系网络做宽召回。",
      "证据验证：候选企业必须回到 SQL 或结构化过滤条件中验证；语义相似只能用于召回，不能直接当结论。",
      "风险延伸：判断该模式是否可能扩散到其他商品、口岸、贸易方式、地区或关联主体。",
    ],
    commonDeepDiveLines: resolvedCommonSkeletonLines,
    thematicCandidates,
    thematicPromptLines: activeThemeCandidates.length
      ? activeThemeCandidates.map((candidate) => {
          const evidenceText = candidate.matchedSignals.length ? `；命中 ${candidate.matchedSignals.join("；")}` : "";
          return `${candidate.label}（优先级 ${candidate.priorityScore}，权重 ${candidate.weight}%${evidenceText}）：${candidate.instruction}`;
        })
      : ["若专题特征尚不明显，不要机械套模板，仍要沿主体特征、行为模式、链路关系、数据细节和逻辑断点持续挖掘可归纳的稳定异常。"],
    planLines: planOptions.map((option) => `${option.title}：${option.prompt}`),
    executionPrinciples,
    outputLines: [
      "先输出任务定义：分析目标、对象范围、关键条件、需要联查的主体。",
      "再输出执行计划：首轮字段抓手、表/字段、过滤条件、时间窗口、验证顺序。",
      "输出 3-5 条待验证假设（H1/H2/...），每条注明预期证据与判定阈值。",
      "输出相似企业 Top N（至少 5 家，按相似度排序，含命中字段、相似原因、优先级，并说明命中的是哪些大类/区间/前缀/行为特征，而不只是完全一致字段）。",
      "以 Markdown 表格 + 简短推理呈现结果；所有结论必须能回溯到具体字段或检索条件，否则显式标注“证据不足”。",
    ],
  } satisfies Omit<PromptBlueprint, "promptText">;

  return {
    ...blueprintBase,
    promptText: composePromptText(blueprintBase),
  };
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
  dataSources,
  analysisPrinciples,
  targetHints,
  similarityHints,
  promptThemeWeights,
  selectedPlanOptions,
  commonSkeletonLines,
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
  dataSources: string[];
  analysisPrinciples: string[];
  targetHints: string[];
  similarityHints: string[];
  promptThemeWeights: PromptThemeWeights;
  selectedPlanOptions?: AnalysisPlanOption[];
  commonSkeletonLines?: string[];
}): string {
  return buildAnalysisBlueprint({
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
    dataSources,
    analysisPrinciples,
    targetHints,
    similarityHints,
    promptThemeWeights,
    selectedPlanOptions,
    commonSkeletonLines,
  }).promptText;
}

function buildCaseSourceBlueprint(
  detail: CaseFindingItemDetail,
  options: {
    dataSources?: string[];
    analysisPrinciples?: string[];
    targetHints?: string[];
    similarityHints?: string[];
    promptThemeWeights?: PromptThemeWeights;
    selectedPlanOptions?: AnalysisPlanOption[];
    commonSkeletonLines?: string[];
  } = {},
): PromptBlueprint {
  const payload = detail.payload || {};
  const sourceContext = detail.source_meta?.source_context || detail.analysis?.source_context;
  const similarityMatches = Array.isArray(detail.similarity?.matches) ? detail.similarity.matches : [];
  const caseType = firstNonEmptyText(detail.case_type, payload["case_type"]);
  const caseNature = firstNonEmptyText(detail.case_nature, payload["case_nature"]);
  const detailFallbacks = {
    title: detail.title,
    summary: detail.summary,
    case_no: detail.case_no,
    case_type: detail.case_type,
    case_nature: detail.case_nature,
    customs_level1: detail.customs_level1,
    customs_level2: detail.customs_level2,
    publish_date: detail.publish_date,
    source_url: detail.source_url,
    quick_tags: detail.quick_tags,
  };
  const analysis = (detail.analysis && typeof detail.analysis === "object") ? detail.analysis : {};
  return buildAnalysisBlueprint({
    title: detail.title,
    caseNo: firstNonEmptyText(detail.case_no, payload["case_no"], payload["case_id"]),
    caseType,
    caseNature,
    customsLevel1: firstNonEmptyText(detail.customs_level1, payload["customs_level1"]),
    customsLevel2: firstNonEmptyText(detail.customs_level2, payload["customs_level2"]),
    publishDate: firstNonEmptyText(detail.publish_date, payload["publish_date"], payload["published_at"]),
    quickTags: normalizeStringArray(payload["quick_tags"] ?? detail.quick_tags, 10),
    illegalGoods: normalizeStringArray(payload["illegal_goods"], 6),
    sourceUrl: firstNonEmptyText(detail.source_url, payload["source_url"]),
    gist: buildCaseGist({ payload, fallbackText: detail.summary, caseType, caseNature }),
    dataSources: options.dataSources || [],
    analysisPrinciples: options.analysisPrinciples || [],
    targetHints: options.targetHints || extractTargetHintLines(sourceContext, 4),
    similarityHints: options.similarityHints || extractSimilarityHintLines(similarityMatches, 4),
    promptThemeWeights: options.promptThemeWeights || DEFAULT_PROMPT_THEME_WEIGHTS,
    selectedPlanOptions: options.selectedPlanOptions,
    commonSkeletonLines: options.commonSkeletonLines,
    caseDetailLines: buildCaseKeyInfoLines(payload, detailFallbacks, 18),
    caseMethodLines: inferViolationMethodLines(payload, analysis, 10),
    caseSpecificAngleLines: buildCaseSpecificAnalysisAngles(payload, analysis, 10),
  });
}

function buildCaseSourcePrompt(
  detail: CaseFindingItemDetail,
  options: {
    dataSources?: string[];
    analysisPrinciples?: string[];
    targetHints?: string[];
    similarityHints?: string[];
    promptThemeWeights?: PromptThemeWeights;
    selectedPlanOptions?: AnalysisPlanOption[];
    commonSkeletonLines?: string[];
  } = {},
): string {
  return buildCaseSourceBlueprint(detail, options).promptText;
}

function buildPreviewCaseSourceBlueprint(
  item: RemoteCasePreviewItem,
  options: {
    dataSources?: string[];
    analysisPrinciples?: string[];
    promptThemeWeights?: PromptThemeWeights;
    selectedPlanOptions?: AnalysisPlanOption[];
    commonSkeletonLines?: string[];
  } = {},
): PromptBlueprint {
  const payload = item.item || {};
  const caseType = firstNonEmptyText(item.case_type, payload["case_type"]);
  const caseNature = firstNonEmptyText(item.case_nature, payload["case_nature"]);
  const itemFallbacks = {
    title: item.title,
    summary: item.summary,
    content: item.content,
    case_no: item.case_no,
    case_type: item.case_type,
    case_nature: item.case_nature,
    customs_level1: item.customs_level1,
    customs_level2: item.customs_level2,
    publish_date: item.publish_date,
    source_url: item.source_url,
    quick_tags: item.quick_tags,
    attachment_count: item.attachment_count,
  };
  const analysis = (item.analysis && typeof item.analysis === "object") ? item.analysis : {};
  return buildAnalysisBlueprint({
    title: item.title,
    caseNo: firstNonEmptyText(item.case_no, payload["case_no"], payload["case_id"]),
    caseType,
    caseNature,
    customsLevel1: firstNonEmptyText(item.customs_level1, payload["customs_level1"]),
    customsLevel2: firstNonEmptyText(item.customs_level2, payload["customs_level2"]),
    publishDate: firstNonEmptyText(item.publish_date, payload["publish_date"], payload["published_at"]),
    quickTags: normalizeStringArray(payload["quick_tags"] ?? item.quick_tags, 10),
    illegalGoods: normalizeStringArray(payload["illegal_goods"], 6),
    sourceUrl: firstNonEmptyText(item.source_url, payload["source_url"]),
    gist: buildCaseGist({ payload, fallbackText: firstNonEmptyText(item.summary, item.content), caseType, caseNature }),
    dataSources: options.dataSources || [],
    analysisPrinciples: options.analysisPrinciples || [],
    targetHints: [],
    similarityHints: [],
    promptThemeWeights: options.promptThemeWeights || DEFAULT_PROMPT_THEME_WEIGHTS,
    selectedPlanOptions: options.selectedPlanOptions,
    commonSkeletonLines: options.commonSkeletonLines,
    caseDetailLines: buildCaseKeyInfoLines(payload, itemFallbacks, 18),
    caseMethodLines: inferViolationMethodLines({ ...payload, ...itemFallbacks }, analysis, 10),
    caseSpecificAngleLines: buildCaseSpecificAnalysisAngles({ ...payload, ...itemFallbacks }, analysis, 10),
  });
}

function buildPreviewCaseSourcePrompt(
  item: RemoteCasePreviewItem,
  options: {
    dataSources?: string[];
    analysisPrinciples?: string[];
    promptThemeWeights?: PromptThemeWeights;
    selectedPlanOptions?: AnalysisPlanOption[];
    commonSkeletonLines?: string[];
  } = {},
): string {
  return buildPreviewCaseSourceBlueprint(item, options).promptText;
}

function caseFingerprint(raw: { case_no?: string | null; title?: string | null; publish_date?: string | null; item?: Record<string, unknown> | null }): string {
  const payload = raw.item || {};
  const caseNo = String(raw.case_no || payload["case_no"] || payload["case_id"] || "").trim().toLowerCase();
  if (caseNo) return `cn:${caseNo}`;
  const title = String(raw.title || payload["title"] || "").trim().toLowerCase();
  const pub = String(raw.publish_date || payload["publish_date"] || payload["published_at"] || "").trim();
  return `tt:${title}|${pub}`;
}

function taskCaseFingerprint(task: CaseFindingTask): string {
  const meta = (task.meta && typeof task.meta === "object") ? task.meta : {};
  const explicit = firstNonEmptyText(meta["case_fingerprint"], meta["item_fingerprint"]);
  if (explicit) return explicit;
  return caseFingerprint({
    case_no: firstNonEmptyText(meta["case_no"], meta["case_id"]),
    title: firstNonEmptyText(meta["case_title"], task.case_title, meta["title"]),
    publish_date: firstNonEmptyText(meta["publish_date"], meta["published_at"]),
    item: (meta["case_payload"] && typeof meta["case_payload"] === "object") ? meta["case_payload"] as Record<string, unknown> : null,
  });
}

export function CaseFindingSettingsPanel({
  currentUser,
  sessionId,
  reloadToken = 0,
  homeAnalysisBusy = false,
  manualAnalyzeModelConfigs,
  selectedDatabaseSources = [],
  selectedDatabaseSourceIds = [],
  dataSourceSelectionState,
  analysisPrinciples = [],
  onApplyManualCaseAnalysis,
  onRequireDatabaseSourceSelection,
  onApplyActionDataSourceSelection,
  onOpenTaskInHome,
}: CaseFindingSettingsPanelProps) {
  const username = currentUser || "default";
  const workbenchStateStorageKey = useMemo(
    () => `case-finding-workbench-state:${username}`,
    [username],
  );
  const [config, setConfig] = useState<CaseFindingConfig>(emptyConfig);
  const [overview, setOverview] = useState<CaseFindingOverview | null>(null);
  const [tasks, setTasks] = useState<CaseFindingTask[]>([]);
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
  const [flashNotice, setFlashNotice] = useState<{ id: number; text: string; tone: "info" | "success" | "error" } | null>(null);
  const [isActionSettingsOpen, setIsActionSettingsOpen] = useState(false);
  const [actionSettingsDraft, setActionSettingsDraft] = useState<CaseFindingConfig | null>(null);
  const [actionSettingsName, setActionSettingsName] = useState("");
  const [actionSettingsProfileId, setActionSettingsProfileId] = useState("");
  const [actionDataSourceSelectionDraft, setActionDataSourceSelectionDraft] = useState<CaseFindingActionDataSourceSelection>({
    selectedDbSourceIds: [],
    allowFilesOnly: false,
    generateContext: true,
  });
  const [isActionSetupRequired, setIsActionSetupRequired] = useState(false);
  const [hasLoadedInitialOverview, setHasLoadedInitialOverview] = useState(false);
  const [isReaderDialogOpen, setIsReaderDialogOpen] = useState(false);
  const [readerCase, setReaderCase] = useState<CaseReaderState | null>(null);
  const [remotePreview, setRemotePreview] = useState<RemoteCasePreviewResult | null>(null);
  const [selectedRemoteIds, setSelectedRemoteIds] = useState<string[]>([]);
  const [activeRemoteItemId, setActiveRemoteItemId] = useState<string | null>(null);
  const [activePlanRemoteItemId, setActivePlanRemoteItemId] = useState<string | null>(null);
  const [ingestPlanMode, setIngestPlanMode] = useState<IngestPlanMode>("individual");
  const [screeningQuery, setScreeningQuery] = useState("");
  const [screeningSelectedOnly, setScreeningSelectedOnly] = useState(false);
  const [screeningCustomsFilters, setScreeningCustomsFilters] = useState<string[]>([]);
  const [screeningCaseTypeFilters, setScreeningCaseTypeFilters] = useState<string[]>([]);
  const [screeningCaseNatureFilters, setScreeningCaseNatureFilters] = useState<string[]>([]);
  const [analysisPlanSelections, setAnalysisPlanSelections] = useState<Record<string, string[]>>({});
  const [remoteImportProgress, setRemoteImportProgress] = useState({ completed: 0, total: 0 });
  const [itemQuery, setItemQuery] = useState("");
  const [searchedItems, setSearchedItems] = useState<CaseFindingItem[]>([]);
  const [isSearchingItems, setIsSearchingItems] = useState(false);
  const [selectedItemId, setSelectedItemId] = useState<string | null>(null);
  const [selectedItemDetail, setSelectedItemDetail] = useState<CaseFindingItemDetail | null>(null);
  const [isLoadingItemDetail, setIsLoadingItemDetail] = useState(false);
  const [selectedTaskIds, setSelectedTaskIds] = useState<string[]>([]);
  const [taskStatusFilter, setTaskStatusFilter] = useState<TaskStatusFilter>("all");
  const [isEnqueueingTasks, setIsEnqueueingTasks] = useState(false);
  const [isDeletingTasks, setIsDeletingTasks] = useState(false);
  const [isClearingCompletedTasks, setIsClearingCompletedTasks] = useState(false);
  const [highlightedTaskId, setHighlightedTaskId] = useState<string | null>(null);
  const [selectedFetchConnectorId, setSelectedFetchConnectorId] = useState("");
  const [actionSettingsFetchConnectorId, setActionSettingsFetchConnectorId] = useState("");
  const [runtimeOrigin, setRuntimeOrigin] = useState("");
  const [promptPreviewTarget, setPromptPreviewTarget] = useState<PromptPreviewTarget | null>(null);
  const [analysisPromptDrafts, setAnalysisPromptDrafts] = useState<Record<string, string>>({});
  const [foregroundTaskEntry, setForegroundTaskEntry] = useState<{
    taskId: string;
    title: string;
    status: string;
    updatedAt: string;
  } | null>(null);
  const taskFingerprintsRef = useRef<Set<string>>(new Set());
  const flashTimerRef = useRef<number | null>(null);
  const handoffTriggerRef = useRef<{ taskId: string; triggeredAt: number } | null>(null);
  const taskHighlightTimerRef = useRef<number | null>(null);
  const taskCardRefs = useRef<Record<string, HTMLDivElement | null>>({});
  const hasRestoredWorkbenchStateRef = useRef(false);
  const hasOpenedActionSetupRef = useRef(false);
  const [copiedConnectorId, setCopiedConnectorId] = useState<string | null>(null);

  const currentActionDataSourceSelection = useMemo<CaseFindingActionDataSourceSelection>(() => ({
    selectedDbSourceIds: selectedDatabaseSourceIds.map((item) => String(item || "").trim()).filter(Boolean),
    allowFilesOnly: Boolean(dataSourceSelectionState?.allowFilesOnly),
    generateContext: dataSourceSelectionState?.generateContext !== false,
  }), [dataSourceSelectionState?.allowFilesOnly, dataSourceSelectionState?.generateContext, selectedDatabaseSourceIds]);

  const actionProfiles = useMemo(
    () => Array.isArray(config.action_profiles) ? config.action_profiles : [],
    [config.action_profiles],
  );

  const currentActionProfile = useMemo(() => {
    const activeActionId = String(config.active_action_id || "").trim();
    if (!activeActionId) {
      return null;
    }
    return actionProfiles.find((profile) => profile.id === activeActionId) || null;
  }, [actionProfiles, config.active_action_id]);

  const currentActionName = String(currentActionProfile?.name || config.action_settings_name || "").trim();
  const currentActionDisplayName = currentActionName || "未命名行动";
  const hasCurrentActionConfigured = Boolean(String(config.active_action_id || "").trim() && currentActionName);
  const activePromptSkeleton = useMemo(() => resolveActivePromptSkeleton(config), [config]);
  const activePromptSkeletonLines = useMemo(() => skeletonContentToLines(activePromptSkeleton.content), [activePromptSkeleton.content]);
  const promptThemeWeights = useMemo(() => normalizePromptThemeWeights(config.prompt_theme_weights), [config.prompt_theme_weights]);

  const getRemotePlanTargetKey = (itemId: string) => `remote:${itemId}`;
  const batchRemotePlanTargetKey = "remote:batch";
  const manualPlanTargetKey = "manual";

  const resolveRemotePlanTargetKey = (itemId: string) => {
    if (!itemId) {
      return ingestPlanMode === "batch" ? batchRemotePlanTargetKey : "";
    }
    return ingestPlanMode === "batch" ? batchRemotePlanTargetKey : getRemotePlanTargetKey(itemId);
  };

  const getSelectedAnalysisPlanIds = (targetKey: string) => {
    const selectedIds = analysisPlanSelections[targetKey];
    return selectedIds?.length ? selectedIds : DEFAULT_ANALYSIS_PLAN_OPTION_IDS;
  };

  const getSelectedAnalysisPlanOptions = (targetKey: string) => {
    const selectedIds = new Set(getSelectedAnalysisPlanIds(targetKey));
    return ANALYSIS_PLAN_OPTIONS.filter((option) => selectedIds.has(option.id));
  };

  const buildAnalysisPlanPayload = (targetKey: string) => {
    const selectedOptions = getSelectedAnalysisPlanOptions(targetKey);
    return {
      option_ids: selectedOptions.map((option) => option.id),
      option_titles: selectedOptions.map((option) => option.title),
      option_prompts: selectedOptions.map((option) => `${option.title}：${option.prompt}`),
    };
  };

  const setAnalysisPlanTargetSelection = (targetKey: string, optionIds: string[]) => {
    const normalized = optionIds.filter((optionId) => ANALYSIS_PLAN_OPTIONS.some((option) => option.id === optionId));
    setAnalysisPlanSelections((prev) => ({
      ...prev,
      [targetKey]: normalized.length ? Array.from(new Set(normalized)) : DEFAULT_ANALYSIS_PLAN_OPTION_IDS,
    }));
  };

  const toggleAnalysisPlanOption = (targetKey: string, optionId: string, checked: boolean) => {
    const current = new Set(getSelectedAnalysisPlanIds(targetKey));
    if (checked) current.add(optionId);
    else current.delete(optionId);
    setAnalysisPlanTargetSelection(targetKey, Array.from(current));
  };

  const selectAllAnalysisPlanOptions = (targetKey: string) => {
    setAnalysisPlanTargetSelection(targetKey, DEFAULT_ANALYSIS_PLAN_OPTION_IDS);
  };

  const enabledConnectorCount = useMemo(
    () => config.source_connectors.filter((connector) => connector.enabled).length,
    [config.source_connectors],
  );

  const selectedDatabaseSourceLabels = useMemo(
    () => extractSelectedDatabaseSourceLabels(selectedDatabaseSources, 4),
    [selectedDatabaseSources],
  );

  const promptPreviewBlueprint = useMemo(() => {
    if (!promptPreviewTarget) return null;
    if (promptPreviewTarget.kind === "remote") {
      const targetKey = promptPreviewTarget.targetKey || getRemotePlanTargetKey(promptPreviewTarget.item.id);
      return buildPreviewCaseSourceBlueprint(promptPreviewTarget.item, {
        dataSources: selectedDatabaseSourceLabels,
        analysisPrinciples,
        promptThemeWeights,
        selectedPlanOptions: getSelectedAnalysisPlanOptions(targetKey),
        commonSkeletonLines: activePromptSkeletonLines,
      });
    }
    const targetKey = `local:${promptPreviewTarget.item.id}`;
    return buildCaseSourceBlueprint(promptPreviewTarget.item, {
      dataSources: selectedDatabaseSourceLabels,
      analysisPrinciples,
      promptThemeWeights,
      selectedPlanOptions: getSelectedAnalysisPlanOptions(targetKey),
      commonSkeletonLines: activePromptSkeletonLines,
    });
  }, [activePromptSkeletonLines, analysisPlanSelections, analysisPrinciples, promptPreviewTarget, promptThemeWeights, selectedDatabaseSourceLabels]);

  const fetchConnectors = useMemo(
    () => config.source_connectors.filter((connector) => String(connector.type || "") === "fetch"),
    [config.source_connectors],
  );

  const activeFetchConnector = useMemo(() => {
    if (!fetchConnectors.length) return null;
    if (selectedFetchConnectorId) {
      const matched = fetchConnectors.find((connector) => connector.id === selectedFetchConnectorId);
      if (matched) return matched;
    }
    return fetchConnectors.find((connector) => connector.enabled) || fetchConnectors[0] || null;
  }, [fetchConnectors, selectedFetchConnectorId]);

  const actionSettingsConfig = actionSettingsDraft || config;
  const actionSettingsPromptSkeletons = useMemo(
    () => normalizePromptSkeletons(actionSettingsConfig.prompt_skeletons),
    [actionSettingsConfig.prompt_skeletons],
  );
  const actionSettingsPromptSkeleton = useMemo(
    () => resolveActivePromptSkeleton(actionSettingsConfig),
    [actionSettingsConfig],
  );
  const actionSettingsPromptThemeWeights = useMemo(
    () => normalizePromptThemeWeights(actionSettingsConfig.prompt_theme_weights),
    [actionSettingsConfig.prompt_theme_weights],
  );
  const hasConnectedQueueDataSource = selectedDatabaseSources.length > 0;
  const normalizedUsername = useMemo(() => {
    const text = String(username || "default").trim();
    const safe = text.replace(/[^A-Za-z0-9_.-]+/g, "_");
    return safe || "default";
  }, [username]);
  const executionMode = normalizeExecutionMode(config.execution_mode);
  const actionSettingsFetchConnectors = useMemo(
    () => actionSettingsConfig.source_connectors.filter((connector) => String(connector.type || "") === "fetch"),
    [actionSettingsConfig.source_connectors],
  );

  const actionSettingsFetchConnector = useMemo(() => {
    if (!actionSettingsFetchConnectors.length) return null;
    if (actionSettingsFetchConnectorId) {
      const matched = actionSettingsFetchConnectors.find((connector) => connector.id === actionSettingsFetchConnectorId);
      if (matched) return matched;
    }
    return actionSettingsFetchConnectors.find((connector) => connector.enabled) || actionSettingsFetchConnectors[0] || null;
  }, [actionSettingsFetchConnectors, actionSettingsFetchConnectorId]);

  const actionSettingsWebhookConnector = useMemo(
    () => actionSettingsConfig.source_connectors.find((connector) => connector.type === "webhook") || null,
    [actionSettingsConfig.source_connectors],
  );

  const actionSettingsProfileSelectionValue = useMemo(
    () => actionProfiles.some((profile) => profile.id === actionSettingsProfileId) ? actionSettingsProfileId : "__new__",
    [actionProfiles, actionSettingsProfileId],
  );

  const openDraftForExistingAction = useCallback((profile: CaseFindingActionProfile) => {
    const nextDraft = cloneCaseFindingConfig({
      ...cloneCaseFindingRuntimeConfig(profile.config),
      action_settings_name: profile.name,
      active_action_id: profile.id,
      action_profiles: actionProfiles,
    });
    setActionSettingsDraft(nextDraft);
    setActionSettingsName(profile.name);
    setActionSettingsProfileId(profile.id);
    setActionDataSourceSelectionDraft({
      selectedDbSourceIds: [...(profile.selected_db_source_ids || [])],
      allowFilesOnly: Boolean(profile.allow_files_only),
      generateContext: profile.generate_context !== false,
    });
  }, [actionProfiles]);

  const openDraftForNewAction = useCallback(() => {
    const nextProfileId = createCaseFindingActionProfileId();
    setActionSettingsDraft(cloneCaseFindingConfig({
      ...emptyConfig,
      active_action_id: nextProfileId,
      action_profiles: actionProfiles,
    }));
    setActionSettingsName("");
    setActionSettingsProfileId(nextProfileId);
    setActionDataSourceSelectionDraft({
      selectedDbSourceIds: [...currentActionDataSourceSelection.selectedDbSourceIds],
      allowFilesOnly: currentActionDataSourceSelection.allowFilesOnly,
      generateContext: currentActionDataSourceSelection.generateContext,
    });
  }, [actionProfiles, currentActionDataSourceSelection.allowFilesOnly, currentActionDataSourceSelection.generateContext, currentActionDataSourceSelection.selectedDbSourceIds]);

  const openActionSettings = useCallback((options?: { forceSetup?: boolean; createNew?: boolean }) => {
    const forceSetup = Boolean(options?.forceSetup);
    setIsActionSetupRequired(forceSetup);
    if (options?.createNew) {
      openDraftForNewAction();
      setIsActionSettingsOpen(true);
      return;
    }

    if (currentActionProfile) {
      openDraftForExistingAction(currentActionProfile);
      setIsActionSettingsOpen(true);
      return;
    }

    const activeActionId = String(config.active_action_id || "").trim() || createCaseFindingActionProfileId();
    setActionSettingsDraft(cloneCaseFindingConfig({
      ...config,
      active_action_id: activeActionId,
      action_profiles: actionProfiles,
    }));
    setActionSettingsName(String(config.action_settings_name || "").trim());
    setActionSettingsProfileId(activeActionId);
    setActionDataSourceSelectionDraft({
      selectedDbSourceIds: [...currentActionDataSourceSelection.selectedDbSourceIds],
      allowFilesOnly: currentActionDataSourceSelection.allowFilesOnly,
      generateContext: currentActionDataSourceSelection.generateContext,
    });
    setIsActionSettingsOpen(true);
  }, [actionProfiles, config, currentActionDataSourceSelection.allowFilesOnly, currentActionDataSourceSelection.generateContext, currentActionDataSourceSelection.selectedDbSourceIds, currentActionProfile, openDraftForExistingAction, openDraftForNewAction]);

  const closeActionSettings = useCallback(() => {
    if (isActionSetupRequired) {
      return;
    }
    setIsActionSettingsOpen(false);
    setActionSettingsDraft(null);
    setActionSettingsFetchConnectorId("");
    setActionSettingsName(currentActionName);
    setActionSettingsProfileId(String(config.active_action_id || "").trim());
    setActionDataSourceSelectionDraft({
      selectedDbSourceIds: [...currentActionDataSourceSelection.selectedDbSourceIds],
      allowFilesOnly: currentActionDataSourceSelection.allowFilesOnly,
      generateContext: currentActionDataSourceSelection.generateContext,
    });
  }, [config.active_action_id, currentActionDataSourceSelection.allowFilesOnly, currentActionDataSourceSelection.generateContext, currentActionDataSourceSelection.selectedDbSourceIds, currentActionName, isActionSetupRequired]);

  const syncActionDataSourcesFromCurrentSelection = () => {
    setActionDataSourceSelectionDraft({
      selectedDbSourceIds: [...currentActionDataSourceSelection.selectedDbSourceIds],
      allowFilesOnly: currentActionDataSourceSelection.allowFilesOnly,
      generateContext: currentActionDataSourceSelection.generateContext,
    });
  };

  const handleActionProfileSelectionChange = (value: string) => {
    if (value === "__new__") {
      openDraftForNewAction();
      return;
    }
    const matchedProfile = actionProfiles.find((profile) => profile.id === value);
    if (!matchedProfile) {
      return;
    }
    openDraftForExistingAction(matchedProfile);
  };

  const saveConfig = () => {
    openActionSettings();
  };

  const requestQueueDataSourceSelection = useCallback((stageLabel: string) => {
    if (hasConnectedQueueDataSource) {
      return false;
    }
    const notice = `${stageLabel}前，请先明确此轮队列任务要使用的数据源。`;
    setMessage(notice);
    onRequireDatabaseSourceSelection?.(notice);
    return true;
  }, [hasConnectedQueueDataSource, onRequireDatabaseSourceSelection]);

  useEffect(() => {
    if (!fetchConnectors.length) {
      if (selectedFetchConnectorId) setSelectedFetchConnectorId("");
      return;
    }
    if (selectedFetchConnectorId && fetchConnectors.some((connector) => connector.id === selectedFetchConnectorId)) {
      return;
    }
    const nextConnector = fetchConnectors.find((connector) => connector.enabled) || fetchConnectors[0];
    if (nextConnector?.id) setSelectedFetchConnectorId(nextConnector.id);
  }, [fetchConnectors, selectedFetchConnectorId]);

  useEffect(() => {
    if (!isActionSettingsOpen) return;
    if (!actionSettingsFetchConnectors.length) {
      if (actionSettingsFetchConnectorId) setActionSettingsFetchConnectorId("");
      return;
    }
    if (actionSettingsFetchConnectorId && actionSettingsFetchConnectors.some((connector) => connector.id === actionSettingsFetchConnectorId)) {
      return;
    }
    const nextConnector = actionSettingsFetchConnectors.find((connector) => connector.enabled) || actionSettingsFetchConnectors[0];
    if (nextConnector?.id) setActionSettingsFetchConnectorId(nextConnector.id);
  }, [actionSettingsFetchConnectorId, actionSettingsFetchConnectors, isActionSettingsOpen]);

  const showFlashNotice = (text: string, tone: "info" | "success" | "error" = "info") => {
    if (typeof window === "undefined") return;
    if (flashTimerRef.current) {
      window.clearTimeout(flashTimerRef.current);
    }
    const id = Date.now();
    setFlashNotice({ id, text, tone });
    flashTimerRef.current = window.setTimeout(() => {
      setFlashNotice((current) => (current?.id === id ? null : current));
      flashTimerRef.current = null;
    }, 2200);
  };

  const resolveWorkspacePathToUrl = (rawPath: string, options: { directory?: boolean } = {}): string => {
    const input = String(rawPath || "").trim();
    if (!input) return "";
    if (/^https?:\/\//i.test(input)) {
      return input;
    }

    const toPosix = (value: string) => value.replace(/\\/g, "/");
    const base = String(API_CONFIG.FILE_SERVER_BASE || "/workspace-files").replace(/\/+$/, "") || "/workspace-files";
    const normalizedInput = toPosix(input);
    let relativePath = "";

    if (normalizedInput.startsWith("/workspace-files/")) {
      relativePath = normalizedInput.replace(/^\/workspace-files\//, "");
    } else if (normalizedInput.startsWith("workspace-files/")) {
      relativePath = normalizedInput.replace(/^workspace-files\//, "");
    } else if (normalizedInput.startsWith("/workspace/")) {
      relativePath = normalizedInput.replace(/^\/workspace\//, "");
    } else if (normalizedInput.startsWith("workspace/")) {
      relativePath = normalizedInput.replace(/^workspace\//, "");
    } else if (/^[A-Za-z]:\//.test(normalizedInput) || normalizedInput.startsWith("/")) {
      const marker = "/workspace/";
      const markerIndex = normalizedInput.indexOf(marker);
      relativePath = markerIndex >= 0
        ? normalizedInput.slice(markerIndex + marker.length)
        : normalizedInput.replace(/^\/+/, "");
    } else if (normalizedInput.startsWith(`${normalizedUsername}/`)) {
      relativePath = normalizedInput;
    } else {
      relativePath = `${normalizedUsername}/case_finding/${normalizedInput.replace(/^\/+/, "")}`;
    }

    const finalRelative = options.directory ? getPathDirectory(relativePath) : relativePath;
    if (!finalRelative) return "";

    const normalizedRelative = finalRelative.split("/").map((segment) => encodeURIComponent(segment)).join("/");
    return `${base}/${normalizedRelative}`;
  };

  const openWorkspacePath = (
    rawPath: string,
    options: {
      directory?: boolean;
      emptyMessage?: string;
      notice?: string;
    } = {},
  ) => {
    const url = resolveWorkspacePathToUrl(rawPath, { directory: options.directory });
    if (!url) {
      setMessage(options.emptyMessage || "路径为空，无法打开");
      return;
    }
    window.open(url, "_blank", "noopener,noreferrer");
    if (options.notice) {
      showFlashNotice(options.notice, "success");
    }
  };

  const updateActionSettingsDraft = (updater: (current: CaseFindingConfig) => CaseFindingConfig) => {
    setActionSettingsDraft((current) => updater(cloneCaseFindingConfig(current || config)));
  };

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
    const normalized = normalizeCaseFindingConfig(payload.config || nextConfig);
    const merged = mergePresetConnectors(Array.isArray(normalized.source_connectors) ? normalized.source_connectors : []);
    return { ...normalized, source_connectors: merged.connectors };
  };

  const displayItems = useMemo(
    () => (itemQuery.trim() ? searchedItems : overview?.latest_items || []),
    [itemQuery, overview?.latest_items, searchedItems],
  );

  const remotePreviewItems = useMemo(() => remotePreview?.items || [], [remotePreview]);

  const screeningRemoteItems = useMemo(() => {
    const keyword = screeningQuery.trim().toLowerCase();
    return remotePreviewItems.filter((item) => {
      if (screeningSelectedOnly && !selectedRemoteIds.includes(item.id)) {
        return false;
      }

      if (screeningCustomsFilters.length && !screeningCustomsFilters.some((value) => value === item.customs_level1 || value === item.customs_level2)) {
        return false;
      }

      if (screeningCaseTypeFilters.length && !screeningCaseTypeFilters.includes(String(item.case_type || ""))) {
        return false;
      }

      if (!keyword) {
        return true;
      }

      const haystack = [
        item.title,
        item.summary,
        item.content,
        item.case_no,
        item.case_type,
        item.case_nature,
        item.customs_level1,
        item.customs_level2,
        ...(item.quick_tags || []),
      ]
        .filter(Boolean)
        .join(" ")
        .toLowerCase();

      return haystack.includes(keyword);
    });
  }, [remotePreviewItems, screeningCaseTypeFilters, screeningCustomsFilters, screeningQuery, screeningSelectedOnly, selectedRemoteIds]);

  const allScreeningRemoteSelected = useMemo(
    () => screeningRemoteItems.length > 0 && screeningRemoteItems.every((item) => selectedRemoteIds.includes(item.id)),
    [screeningRemoteItems, selectedRemoteIds],
  );

  const selectedRemoteItems = useMemo(
    () => remotePreviewItems.filter((item) => selectedRemoteIds.includes(item.id)),
    [remotePreviewItems, selectedRemoteIds],
  );

  const sourceStageRemoteItems = screeningRemoteItems;
  const screeningStageRemoteItems = selectedRemoteItems.length ? selectedRemoteItems : remotePreviewItems;
  const activeRemoteCandidates = useMemo(() => {
    if (sourceMode !== "remote") {
      return [] as RemoteCasePreviewItem[];
    }
    if (workflowStep === "screening") {
      return screeningStageRemoteItems;
    }
    if (workflowStep === "source") {
      return sourceStageRemoteItems;
    }
    return remotePreviewItems;
  }, [remotePreviewItems, screeningStageRemoteItems, sourceMode, sourceStageRemoteItems, workflowStep]);

  const activeRemoteItem = useMemo(
    () => activeRemoteCandidates.find((item) => item.id === activeRemoteItemId) || activeRemoteCandidates[0] || null,
    [activeRemoteCandidates, activeRemoteItemId],
  );

  useEffect(() => {
    if (!selectedRemoteItems.length) {
      setActivePlanRemoteItemId(null);
      return;
    }
    setActivePlanRemoteItemId((current) => {
      if (current && selectedRemoteItems.some((item) => item.id === current)) {
        return current;
      }
      if (activeRemoteItemId && selectedRemoteItems.some((item) => item.id === activeRemoteItemId)) {
        return activeRemoteItemId;
      }
      return selectedRemoteItems[0]?.id || null;
    });
  }, [activeRemoteItemId, selectedRemoteItems]);

  const selectedRemoteCustoms = useMemo(
    () => normalizeFilterValues(activeFetchConnector?.request_params?.customs_level1 ?? [], 12),
    [activeFetchConnector?.request_params?.customs_level1],
  );

  const selectedRemoteCaseTypes = useMemo(
    () => normalizeFilterValues(activeFetchConnector?.request_params?.case_type ?? [], 12),
    [activeFetchConnector?.request_params?.case_type],
  );

  const selectedRemoteCaseNatures = useMemo(
    () => normalizeFilterValues(activeFetchConnector?.request_params?.case_nature ?? [], 12),
    [activeFetchConnector?.request_params?.case_nature],
  );

  const remoteCustomsOptions = useMemo(
    () => Array.from(new Set([
      ...selectedRemoteCustoms,
      ...collectRemoteFilterOptions(remotePreviewItems, "customs_level1"),
      ...collectRemoteFilterOptions(remotePreviewItems, "customs_level2"),
    ].filter(Boolean))).slice(0, 60),
    [remotePreviewItems, selectedRemoteCustoms],
  );

  const remoteCaseTypeOptions = useMemo(
    () => collectRemoteFilterOptions(remotePreviewItems, "case_type", selectedRemoteCaseTypes),
    [remotePreviewItems, selectedRemoteCaseTypes],
  );

  const remoteCaseNatureOptions = useMemo(
    () => collectRemoteFilterOptions(remotePreviewItems, "case_nature", selectedRemoteCaseNatures),
    [remotePreviewItems, selectedRemoteCaseNatures],
  );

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
      "4. 本系统会在推入队列前按当前已连接的数据源字段与定义，生成以案找案目标、假设和任务。",
    ].join("\n");
  };

  const loadItemDetail = async (itemId: string, silent = false) => {
    setSelectedItemId(itemId);
    if (!silent) {
      setIsLoadingItemDetail(true);
    }
    try {
      const response = await fetch(`${API_URLS.CASE_FINDING_ITEMS}/${encodeURIComponent(itemId)}?username=${encodeURIComponent(username)}`);
      const payload = await response.json().catch(() => ({}));
      if (!response.ok || payload?.success === false) {
        throw new Error(payload?.detail || payload?.message || "案件详情加载失败");
      }
      setSelectedItemDetail(payload.item || null);
    } catch (error) {
      if (!silent) {
        setMessage(error instanceof Error ? error.message : "案件详情加载失败");
      }
    } finally {
      if (!silent) {
        setIsLoadingItemDetail(false);
      }
    }
  };

  const loadOverview = async (options: { silent?: boolean } = {}) => {
    const silent = Boolean(options.silent);
    if (!silent) {
      setIsLoading(true);
      setMessage("");
    }
    try {
      const [overviewResponse, tasksResponse] = await Promise.all([
        fetch(`${API_URLS.CASE_FINDING_OVERVIEW}?username=${encodeURIComponent(username)}`),
        fetch(`${API_URLS.CASE_FINDING_TASKS}?username=${encodeURIComponent(username)}&limit=80`),
      ]);
      const payload = await overviewResponse.json().catch(() => ({}));
      if (!overviewResponse.ok || payload?.success === false) {
        throw new Error(payload?.detail || payload?.message || "以案找案状态加载失败");
      }
      const normalized = normalizeCaseFindingConfig(payload.config || {});
      const merged = mergePresetConnectors(Array.isArray(normalized.source_connectors) ? normalized.source_connectors : []);
      const localConnectorState = new Map(config.source_connectors.map((connector) => [connector.id, connector]));
      const nextConnectors = merged.connectors.map((connector) => {
        const localConnector = localConnectorState.get(connector.id);
        if (!localConnector) return connector;
        return {
          ...connector,
          request_params: {
            ...((connector.request_params && typeof connector.request_params === "object") ? connector.request_params : {}),
            ...((localConnector.request_params && typeof localConnector.request_params === "object") ? localConnector.request_params : {}),
          },
        };
      });
      const nextConfig = { ...normalized, source_connectors: nextConnectors };
      setConfig(nextConfig);
      setOverview(payload.overview || null);
      const taskPayload = await tasksResponse.json().catch(() => ({}));
      if (tasksResponse.ok && taskPayload?.success !== false && Array.isArray(taskPayload?.tasks)) {
        setTasks(taskPayload.tasks as CaseFindingTask[]);
      } else {
        setTasks(Array.isArray(payload?.overview?.latest_tasks) ? payload.overview.latest_tasks as CaseFindingTask[] : []);
      }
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
        void loadItemDetail(detailItemId, silent);
      }
    } catch (error) {
      if (!silent) {
        setMessage(error instanceof Error ? error.message : "以案找案状态加载失败");
      }
    } finally {
      if (!silent) {
        setHasLoadedInitialOverview(true);
      }
      if (!silent) {
        setIsLoading(false);
      }
    }
  };

  useEffect(() => {
    if (typeof window !== "undefined") {
      setRuntimeOrigin(window.location.origin);
    }
  }, []);

  useEffect(() => () => {
    if (flashTimerRef.current && typeof window !== "undefined") {
      window.clearTimeout(flashTimerRef.current);
    }
    if (taskHighlightTimerRef.current && typeof window !== "undefined") {
      window.clearTimeout(taskHighlightTimerRef.current);
    }
  }, []);

  useEffect(() => {
    hasRestoredWorkbenchStateRef.current = false;
    if (typeof window === "undefined") {
      hasRestoredWorkbenchStateRef.current = true;
      return;
    }
    try {
      const raw = window.sessionStorage.getItem(workbenchStateStorageKey);
      if (!raw) {
        hasRestoredWorkbenchStateRef.current = true;
        return;
      }
      const parsed = JSON.parse(raw);
      if (!parsed || typeof parsed !== "object") {
        hasRestoredWorkbenchStateRef.current = true;
        return;
      }
      const snapshot = parsed as Record<string, unknown>;
      if (snapshot.sourceMode === "remote" || snapshot.sourceMode === "manual") setSourceMode(snapshot.sourceMode);
      if (["source", "screening", "ingest", "analysis"].includes(String(snapshot.workflowStep || ""))) setWorkflowStep(snapshot.workflowStep as WorkflowStepId);
      if (typeof snapshot.manualCaseInput === "string") setManualCaseInput(snapshot.manualCaseInput);
      if (snapshot.manualAnalysis && typeof snapshot.manualAnalysis === "object") setManualAnalysis(snapshot.manualAnalysis as ManualCaseAnalysisResult);
      if (typeof snapshot.manualFeatureText === "string") setManualFeatureText(snapshot.manualFeatureText);
      if (snapshot.remotePreview && typeof snapshot.remotePreview === "object") setRemotePreview(snapshot.remotePreview as RemoteCasePreviewResult);
      if (Array.isArray(snapshot.selectedRemoteIds)) setSelectedRemoteIds(snapshot.selectedRemoteIds.map(String).filter(Boolean));
      if (typeof snapshot.activeRemoteItemId === "string") setActiveRemoteItemId(snapshot.activeRemoteItemId);
      if (typeof snapshot.activePlanRemoteItemId === "string") setActivePlanRemoteItemId(snapshot.activePlanRemoteItemId);
      if (typeof snapshot.screeningQuery === "string") setScreeningQuery(snapshot.screeningQuery);
      if (typeof snapshot.screeningSelectedOnly === "boolean") setScreeningSelectedOnly(snapshot.screeningSelectedOnly);
      if (Array.isArray(snapshot.screeningCustomsFilters)) setScreeningCustomsFilters(snapshot.screeningCustomsFilters.map(String).filter(Boolean));
      if (Array.isArray(snapshot.screeningCaseTypeFilters)) setScreeningCaseTypeFilters(snapshot.screeningCaseTypeFilters.map(String).filter(Boolean));
      if (Array.isArray(snapshot.screeningCaseNatureFilters)) setScreeningCaseNatureFilters(snapshot.screeningCaseNatureFilters.map(String).filter(Boolean));
      if (snapshot.analysisPlanSelections && typeof snapshot.analysisPlanSelections === "object") {
        const normalizedSelections: Record<string, string[]> = {};
        Object.entries(snapshot.analysisPlanSelections as Record<string, unknown>).forEach(([key, value]) => {
          if (Array.isArray(value)) normalizedSelections[key] = value.map(String).filter(Boolean);
        });
        setAnalysisPlanSelections(normalizedSelections);
      }
      if (["all", "draft", "queued", "running", "completed", "failed"].includes(String(snapshot.taskStatusFilter || ""))) setTaskStatusFilter(snapshot.taskStatusFilter as TaskStatusFilter);
      if (Array.isArray(snapshot.selectedTaskIds)) setSelectedTaskIds(snapshot.selectedTaskIds.map(String).filter(Boolean));
      if (typeof snapshot.itemQuery === "string") setItemQuery(snapshot.itemQuery);
      if (typeof snapshot.selectedItemId === "string") setSelectedItemId(snapshot.selectedItemId);
      if (snapshot.foregroundTaskEntry && typeof snapshot.foregroundTaskEntry === "object") {
        const taskEntry = snapshot.foregroundTaskEntry as Record<string, unknown>;
        const taskId = String(taskEntry.taskId || "").trim();
        if (taskId) {
          setForegroundTaskEntry({
            taskId,
            title: String(taskEntry.title || "前台任务"),
            status: String(taskEntry.status || "queued"),
            updatedAt: String(taskEntry.updatedAt || ""),
          });
        }
      }
    } catch {
      // 会话态恢复失败不影响工作台正常加载。
    } finally {
      hasRestoredWorkbenchStateRef.current = true;
    }
  }, [workbenchStateStorageKey]);

  useEffect(() => {
    if (typeof window === "undefined" || !hasRestoredWorkbenchStateRef.current) return;
    const snapshot = {
      sourceMode,
      workflowStep,
      manualCaseInput,
      manualAnalysis,
      manualFeatureText,
      remotePreview,
      selectedRemoteIds,
      activeRemoteItemId,
      activePlanRemoteItemId,
      screeningQuery,
      screeningSelectedOnly,
      screeningCustomsFilters,
      screeningCaseTypeFilters,
      screeningCaseNatureFilters,
      analysisPlanSelections,
      taskStatusFilter,
      selectedTaskIds,
      itemQuery,
      selectedItemId,
      foregroundTaskEntry,
    };
    try {
      window.sessionStorage.setItem(workbenchStateStorageKey, JSON.stringify(snapshot));
    } catch {
      // 忽略浏览器存储配额或隐私模式限制。
    }
  }, [activePlanRemoteItemId, activeRemoteItemId, analysisPlanSelections, foregroundTaskEntry, itemQuery, manualAnalysis, manualCaseInput, manualFeatureText, remotePreview, screeningCaseNatureFilters, screeningCaseTypeFilters, screeningCustomsFilters, screeningQuery, screeningSelectedOnly, selectedItemId, selectedRemoteIds, selectedTaskIds, sourceMode, taskStatusFilter, workbenchStateStorageKey, workflowStep]);

  useEffect(() => {
    if (sourceMode !== "remote") {
      setActiveRemoteItemId(null);
      return;
    }
    if (!activeRemoteCandidates.length) {
      setActiveRemoteItemId(null);
      return;
    }
    setActiveRemoteItemId((current) => (
      current && activeRemoteCandidates.some((item) => item.id === current)
        ? current
        : (activeRemoteCandidates[0]?.id || null)
    ));
  }, [activeRemoteCandidates, sourceMode]);

  useEffect(() => {
    setScreeningCustomsFilters((current) => current.filter((value) => remoteCustomsOptions.includes(value)));
    setScreeningCaseTypeFilters((current) => current.filter((value) => remoteCaseTypeOptions.includes(value)));
    setScreeningCaseNatureFilters((current) => current.filter((value) => remoteCaseNatureOptions.includes(value)));
  }, [remoteCaseNatureOptions, remoteCaseTypeOptions, remoteCustomsOptions]);

  useEffect(() => {
    void loadOverview();
  }, [reloadToken, username]);

  useEffect(() => {
    if (!hasLoadedInitialOverview || hasOpenedActionSetupRef.current) {
      return;
    }
    if (hasCurrentActionConfigured) {
      return;
    }
    hasOpenedActionSetupRef.current = true;
    openActionSettings({ forceSetup: true });
  }, [hasCurrentActionConfigured, hasLoadedInitialOverview, openActionSettings]);

  useEffect(() => {
    const timer = window.setInterval(() => {
      void loadOverview({ silent: true });
    }, 8000);
    return () => {
      window.clearInterval(timer);
    };
  }, [username, selectedItemId, itemQuery]);

  useEffect(() => {
    setSelectedTaskIds((prev) => prev.filter((taskId) => tasks.some((task) => task.id === taskId && String(task.status || "").toLowerCase() !== "running")));
  }, [tasks]);

  useEffect(() => {
    const set = new Set<string>();
    const sourceTasks = tasks.length ? tasks : (overview?.latest_tasks || []);
    for (const task of sourceTasks) {
      const fingerprint = taskCaseFingerprint(task);
      if (fingerprint) set.add(fingerprint);
    }
    taskFingerprintsRef.current = set;
  }, [overview?.latest_tasks, tasks]);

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

  const saveActionSettings = async () => {
    const nextName = actionSettingsName.trim();
    if (!nextName) {
      setMessage("请先为当前行动输入名称，再保存行动设置。");
      return;
    }

    const draft = actionSettingsDraft ? cloneCaseFindingConfig(actionSettingsDraft) : cloneCaseFindingConfig(config);
    const profileId = actionSettingsProfileId || String(draft.active_action_id || "").trim() || createCaseFindingActionProfileId();
    const duplicateProfile = actionProfiles.find((profile) => profile.id !== profileId && profile.name.trim() === nextName);
    if (duplicateProfile) {
      setMessage(`行动名称“${nextName}”已存在，请直接切换该行动或换一个名称。`);
      return;
    }

    const mergedConnectors = mergePresetConnectors(draft.source_connectors);
    const runtimeConfig = cloneCaseFindingRuntimeConfig({
      ...draft,
      source_connectors: mergedConnectors.connectors,
    });
    const nowIso = new Date().toISOString();
    const existingProfile = actionProfiles.find((profile) => profile.id === profileId) || null;
    const nextProfile: CaseFindingActionProfile = {
      id: profileId,
      name: nextName,
      selected_db_source_ids: [...actionDataSourceSelectionDraft.selectedDbSourceIds],
      allow_files_only: actionDataSourceSelectionDraft.allowFilesOnly,
      generate_context: actionDataSourceSelectionDraft.generateContext,
      created_at: existingProfile?.created_at || nowIso,
      updated_at: nowIso,
      config: runtimeConfig,
    };
    const nextProfiles = [
      nextProfile,
      ...actionProfiles.filter((profile) => profile.id !== profileId),
    ].sort((left, right) => String(right.updated_at || "").localeCompare(String(left.updated_at || "")));
    const nextConfig: CaseFindingConfig = {
      ...runtimeConfig,
      action_settings_name: nextName,
      active_action_id: profileId,
      action_profiles: nextProfiles,
    };

    setIsSaving(true);
    setMessage("");
    try {
      const persisted = await persistConfig(nextConfig);
      setConfig(persisted);
      if (onApplyActionDataSourceSelection) {
        await onApplyActionDataSourceSelection({
          selectedDbSourceIds: [...actionDataSourceSelectionDraft.selectedDbSourceIds],
          allowFilesOnly: actionDataSourceSelectionDraft.allowFilesOnly,
          generateContext: actionDataSourceSelectionDraft.generateContext,
        });
      }
      setIsActionSetupRequired(false);
      setIsActionSettingsOpen(false);
      setActionSettingsDraft(null);
      showFlashNotice(`行动“${nextName}”已保存`, "success");
    } catch (error) {
      setMessage(error instanceof Error ? error.message : "行动设置保存失败");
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
      const response = await fetch(DIRECT_MANUAL_ANALYZE_URL, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          username,
          content: normalizedContent,
          selected_database_sources: selectedDatabaseSources,
          model_provider: manualAnalyzeModelConfigs?.analysis || undefined,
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
      const analysisPlan = buildAnalysisPlanPayload(manualPlanTargetKey);
      const analysisPrompt = resolveAnalysisPromptDraft(manualPlanTargetKey, buildManualAnalysisPlanPrompt());
      const response = await fetch(API_URLS.CASE_FINDING_INGEST, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          username,
          session_id: sessionId || undefined,
          source_id: "manual-text",
          item: manualAnalysis.item,
          analysis: {
            ...manualAnalysis,
            analysis_prompt: analysisPrompt,
            selected_plan_option_ids: analysisPlan.option_ids,
            selected_plan_titles: analysisPlan.option_titles,
            selected_plan_prompts: analysisPlan.option_prompts,
          },
          analysis_plan: analysisPlan,
          analysis_prompt: analysisPrompt,
          ingest_mode: "individual",
          force_draft: true,
          selected_database_sources: selectedDatabaseSources,
          prompt_theme_weights: promptThemeWeights,
        }),
      });
      const payload = await response.json().catch(() => ({}));
      if (!response.ok || payload?.success === false) {
        throw new Error(payload?.detail || payload?.message || "案件线索推入队列失败");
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
      const similarityMessage = similaritySummary ? `，初筛候选企业：${similaritySummary}（待验证）` : "";
      setMessage(`已推入队列，生成假设 ${payload.generated_hypotheses || 0} 条、待执行任务 ${payload.generated_tasks || 0} 条，${docStoreMessage}${similarityMessage}`);
      setWorkflowStep("analysis");
    } catch (error) {
      setMessage(error instanceof Error ? error.message : "案件线索推入队列失败");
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
      const sanitizedRequestParams = (connector.request_params && typeof connector.request_params === "object")
        ? { ...connector.request_params }
        : {};
      delete sanitizedRequestParams.tags;
      const sanitizedConnector = {
        ...connector,
        request_params: sanitizedRequestParams,
      };
      const response = await fetch(`${API_URLS.CASE_FINDING_CONNECTORS}/${encodeURIComponent(connector.id)}/preview`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ username, connector: sanitizedConnector }),
      });
      const payload = await response.json().catch(() => ({}));
      if (!response.ok || payload?.success === false) {
        throw new Error(payload?.detail || payload?.message || "远端案件预览失败");
      }
      if (payload?.connector && typeof payload.connector === "object") {
        updateConnector(connector.id, payload.connector as Partial<CaseFindingConnector>);
      }
      const nextItems = Array.isArray(payload?.items) ? payload.items as RemoteCasePreviewItem[] : [];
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
        items: nextItems,
      });
      setScreeningQuery("");
      setScreeningSelectedOnly(false);
      setScreeningCustomsFilters([]);
      setScreeningCaseTypeFilters([]);
      setScreeningCaseNatureFilters([]);
      setSelectedRemoteIds([]);
      setRemoteImportProgress({ completed: 0, total: 0 });
      if (nextItems.length) {
        setWorkflowStep("source");
        setMessage("");
        showFlashNotice(`已获取 ${nextItems.length} 条远端案件`, "success");
      } else {
        setWorkflowStep("source");
        setMessage("没有符合条件的案件。请调整关键词、海关、类别或页码后重新查询。");
      }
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
      setMessage("");
      showFlashNotice("外部项目推送说明已复制", "success");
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

  const updateActionDraftConnector = (connectorId: string, patch: Partial<CaseFindingConnector>) => {
    updateActionSettingsDraft((current) => ({
      ...current,
      source_connectors: current.source_connectors.map((connector) =>
        connector.id === connectorId ? { ...connector, ...patch } : connector,
      ),
    }));
  };

  const updateActionDraftPromptSkeleton = (patch: Partial<CaseFindingPromptSkeleton>) => {
    updateActionSettingsDraft((current) => {
      const currentSkeleton = resolveActivePromptSkeleton(current);
      return upsertPromptSkeletonInRuntimeConfig(current, {
        ...currentSkeleton,
        ...patch,
        id: currentSkeleton.id,
        updated_at: new Date().toISOString(),
      });
    });
  };

  const selectActionDraftPromptSkeleton = (skeletonId: string) => {
    updateActionSettingsDraft((current) => ({
      ...current,
      active_prompt_skeleton_id: skeletonId,
    }));
  };

  const saveActionDraftPromptSkeletonAsNew = () => {
    const sourceSkeleton = actionSettingsPromptSkeleton || DEFAULT_PROMPT_SKELETON;
    const nextSkeleton: CaseFindingPromptSkeleton = {
      id: createPromptSkeletonId(),
      name: `${sourceSkeleton.name || "分析思路方法核心骨架"} 副本`,
      content: sourceSkeleton.content || DEFAULT_COMMON_PROMPT_SKELETON_CONTENT,
      updated_at: new Date().toISOString(),
    };
    updateActionSettingsDraft((current) => upsertPromptSkeletonInRuntimeConfig(current, nextSkeleton));
  };

  const resetActionDraftPromptSkeleton = () => {
    updateActionDraftPromptSkeleton({
      name: actionSettingsPromptSkeleton?.name || DEFAULT_PROMPT_SKELETON.name,
      content: DEFAULT_COMMON_PROMPT_SKELETON_CONTENT,
    });
  };

  const buildActionDraftFetchConnector = (displayIndex: number): CaseFindingConnector => ({
    id: `fetch-${Date.now().toString(36)}-${Math.random().toString(36).slice(2, 7)}`,
    name: `案件来源 ${displayIndex}`,
    type: "fetch",
    enabled: true,
    url: "",
    interval_minutes: 30,
    request_method: "GET",
    pull_mode: "batch",
    batch_size: 10,
    item_path: "items",
    auth_mode: "none",
    auth_token: "",
    auth_header_name: "Authorization",
    request_params: {
      page: 1,
      page_size: 20,
      include_raw_text: 1,
    },
    query_fields: ["title", "case_id", "case_type", "customs_level1", "quick_tags", "party_name"],
    display_fields: ["case_type", "case_nature", "customs_level1", "quick_tags", "publish_date"],
    last_status: "not_configured",
    last_run_at: "",
    last_message: "",
    last_count: 0,
  });

  const addActionDraftFetchConnector = () => {
    const existingFetchConnectors = actionSettingsConfig.source_connectors.filter((connector) => String(connector.type || "") === "fetch");
    const nextConnector = buildActionDraftFetchConnector(existingFetchConnectors.length + 1);
    updateActionSettingsDraft((current) => {
      return {
        ...current,
        source_connectors: [...current.source_connectors, nextConnector],
      };
    });
    setActionSettingsFetchConnectorId(nextConnector.id);
  };

  const removeActionDraftFetchConnector = (connectorId: string) => {
    updateActionSettingsDraft((current) => {
      const nextConnectors = current.source_connectors.filter((connector) => connector.id !== connectorId);
      return {
        ...current,
        source_connectors: nextConnectors,
      };
    });
    if (actionSettingsFetchConnectorId === connectorId) {
      setActionSettingsFetchConnectorId("");
    }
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
        if (value === "" || value == null || (Array.isArray(value) && value.length === 0)) {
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

  const setActionDraftFetchConnectorRequestParam = (key: string, value: string | number | boolean | string[]) => {
    if (!actionSettingsFetchConnector) return;
    updateActionSettingsDraft((current) => ({
      ...current,
      source_connectors: current.source_connectors.map((connector) => {
        if (connector.id !== actionSettingsFetchConnector.id) return connector;
        const currentParams = (connector.request_params && typeof connector.request_params === "object")
          ? connector.request_params
          : {};
        const nextParams: Record<string, string | number | boolean | string[]> = { ...currentParams };
        if (value === "" || value == null || (Array.isArray(value) && value.length === 0)) {
          delete nextParams[key];
        } else {
          nextParams[key] = value;
        }
        return { ...connector, request_params: nextParams };
      }),
    }));
  };

  const updateActionDraftPromptThemeWeight = (themeId: PromptThemeKey, value: number) => {
    updateActionSettingsDraft((current) => ({
      ...current,
      prompt_theme_weights: {
        ...normalizePromptThemeWeights(current.prompt_theme_weights),
        [themeId]: Math.max(0, Math.min(200, Math.round(value))),
      },
    }));
  };

  const resetActionDraftPromptThemeWeights = () => {
    updateActionSettingsDraft((current) => ({
      ...current,
      prompt_theme_weights: { ...DEFAULT_PROMPT_THEME_WEIGHTS },
    }));
  };

  const openPromptPreview = (target: PromptPreviewTarget) => {
    setPromptPreviewTarget(target);
  };

  const pushPromptToNextStep = (promptText: string, successMessage: string) => {
    if (!onApplyManualCaseAnalysis) {
      setMessage("当前入口未挂载下游回调，暂无法推送案件文本");
      return;
    }
    const normalized = String(promptText || "").trim();
    if (!normalized) {
      setMessage("当前案件未生成可推送的分析指令");
      return;
    }
    onApplyManualCaseAnalysis(normalized);
    setPromptPreviewTarget(null);
    setMessage("");
    showFlashNotice(successMessage, "success");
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
  };

  const isRemoteItemAlreadyInQueue = (item: RemoteCasePreviewItem) => (
    taskFingerprintsRef.current.has(caseFingerprint(item))
  );

  const importSingleRemoteCase = (item: RemoteCasePreviewItem) => {
    if (isRemoteItemAlreadyInQueue(item)) {
      setMessage(`该案《${normalizeCaseTitleForDisplay(item.title)}》已经在队列或目标任务清单中，无需重复推入。`);
      showFlashNotice("该案已有目标任务", "info");
      setWorkflowStep("analysis");
      setTaskStatusFilter("all");
      return;
    }
    void importRemoteCases([item]);
  };

  const toggleSelectAllRemoteCases = (items: RemoteCasePreviewItem[] = remotePreviewItems) => {
    if (!items.length) return;
    const itemIds = items.map((item) => item.id);
    const everySelected = itemIds.every((itemId) => selectedRemoteIds.includes(itemId));
    if (everySelected) {
      setSelectedRemoteIds((prev) => prev.filter((itemId) => !itemIds.includes(itemId)));
      return;
    }
    setSelectedRemoteIds((prev) => Array.from(new Set([...prev, ...itemIds])));
  };

  const openCaseReader = (payload: CaseReaderState) => {
    setReaderCase(payload);
    setIsReaderDialogOpen(true);
  };

  const buildRemotePromptBlueprint = (item: RemoteCasePreviewItem, targetKey = resolveRemotePlanTargetKey(item.id)) => {
    return buildPreviewCaseSourceBlueprint(item, {
      dataSources: selectedDatabaseSourceLabels,
      analysisPrinciples,
      promptThemeWeights,
      selectedPlanOptions: getSelectedAnalysisPlanOptions(targetKey),
      commonSkeletonLines: activePromptSkeletonLines,
    });
  };

  const buildRemoteImportRequestBody = (item: RemoteCasePreviewItem) => {
    const targetKey = resolveRemotePlanTargetKey(item.id);
    const nextBlueprint = buildRemotePromptBlueprint(item, targetKey);
    const analysisPlan = buildAnalysisPlanPayload(targetKey);
    const analysisPrompt = ingestPlanMode === "batch"
      ? nextBlueprint.promptText
      : resolveAnalysisPromptDraft(targetKey, nextBlueprint.promptText);
    return {
      username,
      session_id: sessionId || undefined,
      source_id: activeFetchConnector?.id || item.source_id || "remote-preview",
      item: item.item,
      analysis: {
        ...(item.analysis || {}),
        analysis_prompt: analysisPrompt,
        case_detail_lines: nextBlueprint.caseDetailLines,
        case_method_lines: nextBlueprint.caseMethodLines,
        case_specific_angle_lines: nextBlueprint.caseSpecificAngleLines,
        selected_plan_option_ids: analysisPlan.option_ids,
        selected_plan_titles: analysisPlan.option_titles,
        selected_plan_prompts: analysisPlan.option_prompts,
      },
      analysis_plan: analysisPlan,
      analysis_prompt: analysisPrompt,
      ingest_mode: ingestPlanMode,
      force_draft: true,
      selected_database_sources: selectedDatabaseSources,
      prompt_theme_weights: promptThemeWeights,
    };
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
      if (taskFingerprintsRef.current.has(fp) || seenThisRound.has(fp)) {
        duplicates.push(item);
        continue;
      }
      seenThisRound.add(fp);
      itemsToImport.push(item);
    }

    if (!itemsToImport.length) {
      const tip = duplicates.length === 1
        ? `该案《${duplicates[0].title}》已经在队列或目标任务清单中，已跳过重复推入。`
        : `所选 ${items.length} 条案件均已在队列或目标任务清单中，已跳过重复推入。`;
      setMessage(tip.replace(/已在本地池中/g, "已在队列或目标任务清单中"));
      return;
    }
    if (duplicates.length) {
      setMessage(`检测到 ${duplicates.length} 条案件已在队列或目标任务清单中，已自动跳过，仅推入剩余 ${itemsToImport.length} 条。`);
    }

    setIsImportingRemoteCases(true);
    setRemoteImportProgress({ completed: 0, total: itemsToImport.length });

    let importedCount = 0;
    let failedCount = 0;
    let firstFailureMessage = "";
    let generatedHypotheses = 0;
    let generatedTasks = 0;
    let existingTasks = 0;
    let lastImportedItemId = "";

    try {
      for (let index = 0; index < itemsToImport.length; index += 1) {
        const item = itemsToImport[index];
        try {
          const response = await fetch(API_URLS.CASE_FINDING_INGEST, {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify(buildRemoteImportRequestBody(item)),
          });
          const payload = await response.json().catch(() => ({}));
          if (!response.ok || payload?.success === false) {
            throw new Error(payload?.detail || payload?.message || `案件推入队列失败：${item.title}`);
          }
          importedCount += 1;
          generatedHypotheses += Number(payload?.generated_hypotheses || 0);
          generatedTasks += Number(payload?.generated_tasks || 0);
          existingTasks += Number(payload?.existing_tasks || 0);
          lastImportedItemId = String(payload?.item_id || lastImportedItemId);
          if (Number(payload?.generated_tasks || 0) > 0 || Number(payload?.existing_tasks || 0) > 0) {
            taskFingerprintsRef.current.add(caseFingerprint(item));
          }
        } catch (error) {
          failedCount += 1;
          if (!firstFailureMessage) {
            firstFailureMessage = error instanceof Error ? error.message : `案件推入队列失败：${item.title}`;
          }
        } finally {
          setRemoteImportProgress({ completed: index + 1, total: itemsToImport.length });
        }
      }

      await loadOverview();
      if (lastImportedItemId) {
        void loadItemDetail(lastImportedItemId);
      }
      setWorkflowStep("analysis");
      setTaskStatusFilter("all");
      const skipNote = duplicates.length ? `（跳过 ${duplicates.length} 条重复）` : "";
      setMessage("");
      showFlashNotice(`已推入队列 ${importedCount} 条案件${skipNote}，失败 ${failedCount} 条`, failedCount ? "info" : "success");
      if (generatedHypotheses || generatedTasks) {
        setMessage(`新增假设 ${generatedHypotheses} 条、待执行任务 ${generatedTasks} 条，当前不会立即开始分析；请在“打案”中勾选后执行队列分析。`);
      } else if (existingTasks) {
        setMessage(`所选案件已存在 ${existingTasks} 个目标任务；已切换到“打案”并显示全部任务，请直接勾选执行或查看历史状态。`);
      } else if (failedCount) {
        setMessage(firstFailureMessage || `所选案件未能推入队列，失败 ${failedCount} 条。`);
      }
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
  const monitorTasks = tasks.length ? tasks : (overview?.latest_tasks || []);
  const completedMonitorTasks = useMemo(
    () => monitorTasks.filter((task) => String(task.status || "").toLowerCase() === "completed"),
    [monitorTasks],
  );
  const reportTasks = useMemo(
    () => completedMonitorTasks.filter((task) => {
      return (
        Boolean(task.delivery_dir)
        || Boolean(task.output_path)
        || (Array.isArray(task.artifacts) && task.artifacts.length > 0)
      );
    }),
    [completedMonitorTasks],
  );
  const progressTasks = useMemo(
    () => monitorTasks.filter((task) => String(task.status || "").toLowerCase() !== "completed"),
    [monitorTasks],
  );
  const taskStatusCounts = useMemo(() => {
    const counts: Record<TaskStatusFilter, number> = { all: monitorTasks.length, draft: 0, queued: 0, running: 0, completed: completedMonitorTasks.length, failed: 0 };
    monitorTasks.forEach((task) => {
      const normalized = String(task.status || "").toLowerCase();
      if (normalized === "new") counts.queued += 1;
      else if (normalized === "updated") counts.draft += 1;
      else if (["draft", "queued", "running", "completed", "failed"].includes(normalized)) counts[normalized as TaskStatusFilter] += 1;
    });
    return counts;
  }, [completedMonitorTasks.length, monitorTasks]);
  const filteredMonitorTasks = useMemo(() => {
    if (taskStatusFilter === "all") return monitorTasks;
    if (taskStatusFilter === "completed") return completedMonitorTasks;
    return progressTasks.filter((task) => {
      const normalized = String(task.status || "").toLowerCase();
      if (taskStatusFilter === "queued") return normalized === "queued" || normalized === "new";
      if (taskStatusFilter === "draft") return normalized === "draft" || normalized === "updated";
      return normalized === taskStatusFilter;
    });
  }, [completedMonitorTasks, monitorTasks, progressTasks, taskStatusFilter]);
  const queueSelectableTasks = filteredMonitorTasks.filter((task) => ["draft", "failed", "updated"].includes(String(task.status || "").toLowerCase()));
  const allTaskMap = useMemo(
    () => new Map(monitorTasks.map((task) => [task.id, task])),
    [monitorTasks],
  );
  const enqueueReadyTaskIds = useMemo(
    () => selectedTaskIds.filter((taskId) => {
      const task = allTaskMap.get(taskId);
      const normalized = String(task?.status || "").toLowerCase();
      return ["draft", "updated", "failed"].includes(normalized);
    }),
    [allTaskMap, selectedTaskIds],
  );
  const deletableTaskIds = useMemo(
    () => selectedTaskIds.filter((taskId) => {
      const task = allTaskMap.get(taskId);
      if (!task) return false;
      const normalized = String(task.status || "").toLowerCase();
      return normalized !== "running";
    }),
    [allTaskMap, selectedTaskIds],
  );

  useEffect(() => {
    setForegroundTaskEntry((previous) => {
      if (!previous) return previous;
      const matchedTask = monitorTasks.find((task) => task.id === previous.taskId);
      if (!matchedTask) return previous;
      const nextStatus = String(matchedTask.status || previous.status || "queued");
      const nextUpdatedAt = String(matchedTask.updated_at || matchedTask.created_at || previous.updatedAt || "");
      const nextTitle = String(matchedTask.title || previous.title || "前台任务");
      if (nextStatus === previous.status && nextUpdatedAt === previous.updatedAt && nextTitle === previous.title) {
        return previous;
      }
      return {
        ...previous,
        status: nextStatus,
        updatedAt: nextUpdatedAt,
        title: nextTitle,
      };
    });
  }, [monitorTasks]);

  const loadItemDetailForHandoff = async (itemId: string): Promise<CaseFindingItemDetail | null> => {
    const normalizedItemId = String(itemId || "").trim();
    if (!normalizedItemId) {
      return null;
    }
    if (selectedItemDetail && String(selectedItemDetail.id || "").trim() === normalizedItemId) {
      return selectedItemDetail;
    }
    try {
      const response = await fetch(`${API_URLS.CASE_FINDING_ITEMS}/${encodeURIComponent(normalizedItemId)}?username=${encodeURIComponent(username)}`);
      const payload = await response.json().catch(() => ({}));
      if (!response.ok || payload?.success === false || !payload?.item || typeof payload.item !== "object") {
        return null;
      }
      return payload.item as CaseFindingItemDetail;
    } catch {
      return null;
    }
  };

  const buildStructuredHandoffPrompt = (sections: Array<{
    title: string;
    groups: Array<{
      title: string;
      lines: string[];
    }>;
  }>) => {
    const numerals = ["一", "二", "三", "四", "五", "六", "七", "八", "九", "十"] as const;
    return sections
      .map((section, sectionIndex) => {
        const groups = section.groups
          .map((group, groupIndex) => {
            const lines = dedupePromptLines(group.lines, 6);
            if (!lines.length) return "";
            return [
              `（${numerals[groupIndex] || `${groupIndex + 1}` }）${group.title}`,
              ...lines.map((line, lineIndex) => `${lineIndex + 1}. ${line}`),
            ].join("\n");
          })
          .filter(Boolean);
        if (!groups.length) return "";
        return [
          `${numerals[sectionIndex] || `${sectionIndex + 1}` }、${section.title}`,
          ...groups,
        ].join("\n");
      })
      .filter(Boolean)
      .join("\n\n");
  };

  const buildTaskHandoffPrompt = async (task: CaseFindingTask) => {
    const normalizedTaskStatus = String(task.status || "").toLowerCase();
    const canReuseHistoricalOutputs = normalizedTaskStatus === "completed";
    const itemId = String(task.item_id || "").trim();
    const detail = itemId ? await loadItemDetailForHandoff(itemId) : null;
    const detailPayload = detail?.payload || {};
    const detailAnalysis = detail?.analysis && typeof detail.analysis === "object"
      ? detail.analysis
      : null;
    const sourceContext = detail?.source_meta?.source_context || detailAnalysis?.source_context;
    const similarityMatches = Array.isArray(detail?.similarity?.matches) ? detail.similarity.matches : [];
    const artifacts = canReuseHistoricalOutputs && Array.isArray(task.artifacts) ? task.artifacts : [];
    const artifactLines = artifacts
      .map((artifact) => {
        const path = String(artifact.display_path || artifact.path || "").trim();
        if (!path) return "";
        const format = String(artifact.format || "file").toUpperCase();
        return `${path}（${format}）`;
      })
      .filter(Boolean)
      .slice(0, 4);

    const taskTargetKey = detail ? `local:${detail.id}` : "";
    const blueprint = detail
      ? buildCaseSourceBlueprint(detail, {
          dataSources: selectedDatabaseSourceLabels,
          analysisPrinciples,
          promptThemeWeights,
          selectedPlanOptions: taskTargetKey ? getSelectedAnalysisPlanOptions(taskTargetKey) : undefined,
          commonSkeletonLines: activePromptSkeletonLines,
        })
      : null;

    const riskSignals = normalizeStringArray(detailAnalysis?.risk_signals, 4);
    const behaviorFeatures = normalizeStringArray(detailAnalysis?.behavior_features, 3);
    const analysisTargets = normalizeStringArray(detailAnalysis?.analysis_targets, 3);
    const dimensions = normalizeStringArray(detailAnalysis?.dimensions, 3);
    const detailSummaryRaw = detail
      ? firstNonEmptyText(detail.summary, detailPayload["summary"], detailPayload["content"])
      : "";
    const detailSummary = detailSummaryRaw ? summarizeCaseGist(detailSummaryRaw, 150) : "";
    const caseType = detail ? firstNonEmptyText(detail.case_type, detailPayload["case_type"]) : "";
    const caseNature = detail ? firstNonEmptyText(detail.case_nature, detailPayload["case_nature"]) : "";
    const caseNo = detail ? firstNonEmptyText(detail.case_no, detailPayload["case_no"], detailPayload["case_id"]) : "";
    const customsLine = detail
      ? [firstNonEmptyText(detail.customs_level1, detailPayload["customs_level1"]), firstNonEmptyText(detail.customs_level2, detailPayload["customs_level2"])]
        .filter(Boolean)
        .join(" / ")
      : "";
    const quickTags = normalizeStringArray(detailPayload["quick_tags"] ?? detail?.quick_tags, 6);
    const illegalGoods = dedupePromptLines([
      ...normalizeStringArray(detailPayload["illegal_goods"], 4),
      firstNonEmptyText(detailPayload["goods_name"], detailPayload["commodity"]),
    ], 4);
    const subject = firstNonEmptyText(detailPayload["party_name"], detailPayload["enterprise"], detailPayload["importer"], detailPayload["consignee"]);
    const detailGist = detail
      ? buildCaseGist({
          payload: detailPayload,
          fallbackText: firstNonEmptyText(detail.summary, detailPayload["summary"], detailPayload["content"]),
          caseType,
          caseNature,
        })
      : "";
    const taskTitle = normalizeText(task.title) || "未命名任务";
    const taskCaseTitle = normalizeText(task.case_title);
    const taskTarget = normalizeText(task.target);
    const taskObjective = normalizeText(stripPrefilledSimilarityDirective(String(task.objective || "")));
    const progressPercent = typeof task.progress === "number" ? `${Math.max(0, Math.min(100, task.progress))}%` : "";
    const activeThemeCandidates = blueprint?.thematicCandidates.filter((candidate) => candidate.active).slice(0, 3) || [];
    const selectedPlanOptions = taskTargetKey ? getSelectedAnalysisPlanOptions(taskTargetKey).slice(0, 3) : [];
    const reportFormats = Array.isArray(task.report_formats) ? task.report_formats : [];

    return buildStructuredHandoffPrompt([
      {
        title: "任务接管边界",
        groups: [
          {
            title: "任务身份",
            lines: [
              `任务标题：${taskTitle}`,
              taskCaseTitle ? `关联案件：${taskCaseTitle}` : "",
              `当前状态：${statusLabel(task.status)}${task.stage ? `；当前环节为${task.stage}` : ""}`,
              `优先级：${task.priority}`,
            ],
          },
          {
            title: "接管原则",
            lines: [
              "立即开启新的分析事务，不沿用上一会话的聊天内容。",
              "继续使用当前已经连接的数据源，不要求重复配置数据源。",
              "先接管现有任务目标与证据链，再决定是补证、延伸筛查还是修正结论。",
              "不要机械复述案件原文，先把任务转写成可执行的核查路径。",
            ],
          },
        ],
      },
      {
        title: "案件核心与本轮目标",
        groups: [
          {
            title: "案件锚点",
            lines: [
              caseNo ? `案件编号：${caseNo}` : "",
              [caseType, caseNature].filter(Boolean).join(" / ") ? `案件类型：${[caseType, caseNature].filter(Boolean).join(" / ")}` : "",
              customsLine ? `涉关范围：${customsLine}` : "",
              subject ? `核心主体：${subject}` : "",
              illegalGoods.length ? `重点商品：${illegalGoods.join("、")}` : "",
              quickTags.length ? `快速标签：${quickTags.join("、")}` : "",
              detailGist ? `一句话案情：${detailGist}` : detailSummary ? `案件摘要：${detailSummary}` : "",
            ],
          },
          {
            title: "本轮目标",
            lines: [
              taskObjective ? `优先完成：${taskObjective}` : "",
              taskTarget && taskTarget !== taskObjective ? `目标补充：${taskTarget}` : "",
              analysisTargets.length ? `优先方向：${analysisTargets.join("、")}` : "",
              activeThemeCandidates.length ? `优先主轴：${activeThemeCandidates.map((candidate) => candidate.label).join("、")}` : "",
              selectedPlanOptions.length ? `执行抓手：${selectedPlanOptions.map((option) => option.title).join("、")}` : "",
              !taskObjective && !taskTarget ? "先把案件锚点翻译成可执行的分析目标、核查顺序和证据链。" : "",
            ],
          },
          {
            title: "当前进展",
            lines: [
              task.progress_label ? `当前进展：${task.progress_label}` : "",
              progressPercent ? `当前进度：${progressPercent}` : "",
              normalizedTaskStatus !== "queued" && normalizedTaskStatus !== "draft" && task.result_summary ? `已有结论：${summarizeCaseGist(task.result_summary, 140)}` : "",
              normalizedTaskStatus !== "queued" && normalizedTaskStatus !== "draft" && task.last_error ? `待补问题：${summarizeCaseGist(task.last_error, 140)}` : "",
              !task.progress_label && !progressPercent && !task.result_summary && !task.last_error ? "当前尚未沉淀出足够稳定的阶段性结论，需要先复核现有证据链。" : "",
            ],
          },
        ],
      },
      {
        title: "数据抓手与现有素材",
        groups: [
          {
            title: "可直接使用的数据与抓手",
            lines: [
              selectedDatabaseSourceLabels.length
                ? `当前可直接使用的数据源：${selectedDatabaseSourceLabels.join("、")}`
                : "当前可直接使用的数据源：沿用 HOME 中已连接的数据源；若字段不足，先明确缺口。",
              ...extractTargetHintLines(sourceContext, 2).map((line) => `优先抓手：${line}`),
              dimensions.length ? `重点维度：${dimensions.join("、")}` : "",
            ],
          },
          {
            title: "风险线索与相似指向",
            lines: [
              ...riskSignals.map((line) => `风险信号：${line}`),
              ...behaviorFeatures.map((line) => `行为特征：${line}`),
              ...extractSimilarityHintLines(similarityMatches, 2).map((line) => `待验证候选：${line}`),
            ],
          },
          {
            title: "已有产出素材",
            lines: artifactLines.length
              ? artifactLines
              : dedupePromptLines([
                  canReuseHistoricalOutputs && task.output_path ? `关键输出路径：${task.output_path}` : "",
                  canReuseHistoricalOutputs && task.delivery_dir ? `报告目录：${task.delivery_dir}` : "",
                  "暂未记录可直接复用的报告、图表或附件文件。",
                ], 3),
          },
        ],
      },
      {
        title: "接管后的执行要求",
        groups: [
          {
            title: "首轮输出",
            lines: [
              "先输出任务重述、首轮核查路径和拟联查的表与字段，不要直接展开成长报告。",
              "明确区分已验证事实、待验证假设和待补证空白。",
              reportFormats.length
                ? `如需阶段性产出，优先遵循当前任务要求的输出格式：${reportFormats.join(" / ")}。`
                : "若需要阶段性产出，先给结构化结论，再决定是否生成图表或正式报告。",
            ],
          },
          {
            title: "核查顺序",
            lines: dedupePromptLines([
              ...activeThemeCandidates.map((candidate) => `优先从${candidate.label}切入：${candidate.description}`),
              ...(blueprint?.methodLines || []).slice(0, 3),
              !blueprint ? "先做主体识别，再抽象行为指纹，再扩展相似主体，最后回到 SQL 和结构化条件验证。" : "",
            ], 4),
          },
          {
            title: "证据规则",
            lines: [
              "只使用当前已连接数据源中已确认存在的表和字段；字段含义不确定时先核实。",
              "先复核已有结果和证据链最薄弱的环节，再扩展到更大范围。",
              "证据不足时必须直接标注“证据不足”，不要补写未经验证的结论。",
            ],
          },
        ],
      },
    ]);
  };

  const pickPrimaryReportArtifact = (task: CaseFindingTask): CaseFindingArtifact | null => {
    const artifacts = Array.isArray(task.artifacts) ? task.artifacts : [];
    if (!artifacts.length) return null;
    const formatPriority = ["pdf", "docx", "pptx", "md", "xlsx", "zip", "dir"];
    const sorted = [...artifacts].sort((left, right) => {
      const leftIndex = formatPriority.indexOf(String(left.format || "").toLowerCase());
      const rightIndex = formatPriority.indexOf(String(right.format || "").toLowerCase());
      const normalizedLeft = leftIndex < 0 ? Number.MAX_SAFE_INTEGER : leftIndex;
      const normalizedRight = rightIndex < 0 ? Number.MAX_SAFE_INTEGER : rightIndex;
      return normalizedLeft - normalizedRight;
    });
    return sorted.find((artifact) => String(artifact.display_path || artifact.path || "").trim()) || null;
  };

  const resolveTaskDirectoryPath = (task: CaseFindingTask): string => {
    if (task.delivery_dir) {
      return String(task.delivery_dir);
    }
    const primaryArtifact = pickPrimaryReportArtifact(task);
    const artifactPath = String(primaryArtifact?.display_path || primaryArtifact?.path || "").trim();
    if (!artifactPath) {
      return String(task.output_path || "");
    }
    return getPathDirectory(artifactPath);
  };

  const openTaskReportFile = (task: CaseFindingTask) => {
    const artifact = pickPrimaryReportArtifact(task);
    const artifactPath = String(artifact?.display_path || artifact?.path || "").trim();
    if (!artifactPath) {
      setMessage("当前任务尚未生成可打开的报告文件");
      return;
    }
    openWorkspacePath(artifactPath, {
      notice: "报告文件已打开",
      emptyMessage: "未找到报告文件路径，无法打开",
    });
  };

  const openTaskReportDirectory = (task: CaseFindingTask) => {
    const directoryPath = resolveTaskDirectoryPath(task);
    openWorkspacePath(directoryPath, {
      directory: true,
      notice: "报告目录已打开",
      emptyMessage: "未找到报告目录路径，无法打开",
    });
  };

  const handoffTaskToHome = async (task: CaseFindingTask, source: "button" | "double_click" | "quick_entry" | "enqueue_auto" = "button") => {
    if (typeof window !== "undefined") {
      const now = Date.now();
      const previous = handoffTriggerRef.current;
      if (previous && previous.taskId === task.id && now - previous.triggeredAt < 900) {
        return;
      }
      handoffTriggerRef.current = { taskId: task.id, triggeredAt: now };
    }

    const prompt = await buildTaskHandoffPrompt(task);
    const artifactPaths = (Array.isArray(task.artifacts) ? task.artifacts : [])
      .map((artifact) => String(artifact.display_path || artifact.path || "").trim())
      .filter(Boolean)
      .slice(0, 12);

    if (onOpenTaskInHome) {
      onOpenTaskInHome(prompt, {
        taskId: task.id,
        taskTitle: task.title,
        taskStatus: String(task.status || ""),
        taskStatusLabel: statusLabel(task.status),
        caseTitle: String(task.case_title || "").trim(),
        objective: stripPrefilledSimilarityDirective(String(task.objective || "").trim()),
        progressLabel: String(task.progress_label || "").trim(),
        resultSummary: String(task.result_summary || "").trim(),
        deliveryDir: String(task.delivery_dir || "").trim(),
        outputPath: String(task.output_path || "").trim(),
        reportFormats: Array.isArray(task.report_formats) ? task.report_formats : [],
        artifactPaths,
        itemId: String(task.item_id || "").trim(),
        hypothesisId: String(task.hypothesis_id || "").trim(),
        autoSend: source !== "button",
      });
      setMessage("");
      showFlashNotice(
        source === "enqueue_auto"
          ? "已切回 HOME，入队任务已转入新的分析事务。"
          : source === "double_click"
            ? "已切回 HOME，执行中任务已转入新的分析事务。"
            : "已切回 HOME，任务已载入新的分析事务。",
        "success",
      );
      return;
    }
    if (!onApplyManualCaseAnalysis) {
      setMessage("当前入口未挂载下游回调，暂无法推送任务");
      return;
    }
    onApplyManualCaseAnalysis(prompt);
    setMessage("");
    showFlashNotice("分析任务已送入主分析输入框", "success");
  };

  const pushTaskToNextStep = (task: CaseFindingTask) => {
    if (!onApplyManualCaseAnalysis && !onOpenTaskInHome) {
      setMessage("当前入口未挂载下游回调，暂无法推送任务");
      return;
    }
    handoffTaskToHome(task, "button");
  };

  const highlightAndFocusTaskCard = (taskId: string, durationMs = 3200) => {
    if (!taskId || typeof window === "undefined") return;
    setTaskStatusFilter("all");
    setHighlightedTaskId(taskId);
    window.setTimeout(() => {
      const cardNode = taskCardRefs.current[taskId];
      if (cardNode) {
        cardNode.scrollIntoView({ behavior: "smooth", block: "center" });
      }
    }, 120);
    if (taskHighlightTimerRef.current) {
      window.clearTimeout(taskHighlightTimerRef.current);
    }
    taskHighlightTimerRef.current = window.setTimeout(() => {
      setHighlightedTaskId((current) => (current === taskId ? null : current));
      taskHighlightTimerRef.current = null;
    }, durationMs);
  };

  const focusForegroundTask = () => {
    if (!foregroundTaskEntry) {
      setWorkflowStep("analysis");
      return;
    }
    setWorkflowStep("analysis");
    const matchedTask = monitorTasks.find((task) => task.id === foregroundTaskEntry.taskId);
    if (!matchedTask) {
      setMessage("未找到该前台任务，请刷新后在分析进度中查看");
      return;
    }
    highlightAndFocusTaskCard(matchedTask.id);
    if (!onOpenTaskInHome && !onApplyManualCaseAnalysis) {
      showFlashNotice("已定位到分析进度，可继续查看任务状态", "info");
      return;
    }
    handoffTaskToHome(matchedTask, "quick_entry");
  };

  const toggleTaskSelection = (taskId: string, forceChecked?: boolean) => {
    setSelectedTaskIds((prev) => {
      const exists = prev.includes(taskId);
      const shouldSelect = typeof forceChecked === "boolean" ? forceChecked : !exists;
      if (shouldSelect) {
        return exists ? prev : [...prev, taskId];
      }
      return prev.filter((value) => value !== taskId);
    });
  };

  const toggleSelectAllQueueTasks = () => {
    if (!queueSelectableTasks.length) return;
    if (selectedTaskIds.length === queueSelectableTasks.length) {
      setSelectedTaskIds([]);
      return;
    }
    setSelectedTaskIds(queueSelectableTasks.map((task) => task.id));
  };

  const enqueueTasks = async (taskIds: string[]) => {
    if (!taskIds.length) {
      setMessage("请先勾选至少 1 个待入队任务");
      return;
    }
    if (requestQueueDataSourceSelection("任务入队开始分析")) {
      return;
    }
    const firstTaskId = taskIds[0] || "";
    const firstTaskMeta = monitorTasks.find((task) => task.id === firstTaskId);
    setIsEnqueueingTasks(true);
    setMessage("");
    let succeeded = 0;
    let failed = 0;
    try {
      for (const taskId of taskIds) {
        try {
          const response = await fetch(`${API_URLS.CASE_FINDING_TASKS}/${encodeURIComponent(taskId)}/enqueue`, {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ username, session_id: sessionId || undefined }),
          });
          const payload = await response.json().catch(() => ({}));
          if (!response.ok || payload?.success === false) {
            throw new Error(payload?.detail || payload?.message || "任务入队失败");
          }
          succeeded += 1;
        } catch {
          failed += 1;
        }
      }
      setSelectedTaskIds([]);
      await loadOverview();
      if (selectedItemId) {
        void loadItemDetail(selectedItemId, true);
      }
      setMessage("");
      if (executionMode === "foreground" && succeeded > 0 && firstTaskId && !homeAnalysisBusy) {
        const foregroundTask = firstTaskMeta ? {
          ...firstTaskMeta,
          status: "queued",
          updated_at: new Date().toISOString(),
          progress: 0,
          progress_label: "已入队，待分析",
          result_summary: "",
          last_error: "",
          completed_at: "",
          completed_flag: false,
          delivery_dir: "",
          artifacts: [],
          output_path: "",
        } : null;
        setForegroundTaskEntry({
          taskId: firstTaskId,
          title: String(firstTaskMeta?.title || "前台任务"),
          status: "queued",
          updatedAt: new Date().toISOString(),
        });
        setWorkflowStep("analysis");
        if (foregroundTask && (onOpenTaskInHome || onApplyManualCaseAnalysis)) {
          void handoffTaskToHome(foregroundTask, "enqueue_auto");
        }
      } else if (executionMode === "foreground" && succeeded > 0 && homeAnalysisBusy) {
        setWorkflowStep("analysis");
        showFlashNotice(`已排队 ${succeeded} 个任务，当前前台分析完成后可继续接管`, failed ? "info" : "success");
      } else if (executionMode !== "foreground") {
        setForegroundTaskEntry(null);
      }
      if (!(executionMode === "foreground" && succeeded > 0 && homeAnalysisBusy)) {
        showFlashNotice(`已推送 ${succeeded} 个任务到作业队列${failed ? `，失败 ${failed} 个` : ""}`, failed ? "info" : "success");
      }
    } finally {
      setIsEnqueueingTasks(false);
    }
  };

  const deleteTasks = async (taskIds: string[]) => {
    if (!taskIds.length) {
      setMessage("请先勾选至少 1 个任务");
      return;
    }
    setIsDeletingTasks(true);
    setMessage("");
    let succeeded = 0;
    let failed = 0;
    try {
      for (const taskId of taskIds) {
        try {
          const response = await fetch(
            `${API_URLS.CASE_FINDING_TASKS}/${encodeURIComponent(taskId)}?username=${encodeURIComponent(username)}`,
            { method: "DELETE" },
          );
          const payload = await response.json().catch(() => ({}));
          if (!response.ok || payload?.success === false) {
            throw new Error(payload?.detail || payload?.message || "任务删除失败");
          }
          succeeded += 1;
        } catch {
          failed += 1;
        }
      }
      setSelectedTaskIds((prev) => prev.filter((taskId) => !taskIds.includes(taskId)));
      setForegroundTaskEntry((previous) => {
        if (!previous) return previous;
        return taskIds.includes(previous.taskId) ? null : previous;
      });
      await loadOverview();
      if (selectedItemId) {
        void loadItemDetail(selectedItemId, true);
      }
      showFlashNotice(`已删除 ${succeeded} 个任务${failed ? `，失败 ${failed} 个` : ""}`, failed ? "info" : "success");
    } finally {
      setIsDeletingTasks(false);
    }
  };

  const clearCompletedTasks = async () => {
    if (!completedMonitorTasks.length) {
      setMessage("当前没有已完成的以案找案分析项目");
      return;
    }
    setIsClearingCompletedTasks(true);
    setMessage("");
    try {
      const response = await fetch(`${API_URLS.CASE_FINDING_TASKS}/completed?username=${encodeURIComponent(username)}`, {
        method: "DELETE",
      });
      const payload = await response.json().catch(() => ({}));
      if (!response.ok || payload?.success === false) {
        throw new Error(payload?.detail || payload?.message || "清空已完成任务失败");
      }
      const removedTaskIds = Array.isArray(payload?.removed_task_ids)
        ? payload.removed_task_ids.map((item: unknown) => String(item || "").trim()).filter(Boolean)
        : [];
      setSelectedTaskIds((prev) => prev.filter((taskId) => !removedTaskIds.includes(taskId)));
      await loadOverview();
      showFlashNotice(`已清空 ${Number(payload?.removed_count || removedTaskIds.length || 0)} 个已完成项目`, "success");
    } catch (error) {
      setMessage(error instanceof Error ? error.message : "清空已完成任务失败");
    } finally {
      setIsClearingCompletedTasks(false);
    }
  };

  const refreshOverview = async () => {
    await loadOverview();
    showFlashNotice("工作台状态已刷新", "success");
  };

  const activeRemotePromptBlueprint = activeRemoteItem
    ? buildPreviewCaseSourceBlueprint(activeRemoteItem, {
        dataSources: selectedDatabaseSourceLabels,
        analysisPrinciples,
        promptThemeWeights,
        selectedPlanOptions: getSelectedAnalysisPlanOptions(getRemotePlanTargetKey(activeRemoteItem.id)),
        commonSkeletonLines: activePromptSkeletonLines,
      })
    : null;
  const activeRemoteCaseInfoRows = activeRemoteItem
    ? buildCaseKeyInfoRows(buildRemoteCasePayloadForAnalysis(activeRemoteItem), {}, 18)
    : [];
  const activeRemoteMethodLines = activeRemotePromptBlueprint?.caseMethodLines || [];
  const activeRemoteAngleLines = activeRemotePromptBlueprint?.caseSpecificAngleLines || [];

  const visibleTargetRemoteItems = screeningStageRemoteItems;

  const promptPreviewRemoteItems = useMemo(
    () => selectedRemoteItems.length ? selectedRemoteItems : remotePreviewItems,
    [remotePreviewItems, selectedRemoteItems],
  );

  const promptPreviewRemoteIndex = useMemo(() => {
    if (!promptPreviewTarget || promptPreviewTarget.kind !== "remote") {
      return -1;
    }
    return promptPreviewRemoteItems.findIndex((item) => item.id === promptPreviewTarget.item.id);
  }, [promptPreviewRemoteItems, promptPreviewTarget]);

  const movePromptPreview = (direction: -1 | 1) => {
    if (promptPreviewTarget?.kind !== "remote") {
      return;
    }
    const nextIndex = promptPreviewRemoteIndex + direction;
    if (nextIndex < 0 || nextIndex >= promptPreviewRemoteItems.length) {
      return;
    }
    const nextItem = promptPreviewRemoteItems[nextIndex];
    if (!nextItem) {
      return;
    }
    setPromptPreviewTarget({
      kind: "remote",
      item: nextItem,
      targetKey: resolveRemotePlanTargetKey(nextItem.id),
    });
  };

  const activePlanRemoteItem = useMemo(
    () => selectedRemoteItems.find((item) => item.id === activePlanRemoteItemId)
      || selectedRemoteItems.find((item) => item.id === activeRemoteItem?.id)
      || selectedRemoteItems[0]
      || null,
    [activePlanRemoteItemId, activeRemoteItem, selectedRemoteItems],
  );

  const activePlanRemoteBlueprint = activePlanRemoteItem
    ? buildPreviewCaseSourceBlueprint(activePlanRemoteItem, {
        dataSources: selectedDatabaseSourceLabels,
        analysisPrinciples,
        promptThemeWeights,
        selectedPlanOptions: getSelectedAnalysisPlanOptions(resolveRemotePlanTargetKey(activePlanRemoteItem.id)),
        commonSkeletonLines: activePromptSkeletonLines,
      })
    : null;
  const activePlanCaseInfoRows = activePlanRemoteItem
    ? buildCaseKeyInfoRows(buildRemoteCasePayloadForAnalysis(activePlanRemoteItem), {}, 18)
    : [];
  const activePlanMethodLines = activePlanRemoteBlueprint?.caseMethodLines || [];
  const activePlanAngleLines = activePlanRemoteBlueprint?.caseSpecificAngleLines || [];

  const currentFeatureClues = useMemo(() => {
    const payload = sourceMode === "remote"
      ? ((activePlanRemoteItem?.item || activeRemoteItem?.item) || {})
      : (manualAnalysis?.item || {});
    const analysis = sourceMode === "remote"
      ? ((activePlanRemoteItem?.analysis || activeRemoteItem?.analysis || {}) as Record<string, unknown>)
      : ((manualAnalysis || {}) as Record<string, unknown>);
    const values = [
      firstNonEmptyText(payload["enterprise"], payload["party_name"], payload["importer"]),
      firstNonEmptyText(payload["commodity"], payload["goods_name"]),
      firstNonEmptyText(payload["hs_code"]),
      firstNonEmptyText(payload["origin"], payload["origin_country"], payload["customs_level1"]),
      firstNonEmptyText(payload["port"], payload["customs_level2"], payload["port_of_discharge"]),
      ...normalizeStringArray(payload["quick_tags"], 4),
      ...inferViolationMethodLines(payload, analysis, 4),
    ].filter(Boolean);
    return Array.from(new Set(values)).slice(0, 10);
  }, [activePlanRemoteItem?.analysis, activePlanRemoteItem?.item, activeRemoteItem?.analysis, activeRemoteItem?.item, manualAnalysis, sourceMode]);

  const buildManualAnalysisPlanPrompt = () => {
    const basePrompt = firstNonEmptyText(manualAnalysis?.analysis_prompt, manualFeatureText, manualCaseInput);
    const planLines = getSelectedAnalysisPlanOptions(manualPlanTargetKey).map((option, index) => `${index + 1}. ${option.title}：${option.prompt}`);
    return [
      basePrompt,
      "",
      "【已选分析方案】",
      ...planLines,
    ].filter((line) => line !== "").join("\n");
  };

  const resolveAnalysisPromptDraft = (targetKey: string, fallback: string) => {
    if (!targetKey) {
      return fallback;
    }
    return Object.prototype.hasOwnProperty.call(analysisPromptDrafts, targetKey)
      ? analysisPromptDrafts[targetKey]
      : fallback;
  };

  const updateAnalysisPromptDraft = (targetKey: string, value: string) => {
    if (!targetKey) {
      return;
    }
    setAnalysisPromptDrafts((current) => {
      if (current[targetKey] === value) {
        return current;
      }
      return {
        ...current,
        [targetKey]: value,
      };
    });
  };

  const resetAnalysisPromptDraft = (targetKey: string) => {
    if (!targetKey) {
      return;
    }
    setAnalysisPromptDrafts((current) => {
      if (!Object.prototype.hasOwnProperty.call(current, targetKey)) {
        return current;
      }
      const next = { ...current };
      delete next[targetKey];
      return next;
    });
  };

  const isBatchPlanMode = sourceMode === "remote" && ingestPlanMode === "batch";
  const activeRemotePlanTargetKey = activePlanRemoteItem ? resolveRemotePlanTargetKey(activePlanRemoteItem.id) : "";
  const activeRemotePlanAngleCount = activeRemotePlanTargetKey
    ? getSelectedAnalysisPlanIds(activeRemotePlanTargetKey).length
    : 0;

  const handleCasePoolQuery = () => {
    setSourceMode("remote");
    setWorkflowStep("source");
    void previewRemoteCases();
  };

  const handleOpenManualEntry = () => {
    setSourceMode("manual");
    setWorkflowStep("source");
    setIsManualCaseDialogOpen(true);
  };

  const handleMoveToPlanDesign = () => {
    if (sourceMode === "remote") {
      if (!selectedRemoteItems.length) {
        setMessage("请先在筛案环节勾选目标案件");
        setWorkflowStep("screening");
        return;
      }
      setIngestPlanMode("individual");
      const preferredItemId = activeRemoteItemId && selectedRemoteItems.some((item) => item.id === activeRemoteItemId)
        ? activeRemoteItemId
        : (selectedRemoteItems[0]?.id || null);
      setActivePlanRemoteItemId(preferredItemId);
      if (!activeRemoteItemId || !selectedRemoteItems.some((item) => item.id === activeRemoteItemId)) {
        setActiveRemoteItemId(selectedRemoteItems[0]?.id || null);
      }
      setWorkflowStep("ingest");
      return;
    }
    if (!manualAnalysis?.item) {
      setMessage("请先人工录入并解析案情");
      setWorkflowStep("source");
      return;
    }
    setWorkflowStep("ingest");
  };

  const handleBatchGeneratePlans = () => {
    if (sourceMode === "remote") {
      if (!selectedRemoteItems.length) {
        setMessage("请先在筛案环节勾选目标案件");
        return;
      }
      setIngestPlanMode("batch");
      const preferredItemId = activeRemoteItemId && selectedRemoteItems.some((item) => item.id === activeRemoteItemId)
        ? activeRemoteItemId
        : (selectedRemoteItems[0]?.id || null);
      setActivePlanRemoteItemId(preferredItemId);
      if (preferredItemId) {
        setActiveRemoteItemId(preferredItemId);
      }
      setWorkflowStep("ingest");
      return;
    }
    if (!manualAnalysis?.item) {
      setMessage("请先人工录入并解析案情");
      return;
    }
    void ingestPayload();
  };

  const renderAnalysisPlanChecklist = (targetKey: string) => {
    const selectedIds = getSelectedAnalysisPlanIds(targetKey);
    const selectedSet = new Set(selectedIds);
    const allSelected = selectedIds.length === DEFAULT_ANALYSIS_PLAN_OPTION_IDS.length;
    return (
      <div className="space-y-3">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="text-sm font-semibold text-slate-900 dark:text-slate-100">分析角度清单</div>
          <Button variant="outline" size="sm" onClick={() => selectAllAnalysisPlanOptions(targetKey)} disabled={allSelected}>默认全选</Button>
        </div>
        <div className="grid gap-2 sm:grid-cols-2">
          {ANALYSIS_PLAN_OPTIONS.map((option) => {
            const checked = selectedSet.has(option.id);
            return (
              <label key={`${targetKey}-${option.id}`} className={`flex cursor-pointer items-start gap-3 rounded-xl border px-3 py-3 transition ${checked ? "border-cyan-300 bg-cyan-50/80 dark:border-cyan-800 dark:bg-cyan-950/30" : "border-slate-200 bg-white dark:border-slate-800 dark:bg-gray-950"}`}>
                <Checkbox className="mt-0.5 h-5 w-5 rounded border-2 border-slate-600 bg-white shadow-sm data-[state=checked]:border-cyan-700 data-[state=checked]:bg-cyan-700 dark:border-slate-300 dark:bg-slate-950" checked={checked} onCheckedChange={(nextChecked) => toggleAnalysisPlanOption(targetKey, option.id, Boolean(nextChecked))} />
                <span className="min-w-0">
                  <span className="block text-sm font-medium text-slate-900 dark:text-slate-100">{option.title}</span>
                  <span className="mt-1 block text-xs leading-5 text-slate-600 dark:text-slate-300">{option.detail}</span>
                </span>
              </label>
            );
          })}
        </div>
      </div>
    );
  };

  const canGoScreening = sourceMode === "remote" ? remotePreviewItems.length > 0 : Boolean(manualAnalysis);
  const canGoIngest = sourceMode === "remote" ? selectedRemoteItems.length > 0 : Boolean(manualAnalysis?.item);

  const renderWorkflowToolActions = () => {
    const isSourceStep = workflowStep === "source";
    const isScreeningStep = workflowStep === "screening";
    const isIngestStep = workflowStep === "ingest";
    const isAnalysisStep = workflowStep === "analysis";
    const canManualAnalyze = sourceMode === "manual" && manualCaseInput.trim().length > 0;
    const canIngestOrImport = sourceMode === "remote" ? selectedRemoteItems.length > 0 : Boolean(manualAnalysis?.item);
    const selectedTaskCount = selectedTaskIds.length;
    const compactButtonClass = "h-8 px-2.5 text-xs";
    const availableButtonClass = "border-cyan-300 bg-cyan-50 text-cyan-700 shadow-sm hover:bg-cyan-100 dark:border-cyan-700 dark:bg-cyan-950/50 dark:text-cyan-100 dark:hover:bg-cyan-950/70";
    const mutedButtonClass = "border-slate-200 bg-white/85 text-slate-600 hover:bg-slate-100 dark:border-slate-700 dark:bg-slate-950/50 dark:text-slate-300 dark:hover:bg-slate-900";
    const disabledButtonClass = "cursor-not-allowed border-slate-200 bg-slate-100 text-slate-400 hover:bg-slate-100 dark:border-slate-800 dark:bg-slate-900 dark:text-slate-500 dark:hover:bg-slate-900";

    const manualAnalyzeReady = isSourceStep && canManualAnalyze && !isAnalyzingManualCase;
    const ingestReady = isIngestStep && canIngestOrImport && !isImportingRemoteCases && !isIngesting;
    const selectAllReady = isAnalysisStep && queueSelectableTasks.length > 0 && !isEnqueueingTasks && !isDeletingTasks;
    const enqueueReady = isAnalysisStep && enqueueReadyTaskIds.length > 0 && !isEnqueueingTasks;
    const deleteReady = isAnalysisStep && deletableTaskIds.length > 0 && !isDeletingTasks;
    const clearCompletedReady = isAnalysisStep && completedMonitorTasks.length > 0 && !isClearingCompletedTasks;

    const sourceSummary = sourceMode === "remote"
      ? remotePreviewItems.length
        ? `已拉回 ${remotePreviewItems.length} 条候选案件，可继续筛案。`
        : "可直接执行案池查询，也可随时切换到人工录入补充案情。"
      : manualAnalysis?.item
        ? "人工案情已解析完成，可直接进入筛案。"
        : manualCaseInput.trim().length
          ? "案情文本已录入，点击解析后生成结构化线索。"
          : "支持手动录入案情并生成后续识别线索。";
    const screeningSummary = canGoScreening
      ? sourceMode === "remote"
        ? `当前候选 ${remotePreviewItems.length} 条，已锁定 ${selectedRemoteItems.length} 条目标案件。`
        : "案情画像已具备，可进一步锁定目标任务。"
      : "先完成查案，再进入筛案锁定目标任务。";
    const ingestSummary = canGoIngest
      ? sourceMode === "remote"
        ? `已准备 ${selectedRemoteItems.length} 条目标案件，可全部推入队列；逐案请在目标任务清单中操作。`
        : "人工案情已形成待执行任务，可直接推入队列。"
      : "先在筛案阶段选中目标案件，再进入识案。";
    const analysisSummary = isAnalysisStep
      ? `当前已选 ${selectedTaskCount} 项任务，可直接入队或删除。`
      : (overview?.queued_tasks || 0) > 0
        ? `当前队列 ${(overview?.queued_tasks || 0)} 项，可随时切入跟踪。`
        : "识案完成后，可在这里统一入队并跟踪进度。";

    const stageBadgeClass = {
      source: "inline-flex items-center rounded-full bg-amber-500 px-2.5 py-1 text-[11px] font-semibold text-white shadow-sm dark:bg-amber-400 dark:text-slate-950",
      screening: "inline-flex items-center rounded-full bg-cyan-600 px-2.5 py-1 text-[11px] font-semibold text-white shadow-sm dark:bg-cyan-400 dark:text-slate-950",
      ingest: "inline-flex items-center rounded-full bg-emerald-600 px-2.5 py-1 text-[11px] font-semibold text-white shadow-sm dark:bg-emerald-400 dark:text-slate-950",
      analysis: "inline-flex items-center rounded-full bg-rose-600 px-2.5 py-1 text-[11px] font-semibold text-white shadow-sm dark:bg-rose-400 dark:text-slate-950",
    } as const;

    const stagePanelClass = {
      source: "rounded-2xl border border-amber-200 bg-amber-50/80 p-3 shadow-sm dark:border-amber-900/60 dark:bg-amber-950/20",
      screening: "rounded-2xl border border-cyan-200 bg-cyan-50/80 p-3 shadow-sm dark:border-cyan-900/60 dark:bg-cyan-950/20",
      ingest: "rounded-2xl border border-emerald-200 bg-emerald-50/80 p-3 shadow-sm dark:border-emerald-900/60 dark:bg-emerald-950/20",
      analysis: "rounded-2xl border border-rose-200 bg-rose-50/80 p-3 shadow-sm dark:border-rose-900/60 dark:bg-rose-950/20",
    } as const;

    const stageActiveClass = {
      source: "ring-2 ring-amber-300 shadow-[0_14px_34px_rgba(245,158,11,0.18)] dark:ring-amber-500/50",
      screening: "ring-2 ring-cyan-300 shadow-[0_14px_34px_rgba(6,182,212,0.18)] dark:ring-cyan-500/50",
      ingest: "ring-2 ring-emerald-300 shadow-[0_14px_34px_rgba(16,185,129,0.18)] dark:ring-emerald-500/50",
      analysis: "ring-2 ring-rose-300 shadow-[0_14px_34px_rgba(244,63,94,0.16)] dark:ring-rose-500/50",
    } as const;

    const stageChipClass = (active: boolean) => `inline-flex items-center rounded-full border px-2.5 py-1 text-[10px] font-medium ${active ? "border-white/60 bg-white/85 text-slate-800 dark:border-slate-700 dark:bg-slate-950/60 dark:text-slate-100" : "border-white/70 bg-white/70 text-slate-600 dark:border-slate-700 dark:bg-slate-950/50 dark:text-slate-300"}`;

    const buildStageCardClass = (step: WorkflowStepId, enabled: boolean) => {
      const active = workflowStep === step;
      return `${stagePanelClass[step]} ${active ? stageActiveClass[step] : ""} ${enabled ? "cursor-pointer transition duration-200 hover:-translate-y-[1px] hover:shadow-md" : "opacity-60"}`;
    };

    return (
      <div className="mt-2">
        <div className="grid gap-2 xl:grid-cols-4">
          <div className={buildStageCardClass("source", true)} onClick={() => setWorkflowStep("source")}>
            <div className="mb-3 flex items-start justify-between gap-2">
              <div>
              <span className={stageBadgeClass.source}>查案</span>
                <div className="mt-2 text-[10px] text-amber-700 dark:text-amber-200">案池查询 / 人工录入</div>
              </div>
              <span className={stageChipClass(isSourceStep)}>{isSourceStep ? "当前环节" : "点击切换"}</span>
            </div>
            <div className="min-h-[44px] text-[11px] leading-5 text-amber-900/80 dark:text-amber-50/85">{sourceSummary}</div>
            <div className="flex flex-wrap items-center gap-1.5">
            <Button
              type="button"
              size="sm"
              variant="outline"
              className={`${compactButtonClass} ${availableButtonClass}`}
              onClick={handleCasePoolQuery}
            >
              {isPreviewingRemote ? <Loader2 className="mr-1.5 h-3.5 w-3.5 animate-spin" /> : <Search className="mr-1.5 h-3.5 w-3.5" />}
              案池查询
            </Button>
            <Button
              type="button"
              size="sm"
              variant="outline"
              className={`${compactButtonClass} ${availableButtonClass}`}
              onClick={handleOpenManualEntry}
            >
              <PenSquare className="mr-1.5 h-3.5 w-3.5" />
              人工录入
            </Button>
            <Button
              type="button"
              size="sm"
              variant="outline"
              className={`${compactButtonClass} ${manualAnalyzeReady ? availableButtonClass : mutedButtonClass} ${!manualAnalyzeReady ? disabledButtonClass : ""}`}
              onClick={analyzeManualCase}
              disabled={!manualAnalyzeReady}
            >
              {isAnalyzingManualCase ? <Loader2 className="mr-1.5 h-3.5 w-3.5 animate-spin" /> : <Send className="mr-1.5 h-3.5 w-3.5" />}
              解析
            </Button>
            </div>
          </div>

          <div className={buildStageCardClass("screening", canGoScreening)} onClick={() => { if (canGoScreening) setWorkflowStep("screening"); }}>
            <div className="mb-3 flex items-start justify-between gap-2">
              <div>
              <span className={stageBadgeClass.screening}>筛案</span>
                <div className="mt-2 text-[10px] text-cyan-700 dark:text-cyan-200">筛选案件 / 锁定任务</div>
              </div>
              <span className={stageChipClass(isScreeningStep)}>{isScreeningStep ? "当前环节" : (canGoScreening ? "点击切换" : "待解锁")}</span>
            </div>
            <div className="min-h-[44px] text-[11px] leading-5 text-cyan-900/80 dark:text-cyan-50/85">{screeningSummary}</div>
            <div className="mt-3 flex flex-wrap items-center gap-1.5">
              <Button
                type="button"
                size="sm"
                variant="outline"
                className={`${compactButtonClass} ${availableButtonClass}`}
                onClick={(event) => {
                  event.stopPropagation();
                  setWorkflowStep("screening");
                }}
              >
                筛选
              </Button>
              {sourceMode === "remote" ? (
                <Button
                  type="button"
                  size="sm"
                  variant="outline"
                  className={`${compactButtonClass} ${selectedRemoteItems.length && !isImportingRemoteCases ? availableButtonClass : mutedButtonClass} ${!selectedRemoteItems.length || isImportingRemoteCases ? disabledButtonClass : ""}`}
                  onClick={(event) => {
                    event.stopPropagation();
                    handleBatchGeneratePlans();
                  }}
                  disabled={!selectedRemoteItems.length || isImportingRemoteCases}
                >
                  {isImportingRemoteCases ? <Loader2 className="mr-1.5 h-3.5 w-3.5 animate-spin" /> : <Workflow className="mr-1.5 h-3.5 w-3.5" />}
                  批量生成方案
                </Button>
              ) : (
                <Button
                  type="button"
                  size="sm"
                  variant="outline"
                  className={`${compactButtonClass} ${canGoIngest ? availableButtonClass : mutedButtonClass} ${!canGoIngest ? disabledButtonClass : ""}`}
                  onClick={(event) => {
                    event.stopPropagation();
                    handleMoveToPlanDesign();
                  }}
                  disabled={!canGoIngest}
                >
                  进入制定方案
                </Button>
              )}
            </div>
          </div>

          <div className={buildStageCardClass("ingest", canGoIngest)} onClick={() => { if (canGoIngest) setWorkflowStep("ingest"); }}>
            <div className="mb-3 flex items-start justify-between gap-2">
              <div>
              <span className={stageBadgeClass.ingest}>识案</span>
                <div className="mt-2 text-[10px] text-emerald-700 dark:text-emerald-200">方案制定 / 队列准备</div>
              </div>
              <span className={stageChipClass(isIngestStep)}>{isIngestStep ? "当前环节" : (canGoIngest ? "点击切换" : "待解锁")}</span>
            </div>
            <div className="min-h-[44px] text-[11px] leading-5 text-emerald-900/80 dark:text-emerald-50/85">{ingestSummary}</div>
            <div className="flex flex-wrap items-center gap-1.5">
            {sourceMode === "remote" && activePlanRemoteItem ? (
              <Button
                type="button"
                size="sm"
                variant="outline"
                className={`${compactButtonClass} ${availableButtonClass}`}
                onClick={() => openPromptPreview({ kind: "remote", item: activePlanRemoteItem, targetKey: activeRemotePlanTargetKey })}
              >
                <CircleHelp className="mr-1.5 h-3.5 w-3.5" />
                预览 Prompt
              </Button>
            ) : null}
            {sourceMode === "remote" && !isBatchPlanMode && activePlanRemoteItem ? (
              <Button
                type="button"
                size="sm"
                variant="outline"
                className={`${compactButtonClass} ${availableButtonClass}`}
                onClick={() => resetAnalysisPromptDraft(activeRemotePlanTargetKey)}
              >
                <RefreshCw className="mr-1.5 h-3.5 w-3.5" />
                还原默认
              </Button>
            ) : null}
            <Button
              type="button"
              size="sm"
              variant="outline"
              className={`${compactButtonClass} ${ingestReady ? availableButtonClass : mutedButtonClass} ${!ingestReady ? disabledButtonClass : ""}`}
              onClick={(event) => {
                event.stopPropagation();
                if (sourceMode === "remote") {
                  void importRemoteCases(selectedRemoteItems);
                  return;
                }
                void ingestPayload();
              }}
              disabled={!ingestReady}
            >
              {(isImportingRemoteCases || isIngesting) ? <Loader2 className="mr-1.5 h-3.5 w-3.5 animate-spin" /> : <Inbox className="mr-1.5 h-3.5 w-3.5" />}
                {sourceMode === "remote" ? "全部推入队列" : "推入队列"}
            </Button>
            </div>
          </div>

          <div className={buildStageCardClass("analysis", true)} onClick={() => setWorkflowStep("analysis")}>
            <div className="mb-3 flex items-start justify-between gap-2">
              <div>
              <span className={stageBadgeClass.analysis}>打案</span>
                <div className="mt-2 text-[10px] text-rose-700 dark:text-rose-200">任务执行 / 进度管控 · 已选 {selectedTaskCount}</div>
              </div>
              <span className={stageChipClass(isAnalysisStep)}>{isAnalysisStep ? "当前环节" : "点击切换"}</span>
            </div>
            <div className="min-h-[44px] text-[11px] leading-5 text-rose-900/80 dark:text-rose-50/85">{analysisSummary}</div>
            <div className="flex flex-wrap items-center gap-1.5">
            <Button
              type="button"
              size="sm"
              variant="outline"
              className={`${compactButtonClass} ${selectAllReady ? availableButtonClass : mutedButtonClass} ${!selectAllReady ? disabledButtonClass : ""}`}
              onClick={toggleSelectAllQueueTasks}
              disabled={!selectAllReady}
            >
              {selectedTaskIds.length === queueSelectableTasks.length && queueSelectableTasks.length ? "清空" : "全选"}
            </Button>
            <Button
              type="button"
              size="sm"
              variant="outline"
              className={`${compactButtonClass} ${enqueueReady ? availableButtonClass : mutedButtonClass} ${!enqueueReady ? disabledButtonClass : ""}`}
              onClick={() => void enqueueTasks(enqueueReadyTaskIds)}
              disabled={!enqueueReady}
            >
              {isEnqueueingTasks ? <Loader2 className="mr-1.5 h-3.5 w-3.5 animate-spin" /> : <ListChecks className="mr-1.5 h-3.5 w-3.5" />}
              执行队列分析
            </Button>
            <Button
              type="button"
              size="sm"
              variant="outline"
              className={`${compactButtonClass} ${deleteReady ? availableButtonClass : mutedButtonClass} ${!deleteReady ? disabledButtonClass : ""}`}
              onClick={() => void deleteTasks(deletableTaskIds)}
              disabled={!deleteReady}
            >
              {isDeletingTasks ? <Loader2 className="mr-1.5 h-3.5 w-3.5 animate-spin" /> : <Trash2 className="mr-1.5 h-3.5 w-3.5" />}
              删除
            </Button>
            <Button
              type="button"
              size="sm"
              variant="outline"
              className={`${compactButtonClass} ${clearCompletedReady ? availableButtonClass : mutedButtonClass} ${!clearCompletedReady ? disabledButtonClass : ""}`}
              onClick={() => void clearCompletedTasks()}
              disabled={!clearCompletedReady}
            >
              {isClearingCompletedTasks ? <Loader2 className="mr-1.5 h-3.5 w-3.5 animate-spin" /> : <Trash2 className="mr-1.5 h-3.5 w-3.5" />}
              清空已完成
            </Button>
          </div>
        </div>
      </div>
      </div>
    );
  };

  return (
    <div className="flex h-full min-h-0 flex-col overflow-hidden">
      {flashNotice ? (
        <div className="pointer-events-none fixed right-6 top-6 z-[90] animate-in fade-in slide-in-from-top-2 duration-200">
          <div className={`rounded-2xl border px-4 py-3 text-sm shadow-xl backdrop-blur ${flashNotice.tone === "success" ? "border-emerald-200 bg-emerald-50/95 text-emerald-800 dark:border-emerald-900 dark:bg-emerald-950/90 dark:text-emerald-100" : flashNotice.tone === "error" ? "border-rose-200 bg-rose-50/95 text-rose-800 dark:border-rose-900 dark:bg-rose-950/90 dark:text-rose-100" : "border-cyan-200 bg-cyan-50/95 text-cyan-800 dark:border-cyan-900 dark:bg-cyan-950/90 dark:text-cyan-100"}`}>
            {flashNotice.text}
          </div>
        </div>
      ) : null}
      <div className="shrink-0 px-1 pb-3">
        <div className="overflow-hidden rounded-[28px] border border-slate-200 bg-[radial-gradient(circle_at_top_left,_rgba(8,145,178,0.18),_transparent_34%),radial-gradient(circle_at_top_right,_rgba(245,158,11,0.14),_transparent_28%),linear-gradient(135deg,#ffffff_0%,#f8fafc_48%,#ecfeff_100%)] dark:border-slate-800 dark:bg-[radial-gradient(circle_at_top_left,_rgba(6,182,212,0.22),_transparent_32%),radial-gradient(circle_at_top_right,_rgba(245,158,11,0.12),_transparent_24%),linear-gradient(135deg,#020617_0%,#0f172a_48%,#082f49_100%)]">
          <div className="p-2.5 sm:p-3">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div className="min-w-0">
                <div className="flex flex-wrap items-center gap-2 text-cyan-700 dark:text-cyan-300">
                  <h2 className="flex items-center gap-2 text-xl font-semibold leading-tight text-slate-950 dark:text-slate-50">
                    <Workflow className="h-5 w-5 text-cyan-600" />
                    查案、筛案、识案、打案
                  </h2>
                  <Badge variant="outline">当前行动：{currentActionDisplayName}</Badge>
                  <HintTooltip content="可直接执行案池查询或人工录入案情；筛出目标案件后，进入识案环节分步制定方案、整理 Prompt，再在打案阶段跟踪队列进度与接管分析。" />
                </div>
                <div className="mt-1 text-[11px] leading-4 text-slate-600 dark:text-slate-300">
                  围绕查案、筛案、识案、打案四个环节，完成案件检索、目标锁定、方案制定、Prompt 整理与后续执行分析。
                </div>
              </div>
              <div className="flex flex-wrap justify-end gap-1.5">
                <Button variant="outline" size="sm" className="h-8" onClick={() => void refreshOverview()} disabled={isLoading}>
                  {isLoading ? <Loader2 className="mr-1.5 h-3.5 w-3.5 animate-spin" /> : <RefreshCw className="mr-1.5 h-3.5 w-3.5" />}
                  刷新
                </Button>
                <Button variant="outline" size="sm" className="h-8" onClick={() => openActionSettings()}>
                  <Settings2 className="mr-1.5 h-3.5 w-3.5" />
                  行动设置
                </Button>
                <Button variant="outline" size="sm" className="h-8" onClick={() => openActionSettings({ createNew: true })}>
                  <Plus className="mr-1.5 h-3.5 w-3.5" />
                  新建行动
                </Button>
                <Button size="sm" className="h-8" onClick={() => saveConfig()} disabled={isSaving}>
                  <Save className="mr-1.5 h-3.5 w-3.5" />
                  保存当前行动
                </Button>
              </div>
            </div>

            <div className="mt-2 grid grid-cols-2 gap-1.5 xl:grid-cols-4">
              <div className="rounded-2xl border border-white/70 bg-white/80 px-2.5 py-2 shadow-sm backdrop-blur dark:border-slate-800/80 dark:bg-slate-950/60">
                    <div className="flex items-center gap-1.5 text-[10px] font-medium uppercase tracking-[0.14em] text-slate-500 dark:text-slate-400">
                      <Inbox className="h-3.5 w-3.5 text-cyan-600" />
                      本地案件
                    </div>
                    <div className="mt-1.5 flex items-baseline justify-between gap-2">
                      <span className="text-lg font-semibold leading-none text-slate-900 dark:text-slate-50">{overview?.items || 0}</span>
                      <span className="text-[10px] text-slate-500 dark:text-slate-400">已入池</span>
                    </div>
                  </div>
                  <div className="rounded-2xl border border-white/70 bg-white/80 px-2.5 py-2 shadow-sm backdrop-blur dark:border-slate-800/80 dark:bg-slate-950/60">
                    <div className="flex items-center gap-1.5 text-[10px] font-medium uppercase tracking-[0.14em] text-slate-500 dark:text-slate-400">
                      <Workflow className="h-3.5 w-3.5 text-cyan-600" />
                      待验证假设
                    </div>
                    <div className="mt-1.5 flex items-baseline justify-between gap-2">
                      <span className="text-lg font-semibold leading-none text-slate-900 dark:text-slate-50">{overview?.hypotheses || 0}</span>
                      <span className="text-[10px] text-slate-500 dark:text-slate-400">待核查</span>
                    </div>
                  </div>
                  <div className="rounded-2xl border border-white/70 bg-white/80 px-2.5 py-2 shadow-sm backdrop-blur dark:border-slate-800/80 dark:bg-slate-950/60">
                    <div className="flex items-center gap-1.5 text-[10px] font-medium uppercase tracking-[0.14em] text-slate-500 dark:text-slate-400">
                      <ListChecks className="h-3.5 w-3.5 text-cyan-600" />
                      队列任务
                    </div>
                    <div className="mt-1.5 flex items-baseline justify-between gap-2">
                      <span className="text-lg font-semibold leading-none text-slate-900 dark:text-slate-50">{overview?.queued_tasks || 0}</span>
                      <span className="text-[10px] text-slate-500 dark:text-slate-400">已排队</span>
                    </div>
                  </div>
                  <div className="rounded-2xl border border-white/70 bg-white/80 px-2.5 py-2 shadow-sm backdrop-blur dark:border-slate-800/80 dark:bg-slate-950/60">
                    <div className="flex items-center gap-1.5 text-[10px] font-medium uppercase tracking-[0.14em] text-slate-500 dark:text-slate-400">
                      <Settings2 className="h-3.5 w-3.5 text-cyan-600" />
                      已启用来源
                    </div>
                    <div className="mt-1.5 flex items-baseline justify-between gap-2">
                      <span className="text-lg font-semibold leading-none text-slate-900 dark:text-slate-50">{enabledConnectorCount}</span>
                      <span className="text-[10px] text-slate-500 dark:text-slate-400">当前接入</span>
                    </div>
                  </div>
            </div>

            {message ? (
              <div className="mt-2 rounded-2xl border border-cyan-200 bg-cyan-50/90 px-3 py-2 text-xs leading-5 text-cyan-800 dark:border-cyan-900 dark:bg-cyan-950/40 dark:text-cyan-200">
                {message}
              </div>
            ) : null}

            <div className="mt-2 rounded-2xl border border-white/70 bg-white/85 px-2.5 py-2 shadow-sm backdrop-blur dark:border-slate-800/80 dark:bg-slate-950/70">
              {renderWorkflowToolActions()}
            </div>
          </div>
        </div>
      </div>

      <Dialog open={isActionSettingsOpen} onOpenChange={(open) => { if (!open) closeActionSettings(); }}>
        <DialogContent className="flex max-h-[88vh] max-w-none flex-col overflow-hidden p-0" style={{ width: "92vw", maxWidth: "1320px" }}>
          <DialogHeader className="shrink-0 border-b border-slate-200 px-6 py-4 dark:border-slate-800">
            <DialogTitle className="flex items-center gap-2 text-base">
              <Settings2 className="h-4 w-4 text-cyan-600" />
              行动设置
            </DialogTitle>
            <DialogDescription>
              {isActionSetupRequired
                ? "进入飓风行动前，必须先确认当前行动名称并保存共享配置。每个行动会绑定自己的数据源、上下文策略、案源接口和执行策略。"
                : "管理当前行动的共享配置，包括数据源快照、案件池接口、执行策略和交付方式。"}
            </DialogDescription>
          </DialogHeader>

          <div className="min-h-0 flex-1 overflow-y-auto px-6 py-5">
            <div className="space-y-4">
              <div className="space-y-4">
                <div className="rounded-2xl border border-slate-200 bg-white p-4 dark:border-slate-800 dark:bg-gray-950">
                  <div className="flex flex-wrap items-center justify-between gap-2 text-sm font-semibold text-slate-900 dark:text-slate-100">
                    <div className="flex items-center gap-2">
                      <Save className="h-4 w-4 text-cyan-600" />
                      当前行动档案
                    </div>
                    {isActionSetupRequired ? <Badge>进入前必填</Badge> : <Badge variant="outline">当前行动：{currentActionDisplayName}</Badge>}
                  </div>
                  <div className="mt-4 grid gap-3 xl:grid-cols-[220px_minmax(0,1fr)_auto] xl:items-end">
                    <div>
                      <Label className="text-xs">已有行动</Label>
                      <Select value={actionSettingsProfileSelectionValue} onValueChange={handleActionProfileSelectionChange}>
                        <SelectTrigger className="mt-1 h-9"><SelectValue placeholder="选择已有行动" /></SelectTrigger>
                        <SelectContent>
                          <SelectItem value="__new__">新建行动</SelectItem>
                          {actionProfiles.map((profile, index) => (
                            <SelectItem key={profile.id} value={profile.id}>{profile.name || `未命名行动 ${index + 1}`}</SelectItem>
                          ))}
                        </SelectContent>
                      </Select>
                    </div>
                    <div>
                      <Label className="text-xs">当前行动名称</Label>
                      <Input className="mt-1 h-9" value={actionSettingsName} onChange={(event) => setActionSettingsName(event.target.value)} placeholder="例如：广州低报风险筛案方案" />
                      <div className="mt-2 text-xs leading-5 text-slate-500 dark:text-slate-400">{isActionSetupRequired ? "必须先命名并保存当前行动，才能开始查案、筛案、识案和打案。" : "行动名称会作为共享配置档案名，关联本行动的数据源、案源接口和执行策略。"}</div>
                    </div>
                    <Button type="button" variant="outline" className="h-9" onClick={() => openDraftForNewAction()}>
                      <Plus className="mr-1.5 h-3.5 w-3.5" />
                      新建行动
                    </Button>
                  </div>
                  <div className="mt-4 rounded-2xl border border-dashed border-slate-300 bg-slate-50/80 p-4 dark:border-slate-700 dark:bg-slate-900/50">
                    <div className="flex flex-wrap items-center justify-between gap-3">
                      <div>
                        <div className="text-sm font-medium text-slate-900 dark:text-slate-100">行动级数据源与上下文</div>
                        <div className="mt-1 text-xs leading-5 text-slate-500 dark:text-slate-400">
                          当前行动已绑定 {actionDataSourceSelectionDraft.selectedDbSourceIds.length} 个数据库数据源；{actionDataSourceSelectionDraft.generateContext ? "进入分析前自动生成上下文" : "不自动生成上下文"}。
                        </div>
                      </div>
                      <label className="flex items-center gap-2 rounded-full border border-slate-200 px-3 py-1.5 text-xs text-slate-600 dark:border-slate-800 dark:text-slate-300">
                        自动生成上下文
                        <Switch
                          checked={actionDataSourceSelectionDraft.generateContext}
                          onCheckedChange={(checked) => setActionDataSourceSelectionDraft((current) => ({ ...current, generateContext: Boolean(checked) }))}
                        />
                      </label>
                    </div>
                    <div className="mt-3 flex flex-wrap gap-2">
                      <Button type="button" variant="outline" size="sm" onClick={syncActionDataSourcesFromCurrentSelection}>
                        <Database className="mr-1.5 h-3.5 w-3.5" />
                        同步当前已选数据源
                      </Button>
                      <Button type="button" variant="outline" size="sm" onClick={() => onRequireDatabaseSourceSelection?.("请先为当前行动选择数据源，然后再保存行动设置。")}>
                        <Settings2 className="mr-1.5 h-3.5 w-3.5" />
                        选择数据源
                      </Button>
                    </div>
                  </div>
                </div>

                <div className="rounded-2xl border border-slate-200 bg-white p-4 dark:border-slate-800 dark:bg-gray-950">
                  <div className="flex flex-wrap items-start justify-between gap-3">
                    <div className="flex items-start gap-2 text-sm font-semibold text-slate-900 dark:text-slate-100">
                      <FileText className="mt-0.5 h-4 w-4 text-cyan-600" />
                      <div>
                        <div>分析思路方法核心骨架</div>
                        <div className="mt-1 text-xs font-normal leading-5 text-slate-500 dark:text-slate-400">为当前行动预设可复用的分析规则、字段抓手、召回逻辑与验证顺序；识案与 Prompt 预览只调用已保存骨架。</div>
                      </div>
                    </div>
                    <Button type="button" variant="outline" size="sm" className="h-8" onClick={saveActionDraftPromptSkeletonAsNew}>
                      <Plus className="mr-1.5 h-3.5 w-3.5" />
                      另存方法骨架
                    </Button>
                  </div>
                  <div className="mt-4 grid gap-3 xl:grid-cols-[220px_minmax(220px,0.45fr)_auto] xl:items-end">
                    <div>
                      <Label className="text-xs">已保存方法骨架</Label>
                      <Select value={actionSettingsPromptSkeleton.id} onValueChange={selectActionDraftPromptSkeleton}>
                        <SelectTrigger className="mt-1 h-9"><SelectValue /></SelectTrigger>
                        <SelectContent>
                          {actionSettingsPromptSkeletons.map((skeleton) => (
                            <SelectItem key={skeleton.id} value={skeleton.id}>{skeleton.name}</SelectItem>
                          ))}
                        </SelectContent>
                      </Select>
                    </div>
                    <div>
                      <Label className="text-xs">方法骨架名称</Label>
                      <Input className="mt-1 h-9" value={actionSettingsPromptSkeleton.name} onChange={(event) => updateActionDraftPromptSkeleton({ name: event.target.value })} placeholder="例如：进口低报分析方法骨架" />
                    </div>
                    <Button type="button" variant="outline" className="h-9" onClick={resetActionDraftPromptSkeleton}>
                      <RefreshCw className="mr-1.5 h-3.5 w-3.5" />
                      还原默认
                    </Button>
                  </div>
                  <Textarea
                    className="mt-3 min-h-[220px] text-xs leading-6"
                    value={actionSettingsPromptSkeleton.content}
                    onChange={(event) => updateActionDraftPromptSkeleton({ content: event.target.value })}
                    placeholder="逐行填写分析规则，例如任务转译、主轴识别、主体画像、行为指纹、宽召回、证据验证、风险外溢和输出格式。"
                  />
                </div>

                <div className="rounded-2xl border border-slate-200 bg-white p-4 dark:border-slate-800 dark:bg-gray-950">
                  <div className="flex flex-wrap items-start justify-between gap-3">
                    <div className="flex items-start gap-2 text-sm font-semibold text-slate-900 dark:text-slate-100">
                      <SlidersHorizontal className="mt-0.5 h-4 w-4 text-cyan-600" />
                      <div>
                        <div>专题视角权重</div>
                        <div className="mt-1 text-xs font-normal leading-5 text-slate-500 dark:text-slate-400">为当前行动设定候选专题的强化程度；预览阶段仅展示这里保存的权重，不再临时修改。</div>
                      </div>
                    </div>
                    <Button type="button" variant="outline" size="sm" className="h-8" onClick={resetActionDraftPromptThemeWeights}>
                      <RefreshCw className="mr-1.5 h-3.5 w-3.5" />
                      重置权重
                    </Button>
                  </div>
                  <div className="mt-4 grid gap-3 lg:grid-cols-2">
                    {PROMPT_THEME_DEFINITIONS.map((theme) => (
                      <div key={theme.id} className="rounded-xl border border-slate-200 px-3 py-3 dark:border-slate-800">
                        <div className="flex items-start justify-between gap-3">
                          <div className="min-w-0">
                            <div className="text-sm font-medium text-slate-900 dark:text-slate-100">{theme.label}</div>
                            <div className="mt-1 text-[11px] leading-5 text-slate-500 dark:text-slate-400">{theme.description}</div>
                          </div>
                          <Badge variant="outline">{actionSettingsPromptThemeWeights[theme.id]}%</Badge>
                        </div>
                        <input
                          type="range"
                          min={0}
                          max={200}
                          step={5}
                          aria-label={`${theme.label} 权重`}
                          value={actionSettingsPromptThemeWeights[theme.id]}
                          onChange={(event) => updateActionDraftPromptThemeWeight(theme.id, Number(event.target.value))}
                          className="mt-3 h-2 w-full cursor-pointer accent-cyan-600"
                        />
                        <div className="mt-1 flex justify-between text-[10px] text-slate-400 dark:text-slate-500">
                          <span>抑制 0%</span>
                          <span>基准 100%</span>
                          <span>强化 200%</span>
                        </div>
                      </div>
                    ))}
                  </div>
                </div>

                <div className="rounded-2xl border border-slate-200 bg-white p-4 dark:border-slate-800 dark:bg-gray-950">
                  <div className="flex items-start gap-2 text-sm font-semibold text-slate-900 dark:text-slate-100">
                    <Database className="h-4 w-4 text-cyan-600" />
                    <div>
                      <div>案件池与接口地址</div>
                      <div className="mt-1 text-xs font-normal leading-5 text-slate-500 dark:text-slate-400">每个案件池单独配置来源地址、工作方式、拉取节奏与批量大小，不再把定期拉取单独拆成一项。</div>
                    </div>
                  </div>
                  <div className="mt-3 space-y-3">
                    <div className="flex justify-end">
                      <Button type="button" variant="outline" size="sm" className="h-8" onClick={addActionDraftFetchConnector}>
                        <Plus className="mr-1.5 h-3.5 w-3.5" />
                        新增案件来源
                      </Button>
                    </div>

                    {actionSettingsFetchConnectors.length ? (
                      <div className="space-y-3">
                        <div className="space-y-2">
                          {actionSettingsFetchConnectors.map((connector) => {
                            const active = actionSettingsFetchConnector?.id === connector.id;
                            return (
                              <div
                                key={connector.id}
                                role="button"
                                tabIndex={0}
                                onClick={() => setActionSettingsFetchConnectorId(connector.id)}
                                onKeyDown={(event) => { if (event.key === "Enter" || event.key === " ") setActionSettingsFetchConnectorId(connector.id); }}
                                className={`cursor-pointer rounded-xl border px-3 py-3 transition ${active ? "border-cyan-400 bg-cyan-50 shadow-sm ring-2 ring-cyan-200 dark:border-cyan-800 dark:bg-cyan-950/30 dark:ring-cyan-900/60" : "border-slate-200 bg-white hover:border-cyan-300 hover:bg-cyan-50/50 dark:border-slate-800 dark:bg-slate-950 dark:hover:border-cyan-800 dark:hover:bg-cyan-950/20"}`}
                              >
                                <div className="flex items-start gap-3">
                                  <div className="min-w-0 flex-1 text-left">
                                    <div className="flex flex-wrap items-center gap-2">
                                      <span className="text-sm font-semibold text-slate-900 dark:text-slate-100">{connector.name || "未命名来源"}</span>
                                      <span className="inline-flex items-center rounded-full border border-cyan-200 bg-cyan-50 px-2.5 py-1 text-[10px] font-medium text-cyan-700 dark:border-cyan-800 dark:bg-cyan-950/40 dark:text-cyan-100">{getFetchConnectorWorkModeLabel(connector)}</span>
                                      <span className="inline-flex items-center rounded-full border border-slate-200 bg-slate-50 px-2.5 py-1 text-[10px] font-medium text-slate-600 dark:border-slate-700 dark:bg-slate-900 dark:text-slate-300">{getFetchConnectorPullModeLabel(connector.pull_mode)}</span>
                                      {active ? <span className="inline-flex items-center rounded-full border border-emerald-200 bg-emerald-50 px-2.5 py-1 text-[10px] font-medium text-emerald-700 dark:border-emerald-800 dark:bg-emerald-950/40 dark:text-emerald-100">当前编辑</span> : null}
                                    </div>
                                    <div className="mt-1 break-all text-[11px] leading-5 text-slate-500 dark:text-slate-400">{connector.url || "未配置地址"}</div>
                                  </div>
                                  <Button
                                    type="button"
                                    variant="ghost"
                                    size="icon"
                                    className="h-8 w-8 shrink-0"
                                    onClick={(event) => {
                                      event.stopPropagation();
                                      removeActionDraftFetchConnector(connector.id);
                                    }}
                                  >
                                    <Trash2 className="h-3.5 w-3.5 text-rose-500" />
                                  </Button>
                                </div>
                                <div className="mt-2 flex flex-wrap gap-2 text-[11px]">
                                  <span className="inline-flex items-center rounded-full bg-slate-100 px-2.5 py-1 text-slate-600 dark:bg-slate-900 dark:text-slate-300">{connector.enabled ? `拉取间隔 ${Math.max(1, Number(connector.interval_minutes || 30))} 分钟` : "仅手动触发"}</span>
                                  <span className="inline-flex items-center rounded-full bg-slate-100 px-2.5 py-1 text-slate-600 dark:bg-slate-900 dark:text-slate-300">每批 {Math.max(1, Number(connector.batch_size || 10))} 条</span>
                                </div>
                              </div>
                            );
                          })}
                        </div>

                        {actionSettingsFetchConnector ? (
                          <div className="rounded-2xl border border-slate-200 p-4 dark:border-slate-800">
                            <div className="flex flex-wrap items-start justify-between gap-3">
                              <div>
                                <div className="text-sm font-semibold text-slate-900 dark:text-slate-100">案件池详情</div>
                                <div className="mt-1 text-xs leading-5 text-slate-500 dark:text-slate-400">每个案件池在这里单独定义工作方式、来源地址、拉取节奏与返回策略。</div>
                              </div>
                              <span className="inline-flex items-center rounded-full border border-cyan-200 bg-cyan-50 px-2.5 py-1 text-[10px] font-medium text-cyan-700 dark:border-cyan-800 dark:bg-cyan-950/40 dark:text-cyan-100">当前编辑：{actionSettingsFetchConnector.name || "未命名来源"}</span>
                            </div>
                            <div className="mt-4 grid gap-3 xl:grid-cols-[minmax(280px,0.9fr)_minmax(220px,0.55fr)_minmax(220px,0.55fr)]">
                              <div>
                                <Label className="text-xs">来源名称</Label>
                                <Input className="mt-1 h-9" value={actionSettingsFetchConnector.name || ""} onChange={(event) => updateActionDraftConnector(actionSettingsFetchConnector.id, { name: event.target.value })} placeholder="例如：山东海关案件池" />
                              </div>
                              <div>
                                <Label className="text-xs">案件池工作方式</Label>
                                <Select value={getFetchConnectorWorkModeValue(actionSettingsFetchConnector)} onValueChange={(value) => updateActionDraftConnector(actionSettingsFetchConnector.id, { enabled: value === "scheduled" })}>
                                  <SelectTrigger className="mt-1 h-9"><SelectValue /></SelectTrigger>
                                  <SelectContent>
                                    <SelectItem value="scheduled">定期拉取</SelectItem>
                                    <SelectItem value="manual">按需查案</SelectItem>
                                  </SelectContent>
                                </Select>
                              </div>
                              <div>
                                <Label className="text-xs">拉取方式</Label>
                                <Select value={String(actionSettingsFetchConnector.pull_mode || "batch") === "single" ? "single" : "batch"} onValueChange={(value) => updateActionDraftConnector(actionSettingsFetchConnector.id, { pull_mode: value })}>
                                  <SelectTrigger className="mt-1 h-9"><SelectValue /></SelectTrigger>
                                  <SelectContent>
                                    <SelectItem value="batch">批量拉取</SelectItem>
                                    <SelectItem value="single">逐案拉取</SelectItem>
                                  </SelectContent>
                                </Select>
                              </div>
                            </div>
                            <div className="mt-3">
                              <Label className="text-xs">来源地址</Label>
                              <Input className="mt-1 h-9 font-mono text-xs" value={actionSettingsFetchConnector.url || ""} onChange={(event) => updateActionDraftConnector(actionSettingsFetchConnector.id, { url: event.target.value })} placeholder="http://localhost:8012/api/integration/deepanalyze/cases" />
                              <div className="mt-1 text-[11px] leading-5 text-slate-500 dark:text-slate-400">建议填写完整接口地址。来源地址较长时也会完整展示，不再压缩到窄侧栏。</div>
                            </div>
                            <div className="mt-3 grid gap-3 xl:grid-cols-3">
                              <div>
                                <Label className="text-xs">定期拉取间隔（分钟）</Label>
                                <Input
                                  className="mt-1 h-9"
                                  type="number"
                                  min={1}
                                  max={720}
                                  value={String(Math.max(1, Number(actionSettingsFetchConnector.interval_minutes || 30)))}
                                  disabled={!actionSettingsFetchConnector.enabled}
                                  onChange={(event) => updateActionDraftConnector(actionSettingsFetchConnector.id, { interval_minutes: Math.min(720, Math.max(1, Number(event.target.value || 30))) })}
                                />
                              </div>
                              <div>
                                <Label className="text-xs">拉取批量</Label>
                                <Input className="mt-1 h-9" type="number" min={1} max={100} value={String(actionSettingsFetchConnector.batch_size || 10)} onChange={(event) => updateActionDraftConnector(actionSettingsFetchConnector.id, { batch_size: Math.min(100, Math.max(1, Number(event.target.value || 10))) })} />
                              </div>
                              <div>
                                <Label className="text-xs">默认页大小</Label>
                                <Input className="mt-1 h-9" type="number" min={1} max={200} value={String(actionSettingsFetchConnector.request_params?.page_size || 20)} onChange={(event) => setActionDraftFetchConnectorRequestParam("page_size", Math.min(200, Math.max(1, Number(event.target.value || 20))))} />
                              </div>
                            </div>
                            <div className="mt-3 grid gap-3 xl:grid-cols-[minmax(220px,0.6fr)_minmax(0,1fr)]">
                              <div>
                                <Label className="text-xs">正文模式</Label>
                                <Select value={String(actionSettingsFetchConnector.request_params?.include_raw_text ?? 1)} onValueChange={(value) => setActionDraftFetchConnectorRequestParam("include_raw_text", value)}>
                                  <SelectTrigger className="mt-1 h-9"><SelectValue /></SelectTrigger>
                                  <SelectContent>
                                    <SelectItem value="1">返回正文全文</SelectItem>
                                    <SelectItem value="0">仅返回摘要</SelectItem>
                                  </SelectContent>
                                </Select>
                              </div>
                              <div className="rounded-xl border border-slate-200 bg-slate-50/80 px-3 py-3 dark:border-slate-700 dark:bg-slate-900/60">
                                <div className="text-xs font-medium text-slate-700 dark:text-slate-200">当前案件池工作画像</div>
                                <div className="mt-2 flex flex-wrap gap-2 text-[11px]">
                                  <span className="inline-flex items-center rounded-full bg-white px-2.5 py-1 text-slate-600 shadow-sm dark:bg-slate-950 dark:text-slate-300">{getFetchConnectorWorkModeLabel(actionSettingsFetchConnector)}</span>
                                  <span className="inline-flex items-center rounded-full bg-white px-2.5 py-1 text-slate-600 shadow-sm dark:bg-slate-950 dark:text-slate-300">{getFetchConnectorPullModeLabel(actionSettingsFetchConnector.pull_mode)}</span>
                                  <span className="inline-flex items-center rounded-full bg-white px-2.5 py-1 text-slate-600 shadow-sm dark:bg-slate-950 dark:text-slate-300">每批 {Math.max(1, Number(actionSettingsFetchConnector.batch_size || 10))} 条</span>
                                </div>
                              </div>
                            </div>
                          </div>
                        ) : null}
                      </div>
                    ) : (
                      <div className="rounded-xl border border-dashed border-slate-300 p-4 text-sm text-slate-500 dark:border-slate-700 dark:text-slate-400">暂无拉取型连接器，可点击“新增案件来源”。</div>
                    )}
                  </div>
                </div>

                {actionSettingsWebhookConnector ? (
                  <div className="rounded-2xl border border-slate-200 bg-white p-4 dark:border-slate-800 dark:bg-gray-950">
                    <div className="flex items-center gap-2 text-sm font-semibold text-slate-900 dark:text-slate-100">
                      <Webhook className="h-4 w-4 text-cyan-600" />
                      外部逐案推送入口
                    </div>
                    <Input className="mt-3 h-9" value={actionSettingsWebhookConnector.endpoint || "/v1/case-finding/ingest"} readOnly />
                    <Input className="mt-3 h-9" value={actionSettingsWebhookConnector.shared_token || ""} onChange={(event) => updateActionDraftConnector(actionSettingsWebhookConnector.id, { shared_token: event.target.value })} placeholder="共享令牌，可选但建议配置" />
                    <div className="mt-3 flex justify-end">
                      <Button variant="outline" size="sm" onClick={() => void copyConnectorGuide(actionSettingsWebhookConnector)}>
                        <Copy className="mr-2 h-3.5 w-3.5" />
                        {copiedConnectorId === actionSettingsWebhookConnector.id ? "已复制说明" : "复制推送说明"}
                      </Button>
                    </div>
                  </div>
                ) : null}
              </div>

              <div className="space-y-4">
                <div className="rounded-2xl border border-slate-200 bg-white p-4 dark:border-slate-800 dark:bg-gray-950">
                  <div className="flex items-center justify-between gap-3">
                    <div className="flex items-center gap-2 text-sm font-semibold text-slate-900 dark:text-slate-100">
                      <Workflow className="h-4 w-4 text-cyan-600" />
                      执行策略
                    </div>
                    <div className="flex items-center gap-2 rounded-full border border-slate-200 px-3 py-1.5 text-xs text-slate-600 dark:border-slate-800 dark:text-slate-300">
                      自动化落地
                      <Switch checked={actionSettingsConfig.enabled} onCheckedChange={(checked) => updateActionSettingsDraft((current) => ({ ...current, enabled: Boolean(checked) }))} />
                    </div>
                  </div>
                  <div className={`mt-4 grid gap-3 sm:grid-cols-2 ${!actionSettingsConfig.enabled ? "opacity-60" : ""}`}>
                    <div>
                      <Label className="text-xs">任务执行模式</Label>
                      <Select
                        value={normalizeExecutionMode(actionSettingsConfig.execution_mode)}
                        onValueChange={(value) => updateActionSettingsDraft((current) => ({ ...current, execution_mode: normalizeExecutionMode(value) }))}
                      >
                        <SelectTrigger className="mt-1 h-9" disabled={!actionSettingsConfig.enabled}><SelectValue /></SelectTrigger>
                        <SelectContent>
                          <SelectItem value="background">后台模式（仅入队）</SelectItem>
                          <SelectItem value="foreground">前台模式（入队后给主分析入口）</SelectItem>
                        </SelectContent>
                      </Select>
                    </div>
                    <div>
                      <Label className="text-xs">执行方式</Label>
                      <Select value={actionSettingsConfig.automation_mode} onValueChange={(value) => updateActionSettingsDraft((current) => ({
                        ...current,
                        automation_mode: normalizeAutomationMode(value),
                        queue: {
                          ...current.queue,
                          auto_enqueue: normalizeAutomationMode(value) !== "review_first",
                          approval_required: normalizeAutomationMode(value) === "review_first",
                        },
                      }))}>
                        <SelectTrigger className="mt-1 h-9" disabled={!actionSettingsConfig.enabled}><SelectValue /></SelectTrigger>
                        <SelectContent>
                          <SelectItem value="review_first">人工复核后入队</SelectItem>
                          <SelectItem value="auto_queue">自动入队</SelectItem>
                          <SelectItem value="full_auto">自动入队并导出</SelectItem>
                        </SelectContent>
                      </Select>
                    </div>
                    <div>
                      <Label className="text-xs">队列并发</Label>
                      <Input className="mt-1 h-9" type="number" min={1} max={8} value={actionSettingsConfig.queue.concurrency} disabled={!actionSettingsConfig.enabled} onChange={(event) => updateActionSettingsDraft((current) => ({ ...current, queue: { ...current.queue, concurrency: Math.max(1, Number(event.target.value || 1)) } }))} />
                    </div>
                    <div>
                      <Label className="text-xs">运行输出目录</Label>
                      <div className="mt-1 flex gap-2">
                        <Input className="h-9" value={actionSettingsConfig.outputs.output_dir} disabled={!actionSettingsConfig.enabled} onChange={(event) => updateActionSettingsDraft((current) => ({ ...current, outputs: { ...current.outputs, output_dir: event.target.value } }))} />
                        <Button
                          type="button"
                          variant="outline"
                          size="sm"
                          className="h-9 shrink-0"
                          disabled={!actionSettingsConfig.outputs.output_dir.trim()}
                          onClick={() => openWorkspacePath(actionSettingsConfig.outputs.output_dir, {
                            directory: true,
                            notice: "运行输出目录已打开",
                            emptyMessage: "运行输出目录为空，无法打开",
                          })}
                        >
                          <ExternalLink className="mr-1.5 h-3.5 w-3.5" />
                          打开
                        </Button>
                      </div>
                    </div>
                    <div>
                      <Label className="text-xs">报告保存目录</Label>
                      <div className="mt-1 flex gap-2">
                        <Input className="h-9" value={actionSettingsConfig.outputs.delivery_dir} disabled={!actionSettingsConfig.enabled} onChange={(event) => updateActionSettingsDraft((current) => ({ ...current, outputs: { ...current.outputs, delivery_dir: event.target.value } }))} />
                        <Button
                          type="button"
                          variant="outline"
                          size="sm"
                          className="h-9 shrink-0"
                          disabled={!actionSettingsConfig.outputs.delivery_dir.trim()}
                          onClick={() => openWorkspacePath(actionSettingsConfig.outputs.delivery_dir, {
                            directory: true,
                            notice: "报告目录已打开",
                            emptyMessage: "报告保存目录为空，无法打开",
                          })}
                        >
                          <ExternalLink className="mr-1.5 h-3.5 w-3.5" />
                          打开
                        </Button>
                      </div>
                    </div>
                    <div>
                      <Label className="text-xs">完成后保存方式</Label>
                      <Select value={actionSettingsConfig.outputs.save_mode} onValueChange={(value) => updateActionSettingsDraft((current) => ({ ...current, outputs: { ...current.outputs, save_mode: value } }))}>
                        <SelectTrigger className="mt-1 h-9" disabled={!actionSettingsConfig.enabled}><SelectValue /></SelectTrigger>
                        <SelectContent>
                          <SelectItem value="report_only">仅保存报告</SelectItem>
                          <SelectItem value="project_only">仅保存完整项目</SelectItem>
                          <SelectItem value="report_and_project">报告 + 完整项目</SelectItem>
                        </SelectContent>
                      </Select>
                    </div>
                    <div>
                      <Label className="text-xs">交付打包方式</Label>
                      <Select value={actionSettingsConfig.outputs.package_mode} onValueChange={(value) => updateActionSettingsDraft((current) => ({ ...current, outputs: { ...current.outputs, package_mode: value } }))}>
                        <SelectTrigger className="mt-1 h-9" disabled={!actionSettingsConfig.enabled}><SelectValue /></SelectTrigger>
                        <SelectContent>
                          <SelectItem value="separate">分别保存</SelectItem>
                          <SelectItem value="zip">打包为 ZIP</SelectItem>
                        </SelectContent>
                      </Select>
                    </div>
                    <div className="sm:col-span-2">
                      <Label className="text-xs">完成后清理策略</Label>
                      <Select value={actionSettingsConfig.outputs.cleanup_mode} onValueChange={(value) => updateActionSettingsDraft((current) => ({ ...current, outputs: { ...current.outputs, cleanup_mode: value } }))}>
                        <SelectTrigger className="mt-1 h-9" disabled={!actionSettingsConfig.enabled}><SelectValue /></SelectTrigger>
                        <SelectContent>
                          <SelectItem value="none">不清理</SelectItem>
                          <SelectItem value="runtime_only">仅清理运行区</SelectItem>
                          <SelectItem value="runtime_and_workspace_outputs">清理运行区 + 任务单</SelectItem>
                        </SelectContent>
                      </Select>
                    </div>
                  </div>

                  <div className="mt-4 grid gap-2 text-xs">
                    <label className="flex items-center justify-between rounded-xl border border-slate-200 px-3 py-2 dark:border-slate-800">
                      自动输出任务单
                      <Switch checked={actionSettingsConfig.outputs.auto_export_plan} disabled={!actionSettingsConfig.enabled} onCheckedChange={(checked) => updateActionSettingsDraft((current) => ({ ...current, outputs: { ...current.outputs, auto_export_plan: Boolean(checked) } }))} />
                    </label>
                    <label className="flex items-center justify-between rounded-xl border border-slate-200 px-3 py-2 dark:border-slate-800">
                      每个案件分析完成后清理当前分析区
                      <Switch checked={actionSettingsConfig.outputs.clear_analysis_on_completion} disabled={!actionSettingsConfig.enabled} onCheckedChange={(checked) => updateActionSettingsDraft((current) => ({ ...current, outputs: { ...current.outputs, clear_analysis_on_completion: Boolean(checked) } }))} />
                    </label>
                  </div>
                </div>

                <div className="rounded-2xl border border-slate-200 bg-white p-4 dark:border-slate-800 dark:bg-gray-950">
                  <div className="flex items-center gap-2 text-sm font-semibold text-slate-900 dark:text-slate-100">
                    <FileText className="h-4 w-4 text-cyan-600" />
                    交付报告类型
                  </div>
                  <div className="mt-3 grid gap-2 sm:grid-cols-3">
                    {CASE_REPORT_FORMAT_OPTIONS.map((formatOption) => {
                      const checked = actionSettingsConfig.outputs.report_formats.includes(formatOption.value);
                      return (
                        <label key={formatOption.value} className="flex items-center justify-between rounded-lg border border-slate-200 px-3 py-2 text-xs dark:border-slate-800">
                          <span>{formatOption.label}</span>
                          <Checkbox checked={checked} disabled={!actionSettingsConfig.enabled} onCheckedChange={(nextChecked) => updateActionSettingsDraft((current) => {
                            const nextFormats = Boolean(nextChecked)
                              ? Array.from(new Set([...(current.outputs.report_formats || []), formatOption.value]))
                              : (current.outputs.report_formats || []).filter((item) => item !== formatOption.value);
                            return { ...current, outputs: { ...current.outputs, report_formats: nextFormats.length ? nextFormats : ["md"] } };
                          })} />
                        </label>
                      );
                    })}
                  </div>
                  <div className="mt-3 rounded-xl border border-dashed border-slate-300 px-3 py-2 text-[11px] leading-5 text-slate-500 dark:border-slate-700 dark:text-slate-400">
                    当前策略：{saveModeLabel(actionSettingsConfig.outputs.save_mode)}，{packageModeLabel(actionSettingsConfig.outputs.package_mode)}，{cleanupModeLabel(actionSettingsConfig.outputs.cleanup_mode)}。
                  </div>
                </div>
              </div>
            </div>
          </div>

          <DialogFooter className="shrink-0 border-t border-slate-200 px-6 py-4 dark:border-slate-800">
            <Button variant="outline" onClick={closeActionSettings} disabled={isSaving || isActionSetupRequired}>不保存关闭</Button>
            <Button onClick={() => void saveActionSettings()} disabled={isSaving || !actionSettingsName.trim()}>
              {isSaving ? <Loader2 className="mr-2 h-4 w-4 animate-spin" /> : <Save className="mr-2 h-4 w-4" />}
              保存行动设置
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>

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

      <Dialog open={Boolean(promptPreviewTarget)} onOpenChange={(open) => { if (!open) setPromptPreviewTarget(null); }}>
        <DialogContent className="flex max-h-[90vh] max-w-none flex-col overflow-hidden p-0" style={{ width: "70vw", maxWidth: "70vw", height: "min(90vh, 980px)" }}>
          <DialogHeader className="shrink-0 border-b border-slate-200 px-6 py-4 dark:border-slate-800">
            <div className="flex flex-wrap items-center justify-between gap-3">
              <DialogTitle className="flex items-center gap-2 text-base">
                <CircleHelp className="h-4 w-4 text-cyan-600" />
                推送前 Prompt 预览
              </DialogTitle>
              {promptPreviewTarget?.kind === "remote" && promptPreviewRemoteIndex >= 0 ? (
                <div className="flex items-center gap-2 text-xs text-slate-500 dark:text-slate-400">
                  <Badge variant="outline">{promptPreviewRemoteIndex + 1} / {promptPreviewRemoteItems.length}</Badge>
                </div>
              ) : null}
            </div>
            <DialogDescription>
              {promptPreviewTarget?.kind === "remote" ? "远端案件" : "本地案件"}将在这里只读核对专题视角权重、案情核心要素和当前行动调用的分析思路方法核心骨架；如需修改，请回到“行动设置”。
            </DialogDescription>
          </DialogHeader>

          <div className="min-h-0 flex-1 overflow-y-auto px-5 py-5">
            {promptPreviewBlueprint ? (
              <div className="grid min-h-full gap-4 xl:grid-cols-[minmax(270px,0.76fr)_minmax(330px,1fr)_minmax(420px,1.34fr)]">
                <section className="rounded-2xl border border-slate-200 bg-slate-50/80 p-4 dark:border-slate-800 dark:bg-slate-900/60">
                  <div className="text-sm font-semibold text-slate-900 dark:text-slate-100">专题视角权重</div>
                  <div className="mt-1 text-xs leading-6 text-slate-500 dark:text-slate-400">调用当前行动设置中的权重；专题只作为候选增强视角，不替代分析思路方法核心骨架与证据核验。</div>
                  <div className="mt-4 divide-y divide-slate-200 rounded-xl border border-slate-200 bg-white dark:divide-slate-800 dark:border-slate-800 dark:bg-gray-950">
                    {promptPreviewBlueprint.thematicCandidates.map((candidate) => (
                      <div key={candidate.id} className="px-3 py-3">
                        <div className="flex items-start justify-between gap-3">
                          <div className="min-w-0">
                            <div className="text-sm font-medium text-slate-900 dark:text-slate-100">{candidate.label}</div>
                            <div className="mt-1 text-[11px] leading-5 text-slate-500 dark:text-slate-400">{candidate.description}</div>
                          </div>
                          <Badge variant={candidate.active ? "default" : "outline"}>{candidate.weight}%</Badge>
                        </div>
                        {candidate.matchedSignals.length ? (
                          <div className="mt-2 text-[11px] leading-5 text-cyan-700 dark:text-cyan-200">命中：{candidate.matchedSignals.join("；")}</div>
                        ) : null}
                      </div>
                    ))}
                  </div>
                </section>

                <section className="rounded-2xl border border-slate-200 bg-white p-4 dark:border-slate-800 dark:bg-gray-950">
                  <div className="text-sm font-semibold text-slate-900 dark:text-slate-100">案情核心要素</div>
                  <div className="mt-1 text-xs leading-6 text-slate-500 dark:text-slate-400">用于确认本案锚点、数据约束和首轮可落地抓手。</div>
                  <div className="mt-4 divide-y divide-slate-200 rounded-xl border border-slate-200 dark:divide-slate-800 dark:border-slate-800">
                    <div className="px-3 py-3">
                      <div className="text-xs font-semibold text-slate-500 dark:text-slate-400">案件锚点</div>
                      <div className="mt-2 space-y-1 text-xs leading-6 text-slate-700 dark:text-slate-200">
                        {promptPreviewBlueprint.anchorLines.map((line) => <div key={line}>{line}</div>)}
                      </div>
                    </div>
                    <div className="px-3 py-3">
                      <div className="text-xs font-semibold text-slate-500 dark:text-slate-400">数据约束与抓手</div>
                      <div className="mt-2 space-y-1 text-xs leading-6 text-slate-700 dark:text-slate-200">
                        {promptPreviewBlueprint.constraintLines.map((line) => <div key={line}>{line}</div>)}
                      </div>
                    </div>
                    <div className="px-3 py-3">
                      <div className="text-xs font-semibold text-slate-500 dark:text-slate-400">本轮任务目标</div>
                      <div className="mt-2 space-y-1 text-xs leading-6 text-slate-700 dark:text-slate-200">
                        {numberedLines(promptPreviewBlueprint.goalLines).map((line) => <div key={line}>{line}</div>)}
                      </div>
                    </div>
                  </div>
                </section>

                <section className="rounded-2xl border border-slate-200 bg-white p-4 dark:border-slate-800 dark:bg-gray-950">
                  <div className="flex flex-wrap items-start justify-between gap-3">
                    <div>
                      <div className="text-sm font-semibold text-slate-900 dark:text-slate-100">分析思路方法核心骨架</div>
                      <div className="mt-1 text-xs leading-6 text-slate-500 dark:text-slate-400">当前调用：{activePromptSkeleton.name}。骨架只能在“行动设置”中修改和保存。</div>
                    </div>
                    <Badge variant="outline">已保存方法骨架</Badge>
                  </div>
                  <div className="mt-4 space-y-2 text-xs leading-6 text-slate-700 dark:text-slate-200">
                    {numberedLines(promptPreviewBlueprint.commonDeepDiveLines).map((line) => (
                      <div key={line} className="rounded-xl border border-slate-200 bg-slate-50 px-3 py-2 dark:border-slate-800 dark:bg-slate-900/60">{line}</div>
                    ))}
                  </div>
                </section>
              </div>
            ) : null}
          </div>

          <DialogFooter className="shrink-0 border-t border-slate-200 px-6 py-4 dark:border-slate-800">
            {promptPreviewTarget?.kind === "remote" ? (
              <div className="mr-auto flex items-center gap-2">
                <Button variant="outline" onClick={() => movePromptPreview(-1)} disabled={promptPreviewRemoteIndex <= 0}>
                  <ChevronLeft className="mr-2 h-4 w-4" />
                  上一个
                </Button>
                <span className="min-w-[72px] rounded-full border border-slate-200 bg-slate-50 px-3 py-1.5 text-center text-xs font-medium text-slate-600 dark:border-slate-800 dark:bg-slate-900 dark:text-slate-300">
                  {promptPreviewRemoteIndex + 1} / {promptPreviewRemoteItems.length}
                </span>
                <Button variant="outline" onClick={() => movePromptPreview(1)} disabled={promptPreviewRemoteIndex < 0 || promptPreviewRemoteIndex >= promptPreviewRemoteItems.length - 1}>
                  下一个
                  <ChevronRight className="ml-2 h-4 w-4" />
                </Button>
              </div>
            ) : null}
            <Button onClick={() => setPromptPreviewTarget(null)}>完成</Button>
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
            <DialogDescription>{readerCase?.summary || "可在此完整阅读案情，再决定是否形成目标任务或制定分析方案。"}</DialogDescription>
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
        <div className="space-y-3">
          <section className="space-y-3">
            {workflowStep === "source" ? (
            <div className="rounded-2xl border border-cyan-300 bg-cyan-50/40 p-3 shadow-sm dark:border-cyan-800 dark:bg-cyan-950/20">
              <div className="rounded-2xl border border-slate-200 bg-white/85 px-4 py-3 text-xs leading-6 text-slate-600 shadow-sm dark:border-slate-800 dark:bg-slate-950/60 dark:text-slate-300">
                当前查案入口：{sourceMode === "remote" ? "案池查询" : "人工录入"}。可直接使用上方“案池查询 / 人工录入”按钮切换，不再需要额外入口卡片。
              </div>

              {sourceMode === "remote" ? (
                activeFetchConnector ? (
                  <div className="mt-4 space-y-4">
                    <div className="rounded-2xl border border-slate-200 bg-white p-4 dark:border-slate-800 dark:bg-gray-950">
                      <div className="flex flex-wrap items-center justify-between gap-2">
                        <div className="flex items-center gap-2 text-sm font-medium text-slate-900 dark:text-slate-100">
                          <Search className="h-4 w-4 text-cyan-600" />
                          查询条件
                        </div>
                        <div className="max-w-full truncate rounded-full border border-slate-200 px-3 py-1 text-[11px] text-slate-500 dark:border-slate-800 dark:text-slate-400" title={activeFetchConnector.url || ""}>
                          接口：{activeFetchConnector.url || "请在行动设置中配置"}
                        </div>
                      </div>
                      <div className="mt-4 grid gap-3 md:grid-cols-2 xl:grid-cols-4">
                        <div>
                          <Label className="text-xs">案件来源</Label>
                          <Select
                            value={activeFetchConnector.id}
                            onValueChange={(value) => {
                              setSelectedFetchConnectorId(value);
                              setRemotePreview(null);
                              setSelectedRemoteIds([]);
                              setActiveRemoteItemId(null);
                            }}
                          >
                            <SelectTrigger className="mt-1 h-9"><SelectValue placeholder="选择案件来源" /></SelectTrigger>
                            <SelectContent>
                              {fetchConnectors.map((connector) => (
                                <SelectItem key={connector.id} value={connector.id}>{connector.name || "未命名来源"}</SelectItem>
                              ))}
                            </SelectContent>
                          </Select>
                        </div>
                        <div>
                          <Label className="text-xs">关键词</Label>
                          <Input
                            className="mt-1 h-9"
                            value={String(activeFetchConnector.request_params?.query || "")}
                            onChange={(event) => setFetchConnectorRequestParam("query", event.target.value)}
                            onKeyDown={(event) => {
                              if (event.key === "Enter") {
                                event.preventDefault();
                                handleCasePoolQuery();
                              }
                            }}
                            placeholder="标题、案件号、正文关键词，回车即可查询"
                          />
                        </div>
                        <MultiSelectFilter label="直属海关" options={remoteCustomsOptions} selectedValues={selectedRemoteCustoms} onChange={(values) => setFetchConnectorRequestParam("customs_level1", values)} />
                        <MultiSelectFilter label="案件类型" options={remoteCaseTypeOptions} selectedValues={selectedRemoteCaseTypes} onChange={(values) => setFetchConnectorRequestParam("case_type", values)} />
                        <MultiSelectFilter label="案件性质" options={remoteCaseNatureOptions} selectedValues={selectedRemoteCaseNatures} onChange={(values) => setFetchConnectorRequestParam("case_nature", values)} />
                        <div>
                          <Label className="text-xs">每页条数</Label>
                          <Input className="mt-1 h-9" type="number" min={1} max={200} value={String(activeFetchConnector.request_params?.page_size || 20)} onChange={(event) => setFetchConnectorRequestParam("page_size", Math.min(200, Math.max(1, Number(event.target.value || 20))))} />
                        </div>
                        <div>
                          <Label className="text-xs">页码</Label>
                          <Input className="mt-1 h-9" type="number" min={1} value={String(activeFetchConnector.request_params?.page || remotePreview?.page || 1)} onChange={(event) => setFetchConnectorRequestParam("page", Math.max(1, Number(event.target.value || 1)))} />
                        </div>
                        <div>
                          <Label className="text-xs">正文模式</Label>
                          <Select value={String(activeFetchConnector.request_params?.include_raw_text ?? 1)} onValueChange={(value) => setFetchConnectorRequestParam("include_raw_text", value)}>
                            <SelectTrigger className="mt-1 h-9"><SelectValue /></SelectTrigger>
                            <SelectContent>
                              <SelectItem value="1">返回正文全文</SelectItem>
                              <SelectItem value="0">仅返回摘要</SelectItem>
                            </SelectContent>
                          </Select>
                        </div>
                      </div>
                    </div>

                    {remotePreview ? (
                      <div className="rounded-2xl border border-slate-200 bg-white p-4 dark:border-slate-800 dark:bg-gray-950">
                        <div className="flex flex-wrap items-start justify-between gap-3 text-xs text-slate-600 dark:text-slate-300">
                          <div className="pt-1">第 {remotePreview.page} 页，共 {remotePreview.total} 条，当前显示 {screeningRemoteItems.length} 条；源 {remotePreview.source || activeFetchConnector.name}</div>
                          <div className="flex flex-wrap items-end justify-end gap-2">
                            <Button variant={screeningSelectedOnly ? "default" : "outline"} size="sm" onClick={() => setScreeningSelectedOnly((prev) => !prev)}>{screeningSelectedOnly ? "显示全部" : "只看已勾选"}</Button>
                            <Button variant="outline" size="sm" onClick={() => toggleSelectAllRemoteCases(screeningRemoteItems)} disabled={!screeningRemoteItems.length}>{allScreeningRemoteSelected ? "清空当前筛选" : "全选当前筛选"}</Button>
                            <Badge variant="outline">已勾选 {selectedRemoteIds.length}</Badge>
                            <div className="w-[168px]">
                              <MultiSelectFilter label="结果海关" options={remoteCustomsOptions} selectedValues={screeningCustomsFilters} placeholder="全部海关" onChange={setScreeningCustomsFilters} />
                            </div>
                            <div className="w-[168px]">
                              <MultiSelectFilter label="结果类型" options={remoteCaseTypeOptions} selectedValues={screeningCaseTypeFilters} placeholder="全部类型" onChange={setScreeningCaseTypeFilters} />
                            </div>
                          </div>
                        </div>
                        <div className="mt-3 flex flex-wrap items-center gap-2">
                          <div className="relative min-w-[240px] flex-1">
                            <Search className="pointer-events-none absolute left-3 top-1/2 h-3.5 w-3.5 -translate-y-1/2 text-slate-400" />
                            <Input className="h-8 pl-8 text-xs" value={screeningQuery} onChange={(event) => setScreeningQuery(event.target.value)} placeholder="在当前结果中按标题、摘要、案号、海关或类别筛选" />
                          </div>
                        </div>
                        <div className="mt-4 grid gap-4 xl:grid-cols-[minmax(260px,0.78fr)_minmax(0,1.22fr)]">
                          <div className="max-h-[560px] space-y-2 overflow-y-auto pr-1">
                            {remotePreviewItems.length === 0 ? (
                              <div className="rounded-2xl border border-dashed border-slate-300 p-6 text-sm text-slate-500 dark:border-slate-700 dark:text-slate-400">没有符合条件的案件。请调整查询条件后重新查询。</div>
                            ) : screeningRemoteItems.length === 0 ? (
                              <div className="rounded-2xl border border-dashed border-slate-300 p-6 text-sm text-slate-500 dark:border-slate-700 dark:text-slate-400">当前筛选条件下没有案件，可清空关键词、结果条件或“只看已勾选”。</div>
                            ) : screeningRemoteItems.map((item) => {
                              const isActive = activeRemoteItem?.id === item.id;
                              const isChecked = selectedRemoteIds.includes(item.id);
                              const displayTitle = normalizeCaseTitleForDisplay(item.title);
                              const displayTags = buildCaseDisplayTags({
                                caseType: item.case_type,
                                caseNature: item.case_nature,
                                customsLevel1: item.customs_level1,
                                customsLevel2: item.customs_level2,
                                quickTags: item.quick_tags,
                              }, 3);
                              return (
                                <div key={item.id} className={`rounded-2xl border p-3 transition ${isActive ? "border-cyan-700 bg-cyan-100 shadow-sm ring-2 ring-cyan-300 dark:border-cyan-400 dark:bg-cyan-950/50 dark:ring-cyan-800" : "border-slate-200 bg-white dark:border-slate-800 dark:bg-gray-950"}`}>
                                  <div className="flex items-start gap-3">
                                    <Checkbox className="mt-0.5 h-5 w-5 rounded border-2 border-slate-600 bg-white shadow-sm data-[state=checked]:border-cyan-700 data-[state=checked]:bg-cyan-700 dark:border-slate-300 dark:bg-slate-950" checked={isChecked} onCheckedChange={(checked) => toggleRemoteSelection(item.id, Boolean(checked))} />
                                    <button type="button" onClick={() => setActiveRemoteItemId(item.id)} className="min-w-0 flex-1 text-left">
                                      <div className="flex flex-wrap items-center gap-1.5">
                                        <div className="min-w-0 max-w-full truncate text-sm font-semibold text-slate-900 dark:text-slate-100" title={displayTitle}>{displayTitle}</div>
                                        {displayTags.map((tag) => <Badge key={`${item.id}-${tag}`} variant="outline">{tag}</Badge>)}
                                      </div>
                                      <div className="mt-2 line-clamp-2 text-[11px] leading-5 text-slate-500 dark:text-slate-400">{item.summary}</div>
                                    </button>
                                  </div>
                                </div>
                              );
                            })}
                          </div>
                          <div className="min-h-[360px] rounded-2xl border border-slate-200 bg-slate-50/80 p-4 dark:border-slate-800 dark:bg-slate-900/60">
                            {activeRemoteItem ? (
                              <div className="space-y-4">
                                <div className="flex flex-wrap items-start justify-between gap-3">
                                  <div className="min-w-0">
                                    <div className="flex flex-wrap items-center gap-1.5">
                                      <div className="text-base font-semibold text-slate-900 dark:text-slate-100">{normalizeCaseTitleForDisplay(activeRemoteItem.title)}</div>
                                      {buildCaseDisplayTags({
                                        caseType: activeRemoteItem.case_type,
                                        caseNature: activeRemoteItem.case_nature,
                                        customsLevel1: activeRemoteItem.customs_level1,
                                        customsLevel2: activeRemoteItem.customs_level2,
                                        quickTags: activeRemoteItem.quick_tags,
                                      }, 4).map((tag) => <Badge key={`detail-title-${activeRemoteItem.id}-${tag}`} variant="outline">{tag}</Badge>)}
                                    </div>
                                    <div className="mt-2 text-xs leading-6 text-slate-600 dark:text-slate-300">{activeRemoteItem.summary}</div>
                                  </div>
                                  <Badge variant="outline">严重度 {activeRemoteItem.severity}</Badge>
                                </div>
                                <div className="flex flex-wrap gap-2 text-[11px] text-slate-500 dark:text-slate-400">
                                  {activeRemoteItem.case_no ? <Badge variant="outline">案件号 {activeRemoteItem.case_no}</Badge> : null}
                                  {activeRemoteItem.publish_date ? <Badge variant="outline">发布日期 {activeRemoteItem.publish_date}</Badge> : null}
                                  {activeRemoteItem.source_label ? <Badge variant="outline">{activeRemoteItem.source_label}</Badge> : null}
                                </div>
                                <div>
                                  <div className="mb-2 text-[11px] font-medium uppercase tracking-[0.18em] text-slate-500 dark:text-slate-400">案件详情</div>
                                  <div className="max-h-[360px] overflow-y-auto rounded-2xl border border-slate-200 bg-white px-4 py-3 text-xs leading-6 text-slate-700 dark:border-slate-800 dark:bg-gray-950 dark:text-slate-200 whitespace-pre-wrap">{activeRemoteItem.content || activeRemoteItem.summary || "暂无详情。"}</div>
                                </div>
                              </div>
                            ) : (
                              <div className="flex h-full min-h-[320px] items-center justify-center text-sm text-slate-500 dark:text-slate-400">请选择左侧案件查看详情。</div>
                            )}
                          </div>
                        </div>
                      </div>
                    ) : (
                      <div className="rounded-2xl border border-dashed border-slate-300 bg-white/80 p-6 text-sm text-slate-500 dark:border-slate-700 dark:bg-gray-950/60 dark:text-slate-400">设置查询条件后，使用上方操作区的“案池查询”获取远端结果。</div>
                    )}
                  </div>
                ) : (
                  <div className="mt-4 rounded-2xl border border-dashed border-slate-300 p-6 text-sm text-slate-500 dark:border-slate-700 dark:text-slate-400">暂未找到可用的拉取型连接器，请先在“行动设置”中配置案件接口地址。</div>
                )
              ) : (
                <div className="mt-4 grid gap-4 lg:grid-cols-[minmax(0,1fr)_320px]">
                  <div className="rounded-2xl border border-slate-200 bg-white p-4 dark:border-slate-800 dark:bg-gray-950">
                    <div className="flex items-center gap-2 text-sm font-medium text-slate-900 dark:text-slate-100"><PenSquare className="h-4 w-4 text-cyan-600" />案情录入台</div>
                    <div className="mt-3 min-h-[220px] rounded-2xl border border-slate-200 bg-slate-50 px-4 py-3 text-xs leading-6 text-slate-600 dark:border-slate-800 dark:bg-slate-900 dark:text-slate-300 whitespace-pre-wrap">
                      {manualCaseInput.trim() ? `${manualCaseInput.slice(0, 1200)}${manualCaseInput.length > 1200 ? "\n\n..." : ""}` : "尚未录入案件原文。点击上方“人工录入”即可打开录入框并进入结构化解析。"}
                    </div>
                  </div>
                  <div className="rounded-2xl border border-slate-200 bg-white p-4 dark:border-slate-800 dark:bg-gray-950">
                    <div className="flex items-center gap-2 text-sm font-medium text-slate-900 dark:text-slate-100"><Target className="h-4 w-4 text-cyan-600" />解析结果预告</div>
                    <div className="mt-3 text-xs leading-6 text-slate-600 dark:text-slate-300">
                      {manualAnalysis?.analysis_targets?.length ? `建议优先方向：${manualAnalysis.analysis_targets.join("、")}` : `当前已连接 ${selectedDatabaseSources.length || 0} 个业务数据源；提交解析后，这里会出现可落地的核查方向与数据字段依据。`}
                    </div>
                  </div>
                </div>
              )}
            </div>
            ) : null}

            {workflowStep === "screening" ? (
            <div className="rounded-2xl border border-cyan-300 bg-cyan-50/40 p-3 shadow-sm dark:border-cyan-800 dark:bg-cyan-950/20">
              <div className="flex items-start justify-between gap-3">
                <div className="flex items-start gap-3 text-sm font-semibold text-slate-900 dark:text-slate-100">
                  <span className="flex h-9 w-9 items-center justify-center rounded-full border border-cyan-200 bg-cyan-50 text-xs font-semibold text-cyan-700 dark:border-cyan-800 dark:bg-cyan-950/40 dark:text-cyan-300">02</span>
                  <div className="space-y-1">
                    <div className="text-sm font-semibold">筛选目标案件</div>
                    <div className="text-xs font-medium leading-5 text-slate-600 dark:text-slate-300">先锁定目标案件，再选择逐案制定方案或按默认方式批量生成方案。</div>
                  </div>
                </div>
                <div className="flex flex-wrap items-center gap-2">
                  <Badge variant="outline">{sourceMode === "remote" ? `已选 ${selectedRemoteIds.length}` : manualAnalysis ? "已完成解析" : "待解析"}</Badge>
                  {sourceMode === "manual" ? (
                    <Button size="sm" className="h-8" onClick={handleMoveToPlanDesign} disabled={!manualAnalysis?.item}>
                      <Target className="mr-2 h-3.5 w-3.5" />
                      进入制定方案
                    </Button>
                  ) : null}
                </div>
              </div>

              {sourceMode === "remote" ? (
                remotePreviewItems.length === 0 ? (
                  <div className="mt-4 rounded-2xl border border-dashed border-slate-300 p-6 text-sm text-slate-500 dark:border-slate-700 dark:text-slate-400">
                    先在“选择案源”页查询并勾选案件，再进入这里形成目标任务。
                  </div>
                ) : (
                  <div className="mt-4 grid gap-4 xl:grid-cols-[minmax(260px,0.8fr)_minmax(0,1.2fr)]">
                    <div className="max-h-[580px] space-y-3 overflow-y-auto pr-1">
                      {visibleTargetRemoteItems.length === 0 ? (
                        <div className="rounded-2xl border border-dashed border-slate-300 p-6 text-sm text-slate-500 dark:border-slate-700 dark:text-slate-400">请先在“选择案源”页勾选目标案件。</div>
                      ) : visibleTargetRemoteItems.map((item) => {
                        const isActive = activeRemoteItem?.id === item.id;
                        const displayTitle = normalizeCaseTitleForDisplay(item.title);
                        const displayTags = buildCaseDisplayTags({
                          caseType: item.case_type,
                          caseNature: item.case_nature,
                          customsLevel1: item.customs_level1,
                          customsLevel2: item.customs_level2,
                          quickTags: item.quick_tags,
                        }, 3);
                        return (
                          <div
                            key={`target-${item.id}`}
                            role="button"
                            tabIndex={0}
                            onClick={() => setActiveRemoteItemId(item.id)}
                            onKeyDown={(event) => { if (event.key === "Enter" || event.key === " ") setActiveRemoteItemId(item.id); }}
                            className={`cursor-pointer rounded-2xl border p-3 transition ${isActive ? "border-amber-600 bg-amber-100 shadow-md ring-2 ring-amber-300 dark:border-amber-300 dark:bg-amber-950/50 dark:ring-amber-800" : "border-slate-200 bg-white hover:border-amber-300 hover:bg-amber-50/50 dark:border-slate-800 dark:bg-gray-950 dark:hover:border-amber-800 dark:hover:bg-amber-950/20"}`}
                          >
                            <div className="w-full text-left">
                              <div className="flex flex-wrap items-center gap-1.5">
                                <div className="text-sm font-semibold text-slate-900 dark:text-slate-100">{displayTitle}</div>
                                {displayTags.map((tag) => <Badge key={`target-${item.id}-${tag}`} variant="outline">{tag}</Badge>)}
                              </div>
                              <div className="mt-1 line-clamp-2 text-xs leading-6 text-slate-500 dark:text-slate-400">{item.summary}</div>
                            </div>
                            <div className="mt-3 flex flex-wrap items-center justify-between gap-2">
                              <Badge variant="outline">严重度 {item.severity}</Badge>
                              <div className="flex flex-wrap items-center gap-2">
                                <Button
                                  size="sm"
                                  variant="ghost"
                                  className="h-8 text-rose-600 hover:bg-rose-50 hover:text-rose-700 dark:text-rose-300 dark:hover:bg-rose-950/40"
                                  onClick={(event) => {
                                    event.stopPropagation();
                                    toggleRemoteSelection(item.id, false);
                                  }}
                                >
                                  <X className="mr-1.5 h-3.5 w-3.5" />
                                  移出目标
                                </Button>
                                <Button size="sm" variant="outline" onClick={(event) => { event.stopPropagation(); setActiveRemoteItemId(item.id); setActivePlanRemoteItemId(item.id); setWorkflowStep("ingest"); }}>
                                  <Target className="mr-2 h-3.5 w-3.5" />
                                  逐案制定方案
                                </Button>
                              </div>
                            </div>
                          </div>
                        );
                      })}
                    </div>
                    <div className="rounded-2xl border border-slate-200 bg-white p-4 dark:border-slate-800 dark:bg-gray-950">
                      {activeRemoteItem && activeRemotePromptBlueprint ? (
                        <div className="space-y-4">
                          <div>
                            <div className="flex flex-wrap items-center gap-1.5">
                              <div className="text-sm font-semibold text-slate-900 dark:text-slate-100">{normalizeCaseTitleForDisplay(activeRemoteItem.title)}</div>
                              {buildCaseDisplayTags({
                                caseType: activeRemoteItem.case_type,
                                caseNature: activeRemoteItem.case_nature,
                                customsLevel1: activeRemoteItem.customs_level1,
                                customsLevel2: activeRemoteItem.customs_level2,
                                quickTags: activeRemoteItem.quick_tags,
                              }, 4).map((tag) => <Badge key={`active-screening-${activeRemoteItem.id}-${tag}`} variant="outline">{tag}</Badge>)}
                            </div>
                            <div className="mt-2 text-xs leading-6 text-slate-600 dark:text-slate-300">{activeRemoteItem.summary}</div>
                          </div>
                          <div className="border-t border-slate-200 pt-3 dark:border-slate-800">
                            <div className="text-xs font-semibold text-slate-900 dark:text-slate-100">案件关键信息</div>
                            <dl className="mt-2 grid gap-x-3 gap-y-2 text-xs sm:grid-cols-2">
                              {activeRemoteCaseInfoRows.length ? activeRemoteCaseInfoRows.map((row) => (
                                <div key={`screen-info-${row.label}`} className="min-w-0">
                                  <dt className="text-[11px] text-slate-500 dark:text-slate-400">{row.label}</dt>
                                  <dd className="mt-0.5 break-words leading-5 text-slate-700 dark:text-slate-200">{row.value}</dd>
                                </div>
                              )) : (
                                <div className="min-w-0">
                                  <dt className="text-[11px] text-slate-500 dark:text-slate-400">信息状态</dt>
                                  <dd className="mt-0.5 leading-5 text-slate-500 dark:text-slate-400">案源未提供更多结构化字段。</dd>
                                </div>
                              )}
                            </dl>
                          </div>
                          <div className="border-t border-slate-200 pt-3 dark:border-slate-800">
                            <div className="text-xs font-semibold text-slate-900 dark:text-slate-100">关键作案/违规手法</div>
                            <div className="mt-2 space-y-1 text-xs leading-5 text-slate-700 dark:text-slate-200">
                              {activeRemoteMethodLines.length ? activeRemoteMethodLines.map((line, index) => (
                                <div key={`screen-method-${index}`}>{index + 1}. {line}</div>
                              )) : <div className="text-slate-500 dark:text-slate-400">尚未提取到明确手法，进入识案时会提示先核验违法事实与处罚结果。</div>}
                            </div>
                          </div>
                          <div className="border-t border-slate-200 pt-3 dark:border-slate-800">
                            <div className="text-xs font-semibold text-slate-900 dark:text-slate-100">相似企业/相似行为查找角度</div>
                            <div className="mt-2 space-y-1 text-xs leading-5 text-slate-700 dark:text-slate-200">
                              {activeRemoteAngleLines.map((line, index) => <div key={`screen-angle-${index}`}>{index + 1}. {line}</div>)}
                            </div>
                          </div>
                          <div className="grid gap-2 sm:grid-cols-2">
                            {activeRemotePromptBlueprint.thematicCandidates.filter((candidate) => candidate.active).slice(0, 4).map((candidate) => (
                              <div key={`remote-prompt-${candidate.id}`} className="rounded-xl border border-cyan-200 bg-cyan-50 px-3 py-2 text-xs dark:border-cyan-900 dark:bg-cyan-950/30">
                                <div className="font-medium text-cyan-800 dark:text-cyan-200">{candidate.label}</div>
                                <div className="mt-1 text-cyan-700 dark:text-cyan-300">优先级 {candidate.priorityScore}</div>
                              </div>
                            ))}
                          </div>
                          <Textarea readOnly value={activeRemotePromptBlueprint.promptText} className="min-h-[420px] text-xs leading-6" />
                        </div>
                      ) : (
                        <div className="flex min-h-[360px] items-center justify-center text-sm text-slate-500 dark:text-slate-400">请选择左侧目标案件查看可推送 Prompt。</div>
                      )}
                    </div>
                  </div>
                )
              ) : (
                <div className="mt-4 grid gap-4 xl:grid-cols-[minmax(0,0.9fr)_minmax(0,1.1fr)]">
                  <div className="rounded-2xl border border-slate-200 bg-slate-50/80 p-4 dark:border-slate-800 dark:bg-slate-900/60">
                    <div className="text-sm font-medium text-slate-900 dark:text-slate-100">结构化案情摘要</div>
                    <Textarea className="mt-3 min-h-[360px] text-xs leading-6" value={manualFeatureText} readOnly placeholder="提交解析后，这里会展示案件要素、行为特征与风险信号。" />
                  </div>
                  <div className="rounded-2xl border border-slate-200 bg-white p-4 dark:border-slate-800 dark:bg-gray-950">
                    <div className="text-sm font-medium text-slate-900 dark:text-slate-100">可推送 Prompt</div>
                    <Textarea className="mt-3 min-h-[420px] text-xs leading-6" value={manualAnalysis?.analysis_prompt || manualFeatureText || ""} readOnly placeholder="提交解析后，这里会展示可制定分析方案的目标任务 Prompt。" />
                  </div>
                </div>
              )}
            </div>
            ) : null}

            {workflowStep === "ingest" ? (
            <div className="rounded-2xl border border-cyan-300 bg-cyan-50/40 p-3 shadow-sm dark:border-cyan-800 dark:bg-cyan-950/20">
              <div className="flex items-start justify-between gap-3">
                <div>
                  <div className="flex items-start gap-3 text-sm font-semibold text-slate-900 dark:text-slate-100">
                    <span className="flex h-9 w-9 items-center justify-center rounded-full border border-cyan-200 bg-cyan-50 text-xs font-semibold text-cyan-700 dark:border-cyan-800 dark:bg-cyan-950/40 dark:text-cyan-300">03</span>
                    <div className="space-y-1">
                      <div className="text-sm font-semibold">制定分析方案</div>
                      <div className="text-xs font-medium leading-5 text-slate-600 dark:text-slate-300">{sourceMode === "remote" ? (isBatchPlanMode ? "先为本批目标统一选择共用分析角度，再全部推入队列生成待执行任务。" : "逐案确认分析角度与 Prompt，再决定逐案或全部推入队列。") : "先确认人工案情的分析角度，再推入队列生成待执行任务。"}</div>
                    </div>
                  </div>
                </div>
                <Badge variant="outline">{sourceMode === "remote" ? `${selectedRemoteItems.length} 个目标任务 · ${isBatchPlanMode ? "批量共用方案" : "逐案制定"}` : manualAnalysis?.item ? "人工案情" : "待解析"}</Badge>
              </div>

              <div className="mt-4 grid gap-4 lg:grid-cols-[minmax(0,0.92fr)_minmax(0,1.08fr)]">
                <div className="rounded-2xl border border-slate-200 bg-slate-50/80 p-4 dark:border-slate-800 dark:bg-slate-900/60">
                  {sourceMode === "remote" ? (
                    <div className="space-y-4">
                      <div className="flex items-center justify-between gap-2">
                        <div>
                          <div className="text-sm font-semibold text-slate-900 dark:text-slate-100">目标任务清单</div>
                          <div className="mt-1 text-[11px] leading-5 text-slate-500 dark:text-slate-400">{isBatchPlanMode ? "这里用于切换批量方案的预览样本，不会额外追加勾选其他案件。" : "这里是单独切换当前制定对象，不会额外追加勾选其他案件。"}</div>
                        </div>
                        <Badge variant="outline">{isBatchPlanMode ? "批量共用方案" : "逐案制定"}</Badge>
                      </div>
                      <div className="max-h-[520px] space-y-2 overflow-y-auto pr-1">
                        {selectedRemoteItems.length ? selectedRemoteItems.map((item) => {
                          const isCurrentPlanTarget = activePlanRemoteItem?.id === item.id;
                          const displayTitle = normalizeCaseTitleForDisplay(item.title);
                          const displayTags = buildCaseDisplayTags({
                            caseType: item.case_type,
                            caseNature: item.case_nature,
                            customsLevel1: item.customs_level1,
                            customsLevel2: item.customs_level2,
                            quickTags: item.quick_tags,
                          }, 3);
                          return (
                            <div
                              key={`selected-${item.id}`}
                              role="button"
                              tabIndex={0}
                              onClick={() => setActivePlanRemoteItemId(item.id)}
                              onKeyDown={(event) => { if (event.key === "Enter" || event.key === " ") setActivePlanRemoteItemId(item.id); }}
                              className={`w-full rounded-xl border px-3 py-3 text-left text-xs leading-6 transition ${isCurrentPlanTarget ? "border-emerald-600 bg-emerald-100 shadow-md ring-2 ring-emerald-300 dark:border-emerald-300 dark:bg-emerald-950/50 dark:ring-emerald-800" : "border-slate-200 bg-white hover:border-emerald-300 hover:bg-emerald-50/60 dark:border-slate-800 dark:bg-gray-950 dark:hover:border-emerald-800 dark:hover:bg-emerald-950/20"}`}
                            >
                              <div className="flex items-start justify-between gap-3">
                                <div className="min-w-0 flex-1">
                                  <div className="flex flex-wrap items-center gap-1.5">
                                    <div className="font-semibold text-slate-900 dark:text-slate-100">{displayTitle}</div>
                                    {displayTags.map((tag) => <Badge key={`plan-${item.id}-${tag}`} variant="outline">{tag}</Badge>)}
                                  </div>
                                  <div className="mt-1 line-clamp-2 text-slate-600 dark:text-slate-300">{item.summary}</div>
                                </div>
                                <div className="flex flex-wrap items-center justify-end gap-2">
                                  <Button
                                    type="button"
                                    size="sm"
                                    variant="ghost"
                                    className="h-7 px-2 text-rose-600 hover:bg-rose-50 hover:text-rose-700 dark:text-rose-300 dark:hover:bg-rose-950/40"
                                    onClick={(event) => {
                                      event.stopPropagation();
                                      toggleRemoteSelection(item.id, false);
                                    }}
                                  >
                                    <X className="mr-1 h-3.5 w-3.5" />
                                    移出
                                  </Button>
                                  {isCurrentPlanTarget ? <Badge>{isBatchPlanMode ? "当前预览" : "当前制定"}</Badge> : null}
                                  <Badge variant="outline">角度 {getSelectedAnalysisPlanIds(resolveRemotePlanTargetKey(item.id)).length}</Badge>
                                  <Button
                                    type="button"
                                    size="sm"
                                    variant="outline"
                                    className="h-7 px-2 text-emerald-700 hover:bg-emerald-50 dark:text-emerald-300 dark:hover:bg-emerald-950/40"
                                    onClick={(event) => {
                                      event.stopPropagation();
                                      importSingleRemoteCase(item);
                                    }}
                                    disabled={isImportingRemoteCases}
                                  >
                                    <Inbox className="mr-1 h-3.5 w-3.5" />
                                    推入此案
                                  </Button>
                                </div>
                              </div>
                            </div>
                          );
                        }) : (
                          <div className="rounded-2xl border border-dashed border-slate-300 p-5 text-sm text-slate-500 dark:border-slate-700 dark:text-slate-400">
                            先在“选择案源”页勾选目标案件，再进入这里逐案制定分析方案。
                          </div>
                        )}
                      </div>

                      {isImportingRemoteCases ? (
                        <div className="rounded-2xl border border-slate-200 bg-white px-4 py-3 dark:border-slate-800 dark:bg-gray-950">
                          <div className="flex items-center justify-between gap-3 text-xs text-slate-500 dark:text-slate-400">
                            <span>推入进度</span>
                            <span>{remoteImportProgress.completed}/{remoteImportProgress.total}</span>
                          </div>
                          <Progress className="mt-3" value={remoteImportProgress.total ? (remoteImportProgress.completed / remoteImportProgress.total) * 100 : 0} />
                        </div>
                      ) : null}

                      <div className="rounded-xl border border-dashed border-slate-300 px-3 py-2 text-[11px] leading-5 text-slate-500 dark:border-slate-700 dark:text-slate-400">
                        推入队列后只会生成待执行任务，不会立即开跑；请在“打案”中勾选后再执行队列分析。{isBatchPlanMode ? "当前共用方案会应用到本批所有目标案件。" : "逐案推入仅针对当前点击的目标案件。"}
                      </div>
                    </div>
                  ) : (
                    <div className="space-y-4">
                      <div className="text-sm font-semibold text-slate-900 dark:text-slate-100">人工案情目标</div>
                      <Textarea className="min-h-[260px] text-xs leading-6" value={manualFeatureText} readOnly placeholder="提交解析后，这里会出现结构化案情摘要。" />
                      <div className="flex flex-wrap gap-2">
                        <Button onClick={ingestPayload} disabled={isIngesting || !manualAnalysis?.item}>
                          {isIngesting ? <Loader2 className="mr-2 h-3.5 w-3.5 animate-spin" /> : <Inbox className="mr-2 h-3.5 w-3.5" />}
                          推入队列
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
                  {sourceMode === "remote" ? (
                    activePlanRemoteItem ? (
                      <div className="space-y-4">
                        <div className="flex flex-wrap items-start justify-between gap-3">
                          <div className="min-w-0">
                            <div className="flex flex-wrap items-center gap-1.5">
                              <div className="text-sm font-semibold text-slate-900 dark:text-slate-100">{normalizeCaseTitleForDisplay(activePlanRemoteItem.title)}</div>
                              {buildCaseDisplayTags({
                                caseType: activePlanRemoteItem.case_type,
                                caseNature: activePlanRemoteItem.case_nature,
                                customsLevel1: activePlanRemoteItem.customs_level1,
                                customsLevel2: activePlanRemoteItem.customs_level2,
                                quickTags: activePlanRemoteItem.quick_tags,
                              }, 4).map((tag) => <Badge key={`active-plan-${activePlanRemoteItem.id}-${tag}`} variant="outline">{tag}</Badge>)}
                            </div>
                            <div className="mt-2 text-xs leading-6 text-slate-600 dark:text-slate-300">{activePlanRemoteItem.summary}</div>
                          </div>
                          <Badge variant="outline">严重度 {activePlanRemoteItem.severity}</Badge>
                        </div>
                        <div className="border-t border-slate-200 pt-3 dark:border-slate-800">
                          <div className="text-xs font-semibold text-slate-900 dark:text-slate-100">识案保留字段</div>
                          <dl className="mt-2 grid gap-x-3 gap-y-2 text-xs sm:grid-cols-2">
                            {activePlanCaseInfoRows.length ? activePlanCaseInfoRows.map((row) => (
                              <div key={`plan-info-${row.label}`} className="min-w-0">
                                <dt className="text-[11px] text-slate-500 dark:text-slate-400">{row.label}</dt>
                                <dd className="mt-0.5 break-words leading-5 text-slate-700 dark:text-slate-200">{row.value}</dd>
                              </div>
                            )) : (
                              <div className="min-w-0">
                                <dt className="text-[11px] text-slate-500 dark:text-slate-400">信息状态</dt>
                                <dd className="mt-0.5 leading-5 text-slate-500 dark:text-slate-400">案源未提供更多结构化字段。</dd>
                              </div>
                            )}
                          </dl>
                        </div>
                        <div className="grid gap-3 border-t border-slate-200 pt-3 dark:border-slate-800 md:grid-cols-2">
                          <div>
                            <div className="text-xs font-semibold text-slate-900 dark:text-slate-100">已总结违规/作案手法</div>
                            <div className="mt-2 space-y-1 text-xs leading-5 text-slate-700 dark:text-slate-200">
                              {activePlanMethodLines.map((line, index) => <div key={`plan-method-${index}`}>{index + 1}. {line}</div>)}
                            </div>
                          </div>
                          <div>
                            <div className="text-xs font-semibold text-slate-900 dark:text-slate-100">向下推理分析角度</div>
                            <div className="mt-2 space-y-1 text-xs leading-5 text-slate-700 dark:text-slate-200">
                              {activePlanAngleLines.map((line, index) => <div key={`plan-angle-${index}`}>{index + 1}. {line}</div>)}
                            </div>
                          </div>
                        </div>
                        <div className="rounded-2xl border border-slate-200 bg-slate-50/80 p-4 dark:border-slate-800 dark:bg-slate-900/60">
                          <div className="flex items-start gap-3 text-sm font-semibold text-slate-900 dark:text-slate-100">
                            <span className="flex h-8 w-8 items-center justify-center rounded-full border border-emerald-200 bg-emerald-50 text-[11px] font-semibold text-emerald-700 dark:border-emerald-800 dark:bg-emerald-950/40 dark:text-emerald-300">1</span>
                            <div className="space-y-1">
                              <div className="text-sm font-semibold">{isBatchPlanMode ? "批量共用方案" : "制定方案"}</div>
                              <div className="text-xs font-medium leading-5 text-slate-600 dark:text-slate-300">{isBatchPlanMode ? "为本批案件统一选择分析角度；右侧标题用于切换预览样本，推入队列时会逐案生成对应 Prompt。" : "按当前目标逐案选择分析角度，保留默认全选，再决定是否需要精细化调整。"}</div>
                            </div>
                          </div>
                          <div className="mt-4">{renderAnalysisPlanChecklist(activeRemotePlanTargetKey)}</div>
                          <div className="mt-4 rounded-2xl border border-cyan-200 bg-cyan-50 px-4 py-3 dark:border-cyan-900 dark:bg-cyan-950/30">
                            <div className="text-xs font-medium uppercase tracking-[0.18em] text-cyan-700 dark:text-cyan-300">当前案情已识别抓手</div>
                            <div className="mt-3 flex flex-wrap gap-2">
                              {currentFeatureClues.length ? currentFeatureClues.map((item) => <Badge key={item} variant="outline">{item}</Badge>) : <span className="text-xs text-cyan-800 dark:text-cyan-200">选择目标任务后，这里会列出主体、商品、路径与关键抓手。</span>}
                            </div>
                          </div>
                        </div>
                        <div className="rounded-2xl border border-slate-200 bg-white p-4 dark:border-slate-800 dark:bg-gray-950">
                          <div className="flex items-start gap-3 text-sm font-semibold text-slate-900 dark:text-slate-100">
                            <span className="flex h-8 w-8 items-center justify-center rounded-full border border-amber-200 bg-amber-50 text-[11px] font-semibold text-amber-700 dark:border-amber-800 dark:bg-amber-950/40 dark:text-amber-300">2</span>
                            <div className="space-y-1">
                              <div className="text-sm font-semibold">{isBatchPlanMode ? "批量 Prompt 预览" : "队列 Prompt 整理"}</div>
                              <div className="text-xs font-medium leading-5 text-slate-600 dark:text-slate-300">{isBatchPlanMode ? "这里展示当前预览样本在共用方案下生成的 Prompt 效果，正式推入队列时会对每个案件分别生成对应 Prompt。" : "在这里整理当前目标的最终分析 Prompt；顶部“识案”功能框提供还原默认、预览和推入队列入口。"}</div>
                            </div>
                          </div>
                          <Textarea
                            value={isBatchPlanMode ? (activePlanRemoteBlueprint?.promptText || "") : resolveAnalysisPromptDraft(activeRemotePlanTargetKey, activePlanRemoteBlueprint?.promptText || "")}
                            onChange={(event) => updateAnalysisPromptDraft(activeRemotePlanTargetKey, event.target.value)}
                            readOnly={isBatchPlanMode}
                            className="mt-3 min-h-[260px] text-xs leading-6"
                          />
                        </div>
                      </div>
                    ) : (
                      <div className="flex min-h-[360px] items-center justify-center text-sm text-slate-500 dark:text-slate-400">请选择左侧目标任务制定分析方案。</div>
                    )
                  ) : (
                    <div className="space-y-4">
                      <div className="rounded-2xl border border-slate-200 bg-slate-50/80 p-4 dark:border-slate-800 dark:bg-slate-900/60">
                        <div className="flex items-start gap-3 text-sm font-semibold text-slate-900 dark:text-slate-100">
                          <span className="flex h-8 w-8 items-center justify-center rounded-full border border-emerald-200 bg-emerald-50 text-[11px] font-semibold text-emerald-700 dark:border-emerald-800 dark:bg-emerald-950/40 dark:text-emerald-300">1</span>
                          <div className="space-y-1">
                            <div className="text-sm font-semibold">制定方案</div>
                            <div className="text-xs font-medium leading-5 text-slate-600 dark:text-slate-300">基于人工案情选择分析角度，形成默认方案骨架。</div>
                          </div>
                        </div>
                        <div className="mt-4">{renderAnalysisPlanChecklist(manualPlanTargetKey)}</div>
                      </div>
                      <div className="rounded-2xl border border-slate-200 bg-white p-4 dark:border-slate-800 dark:bg-gray-950">
                        <div className="flex items-start gap-3 text-sm font-semibold text-slate-900 dark:text-slate-100">
                          <span className="flex h-8 w-8 items-center justify-center rounded-full border border-amber-200 bg-amber-50 text-[11px] font-semibold text-amber-700 dark:border-amber-800 dark:bg-amber-950/40 dark:text-amber-300">2</span>
                          <div className="space-y-1">
                            <div className="text-sm font-semibold">队列 Prompt 整理</div>
                            <div className="text-xs font-medium leading-5 text-slate-600 dark:text-slate-300">在这里预览并整理最终分析 Prompt，可直接修改后推入队列，执行动作统一在“打案”中完成。</div>
                          </div>
                        </div>
                        <div className="mt-4 flex flex-wrap justify-end gap-2">
                          <Button variant="outline" size="sm" onClick={() => resetAnalysisPromptDraft(manualPlanTargetKey)}>
                            <RefreshCw className="mr-2 h-3.5 w-3.5" />
                            还原默认
                          </Button>
                          <Button variant="outline" size="sm" onClick={() => setIsManualCaseDialogOpen(true)}>
                            <PenSquare className="mr-2 h-3.5 w-3.5" />
                            修改案情
                          </Button>
                        </div>
                        <Textarea
                          value={resolveAnalysisPromptDraft(manualPlanTargetKey, buildManualAnalysisPlanPrompt())}
                          onChange={(event) => updateAnalysisPromptDraft(manualPlanTargetKey, event.target.value)}
                          className="mt-3 min-h-[360px] text-xs leading-6"
                          placeholder="提交解析并选择分析角度后，这里会展示并允许整理最终 Prompt。"
                        />
                      </div>
                    </div>
                  )}
                </div>
              </div>
            </div>
            ) : null}
          </section>

          <section className="space-y-3">
            {workflowStep === "analysis" ? (
            <>
            <div className="hidden rounded-2xl border border-cyan-300 bg-cyan-50/40 p-4 shadow-sm dark:border-cyan-800 dark:bg-cyan-950/20">
              <div className="flex items-start justify-between gap-3">
                <div>
                  <div className="flex items-start gap-3 text-sm font-semibold text-slate-900 dark:text-slate-100">
                    <span className="flex h-9 w-9 items-center justify-center rounded-full border border-cyan-200 bg-cyan-50 text-xs font-semibold text-cyan-700 dark:border-cyan-800 dark:bg-cyan-950/40 dark:text-cyan-300">04</span>
                    <div className="space-y-1">
                      <div className="text-xs font-medium leading-5 text-slate-600 dark:text-slate-300">在本地线索池继续核查、查相似企业，并把结论推到后续分析流程。</div>
                      <HintTooltip content="导入成功后，案件会进入本地线索池；这里可继续阅读全文、查看相似企业、核查字段依据，并把案件文本推送到后续分析流程。" />
                    </div>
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
                  <Button variant="outline" size="sm" onClick={refreshOverview} disabled={isLoading}>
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
                          <Button size="sm" variant="outline" onClick={() => openPromptPreview({ kind: "local", item: selectedItemDetail })}>
                            <CircleHelp className="mr-2 h-3.5 w-3.5" />
                            预览 Prompt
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
                                <div className="mt-1 text-[11px] leading-5 text-slate-600 dark:text-slate-300">{stripPrefilledSimilarityDirective(hypothesis.objective)}</div>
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
                                  <span className={`rounded-full border px-2 py-0.5 text-[10px] ${statusClass(task.status)}`}>{statusLabel(task.status)}</span>
                                </div>
                                <div className="mt-1 text-[11px] leading-5 text-slate-600 dark:text-slate-300">{stripPrefilledSimilarityDirective(task.objective)}</div>
                                {typeof task.progress === "number" ? <Progress value={Math.max(0, Math.min(100, task.progress))} className="mt-2 h-1.5" /> : null}
                                {task.progress_label ? <div className="mt-1 text-[10px] text-slate-500 dark:text-slate-400">{task.progress_label}</div> : null}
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

            {executionMode === "foreground" && foregroundTaskEntry ? (
              <div className="mb-4 rounded-2xl border border-cyan-200 bg-cyan-50/85 p-3 text-xs dark:border-cyan-900 dark:bg-cyan-950/30">
                <div className="flex flex-col gap-3 lg:flex-row lg:items-center lg:justify-between">
                  <div className="min-w-0">
                    <div className="text-[10px] font-medium uppercase tracking-[0.14em] text-cyan-700 dark:text-cyan-200">前台任务入口</div>
                    <div className="mt-1 truncate text-sm font-semibold text-cyan-900 dark:text-cyan-100" title={foregroundTaskEntry.title}>{foregroundTaskEntry.title}</div>
                    <div className="mt-1 text-[11px] text-cyan-700 dark:text-cyan-300">
                      状态：{statusLabel(foregroundTaskEntry.status)}
                      {foregroundTaskEntry.updatedAt ? ` · 更新时间 ${formatTime(foregroundTaskEntry.updatedAt)}` : ""}
                    </div>
                  </div>
                  <div className="flex flex-wrap gap-2 lg:justify-end">
                    <Button size="sm" onClick={focusForegroundTask}>
                      <PlayCircle className="mr-2 h-3.5 w-3.5" />
                      打开主分析入口
                    </Button>
                    <Button variant="outline" size="sm" onClick={() => setForegroundTaskEntry(null)}>
                      关闭入口
                    </Button>
                  </div>
                </div>
              </div>
            ) : null}

            <div className="rounded-2xl border border-slate-200 bg-white p-4 shadow-sm dark:border-slate-800 dark:bg-gray-950">
              <div className="flex flex-col gap-2 xl:flex-row xl:items-center xl:justify-between">
                <div className="flex items-center gap-2 text-sm font-medium text-slate-900 dark:text-slate-100"><FileText className="h-4 w-4 text-cyan-600" />多个案件分析进度</div>
                <div className="flex flex-wrap gap-2 xl:justify-end">
                  {TASK_STATUS_FILTER_OPTIONS.map((option) => {
                    const isActive = taskStatusFilter === option.value;
                    return (
                      <button
                        key={option.value}
                        type="button"
                        onClick={() => setTaskStatusFilter(option.value)}
                        className={`rounded-full border px-3 py-1.5 text-[11px] font-medium transition ${isActive ? "border-cyan-700 bg-cyan-700 text-white shadow-sm" : "border-slate-200 bg-white text-slate-600 hover:border-cyan-300 hover:bg-cyan-50 dark:border-slate-800 dark:bg-gray-950 dark:text-slate-300 dark:hover:border-cyan-800 dark:hover:bg-cyan-950/30"}`}
                      >
                        {option.label} {taskStatusCounts[option.value] || 0}
                      </button>
                    );
                  })}
                </div>
              </div>
              <div className="mt-2 text-[10px] text-slate-500 dark:text-slate-400">提示：双击“执行中”任务可关闭行动工作台并切回 HOME 进行前台接管。</div>
              <div className="mt-3 rounded-xl border border-slate-200 px-3 py-3 dark:border-slate-800">
                <div className="flex items-center justify-between text-[11px] text-slate-500 dark:text-slate-400">
                  <span>任务完成率</span>
                  <span>{overview?.completion_rate || 0}%</span>
                </div>
                <Progress value={overview?.completion_rate || 0} className="mt-2 h-2" />
              </div>
              <div className="mt-3 space-y-2">
                {filteredMonitorTasks.length === 0 ? (
                  <div className="rounded-lg border border-dashed border-slate-300 p-4 text-sm text-slate-500 dark:border-slate-700 dark:text-slate-400">当前筛选下暂无任务。</div>
                ) : filteredMonitorTasks.map((task) => {
                  const isSelectable = String(task.status || "").toLowerCase() !== "running";
                  const taskProgress = typeof task.progress === "number" ? Math.max(0, Math.min(100, task.progress)) : 0;
                  const isHighlighted = highlightedTaskId === task.id;
                  const normalizedStatus = String(task.status || "").toLowerCase();
                  const isRunningTask = normalizedStatus === "running";
                  const canHandoffToHome = Boolean(onOpenTaskInHome || onApplyManualCaseAnalysis);
                  return (
                    <div
                      key={task.id}
                      ref={(node) => { taskCardRefs.current[task.id] = node; }}
                      onDoubleClick={isRunningTask ? () => handoffTaskToHome(task, "double_click") : undefined}
                      title={isRunningTask ? "双击切回 HOME 并前台接管该任务" : undefined}
                      className={`rounded-lg border p-3 transition-all duration-300 ${isRunningTask ? "cursor-pointer" : ""} ${isHighlighted ? "border-cyan-400 bg-cyan-50/70 shadow-[0_0_0_1px_rgba(6,182,212,0.35)] dark:border-cyan-700 dark:bg-cyan-950/25" : "border-slate-200 dark:border-slate-800"}`}
                    >
                      <div className="flex items-start gap-3">
                        <Checkbox className="mt-0.5 h-5 w-5 rounded border-2 border-slate-600 bg-white shadow-sm data-[state=checked]:border-cyan-700 data-[state=checked]:bg-cyan-700 dark:border-slate-300 dark:bg-slate-950" checked={selectedTaskIds.includes(task.id)} disabled={!isSelectable || isEnqueueingTasks} onCheckedChange={(checked) => toggleTaskSelection(task.id, Boolean(checked))} />
                        <div className="min-w-0 flex-1">
                          <div className="flex items-start justify-between gap-3">
                            <div className="min-w-0">
                              <div className="truncate text-xs font-semibold text-slate-900 dark:text-slate-100" title={task.title}>{task.title}</div>
                              <div className="mt-1 truncate text-[11px] text-slate-500 dark:text-slate-400" title={task.case_title}>{task.case_title || "未关联案件标题"}</div>
                            </div>
                            <div className="flex items-center gap-2">
                              {task.completed_flag ? <CheckCircle2 className="h-4 w-4 text-emerald-500" /> : null}
                              <span className={`shrink-0 rounded-full border px-2 py-0.5 text-[10px] ${statusClass(task.status)}`}>{statusLabel(task.status)}</span>
                            </div>
                          </div>
                          <div className="mt-2 text-[11px] leading-5 text-slate-600 dark:text-slate-300">{task.progress_label || stripPrefilledSimilarityDirective(task.objective)}</div>
                          <Progress value={taskProgress} className="mt-2 h-1.5" />
                          <div className="mt-2 flex flex-wrap gap-1.5 text-[10px] text-slate-500 dark:text-slate-400">
                            <span className="rounded-full border border-slate-200 px-2 py-0.5 dark:border-slate-700">{task.target}</span>
                            <span className="rounded-full border border-slate-200 px-2 py-0.5 dark:border-slate-700">优先级 {task.priority}</span>
                            {task.report_formats?.length ? <span className="rounded-full border border-slate-200 px-2 py-0.5 dark:border-slate-700">格式 {task.report_formats.join("/")}</span> : null}
                            {task.delivery_mode ? <span className="rounded-full border border-slate-200 px-2 py-0.5 dark:border-slate-700">{saveModeLabel(task.delivery_mode)}</span> : null}
                            {task.package_mode ? <span className="rounded-full border border-slate-200 px-2 py-0.5 dark:border-slate-700">{packageModeLabel(task.package_mode)}</span> : null}
                            {task.cleanup_mode ? <span className="rounded-full border border-slate-200 px-2 py-0.5 dark:border-slate-700">{cleanupModeLabel(task.cleanup_mode)}</span> : null}
                            {task.delivery_dir ? <span className="max-w-full truncate rounded-full border border-slate-200 px-2 py-0.5 dark:border-slate-700" title={task.delivery_dir}>保存到 {task.delivery_dir}</span> : null}
                            {task.output_path ? <span className="max-w-full truncate rounded-full border border-slate-200 px-2 py-0.5 dark:border-slate-700" title={task.output_path}>{task.output_path}</span> : null}
                          </div>
                          {task.result_summary ? <div className="mt-2 text-[11px] text-slate-600 dark:text-slate-300">{task.result_summary}</div> : null}
                          {task.artifacts?.length ? (
                            <div className="mt-2 flex flex-wrap gap-1.5 text-[10px] text-slate-500 dark:text-slate-400">
                              {task.artifacts.slice(0, 4).map((artifact) => (
                                <span key={`${artifact.path}-${artifact.format}`} className="max-w-full truncate rounded-full border border-slate-200 px-2 py-0.5 dark:border-slate-700" title={artifact.path}>
                                  {artifact.format.toUpperCase()} · {artifact.display_path || artifact.path}
                                </span>
                              ))}
                            </div>
                          ) : null}
                          {task.last_error ? <div className="mt-2 rounded-md border border-rose-200 bg-rose-50 px-2 py-1 text-[11px] text-rose-700 dark:border-rose-900 dark:bg-rose-950/30 dark:text-rose-300">异常：{task.last_error}</div> : null}
                          <div className="mt-2 flex flex-wrap gap-3 text-[10px] text-slate-500 dark:text-slate-400">
                            {task.started_at ? <span>开始 {formatTime(task.started_at)}</span> : null}
                            {task.completed_at ? <span>完成 {formatTime(task.completed_at)}</span> : null}
                            {task.updated_at ? <span>更新 {formatTime(task.updated_at)}</span> : null}
                          </div>
                          {canHandoffToHome ? (
                            <div className="mt-3 flex flex-wrap items-center gap-2">
                              <Button
                                variant={isRunningTask ? "default" : "outline"}
                                size="sm"
                                className="h-7 px-2 text-[10px]"
                                onClick={(event) => {
                                  event.stopPropagation();
                                  handoffTaskToHome(task, "button");
                                }}
                              >
                                <PlayCircle className="mr-1.5 h-3.5 w-3.5" />
                                前台接管
                              </Button>
                              {isRunningTask ? <span className="rounded-full border border-cyan-200 bg-cyan-50 px-2 py-0.5 text-[10px] text-cyan-700 dark:border-cyan-900 dark:bg-cyan-950/30 dark:text-cyan-300">后台执行不中断</span> : null}
                            </div>
                          ) : null}
                        </div>
                      </div>
                    </div>
                  );
                })}
              </div>
            </div>

            <div className="mt-4 rounded-2xl border border-slate-200 bg-white p-4 shadow-sm dark:border-slate-800 dark:bg-gray-950">
              <div className="flex flex-col gap-2 sm:flex-row sm:items-center sm:justify-between">
                <div className="flex items-center gap-2 text-sm font-medium text-slate-900 dark:text-slate-100"><FileText className="h-4 w-4 text-cyan-600" />查看报告</div>
                <span className="inline-flex w-fit items-center rounded-full border border-slate-200 px-2.5 py-1 text-[10px] text-slate-500 dark:border-slate-700 dark:text-slate-400">已完成 {reportTasks.length}</span>
              </div>
              <div className="mt-3 space-y-2">
                {reportTasks.length === 0 ? (
                  <div className="rounded-lg border border-dashed border-slate-300 p-4 text-sm text-slate-500 dark:border-slate-700 dark:text-slate-400">暂无已完成报告。</div>
                ) : reportTasks.map((task) => {
                  const primaryArtifact = pickPrimaryReportArtifact(task);
                  const reportFilePath = String(primaryArtifact?.display_path || primaryArtifact?.path || "").trim();
                  const reportDirectoryPath = resolveTaskDirectoryPath(task);
                  return (
                    <div key={`report-${task.id}`} className="rounded-lg border border-slate-200 p-3 dark:border-slate-800">
                      <div className="flex items-start gap-3">
                        <Checkbox className="mt-0.5 h-5 w-5 rounded border-2 border-slate-600 bg-white shadow-sm data-[state=checked]:border-cyan-700 data-[state=checked]:bg-cyan-700 dark:border-slate-300 dark:bg-slate-950" checked={selectedTaskIds.includes(task.id)} disabled={isDeletingTasks} onCheckedChange={(checked) => toggleTaskSelection(task.id, Boolean(checked))} />
                        <div className="min-w-0 flex-1">
                          <div className="flex flex-col gap-2 sm:flex-row sm:items-start sm:justify-between">
                            <div className="min-w-0">
                              <div className="truncate text-xs font-semibold text-slate-900 dark:text-slate-100" title={task.title}>{task.title}</div>
                              <div className="mt-1 truncate text-[11px] text-slate-500 dark:text-slate-400" title={task.case_title}>{task.case_title || "未关联案件标题"}</div>
                            </div>
                            <span className={`w-fit shrink-0 rounded-full border px-2 py-0.5 text-[10px] ${statusClass(task.status)}`}>{statusLabel(task.status)}</span>
                          </div>
                          {task.result_summary ? <div className="mt-2 text-[11px] leading-5 text-slate-600 dark:text-slate-300">{task.result_summary}</div> : null}
                          <div className="mt-2 flex flex-wrap gap-1.5 text-[10px] text-slate-500 dark:text-slate-400">
                            {task.report_formats?.length ? <span className="rounded-full border border-slate-200 px-2 py-0.5 dark:border-slate-700">格式 {task.report_formats.join("/")}</span> : null}
                            {task.delivery_mode ? <span className="rounded-full border border-slate-200 px-2 py-0.5 dark:border-slate-700">{saveModeLabel(task.delivery_mode)}</span> : null}
                            {task.package_mode ? <span className="rounded-full border border-slate-200 px-2 py-0.5 dark:border-slate-700">{packageModeLabel(task.package_mode)}</span> : null}
                            {task.completed_at ? <span className="rounded-full border border-slate-200 px-2 py-0.5 dark:border-slate-700">完成 {formatTime(task.completed_at)}</span> : null}
                          </div>
                          {task.artifacts?.length ? (
                            <div className="mt-2 flex flex-wrap gap-1.5 text-[10px] text-slate-500 dark:text-slate-400">
                              {task.artifacts.slice(0, 4).map((artifact) => (
                                <span key={`${task.id}-${artifact.path}-${artifact.format}`} className="max-w-full truncate rounded-full border border-slate-200 px-2 py-0.5 dark:border-slate-700" title={artifact.path}>
                                  {artifact.format.toUpperCase()} · {artifact.display_path || artifact.path}
                                </span>
                              ))}
                            </div>
                          ) : null}
                          <div className="mt-3 flex flex-wrap gap-2">
                            <Button size="sm" onClick={() => openTaskReportFile(task)} disabled={!reportFilePath}>
                              <Eye className="mr-2 h-3.5 w-3.5" />
                              打开报告文件
                            </Button>
                            <Button variant="outline" size="sm" onClick={() => openTaskReportDirectory(task)} disabled={!reportDirectoryPath}>
                              <ExternalLink className="mr-2 h-3.5 w-3.5" />
                              打开目录
                            </Button>
                            {onApplyManualCaseAnalysis || onOpenTaskInHome ? (
                              <Button variant="outline" size="sm" onClick={() => pushTaskToNextStep(task)}>
                                <Send className="mr-2 h-3.5 w-3.5" />
                                回填主分析
                              </Button>
                            ) : null}
                          </div>
                        </div>
                      </div>
                    </div>
                  );
                })}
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