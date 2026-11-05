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
import { getStoredAuthToken } from "@/lib/auth";
import { Bot, CalendarClock, CheckCircle2, ChevronLeft, ChevronRight, CircleHelp, Copy, Database, ExternalLink, Eye, FileText, Filter, Inbox, ListChecks, Loader2, PauseCircle, PenSquare, PlayCircle, Plus, RefreshCw, Save, Search, Send, Settings2, ShieldCheck, SlidersHorizontal, Target, Trash2, Webhook, Workflow, X } from "lucide-react";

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

const DIRECT_MANUAL_ANALYZE_URL = API_URLS.CASE_FINDING_MANUAL_ANALYZE;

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
    task_interval_seconds?: number;
    environment_check_required?: boolean;
    continue_on_failure?: boolean;
    approval_required: boolean;
    priority_rule: string;
  };
  outputs: {
    project_prefix: string;
    output_dir: string;
    delivery_dir: string;
    report_root_dir?: string;
    subfolder_template?: string;
    filename_template?: string;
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
  summary?: string;
  violation_type?: string;
  match_keywords?: string[];
  updated_at?: string;
}

interface CaseFindingCaseProfile {
  case_title?: string;
  case_no?: string;
  enterprise_name?: string;
  case_time?: string;
  customs_office?: string;
  illegal_behavior?: string;
  declaration_numbers?: string[];
  declared_hs_codes?: string[];
  actual_hs_codes?: string[];
}

interface CaseFindingMatchedParadigm {
  id?: string;
  name?: string;
  summary?: string;
  violation_type?: string;
  matched_keywords?: string[];
  route_lines?: string[];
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
  case_no?: string;
  case_time?: string;
  customs_office?: string;
  illegal_behavior?: string;
  violation_type?: string;
  declaration_numbers?: string[];
  declared_hs_codes?: string[];
  actual_hs_codes?: string[];
  analysis_focus?: string;
  keywords?: string[];
  dimensions?: string[];
  behavior_features?: string[];
  case_data_feature_lines?: string[];
  risk_signals?: string[];
  analysis_targets?: string[];
  recommended_actions?: string[];
  entities?: Record<string, unknown>;
  feature_text?: string;
  analysis_prompt?: string;
  source_context?: CaseFindingSourceContext;
  case_profile?: CaseFindingCaseProfile;
  matched_paradigm?: CaseFindingMatchedParadigm;
  entry_clue_lines?: string[];
  analysis_route_lines?: string[];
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
type MonitoringWizardStepId = "mode" | "source" | "tasks" | "confirm" | "execution";
type MonitoringOperationMode = "specified" | "clue" | "autonomous";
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
  objectiveViolationFactLines: string[];
  caseMethodLines: string[];
  caseDataFeatureLines: string[];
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
  "先保留案件名称、完整案件号、企业全称、时间、起属海关和违法行为原文，其他信息只在需要验证时补充。",
  "先把违法行为原文压缩成可执行案件卡，不复述大段案情，不直接写泛化报告。",
  "优先识别当前案件最明确的违法行为主轴，再决定字段抓手、单证入口、筛查条件、验证顺序和召回范围。",
  "违法行为要被翻译成可复用的字段组合，至少说明商品/HS、单价或税负、证件、贸易方式、口岸路径、时间窗口和主体关系中的命中条件。",
  "相似企业召回采用先宽后严，先找复用同类违法行为的企业，再回到字段、单证和 SQL 验证，不以语义相似直接下结论。",
  "结论必须分成已验证事实与待核查假设，输出时写清命中字段、过滤条件、阈值和证据不足项。",
].join("\n");

const DEFAULT_HS_MISDECLARATION_SKELETON_CONTENT = [
  "先锁定报关单号、申报商品编号、实际商品编号、商品名称、规格型号、单价、数量、贸易方式、监管证件和出口退税口径。",
  "若违法行为原文已经明确申报商品编号与实际商品编号不一致，应把归类伪报作为第一主轴，并优先追查是否还有企业复用同类编号切换。",
  "先核查申报税号与实际税号对应的税率、监管条件、证件要求和退税口径，再比对相关单证、查验记录和询问笔录。",
  "围绕同类商品、相近价格带、相同报关行、相近时间窗口、相同监管证件要求和同类贸易方式召回候选企业。",
  "候选企业必须说明命中的报关单特征、税号差异、商品描述差异和证据链，不能只说相似。",
  "最终输出优先展示：候选企业、命中报关单/税号线索、验证 SQL、证据不足项。",
].join("\n");

const DEFAULT_PROMPT_SKELETON: CaseFindingPromptSkeleton = {
  id: "default-common-skeleton",
  name: "通用违法行为研判范式",
  content: DEFAULT_COMMON_PROMPT_SKELETON_CONTENT,
  summary: "适用于大多数海关案件，先保留极简案件卡，再从违法行为主轴拆解字段抓手、验证顺序和召回范围。",
  violation_type: "通用案件",
  match_keywords: ["低报", "伪报", "瞒报", "逃避监管", "许可证", "归类", "税号", "品牌", "原产地"],
};

const DEFAULT_HS_MISDECLARATION_PROMPT_SKELETON: CaseFindingPromptSkeleton = {
  id: "classification-hs-misdeclaration",
  name: "商品编号归类伪报范式",
  content: DEFAULT_HS_MISDECLARATION_SKELETON_CONTENT,
  summary: "适用于申报商品编号与实际商品编号不一致、涉嫌归类伪报或套取退税的案件。",
  violation_type: "商品编号归类伪报",
  match_keywords: ["申报商品编号", "实际商品编号", "归类", "税号", "出口退税", "监管证件", "报关单号"],
};

const DEFAULT_PROMPT_SKELETONS: CaseFindingPromptSkeleton[] = [
  DEFAULT_PROMPT_SKELETON,
  DEFAULT_HS_MISDECLARATION_PROMPT_SKELETON,
];

const DEFAULT_PROMPT_SKELETON_ORDER = new Map(DEFAULT_PROMPT_SKELETONS.map((item, index) => [item.id, index]));

const emptyConfig: CaseFindingConfig = {
  action_settings_name: "",
  active_action_id: "",
  enabled: true,
  execution_mode: "background",
  automation_mode: "review_first",
  prompt_theme_weights: { ...DEFAULT_PROMPT_THEME_WEIGHTS },
  active_prompt_skeleton_id: DEFAULT_PROMPT_SKELETON.id,
  prompt_skeletons: DEFAULT_PROMPT_SKELETONS.map((item) => ({ ...item })),
  source_connectors: [],
  queue: {
    enabled: true,
    auto_enqueue: false,
    concurrency: 1,
    task_interval_seconds: 15,
    environment_check_required: true,
    continue_on_failure: true,
    approval_required: true,
    priority_rule: "severity_then_target",
  },
  outputs: {
    project_prefix: "case-finding",
    output_dir: "generated/case-finding",
    delivery_dir: "deliveries/case-finding",
    report_root_dir: "deliveries/case-finding",
    subfolder_template: "{date}/{mode}",
    filename_template: "{date}_{task_index}_{task_name}",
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
  name: "Customs-Admin-Cases 线索来源",
  type: "fetch",
  enabled: true,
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
  { id: "analysis", title: "找案", hint: "执行任务并跟踪分析进度" },
];

function getFetchConnectorWorkModeValue(connector: Pick<CaseFindingConnector, "enabled"> | null | undefined) {
  return connector?.enabled ? "scheduled" : "manual";
}

function isDefaultPromptSkeletonId(value: unknown): boolean {
  return DEFAULT_PROMPT_SKELETON_ORDER.has(String(value || "").trim());
}

function getPromptSkeletonUpdatedTimestamp(value: unknown): number {
  const timestamp = Date.parse(String(value || "").trim());
  return Number.isFinite(timestamp) ? timestamp : 0;
}

function sortPromptSkeletons(skeletons: CaseFindingPromptSkeleton[]): CaseFindingPromptSkeleton[] {
  return [...skeletons].sort((left, right) => {
    const leftDefaultIndex = DEFAULT_PROMPT_SKELETON_ORDER.get(left.id);
    const rightDefaultIndex = DEFAULT_PROMPT_SKELETON_ORDER.get(right.id);

    if (leftDefaultIndex !== undefined || rightDefaultIndex !== undefined) {
      if (leftDefaultIndex === undefined) return 1;
      if (rightDefaultIndex === undefined) return -1;
      return leftDefaultIndex - rightDefaultIndex;
    }

    const updatedDelta = getPromptSkeletonUpdatedTimestamp(right.updated_at) - getPromptSkeletonUpdatedTimestamp(left.updated_at);
    if (updatedDelta !== 0) return updatedDelta;

    const nameDelta = left.name.localeCompare(right.name, "zh-CN");
    if (nameDelta !== 0) return nameDelta;

    return left.id.localeCompare(right.id, "en");
  });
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
      const name = String(item.name || "").trim() || "未命名违法行为范式";
      const content = String(item.content || "").trim();
      const updatedAt = String(item.updated_at || "").trim();
      const summary = String(item.summary || "").trim();
      const violationType = String(item.violation_type || "").trim();
      const matchKeywords = normalizeStringArray(item.match_keywords, 12);
      const matchedDefault = DEFAULT_PROMPT_SKELETONS.find((entry) => entry.id === id);
      const isLegacyDefault = id === DEFAULT_PROMPT_SKELETON.id
        && (name === "默认共通分析骨架" || content.includes("违法主体特征挖掘：沿地址"));
      if (isLegacyDefault) {
        return { ...DEFAULT_PROMPT_SKELETON, updated_at: updatedAt };
      }
      if (matchedDefault) {
        return {
          ...matchedDefault,
          updated_at: updatedAt,
        };
      }
      return {
        id,
        name,
        content,
        summary,
        violation_type: violationType,
        match_keywords: matchKeywords,
        updated_at: updatedAt,
      };
    })
    .filter((item) => item.content.trim());
  const existingIds = new Set(normalized.map((item) => item.id));
  const nextDefaults = DEFAULT_PROMPT_SKELETONS
    .filter((item) => !existingIds.has(item.id))
    .map((item) => ({ ...item }));
  return sortPromptSkeletons([...nextDefaults, ...normalized]);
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
    name: String(skeleton.name || "").trim() || "未命名违法行为范式",
    content: String(skeleton.content || "").trim() || DEFAULT_COMMON_PROMPT_SKELETON_CONTENT,
    summary: String(skeleton.summary || "").trim(),
    violation_type: String(skeleton.violation_type || "").trim(),
    match_keywords: normalizeStringArray(skeleton.match_keywords, 12),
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
    prompt_skeletons: normalizePromptSkeletons(nextSkeletons),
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

function inferCaseDataFeatureLines(payload: Record<string, unknown>, analysis: Record<string, unknown> = {}, targetHints: string[] = [], limit = 10): string[] {
  const provided = normalizeStringArray(payload["case_data_feature_lines"] ?? analysis["case_data_feature_lines"], limit);
  if (provided.length) return provided;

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
    ...normalizeStringArray(payload["quick_tags"], 12),
    ...normalizeStringArray(payload["behavior_features"] ?? analysis["behavior_features"], 12),
    ...normalizeStringArray(payload["risk_signals"] ?? analysis["risk_signals"], 12),
  ].map((item) => normalizeText(item)).filter(Boolean).join("\n");

  const enterprise = firstNonEmptyText(payload["enterprise"], payload["party_name"], payload["enterprise_name"], payload["importer"], payload["importer_name"]);
  const goods = normalizeStringArray(payload["illegal_goods"] ?? payload["commodity"] ?? payload["goods_name"], 4);
  const hsCodes = normalizeStringArray(payload["hs_code"], 3);
  const customs = firstNonEmptyText(payload["customs_level1"], payload["customs_level2"], payload["port"], payload["port_of_discharge"]);
  const publishDate = firstNonEmptyText(payload["publish_date"], payload["published_at"], payload["date"]);
  const lines: string[] = [];

  if (goods.length || hsCodes.length) {
    lines.push(`商品/编码特征：以下一个企业是否围绕${goods.length ? goods.join("、") : "涉案商品大类"}${hsCodes.length ? `、HS ${hsCodes.join("、")} 前 2/4/6 位` : "、HS 前 2/4/6 位"}出现品名弱化、规格拆分、税号前缀漂移或监管条件变化作为宽召回入口。`);
  }

  const addIf = (condition: boolean, line: string) => {
    if (condition) lines.push(line);
  };
  addIf(/低报|低价|价格偏低|审定价格|价格异常|少缴税|漏缴税|偷逃税|完税价格/.test(textHaystack), "价格/数量特征：下一个企业若复用本案手法，通常会表现为同类商品单价低于同口岸/同来源地基准、数量金额不自洽、完税价格或税负持续偏离。设定阈值时优先使用单价、总价、数量与税负口径。");
  addIf(/监管证件|许可证|许可|批件|证书|检验检疫|强制性认证|3c|ccc|逃避监管|未取得|未提供/.test(textHaystack), "证件/准入特征：同类手法企业可能在应具备监管证件、许可或检验检疫条件的商品上出现证件缺失、借用、过期、品名规避或证件适用范围错配。");
  addIf(/知识产权|商标|品牌|侵权|假冒|仿冒|专利|著作权|logo|授权/.test(textHaystack), "品牌/知识产权特征：同类企业可能弱化品牌词、拆分商标标识、用泛化品名替代真实品牌型号，或在同类供应商/收货链路中重复出现疑似侵权商品。");
  addIf(/归类|税则号|税号|HS|编码|品名不符|伪报|瞒报|错报/.test(textHaystack), "归类/品名特征：下一企业若采用类似方式，容易出现品名、规格型号、HS 前缀、税率和监管条件之间不一致，或在相近商品上反复切换税号。");
  addIf(/原产地|目的国|启运|转口|绕行|换单|路线|贸易救济|反倾销|反补贴|口岸/.test(textHaystack), "口岸路径特征：同类手法可能表现为原产地/目的国、启运港、到达口岸、贸易方式和时间窗口组合异常，或在不同口岸之间迁移申报路径。");
  addIf(/报关行|代理|境外|供应商|收发货人|关联|实际控制|同一地址|联系人|团伙/.test(textHaystack), "主体关系特征：下一个企业可能与本案共享报关行、境外供应商、收发货人、地址联系人、实际控制人或连续共同出现的上下游链路。");

  if (enterprise) lines.push(`主体锚点特征：以“${enterprise}”为参照，观察同地址、同联系人、同代理、同境外对手和同收发货人是否在候选企业中重复出现。`);
  if (customs) lines.push(`地域/口岸特征：先以 ${customs} 相关口岸或监管区域为短窗口验证起点，再扩展到相邻口岸和跨关区迁移模式。`);
  if (publishDate) lines.push(`时间节奏特征：先围绕 ${publishDate} 前后短窗口查看连续申报、集中放量、批次拆分或异常沉寂，再扩展到长周期复现规律。`);
  if (targetHints.length) lines.push(`字段落地特征：当前数据源优先参考 ${targetHints.slice(0, 3).join("；")}，每个候选企业都要说明命中字段、过滤条件、阈值和证据不足项。`);
  if (!lines.length) lines.push("相似手法识别特征：先从商品大类、HS 前缀、价格带、证件/品牌线索、口岸路径、贸易方式、时间节奏和关系网络中至少三类特征交叉召回，再逐项验证。");
  return dedupePromptLines(lines, limit);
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

function distillObjectiveViolationFacts(
  payload: Record<string, unknown>,
  analysis: Record<string, unknown> = {},
  fallbackText?: string,
): string[] {
  const rawText = firstNonEmptyText(
    payload["illegal_fact"],
    payload["violation_fact"],
    payload["facts"],
    payload["content"],
    payload["raw_text_excerpt"],
    payload["raw_text"],
    payload["summary"],
    normalizeText(analysis["analysis_focus"]),
    fallbackText,
  );
  const cleaned = cleanupCaseFactText(rawText);
  if (!cleaned) return [];

  const subject = extractCompanyName(payload, cleaned);
  const publishDate = firstNonEmptyText(
    payload["publish_date"],
    payload["published_at"],
    payload["date"],
    payload["decision_date"],
  );
  const customs = [payload["customs_level1"], payload["customs_level2"]]
    .map((item) => normalizeText(item))
    .filter(Boolean)
    .join(" ");
  const goods = firstNonEmptyText(
    payload["commodity"],
    payload["goods_name"],
    normalizeStringArray(payload["illegal_goods"], 3).join("、"),
  );
  const hsCode = firstNonEmptyText(payload["hs_code"]);
  const tradeMode = firstNonEmptyText(payload["trade_mode"], payload["trade_method"]);
  const origin = firstNonEmptyText(payload["origin_country"], payload["destination_country"]);
  const penalty = firstNonEmptyText(payload["penalty_result"], payload["punishment"]);
  const method = inferViolationMethod(cleaned);

  const headParts: string[] = [];
  if (customs) headParts.push(`${customs}查办`);
  if (publishDate) headParts.push(`${publishDate}`);
  headParts.push(subject || "当事人");
  if (tradeMode) headParts.push(`以${tradeMode}方式`);
  if (origin) headParts.push(`经${origin}相关链路`);
  if (goods) headParts.push(`涉案${goods}${hsCode ? `（申报 HS ${hsCode}）` : ""}`);
  const headline = headParts.join("，").replace(/[，、]+$/, "") + "。";

  const lines: string[] = [headline];
  if (method) lines.push(`客观行为表征：${method}。`);

  const sentences = cleaned
    .split(/[。；;]/)
    .map((s) => s.replace(/^[\s，,。、:：]+/, "").trim())
    .filter((s) => s.length >= 8 && s.length <= 220);
  for (const sentence of sentences) {
    if (lines.length >= 6) break;
    if (/(?:申报|查验|实际|经查|发现|侵犯|未取得|未报检|低报|低价|高报|伪报|瞒报|未申报|监管证件|经鉴定|价格|数量|净重|金额|价值|涉案货物|进口|出口|许可证|品名|规格|税号|HS)/.test(sentence)) {
      lines.push(`${sentence}。`);
    }
  }

  if (penalty) {
    lines.push(`处罚结果：${normalizeText(penalty).slice(0, 200)}`);
  }

  return dedupePromptLines(lines, 6);
}

function normalizeCaseParagraph(text: unknown, limit = 1800): string {
  const normalized = String(text || "").replace(/\s+/g, " ").trim();
  return normalized.slice(0, limit);
}

function extractIllegalBehaviorParagraph(
  payload: Record<string, unknown>,
  analysis: Record<string, unknown> = {},
  fallbackText?: string,
): string {
  const analysisCaseProfile = analysis["case_profile"] && typeof analysis["case_profile"] === "object"
    ? analysis["case_profile"] as Record<string, unknown>
    : {};
  const direct = firstNonEmptyText(
    analysis["illegal_behavior"],
    analysisCaseProfile["illegal_behavior"],
    payload["illegal_behavior"],
    payload["illegal_fact"],
    payload["violation_fact"],
  );
  if (direct) return normalizeCaseParagraph(direct);

  const sources = [
    payload["content"],
    payload["raw_text"],
    payload["raw_text_excerpt"],
    payload["facts"],
    payload["summary"],
    analysis["summary"],
    fallbackText,
  ];
  const patterns = [
    /(?:经我关调查[^。；：]*?当事人有以下违法行为[:：]?|当事人有以下违法行为[:：]?|有以下违法行为[:：]?)([\s\S]{20,1500}?)(?:以上行为有|上述行为有|以上事实有|上述事实有|本机关认为|综上|依据《|根据《)/i,
    /(?:违法事实[:：]?)([\s\S]{20,1500}?)(?:以上行为有|上述行为有|以上事实有|上述事实有|本机关认为|综上|依据《|根据《)/i,
  ];
  for (const source of sources) {
    const text = String(source || "").trim();
    if (!text) continue;
    for (const pattern of patterns) {
      const match = text.match(pattern);
      if (match?.[1]) {
        return normalizeCaseParagraph(match[1]);
      }
    }
  }
  return normalizeCaseParagraph(cleanupCaseFactText(firstNonEmptyText(...sources)));
}

function extractCaseTimeText(payload: Record<string, unknown>, analysis: Record<string, unknown> = {}, illegalBehavior = ""): string {
  const analysisCaseProfile = analysis["case_profile"] && typeof analysis["case_profile"] === "object"
    ? analysis["case_profile"] as Record<string, unknown>
    : {};
  const direct = firstNonEmptyText(
    analysis["case_time"],
    analysisCaseProfile["case_time"],
    payload["case_time"],
    payload["occurrence_time"],
    payload["time_window"],
    payload["publish_date"],
    payload["published_at"],
    payload["decision_date"],
  );
  if (direct) return direct;
  const match = illegalBehavior.match(/(20\d{2}年\d{1,2}月(?:至20\d{2}年\d{1,2}月)?)/);
  return match?.[1] || "";
}

function extractCustomsOfficeText(payload: Record<string, unknown>, analysis: Record<string, unknown> = {}, illegalBehavior = ""): string {
  const analysisCaseProfile = analysis["case_profile"] && typeof analysis["case_profile"] === "object"
    ? analysis["case_profile"] as Record<string, unknown>
    : {};
  const direct = [
    firstNonEmptyText(analysis["customs_office"], analysisCaseProfile["customs_office"], payload["customs_level1"]),
    firstNonEmptyText(payload["customs_level2"]),
  ].filter(Boolean).join("、");
  if (direct) return direct;
  const match = illegalBehavior.match(/向([^。；]{2,120}?海关(?:、[^。；]{2,120}?海关)*)申报/);
  if (match?.[1]) return normalizeCaseParagraph(match[1], 120);
  return dedupePromptLines(illegalBehavior.match(/[\u4e00-\u9fa5A-Za-z0-9]{2,40}?海关/g) || [], 3).join("、");
}

function extractDeclarationNumbers(text: string, payload: Record<string, unknown>, analysis: Record<string, unknown> = {}): string[] {
  // 报关单号为 14-20 位连续数字（标准 18 位），下限设 14 以避免把 10 位商品编号（HS code）误判为报关单号。
  const numbers = dedupePromptLines(text.match(/(?<!\d)\d{14,20}(?!\d)/g) || [], 16);
  if (numbers.length) return numbers;
  return normalizeStringArray(
    analysis["declaration_numbers"]
      ?? payload["declaration_numbers"]
      ?? payload["declaration_no"],
    16,
  );
}

function extractHsCodeClues(text: string, payload: Record<string, unknown>, analysis: Record<string, unknown> = {}): { declaredHsCodes: string[]; actualHsCodes: string[] } {
  const declaredHsCodes = dedupePromptLines(Array.from(text.matchAll(/申报商品编号(?:均为|为)?\s*([0-9]{8,10})/g), (match) => match[1] || ""), 8);
  const actualHsCodes = dedupePromptLines(Array.from(text.matchAll(/实际商品编号(?:应归入|归入|为)?\s*([0-9]{8,10})/g), (match) => match[1] || ""), 8);
  return {
    declaredHsCodes: declaredHsCodes.length ? declaredHsCodes : normalizeStringArray(analysis["declared_hs_codes"] ?? payload["declared_hs_codes"] ?? payload["hs_code"], 8),
    actualHsCodes: actualHsCodes.length ? actualHsCodes : normalizeStringArray(analysis["actual_hs_codes"] ?? payload["actual_hs_codes"], 8),
  };
}

function buildCaseProfile(
  payload: Record<string, unknown>,
  analysis: Record<string, unknown> = {},
  fallbackText?: string,
): CaseFindingCaseProfile {
  const existingProfile = analysis["case_profile"] && typeof analysis["case_profile"] === "object"
    ? analysis["case_profile"] as Record<string, unknown>
    : {};
  const illegalBehavior = extractIllegalBehaviorParagraph(payload, analysis, fallbackText);
  const caseTitle = firstNonEmptyText(
    existingProfile["case_title"],
    analysis["title"],
    payload["title"],
    payload["case_name"],
    "未命名案件线索",
  );
  const caseNo = firstNonEmptyText(
    existingProfile["case_no"],
    analysis["case_no"],
    payload["case_no"],
    payload["case_id"],
    payload["caseNumber"],
  );
  const enterpriseName = firstNonEmptyText(
    existingProfile["enterprise_name"],
    analysis["enterprise"],
    payload["enterprise"],
    payload["party_name"],
    extractCompanyName(payload, illegalBehavior),
  );
  const caseTime = firstNonEmptyText(existingProfile["case_time"], extractCaseTimeText(payload, analysis, illegalBehavior));
  const customsOffice = firstNonEmptyText(existingProfile["customs_office"], extractCustomsOfficeText(payload, analysis, illegalBehavior));
  const declarationNumbers = normalizeStringArray(existingProfile["declaration_numbers"], 16);
  const hsClues = extractHsCodeClues(illegalBehavior, payload, analysis);
  return {
    case_title: caseTitle,
    case_no: caseNo,
    enterprise_name: enterpriseName,
    case_time: caseTime,
    customs_office: customsOffice,
    illegal_behavior: illegalBehavior,
    declaration_numbers: declarationNumbers.length ? declarationNumbers : extractDeclarationNumbers(illegalBehavior, payload, analysis),
    declared_hs_codes: normalizeStringArray(existingProfile["declared_hs_codes"], 8).length ? normalizeStringArray(existingProfile["declared_hs_codes"], 8) : hsClues.declaredHsCodes,
    actual_hs_codes: normalizeStringArray(existingProfile["actual_hs_codes"], 8).length ? normalizeStringArray(existingProfile["actual_hs_codes"], 8) : hsClues.actualHsCodes,
  };
}

function buildMinimalCaseInfoRows(profile: CaseFindingCaseProfile): CaseInfoRow[] {
  return [
    { label: "案件名称", value: firstNonEmptyText(profile.case_title) },
    { label: "案件号", value: firstNonEmptyText(profile.case_no) },
    { label: "企业名称", value: firstNonEmptyText(profile.enterprise_name) },
    { label: "时间", value: firstNonEmptyText(profile.case_time) },
    { label: "起属海关", value: firstNonEmptyText(profile.customs_office) },
    { label: "违法行为", value: normalizeCaseParagraph(profile.illegal_behavior, 520) },
  ].filter((row) => row.value);
}

function resolveMatchedPromptSkeleton(
  payload: Record<string, unknown>,
  analysis: Record<string, unknown>,
  promptSkeletons: CaseFindingPromptSkeleton[],
  activePromptSkeletonId?: string,
  fallbackText?: string,
): { skeleton: CaseFindingPromptSkeleton; matchedKeywords: string[]; profile: CaseFindingCaseProfile } {
  const normalizedSkeletons = normalizePromptSkeletons(promptSkeletons);
  const profile = buildCaseProfile(payload, analysis, fallbackText);
  const analysisMatchedParadigm = analysis["matched_paradigm"] && typeof analysis["matched_paradigm"] === "object"
    ? analysis["matched_paradigm"] as Record<string, unknown>
    : {};
  const preselectedId = firstNonEmptyText(analysisMatchedParadigm["id"], activePromptSkeletonId);
  const fallbackSkeleton = normalizedSkeletons.find((item) => item.id === preselectedId)
    || normalizedSkeletons[0]
    || DEFAULT_PROMPT_SKELETON;
  const haystack = [
    profile.illegal_behavior,
    profile.case_title,
    analysis["summary"],
    analysis["analysis_focus"],
    payload["summary"],
    payload["title"],
    ...normalizeStringArray(payload["quick_tags"], 8),
  ].map((item) => normalizeText(item)).filter(Boolean).join("\n").toLowerCase();

  let bestSkeleton = fallbackSkeleton;
  let bestKeywords = normalizeStringArray(analysisMatchedParadigm["matched_keywords"], 8);
  let bestScore = bestKeywords.length;
  for (const skeleton of normalizedSkeletons) {
    const matchedKeywords = normalizeStringArray(skeleton.match_keywords, 12).filter((keyword) => haystack.includes(keyword.toLowerCase()));
    if (matchedKeywords.length > bestScore) {
      bestSkeleton = skeleton;
      bestKeywords = matchedKeywords;
      bestScore = matchedKeywords.length;
    }
  }
  return { skeleton: bestSkeleton, matchedKeywords: bestKeywords, profile };
}

function buildParadigmMethodLines(profile: CaseFindingCaseProfile, skeleton: CaseFindingPromptSkeleton, matchedKeywords: string[]): string[] {
  const paradigmTitle = skeleton.violation_type ? `${skeleton.name}（${skeleton.violation_type}）` : skeleton.name;
  return dedupePromptLines([
    `匹配范式：${paradigmTitle}`,
    skeleton.summary ? `适用条件：${skeleton.summary}` : "",
    matchedKeywords.length ? `命中关键词：${matchedKeywords.join("、")}` : "",
    profile.declared_hs_codes?.length || profile.actual_hs_codes?.length
      ? `税号线索：申报 ${profile.declared_hs_codes?.slice(0, 3).join("、") || "待核对"}；实际 ${profile.actual_hs_codes?.slice(0, 3).join("、") || "待核对"}`
      : "",
  ], 4);
}

function buildParadigmEntryClueLines(
  payload: Record<string, unknown>,
  profile: CaseFindingCaseProfile,
  targetHints: string[] = [],
): string[] {
  const goodsText = firstNonEmptyText(payload["commodity"], payload["goods_name"], normalizeStringArray(payload["illegal_goods"], 3).join("、"));
  return dedupePromptLines([
    profile.declaration_numbers?.length ? `单证入口：优先核查报关单号 ${profile.declaration_numbers.slice(0, 6).join("、")} 及其随附单据、查验记录、询问笔录。` : "",
    profile.declared_hs_codes?.length || profile.actual_hs_codes?.length
      ? `归类入口：重点核查申报商品编号 ${profile.declared_hs_codes?.slice(0, 3).join("、") || "待核对"} 与实际商品编号 ${profile.actual_hs_codes?.slice(0, 3).join("、") || "待核对"} 的差异及对应税率、证件要求。`
      : "",
    goodsText ? `商品入口：围绕 ${goodsText} 的品名、规格型号、价格、数量、重量和贸易方式提取候选特征。` : "",
    /出口退税|许可证件|监管证件/.test(profile.illegal_behavior || "") ? "监管入口：同步核查出口退税口径、监管证件要求与申报商品编号是否一致。" : "",
    targetHints.length ? `字段入口：当前数据源优先从 ${targetHints.slice(0, 3).join("；")} 落地，每个候选企业都要说明命中字段和验证条件。` : "",
  ], 6);
}

function buildParadigmRouteLines(skeleton: CaseFindingPromptSkeleton): string[] {
  const contentLines = skeletonContentToLines(skeleton.content);
  return contentLines.length ? contentLines.slice(0, 6) : skeletonContentToLines(DEFAULT_COMMON_PROMPT_SKELETON_CONTENT).slice(0, 6);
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
  const anchorLines = blueprint.anchorLines.slice(0, 5);
  const factLines = blueprint.objectiveViolationFactLines
    .slice(0, 2)
    .map((line) => line.length > 160 ? `${line.slice(0, 160)}…` : line);
  const methodLines = blueprint.caseMethodLines
    .slice(0, 4)
    .map((line) => {
      const idx = line.indexOf("：");
      if (idx <= 0) return line;
      const head = line.slice(0, idx);
      const tail = line.slice(idx + 1).trim();
      return tail ? `${head}：${tail.length > 70 ? `${tail.slice(0, 70)}…` : tail}` : head;
    });
  const featureLines = blueprint.caseDataFeatureLines.slice(0, 4);
  const routeLines = blueprint.caseSpecificAngleLines.slice(0, 4).map((line) => line.length > 88 ? `${line.slice(0, 88)}…` : line);

  const out: string[] = [
    "任务：基于本案违法行为范式，在已连接数据源召回尚未被海关发现、但疑似使用同类手法的企业。",
    "",
    "【案件锚点】",
    ...anchorLines.map((line) => `- ${line}`),
  ];
  if (factLines.length) {
    out.push("", "【违法行为（原文）】", ...factLines.map((line) => `- ${line}`));
  }
  if (methodLines.length) {
    out.push("", "【匹配范式】", ...methodLines.map((line) => `- ${line}`));
  }
  if (featureLines.length) {
    out.push("", "【分析入口】");
    featureLines.forEach((line, idx) => out.push(`${idx + 1}. ${line}`));
  }
  if (routeLines.length) {
    out.push("", "【执行路线】");
    routeLines.forEach((line, idx) => out.push(`${idx + 1}. ${line}`));
  }
  out.push(
    "",
    "【输出契约】",
    "- 直接给出 Top 8 候选企业、命中字段、单证入口和证据 SQL；不复述案情。",
    "- 先说明相似性论证，再给出结论；证据不足必须明写。",
    "- 用 <Answer>...</Answer> 包裹最终结论。",
  );
  return out.filter((line) => line !== undefined).join("\n");
}

// 旧的详细 prompt 文本保留在后端 legacy 模式中；前端不再调用，已删除以避免维护两套生成器。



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
  caseDataFeatureLines,
  caseSpecificAngleLines,
  objectiveViolationFactLines,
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
  caseDataFeatureLines?: string[];
  caseSpecificAngleLines?: string[];
  objectiveViolationFactLines?: string[];
}): PromptBlueprint {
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

  const resolvedCaseDetailLines = caseDetailLines?.length
    ? dedupePromptLines(caseDetailLines, 12)
    : [
        `案件名称：${title}`,
        caseNo ? `案件号：${caseNo}` : "",
        [customsLevel1, customsLevel2].filter(Boolean).join(" / ") ? `起属海关：${[customsLevel1, customsLevel2].filter(Boolean).join(" / ")}` : "",
        publishDate ? `时间：${publishDate}` : "",
        gist ? `违法行为：${gist}` : "",
      ].filter(Boolean);
  const anchorLines = resolvedCaseDetailLines.slice(0, 5);

  const executionPrinciples = dedupePromptLines([
    "只保留极简案件卡，优先围绕违法行为原文定义字段抓手和验证顺序。",
    "只使用当前已连接数据源中已确认存在的表和字段；字段含义不确定时先核实。",
    "关键假设先用小样本、短时间窗和窄条件验证，再扩展到更大范围。",
    "相似企业召回必须回到字段、单证和 SQL 验证；证据不足必须明写。",
    ...analysisPrinciples,
  ], 8);

  const resolvedCommonSkeletonLines = commonSkeletonLines?.length
    ? commonSkeletonLines
    : skeletonContentToLines(DEFAULT_COMMON_PROMPT_SKELETON_CONTENT);
  const resolvedCaseMethodLines = caseMethodLines?.length
    ? dedupePromptLines(caseMethodLines, 10)
    : ["匹配范式：通用违法行为研判范式", "适用条件：先保留极简案件卡，再从违法行为主轴拆解字段抓手与验证顺序。"];
  const resolvedCaseDataFeatureLines = caseDataFeatureLines?.length
    ? dedupePromptLines(caseDataFeatureLines, 10)
    : ["字段入口：先从已连接数据源中核查与违法行为直接相关的字段、单证和时间窗口。"];
  const resolvedCaseSpecificAngleLines = caseSpecificAngleLines?.length
    ? dedupePromptLines(caseSpecificAngleLines, 10)
    : ["先核对违法行为主轴，再按单证入口、字段验证、宽召回和 SQL 复核推进。"];
  const resolvedObjectiveViolationFactLines = objectiveViolationFactLines?.length
    ? dedupePromptLines(objectiveViolationFactLines, 6)
    : ["案源中尚未提取到完整违规事实；执行时先核对原始文本，再形成客观陈述。"];

  const blueprintBase = {
    introLine: "你现在进入“观天数雨”监测预警任务定义阶段。请基于用户总目标和数据源上下文，拆解为清晰、可执行、可独立成报的分析任务。",
    anchorLines,
    caseDetailLines: resolvedCaseDetailLines,
    objectiveViolationFactLines: resolvedObjectiveViolationFactLines,
    caseMethodLines: resolvedCaseMethodLines,
    caseDataFeatureLines: resolvedCaseDataFeatureLines,
    caseSpecificAngleLines: resolvedCaseSpecificAngleLines,
    goalLines: [
      "先明确用户总目标、数据范围和可用字段。",
      "再拆解为若干独立分析方向，每个方向只保留一个清晰目标和要求。",
      "最后逐项排队分析，并分别形成独立报告。",
    ],
    constraintLines: [
      dataSources.length ? `已选业务数据源：${dataSources.join("、")}` : "已选业务数据源：以当前工作台已连接数据源为准；如缺字段需先指出。",
      targetHints.length ? `优先字段抓手：${targetHints.join("；")}` : "优先字段抓手：按本次目标选择商品、企业、金额、时间、口岸、原产地、证件或作业结果字段。",
      similarityHints.length ? `已有线索：${similarityHints.join("；")}` : "已有线索：以用户输入主题和当前数据源上下文为准，不补写无关案情。",
    ].filter(Boolean),
    methodLines: [
      "将总目标拆成 3-5 个可独立执行的分析方向。",
      "每个方向只写目标、要求、数据口径、预期报告，不拼接冗长背景。",
      "结论必须回到字段、SQL、统计结果或明确的数据缺口。",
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
      "先输出任务定义、分析入口和执行顺序。",
      "再输出 3-5 条待验证假设及其命中字段、阈值和单证入口。",
      "最后输出候选企业清单、证据 SQL 和证据不足项。",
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
    promptSkeletons?: CaseFindingPromptSkeleton[];
    activePromptSkeletonId?: string;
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
  const mergedPayload = { ...payload, ...detailFallbacks };
  const resolvedTargetHints = options.targetHints || extractTargetHintLines(sourceContext, 4);
  const { skeleton, matchedKeywords, profile } = resolveMatchedPromptSkeleton(
    mergedPayload,
    analysis,
    options.promptSkeletons || DEFAULT_PROMPT_SKELETONS,
    options.activePromptSkeletonId,
    detail.summary,
  );
  return buildAnalysisBlueprint({
    title: profile.case_title || detail.title,
    caseNo: profile.case_no || firstNonEmptyText(detail.case_no, payload["case_no"], payload["case_id"]),
    caseType,
    caseNature,
    customsLevel1: profile.customs_office || firstNonEmptyText(detail.customs_level1, payload["customs_level1"]),
    customsLevel2: "",
    publishDate: profile.case_time || firstNonEmptyText(detail.publish_date, payload["publish_date"], payload["published_at"]),
    quickTags: normalizeStringArray(payload["quick_tags"] ?? detail.quick_tags, 10),
    illegalGoods: normalizeStringArray(payload["illegal_goods"], 6),
    sourceUrl: firstNonEmptyText(detail.source_url, payload["source_url"]),
    gist: normalizeCaseParagraph(profile.illegal_behavior, 140) || buildCaseGist({ payload: mergedPayload, fallbackText: detail.summary, caseType, caseNature }),
    dataSources: options.dataSources || [],
    analysisPrinciples: options.analysisPrinciples || [],
    targetHints: resolvedTargetHints,
    similarityHints: options.similarityHints || extractSimilarityHintLines(similarityMatches, 4),
    promptThemeWeights: options.promptThemeWeights || DEFAULT_PROMPT_THEME_WEIGHTS,
    selectedPlanOptions: options.selectedPlanOptions,
    commonSkeletonLines: options.commonSkeletonLines,
    caseDetailLines: buildMinimalCaseInfoRows(profile).map((row) => `${row.label}：${row.value}`),
    caseMethodLines: buildParadigmMethodLines(profile, skeleton, matchedKeywords),
    caseDataFeatureLines: buildParadigmEntryClueLines(mergedPayload, profile, resolvedTargetHints),
    caseSpecificAngleLines: buildParadigmRouteLines(skeleton),
    objectiveViolationFactLines: profile.illegal_behavior ? [profile.illegal_behavior] : distillObjectiveViolationFacts(mergedPayload, analysis, detail.summary),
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
    promptSkeletons?: CaseFindingPromptSkeleton[];
    activePromptSkeletonId?: string;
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
  const mergedPayload = { ...payload, ...itemFallbacks };
  const { skeleton, matchedKeywords, profile } = resolveMatchedPromptSkeleton(
    mergedPayload,
    analysis,
    options.promptSkeletons || DEFAULT_PROMPT_SKELETONS,
    options.activePromptSkeletonId,
    firstNonEmptyText(item.summary, item.content),
  );
  return buildAnalysisBlueprint({
    title: profile.case_title || item.title,
    caseNo: profile.case_no || firstNonEmptyText(item.case_no, payload["case_no"], payload["case_id"]),
    caseType,
    caseNature,
    customsLevel1: profile.customs_office || firstNonEmptyText(item.customs_level1, payload["customs_level1"]),
    customsLevel2: "",
    publishDate: profile.case_time || firstNonEmptyText(item.publish_date, payload["publish_date"], payload["published_at"]),
    quickTags: normalizeStringArray(payload["quick_tags"] ?? item.quick_tags, 10),
    illegalGoods: normalizeStringArray(payload["illegal_goods"], 6),
    sourceUrl: firstNonEmptyText(item.source_url, payload["source_url"]),
    gist: normalizeCaseParagraph(profile.illegal_behavior, 140) || buildCaseGist({ payload: mergedPayload, fallbackText: firstNonEmptyText(item.summary, item.content), caseType, caseNature }),
    dataSources: options.dataSources || [],
    analysisPrinciples: options.analysisPrinciples || [],
    targetHints: [],
    similarityHints: [],
    promptThemeWeights: options.promptThemeWeights || DEFAULT_PROMPT_THEME_WEIGHTS,
    selectedPlanOptions: options.selectedPlanOptions,
    commonSkeletonLines: options.commonSkeletonLines,
    caseDetailLines: buildMinimalCaseInfoRows(profile).map((row) => `${row.label}：${row.value}`),
    caseMethodLines: buildParadigmMethodLines(profile, skeleton, matchedKeywords),
    caseDataFeatureLines: buildParadigmEntryClueLines(mergedPayload, profile, []),
    caseSpecificAngleLines: buildParadigmRouteLines(skeleton),
    objectiveViolationFactLines: profile.illegal_behavior
      ? [profile.illegal_behavior]
      : distillObjectiveViolationFacts(mergedPayload, analysis, firstNonEmptyText(item.summary, item.content)),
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
  const [wizardStep, setWizardStep] = useState<MonitoringWizardStepId>("mode");
  const [operationMode, setOperationMode] = useState<MonitoringOperationMode>("specified");
  const [specifiedExcelPath, setSpecifiedExcelPath] = useState("");
  const [specifiedExcelFile, setSpecifiedExcelFile] = useState<File | null>(null);
  const [clueDirectoryPath, setClueDirectoryPath] = useState("");
  const [clueFiles, setClueFiles] = useState<File[]>([]);
  const [autonomousTopic, setAutonomousTopic] = useState("");
  const [autonomousFocus, setAutonomousFocus] = useState("价格异常、商品归类、证件监管、原产地与贸易路径");
  const [isLoading, setIsLoading] = useState(false);
  const [isSaving, setIsSaving] = useState(false);
  const [isIngesting, setIsIngesting] = useState(false);
  const [isImportingExcelTasks, setIsImportingExcelTasks] = useState(false);
  const [isScanningClueDirectory, setIsScanningClueDirectory] = useState(false);
  const [isGeneratingAutonomousTasks, setIsGeneratingAutonomousTasks] = useState(false);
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
  const [isPausingTasks, setIsPausingTasks] = useState(false);
  const [isDeletingTasks, setIsDeletingTasks] = useState(false);
  const [isClearingCompletedTasks, setIsClearingCompletedTasks] = useState(false);
  const [highlightedTaskId, setHighlightedTaskId] = useState<string | null>(null);
  const [selectedFetchConnectorId, setSelectedFetchConnectorId] = useState("");
  const [actionSettingsFetchConnectorId, setActionSettingsFetchConnectorId] = useState("");
  const [runtimeOrigin, setRuntimeOrigin] = useState("");
  const [promptPreviewTarget, setPromptPreviewTarget] = useState<PromptPreviewTarget | null>(null);
  const [analysisPromptDrafts, setAnalysisPromptDrafts] = useState<Record<string, string>>({});
  const specifiedExcelInputRef = useRef<HTMLInputElement | null>(null);
  const clueFilesInputRef = useRef<HTMLInputElement | null>(null);
  const clueDirectoryInputRef = useRef<HTMLInputElement | null>(null);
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
  const currentActionDisplayName = currentActionName || "未命名作业";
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
        promptSkeletons: normalizePromptSkeletons(config.prompt_skeletons),
        activePromptSkeletonId: activePromptSkeleton.id,
      });
    }
    const targetKey = `local:${promptPreviewTarget.item.id}`;
    return buildCaseSourceBlueprint(promptPreviewTarget.item, {
      dataSources: selectedDatabaseSourceLabels,
      analysisPrinciples,
      promptThemeWeights,
      selectedPlanOptions: getSelectedAnalysisPlanOptions(targetKey),
      commonSkeletonLines: activePromptSkeletonLines,
      promptSkeletons: normalizePromptSkeletons(config.prompt_skeletons),
      activePromptSkeletonId: activePromptSkeleton.id,
    });
  }, [config.prompt_skeletons, activePromptSkeleton.id, activePromptSkeletonLines, analysisPlanSelections, analysisPrinciples, promptPreviewTarget, promptThemeWeights, selectedDatabaseSourceLabels]);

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
  const isActionSettingsDefaultPromptSkeleton = useMemo(
    () => isDefaultPromptSkeletonId(actionSettingsPromptSkeleton.id),
    [actionSettingsPromptSkeleton.id],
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
    setIsActionSettingsOpen(false);
    setIsActionSetupRequired(false);
    setActionSettingsDraft(null);
    setActionSettingsFetchConnectorId("");
    setActionSettingsName(currentActionName);
    setActionSettingsProfileId(String(config.active_action_id || "").trim());
    setActionDataSourceSelectionDraft({
      selectedDbSourceIds: [...currentActionDataSourceSelection.selectedDbSourceIds],
      allowFilesOnly: currentActionDataSourceSelection.allowFilesOnly,
      generateContext: currentActionDataSourceSelection.generateContext,
    });
  }, [config.active_action_id, currentActionDataSourceSelection.allowFilesOnly, currentActionDataSourceSelection.generateContext, currentActionDataSourceSelection.selectedDbSourceIds, currentActionName]);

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
      "4. 本系统会在推入队列前按当前已连接的数据源字段与定义，生成监测预警目标、要求和任务。",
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
        throw new Error(payload?.detail || payload?.message || "监测预警状态加载失败");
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
        setMessage(error instanceof Error ? error.message : "监测预警状态加载失败");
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
      if (["mode", "source", "tasks", "confirm", "execution"].includes(String(snapshot.wizardStep || ""))) setWizardStep(snapshot.wizardStep as MonitoringWizardStepId);
      if (["specified", "clue", "autonomous"].includes(String(snapshot.operationMode || ""))) setOperationMode(snapshot.operationMode as MonitoringOperationMode);
      if (typeof snapshot.specifiedExcelPath === "string") setSpecifiedExcelPath(snapshot.specifiedExcelPath);
      if (typeof snapshot.clueDirectoryPath === "string") setClueDirectoryPath(snapshot.clueDirectoryPath);
      if (typeof snapshot.autonomousTopic === "string") setAutonomousTopic(snapshot.autonomousTopic);
      if (typeof snapshot.autonomousFocus === "string") setAutonomousFocus(snapshot.autonomousFocus);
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
      wizardStep,
      operationMode,
      specifiedExcelPath,
      clueDirectoryPath,
      autonomousTopic,
      autonomousFocus,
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
  }, [activePlanRemoteItemId, activeRemoteItemId, analysisPlanSelections, autonomousFocus, autonomousTopic, clueDirectoryPath, foregroundTaskEntry, itemQuery, manualAnalysis, manualCaseInput, manualFeatureText, operationMode, remotePreview, screeningCaseNatureFilters, screeningCaseTypeFilters, screeningCustomsFilters, screeningQuery, screeningSelectedOnly, selectedItemId, selectedRemoteIds, selectedTaskIds, sourceMode, specifiedExcelPath, taskStatusFilter, wizardStep, workbenchStateStorageKey, workflowStep]);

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
    setWizardStep("mode");
  }, [reloadToken]);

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
        setMessage("请先为当前作业输入名称，再保存作业设置。");
      return;
    }

    const draft = actionSettingsDraft ? cloneCaseFindingConfig(actionSettingsDraft) : cloneCaseFindingConfig(config);
    const profileId = actionSettingsProfileId || String(draft.active_action_id || "").trim() || createCaseFindingActionProfileId();
    const duplicateProfile = actionProfiles.find((profile) => profile.id !== profileId && profile.name.trim() === nextName);
    if (duplicateProfile) {
      setMessage(`作业名称“${nextName}”已存在，请直接切换该作业或换一个名称。`);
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
      showFlashNotice(`作业“${nextName}”已保存`, "success");
    } catch (error) {
      setMessage(error instanceof Error ? error.message : "作业设置保存失败");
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
        headers: { "Content-Type": "application/json", Authorization: `Bearer ${getStoredAuthToken()}` },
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
          task_family: "monitoring_warning",
          selected_database_sources: selectedDatabaseSources,
          prompt_theme_weights: promptThemeWeights,
        }),
      });
      const payload = await response.json().catch(() => ({}));
      if (!response.ok || payload?.success === false) {
        throw new Error(payload?.detail || payload?.message || "监测预警任务推入队列失败");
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
      setMessage(error instanceof Error ? error.message : "监测预警任务推入队列失败");
    } finally {
      setIsIngesting(false);
    }
  };

  const adoptGeneratedTaskPayload = async (
    payload: Record<string, unknown>,
    successMessage: string,
  ) => {
    const nextTaskIds = normalizeStringArray(payload.task_ids, 100);
    if (payload.overview && typeof payload.overview === "object") {
      setOverview(payload.overview as CaseFindingOverview);
    }
    await loadOverview();
    setSelectedTaskIds(nextTaskIds);
    setTaskStatusFilter("draft");
    setWizardStep("tasks");
    setMessage(successMessage);
    showFlashNotice(successMessage, "success");
  };

  const importSpecifiedExcelTasks = async () => {
    const normalizedPath = specifiedExcelPath.trim();
    if (!specifiedExcelFile && !normalizedPath) {
      setMessage("请先选择 Excel 模板文件");
      return;
    }
    setIsImportingExcelTasks(true);
    setMessage("");
    try {
      let response: Response;
      if (specifiedExcelFile) {
        const formData = new FormData();
        formData.append("file", specifiedExcelFile);
        formData.append("username", username);
        formData.append("session_id", sessionId || "default");
        formData.append("selected_database_sources", JSON.stringify(selectedDatabaseSources || []));
        response = await fetch(API_URLS.CASE_FINDING_IMPORT_EXCEL_FILE, {
          method: "POST",
          body: formData,
        });
      } else {
        response = await fetch(API_URLS.CASE_FINDING_IMPORT_EXCEL, {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            username,
            session_id: sessionId || undefined,
            file_path: normalizedPath,
            selected_database_sources: selectedDatabaseSources,
          }),
        });
      }
      const payload = await response.json().catch(() => ({}));
      if (!response.ok || payload?.success === false) {
        throw new Error(payload?.detail || payload?.message || "Excel 任务导入失败");
      }
      const importedCount = Number(payload?.imported_count || 0);
      const skippedCount = Array.isArray(payload?.skipped_rows) ? payload.skipped_rows.length : 0;
      await adoptGeneratedTaskPayload(
        payload,
        `已从 Excel 导入 ${importedCount} 个指定分析任务${skippedCount ? `，跳过 ${skippedCount} 行` : ""}`,
      );
    } catch (error) {
      setMessage(error instanceof Error ? error.message : "Excel 任务导入失败");
      showFlashNotice(error instanceof Error ? error.message : "Excel 任务导入失败", "error");
    } finally {
      setIsImportingExcelTasks(false);
    }
  };

  const scanClueDirectoryTasks = async () => {
    const normalizedPath = clueDirectoryPath.trim();
    if (!normalizedPath && clueFiles.length === 0) {
      setMessage("请先选择线索材料文件，或填写高级目录路径");
      return;
    }
    setIsScanningClueDirectory(true);
    setMessage("");
    try {
      let response: Response;
      if (clueFiles.length > 0) {
        const formData = new FormData();
        clueFiles.forEach((file) => formData.append("files", file));
        formData.append("username", username);
        formData.append("session_id", sessionId || "default");
        formData.append("selected_database_sources", JSON.stringify(selectedDatabaseSources || []));
        response = await fetch(API_URLS.CASE_FINDING_IMPORT_FILES, {
          method: "POST",
          body: formData,
        });
      } else {
        response = await fetch(API_URLS.CASE_FINDING_IMPORT_DIRECTORY, {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            username,
            session_id: sessionId || undefined,
            directory_path: normalizedPath,
            max_files: 50,
            selected_database_sources: selectedDatabaseSources,
          }),
        });
      }
      const payload = await response.json().catch(() => ({}));
      if (!response.ok || payload?.success === false) {
        throw new Error(payload?.detail || payload?.message || "线索材料解析失败");
      }
      const importedCount = Number(payload?.imported_count || 0);
      const scannedCount = Number(payload?.scanned_count || 0);
      await adoptGeneratedTaskPayload(payload, `已解析 ${scannedCount} 个文档，生成 ${importedCount} 个线索分析任务`);
    } catch (error) {
      setMessage(error instanceof Error ? error.message : "线索材料解析失败");
      showFlashNotice(error instanceof Error ? error.message : "线索材料解析失败", "error");
    } finally {
      setIsScanningClueDirectory(false);
    }
  };

  const generateAutonomousMonitoringTasks = async () => {
    const normalizedTopic = autonomousTopic.trim();
    if (!normalizedTopic) {
      setMessage("请先填写主题式引导");
      return;
    }
    setIsGeneratingAutonomousTasks(true);
    setMessage("");
    try {
      const response = await fetch(API_URLS.CASE_FINDING_AUTONOMOUS_GENERATE, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          username,
          session_id: sessionId || undefined,
          topic: normalizedTopic,
          focus: autonomousFocus.trim(),
          selected_database_sources: selectedDatabaseSources,
        }),
      });
      const payload = await response.json().catch(() => ({}));
      if (!response.ok || payload?.success === false) {
        throw new Error(payload?.detail || payload?.message || "自主分析任务生成失败");
      }
      const generatedCount = Number(payload?.generated_count || 0);
      await adoptGeneratedTaskPayload(payload, `已生成 ${generatedCount} 个自主监测预警任务`);
    } catch (error) {
      setMessage(error instanceof Error ? error.message : "自主分析任务生成失败");
      showFlashNotice(error instanceof Error ? error.message : "自主分析任务生成失败", "error");
    } finally {
      setIsGeneratingAutonomousTasks(false);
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
      if (isDefaultPromptSkeletonId(currentSkeleton.id)) {
        return current;
      }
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
      name: `${sourceSkeleton.name || "违法行为分析范式"} 副本`,
      content: sourceSkeleton.content || DEFAULT_COMMON_PROMPT_SKELETON_CONTENT,
      summary: sourceSkeleton.summary || "",
      violation_type: sourceSkeleton.violation_type || "",
      match_keywords: [...(sourceSkeleton.match_keywords || [])],
      updated_at: new Date().toISOString(),
    };
    updateActionSettingsDraft((current) => upsertPromptSkeletonInRuntimeConfig(current, nextSkeleton));
  };

  const deleteActionDraftPromptSkeleton = () => {
    if (isActionSettingsDefaultPromptSkeleton) {
      showFlashNotice("系统默认范式不可删除；如需调整，请先另存为自定义范式。", "info");
      return;
    }

    const skeletonName = actionSettingsPromptSkeleton.name || "当前范式";
    if (!window.confirm(`确定删除范式“${skeletonName}”吗？删除后将切回系统默认范式。`)) {
      return;
    }

    updateActionSettingsDraft((current) => {
      const nextSkeletons = normalizePromptSkeletons(current.prompt_skeletons).filter(
        (item) => item.id !== actionSettingsPromptSkeleton.id,
      );
      return {
        ...current,
        active_prompt_skeleton_id: nextSkeletons[0]?.id || DEFAULT_PROMPT_SKELETON.id,
        prompt_skeletons: nextSkeletons,
      };
    });
    showFlashNotice(`已删除范式“${skeletonName}”`, "success");
  };

  const resetActionDraftPromptSkeleton = () => {
    const matchedDefault = DEFAULT_PROMPT_SKELETONS.find((item) => item.id === actionSettingsPromptSkeleton?.id) || DEFAULT_PROMPT_SKELETON;
    updateActionDraftPromptSkeleton({
      name: matchedDefault.name,
      content: matchedDefault.content,
      summary: matchedDefault.summary,
      violation_type: matchedDefault.violation_type,
      match_keywords: matchedDefault.match_keywords,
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
      promptSkeletons: actionSettingsPromptSkeletons,
      activePromptSkeletonId: activePromptSkeleton.id,
    });
  };

  const buildRemoteImportRequestBody = (item: RemoteCasePreviewItem) => {
    const targetKey = resolveRemotePlanTargetKey(item.id);
    const nextBlueprint = buildRemotePromptBlueprint(item, targetKey);
    const analysisPlan = buildAnalysisPlanPayload(targetKey);
    const analysisPrompt = ingestPlanMode === "batch"
      ? nextBlueprint.promptText
      : resolveAnalysisPromptDraft(targetKey, nextBlueprint.promptText);
    const payloadForAnalysis = buildRemoteCasePayloadForAnalysis(item);
    const currentAnalysis = (item.analysis || {}) as Record<string, unknown>;
    const { skeleton, matchedKeywords, profile } = resolveMatchedPromptSkeleton(
      payloadForAnalysis,
      currentAnalysis,
      actionSettingsPromptSkeletons,
      activePromptSkeleton.id,
      firstNonEmptyText(item.summary, item.content),
    );
    const normalizedItemPayload = {
      ...(item.item || {}),
      case_no: profile.case_no || (item.item || {})["case_no"],
      case_time: profile.case_time || (item.item || {})["case_time"],
      customs_level1: profile.customs_office || (item.item || {})["customs_level1"],
      illegal_fact: profile.illegal_behavior || (item.item || {})["illegal_fact"],
      declaration_numbers: profile.declaration_numbers,
      declared_hs_codes: profile.declared_hs_codes,
      actual_hs_codes: profile.actual_hs_codes,
    };
    return {
      username,
      session_id: sessionId || undefined,
      source_id: activeFetchConnector?.id || item.source_id || "remote-preview",
      item: normalizedItemPayload,
      analysis: {
        ...(item.analysis || {}),
        case_no: profile.case_no,
        case_time: profile.case_time,
        customs_office: profile.customs_office,
        illegal_behavior: profile.illegal_behavior,
        declaration_numbers: profile.declaration_numbers,
        declared_hs_codes: profile.declared_hs_codes,
        actual_hs_codes: profile.actual_hs_codes,
        case_profile: profile,
        matched_paradigm: {
          id: skeleton.id,
          name: skeleton.name,
          summary: skeleton.summary,
          violation_type: skeleton.violation_type,
          matched_keywords: matchedKeywords,
          route_lines: nextBlueprint.caseSpecificAngleLines,
        },
        entry_clue_lines: nextBlueprint.caseDataFeatureLines,
        analysis_route_lines: nextBlueprint.caseSpecificAngleLines,
        analysis_prompt: analysisPrompt,
        case_detail_lines: nextBlueprint.caseDetailLines,
        case_method_lines: nextBlueprint.caseMethodLines,
        case_data_feature_lines: nextBlueprint.caseDataFeatureLines,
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
        setMessage(`新增假设 ${generatedHypotheses} 条、待执行任务 ${generatedTasks} 条，当前不会立即开始分析；请在“找案”中勾选后执行队列分析。`);
      } else if (existingTasks) {
        setMessage(`所选案件已存在 ${existingTasks} 个目标任务；已切换到“找案”并显示全部任务，请直接勾选执行或查看历史状态。`);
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
  const manageableQueueTasks = filteredMonitorTasks.filter((task) => String(task.status || "").toLowerCase() !== "running");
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
  const pausableTaskIds = useMemo(
    () => selectedTaskIds.filter((taskId) => {
      const task = allTaskMap.get(taskId);
      const normalized = String(task?.status || "").toLowerCase();
      return normalized === "queued" || normalized === "new";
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
          promptSkeletons: actionSettingsPromptSkeletons,
          activePromptSkeletonId: activePromptSkeleton.id,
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
    if (!manageableQueueTasks.length) return;
    const manageableIds = manageableQueueTasks.map((task) => task.id);
    const allVisibleSelected = manageableIds.every((taskId) => selectedTaskIds.includes(taskId));
    if (allVisibleSelected) {
      setSelectedTaskIds((prev) => prev.filter((taskId) => !manageableIds.includes(taskId)));
      return;
    }
    setSelectedTaskIds((prev) => Array.from(new Set([...prev, ...manageableIds])));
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

  const pauseTasks = async (taskIds: string[]) => {
    if (!taskIds.length) {
      setMessage("请先勾选至少 1 个已入队任务");
      return;
    }
    setIsPausingTasks(true);
    setMessage("");
    let succeeded = 0;
    let failed = 0;
    try {
      for (const taskId of taskIds) {
        try {
          const response = await fetch(`${API_URLS.CASE_FINDING_TASKS}/${encodeURIComponent(taskId)}/pause`, {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ username }),
          });
          const payload = await response.json().catch(() => ({}));
          if (!response.ok || payload?.success === false) {
            throw new Error(payload?.detail || payload?.message || "任务暂停失败");
          }
          succeeded += 1;
        } catch {
          failed += 1;
        }
      }
      setSelectedTaskIds((prev) => prev.filter((taskId) => !taskIds.includes(taskId)));
      await loadOverview();
      showFlashNotice(`已暂停 ${succeeded} 个排队任务${failed ? `，失败 ${failed} 个` : ""}`, failed ? "info" : "success");
    } finally {
      setIsPausingTasks(false);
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
      setMessage("当前没有已完成的监测预警分析项目");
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
        promptSkeletons: actionSettingsPromptSkeletons,
        activePromptSkeletonId: activePromptSkeleton.id,
      })
    : null;
  const activeRemoteCaseInfoRows = activeRemoteItem
    ? buildMinimalCaseInfoRows(
        buildCaseProfile(
          buildRemoteCasePayloadForAnalysis(activeRemoteItem),
          ((activeRemoteItem.analysis || {}) as Record<string, unknown>),
          firstNonEmptyText(activeRemoteItem.summary, activeRemoteItem.content),
        ),
      )
    : [];
  const activeRemoteMethodLines = activeRemotePromptBlueprint?.caseMethodLines || [];
  const activeRemoteDataFeatureLines = activeRemotePromptBlueprint?.caseDataFeatureLines || [];
  const activeRemoteAngleLines = activeRemotePromptBlueprint?.caseSpecificAngleLines || [];
  const activeRemoteViolationFactLines = activeRemotePromptBlueprint?.objectiveViolationFactLines || [];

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
        promptSkeletons: actionSettingsPromptSkeletons,
        activePromptSkeletonId: activePromptSkeleton.id,
      })
    : null;
  const activePlanCaseInfoRows = activePlanRemoteItem
    ? buildMinimalCaseInfoRows(
        buildCaseProfile(
          buildRemoteCasePayloadForAnalysis(activePlanRemoteItem),
          ((activePlanRemoteItem.analysis || {}) as Record<string, unknown>),
          firstNonEmptyText(activePlanRemoteItem.summary, activePlanRemoteItem.content),
        ),
      )
    : [];
  const activePlanViolationFactLines = activePlanRemoteBlueprint?.objectiveViolationFactLines || [];
  const activePlanMethodLines = activePlanRemoteBlueprint?.caseMethodLines || [];
  const activePlanDataFeatureLines = activePlanRemoteBlueprint?.caseDataFeatureLines || [];
  const activePlanAngleLines = activePlanRemoteBlueprint?.caseSpecificAngleLines || [];

  const currentFeatureClues = useMemo(() => {
    const payload = sourceMode === "remote"
      ? ((activePlanRemoteItem?.item || activeRemoteItem?.item) || {})
      : (manualAnalysis?.item || {});
    const analysis = sourceMode === "remote"
      ? ((activePlanRemoteItem?.analysis || activeRemoteItem?.analysis || {}) as Record<string, unknown>)
      : ((manualAnalysis || {}) as Record<string, unknown>);
    const profile = buildCaseProfile(payload, analysis, firstNonEmptyText(manualAnalysis?.summary, activePlanRemoteItem?.summary, activeRemoteItem?.summary));
    const blueprint = sourceMode === "remote" ? activePlanRemoteBlueprint || activeRemotePromptBlueprint : null;
    const values = [
      firstNonEmptyText(profile.enterprise_name),
      firstNonEmptyText(payload["commodity"], payload["goods_name"]),
      ...(profile.declared_hs_codes || []).slice(0, 2),
      ...(profile.actual_hs_codes || []).slice(0, 2),
      firstNonEmptyText(profile.customs_office),
      ...normalizeStringArray(payload["quick_tags"], 4),
      ...(blueprint?.caseMethodLines || []).slice(0, 2),
      ...(blueprint?.caseDataFeatureLines || []).slice(0, 3),
    ].filter(Boolean);
    return Array.from(new Set(values)).slice(0, 10);
  }, [activePlanRemoteBlueprint, activePlanRemoteItem?.analysis, activePlanRemoteItem?.item, activeRemoteItem?.analysis, activeRemoteItem?.item, activeRemotePromptBlueprint, manualAnalysis, sourceMode]);

  const buildManualAnalysisPlanPrompt = () => {
    const objective = firstNonEmptyText(manualAnalysis?.analysis_focus, manualAnalysis?.title, "监测预警分析");
    const requirement = firstNonEmptyText(manualFeatureText, manualCaseInput, manualAnalysis?.summary, "按用户录入内容形成监测预警分析任务。");
    const planLines = getSelectedAnalysisPlanOptions(manualPlanTargetKey).map((option, index) => `${index + 1}. ${option.title}：${option.prompt}`);
    return [
      `目标：${objective}`,
      `要求：${requirement.slice(0, 500)}`,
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
    setMessage("请在当前来源配置页的手工输入区域直接录入任务内容。");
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

  const wizardSteps: Array<{ id: MonitoringWizardStepId; title: string; hint: string }> = [
    { id: "mode", title: "作业模式", hint: "确定监测预警的进入方式" },
    { id: "source", title: "来源配置", hint: "配置任务、线索或主题来源" },
    { id: "tasks", title: "任务生成", hint: "形成待分析任务清单" },
    { id: "confirm", title: "确认入队", hint: "复核队列和报告策略" },
    { id: "execution", title: "执行与报告", hint: "跟踪进度并打开成果" },
  ];

  const operationModes: Array<{ id: MonitoringOperationMode; title: string; detail: string; tone: string }> = [
    {
      id: "specified",
      title: "指定分析",
      detail: "批量导入固定模板或手工输入任务，按用户指定目标和要求逐项排队分析。",
      tone: "border-cyan-300 bg-cyan-50/80 text-cyan-900 dark:border-cyan-800 dark:bg-cyan-950/30 dark:text-cyan-100",
    },
    {
      id: "clue",
      title: "线索分析",
      detail: "读取指定来源或显式本地目录中的文档线索，摘要理解后形成监测预警目标。",
      tone: "border-amber-300 bg-amber-50/80 text-amber-900 dark:border-amber-800 dark:bg-amber-950/30 dark:text-amber-100",
    },
    {
      id: "autonomous",
      title: "完全自主分析",
      detail: "围绕主题式引导和数据字段语义，由系统先拟定多个分析目标，待用户确认后入队。",
      tone: "border-emerald-300 bg-emerald-50/80 text-emerald-900 dark:border-emerald-800 dark:bg-emerald-950/30 dark:text-emerald-100",
    },
  ];

  const activeWizardIndex = wizardSteps.findIndex((step) => step.id === wizardStep);
  const activeWizardStep = wizardSteps[Math.max(0, activeWizardIndex)] || wizardSteps[0];

  const guidedDraftTasks = useMemo(() => {
    const generatedTasks = selectedTaskIds
      .map((taskId) => allTaskMap.get(taskId))
      .filter((task): task is CaseFindingTask => Boolean(task))
      .filter((task) => ["draft", "updated", "failed", "queued", "running"].includes(String(task.status || "").toLowerCase()))
      .slice(0, 20)
      .map((task) => ({
        id: task.id,
        title: String(task.case_title || task.title || "监测预警任务"),
        target: String(task.target || "监测预警分析"),
        requirement: stripPrefilledSimilarityDirective(String(task.objective || "按任务要求开展数据源分析")).slice(0, 320),
        priority: Number(task.priority || 70),
        outputDir: String(task.delivery_dir || config.outputs.delivery_dir || "deliveries/case-finding"),
        status: statusLabel(task.status),
      }));
    if (generatedTasks.length) {
      return generatedTasks;
    }
    if (operationMode === "specified") {
      const manualTask = manualAnalysis?.item ? [{
        id: "manual-analysis",
        title: String(manualAnalysis.item.title || manualAnalysis.title || "手工指定分析任务"),
        target: String(manualAnalysis.analysis_focus || "按用户录入要求开展监测预警分析"),
        requirement: String(manualFeatureText || manualCaseInput || manualAnalysis.summary || "等待补充具体分析要求").slice(0, 240),
        priority: Number(manualAnalysis.item.severity || manualAnalysis.severity || 70),
        outputDir: config.outputs.delivery_dir,
        status: "已解析，可确认入队",
      }] : [];
      const remoteTasks = selectedRemoteItems.slice(0, 8).map((item) => ({
        id: item.id,
        title: normalizeCaseTitleForDisplay(item.title),
        target: firstNonEmptyText(item.case_type, item.case_nature, "监测预警线索核查"),
        requirement: firstNonEmptyText(item.summary, item.content, "按所选线索形成任务后入队分析").slice(0, 240),
        priority: Number(item.severity || 60),
        outputDir: config.outputs.delivery_dir,
        status: "已选线索，可批量入队",
      }));
      return [...manualTask, ...remoteTasks];
    }
    if (operationMode === "clue") {
      const clueSourceLabel = clueFiles.length
        ? `上传材料：${clueFiles.length} 个文件`
        : clueDirectoryPath.trim()
          ? `目录线索扫描：${clueDirectoryPath.trim()}`
          : "线索材料理解任务";
      return [{
        id: "clue-directory-draft",
        title: clueSourceLabel,
        target: "从 PDF/DOCX/DOC 文档理解线索并形成监测预警目标",
        requirement: "点击“理解材料并生成任务”后，后端会抽取文本摘要，并结合数据源字段知识生成待入队任务。",
        priority: 70,
        outputDir: config.outputs.delivery_dir,
        status: (clueFiles.length || clueDirectoryPath.trim()) ? "待理解生成" : "待选择线索材料",
      }];
    }
    return [{
      id: "autonomous-topic-draft",
      title: autonomousTopic.trim() || "主题式自主监测预警",
      target: autonomousFocus.trim() || "围绕海关监管决策形成多个分析目标",
      requirement: "点击“生成任务清单”后，系统会根据主题和监管关注点生成真实待入队任务。",
      priority: 72,
      outputDir: config.outputs.delivery_dir,
      status: autonomousTopic.trim() ? "待生成任务" : "待填写主题引导",
    }];
  }, [allTaskMap, autonomousFocus, autonomousTopic, clueDirectoryPath, clueFiles.length, config.outputs.delivery_dir, manualAnalysis, manualCaseInput, manualFeatureText, operationMode, selectedRemoteItems, selectedTaskIds]);

  const canConfirmRealQueue = enqueueReadyTaskIds.length > 0 || (operationMode === "specified" && (Boolean(manualAnalysis?.item) || selectedRemoteItems.length > 0));

  const canGoWizardNext = useMemo(() => {
    if (wizardStep === "mode") return Boolean(operationMode);
    if (wizardStep === "source") {
      if (operationMode === "specified") {
        return Boolean(specifiedExcelFile || specifiedExcelPath.trim() || manualCaseInput.trim() || remotePreviewItems.length);
      }
      if (operationMode === "clue") {
        return Boolean(clueFiles.length || clueDirectoryPath.trim() || remotePreviewItems.length);
      }
      return Boolean(autonomousTopic.trim());
    }
    if (wizardStep === "tasks") return guidedDraftTasks.length > 0;
    if (wizardStep === "confirm") return canConfirmRealQueue;
    return false;
  }, [autonomousTopic, canConfirmRealQueue, clueDirectoryPath, clueFiles.length, guidedDraftTasks.length, manualCaseInput, operationMode, remotePreviewItems.length, specifiedExcelFile, specifiedExcelPath, wizardStep]);

  const goWizardPrevious = () => {
    setWizardStep((current) => {
      const currentIndex = wizardSteps.findIndex((step) => step.id === current);
      const nextIndex = Math.max(0, currentIndex - 1);
      return wizardSteps[nextIndex]?.id || "mode";
    });
  };

  const goWizardNext = () => {
    setWizardStep((current) => {
      const currentIndex = wizardSteps.findIndex((step) => step.id === current);
      const nextIndex = Math.min(wizardSteps.length - 1, currentIndex + 1);
      return wizardSteps[nextIndex]?.id || "execution";
    });
  };

  const handleGuidedConfirmQueue = () => {
    if (enqueueReadyTaskIds.length) {
      void enqueueTasks(enqueueReadyTaskIds);
      setWizardStep("execution");
      return;
    }
    if (operationMode === "specified" && selectedRemoteItems.length) {
      void importRemoteCases(selectedRemoteItems);
      setWizardStep("execution");
      return;
    }
    if (operationMode === "specified" && manualAnalysis?.item) {
      void ingestPayload();
      setWizardStep("execution");
      return;
    }
    showFlashNotice("本阶段仅完成前端草稿展示，尚未接入该模式的真实入队接口。", "info");
  };

  const renderGuidedStepRail = () => (
    <div className="shrink-0 border-b border-slate-200 bg-white/90 px-3 py-3 dark:border-slate-800 dark:bg-slate-950/80">
      <div className="grid gap-2 md:grid-cols-5">
        {wizardSteps.map((step, index) => {
          const active = step.id === wizardStep;
          const completed = index < activeWizardIndex;
          return (
            <button
              key={step.id}
              type="button"
              onClick={() => setWizardStep(step.id)}
              className={`min-w-0 rounded-lg border px-3 py-2 text-left transition ${active ? "border-cyan-500 bg-cyan-50 shadow-sm dark:border-cyan-700 dark:bg-cyan-950/40" : completed ? "border-emerald-200 bg-emerald-50/70 dark:border-emerald-900 dark:bg-emerald-950/20" : "border-slate-200 bg-white hover:border-cyan-200 hover:bg-cyan-50/50 dark:border-slate-800 dark:bg-slate-950 dark:hover:border-cyan-900 dark:hover:bg-cyan-950/20"}`}
            >
              <div className="flex items-center gap-2">
                <span className={`flex h-6 w-6 shrink-0 items-center justify-center rounded-full text-[11px] font-semibold ${active ? "bg-cyan-700 text-white" : completed ? "bg-emerald-600 text-white" : "bg-slate-100 text-slate-500 dark:bg-slate-800 dark:text-slate-300"}`}>{index + 1}</span>
                <span className="truncate text-xs font-semibold text-slate-900 dark:text-slate-100">{step.title}</span>
              </div>
              <div className="mt-1 truncate text-[10px] text-slate-500 dark:text-slate-400">{step.hint}</div>
            </button>
          );
        })}
      </div>
    </div>
  );

  const renderGuidedModeStep = () => (
    <div className="grid h-full min-h-[460px] gap-4 xl:grid-cols-[minmax(0,1fr)_320px]">
      <section className="flex min-h-0 flex-col rounded-lg border border-slate-200 bg-white p-5 dark:border-slate-800 dark:bg-gray-950">
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div>
            <div className="text-sm font-semibold text-slate-950 dark:text-slate-50">选择观天数雨作业模式</div>
            <div className="mt-1 text-xs leading-5 text-slate-500 dark:text-slate-400">工作台以监测预警任务为中心推进，每一步只处理当前环节。</div>
          </div>
          <Badge variant="outline">已接入队列</Badge>
        </div>
        <div className="mt-5 grid gap-3 lg:grid-cols-3">
          {operationModes.map((mode) => {
            const active = operationMode === mode.id;
            return (
              <button
                key={mode.id}
                type="button"
                onClick={() => setOperationMode(mode.id)}
                className={`min-h-[220px] rounded-lg border p-4 text-left transition ${active ? `${mode.tone} shadow-sm ring-2 ring-cyan-200 dark:ring-cyan-900/50` : "border-slate-200 bg-slate-50/70 hover:border-cyan-200 hover:bg-white dark:border-slate-800 dark:bg-slate-900/50 dark:hover:border-cyan-900 dark:hover:bg-slate-950"}`}
              >
                <div className="flex items-center justify-between gap-2">
                  <div className="text-base font-semibold">{mode.title}</div>
                  {active ? <CheckCircle2 className="h-4 w-4" /> : null}
                </div>
                <div className="mt-4 text-xs leading-6">{mode.detail}</div>
                <div className="mt-5 rounded-lg border border-white/70 bg-white/70 px-3 py-2 text-[11px] leading-5 text-slate-600 dark:border-slate-800 dark:bg-slate-950/50 dark:text-slate-300">
                  {mode.id === "specified" ? "支持 Excel 模板上传、手工解析、远端线索选择并进入队列。" : mode.id === "clue" ? "支持上传线索材料或服务器目录扫描，后端抽取文本并生成任务。" : "支持基于主题和数据源上下文生成待确认任务。"}
                </div>
              </button>
            );
          })}
        </div>
      </section>
      <aside className="rounded-lg border border-slate-200 bg-slate-50 p-4 dark:border-slate-800 dark:bg-slate-900/60">
        <div className="text-sm font-semibold text-slate-900 dark:text-slate-100">职责定位</div>
        <div className="mt-3 text-xs leading-6 text-slate-600 dark:text-slate-300">
          面向海关关员履行风险监测与预警职责，对进出口贸易业务数据和内部作业结果开展持续观察、线索生成、任务排队和规范报告输出。
        </div>
        <div className="mt-4 grid gap-2 text-[11px] text-slate-600 dark:text-slate-300">
          <span className="rounded-md border border-slate-200 bg-white px-3 py-2 dark:border-slate-800 dark:bg-slate-950">数据源上下文：{selectedDatabaseSourceLabels.length ? selectedDatabaseSourceLabels.join("、") : "沿用当前已选数据源"}</span>
          <span className="rounded-md border border-slate-200 bg-white px-3 py-2 dark:border-slate-800 dark:bg-slate-950">报告目录：{config.outputs.delivery_dir || "deliveries/case-finding"}</span>
          <span className="rounded-md border border-slate-200 bg-white px-3 py-2 dark:border-slate-800 dark:bg-slate-950">执行方式：{config.automation_mode === "review_first" ? "人工复核后入队" : "自动入队"}</span>
        </div>
      </aside>
    </div>
  );

  const renderGuidedSourceStep = () => (
    <div className="grid h-full min-h-[500px] gap-4 xl:grid-cols-[minmax(0,1fr)_360px]">
      <section className="min-h-0 overflow-y-auto rounded-lg border border-slate-200 bg-white p-5 dark:border-slate-800 dark:bg-gray-950">
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div>
            <div className="text-sm font-semibold text-slate-950 dark:text-slate-50">来源配置</div>
            <div className="mt-1 text-xs leading-5 text-slate-500 dark:text-slate-400">根据当前作业模式配置输入来源，生成后进入统一任务清单。</div>
          </div>
          <Badge variant="outline">{operationModes.find((mode) => mode.id === operationMode)?.title}</Badge>
        </div>

        {operationMode === "specified" ? (
          <div className="mt-5 grid gap-4 lg:grid-cols-2">
            <div className="rounded-lg border border-slate-200 bg-slate-50/80 p-4 dark:border-slate-800 dark:bg-slate-900/50">
              <div className="flex items-center gap-2 text-sm font-semibold text-slate-900 dark:text-slate-100">
                <FileText className="h-4 w-4 text-cyan-600" />
                Excel 固定模板导入
              </div>
              <div className="mt-3 grid gap-2 text-xs text-slate-600 dark:text-slate-300">
                {["任务名称", "分析目标", "具体要求", "优先级", "数据源/口径", "输出目录"].map((column) => (
                  <span key={column} className="rounded-md border border-slate-200 bg-white px-3 py-2 dark:border-slate-800 dark:bg-slate-950">{column}</span>
                ))}
              </div>
              <Button className="mt-4" variant="outline" onClick={importSpecifiedExcelTasks} disabled={(!specifiedExcelFile && !specifiedExcelPath.trim()) || isImportingExcelTasks}>
                {isImportingExcelTasks ? <Loader2 className="mr-2 h-4 w-4 animate-spin" /> : <Inbox className="mr-2 h-4 w-4" />}
                导入并生成任务
              </Button>
            </div>
            <div className="rounded-lg border border-slate-200 bg-white p-4 dark:border-slate-800 dark:bg-slate-950">
              <div className="flex items-center gap-2 text-sm font-semibold text-slate-900 dark:text-slate-100">
                <PenSquare className="h-4 w-4 text-cyan-600" />
                手工输入任务
              </div>
              <Textarea
                className="mt-3 min-h-[180px] text-xs leading-6"
                value={manualCaseInput}
                onChange={(event) => setManualCaseInput(event.target.value.slice(0, 10000))}
                placeholder="在当前页直接录入任务名称、分析目标、具体要求或线索原文。"
              />
              <div className="mt-3 flex flex-wrap gap-2">
                <Button size="sm" variant="outline" onClick={analyzeManualCase} disabled={!manualCaseInput.trim() || isAnalyzingManualCase}>
                  {isAnalyzingManualCase ? <Loader2 className="mr-2 h-3.5 w-3.5 animate-spin" /> : <Send className="mr-2 h-3.5 w-3.5" />}
                  解析任务
                </Button>
              </div>
            </div>
          </div>
        ) : null}

        {operationMode === "clue" ? (
          <div className="mt-5 grid gap-4 lg:grid-cols-2">
            <div className="rounded-lg border border-slate-200 bg-white p-4 dark:border-slate-800 dark:bg-slate-950">
              <Label className="text-xs">显式本地目录路径</Label>
              <Input className="mt-2 h-10 font-mono text-xs" value={clueDirectoryPath} onChange={(event) => setClueDirectoryPath(event.target.value)} placeholder="/Users/.../线索文档目录" />
              <div className="mt-3 rounded-md border border-amber-200 bg-amber-50 px-3 py-2 text-xs leading-5 text-amber-800 dark:border-amber-900 dark:bg-amber-950/30 dark:text-amber-200">
                服务器目录扫描会由后端读取服务可访问路径，并对 PDF、DOCX、DOC、TXT、MD 等材料抽取文本摘要。
              </div>
            </div>
            <div className="rounded-lg border border-slate-200 bg-slate-50/80 p-4 dark:border-slate-800 dark:bg-slate-900/50">
              <div className="text-sm font-semibold text-slate-900 dark:text-slate-100">来源列表读取</div>
              <div className="mt-3 text-xs leading-6 text-slate-600 dark:text-slate-300">现有远端连接器仍可用于读取线索列表，导入后会进入既有队列能力。</div>
              <Button className="mt-3" size="sm" variant="outline" onClick={handleCasePoolQuery} disabled={isPreviewingRemote || !activeFetchConnector}>
                {isPreviewingRemote ? <Loader2 className="mr-2 h-3.5 w-3.5 animate-spin" /> : <Search className="mr-2 h-3.5 w-3.5" />}
                读取来源列表
              </Button>
            </div>
          </div>
        ) : null}

        {operationMode === "autonomous" ? (
          <div className="mt-5 grid gap-4 lg:grid-cols-2">
            <div className="rounded-lg border border-slate-200 bg-white p-4 dark:border-slate-800 dark:bg-slate-950">
              <Label className="text-xs">主题式引导</Label>
              <Textarea className="mt-2 min-h-[180px] text-sm leading-6" value={autonomousTopic} onChange={(event) => setAutonomousTopic(event.target.value.slice(0, 2000))} placeholder="例如：围绕某类商品进口价格异常、重点国别原产地绕行、报关单查验结果异常等开展监测预警。" />
            </div>
            <div className="rounded-lg border border-slate-200 bg-white p-4 dark:border-slate-800 dark:bg-slate-950">
              <Label className="text-xs">监管关注点</Label>
              <Textarea className="mt-2 min-h-[180px] text-sm leading-6" value={autonomousFocus} onChange={(event) => setAutonomousFocus(event.target.value.slice(0, 1000))} />
            </div>
          </div>
        ) : null}
      </section>

      <aside className="rounded-lg border border-slate-200 bg-slate-50 p-4 dark:border-slate-800 dark:bg-slate-900/60">
        <div className="text-sm font-semibold text-slate-900 dark:text-slate-100">当前上下文</div>
        <div className="mt-3 space-y-2 text-xs leading-5 text-slate-600 dark:text-slate-300">
          <div className="rounded-md border border-slate-200 bg-white px-3 py-2 dark:border-slate-800 dark:bg-slate-950">已选业务数据源：{selectedDatabaseSourceLabels.length ? selectedDatabaseSourceLabels.join("、") : "暂未显式选择"}</div>
          <div className="rounded-md border border-slate-200 bg-white px-3 py-2 dark:border-slate-800 dark:bg-slate-950">远端线索：{remotePreviewItems.length} 条；已选 {selectedRemoteItems.length} 条</div>
          <div className="rounded-md border border-slate-200 bg-white px-3 py-2 dark:border-slate-800 dark:bg-slate-950">手工解析：{manualAnalysis?.item ? "已完成" : "未完成"}</div>
        </div>
      </aside>
    </div>
  );

  const renderGuidedTasksStep = () => (
    <div className="h-full min-h-[500px] rounded-lg border border-slate-200 bg-white p-5 dark:border-slate-800 dark:bg-gray-950">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <div className="text-sm font-semibold text-slate-950 dark:text-slate-50">待分析任务清单</div>
          <div className="mt-1 text-xs leading-5 text-slate-500 dark:text-slate-400">这里汇总当前模式下可形成的任务。草稿任务不会伪装为已入队。</div>
        </div>
        <Badge variant="outline">{guidedDraftTasks.length} 项</Badge>
      </div>
      <div className="mt-4 grid gap-3">
        {guidedDraftTasks.map((task) => (
          <div key={task.id} className="rounded-lg border border-slate-200 bg-slate-50/70 p-4 dark:border-slate-800 dark:bg-slate-900/50">
            <div className="flex flex-wrap items-start justify-between gap-3">
              <div className="min-w-0">
                <div className="truncate text-sm font-semibold text-slate-900 dark:text-slate-100" title={task.title}>{task.title}</div>
                <div className="mt-2 text-xs leading-6 text-slate-600 dark:text-slate-300">{task.requirement}</div>
              </div>
              <Badge variant="outline">{task.status}</Badge>
            </div>
            <div className="mt-3 flex flex-wrap gap-2 text-[11px] text-slate-500 dark:text-slate-400">
              <span className="rounded-full border border-slate-200 bg-white px-2.5 py-1 dark:border-slate-800 dark:bg-slate-950">目标：{task.target}</span>
              <span className="rounded-full border border-slate-200 bg-white px-2.5 py-1 dark:border-slate-800 dark:bg-slate-950">优先级 {task.priority}</span>
              <span className="max-w-full truncate rounded-full border border-slate-200 bg-white px-2.5 py-1 dark:border-slate-800 dark:bg-slate-950">输出：{task.outputDir}</span>
            </div>
          </div>
        ))}
      </div>
    </div>
  );

  const renderGuidedConfirmStep = () => (
    <div className="grid h-full min-h-[500px] gap-4 xl:grid-cols-[minmax(0,1fr)_360px]">
      <section className="rounded-lg border border-slate-200 bg-white p-5 dark:border-slate-800 dark:bg-gray-950">
        <div className="text-sm font-semibold text-slate-950 dark:text-slate-50">确认入队策略</div>
        <div className="mt-4 grid gap-3 md:grid-cols-2">
          <div className="rounded-lg border border-slate-200 bg-slate-50 px-4 py-3 dark:border-slate-800 dark:bg-slate-900/50">
            <div className="text-xs font-semibold text-slate-900 dark:text-slate-100">队列策略</div>
            <div className="mt-2 text-xs leading-6 text-slate-600 dark:text-slate-300">
              执行方式：{config.automation_mode === "review_first" ? "人工复核后入队" : config.automation_mode === "full_auto" ? "自动入队并导出" : "自动入队"}；并发 {config.queue.concurrency}。
            </div>
          </div>
          <div className="rounded-lg border border-slate-200 bg-slate-50 px-4 py-3 dark:border-slate-800 dark:bg-slate-900/50">
            <div className="text-xs font-semibold text-slate-900 dark:text-slate-100">报告交付</div>
            <div className="mt-2 text-xs leading-6 text-slate-600 dark:text-slate-300">
              格式：{config.outputs.report_formats.join(" / ")}；目录：{config.outputs.delivery_dir || "deliveries/case-finding"}。
            </div>
          </div>
          <div className="rounded-lg border border-slate-200 bg-slate-50 px-4 py-3 dark:border-slate-800 dark:bg-slate-900/50">
            <div className="text-xs font-semibold text-slate-900 dark:text-slate-100">数据源上下文</div>
            <div className="mt-2 text-xs leading-6 text-slate-600 dark:text-slate-300">
              {selectedDatabaseSourceLabels.length ? selectedDatabaseSourceLabels.join("、") : "沿用 HOME 当前配置；如字段不足，执行时需明确说明缺口。"}
            </div>
          </div>
          <div className="rounded-lg border border-slate-200 bg-slate-50 px-4 py-3 dark:border-slate-800 dark:bg-slate-900/50">
            <div className="text-xs font-semibold text-slate-900 dark:text-slate-100">真实入队状态</div>
            <div className="mt-2 text-xs leading-6 text-slate-600 dark:text-slate-300">
              {canConfirmRealQueue ? "当前存在可复用现有接口入队的任务。" : "当前模式仅有前端草稿，确认时不会伪造后端任务。"}
            </div>
          </div>
        </div>
      </section>
      <aside className="rounded-lg border border-slate-200 bg-slate-50 p-4 dark:border-slate-800 dark:bg-slate-900/60">
        <div className="text-sm font-semibold text-slate-900 dark:text-slate-100">入队前复核</div>
        <div className="mt-3 space-y-2 text-xs leading-5 text-slate-600 dark:text-slate-300">
          {guidedDraftTasks.map((task) => (
            <div key={`confirm-${task.id}`} className="rounded-md border border-slate-200 bg-white px-3 py-2 dark:border-slate-800 dark:bg-slate-950">
              <div className="font-medium text-slate-900 dark:text-slate-100">{task.title}</div>
              <div className="mt-1">{task.status}</div>
            </div>
          ))}
        </div>
      </aside>
    </div>
  );

  const renderGuidedExecutionStep = () => (
    <div className="grid h-full min-h-[500px] gap-4 xl:grid-cols-[minmax(0,1.2fr)_minmax(320px,0.8fr)]">
      <section className="min-h-0 overflow-y-auto rounded-lg border border-slate-200 bg-white p-5 dark:border-slate-800 dark:bg-gray-950">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <div className="text-sm font-semibold text-slate-950 dark:text-slate-50">执行队列</div>
            <div className="mt-1 text-xs leading-5 text-slate-500 dark:text-slate-400">复用现有队列进度和前台接管能力。</div>
          </div>
          <div className="flex flex-wrap gap-2">
            {TASK_STATUS_FILTER_OPTIONS.map((option) => (
              <button
                key={`guided-${option.value}`}
                type="button"
                onClick={() => setTaskStatusFilter(option.value)}
                className={`rounded-full border px-3 py-1.5 text-[11px] font-medium transition ${taskStatusFilter === option.value ? "border-cyan-700 bg-cyan-700 text-white" : "border-slate-200 bg-white text-slate-600 hover:bg-cyan-50 dark:border-slate-800 dark:bg-slate-950 dark:text-slate-300"}`}
              >
                {option.label} {taskStatusCounts[option.value] || 0}
              </button>
            ))}
          </div>
        </div>
        <div className="mt-4 rounded-lg border border-slate-200 px-3 py-3 dark:border-slate-800">
          <div className="flex items-center justify-between text-xs text-slate-500 dark:text-slate-400">
            <span>任务完成率</span>
            <span>{overview?.completion_rate || 0}%</span>
          </div>
          <Progress value={overview?.completion_rate || 0} className="mt-2 h-2" />
        </div>
        <div className="mt-4 space-y-2">
          {filteredMonitorTasks.length === 0 ? (
            <div className="rounded-lg border border-dashed border-slate-300 p-5 text-sm text-slate-500 dark:border-slate-700 dark:text-slate-400">当前筛选下暂无任务。</div>
          ) : filteredMonitorTasks.map((task) => {
            const isSelectable = String(task.status || "").toLowerCase() !== "running";
            const taskProgress = typeof task.progress === "number" ? Math.max(0, Math.min(100, task.progress)) : 0;
            const isRunningTask = String(task.status || "").toLowerCase() === "running";
            return (
              <div key={`guided-task-${task.id}`} ref={(node) => { taskCardRefs.current[task.id] = node; }} className={`rounded-lg border p-3 ${highlightedTaskId === task.id ? "border-cyan-400 bg-cyan-50/70 dark:border-cyan-700 dark:bg-cyan-950/25" : "border-slate-200 dark:border-slate-800"}`}>
                <div className="flex items-start gap-3">
                  <Checkbox checked={selectedTaskIds.includes(task.id)} disabled={!isSelectable || isEnqueueingTasks} onCheckedChange={(checked) => toggleTaskSelection(task.id, Boolean(checked))} />
                  <div className="min-w-0 flex-1">
                    <div className="flex flex-wrap items-start justify-between gap-2">
                      <div className="min-w-0">
                        <div className="truncate text-xs font-semibold text-slate-900 dark:text-slate-100" title={task.title}>{task.title}</div>
                        <div className="mt-1 truncate text-[11px] text-slate-500 dark:text-slate-400" title={task.case_title}>{task.case_title || "未关联任务标题"}</div>
                      </div>
                      <span className={`shrink-0 rounded-full border px-2 py-0.5 text-[10px] ${statusClass(task.status)}`}>{statusLabel(task.status)}</span>
                    </div>
                    <div className="mt-2 text-[11px] leading-5 text-slate-600 dark:text-slate-300">{task.progress_label || stripPrefilledSimilarityDirective(task.objective)}</div>
                    <Progress value={taskProgress} className="mt-2 h-1.5" />
                    {task.last_error ? <div className="mt-2 rounded-md border border-rose-200 bg-rose-50 px-2 py-1 text-[11px] text-rose-700 dark:border-rose-900 dark:bg-rose-950/30 dark:text-rose-300">异常：{task.last_error}</div> : null}
                    <div className="mt-3 flex flex-wrap gap-2">
                      {(onApplyManualCaseAnalysis || onOpenTaskInHome) ? (
                        <Button variant={isRunningTask ? "default" : "outline"} size="sm" className="h-7 px-2 text-[10px]" onClick={() => handoffTaskToHome(task, "button")}>
                          <PlayCircle className="mr-1.5 h-3.5 w-3.5" />
                          前台接管
                        </Button>
                      ) : null}
                    </div>
                  </div>
                </div>
              </div>
            );
          })}
        </div>
      </section>
      <aside className="min-h-0 overflow-y-auto rounded-lg border border-slate-200 bg-white p-5 dark:border-slate-800 dark:bg-gray-950">
        <div className="flex items-center justify-between gap-2">
          <div className="text-sm font-semibold text-slate-950 dark:text-slate-50">报告成果</div>
          <Badge variant="outline">已完成 {reportTasks.length}</Badge>
        </div>
        <div className="mt-4 space-y-2">
          {reportTasks.length === 0 ? (
            <div className="rounded-lg border border-dashed border-slate-300 p-4 text-sm text-slate-500 dark:border-slate-700 dark:text-slate-400">暂无已完成报告。</div>
          ) : reportTasks.map((task) => {
            const primaryArtifact = pickPrimaryReportArtifact(task);
            const reportFilePath = String(primaryArtifact?.display_path || primaryArtifact?.path || "").trim();
            const reportDirectoryPath = resolveTaskDirectoryPath(task);
            return (
              <div key={`guided-report-${task.id}`} className="rounded-lg border border-slate-200 p-3 dark:border-slate-800">
                <div className="text-xs font-semibold text-slate-900 dark:text-slate-100">{task.title}</div>
                <div className="mt-1 text-[11px] leading-5 text-slate-500 dark:text-slate-400">{task.result_summary || task.case_title || "报告已生成"}</div>
                <div className="mt-3 flex flex-wrap gap-2">
                  <Button size="sm" onClick={() => openTaskReportFile(task)} disabled={!reportFilePath}>
                    <Eye className="mr-2 h-3.5 w-3.5" />
                    打开报告
                  </Button>
                  <Button variant="outline" size="sm" onClick={() => openTaskReportDirectory(task)} disabled={!reportDirectoryPath}>
                    <ExternalLink className="mr-2 h-3.5 w-3.5" />
                    打开目录
                  </Button>
                </div>
              </div>
            );
          })}
        </div>
      </aside>
    </div>
  );

  const renderFocusedStepHeading = (title: string, description: string) => (
    <div className="mx-auto w-full max-w-5xl">
      <div className="text-xs font-medium text-cyan-700 dark:text-cyan-300">
        第 {activeWizardIndex + 1} 步 / {wizardSteps.length}
      </div>
      <h2 className="mt-2 text-2xl font-semibold text-slate-950 dark:text-slate-50">{title}</h2>
      <p className="mt-2 max-w-3xl text-sm leading-6 text-slate-500 dark:text-slate-400">{description}</p>
    </div>
  );

  const renderFocusedRemoteSource = () => (
    <section className="rounded-lg border border-slate-200 bg-white p-4 dark:border-slate-800 dark:bg-slate-950">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <div className="text-sm font-semibold text-slate-900 dark:text-slate-100">指定来源信息列表</div>
          <div className="mt-1 text-xs text-slate-500 dark:text-slate-400">
            复用现有远端连接器读取线索列表，勾选后进入任务清单。
          </div>
        </div>
        <Button size="sm" variant="outline" onClick={handleCasePoolQuery} disabled={isPreviewingRemote || !activeFetchConnector}>
          {isPreviewingRemote ? <Loader2 className="mr-2 h-3.5 w-3.5 animate-spin" /> : <Search className="mr-2 h-3.5 w-3.5" />}
          读取列表
        </Button>
      </div>
      <div className="mt-3 flex flex-col gap-2 sm:flex-row sm:items-center">
        <Input
          className="h-9 text-sm"
          value={String(activeFetchConnector?.request_params?.query || "")}
          onChange={(event) => activeFetchConnector ? setFetchConnectorRequestParam("query", event.target.value) : undefined}
          placeholder={activeFetchConnector ? "输入来源查询词" : "请先在作业设置中配置来源接口"}
          disabled={!activeFetchConnector}
        />
        <Button
          type="button"
          size="sm"
          variant="outline"
          onClick={() => toggleSelectAllRemoteCases(remotePreviewItems)}
          disabled={!remotePreviewItems.length}
        >
          {remotePreviewItems.length && remotePreviewItems.every((item) => selectedRemoteIds.includes(item.id)) ? "清空选择" : "全选列表"}
        </Button>
      </div>
      <div className="mt-4 max-h-[300px] space-y-2 overflow-y-auto pr-1">
        {remotePreviewItems.length === 0 ? (
          <div className="rounded-lg border border-dashed border-slate-300 px-4 py-5 text-sm text-slate-500 dark:border-slate-700 dark:text-slate-400">
            尚未读取来源列表。
          </div>
        ) : remotePreviewItems.map((item) => {
          const displayTitle = normalizeCaseTitleForDisplay(item.title);
          const isChecked = selectedRemoteIds.includes(item.id);
          return (
            <label key={`focused-remote-${item.id}`} className="flex cursor-pointer items-start gap-3 rounded-lg border border-slate-200 bg-slate-50 px-3 py-3 transition hover:border-cyan-300 hover:bg-white dark:border-slate-800 dark:bg-slate-900/60 dark:hover:border-cyan-800 dark:hover:bg-slate-950">
              <Checkbox checked={isChecked} onCheckedChange={(checked) => toggleRemoteSelection(item.id, Boolean(checked))} />
              <span className="min-w-0 flex-1">
                <span className="block truncate text-sm font-medium text-slate-900 dark:text-slate-100" title={displayTitle}>{displayTitle}</span>
                <span className="mt-1 line-clamp-2 block text-xs leading-5 text-slate-500 dark:text-slate-400">{item.summary || item.content || "暂无摘要"}</span>
              </span>
            </label>
          );
        })}
      </div>
      <div className="mt-3 text-xs text-slate-500 dark:text-slate-400">已勾选 {selectedRemoteIds.length} 条。</div>
    </section>
  );

  const renderFocusedModeStep = () => (
    <div className="flex min-h-full items-center justify-center px-4 py-8">
      <div className="w-full">
        {renderFocusedStepHeading("选择作业模式", "请选择本次观天数雨如何启动。这里不处理来源、不展示队列，只确定入口。")}
        <div className="mx-auto mt-8 grid w-full max-w-5xl gap-4 md:grid-cols-3">
          {operationModes.map((mode) => {
            const active = operationMode === mode.id;
            return (
              <button
                key={`focused-mode-${mode.id}`}
                type="button"
                onClick={() => setOperationMode(mode.id)}
                className={`min-h-[220px] rounded-lg border p-5 text-left transition focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-cyan-500 ${active ? "border-cyan-600 bg-cyan-50 shadow-sm dark:border-cyan-500 dark:bg-cyan-950/30" : "border-slate-200 bg-white hover:border-cyan-300 dark:border-slate-800 dark:bg-slate-950 dark:hover:border-cyan-800"}`}
              >
                <div className="flex items-center justify-between gap-3">
                  <span className="text-lg font-semibold text-slate-950 dark:text-slate-50">{mode.title}</span>
                  {active ? <CheckCircle2 className="h-5 w-5 text-cyan-700 dark:text-cyan-300" /> : null}
                </div>
                <p className="mt-5 text-sm leading-7 text-slate-600 dark:text-slate-300">{mode.detail}</p>
              </button>
            );
          })}
        </div>
      </div>
    </div>
  );

  const renderFocusedSourceStep = () => (
    <div className="mx-auto flex min-h-full w-full max-w-5xl flex-col justify-center px-4 py-8">
      {renderFocusedStepHeading(
        "配置来源",
        operationMode === "specified"
          ? "请选择指定分析任务的来源。Excel 模板、手工输入和已配置来源列表都会生成真实待入队任务。"
          : operationMode === "clue"
            ? "请上传线索材料，或使用高级入口扫描服务器可访问目录。系统会理解材料并生成真实待入队任务。"
            : "填写主题式引导和监管关注点，系统会据此生成多个真实待入队任务。"
      )}

      {operationMode === "specified" ? (
        <div className="mt-8 grid gap-4 lg:grid-cols-2">
          <section className="rounded-lg border border-slate-200 bg-white p-4 dark:border-slate-800 dark:bg-slate-950">
            <div className="flex items-center gap-2 text-sm font-semibold text-slate-900 dark:text-slate-100">
              <FileText className="h-4 w-4 text-cyan-600" />
              Excel 固定模板
            </div>
            <input
              ref={specifiedExcelInputRef}
              type="file"
              accept=".xlsx,.xls,.xlsm,.xlsb,.ods"
              className="hidden"
              onChange={(event) => {
                const file = event.target.files?.[0] || null;
                setSpecifiedExcelFile(file);
                if (file) setSpecifiedExcelPath("");
              }}
            />
            <button
              type="button"
              onClick={() => specifiedExcelInputRef.current?.click()}
              className="mt-4 flex min-h-[86px] w-full items-center justify-between gap-4 rounded-lg border border-dashed border-cyan-300 bg-cyan-50/50 px-4 py-3 text-left transition hover:bg-cyan-50 dark:border-cyan-900 dark:bg-cyan-950/20 dark:hover:bg-cyan-950/30"
            >
              <span className="min-w-0">
                <span className="block text-sm font-medium text-slate-900 dark:text-slate-100">
                  {specifiedExcelFile ? specifiedExcelFile.name : "选择 Excel 模板文件"}
                </span>
                <span className="mt-1 block text-xs leading-5 text-slate-500 dark:text-slate-400">
                  选择本机文件后会上传到当前工作区，后端按固定模板列解析。
                </span>
              </span>
              <Inbox className="h-5 w-5 shrink-0 text-cyan-700 dark:text-cyan-300" />
            </button>
            <details className="mt-3 rounded-md border border-slate-200 px-3 py-2 text-xs text-slate-500 dark:border-slate-800 dark:text-slate-400">
              <summary className="cursor-pointer text-slate-700 dark:text-slate-200">高级：服务器路径导入</summary>
              <Input
                className="mt-3 h-9 font-mono text-xs"
                value={specifiedExcelPath}
                onChange={(event) => {
                  setSpecifiedExcelPath(event.target.value);
                  if (event.target.value.trim()) setSpecifiedExcelFile(null);
                }}
                placeholder="/opt/.../观天数雨指定分析任务.xlsx"
              />
            </details>
            <div className="mt-4 grid gap-2">
              {["任务名称", "分析目标", "具体要求", "优先级", "数据源/口径", "输出目录"].map((column) => (
                <div key={`focused-column-${column}`} className="rounded-md border border-slate-200 bg-slate-50 px-3 py-2 text-sm text-slate-700 dark:border-slate-800 dark:bg-slate-900 dark:text-slate-200">{column}</div>
              ))}
            </div>
            <Button className="mt-4" variant="outline" onClick={importSpecifiedExcelTasks} disabled={(!specifiedExcelFile && !specifiedExcelPath.trim()) || isImportingExcelTasks}>
              {isImportingExcelTasks ? <Loader2 className="mr-2 h-4 w-4 animate-spin" /> : <Inbox className="mr-2 h-4 w-4" />}
              导入并生成任务
            </Button>
          </section>

          <section className="rounded-lg border border-slate-200 bg-white p-4 dark:border-slate-800 dark:bg-slate-950">
            <div className="flex items-center gap-2 text-sm font-semibold text-slate-900 dark:text-slate-100">
              <PenSquare className="h-4 w-4 text-cyan-600" />
              手工输入任务
            </div>
            <Textarea
              className="mt-4 min-h-[176px] text-sm leading-6"
              value={manualCaseInput}
              onChange={(event) => setManualCaseInput(event.target.value.slice(0, 10000))}
              placeholder={"任务名称：山东企业进口时间与金额分布\n分析目标：识别进口金额、时间节点和企业行为变化中的异常规律\n具体要求：按月度、企业、商品类别分析金额分布，找出异常峰值、低报风险和需进一步核查的企业。"}
            />
            <div className="mt-4 flex flex-wrap gap-2">
              <Button size="sm" variant="outline" onClick={analyzeManualCase} disabled={!manualCaseInput.trim() || isAnalyzingManualCase}>
                {isAnalyzingManualCase ? <Loader2 className="mr-2 h-3.5 w-3.5 animate-spin" /> : <Send className="mr-2 h-3.5 w-3.5" />}
                解析任务
              </Button>
            </div>
          </section>

          <div className="lg:col-span-2">{renderFocusedRemoteSource()}</div>
        </div>
      ) : null}

      {operationMode === "clue" ? (
        <div className="mt-8 grid gap-4 lg:grid-cols-2">
          <section className="rounded-lg border border-slate-200 bg-white p-4 dark:border-slate-800 dark:bg-slate-950">
            <Label className="text-sm font-semibold text-slate-900 dark:text-slate-100">上传线索材料</Label>
            <input
              ref={clueFilesInputRef}
              type="file"
              accept=".pdf,.docx,.doc,.txt,.md,.markdown"
              multiple
              className="hidden"
              onChange={(event) => setClueFiles(Array.from(event.target.files || []))}
            />
            <input
              ref={clueDirectoryInputRef}
              type="file"
              multiple
              className="hidden"
              {...{ webkitdirectory: "", directory: "" }}
              onChange={(event) => setClueFiles(Array.from(event.target.files || []))}
            />
            <div className="mt-3 rounded-lg border border-dashed border-cyan-300 bg-cyan-50/50 px-4 py-4 dark:border-cyan-900 dark:bg-cyan-950/20">
              <div className="text-sm font-medium text-slate-900 dark:text-slate-100">
                {clueFiles.length ? `已选择 ${clueFiles.length} 个文件` : "选择 PDF、DOCX、DOC、TXT、MD 线索材料"}
              </div>
              <div className="mt-2 max-h-24 overflow-y-auto text-xs leading-5 text-slate-500 dark:text-slate-400">
                {clueFiles.length ? clueFiles.slice(0, 8).map((file) => file.name).join("、") : "系统会上传材料、抽取文本摘要，并结合数据源字段知识生成监测预警目标。"}
              </div>
              <div className="mt-4 flex flex-wrap gap-2">
                <Button size="sm" type="button" onClick={() => clueFilesInputRef.current?.click()}>
                  选择文件
                </Button>
                <Button size="sm" variant="outline" type="button" onClick={() => clueDirectoryInputRef.current?.click()}>
                  选择文件夹
                </Button>
              </div>
            </div>
            <details className="mt-3 rounded-md border border-slate-200 px-3 py-2 text-xs text-slate-500 dark:border-slate-800 dark:text-slate-400">
              <summary className="cursor-pointer text-slate-700 dark:text-slate-200">高级：服务器目录扫描</summary>
              <Input
                className="mt-3 h-9 font-mono text-xs"
                value={clueDirectoryPath}
                onChange={(event) => {
                  setClueDirectoryPath(event.target.value);
                  if (event.target.value.trim()) setClueFiles([]);
                }}
                placeholder="/opt/.../线索文档目录"
              />
            </details>
            <Button className="mt-4" onClick={scanClueDirectoryTasks} disabled={(!clueDirectoryPath.trim() && clueFiles.length === 0) || isScanningClueDirectory}>
              {isScanningClueDirectory ? <Loader2 className="mr-2 h-4 w-4 animate-spin" /> : <Search className="mr-2 h-4 w-4" />}
              理解材料并生成任务
            </Button>
          </section>
          {renderFocusedRemoteSource()}
        </div>
      ) : null}

      {operationMode === "autonomous" ? (
        <div className="mt-8 grid gap-4 lg:grid-cols-2">
          <section className="rounded-lg border border-slate-200 bg-white p-4 dark:border-slate-800 dark:bg-slate-950">
            <Label className="text-sm font-semibold text-slate-900 dark:text-slate-100">主题式引导</Label>
            <Textarea
              className="mt-3 min-h-[240px] text-sm leading-7"
              value={autonomousTopic}
              onChange={(event) => setAutonomousTopic(event.target.value.slice(0, 2000))}
              placeholder="例如：围绕某类商品进口价格异常、重点国别原产地绕行、报关单查验结果异常等开展监测预警。"
            />
          </section>
          <section className="rounded-lg border border-slate-200 bg-white p-4 dark:border-slate-800 dark:bg-slate-950">
            <Label className="text-sm font-semibold text-slate-900 dark:text-slate-100">监管关注点</Label>
            <Textarea
              className="mt-3 min-h-[240px] text-sm leading-7"
              value={autonomousFocus}
              onChange={(event) => setAutonomousFocus(event.target.value.slice(0, 1000))}
              placeholder="例如：国家利益、产业安全、税收风险、贸易管制、异常主体、异常口岸或异常商品。"
            />
            <Button className="mt-4" onClick={generateAutonomousMonitoringTasks} disabled={!autonomousTopic.trim() || isGeneratingAutonomousTasks}>
              {isGeneratingAutonomousTasks ? <Loader2 className="mr-2 h-4 w-4 animate-spin" /> : <Workflow className="mr-2 h-4 w-4" />}
              生成任务清单
            </Button>
          </section>
        </div>
      ) : null}
    </div>
  );

  const renderFocusedTasksStep = () => (
    <div className="mx-auto flex min-h-full w-full max-w-5xl flex-col justify-center px-4 py-8">
      {renderFocusedStepHeading("生成任务清单", "核对本次待分析任务。这里仅展示任务、目标、要求、优先级和输出目录。")}
      <div className="mt-8 space-y-3">
        {guidedDraftTasks.length === 0 ? (
          <section className="rounded-lg border border-dashed border-slate-300 bg-white px-5 py-8 text-center dark:border-slate-700 dark:bg-slate-950">
            <div className="text-base font-semibold text-slate-950 dark:text-slate-50">尚未生成任务</div>
            <div className="mx-auto mt-3 max-w-2xl text-sm leading-7 text-slate-500 dark:text-slate-400">
              {operationMode === "specified"
                ? "请返回来源配置，导入 Excel 模板、提交手工任务，或读取并勾选来源列表。"
                : operationMode === "clue"
                  ? "请返回来源配置，上传线索材料或执行服务器目录扫描。"
                  : "请返回来源配置，填写主题式引导后生成任务清单。"}
            </div>
            <Button className="mt-5" variant="outline" onClick={() => setWizardStep("source")}>
              <ChevronLeft className="mr-2 h-4 w-4" />
              返回来源配置
            </Button>
          </section>
        ) : guidedDraftTasks.map((task, index) => (
          <section key={`focused-task-${task.id}`} className="rounded-lg border border-slate-200 bg-white p-4 transition hover:border-cyan-200 dark:border-slate-800 dark:bg-slate-950 dark:hover:border-cyan-900">
            <div className="flex items-start gap-3">
              <div className="flex h-8 w-8 shrink-0 items-center justify-center rounded-full border border-cyan-200 bg-cyan-50 text-xs font-semibold text-cyan-800 dark:border-cyan-900 dark:bg-cyan-950/40 dark:text-cyan-200">
                {index + 1}
              </div>
              <div className="min-w-0 flex-1">
                <div className="flex flex-wrap items-start justify-between gap-2">
                  <div className="min-w-0 flex-1 truncate text-base font-semibold text-slate-950 dark:text-slate-50" title={task.title}>{task.title}</div>
                  <Badge variant="outline" className="shrink-0">{task.status}</Badge>
                </div>
                <div className="mt-3 max-h-[84px] overflow-hidden text-sm leading-7 text-slate-600 dark:text-slate-300" title={task.requirement}>{task.requirement}</div>
              </div>
            </div>
            <div className="mt-4 grid gap-2 text-xs text-slate-500 dark:text-slate-400 md:grid-cols-[minmax(0,1.4fr)_120px_minmax(0,1fr)]">
              <div className="min-w-0 rounded-md border border-slate-200 px-3 py-2 dark:border-slate-800">
                <span className="text-slate-400 dark:text-slate-500">目标：</span>
                <span className="break-words text-slate-700 dark:text-slate-200">{task.target}</span>
              </div>
              <div className="rounded-md border border-slate-200 px-3 py-2 dark:border-slate-800">
                <span className="text-slate-400 dark:text-slate-500">优先级：</span>
                <span className="font-semibold text-slate-700 dark:text-slate-200">{task.priority}</span>
              </div>
              <div className="min-w-0 rounded-md border border-slate-200 px-3 py-2 dark:border-slate-800">
                <span className="text-slate-400 dark:text-slate-500">输出：</span>
                <span className="break-words font-mono text-[11px] text-slate-700 dark:text-slate-200">{task.outputDir}</span>
              </div>
            </div>
          </section>
        ))}
      </div>
    </div>
  );

  const renderFocusedConfirmStep = () => (
    <div className="mx-auto flex min-h-full w-full max-w-5xl flex-col justify-center px-4 py-8">
      {renderFocusedStepHeading("确认入队", "最后复核数据源上下文、报告格式、保存目录和队列策略。点击底部确认后才会尝试复用现有入队接口。")}
      <div className="mt-8 grid gap-4 md:grid-cols-2">
        <section className="rounded-lg border border-slate-200 bg-white p-4 dark:border-slate-800 dark:bg-slate-950">
          <div className="text-sm font-semibold text-slate-900 dark:text-slate-100">数据源上下文</div>
          <div className="mt-3 text-sm leading-7 text-slate-600 dark:text-slate-300">
            {selectedDatabaseSourceLabels.length ? selectedDatabaseSourceLabels.join("、") : "沿用当前已选数据源；执行时需在报告中说明字段和口径缺口。"}
          </div>
        </section>
        <section className="rounded-lg border border-slate-200 bg-white p-4 dark:border-slate-800 dark:bg-slate-950">
          <div className="text-sm font-semibold text-slate-900 dark:text-slate-100">报告交付</div>
          <div className="mt-3 text-sm leading-7 text-slate-600 dark:text-slate-300">
            格式：{config.outputs.report_formats.join(" / ")}；保存目录：{config.outputs.report_root_dir || config.outputs.delivery_dir || "deliveries/case-finding"}。
            <br />
            子目录：{config.outputs.subfolder_template || "{date}/{mode}"}；文件名：{config.outputs.filename_template || "{date}_{task_index}_{task_name}"}。
          </div>
        </section>
        <section className="rounded-lg border border-slate-200 bg-white p-4 dark:border-slate-800 dark:bg-slate-950">
          <div className="text-sm font-semibold text-slate-900 dark:text-slate-100">队列策略</div>
          <div className="mt-3 text-sm leading-7 text-slate-600 dark:text-slate-300">
            {config.automation_mode === "review_first" ? "人工复核后入队" : config.automation_mode === "full_auto" ? "自动入队并导出" : "自动入队"}；逐个执行；任务间隔 {config.queue.task_interval_seconds ?? 0} 秒。
            <br />
            环境检查：{config.queue.environment_check_required ? "开启" : "关闭"}；失败后：{config.queue.continue_on_failure ? "继续下一任务" : "暂停后续任务"}。
          </div>
        </section>
        <section className="rounded-lg border border-slate-200 bg-white p-4 dark:border-slate-800 dark:bg-slate-950">
          <div className="text-sm font-semibold text-slate-900 dark:text-slate-100">入队能力</div>
          <div className="mt-3 text-sm leading-7 text-slate-600 dark:text-slate-300">
            {canConfirmRealQueue ? "当前存在可复用现有接口入队的任务。" : "当前仅有前端草稿，确认时不会伪造后端任务。"}
          </div>
        </section>
      </div>
    </div>
  );

  const renderFocusedExecutionStep = () => (
    <div className="mx-auto flex min-h-full w-full max-w-6xl flex-col px-4 py-8">
      {renderFocusedStepHeading("执行与报告", "查看现有队列进度和已生成报告。本步只显示执行相关内容。")}
      <div className="mt-8 grid min-h-0 gap-4 xl:grid-cols-[minmax(0,1.2fr)_minmax(320px,0.8fr)]">
        <section className="rounded-lg border border-slate-200 bg-white p-4 dark:border-slate-800 dark:bg-slate-950">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <div>
              <div className="text-sm font-semibold text-slate-900 dark:text-slate-100">任务队列</div>
              <div className="mt-1 text-xs text-slate-500 dark:text-slate-400">勾选任务后可入队、暂停或删除；运行中的任务只允许查看。</div>
            </div>
            <Badge variant="outline">已选 {selectedTaskIds.length}</Badge>
          </div>
          <Progress value={overview?.completion_rate || 0} className="mt-4 h-2" />
          <div className="mt-4 flex flex-wrap items-center gap-2">
            {TASK_STATUS_FILTER_OPTIONS.map((option) => (
              <button
                key={`focused-task-filter-${option.value}`}
                type="button"
                onClick={() => setTaskStatusFilter(option.value)}
                className={`rounded-full border px-3 py-1.5 text-[11px] font-medium transition ${taskStatusFilter === option.value ? "border-cyan-700 bg-cyan-700 text-white" : "border-slate-200 bg-white text-slate-600 hover:bg-cyan-50 dark:border-slate-800 dark:bg-slate-950 dark:text-slate-300"}`}
              >
                {option.label} {taskStatusCounts[option.value] || 0}
              </button>
            ))}
          </div>
          <div className="mt-3 flex flex-wrap gap-2">
            <Button size="sm" variant="outline" onClick={toggleSelectAllQueueTasks} disabled={!manageableQueueTasks.length || isEnqueueingTasks || isDeletingTasks || isPausingTasks}>
              {manageableQueueTasks.length && manageableQueueTasks.every((task) => selectedTaskIds.includes(task.id)) ? "清空选择" : "选择当前页"}
            </Button>
            <Button size="sm" onClick={() => void enqueueTasks(enqueueReadyTaskIds)} disabled={!enqueueReadyTaskIds.length || isEnqueueingTasks || isPausingTasks}>
              {isEnqueueingTasks ? <Loader2 className="mr-2 h-3.5 w-3.5 animate-spin" /> : <ListChecks className="mr-2 h-3.5 w-3.5" />}
              入队 {enqueueReadyTaskIds.length || ""}
            </Button>
            <Button size="sm" variant="outline" onClick={() => void pauseTasks(pausableTaskIds)} disabled={!pausableTaskIds.length || isPausingTasks || isEnqueueingTasks}>
              {isPausingTasks ? <Loader2 className="mr-2 h-3.5 w-3.5 animate-spin" /> : <PauseCircle className="mr-2 h-3.5 w-3.5" />}
              暂停 {pausableTaskIds.length || ""}
            </Button>
            <Button size="sm" variant="outline" onClick={() => void deleteTasks(deletableTaskIds)} disabled={!deletableTaskIds.length || isDeletingTasks || isEnqueueingTasks || isPausingTasks}>
              {isDeletingTasks ? <Loader2 className="mr-2 h-3.5 w-3.5 animate-spin" /> : <Trash2 className="mr-2 h-3.5 w-3.5" />}
              删除 {deletableTaskIds.length || ""}
            </Button>
          </div>
          <div className="mt-4 max-h-[480px] space-y-2 overflow-y-auto pr-1">
            {filteredMonitorTasks.length === 0 ? (
              <div className="rounded-lg border border-dashed border-slate-300 px-4 py-5 text-sm text-slate-500 dark:border-slate-700 dark:text-slate-400">当前暂无队列任务。</div>
            ) : filteredMonitorTasks.map((task) => {
              const taskProgress = typeof task.progress === "number" ? Math.max(0, Math.min(100, task.progress)) : 0;
              const isRunningTask = String(task.status || "").toLowerCase() === "running";
              const isSelectable = !isRunningTask;
              return (
                <div key={`focused-queue-${task.id}`} className="rounded-lg border border-slate-200 p-3 dark:border-slate-800">
                  <div className="flex items-start gap-3">
                    <Checkbox checked={selectedTaskIds.includes(task.id)} disabled={!isSelectable || isEnqueueingTasks || isPausingTasks || isDeletingTasks} onCheckedChange={(checked) => toggleTaskSelection(task.id, Boolean(checked))} />
                    <div className="min-w-0 flex-1">
                      <div className="truncate text-sm font-semibold text-slate-900 dark:text-slate-100" title={task.title}>{task.title}</div>
                      <div className="mt-1 max-h-[40px] overflow-hidden text-xs leading-5 text-slate-500 dark:text-slate-400">{task.progress_label || stripPrefilledSimilarityDirective(task.objective)}</div>
                    </div>
                    <span className={`rounded-full border px-2 py-0.5 text-[10px] ${statusClass(task.status)}`}>{statusLabel(task.status)}</span>
                  </div>
                  <Progress value={taskProgress} className="mt-3 h-1.5" />
                  {(onApplyManualCaseAnalysis || onOpenTaskInHome) ? (
                    <Button variant={isRunningTask ? "default" : "outline"} size="sm" className="mt-3 h-8" onClick={() => handoffTaskToHome(task, "button")}>
                      <PlayCircle className="mr-2 h-3.5 w-3.5" />
                      前台接管
                    </Button>
                  ) : null}
                </div>
              );
            })}
          </div>
        </section>

        <section className="rounded-lg border border-slate-200 bg-white p-4 dark:border-slate-800 dark:bg-slate-950">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <div className="text-sm font-semibold text-slate-900 dark:text-slate-100">报告成果</div>
            <Badge variant="outline">{reportTasks.length} 份</Badge>
          </div>
          <div className="mt-4 max-h-[520px] space-y-2 overflow-y-auto pr-1">
            {reportTasks.length === 0 ? (
              <div className="rounded-lg border border-dashed border-slate-300 px-4 py-5 text-sm text-slate-500 dark:border-slate-700 dark:text-slate-400">暂无已完成报告。</div>
            ) : reportTasks.map((task) => {
              const primaryArtifact = pickPrimaryReportArtifact(task);
              const reportFilePath = String(primaryArtifact?.display_path || primaryArtifact?.path || "").trim();
              const reportDirectoryPath = resolveTaskDirectoryPath(task);
              return (
                <div key={`focused-report-${task.id}`} className="rounded-lg border border-slate-200 p-3 dark:border-slate-800">
                  <div className="text-sm font-semibold text-slate-900 dark:text-slate-100">{task.title}</div>
                  <div className="mt-1 text-xs leading-5 text-slate-500 dark:text-slate-400">{task.result_summary || task.case_title || "报告已生成"}</div>
                  <div className="mt-3 flex flex-wrap gap-2">
                    <Button size="sm" onClick={() => openTaskReportFile(task)} disabled={!reportFilePath}>
                      <Eye className="mr-2 h-3.5 w-3.5" />
                      打开报告
                    </Button>
                    <Button variant="outline" size="sm" onClick={() => openTaskReportDirectory(task)} disabled={!reportDirectoryPath}>
                      <ExternalLink className="mr-2 h-3.5 w-3.5" />
                      打开目录
                    </Button>
                  </div>
                </div>
              );
            })}
          </div>
        </section>
      </div>
    </div>
  );

  const renderGuidedWorkbenchContent = () => {
    if (wizardStep === "mode") return renderFocusedModeStep();
    if (wizardStep === "source") return renderFocusedSourceStep();
    if (wizardStep === "tasks") return renderFocusedTasksStep();
    if (wizardStep === "confirm") return renderFocusedConfirmStep();
    return renderFocusedExecutionStep();
  };

  const renderGuidedWorkbench = () => (
    <div className="flex min-h-0 flex-1 flex-col overflow-hidden bg-slate-50 dark:bg-slate-950">
      <div className="min-h-0 flex-1 overflow-y-auto">
        {renderGuidedWorkbenchContent()}
      </div>
      <div className="shrink-0 border-t border-slate-200 bg-white px-5 py-4 dark:border-slate-800 dark:bg-slate-950">
        <div className="mx-auto flex w-full max-w-6xl items-center justify-between gap-3">
          <Button variant="outline" onClick={goWizardPrevious} disabled={activeWizardIndex <= 0}>
            <ChevronLeft className="mr-2 h-4 w-4" />
            上一步
          </Button>
          {wizardStep === "confirm" ? (
            <Button onClick={handleGuidedConfirmQueue} disabled={isImportingRemoteCases || isIngesting || isEnqueueingTasks}>
              {(isImportingRemoteCases || isIngesting || isEnqueueingTasks) ? <Loader2 className="mr-2 h-4 w-4 animate-spin" /> : <ListChecks className="mr-2 h-4 w-4" />}
              确认入队
            </Button>
          ) : wizardStep === "execution" ? (
            <Button disabled>
              已到最后一步
            </Button>
          ) : (
            <Button onClick={goWizardNext} disabled={!canGoWizardNext}>
              下一步
              <ChevronRight className="ml-2 h-4 w-4" />
            </Button>
          )}
        </div>
      </div>
    </div>
  );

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

  const [railCollapsed, setRailCollapsed] = useState(false);

  const renderLeftRail = () => {
    const steps: Array<{ id: WorkflowStepId; label: string; icon: typeof Search; enabled: boolean; accent: string }> = [
      { id: "source", label: "查案", icon: Search, enabled: true, accent: "amber" },
      { id: "screening", label: "筛案", icon: Filter, enabled: canGoScreening, accent: "cyan" },
      { id: "ingest", label: "识案", icon: Workflow, enabled: canGoIngest, accent: "emerald" },
      { id: "analysis", label: "找案", icon: ListChecks, enabled: true, accent: "rose" },
    ];
    const activeClassByAccent: Record<string, string> = {
      amber: "bg-amber-100 text-amber-900 dark:bg-amber-900/40 dark:text-amber-100",
      cyan: "bg-cyan-100 text-cyan-900 dark:bg-cyan-900/40 dark:text-cyan-100",
      emerald: "bg-emerald-100 text-emerald-900 dark:bg-emerald-900/40 dark:text-emerald-100",
      rose: "bg-rose-100 text-rose-900 dark:bg-rose-900/40 dark:text-rose-100",
    };
    const railWidth = railCollapsed ? "w-14" : "w-[208px]";
    const justifyCls = railCollapsed ? "justify-center" : "justify-start";
    return (
      <aside className={`${railWidth} flex shrink-0 flex-col border-r border-slate-200 bg-white/95 backdrop-blur transition-[width] duration-200 dark:border-slate-800 dark:bg-slate-950/80`}>
        <div className="flex items-center justify-between gap-2 border-b border-slate-200 px-2 py-2 dark:border-slate-800">
          {!railCollapsed ? (
            <span className="text-[10px] font-semibold uppercase tracking-[0.14em] text-slate-500 dark:text-slate-400">导航</span>
          ) : null}
          <Button variant="ghost" size="sm" className="ml-auto h-7 w-7 p-0" onClick={() => setRailCollapsed((v) => !v)} title={railCollapsed ? "展开导航" : "收起导航"}>
            {railCollapsed ? <ChevronRight className="h-4 w-4" /> : <ChevronLeft className="h-4 w-4" />}
          </Button>
        </div>
        <nav className="flex-1 space-y-1 overflow-y-auto px-1.5 py-2">
          {steps.map((step) => {
            const Icon = step.icon;
            const active = workflowStep === step.id;
            const baseCls = active
              ? `${activeClassByAccent[step.accent]} font-semibold shadow-sm`
              : step.enabled
              ? "text-slate-700 hover:bg-slate-100 dark:text-slate-200 dark:hover:bg-slate-800/60"
              : "cursor-not-allowed text-slate-400 opacity-60 dark:text-slate-600";
            return (
              <button
                key={step.id}
                type="button"
                disabled={!step.enabled}
                onClick={() => { if (step.enabled) setWorkflowStep(step.id); }}
                className={`flex w-full items-center gap-2 rounded-lg px-2.5 py-2 text-left text-xs transition ${baseCls}`}
                title={railCollapsed ? step.label : undefined}
              >
                <Icon className="h-4 w-4 shrink-0" />
                {!railCollapsed ? <span className="truncate">{step.label}</span> : null}
              </button>
            );
          })}
        </nav>
        {!railCollapsed ? (
          <div className="space-y-1 border-t border-slate-200 px-2 py-2 dark:border-slate-800">
            <div className="px-1 text-[10px] font-medium uppercase tracking-[0.14em] text-slate-500 dark:text-slate-400">概览</div>
            <div className="grid grid-cols-2 gap-1.5">
              <div className="rounded-lg border border-slate-200 bg-slate-50/80 px-2 py-1.5 text-[10px] dark:border-slate-800 dark:bg-slate-900/60">
                <div className="text-slate-500 dark:text-slate-400">本地案件</div>
                <div className="mt-0.5 text-sm font-semibold text-slate-900 dark:text-slate-50">{overview?.items || 0}</div>
              </div>
              <div className="rounded-lg border border-slate-200 bg-slate-50/80 px-2 py-1.5 text-[10px] dark:border-slate-800 dark:bg-slate-900/60">
                <div className="text-slate-500 dark:text-slate-400">队列</div>
                <div className="mt-0.5 text-sm font-semibold text-slate-900 dark:text-slate-50">{monitorTasks.length}</div>
              </div>
            </div>
          </div>
        ) : null}
        <div className="space-y-1 border-t border-slate-200 p-1.5 dark:border-slate-800">
          <Button variant="ghost" size="sm" className={`h-8 w-full ${justifyCls} text-xs`} onClick={() => void refreshOverview()} disabled={isLoading} title="刷新">
            {isLoading ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <RefreshCw className="h-3.5 w-3.5" />}
            {!railCollapsed ? <span className="ml-2">刷新</span> : null}
          </Button>
          <Button variant="ghost" size="sm" className={`h-8 w-full ${justifyCls} text-xs`} onClick={() => openActionSettings()} title="作业设置">
            <Settings2 className="h-3.5 w-3.5" />
            {!railCollapsed ? <span className="ml-2">作业设置</span> : null}
          </Button>
          <Button variant="ghost" size="sm" className={`h-8 w-full ${justifyCls} text-xs`} onClick={() => openActionSettings({ createNew: true })} title="新建作业">
            <Plus className="h-3.5 w-3.5" />
            {!railCollapsed ? <span className="ml-2">新建作业</span> : null}
          </Button>
          <Button size="sm" className={`h-8 w-full ${justifyCls} text-xs`} onClick={() => saveConfig()} disabled={isSaving} title="保存当前作业">
            <Save className="h-3.5 w-3.5" />
            {!railCollapsed ? <span className="ml-2">保存</span> : null}
          </Button>
        </div>
      </aside>
    );
  };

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
    const stageLabel = { source: "查案", screening: "筛案", ingest: "识案", analysis: "找案" } as const;
    const stageSummaryText = { source: sourceSummary, screening: screeningSummary, ingest: ingestSummary, analysis: analysisSummary } as const;

    const renderSourceActions = () => (
      <>
        <Button type="button" size="sm" variant="outline" className={`${compactButtonClass} ${availableButtonClass}`} onClick={handleCasePoolQuery}>
          {isPreviewingRemote ? <Loader2 className="mr-1.5 h-3.5 w-3.5 animate-spin" /> : <Search className="mr-1.5 h-3.5 w-3.5" />}
          案池查询
        </Button>
        <Button type="button" size="sm" variant="outline" className={`${compactButtonClass} ${availableButtonClass}`} onClick={handleOpenManualEntry}>
          <PenSquare className="mr-1.5 h-3.5 w-3.5" />
          人工录入
        </Button>
        <Button type="button" size="sm" variant="outline" className={`${compactButtonClass} ${manualAnalyzeReady ? availableButtonClass : mutedButtonClass} ${!manualAnalyzeReady ? disabledButtonClass : ""}`} onClick={analyzeManualCase} disabled={!manualAnalyzeReady}>
          {isAnalyzingManualCase ? <Loader2 className="mr-1.5 h-3.5 w-3.5 animate-spin" /> : <Send className="mr-1.5 h-3.5 w-3.5" />}
          解析
        </Button>
      </>
    );
    const renderScreeningActions = () => (
      <>
        <Button type="button" size="sm" variant="outline" className={`${compactButtonClass} ${availableButtonClass}`} onClick={() => setWorkflowStep("screening")}>筛选</Button>
        {sourceMode === "remote" ? (
          <Button type="button" size="sm" variant="outline" className={`${compactButtonClass} ${selectedRemoteItems.length && !isImportingRemoteCases ? availableButtonClass : mutedButtonClass} ${!selectedRemoteItems.length || isImportingRemoteCases ? disabledButtonClass : ""}`} onClick={handleBatchGeneratePlans} disabled={!selectedRemoteItems.length || isImportingRemoteCases}>
            {isImportingRemoteCases ? <Loader2 className="mr-1.5 h-3.5 w-3.5 animate-spin" /> : <Workflow className="mr-1.5 h-3.5 w-3.5" />}
            批量生成方案
          </Button>
        ) : (
          <Button type="button" size="sm" variant="outline" className={`${compactButtonClass} ${canGoIngest ? availableButtonClass : mutedButtonClass} ${!canGoIngest ? disabledButtonClass : ""}`} onClick={handleMoveToPlanDesign} disabled={!canGoIngest}>
            进入制定方案
          </Button>
        )}
      </>
    );
    const renderIngestActions = () => (
      <>
        {sourceMode === "remote" && activePlanRemoteItem ? (
          <Button type="button" size="sm" variant="outline" className={`${compactButtonClass} ${availableButtonClass}`} onClick={() => openPromptPreview({ kind: "remote", item: activePlanRemoteItem, targetKey: activeRemotePlanTargetKey })}>
            <CircleHelp className="mr-1.5 h-3.5 w-3.5" />
            预览 Prompt
          </Button>
        ) : null}
        {sourceMode === "remote" && !isBatchPlanMode && activePlanRemoteItem ? (
          <Button type="button" size="sm" variant="outline" className={`${compactButtonClass} ${availableButtonClass}`} onClick={() => resetAnalysisPromptDraft(activeRemotePlanTargetKey)}>
            <RefreshCw className="mr-1.5 h-3.5 w-3.5" />
            还原默认
          </Button>
        ) : null}
        <Button type="button" size="sm" variant="outline" className={`${compactButtonClass} ${ingestReady ? availableButtonClass : mutedButtonClass} ${!ingestReady ? disabledButtonClass : ""}`} onClick={() => { if (sourceMode === "remote") { void importRemoteCases(selectedRemoteItems); return; } void ingestPayload(); }} disabled={!ingestReady}>
          {(isImportingRemoteCases || isIngesting) ? <Loader2 className="mr-1.5 h-3.5 w-3.5 animate-spin" /> : <Inbox className="mr-1.5 h-3.5 w-3.5" />}
          {sourceMode === "remote" ? "全部推入队列" : "推入队列"}
        </Button>
      </>
    );
    const renderAnalysisActions = () => (
      <>
        <Button type="button" size="sm" variant="outline" className={`${compactButtonClass} ${selectAllReady ? availableButtonClass : mutedButtonClass} ${!selectAllReady ? disabledButtonClass : ""}`} onClick={toggleSelectAllQueueTasks} disabled={!selectAllReady}>
          {selectedTaskIds.length === queueSelectableTasks.length && queueSelectableTasks.length ? "清空" : "全选"}
        </Button>
        <Button type="button" size="sm" variant="outline" className={`${compactButtonClass} ${enqueueReady ? availableButtonClass : mutedButtonClass} ${!enqueueReady ? disabledButtonClass : ""}`} onClick={() => void enqueueTasks(enqueueReadyTaskIds)} disabled={!enqueueReady}>
          {isEnqueueingTasks ? <Loader2 className="mr-1.5 h-3.5 w-3.5 animate-spin" /> : <ListChecks className="mr-1.5 h-3.5 w-3.5" />}
          执行队列分析
        </Button>
        <Button type="button" size="sm" variant="outline" className={`${compactButtonClass} ${deleteReady ? availableButtonClass : mutedButtonClass} ${!deleteReady ? disabledButtonClass : ""}`} onClick={() => void deleteTasks(deletableTaskIds)} disabled={!deleteReady}>
          {isDeletingTasks ? <Loader2 className="mr-1.5 h-3.5 w-3.5 animate-spin" /> : <Trash2 className="mr-1.5 h-3.5 w-3.5" />}
          删除
        </Button>
        <Button type="button" size="sm" variant="outline" className={`${compactButtonClass} ${clearCompletedReady ? availableButtonClass : mutedButtonClass} ${!clearCompletedReady ? disabledButtonClass : ""}`} onClick={() => void clearCompletedTasks()} disabled={!clearCompletedReady}>
          {isClearingCompletedTasks ? <Loader2 className="mr-1.5 h-3.5 w-3.5 animate-spin" /> : <Trash2 className="mr-1.5 h-3.5 w-3.5" />}
          清空已完成
        </Button>
      </>
    );

    const stageActions: Record<WorkflowStepId, () => JSX.Element> = {
      source: renderSourceActions,
      screening: renderScreeningActions,
      ingest: renderIngestActions,
      analysis: renderAnalysisActions,
    };

    return (
      <div className="flex flex-wrap items-center gap-2">
        <span className={stageBadgeClass[workflowStep]}>{stageLabel[workflowStep]}</span>
        <span className="min-w-0 flex-1 truncate text-[11px] leading-4 text-slate-600 dark:text-slate-300" title={stageSummaryText[workflowStep]}>
          {stageSummaryText[workflowStep]}
        </span>
        <div className="flex flex-wrap items-center gap-1.5">{stageActions[workflowStep]()}</div>
      </div>
    );
  };

  return (
    <div className="flex h-full min-h-0 flex-row overflow-hidden">
      {flashNotice ? (
        <div className="pointer-events-none fixed right-6 top-6 z-[90] animate-in fade-in slide-in-from-top-2 duration-200">
          <div className={`rounded-2xl border px-4 py-3 text-sm shadow-xl backdrop-blur ${flashNotice.tone === "success" ? "border-emerald-200 bg-emerald-50/95 text-emerald-800 dark:border-emerald-900 dark:bg-emerald-950/90 dark:text-emerald-100" : flashNotice.tone === "error" ? "border-rose-200 bg-rose-50/95 text-rose-800 dark:border-rose-900 dark:bg-rose-950/90 dark:text-rose-100" : "border-cyan-200 bg-cyan-50/95 text-cyan-800 dark:border-cyan-900 dark:bg-cyan-950/90 dark:text-cyan-100"}`}>
            {flashNotice.text}
          </div>
        </div>
      ) : null}
      <div className="flex min-h-0 flex-1 flex-col overflow-hidden">
      <div className="hidden">
        <div className="overflow-hidden rounded-[28px] border border-slate-200 bg-[radial-gradient(circle_at_top_left,_rgba(8,145,178,0.18),_transparent_34%),radial-gradient(circle_at_top_right,_rgba(245,158,11,0.14),_transparent_28%),linear-gradient(135deg,#ffffff_0%,#f8fafc_48%,#ecfeff_100%)] dark:border-slate-800 dark:bg-[radial-gradient(circle_at_top_left,_rgba(6,182,212,0.22),_transparent_32%),radial-gradient(circle_at_top_right,_rgba(245,158,11,0.12),_transparent_24%),linear-gradient(135deg,#020617_0%,#0f172a_48%,#082f49_100%)]">
          <div className="p-2.5 sm:p-3">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div className="min-w-0">
                <div className="flex flex-wrap items-center gap-2 text-cyan-700 dark:text-cyan-300">
                  <h2 className="flex items-center gap-2 text-base font-semibold leading-tight text-slate-950 dark:text-slate-50">
                    <Workflow className="h-4 w-4 text-cyan-600" />
                    观天数雨
                  </h2>
                  <Badge variant="outline">{currentActionDisplayName}</Badge>
                  <HintTooltip content="面向海关进出口贸易业务数据与内部作业结果，按作业模式、来源配置、任务生成、确认入队、执行报告五步开展监测预警。" />
                </div>
                <div className="mt-1 text-xs leading-5 text-slate-600 dark:text-slate-300">
                  海关风险监测与预警智能工作台，围绕任务清单、信息线索和主题领域形成规范分析任务。
                </div>
              </div>
            </div>

            <div className="mt-2 grid grid-cols-2 gap-1.5 xl:grid-cols-4">
              <div className="rounded-2xl border border-white/70 bg-white/80 px-2.5 py-2 shadow-sm backdrop-blur dark:border-slate-800/80 dark:bg-slate-950/60">
                    <div className="flex items-center gap-1.5 text-[10px] font-medium uppercase tracking-[0.14em] text-slate-500 dark:text-slate-400">
                      <Inbox className="h-3.5 w-3.5 text-cyan-600" />
                      线索任务
                    </div>
                    <div className="mt-1.5 flex items-baseline justify-between gap-2">
                      <span className="text-lg font-semibold leading-none text-slate-900 dark:text-slate-50">{overview?.items || 0}</span>
                      <span className="text-[10px] text-slate-500 dark:text-slate-400">已登记</span>
                    </div>
                  </div>
                  <div className="rounded-2xl border border-white/70 bg-white/80 px-2.5 py-2 shadow-sm backdrop-blur dark:border-slate-800/80 dark:bg-slate-950/60">
                    <div className="flex items-center gap-1.5 text-[10px] font-medium uppercase tracking-[0.14em] text-slate-500 dark:text-slate-400">
                      <Workflow className="h-3.5 w-3.5 text-cyan-600" />
                      预警假设
                    </div>
                    <div className="mt-1.5 flex items-baseline justify-between gap-2">
                      <span className="text-lg font-semibold leading-none text-slate-900 dark:text-slate-50">{overview?.hypotheses || 0}</span>
                      <span className="text-[10px] text-slate-500 dark:text-slate-400">待核查</span>
                    </div>
                  </div>
                  <div className="rounded-2xl border border-white/70 bg-white/80 px-2.5 py-2 shadow-sm backdrop-blur dark:border-slate-800/80 dark:bg-slate-950/60">
                    <div className="flex items-center gap-1.5 text-[10px] font-medium uppercase tracking-[0.14em] text-slate-500 dark:text-slate-400">
                      <ListChecks className="h-3.5 w-3.5 text-cyan-600" />
                      作业队列
                    </div>
                    <div className="mt-1.5 flex items-baseline justify-between gap-2">
                      <span className="text-lg font-semibold leading-none text-slate-900 dark:text-slate-50">{overview?.queued_tasks || 0}</span>
                      <span className="text-[10px] text-slate-500 dark:text-slate-400">已排队</span>
                    </div>
                  </div>
                  <div className="rounded-2xl border border-white/70 bg-white/80 px-2.5 py-2 shadow-sm backdrop-blur dark:border-slate-800/80 dark:bg-slate-950/60">
                    <div className="flex items-center gap-1.5 text-[10px] font-medium uppercase tracking-[0.14em] text-slate-500 dark:text-slate-400">
                      <Settings2 className="h-3.5 w-3.5 text-cyan-600" />
                      已接入来源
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

            <div className="mt-2 rounded-2xl border border-white/70 bg-white/85 px-3 py-2 text-xs leading-5 text-slate-600 shadow-sm backdrop-blur dark:border-slate-800/80 dark:bg-slate-950/70 dark:text-slate-300">
              当前环节：{activeWizardStep.title}。请通过底部“上一步 / 下一步”推进流程。
            </div>
          </div>
        </div>
      </div>

      <Dialog open={isActionSettingsOpen} onOpenChange={(open) => { if (!open) closeActionSettings(); }}>
        <DialogContent className="flex max-h-[96vh] max-w-none flex-col overflow-hidden p-0" style={{ width: "96vw", maxWidth: "1560px", height: "min(96vh, 1080px)" }}>
          <DialogHeader className="shrink-0 border-b border-slate-200 px-6 py-4 dark:border-slate-800">
            <DialogTitle className="flex items-center gap-2 text-base">
              <Settings2 className="h-4 w-4 text-cyan-600" />
              作业设置
            </DialogTitle>
            <DialogDescription>
              {isActionSetupRequired
                ? "进入观天数雨前，必须先确认当前作业名称并保存共享配置。每个作业会绑定自己的数据源、上下文策略、线索接口和执行策略。"
                : "管理当前作业的共享配置，包括数据源快照、线索来源接口、执行策略和交付方式。"}
            </DialogDescription>
          </DialogHeader>

          <div className="min-h-0 flex-1 overflow-y-auto px-6 py-5">
            <div className="space-y-4">
              <div className="space-y-4">
                <div className="rounded-2xl border border-slate-200 bg-white p-4 dark:border-slate-800 dark:bg-gray-950">
                  <div className="flex flex-wrap items-center justify-between gap-2 text-sm font-semibold text-slate-900 dark:text-slate-100">
                    <div className="flex items-center gap-2">
                      <Save className="h-4 w-4 text-cyan-600" />
                      当前作业档案
                    </div>
                    {isActionSetupRequired ? <Badge>进入前必填</Badge> : <Badge variant="outline">当前作业：{currentActionDisplayName}</Badge>}
                  </div>
                  <div className="mt-4 grid gap-3 xl:grid-cols-[220px_minmax(0,1fr)_auto] xl:items-end">
                    <div>
                      <Label className="text-xs">已有作业</Label>
                      <Select value={actionSettingsProfileSelectionValue} onValueChange={handleActionProfileSelectionChange}>
                        <SelectTrigger className="mt-1 h-9"><SelectValue placeholder="选择已有作业" /></SelectTrigger>
                        <SelectContent>
                          <SelectItem value="__new__">新建作业</SelectItem>
                          {actionProfiles.map((profile, index) => (
                            <SelectItem key={profile.id} value={profile.id}>{profile.name || `未命名作业 ${index + 1}`}</SelectItem>
                          ))}
                        </SelectContent>
                      </Select>
                    </div>
                    <div>
                      <Label className="text-xs">当前作业名称</Label>
                      <Input className="mt-1 h-9" value={actionSettingsName} onChange={(event) => setActionSettingsName(event.target.value)} placeholder="例如：重点商品价格异常监测" />
                      <div className="mt-2 text-xs leading-5 text-slate-500 dark:text-slate-400">{isActionSetupRequired ? "必须先命名并保存当前作业，才能开始监测预警流程。" : "作业名称会作为共享配置档案名，关联本作业的数据源、线索接口和执行策略。"}</div>
                    </div>
                    <Button type="button" variant="outline" className="h-9" onClick={() => openDraftForNewAction()}>
                      <Plus className="mr-1.5 h-3.5 w-3.5" />
                      新建作业
                    </Button>
                  </div>
                  <div className="mt-4 rounded-2xl border border-dashed border-slate-300 bg-slate-50/80 p-4 dark:border-slate-700 dark:bg-slate-900/50">
                    <div className="flex flex-wrap items-center justify-between gap-3">
                      <div>
                        <div className="text-sm font-medium text-slate-900 dark:text-slate-100">作业级数据源与上下文</div>
                        <div className="mt-1 text-xs leading-5 text-slate-500 dark:text-slate-400">
                          当前作业已绑定 {actionDataSourceSelectionDraft.selectedDbSourceIds.length} 个数据库数据源；{actionDataSourceSelectionDraft.generateContext ? "进入分析前自动生成上下文" : "不自动生成上下文"}。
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
                      <Button type="button" variant="outline" size="sm" onClick={() => onRequireDatabaseSourceSelection?.("请先为当前作业选择数据源，然后再保存作业设置。")}>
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
                        <div>违法行为分析范式</div>
                        <div className="mt-1 text-xs font-normal leading-5 text-slate-500 dark:text-slate-400">为当前作业预设可复用的风险研判范式，包含适用条件、字段抓手、召回逻辑与验证顺序；系统默认范式固定排在前面，自定义范式按最近更新时间排序。</div>
                      </div>
                    </div>
                    <div className="flex flex-wrap items-center gap-2">
                      <Button type="button" variant="outline" size="sm" className="h-8" onClick={saveActionDraftPromptSkeletonAsNew}>
                        <Plus className="mr-1.5 h-3.5 w-3.5" />
                        另存范式
                      </Button>
                      <Button
                        type="button"
                        variant="outline"
                        size="sm"
                        className="h-8"
                        onClick={deleteActionDraftPromptSkeleton}
                        disabled={isActionSettingsDefaultPromptSkeleton}
                      >
                        <Trash2 className="mr-1.5 h-3.5 w-3.5" />
                        删除范式
                      </Button>
                    </div>
                  </div>
                  <div className="mt-4 grid gap-3 xl:grid-cols-[220px_minmax(220px,0.45fr)_auto] xl:items-end">
                    <div>
                      <Label className="text-xs">已保存范式</Label>
                      <Select value={actionSettingsPromptSkeleton.id} onValueChange={selectActionDraftPromptSkeleton}>
                        <SelectTrigger className="mt-1 h-9"><SelectValue /></SelectTrigger>
                        <SelectContent>
                          {actionSettingsPromptSkeletons.map((skeleton) => (
                            <SelectItem key={skeleton.id} value={skeleton.id}>
                              {`${isDefaultPromptSkeletonId(skeleton.id) ? "系统默认" : "自定义"} · ${skeleton.name}`}
                            </SelectItem>
                          ))}
                        </SelectContent>
                      </Select>
                    </div>
                    <div>
                      <Label className="text-xs">范式名称</Label>
                      <Input
                        className="mt-1 h-9"
                        value={actionSettingsPromptSkeleton.name}
                        onChange={(event) => updateActionDraftPromptSkeleton({ name: event.target.value })}
                        placeholder="例如：商品编号归类伪报范式"
                        disabled={isActionSettingsDefaultPromptSkeleton}
                      />
                    </div>
                    <Button type="button" variant="outline" className="h-9" onClick={resetActionDraftPromptSkeleton} disabled={isActionSettingsDefaultPromptSkeleton}>
                      <RefreshCw className="mr-1.5 h-3.5 w-3.5" />
                      还原默认
                    </Button>
                  </div>
                  <div className="mt-3 flex flex-wrap items-center gap-2 rounded-xl border border-cyan-100 bg-cyan-50/60 px-3 py-2 text-[11px] leading-5 text-slate-600 dark:border-cyan-900/40 dark:bg-cyan-950/20 dark:text-slate-300">
                    <Badge className="bg-cyan-600 text-white hover:bg-cyan-600">当前生效</Badge>
                    <span className="font-medium text-slate-800 dark:text-slate-100">{actionSettingsPromptSkeleton.name}</span>
                    <Badge variant="outline">{isActionSettingsDefaultPromptSkeleton ? "系统默认" : "自定义范式"}</Badge>
                    <span className="text-slate-500 dark:text-slate-400">
                      {isActionSettingsDefaultPromptSkeleton
                        ? "默认范式只读且不可删除；如需调整，请先另存一份副本后再编辑。"
                        : "自定义范式会排在默认项之后，并按最近更新时间自动排序。"}
                    </span>
                  </div>
                  <div className="mt-3 grid gap-3 xl:grid-cols-[minmax(220px,0.38fr)_minmax(0,0.62fr)]">
                    <div>
                      <Label className="text-xs">违法行为类型</Label>
                      <Input
                        className="mt-1 h-9"
                        value={actionSettingsPromptSkeleton.violation_type || ""}
                        onChange={(event) => updateActionDraftPromptSkeleton({ violation_type: event.target.value })}
                        placeholder="例如：商品编号归类伪报"
                        disabled={isActionSettingsDefaultPromptSkeleton}
                      />
                    </div>
                    <div>
                      <Label className="text-xs">适用条件 / 范式摘要</Label>
                      <Input
                        className="mt-1 h-9"
                        value={actionSettingsPromptSkeleton.summary || ""}
                        onChange={(event) => updateActionDraftPromptSkeleton({ summary: event.target.value })}
                        placeholder="例如：适用于申报商品编号与实际商品编号不一致、涉嫌套取退税的案件"
                        disabled={isActionSettingsDefaultPromptSkeleton}
                      />
                    </div>
                  </div>
                  <div className="mt-3">
                    <Label className="text-xs">匹配关键词</Label>
                    <Input
                      className="mt-1 h-9"
                      value={(actionSettingsPromptSkeleton.match_keywords || []).join("、")}
                      onChange={(event) => updateActionDraftPromptSkeleton({
                        match_keywords: event.target.value
                          .split(/[、,，;；\s]+/)
                          .map((item) => item.trim())
                          .filter(Boolean)
                          .slice(0, 12),
                      })}
                      placeholder="例如：申报商品编号、实际商品编号、出口退税、报关单号"
                      disabled={isActionSettingsDefaultPromptSkeleton}
                    />
                  </div>
                  <Textarea
                    className="mt-3 min-h-[220px] text-xs leading-6"
                    value={actionSettingsPromptSkeleton.content}
                    onChange={(event) => updateActionDraftPromptSkeleton({ content: event.target.value })}
                    placeholder="逐行填写执行路线，例如先锁定报关单号和税号，再核查监管证件、退税口径、宽召回路径和证据 SQL。"
                    disabled={isActionSettingsDefaultPromptSkeleton}
                  />
                </div>

                <div className="rounded-2xl border border-slate-200 bg-white p-4 dark:border-slate-800 dark:bg-gray-950">
                  <div className="flex flex-wrap items-start justify-between gap-3">
                    <div className="flex items-start gap-2 text-sm font-semibold text-slate-900 dark:text-slate-100">
                      <SlidersHorizontal className="mt-0.5 h-4 w-4 text-cyan-600" />
                      <div>
                        <div>专题视角权重</div>
                        <div className="mt-1 text-xs font-normal leading-5 text-slate-500 dark:text-slate-400">为当前作业设定候选专题的强化程度；预览阶段仅展示这里保存的权重，不再临时修改。</div>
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
                      <div>线索来源与接口地址</div>
                      <div className="mt-1 text-xs font-normal leading-5 text-slate-500 dark:text-slate-400">每个线索来源单独配置来源地址、工作方式、拉取节奏与批量大小，不再把定期拉取单独拆成一项。</div>
                    </div>
                  </div>
                  <div className="mt-3 space-y-3">
                    <div className="flex justify-end">
                      <Button type="button" variant="outline" size="sm" className="h-8" onClick={addActionDraftFetchConnector}>
                        <Plus className="mr-1.5 h-3.5 w-3.5" />
                        新增线索来源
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
                                <div className="text-sm font-semibold text-slate-900 dark:text-slate-100">线索来源详情</div>
                                <div className="mt-1 text-xs leading-5 text-slate-500 dark:text-slate-400">每个线索来源在这里单独定义工作方式、来源地址、拉取节奏与返回策略。</div>
                              </div>
                              <span className="inline-flex items-center rounded-full border border-cyan-200 bg-cyan-50 px-2.5 py-1 text-[10px] font-medium text-cyan-700 dark:border-cyan-800 dark:bg-cyan-950/40 dark:text-cyan-100">当前编辑：{actionSettingsFetchConnector.name || "未命名来源"}</span>
                            </div>
                            <div className="mt-4 grid gap-3 xl:grid-cols-[minmax(280px,0.9fr)_minmax(220px,0.55fr)_minmax(220px,0.55fr)]">
                              <div>
                                <Label className="text-xs">来源名称</Label>
                                <Input className="mt-1 h-9" value={actionSettingsFetchConnector.name || ""} onChange={(event) => updateActionDraftConnector(actionSettingsFetchConnector.id, { name: event.target.value })} placeholder="例如：山东海关监测线索来源" />
                              </div>
                              <div>
                                <Label className="text-xs">线索来源工作方式</Label>
                                <Select value={getFetchConnectorWorkModeValue(actionSettingsFetchConnector)} onValueChange={(value) => updateActionDraftConnector(actionSettingsFetchConnector.id, { enabled: value === "scheduled" })}>
                                  <SelectTrigger className="mt-1 h-9"><SelectValue /></SelectTrigger>
                                  <SelectContent>
                                    <SelectItem value="scheduled">定期拉取</SelectItem>
                                    <SelectItem value="manual">按需读取</SelectItem>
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
                                <div className="text-xs font-medium text-slate-700 dark:text-slate-200">当前线索来源工作画像</div>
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
                      <div className="rounded-xl border border-dashed border-slate-300 p-4 text-sm text-slate-500 dark:border-slate-700 dark:text-slate-400">暂无拉取型连接器，可点击“新增线索来源”。</div>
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
                      每个任务分析完成后清理当前分析区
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
            <Button variant="outline" onClick={closeActionSettings} disabled={isSaving}>不保存关闭</Button>
            <Button onClick={() => void saveActionSettings()} disabled={isSaving || !actionSettingsName.trim()}>
              {isSaving ? <Loader2 className="mr-2 h-4 w-4 animate-spin" /> : <Save className="mr-2 h-4 w-4" />}
              保存作业设置
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>

      <Dialog open={isManualCaseDialogOpen} onOpenChange={setIsManualCaseDialogOpen}>
        <DialogContent className="max-w-3xl">
          <DialogHeader>
            <DialogTitle>手工输入任务</DialogTitle>
            <DialogDescription>
              请输入或粘贴监测预警任务、线索原文或指定分析要求，最长支持 10000 字。系统会抽取总目标、分析方向、具体要求与数据口径。
            </DialogDescription>
          </DialogHeader>
          <div className="space-y-3">
            <Textarea
              value={manualCaseInput}
              onChange={(event) => setManualCaseInput(event.target.value.slice(0, 10000))}
              className="min-h-[320px] text-sm leading-6"
              placeholder="请输入任务要求或线索原文，例如指定分析目标、查发线索、举报材料或历史作业结果摘要。"
            />
            <div className="flex items-center justify-between text-xs text-slate-500 dark:text-slate-400">
              <span>支持清空后重新填写，再次提交会覆盖当前任务卡、范式匹配和分析入口。</span>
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
              {promptPreviewTarget?.kind === "remote" ? "远端线索" : "本地任务"}将在这里只读核对任务卡、匹配范式、分析入口和当前作业调用的风险研判范式；如需修改，请回到“作业设置”。
            </DialogDescription>
          </DialogHeader>

          <div className="min-h-0 flex-1 overflow-y-auto px-5 py-5">
            {promptPreviewBlueprint ? (
              <div className="grid min-h-full gap-4 xl:grid-cols-[minmax(270px,0.76fr)_minmax(330px,1fr)_minmax(420px,1.34fr)]">
                <section className="rounded-2xl border border-slate-200 bg-slate-50/80 p-4 dark:border-slate-800 dark:bg-slate-900/60">
                  <div className="text-sm font-semibold text-slate-900 dark:text-slate-100">专题视角权重</div>
                  <div className="mt-1 text-xs leading-6 text-slate-500 dark:text-slate-400">调用当前作业设置中的权重；专题只作为候选增强视角，不替代分析思路方法核心骨架与证据核验。</div>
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
                  <div className="text-sm font-semibold text-slate-900 dark:text-slate-100">任务卡与分析入口</div>
                  <div className="mt-1 text-xs leading-6 text-slate-500 dark:text-slate-400">用于确认任务锚点、风险事实原文、分析入口和执行路线。</div>
                  <div className="mt-4 divide-y divide-slate-200 rounded-xl border border-slate-200 dark:divide-slate-800 dark:border-slate-800">
                    <div className="px-3 py-3">
                      <div className="text-xs font-semibold text-slate-500 dark:text-slate-400">任务卡</div>
                      <div className="mt-2 space-y-1 text-xs leading-6 text-slate-700 dark:text-slate-200">
                        {promptPreviewBlueprint.anchorLines.map((line) => <div key={line}>{line}</div>)}
                      </div>
                    </div>
                    <div className="px-3 py-3">
                      <div className="text-xs font-semibold text-slate-500 dark:text-slate-400">分析入口</div>
                      <div className="mt-2 space-y-1 text-xs leading-6 text-slate-700 dark:text-slate-200">
                        {numberedLines(promptPreviewBlueprint.caseDataFeatureLines).map((line) => <div key={line}>{line}</div>)}
                      </div>
                    </div>
                    <div className="px-3 py-3">
                      <div className="text-xs font-semibold text-slate-500 dark:text-slate-400">执行路线</div>
                      <div className="mt-2 space-y-1 text-xs leading-6 text-slate-700 dark:text-slate-200">
                        {numberedLines(promptPreviewBlueprint.caseSpecificAngleLines).map((line) => <div key={line}>{line}</div>)}
                      </div>
                    </div>
                  </div>
                </section>

                <section className="rounded-2xl border border-slate-200 bg-white p-4 dark:border-slate-800 dark:bg-gray-950">
                  <div className="flex flex-wrap items-start justify-between gap-3">
                    <div>
                      <div className="text-sm font-semibold text-slate-900 dark:text-slate-100">违法行为分析范式</div>
                      <div className="mt-1 text-xs leading-6 text-slate-500 dark:text-slate-400">当前调用：{activePromptSkeleton.name}。范式只能在“作业设置”中修改和保存。</div>
                    </div>
                    <Badge variant="outline">已保存范式</Badge>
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
            <DialogTitle>{readerCase?.title || "线索全文"}</DialogTitle>
            <DialogDescription>{readerCase?.summary || "可在此完整阅读线索，再决定是否形成目标任务或制定分析方案。"}</DialogDescription>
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

      {renderGuidedWorkbench()}

      <div className="hidden min-h-0 flex-1 overflow-y-auto pb-4 pr-1">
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
                          接口：{activeFetchConnector.url || "请在作业设置中配置"}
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
                  <div className="mt-4 rounded-2xl border border-dashed border-slate-300 p-6 text-sm text-slate-500 dark:border-slate-700 dark:text-slate-400">暂未找到可用的拉取型连接器，请先在“作业设置”中配置线索接口地址。</div>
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
                      {manualAnalysis?.matched_paradigm?.name ? `已匹配范式：${manualAnalysis.matched_paradigm.name}` : `当前已连接 ${selectedDatabaseSources.length || 0} 个业务数据源；提交解析后，这里会出现案件卡、匹配范式和可落地的分析入口。`}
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
                  <>
                  <div className="mt-4 grid gap-4 xl:grid-cols-[minmax(260px,0.8fr)_minmax(0,1.2fr)]">
                    <div className="max-h-[640px] space-y-3 overflow-y-auto pr-1">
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
                            <div className="text-xs font-semibold text-slate-900 dark:text-slate-100">案件卡</div>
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
                            <div className="text-xs font-semibold text-slate-900 dark:text-slate-100">违法行为（原文）</div>
                            <div className="mt-2 space-y-1 text-xs leading-5 text-slate-700 dark:text-slate-200">
                              {activeRemoteViolationFactLines.length ? activeRemoteViolationFactLines.map((line, index) => (
                                <div key={`screen-fact-${index}`}>{index + 1}. {line}</div>
                              )) : <div className="text-slate-500 dark:text-slate-400">尚未提取到核心违法行为段，进入识案前建议先核对原始案情字段。</div>}
                            </div>
                          </div>
                          <div className="border-t border-slate-200 pt-3 dark:border-slate-800">
                            <div className="text-xs font-semibold text-slate-900 dark:text-slate-100">匹配范式</div>
                            <div className="mt-2 space-y-1 text-xs leading-5 text-slate-700 dark:text-slate-200">
                              {activeRemoteMethodLines.length ? activeRemoteMethodLines.map((line, index) => (
                                <div key={`screen-method-${index}`}>{index + 1}. {line}</div>
                              )) : <div className="text-slate-500 dark:text-slate-400">尚未匹配到范式，进入识案时会优先回到违法行为原文核验。</div>}
                            </div>
                          </div>
                          <div className="border-t border-slate-200 pt-3 dark:border-slate-800">
                            <div className="text-xs font-semibold text-slate-900 dark:text-slate-100">分析入口</div>
                            <div className="mt-2 space-y-1 text-xs leading-5 text-slate-700 dark:text-slate-200">
                              {activeRemoteDataFeatureLines.length ? activeRemoteDataFeatureLines.slice(0, 6).map((line, index) => (
                                <div key={`screen-data-feature-${index}`}>{index + 1}. {line}</div>
                              )) : <div className="text-slate-500 dark:text-slate-400">进入识案时会先从单证、商品/HS、价格、证件和时间窗口中生成入口。</div>}
                            </div>
                          </div>
                          <div className="border-t border-slate-200 pt-3 dark:border-slate-800">
                            <div className="text-xs font-semibold text-slate-900 dark:text-slate-100">执行路线</div>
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
                          <Textarea readOnly value={activeRemotePromptBlueprint.promptText} className="min-h-[520px] text-xs leading-6" />
                        </div>
                      ) : (
                        <div className="flex min-h-[480px] items-center justify-center text-sm text-slate-500 dark:text-slate-400">请选择左侧目标案件查看可推送 Prompt。</div>
                      )}
                    </div>
                  </div>
                  {selectedRemoteItems.length > 0 ? (
                    <div className="mt-4 rounded-2xl border border-amber-300 bg-amber-50/40 p-4 shadow-sm dark:border-amber-800 dark:bg-amber-950/20">
                      <div className="flex flex-wrap items-start justify-between gap-3">
                        <div className="flex items-start gap-3">
                          <span className="flex h-9 w-9 items-center justify-center rounded-full border border-amber-300 bg-amber-100 text-xs font-semibold text-amber-700 dark:border-amber-700 dark:bg-amber-950/40 dark:text-amber-200">02·5</span>
                          <div className="space-y-1">
                            <div className="text-sm font-semibold text-slate-900 dark:text-slate-100">复核案件卡与范式（批量生成方案前的中间环节）</div>
                              <div className="text-xs leading-5 text-slate-600 dark:text-slate-300">系统已从每个目标案件中提炼违法行为原文并匹配分析范式；请快速复核后再批量生成方案，确保后续 Prompt 紧扣个案。</div>
                          </div>
                        </div>
                        <div className="flex flex-wrap items-center gap-2">
                          <Badge variant="outline">{selectedRemoteItems.length} 个目标</Badge>
                          <Button
                            size="sm"
                            className="h-8"
                            onClick={() => handleBatchGeneratePlans()}
                            disabled={isImportingRemoteCases || !selectedRemoteItems.length}
                          >
                            {isImportingRemoteCases ? <Loader2 className="mr-2 h-3.5 w-3.5 animate-spin" /> : <Workflow className="mr-2 h-3.5 w-3.5" />}
                            确认事实并批量生成方案
                          </Button>
                        </div>
                      </div>
                      <div className="mt-3 grid max-h-[520px] gap-3 overflow-y-auto pr-1 md:grid-cols-2 xl:grid-cols-3">
                        {selectedRemoteItems.map((item) => {
                          const promptBlueprint = buildRemotePromptBlueprint(item, resolveRemotePlanTargetKey(item.id));
                          const factLines = promptBlueprint.objectiveViolationFactLines;
                          const methodLines = promptBlueprint.caseMethodLines;
                          const dataFeatureLines = promptBlueprint.caseDataFeatureLines;
                          const displayTitle = normalizeCaseTitleForDisplay(item.title);
                          return (
                            <div key={`fact-review-${item.id}`} className="rounded-xl border border-amber-200 bg-white p-3 shadow-sm dark:border-amber-900 dark:bg-gray-950">
                              <div className="flex items-start justify-between gap-2">
                                <div className="text-xs font-semibold text-slate-900 dark:text-slate-100">{displayTitle}</div>
                                <Badge variant="outline">严重度 {item.severity}</Badge>
                              </div>
                              <div className="mt-2 text-[10px] font-semibold uppercase tracking-[0.16em] text-amber-700 dark:text-amber-300">违法行为原文</div>
                              <div className="mt-1 space-y-1 text-[11px] leading-5 text-slate-700 dark:text-slate-200">
                                {factLines.length ? factLines.map((line, index) => (
                                  <div key={`fact-${item.id}-${index}`}>{index + 1}. {line}</div>
                                )) : <div className="text-slate-500 dark:text-slate-400">尚未提取到违法行为原文，建议先回到查案核对原始字段或人工补全。</div>}
                              </div>
                              <div className="mt-3 text-[10px] font-semibold uppercase tracking-[0.16em] text-rose-700 dark:text-rose-300">匹配范式</div>
                              <div className="mt-1 space-y-1 text-[11px] leading-5 text-slate-700 dark:text-slate-200">
                                {methodLines.length ? methodLines.map((line, index) => (
                                  <div key={`method-${item.id}-${index}`}>{index + 1}. {line}</div>
                                )) : <div className="text-slate-500 dark:text-slate-400">尚未匹配到合适范式。</div>}
                              </div>
                              <div className="mt-3 text-[10px] font-semibold uppercase tracking-[0.16em] text-cyan-700 dark:text-cyan-300">分析入口</div>
                              <div className="mt-1 space-y-1 text-[11px] leading-5 text-slate-700 dark:text-slate-200">
                                {dataFeatureLines.length ? dataFeatureLines.map((line, index) => (
                                  <div key={`data-feature-${item.id}-${index}`}>{index + 1}. {line}</div>
                                )) : <div className="text-slate-500 dark:text-slate-400">进入识案时自动生成。</div>}
                              </div>
                              <div className="mt-3 flex flex-wrap gap-1.5">
                                <Button
                                  size="sm"
                                  variant="ghost"
                                  className="h-7 px-2 text-amber-700 hover:bg-amber-50 dark:text-amber-300"
                                  onClick={() => setActiveRemoteItemId(item.id)}
                                >
                                  查看完整字段
                                </Button>
                                <Button
                                  size="sm"
                                  variant="ghost"
                                  className="h-7 px-2 text-rose-600 hover:bg-rose-50 dark:text-rose-300"
                                  onClick={() => toggleRemoteSelection(item.id, false)}
                                >
                                  <X className="mr-1 h-3.5 w-3.5" />
                                  移出目标
                                </Button>
                              </div>
                            </div>
                          );
                        })}
                      </div>
                    </div>
                  ) : null}
                </>
                )
              ) : (
                <div className="mt-4 grid gap-4 xl:grid-cols-[minmax(0,0.9fr)_minmax(0,1.1fr)]">
                  <div className="rounded-2xl border border-slate-200 bg-slate-50/80 p-4 dark:border-slate-800 dark:bg-slate-900/60">
                    <div className="text-sm font-medium text-slate-900 dark:text-slate-100">案件卡与范式摘要</div>
                    <Textarea className="mt-3 min-h-[360px] text-xs leading-6" value={manualFeatureText} readOnly placeholder="提交解析后，这里会展示案件卡、违法行为原文、匹配范式和分析入口。" />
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
                        推入队列后只会生成待执行任务，不会立即开跑；请在“找案”中勾选后再执行队列分析。{isBatchPlanMode ? "当前共用方案会应用到本批所有目标案件。" : "逐案推入仅针对当前点击的目标案件。"}
                      </div>
                    </div>
                  ) : (
                    <div className="space-y-4">
                      <div className="text-sm font-semibold text-slate-900 dark:text-slate-100">人工案情目标</div>
                      <Textarea className="min-h-[260px] text-xs leading-6" value={manualFeatureText} readOnly placeholder="提交解析后，这里会出现案件卡、匹配范式和分析入口。" />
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
                            {activePlanRemoteItem.source_url ? (
                              <a
                                href={activePlanRemoteItem.source_url}
                                target="_blank"
                                rel="noopener noreferrer"
                                className="mt-1.5 inline-flex items-center gap-1 text-[11px] text-cyan-700 hover:underline dark:text-cyan-300"
                              >
                                <ExternalLink className="h-3 w-3" />
                                <span className="truncate max-w-[480px]">案源原文</span>
                              </a>
                            ) : null}
                          </div>
                          <Badge variant="outline">严重度 {activePlanRemoteItem.severity}</Badge>
                        </div>
                        <div className="border-t border-slate-200 pt-3 dark:border-slate-800">
                          <div className="text-xs font-semibold text-slate-900 dark:text-slate-100">本案违法事实（原文）</div>
                          <div className="mt-2 space-y-1 text-xs leading-5 text-slate-700 dark:text-slate-200">
                            {activePlanViolationFactLines.length ? activePlanViolationFactLines.map((line, index) => <div key={`plan-fact-${index}`}>{index + 1}. {line}</div>) : <div className="text-slate-500 dark:text-slate-400">尚未提取到完整违法事实，建议回到查案/筛案核对原始字段与处罚结论。</div>}
                          </div>
                        </div>
                        <div className="rounded-2xl border border-slate-200 bg-slate-50/80 p-4 dark:border-slate-800 dark:bg-slate-900/60">
                          <div className="flex items-start gap-3 text-sm font-semibold text-slate-900 dark:text-slate-100">
                            <span className="flex h-8 w-8 items-center justify-center rounded-full border border-emerald-200 bg-emerald-50 text-[11px] font-semibold text-emerald-700 dark:border-emerald-800 dark:bg-emerald-950/40 dark:text-emerald-300">1</span>
                            <div className="space-y-1">
                              <div className="text-sm font-semibold">{isBatchPlanMode ? "批量共用方案" : "针对性侦查方案"}</div>
                              <div className="text-xs font-medium leading-5 text-slate-600 dark:text-slate-300">目标：找出与本案具有相同违法行为、但尚未被海关发现的其它企业。优先勾选可在贸易数据上识别的角度。</div>
                            </div>
                          </div>
                          <div className="mt-4">{renderAnalysisPlanChecklist(activeRemotePlanTargetKey)}</div>
                          <div className="mt-4 rounded-2xl border border-cyan-200 bg-cyan-50 px-4 py-3 dark:border-cyan-900 dark:bg-cyan-950/30">
                            <div className="text-xs font-medium uppercase tracking-[0.18em] text-cyan-700 dark:text-cyan-300">可用抓手（命中≥2 即列候选）</div>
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
                              <div className="text-xs font-medium leading-5 text-slate-600 dark:text-slate-300">已采用 300-500 字清单式 Prompt：案件锚点 / 违法事实原文 / 数据识别特征 / 召回路径 / 输出契约。{isBatchPlanMode ? "正式推入队列时会对每个案件分别生成对应 Prompt。" : "可在下方手动微调。"}</div>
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
                            <div className="text-xs font-medium leading-5 text-slate-600 dark:text-slate-300">在这里预览并整理最终分析 Prompt，可直接修改后推入队列，执行动作统一在“找案”中完成。</div>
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
    </div>
  );
}
