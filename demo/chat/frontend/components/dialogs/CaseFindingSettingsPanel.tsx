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
import { API_CONFIG, API_URLS, buildApiUrl, type ModelConfigRole, type ModelProviderConfig } from "@/lib/config";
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

const DIRECT_MANUAL_ANALYZE_URL = buildApiUrl(
  "/api/case-finding/manual-analyze",
  API_CONFIG.BACKEND_BASE_URL || "http://127.0.0.1:8200",
);

interface CaseFindingConfig {
  action_settings_name?: string;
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
  manualAnalyzeModelConfigs?: Record<ModelConfigRole, ModelProviderConfig> | null;
  selectedDatabaseSources?: Array<unknown>;
  analysisPrinciples?: string[];
  onApplyManualCaseAnalysis?: (analysisPrompt: string) => void;
}

type WorkflowStepId = "source" | "screening" | "ingest" | "analysis";
type SourceMode = "remote" | "manual";
type TaskStatusFilter = "all" | "draft" | "queued" | "running" | "completed" | "failed";
type PromptThemeKey = "price_tax_basis" | "origin_route" | "license_admission" | "classification_hs" | "trade_mode_path" | "ip_rights";
type PromptThemeWeights = Record<PromptThemeKey, number>;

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
  | { kind: "remote"; item: RemoteCasePreviewItem }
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

const emptyConfig: CaseFindingConfig = {
  enabled: true,
  automation_mode: "review_first",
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
  { id: "source", title: "选择案源", hint: "远端案件池或人工录入" },
  { id: "screening", title: "形成目标任务", hint: "拆解案件并确认任务对象" },
  { id: "ingest", title: "制定分析方案", hint: "选择分析角度并预览 Prompt" },
  { id: "analysis", title: "分析进度", hint: "查看多案件任务队列进展" },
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
  { value: "completed", label: "已完成" },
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

function normalizeCaseFindingConfig(raw: Partial<CaseFindingConfig> | null | undefined): CaseFindingConfig {
  const source = raw || {};
  return {
    ...emptyConfig,
    ...source,
    source_connectors: Array.isArray(source.source_connectors) ? source.source_connectors : emptyConfig.source_connectors,
    queue: {
      ...emptyConfig.queue,
      ...(source.queue || {}),
    },
    outputs: {
      ...emptyConfig.outputs,
      ...(source.outputs || {}),
      report_formats: Array.isArray(source.outputs?.report_formats) && source.outputs?.report_formats.length
        ? source.outputs.report_formats
        : emptyConfig.outputs.report_formats,
    },
    analysis_targets: Array.isArray(source.analysis_targets) ? source.analysis_targets : emptyConfig.analysis_targets,
  };
}

function cloneCaseFindingConfig(source: CaseFindingConfig): CaseFindingConfig {
  return {
    ...source,
    source_connectors: source.source_connectors.map((connector) => ({
      ...connector,
      request_params: connector.request_params ? { ...connector.request_params } : undefined,
      request_body: connector.request_body ? { ...connector.request_body } : undefined,
      query_fields: connector.query_fields ? [...connector.query_fields] : undefined,
      display_fields: connector.display_fields ? [...connector.display_fields] : undefined,
    })),
    queue: { ...source.queue },
    outputs: {
      ...source.outputs,
      report_formats: [...(source.outputs.report_formats || [])],
    },
    analysis_targets: source.analysis_targets.map((target) => ({ ...target })),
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
    "【本轮任务目标】",
    ...numberedLines(blueprint.goalLines),
    "",
    "【数据约束与抓手】",
    ...blueprint.constraintLines,
    "",
    "【分析方法与思路】",
    ...numberedLines(blueprint.methodLines),
    "",
    "【共通深挖要求】",
    ...numberedLines(blueprint.commonDeepDiveLines),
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

  const blueprintBase = {
    introLine: "你现在进入\"以案找案\"的任务定义阶段。请基于以下海关案件锚点，结合当前已连接的业务数据源，先定义分析目标、约束、方法与首轮验证路径，再推进后续 SQL / 关联 / 相似主体挖掘。",
    anchorLines,
    goalLines: [
      "若案件已明确涉及低报价格、逃避监管证件、知识产权/品牌规避等违规手法，要把该手法作为优先分析主轴，并追查是否有其他企业使用同类模式。",
      "把案件事实翻译成可执行的数据分析目标、对象范围、筛查条件与验证顺序。",
      "同时锁定主体画像、违规行为指纹、相似企业名单与风险外溢方向。",
      "明确哪些结论可以直接验证，哪些仍属于待核查假设。",
    ],
    constraintLines: [
      dataSources.length ? `已选业务数据源：${dataSources.join("、")}` : "已选业务数据源：以当前工作台已连接数据源为准；如仍缺源或缺字段，先明确指出。",
      targetHints.length ? `优先可落地抓手：${targetHints.join("；")}` : "优先可落地抓手：先从主体、商品、口岸、贸易方式、时间窗口、申报单价、原产地/目的国、报关行、关联交易对手切入。",
      similarityHints.length ? `优先复核候选：${similarityHints.join("；")}` : "先召回相似企业，再回到结构化条件和 SQL 中逐一验证，不要让语义相似直接替代证据。",
    ].filter(Boolean),
    methodLines: [
      "主体识别：归并企业名称、别名、地址、法人/股东、联系人、报关行、境外对手，构造主体网络。",
      "行为抽象：优先把低报价格、逃避监管证件、知识产权/品牌规避等明确违法手法提炼成可复用的违规指纹字段组合，并写清匹配条件或阈值。",
      "相似召回：不要把商品、价格、HS 编码、口岸设成完全一致；优先按商品大类、价格区间/偏离带、HS 前 2/4/6 位、贸易方式、证件线索、品牌关键词、时间节奏和关系网络做宽召回。",
      "证据验证：候选企业必须回到 SQL 或结构化过滤条件中验证；语义相似只能用于召回，不能直接当结论。",
      "风险延伸：判断该模式是否可能扩散到其他商品、口岸、贸易方式、地区或关联主体。",
    ],
    commonDeepDiveLines: [
      "违法主体特征挖掘：不要停留在表层企业名称，要继续沿地址、法人/股东、联系人、报关行、境外对手、收发货人和口岸习惯向实际控制链条深挖。",
      "行为特点挖掘：重点识别时间节奏、商品组合、价格带、贸易方式、申报习惯、关联主体协同等稳定模式，以及为规避监管而出现的伪装模式。",
      "宽匹配召回：寻找相似企业时，不要把商品、价格、HS、口岸做成完全一致约束，要主动比较商品大类、价格区间、HS 前缀、证件类型、品牌关键词和行为节奏等近似特征。",
      "数据细节问题：主动寻找缺失字段、贴边值、整数化、重复申报、异常稀疏/异常集中、时间错位、编码与文本不一致等细节异常。",
      "逻辑问题核验：核对单价-总价-数量、品名-税号-监管条件、原产地-路线-贸易救济、贸易方式-许可证-业务场景之间是否自洽。",
    ],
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
  } = {},
): PromptBlueprint {
  const payload = detail.payload || {};
  const sourceContext = detail.source_meta?.source_context || detail.analysis?.source_context;
  const similarityMatches = Array.isArray(detail.similarity?.matches) ? detail.similarity.matches : [];
  const caseType = firstNonEmptyText(detail.case_type, payload["case_type"]);
  const caseNature = firstNonEmptyText(detail.case_nature, payload["case_nature"]);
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
  } = {},
): PromptBlueprint {
  const payload = item.item || {};
  const caseType = firstNonEmptyText(item.case_type, payload["case_type"]);
  const caseNature = firstNonEmptyText(item.case_nature, payload["case_nature"]);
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
  });
}

function buildPreviewCaseSourcePrompt(
  item: RemoteCasePreviewItem,
  options: {
    dataSources?: string[];
    analysisPrinciples?: string[];
    promptThemeWeights?: PromptThemeWeights;
    selectedPlanOptions?: AnalysisPlanOption[];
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

export function CaseFindingSettingsPanel({
  currentUser,
  sessionId,
  reloadToken = 0,
  manualAnalyzeModelConfigs,
  selectedDatabaseSources = [],
  analysisPrinciples = [],
  onApplyManualCaseAnalysis,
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
  const [isReaderDialogOpen, setIsReaderDialogOpen] = useState(false);
  const [readerCase, setReaderCase] = useState<CaseReaderState | null>(null);
  const [remotePreview, setRemotePreview] = useState<RemoteCasePreviewResult | null>(null);
  const [selectedRemoteIds, setSelectedRemoteIds] = useState<string[]>([]);
  const [activeRemoteItemId, setActiveRemoteItemId] = useState<string | null>(null);
  const [screeningQuery, setScreeningQuery] = useState("");
  const [screeningSelectedOnly, setScreeningSelectedOnly] = useState(false);
  const [screeningTagFilters, setScreeningTagFilters] = useState<string[]>([]);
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
  const [runtimeOrigin, setRuntimeOrigin] = useState("");
  const [promptThemeWeights, setPromptThemeWeights] = useState<PromptThemeWeights>(DEFAULT_PROMPT_THEME_WEIGHTS);
  const [promptPreviewTarget, setPromptPreviewTarget] = useState<PromptPreviewTarget | null>(null);
  const importedFingerprintsRef = useRef<Set<string>>(new Set());
  const flashTimerRef = useRef<number | null>(null);
  const hasRestoredWorkbenchStateRef = useRef(false);
  const [copiedConnectorId, setCopiedConnectorId] = useState<string | null>(null);

  const getRemotePlanTargetKey = (itemId: string) => `remote:${itemId}`;
  const manualPlanTargetKey = "manual";

  const getSelectedAnalysisPlanIds = (targetKey: string) => {
    const selectedIds = analysisPlanSelections[targetKey];
    return selectedIds?.length ? selectedIds : DEFAULT_ANALYSIS_PLAN_OPTION_IDS;
  };

  const getSelectedAnalysisPlanOptions = (targetKey: string) => {
    const selectedIds = new Set(getSelectedAnalysisPlanIds(targetKey));
    return ANALYSIS_PLAN_OPTIONS.filter((option) => selectedIds.has(option.id));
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

  const promptThemeStorageKey = useMemo(
    () => `case-finding-prompt-theme-weights:${username}`,
    [username],
  );

  const promptPreviewBlueprint = useMemo(() => {
    if (!promptPreviewTarget) return null;
    if (promptPreviewTarget.kind === "remote") {
      const targetKey = getRemotePlanTargetKey(promptPreviewTarget.item.id);
      return buildPreviewCaseSourceBlueprint(promptPreviewTarget.item, {
        dataSources: selectedDatabaseSourceLabels,
        analysisPrinciples,
        promptThemeWeights,
        selectedPlanOptions: getSelectedAnalysisPlanOptions(targetKey),
      });
    }
    const targetKey = `local:${promptPreviewTarget.item.id}`;
    return buildCaseSourceBlueprint(promptPreviewTarget.item, {
      dataSources: selectedDatabaseSourceLabels,
      analysisPrinciples,
      promptThemeWeights,
      selectedPlanOptions: getSelectedAnalysisPlanOptions(targetKey),
    });
  }, [analysisPlanSelections, analysisPrinciples, promptPreviewTarget, promptThemeWeights, selectedDatabaseSourceLabels]);

  const activeFetchConnector = useMemo(
    () => config.source_connectors.find((connector) => connector.id === CUSTOMS_CONNECTOR_PRESET.id)
      || config.source_connectors.find((connector) => connector.type === "fetch")
      || null,
    [config.source_connectors],
  );

  const actionSettingsConfig = actionSettingsDraft || config;

  const actionSettingsFetchConnector = useMemo(
    () => actionSettingsConfig.source_connectors.find((connector) => connector.id === CUSTOMS_CONNECTOR_PRESET.id)
      || actionSettingsConfig.source_connectors.find((connector) => connector.type === "fetch")
      || null,
    [actionSettingsConfig.source_connectors],
  );

  const actionSettingsWebhookConnector = useMemo(
    () => actionSettingsConfig.source_connectors.find((connector) => connector.type === "webhook") || null,
    [actionSettingsConfig.source_connectors],
  );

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

  const openActionSettings = () => {
    setActionSettingsDraft(cloneCaseFindingConfig(config));
    setActionSettingsName(config.action_settings_name || "");
    setIsActionSettingsOpen(true);
  };

  const closeActionSettings = () => {
    setIsActionSettingsOpen(false);
    setActionSettingsDraft(null);
    setActionSettingsName(config.action_settings_name || "");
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

      if (screeningTagFilters.length && !screeningTagFilters.some((tag) => (item.quick_tags || []).includes(tag))) {
        return false;
      }

      if (screeningCustomsFilters.length && !screeningCustomsFilters.some((value) => value === item.customs_level1 || value === item.customs_level2)) {
        return false;
      }

      if (screeningCaseTypeFilters.length && !screeningCaseTypeFilters.includes(String(item.case_type || ""))) {
        return false;
      }

      if (screeningCaseNatureFilters.length && !screeningCaseNatureFilters.includes(String(item.case_nature || ""))) {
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
  }, [remotePreviewItems, screeningCaseNatureFilters, screeningCaseTypeFilters, screeningCustomsFilters, screeningQuery, screeningSelectedOnly, screeningTagFilters, selectedRemoteIds]);

  const allScreeningRemoteSelected = useMemo(
    () => screeningRemoteItems.length > 0 && screeningRemoteItems.every((item) => selectedRemoteIds.includes(item.id)),
    [screeningRemoteItems, selectedRemoteIds],
  );

  const activeRemoteItem = useMemo(
    () => remotePreviewItems.find((item) => item.id === activeRemoteItemId) || screeningRemoteItems[0] || null,
    [activeRemoteItemId, remotePreviewItems, screeningRemoteItems],
  );

  const selectedRemoteItems = useMemo(
    () => remotePreviewItems.filter((item) => selectedRemoteIds.includes(item.id)),
    [remotePreviewItems, selectedRemoteIds],
  );

  const selectedRemoteTags = useMemo(
    () => normalizeFilterValues(activeFetchConnector?.request_params?.tags ?? [], 12),
    [activeFetchConnector?.request_params?.tags],
  );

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

  const remoteTagOptions = useMemo(
    () => Array.from(new Set([...(remotePreview?.available_tags || []), ...remotePreviewItems.flatMap((item) => item.quick_tags || []), ...selectedRemoteTags].filter(Boolean))).slice(0, 60),
    [remotePreview?.available_tags, remotePreviewItems, selectedRemoteTags],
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
      const nextConfig = { ...normalized, source_connectors: merged.connectors };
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
  }, []);

  useEffect(() => {
    if (typeof window === "undefined") return;
    try {
      const raw = window.localStorage.getItem(promptThemeStorageKey);
      if (!raw) {
        setPromptThemeWeights(DEFAULT_PROMPT_THEME_WEIGHTS);
        return;
      }
      setPromptThemeWeights(normalizePromptThemeWeights(JSON.parse(raw)));
    } catch {
      setPromptThemeWeights(DEFAULT_PROMPT_THEME_WEIGHTS);
    }
  }, [promptThemeStorageKey]);

  useEffect(() => {
    if (typeof window === "undefined") return;
    window.localStorage.setItem(promptThemeStorageKey, JSON.stringify(promptThemeWeights));
  }, [promptThemeStorageKey, promptThemeWeights]);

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
      if (typeof snapshot.screeningQuery === "string") setScreeningQuery(snapshot.screeningQuery);
      if (typeof snapshot.screeningSelectedOnly === "boolean") setScreeningSelectedOnly(snapshot.screeningSelectedOnly);
      if (Array.isArray(snapshot.screeningTagFilters)) setScreeningTagFilters(snapshot.screeningTagFilters.map(String).filter(Boolean));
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
      screeningQuery,
      screeningSelectedOnly,
      screeningTagFilters,
      screeningCustomsFilters,
      screeningCaseTypeFilters,
      screeningCaseNatureFilters,
      analysisPlanSelections,
      taskStatusFilter,
      selectedTaskIds,
      itemQuery,
      selectedItemId,
    };
    try {
      window.sessionStorage.setItem(workbenchStateStorageKey, JSON.stringify(snapshot));
    } catch {
      // 忽略浏览器存储配额或隐私模式限制。
    }
  }, [activeRemoteItemId, analysisPlanSelections, itemQuery, manualAnalysis, manualCaseInput, manualFeatureText, remotePreview, screeningCaseNatureFilters, screeningCaseTypeFilters, screeningCustomsFilters, screeningQuery, screeningSelectedOnly, screeningTagFilters, selectedItemId, selectedRemoteIds, selectedTaskIds, sourceMode, taskStatusFilter, workbenchStateStorageKey, workflowStep]);

  useEffect(() => {
    if (!remotePreviewItems.length) {
      setActiveRemoteItemId(null);
      return;
    }
    setActiveRemoteItemId((current) => (
      current && remotePreviewItems.some((item) => item.id === current)
        ? current
        : (screeningRemoteItems[0]?.id || remotePreviewItems[0].id)
    ));
  }, [remotePreviewItems, screeningRemoteItems]);

  useEffect(() => {
    setScreeningTagFilters((current) => current.filter((value) => remoteTagOptions.includes(value)));
    setScreeningCustomsFilters((current) => current.filter((value) => remoteCustomsOptions.includes(value)));
    setScreeningCaseTypeFilters((current) => current.filter((value) => remoteCaseTypeOptions.includes(value)));
    setScreeningCaseNatureFilters((current) => current.filter((value) => remoteCaseNatureOptions.includes(value)));
  }, [remoteCaseNatureOptions, remoteCaseTypeOptions, remoteCustomsOptions, remoteTagOptions]);

  useEffect(() => {
    void loadOverview();
  }, [reloadToken, username]);

  useEffect(() => {
    const timer = window.setInterval(() => {
      void loadOverview({ silent: true });
    }, 8000);
    return () => {
      window.clearInterval(timer);
    };
  }, [username, selectedItemId, itemQuery]);

  useEffect(() => {
    setSelectedTaskIds((prev) => prev.filter((taskId) => tasks.some((task) => task.id === taskId && ["draft", "updated", "failed"].includes(String(task.status || "").toLowerCase()))));
  }, [tasks]);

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
      showFlashNotice("以案找案配置已保存", "success");
    } catch (error) {
      setMessage(error instanceof Error ? error.message : "配置保存失败");
    } finally {
      setIsSaving(false);
    }
  };

  const saveActionSettings = async () => {
    const draft = actionSettingsDraft ? cloneCaseFindingConfig(actionSettingsDraft) : cloneCaseFindingConfig(config);
    const nextConfig = {
      ...draft,
      action_settings_name: actionSettingsName.trim(),
    };
    setIsSaving(true);
    setMessage("");
    try {
      const merged = mergePresetConnectors(nextConfig.source_connectors);
      const persisted = await persistConfig({ ...nextConfig, source_connectors: merged.connectors });
      setConfig(persisted);
      setIsActionSettingsOpen(false);
      setActionSettingsDraft(null);
      showFlashNotice(actionSettingsName.trim() ? `行动方案“${actionSettingsName.trim()}”已保存` : "行动设置已保存", "success");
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
      const response = await fetch(API_URLS.CASE_FINDING_INGEST, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          username,
          session_id: sessionId || undefined,
          source_id: "manual-text",
          item: manualAnalysis.item,
          analysis: manualAnalysis,
          selected_database_sources: selectedDatabaseSources,
          prompt_theme_weights: promptThemeWeights,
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
      setScreeningTagFilters([]);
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
        setMessage("没有符合条件的案件。请调整关键词、海关、类别、标签或页码后重新查询。");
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

  const updatePromptThemeWeight = (themeId: PromptThemeKey, value: number) => {
    setPromptThemeWeights((prev) => ({
      ...prev,
      [themeId]: Math.max(0, Math.min(200, Math.round(value))),
    }));
  };

  const resetPromptThemeWeights = () => {
    setPromptThemeWeights(DEFAULT_PROMPT_THEME_WEIGHTS);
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

  const applyRemoteCaseAsSource = (item: RemoteCasePreviewItem, blueprint?: PromptBlueprint) => {
    const nextBlueprint = blueprint || buildPreviewCaseSourceBlueprint(item, {
      dataSources: selectedDatabaseSourceLabels,
      analysisPrinciples,
      promptThemeWeights,
      selectedPlanOptions: getSelectedAnalysisPlanOptions(getRemotePlanTargetKey(item.id)),
    });
    pushPromptToNextStep(nextBlueprint.promptText, "已将分析方案送入主分析输入框");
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
              session_id: sessionId || undefined,
              source_id: activeFetchConnector?.id || item.source_id || "remote-preview",
              item: item.item,
              analysis: item.analysis,
              selected_database_sources: selectedDatabaseSources,
              prompt_theme_weights: promptThemeWeights,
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
      setMessage("");
      showFlashNotice(`已导入 ${importedCount} 条案件${skipNote}，失败 ${failedCount} 条`, failedCount ? "info" : "success");
      if (generatedHypotheses || generatedTasks) {
        setMessage(`新增假设 ${generatedHypotheses} 条、任务 ${generatedTasks} 条，可在分析进度页查看。`);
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
  const workflowIndex = Math.max(0, WORKFLOW_STEPS.findIndex((step) => step.id === workflowStep));

  const monitorTasks = tasks.length ? tasks : (overview?.latest_tasks || []);
  const taskStatusCounts = useMemo(() => {
    const counts: Record<TaskStatusFilter, number> = { all: monitorTasks.length, draft: 0, queued: 0, running: 0, completed: 0, failed: 0 };
    monitorTasks.forEach((task) => {
      const normalized = String(task.status || "").toLowerCase();
      if (normalized === "new") counts.queued += 1;
      else if (normalized === "updated") counts.draft += 1;
      else if (["draft", "queued", "running", "completed", "failed"].includes(normalized)) counts[normalized as TaskStatusFilter] += 1;
    });
    return counts;
  }, [monitorTasks]);
  const filteredMonitorTasks = useMemo(() => {
    if (taskStatusFilter === "all") return monitorTasks;
    return monitorTasks.filter((task) => {
      const normalized = String(task.status || "").toLowerCase();
      if (taskStatusFilter === "queued") return normalized === "queued" || normalized === "new";
      if (taskStatusFilter === "draft") return normalized === "draft" || normalized === "updated";
      return normalized === taskStatusFilter;
    });
  }, [monitorTasks, taskStatusFilter]);
  const queueSelectableTasks = filteredMonitorTasks.filter((task) => ["draft", "failed", "updated"].includes(String(task.status || "").toLowerCase()));

  const buildTaskPrompt = (task: CaseFindingTask) => [
    `# 核查任务：${task.title}`,
    task.case_title ? `关联案件：${task.case_title}` : "关联案件：未记录",
    `任务目标：${task.target || "未记录"}`,
    `执行目标：${task.objective || "未记录"}`,
    `优先级：${task.priority}`,
    task.progress_label ? `当前进度：${task.progress_label}` : "",
    task.result_summary ? `已有结果：${task.result_summary}` : "",
    "请基于当前已连接数据源继续推进该核查任务，优先输出可执行查询路径、字段抓手、验证阈值、证据表和下一步处置建议。",
  ].filter(Boolean).join("\n");

  const pushTaskToNextStep = (task: CaseFindingTask) => {
    if (!onApplyManualCaseAnalysis) {
      setMessage("当前入口未挂载下游回调，暂无法推送任务");
      return;
    }
    onApplyManualCaseAnalysis(buildTaskPrompt(task));
    setMessage("");
    showFlashNotice("分析任务已送入主分析输入框", "success");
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
      showFlashNotice(`已推送 ${succeeded} 个任务到作业队列${failed ? `，失败 ${failed} 个` : ""}`, failed ? "info" : "success");
    } finally {
      setIsEnqueueingTasks(false);
    }
  };

  const refreshOverview = async () => {
    await loadOverview();
    showFlashNotice("工作台状态已刷新", "success");
  };

  const applySelectedCaseAsSource = (blueprint?: PromptBlueprint) => {
    if (!selectedItemDetail) {
      setMessage("请先选择案件后再发送分析方案");
      return;
    }
    const nextBlueprint = blueprint || buildCaseSourceBlueprint(selectedItemDetail, {
      dataSources: selectedDatabaseSourceLabels,
      analysisPrinciples,
      promptThemeWeights,
      selectedPlanOptions: getSelectedAnalysisPlanOptions(`local:${selectedItemDetail.id}`),
    });
    pushPromptToNextStep(nextBlueprint.promptText, "已将分析方案送入主分析输入框");
  };

  const applyPromptPreviewTarget = () => {
    if (!promptPreviewTarget || !promptPreviewBlueprint) return;
    if (promptPreviewTarget.kind === "remote") {
      applyRemoteCaseAsSource(promptPreviewTarget.item, promptPreviewBlueprint);
      return;
    }
    applySelectedCaseAsSource(promptPreviewBlueprint);
  };

  const activeRemotePromptBlueprint = activeRemoteItem
    ? buildPreviewCaseSourceBlueprint(activeRemoteItem, {
        dataSources: selectedDatabaseSourceLabels,
        analysisPrinciples,
        promptThemeWeights,
        selectedPlanOptions: getSelectedAnalysisPlanOptions(getRemotePlanTargetKey(activeRemoteItem.id)),
      })
    : null;

  const visibleTargetRemoteItems = selectedRemoteItems.length ? selectedRemoteItems : remotePreviewItems;

  const activePlanRemoteItem = useMemo(
    () => selectedRemoteItems.find((item) => item.id === activeRemoteItem?.id) || selectedRemoteItems[0] || activeRemoteItem,
    [activeRemoteItem, selectedRemoteItems],
  );

  const activePlanRemoteBlueprint = activePlanRemoteItem
    ? buildPreviewCaseSourceBlueprint(activePlanRemoteItem, {
        dataSources: selectedDatabaseSourceLabels,
        analysisPrinciples,
        promptThemeWeights,
        selectedPlanOptions: getSelectedAnalysisPlanOptions(getRemotePlanTargetKey(activePlanRemoteItem.id)),
      })
    : null;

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

  const pushManualAnalysisPlan = () => {
    pushPromptToNextStep(buildManualAnalysisPlanPrompt(), "已将人工案情分析方案送入主分析输入框");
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

  const renderWorkflowActions = () => {
    if (workflowStep === "source") {
      if (sourceMode === "remote") {
        return (
          <>
            <Button onClick={() => void previewRemoteCases()} disabled={isPreviewingRemote || !activeFetchConnector?.url?.trim()}>
              {isPreviewingRemote ? <Loader2 className="mr-2 h-3.5 w-3.5 animate-spin" /> : <Search className="mr-2 h-3.5 w-3.5" />}
              查询案件
            </Button>
            {activeRemoteItem ? (
              <Button
                variant="outline"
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
            ) : null}
            <Button variant="outline" onClick={() => setWorkflowStep("screening")} disabled={!remotePreviewItems.length}>
              形成目标任务
              <ArrowRight className="ml-2 h-4 w-4" />
            </Button>
          </>
        );
      }
      return (
        <>
          <Button onClick={analyzeManualCase} disabled={isAnalyzingManualCase || manualCaseInput.trim().length === 0}>
            {isAnalyzingManualCase ? <Loader2 className="mr-2 h-3.5 w-3.5 animate-spin" /> : <Send className="mr-2 h-3.5 w-3.5" />}
            提交解析
          </Button>
          <Button variant="outline" onClick={() => setWorkflowStep("screening")} disabled={!manualAnalysis}>
            形成目标任务
            <ArrowRight className="ml-2 h-4 w-4" />
          </Button>
        </>
      );
    }

    if (workflowStep === "screening") {
      return (
        <>
          <Button variant="outline" onClick={() => setWorkflowStep("ingest")} disabled={sourceMode === "remote" ? !selectedRemoteItems.length : !manualAnalysis?.item}>
            制定分析方案
            <ArrowRight className="ml-2 h-4 w-4" />
          </Button>
        </>
      );
    }

    if (workflowStep === "ingest") {
      return (
        <>
          {sourceMode === "remote" ? (
            <>
              <Button onClick={() => void importRemoteCases(selectedRemoteItems)} disabled={isImportingRemoteCases || !selectedRemoteItems.length}>
                <Inbox className="mr-2 h-3.5 w-3.5" />
                导入本地生成任务
              </Button>
            </>
          ) : (
            <Button onClick={ingestPayload} disabled={isIngesting || !manualAnalysis?.item}>
              {isIngesting ? <Loader2 className="mr-2 h-3.5 w-3.5 animate-spin" /> : <Inbox className="mr-2 h-3.5 w-3.5" />}
              入库并生成任务
            </Button>
          )}
          <Button variant="outline" onClick={() => setWorkflowStep("analysis")}>
            查看分析进度
            <ArrowRight className="ml-2 h-4 w-4" />
          </Button>
        </>
      );
    }

    return (
      <>
        <Button onClick={() => void enqueueTasks(selectedTaskIds)} disabled={!selectedTaskIds.length || isEnqueueingTasks}>
          {isEnqueueingTasks ? <Loader2 className="mr-2 h-3.5 w-3.5 animate-spin" /> : <ListChecks className="mr-2 h-3.5 w-3.5" />}
          推送作业队列
        </Button>
      </>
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
      <div className="shrink-0 px-1 pb-4">
        <div className="overflow-hidden rounded-[28px] border border-slate-200 bg-[radial-gradient(circle_at_top_left,_rgba(8,145,178,0.18),_transparent_34%),radial-gradient(circle_at_top_right,_rgba(245,158,11,0.14),_transparent_28%),linear-gradient(135deg,#ffffff_0%,#f8fafc_48%,#ecfeff_100%)] dark:border-slate-800 dark:bg-[radial-gradient(circle_at_top_left,_rgba(6,182,212,0.22),_transparent_32%),radial-gradient(circle_at_top_right,_rgba(245,158,11,0.12),_transparent_24%),linear-gradient(135deg,#020617_0%,#0f172a_48%,#082f49_100%)]">
          <div className="p-4 sm:p-5">
            <div className="flex flex-col gap-4 xl:flex-row xl:items-start xl:justify-between">
              <div className="max-w-4xl min-w-0 flex-1">
                <div className="flex flex-wrap items-center gap-2 text-cyan-700 dark:text-cyan-300">
                  <h2 className="flex items-center gap-2 text-2xl font-semibold leading-tight text-slate-950 dark:text-slate-50">
                    <Workflow className="h-5 w-5 text-cyan-600" />
                    筛案、读案、识案、破案
                  </h2>
                  <HintTooltip content="可从远端案件池按标签和字段筛选案件，也可人工录入案情；形成目标任务后，为每个目标选择分析方案并查看队列进度。" />
                </div>
                <div className="mt-3 text-sm leading-6 text-slate-600 dark:text-slate-300">
                  围绕案源查询、目标任务形成、分析方案制定和进度查看，完成案件筛选、阅读、方案选择与后续分析。
                </div>
              </div>
              <div className="w-full xl:max-w-[560px] space-y-3">
                <div className="flex flex-wrap justify-end gap-2">
                  <Button variant="outline" size="sm" onClick={() => void refreshOverview()} disabled={isLoading}>
                    {isLoading ? <Loader2 className="mr-2 h-3.5 w-3.5 animate-spin" /> : <RefreshCw className="mr-2 h-3.5 w-3.5" />}
                    刷新
                  </Button>
                  <Button variant="outline" size="sm" onClick={openActionSettings}>
                    <Settings2 className="mr-2 h-3.5 w-3.5" />
                    行动设置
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
                  { idle: "border-sky-200 bg-sky-50/70 hover:bg-sky-50", active: "border-sky-700 bg-sky-700 text-white shadow-md ring-2 ring-sky-300", done: "border-sky-300 bg-sky-50", numIdle: "border-sky-200 bg-white text-sky-700", numActive: "border-white/70 bg-white text-sky-700", text: "text-sky-900", activeText: "text-white" },
                  { idle: "border-amber-200 bg-amber-50/70 hover:bg-amber-50", active: "border-amber-700 bg-amber-700 text-white shadow-md ring-2 ring-amber-300", done: "border-amber-300 bg-amber-50", numIdle: "border-amber-200 bg-white text-amber-700", numActive: "border-white/70 bg-white text-amber-700", text: "text-amber-900", activeText: "text-white" },
                  { idle: "border-emerald-200 bg-emerald-50/70 hover:bg-emerald-50", active: "border-emerald-700 bg-emerald-700 text-white shadow-md ring-2 ring-emerald-300", done: "border-emerald-300 bg-emerald-50", numIdle: "border-emerald-200 bg-white text-emerald-700", numActive: "border-white/70 bg-white text-emerald-700", text: "text-emerald-900", activeText: "text-white" },
                  { idle: "border-violet-200 bg-violet-50/70 hover:bg-violet-50", active: "border-violet-700 bg-violet-700 text-white shadow-md ring-2 ring-violet-300", done: "border-violet-300 bg-violet-50", numIdle: "border-violet-200 bg-white text-violet-700", numActive: "border-white/70 bg-white text-violet-700", text: "text-violet-900", activeText: "text-white" },
                ][index] || { idle: "", active: "", done: "", numIdle: "", numActive: "", text: "", activeText: "" };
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
                        <div className={`truncate text-sm font-semibold ${isActive ? palette.activeText : palette.text}`}>{step.title}</div>
                      </div>
                      {isActive ? (
                        <span className="shrink-0 rounded-full bg-white/20 px-1.5 py-0.5 text-[10px] font-medium text-white">当前</span>
                      ) : null}
                    </div>
                  </button>
                );
              })}
            </div>
            <div className="mt-3 flex flex-col gap-3 rounded-2xl border border-white/70 bg-white/85 px-3 py-3 shadow-sm backdrop-blur dark:border-slate-800/80 dark:bg-slate-950/70 lg:flex-row lg:items-center lg:justify-between">
              <div className="min-w-0 text-xs leading-5 text-slate-500 dark:text-slate-400">
                <span className="font-semibold text-slate-800 dark:text-slate-100">当前步骤：</span>
                {WORKFLOW_STEPS.find((step) => step.id === workflowStep)?.title || "选择案源"}
                <span className="mx-2 text-slate-300 dark:text-slate-700">/</span>
                {WORKFLOW_STEPS.find((step) => step.id === workflowStep)?.hint || ""}
              </div>
              <div className="flex flex-wrap gap-2 lg:justify-end">{renderWorkflowActions()}</div>
            </div>
          </div>
        </div>
      </div>

      <Dialog open={isActionSettingsOpen} onOpenChange={(open) => { if (open) openActionSettings(); else closeActionSettings(); }}>
        <DialogContent className="flex max-h-[88vh] max-w-none flex-col overflow-hidden p-0" style={{ width: "70vw", maxWidth: "70vw" }}>
          <DialogHeader className="shrink-0 border-b border-slate-200 px-6 py-4 dark:border-slate-800">
            <DialogTitle className="flex items-center gap-2 text-base">
              <Settings2 className="h-4 w-4 text-cyan-600" />
              行动设置
            </DialogTitle>
            <DialogDescription>
              管理案件接口、外部逐案推送入口、执行策略和交付方式。保存时可填写方案名称；关闭则丢弃本次未保存改动。
            </DialogDescription>
          </DialogHeader>

          <div className="min-h-0 flex-1 overflow-y-auto px-6 py-5">
            <div className="grid gap-4 2xl:grid-cols-[minmax(360px,0.85fr)_minmax(0,1.15fr)]">
              <div className="space-y-4">
                <div className="rounded-2xl border border-slate-200 bg-white p-4 dark:border-slate-800 dark:bg-gray-950">
                  <div className="flex items-center gap-2 text-sm font-semibold text-slate-900 dark:text-slate-100">
                    <Save className="h-4 w-4 text-cyan-600" />
                    方案名称
                  </div>
                  <Input className="mt-3 h-9" value={actionSettingsName} onChange={(event) => setActionSettingsName(event.target.value)} placeholder="例如：广州低报风险筛案方案" />
                  <div className="mt-2 text-xs leading-5 text-slate-500 dark:text-slate-400">不填写名称也可以直接保存为当前默认行动设置。</div>
                </div>

                <div className="rounded-2xl border border-slate-200 bg-white p-4 dark:border-slate-800 dark:bg-gray-950">
                  <div className="flex items-center gap-2 text-sm font-semibold text-slate-900 dark:text-slate-100">
                    <Database className="h-4 w-4 text-cyan-600" />
                    案件接口地址
                  </div>
                  {actionSettingsFetchConnector ? (
                    <div className="mt-3 space-y-3">
                      <div>
                        <Label className="text-xs">远端案件池接口</Label>
                        <Input className="mt-1 h-9" value={actionSettingsFetchConnector.url || ""} onChange={(event) => updateActionDraftConnector(actionSettingsFetchConnector.id, { url: event.target.value })} placeholder="http://localhost:8012/api/integration/deepanalyze/cases" />
                      </div>
                      <div className="grid gap-3 sm:grid-cols-2">
                        <div>
                          <Label className="text-xs">默认页大小</Label>
                          <Input className="mt-1 h-9" type="number" min={1} max={200} value={String(actionSettingsFetchConnector.request_params?.page_size || 20)} onChange={(event) => setActionDraftFetchConnectorRequestParam("page_size", Math.min(200, Math.max(1, Number(event.target.value || 20))))} />
                        </div>
                        <div>
                          <Label className="text-xs">拉取批量</Label>
                          <Input className="mt-1 h-9" type="number" min={1} max={100} value={String(actionSettingsFetchConnector.batch_size || 10)} onChange={(event) => updateActionDraftConnector(actionSettingsFetchConnector.id, { batch_size: Math.min(100, Math.max(1, Number(event.target.value || 10))) })} />
                        </div>
                      </div>
                      <label className="flex items-center justify-between rounded-xl border border-slate-200 px-3 py-2 text-xs dark:border-slate-800">
                        启用该案件池
                        <Switch checked={Boolean(actionSettingsFetchConnector.enabled)} onCheckedChange={(checked) => updateActionDraftConnector(actionSettingsFetchConnector.id, { enabled: Boolean(checked) })} />
                      </label>
                    </div>
                  ) : (
                    <div className="mt-3 rounded-xl border border-dashed border-slate-300 p-4 text-sm text-slate-500 dark:border-slate-700 dark:text-slate-400">暂无拉取型连接器。</div>
                  )}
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
                      <Label className="text-xs">执行方式</Label>
                      <Select value={actionSettingsConfig.automation_mode} onValueChange={(value) => updateActionSettingsDraft((current) => ({ ...current, automation_mode: value }))}>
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
                      <Input className="mt-1 h-9" value={actionSettingsConfig.outputs.output_dir} disabled={!actionSettingsConfig.enabled} onChange={(event) => updateActionSettingsDraft((current) => ({ ...current, outputs: { ...current.outputs, output_dir: event.target.value } }))} />
                    </div>
                    <div>
                      <Label className="text-xs">报告保存目录</Label>
                      <Input className="mt-1 h-9" value={actionSettingsConfig.outputs.delivery_dir} disabled={!actionSettingsConfig.enabled} onChange={(event) => updateActionSettingsDraft((current) => ({ ...current, outputs: { ...current.outputs, delivery_dir: event.target.value } }))} />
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
                      自动入队
                      <Switch checked={actionSettingsConfig.queue.auto_enqueue} disabled={!actionSettingsConfig.enabled} onCheckedChange={(checked) => updateActionSettingsDraft((current) => ({ ...current, queue: { ...current.queue, auto_enqueue: Boolean(checked) } }))} />
                    </label>
                    <label className="flex items-center justify-between rounded-xl border border-slate-200 px-3 py-2 dark:border-slate-800">
                      自动输出任务单
                      <Switch checked={actionSettingsConfig.outputs.auto_export_plan} disabled={!actionSettingsConfig.enabled} onCheckedChange={(checked) => updateActionSettingsDraft((current) => ({ ...current, outputs: { ...current.outputs, auto_export_plan: Boolean(checked) } }))} />
                    </label>
                    <label className="flex items-center justify-between rounded-xl border border-slate-200 px-3 py-2 dark:border-slate-800">
                      完成后清理当前分析区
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
            <Button onClick={() => void saveActionSettings()} disabled={isSaving}>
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
            <DialogTitle className="flex items-center gap-2 text-base">
              <CircleHelp className="h-4 w-4 text-cyan-600" />
              推送前 Prompt 预览
            </DialogTitle>
            <DialogDescription>
              {promptPreviewTarget?.kind === "remote" ? "远端案件" : "本地案件"}将在这里按“共通骨架 + 专题增强”展示。可先调节专题权重，再决定是否推送到首页主分析区。
            </DialogDescription>
          </DialogHeader>

          <div className="grid min-h-0 flex-1 gap-0 xl:grid-cols-[minmax(420px,0.58fr)_minmax(0,1.42fr)]">
            <div className="min-h-0 overflow-y-auto border-b border-slate-200 px-5 py-5 dark:border-slate-800 xl:border-b-0 xl:border-r">
              <div className="space-y-4">
                <div className="rounded-2xl border border-slate-200 bg-slate-50/80 p-4 dark:border-slate-800 dark:bg-slate-900/60">
                  <div className="flex items-start justify-between gap-3">
                    <div>
                      <div className="text-sm font-semibold text-slate-900 dark:text-slate-100">专题视角权重</div>
                      <div className="mt-1 text-xs leading-6 text-slate-500 dark:text-slate-400">
                        100% 为基准；向下压低可弱化该专题，向上提升可把它作为更积极的候选视角，但不会替代共通的主体挖掘、行为挖掘与逻辑核验。
                      </div>
                    </div>
                    <Button variant="outline" size="sm" onClick={resetPromptThemeWeights}>重置默认</Button>
                  </div>
                  <div className="mt-4 space-y-3">
                    {PROMPT_THEME_DEFINITIONS.map((theme) => (
                      <div key={theme.id} className="rounded-xl border border-slate-200 bg-white px-3 py-3 dark:border-slate-800 dark:bg-gray-950">
                        <div className="flex items-start justify-between gap-3">
                          <div>
                            <div className="text-sm font-medium text-slate-900 dark:text-slate-100">{theme.label}</div>
                            <div className="mt-1 text-[11px] leading-5 text-slate-500 dark:text-slate-400">{theme.description}</div>
                          </div>
                          <Badge variant="outline">{promptThemeWeights[theme.id]}%</Badge>
                        </div>
                        <div className="mt-3">
                          <input
                            type="range"
                            min={0}
                            max={200}
                            step={5}
                            aria-label={`${theme.label} 权重`}
                            value={promptThemeWeights[theme.id]}
                            onChange={(event) => updatePromptThemeWeight(theme.id, Number(event.target.value))}
                            className="h-2 w-full cursor-pointer accent-cyan-600"
                          />
                          <div className="mt-1 flex justify-between text-[10px] text-slate-400 dark:text-slate-500">
                            <span>抑制 0%</span>
                            <span>基准 100%</span>
                            <span>强化 200%</span>
                          </div>
                        </div>
                      </div>
                    ))}
                  </div>
                </div>

                <div className="rounded-2xl border border-slate-200 bg-slate-50/80 p-4 dark:border-slate-800 dark:bg-slate-900/60">
                  <div className="text-sm font-semibold text-slate-900 dark:text-slate-100">专题候选评分</div>
                  <div className="mt-1 text-xs leading-6 text-slate-500 dark:text-slate-400">
                    分数由案件信号与当前权重共同决定。高分表示该专题更值得作为增强视角，但不会替代共通骨架。
                  </div>
                  <div className="mt-4 space-y-3">
                    {(promptPreviewBlueprint?.thematicCandidates || []).map((candidate) => (
                      <div key={candidate.id} className={`rounded-xl border px-3 py-3 ${candidate.active ? "border-cyan-300 bg-cyan-50/70 dark:border-cyan-800 dark:bg-cyan-950/30" : "border-slate-200 bg-white dark:border-slate-800 dark:bg-gray-950"}`}>
                        <div className="flex items-start justify-between gap-3">
                          <div>
                            <div className="flex items-center gap-2 text-sm font-medium text-slate-900 dark:text-slate-100">
                              {candidate.label}
                              {candidate.active ? <Badge variant="outline">已入选</Badge> : null}
                            </div>
                            <div className="mt-1 text-[11px] leading-5 text-slate-500 dark:text-slate-400">{candidate.description}</div>
                          </div>
                          <div className="text-right text-[11px] leading-5 text-slate-500 dark:text-slate-400">
                            <div>信号 {candidate.baseScore}</div>
                            <div>优先级 {candidate.priorityScore}</div>
                            <div>权重 {candidate.weight}%</div>
                          </div>
                        </div>
                        <div className="mt-3 space-y-1 text-[11px] leading-5 text-slate-600 dark:text-slate-300">
                          {candidate.matchedSignals.length ? candidate.matchedSignals.map((signal) => (
                            <div key={`${candidate.id}-${signal}`} className="rounded-md border border-slate-200 bg-slate-50 px-2 py-1 dark:border-slate-800 dark:bg-slate-900/70">{signal}</div>
                          )) : <div className="rounded-md border border-dashed border-slate-200 px-2 py-1 text-slate-400 dark:border-slate-800 dark:text-slate-500">当前未命中明显案件信号，仅保留权重调节影响。</div>}
                        </div>
                      </div>
                    ))}
                  </div>
                </div>
              </div>
            </div>

            <div className="min-h-0 overflow-y-auto px-5 py-5">
              {promptPreviewBlueprint ? (
                <div className="space-y-4">
                  <div className="rounded-2xl border border-slate-200 bg-slate-50/80 p-4 dark:border-slate-800 dark:bg-slate-900/60">
                    <div className="text-sm font-semibold text-slate-900 dark:text-slate-100">共通骨架</div>
                    <div className="mt-4 grid gap-4 lg:grid-cols-2">
                      <div className="rounded-xl border border-slate-200 bg-white p-3 dark:border-slate-800 dark:bg-gray-950">
                        <div className="text-xs font-semibold uppercase tracking-[0.16em] text-slate-500 dark:text-slate-400">案件锚点</div>
                        <div className="mt-2 space-y-1 text-xs leading-6 text-slate-700 dark:text-slate-200">
                          {promptPreviewBlueprint.anchorLines.map((line) => <div key={line}>{line}</div>)}
                        </div>
                      </div>
                      <div className="rounded-xl border border-slate-200 bg-white p-3 dark:border-slate-800 dark:bg-gray-950">
                        <div className="text-xs font-semibold uppercase tracking-[0.16em] text-slate-500 dark:text-slate-400">本轮任务目标</div>
                        <div className="mt-2 space-y-1 text-xs leading-6 text-slate-700 dark:text-slate-200">
                          {numberedLines(promptPreviewBlueprint.goalLines).map((line) => <div key={line}>{line}</div>)}
                        </div>
                      </div>
                      <div className="rounded-xl border border-slate-200 bg-white p-3 dark:border-slate-800 dark:bg-gray-950">
                        <div className="text-xs font-semibold uppercase tracking-[0.16em] text-slate-500 dark:text-slate-400">数据约束与抓手</div>
                        <div className="mt-2 space-y-1 text-xs leading-6 text-slate-700 dark:text-slate-200">
                          {promptPreviewBlueprint.constraintLines.map((line) => <div key={line}>{line}</div>)}
                        </div>
                      </div>
                      <div className="rounded-xl border border-slate-200 bg-white p-3 dark:border-slate-800 dark:bg-gray-950">
                        <div className="text-xs font-semibold uppercase tracking-[0.16em] text-slate-500 dark:text-slate-400">分析方法与思路</div>
                        <div className="mt-2 space-y-1 text-xs leading-6 text-slate-700 dark:text-slate-200">
                          {numberedLines(promptPreviewBlueprint.methodLines).map((line) => <div key={line}>{line}</div>)}
                        </div>
                      </div>
                    </div>
                  </div>

                  <div className="grid gap-4 lg:grid-cols-2">
                    <div className="rounded-2xl border border-slate-200 bg-white p-4 dark:border-slate-800 dark:bg-gray-950">
                      <div className="text-sm font-semibold text-slate-900 dark:text-slate-100">共通深挖要求</div>
                      <div className="mt-3 space-y-2 text-xs leading-6 text-slate-700 dark:text-slate-200">
                        {numberedLines(promptPreviewBlueprint.commonDeepDiveLines).map((line) => (
                          <div key={line} className="rounded-xl border border-slate-200 bg-slate-50 px-3 py-2 dark:border-slate-800 dark:bg-slate-900/60">{line}</div>
                        ))}
                      </div>
                    </div>
                    <div className="rounded-2xl border border-slate-200 bg-white p-4 dark:border-slate-800 dark:bg-gray-950">
                      <div className="text-sm font-semibold text-slate-900 dark:text-slate-100">执行原则与首轮输出</div>
                      <div className="mt-3 space-y-2 text-xs leading-6 text-slate-700 dark:text-slate-200">
                        {numberedLines(promptPreviewBlueprint.executionPrinciples).map((line) => (
                          <div key={line} className="rounded-xl border border-slate-200 bg-slate-50 px-3 py-2 dark:border-slate-800 dark:bg-slate-900/60">{line}</div>
                        ))}
                        {numberedLines(promptPreviewBlueprint.outputLines).map((line) => (
                          <div key={line} className="rounded-xl border border-cyan-200 bg-cyan-50 px-3 py-2 dark:border-cyan-900 dark:bg-cyan-950/30">{line}</div>
                        ))}
                      </div>
                    </div>
                  </div>

                  <div className="rounded-2xl border border-slate-200 bg-white p-4 dark:border-slate-800 dark:bg-gray-950">
                    <div className="text-sm font-semibold text-slate-900 dark:text-slate-100">最终推送 Prompt</div>
                    <div className="mt-1 text-xs leading-6 text-slate-500 dark:text-slate-400">
                      这里展示真正会送进首页主输入框的内容。左侧权重变化后，这里的专题增强视角会实时刷新。
                    </div>
                    <Textarea readOnly value={promptPreviewBlueprint.promptText} className="mt-3 min-h-[520px] text-xs leading-6" />
                  </div>
                </div>
              ) : null}
            </div>
          </div>

          <DialogFooter className="shrink-0 border-t border-slate-200 px-6 py-4 dark:border-slate-800">
            <Button variant="outline" onClick={() => setPromptPreviewTarget(null)}>关闭</Button>
            <Button onClick={applyPromptPreviewTarget} disabled={!promptPreviewBlueprint || !onApplyManualCaseAnalysis}>
              <Send className="mr-2 h-4 w-4" />
              使用当前权重并推送
            </Button>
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
        <div className="space-y-4">
          <section className="space-y-4">
            {workflowStep === "source" ? (
            <div className="rounded-2xl border border-cyan-300 bg-cyan-50/40 p-4 shadow-sm dark:border-cyan-800 dark:bg-cyan-950/20">
              <div className="grid gap-3 sm:grid-cols-2">
                <button
                  type="button"
                  onClick={() => { setSourceMode("remote"); setWorkflowStep("source"); }}
                  title="按标签、字段、海关和案件类别筛选远端案件。"
                  className={`rounded-2xl border px-4 py-3 text-left transition ${sourceMode === "remote" ? "border-cyan-500 bg-cyan-700 text-white shadow-md" : "border-slate-200 bg-white/75 dark:border-slate-800 dark:bg-slate-950/40"}`}
                >
                  <div className={`flex items-center gap-2 text-sm font-semibold ${sourceMode === "remote" ? "text-white" : "text-slate-900 dark:text-slate-100"}`}>
                    <CalendarClock className="h-4 w-4" />
                    远端案件池
                  </div>
                </button>
                <button
                  type="button"
                  onClick={() => { setSourceMode("manual"); setWorkflowStep("source"); setIsManualCaseDialogOpen(true); }}
                  title="手动粘贴案情原文，生成结构化线索并继续推进。"
                  className={`rounded-2xl border px-4 py-3 text-left transition ${sourceMode === "manual" ? "border-cyan-500 bg-cyan-700 text-white shadow-md" : "border-slate-200 bg-white/75 dark:border-slate-800 dark:bg-slate-950/40"}`}
                >
                  <div className={`flex items-center gap-2 text-sm font-semibold ${sourceMode === "manual" ? "text-white" : "text-slate-900 dark:text-slate-100"}`}>
                    <PenSquare className="h-4 w-4" />
                    人工录入案情
                  </div>
                </button>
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
                          <Label className="text-xs">关键词</Label>
                          <Input className="mt-1 h-9" value={String(activeFetchConnector.request_params?.query || "")} onChange={(event) => setFetchConnectorRequestParam("query", event.target.value)} placeholder="标题、案件号、正文关键词" />
                        </div>
                        <MultiSelectFilter label="直属海关" options={remoteCustomsOptions} selectedValues={selectedRemoteCustoms} onChange={(values) => setFetchConnectorRequestParam("customs_level1", values)} />
                        <MultiSelectFilter label="案件类型" options={remoteCaseTypeOptions} selectedValues={selectedRemoteCaseTypes} onChange={(values) => setFetchConnectorRequestParam("case_type", values)} />
                        <MultiSelectFilter label="案件性质" options={remoteCaseNatureOptions} selectedValues={selectedRemoteCaseNatures} onChange={(values) => setFetchConnectorRequestParam("case_nature", values)} />
                        <MultiSelectFilter label="标签筛选" options={remoteTagOptions} selectedValues={selectedRemoteTags} onChange={(values) => setFetchConnectorRequestParam("tags", values)} />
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
                        <div className="flex flex-wrap items-center justify-between gap-2 text-xs text-slate-600 dark:text-slate-300">
                          <div>第 {remotePreview.page} 页，共 {remotePreview.total} 条，当前显示 {screeningRemoteItems.length} 条；源 {remotePreview.source || activeFetchConnector.name}</div>
                          <div className="flex flex-wrap gap-2">
                            <Button variant={screeningSelectedOnly ? "default" : "outline"} size="sm" onClick={() => setScreeningSelectedOnly((prev) => !prev)}>{screeningSelectedOnly ? "显示全部" : "只看已勾选"}</Button>
                            <Button variant="outline" size="sm" onClick={() => toggleSelectAllRemoteCases(screeningRemoteItems)} disabled={!screeningRemoteItems.length}>{allScreeningRemoteSelected ? "清空当前筛选" : "全选当前筛选"}</Button>
                            <Badge variant="outline">已勾选 {selectedRemoteIds.length}</Badge>
                          </div>
                        </div>
                        <div className="mt-3 flex flex-wrap items-center gap-2">
                          <div className="relative min-w-[240px] flex-1">
                            <Search className="pointer-events-none absolute left-3 top-1/2 h-3.5 w-3.5 -translate-y-1/2 text-slate-400" />
                            <Input className="h-8 pl-8 text-xs" value={screeningQuery} onChange={(event) => setScreeningQuery(event.target.value)} placeholder="在当前结果中按标题、摘要、案号、海关或标签筛选" />
                          </div>
                          <MultiSelectFilter label="结果标签" options={remoteTagOptions} selectedValues={screeningTagFilters} placeholder="全部标签" onChange={setScreeningTagFilters} />
                          <MultiSelectFilter label="结果海关" options={remoteCustomsOptions} selectedValues={screeningCustomsFilters} placeholder="全部海关" onChange={setScreeningCustomsFilters} />
                          <MultiSelectFilter label="结果类型" options={remoteCaseTypeOptions} selectedValues={screeningCaseTypeFilters} placeholder="全部类型" onChange={setScreeningCaseTypeFilters} />
                          <MultiSelectFilter label="结果性质" options={remoteCaseNatureOptions} selectedValues={screeningCaseNatureFilters} placeholder="全部性质" onChange={setScreeningCaseNatureFilters} />
                        </div>
                        <div className="mt-4 grid gap-4 xl:grid-cols-[minmax(260px,0.78fr)_minmax(0,1.22fr)]">
                          <div className="max-h-[560px] space-y-2 overflow-y-auto pr-1">
                            {remotePreviewItems.length === 0 ? (
                              <div className="rounded-2xl border border-dashed border-slate-300 p-6 text-sm text-slate-500 dark:border-slate-700 dark:text-slate-400">没有符合条件的案件。请调整查询条件后重新查询。</div>
                            ) : screeningRemoteItems.length === 0 ? (
                              <div className="rounded-2xl border border-dashed border-slate-300 p-6 text-sm text-slate-500 dark:border-slate-700 dark:text-slate-400">当前筛选条件下没有案件，可清空关键词、标签或“只看已勾选”。</div>
                            ) : screeningRemoteItems.map((item) => {
                              const isActive = activeRemoteItem?.id === item.id;
                              const isChecked = selectedRemoteIds.includes(item.id);
                              return (
                                <div key={item.id} className={`rounded-2xl border p-3 transition ${isActive ? "border-cyan-700 bg-cyan-100 shadow-sm ring-2 ring-cyan-300 dark:border-cyan-400 dark:bg-cyan-950/50 dark:ring-cyan-800" : "border-slate-200 bg-white dark:border-slate-800 dark:bg-gray-950"}`}>
                                  <div className="flex items-start gap-3">
                                    <Checkbox className="mt-0.5 h-5 w-5 rounded border-2 border-slate-600 bg-white shadow-sm data-[state=checked]:border-cyan-700 data-[state=checked]:bg-cyan-700 dark:border-slate-300 dark:bg-slate-950" checked={isChecked} onCheckedChange={(checked) => toggleRemoteSelection(item.id, Boolean(checked))} />
                                    <button type="button" onClick={() => setActiveRemoteItemId(item.id)} className="min-w-0 flex-1 text-left">
                                      <div className="truncate text-sm font-semibold text-slate-900 dark:text-slate-100" title={item.title}>{item.title}</div>
                                      <div className="mt-2 flex flex-wrap gap-1.5 text-[11px] text-slate-500 dark:text-slate-400">
                                        {item.case_type ? <Badge variant="outline">{item.case_type}</Badge> : null}
                                        {item.case_nature ? <Badge variant="outline">{item.case_nature}</Badge> : null}
                                        {item.customs_level1 ? <Badge variant="outline">{item.customs_level1}</Badge> : null}
                                        {item.quick_tags?.slice(0, 3).map((tag) => <Badge key={`${item.id}-${tag}`} variant="outline">{tag}</Badge>)}
                                      </div>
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
                                    <div className="text-base font-semibold text-slate-900 dark:text-slate-100">{activeRemoteItem.title}</div>
                                    <div className="mt-2 text-xs leading-6 text-slate-600 dark:text-slate-300">{activeRemoteItem.summary}</div>
                                  </div>
                                  <Badge variant="outline">严重度 {activeRemoteItem.severity}</Badge>
                                </div>
                                <div className="flex flex-wrap gap-2 text-[11px] text-slate-500 dark:text-slate-400">
                                  {activeRemoteItem.case_no ? <Badge variant="outline">案件号 {activeRemoteItem.case_no}</Badge> : null}
                                  {activeRemoteItem.publish_date ? <Badge variant="outline">发布日期 {activeRemoteItem.publish_date}</Badge> : null}
                                  {activeRemoteItem.source_label ? <Badge variant="outline">{activeRemoteItem.source_label}</Badge> : null}
                                  {activeRemoteItem.quick_tags?.map((tag) => <Badge key={`detail-${tag}`} variant="outline">{tag}</Badge>)}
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
                      <div className="rounded-2xl border border-dashed border-slate-300 bg-white/80 p-6 text-sm text-slate-500 dark:border-slate-700 dark:bg-gray-950/60 dark:text-slate-400">设置查询条件后，使用上方操作区的“查询案件”获取远端结果。</div>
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
                      {manualCaseInput.trim() ? `${manualCaseInput.slice(0, 1200)}${manualCaseInput.length > 1200 ? "\n\n..." : ""}` : "尚未录入案件原文。点击“人工录入案情”分类即可打开录入框并进入结构化解析。"}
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
            <div className="rounded-2xl border border-cyan-300 bg-cyan-50/40 p-4 shadow-sm dark:border-cyan-800 dark:bg-cyan-950/20">
              <div className="flex items-start justify-between gap-3">
                <div className="flex items-start gap-3 text-sm font-semibold text-slate-900 dark:text-slate-100">
                  <span className="flex h-9 w-9 items-center justify-center rounded-full border border-cyan-200 bg-cyan-50 text-xs font-semibold text-cyan-700 dark:border-cyan-800 dark:bg-cyan-950/40 dark:text-cyan-300">02</span>
                  <div className="space-y-1">
                    <div className="text-sm font-semibold">形成目标任务</div>
                    <div className="text-xs font-medium leading-5 text-slate-600 dark:text-slate-300">把已选案件拆成可推送的分析目标，右侧展示最终 Prompt。</div>
                  </div>
                </div>
                <Badge variant="outline">{sourceMode === "remote" ? `已选 ${selectedRemoteIds.length}` : manualAnalysis ? "已完成解析" : "待解析"}</Badge>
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
                              <div className="text-sm font-semibold text-slate-900 dark:text-slate-100">{item.title}</div>
                              <div className="mt-1 line-clamp-2 text-xs leading-6 text-slate-500 dark:text-slate-400">{item.summary}</div>
                            </div>
                            <div className="mt-3 flex flex-wrap items-center justify-between gap-2">
                              <div className="flex flex-wrap gap-1.5">
                                {item.case_type ? <Badge variant="outline">{item.case_type}</Badge> : null}
                                {item.customs_level1 ? <Badge variant="outline">{item.customs_level1}</Badge> : null}
                                <Badge variant="outline">严重度 {item.severity}</Badge>
                              </div>
                              <Button size="sm" variant="outline" onClick={(event) => { event.stopPropagation(); setActiveRemoteItemId(item.id); setWorkflowStep("ingest"); }}>
                                <Target className="mr-2 h-3.5 w-3.5" />
                                制定分析方案
                              </Button>
                            </div>
                          </div>
                        );
                      })}
                    </div>
                    <div className="rounded-2xl border border-slate-200 bg-white p-4 dark:border-slate-800 dark:bg-gray-950">
                      {activeRemoteItem && activeRemotePromptBlueprint ? (
                        <div className="space-y-4">
                          <div>
                            <div className="text-sm font-semibold text-slate-900 dark:text-slate-100">{activeRemoteItem.title}</div>
                            <div className="mt-2 text-xs leading-6 text-slate-600 dark:text-slate-300">{activeRemoteItem.summary}</div>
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
            <div className="rounded-2xl border border-cyan-300 bg-cyan-50/40 p-4 shadow-sm dark:border-cyan-800 dark:bg-cyan-950/20">
              <div className="flex items-start justify-between gap-3">
                <div>
                  <div className="flex items-start gap-3 text-sm font-semibold text-slate-900 dark:text-slate-100">
                    <span className="flex h-9 w-9 items-center justify-center rounded-full border border-cyan-200 bg-cyan-50 text-xs font-semibold text-cyan-700 dark:border-cyan-800 dark:bg-cyan-950/40 dark:text-cyan-300">03</span>
                    <div className="space-y-1">
                      <div className="text-sm font-semibold">制定分析方案</div>
                      <div className="text-xs font-medium leading-5 text-slate-600 dark:text-slate-300">为每个目标任务选择分析角度，默认全选；确认后可预览 Prompt 或发送到主分析输入框。</div>
                    </div>
                  </div>
                </div>
                <Badge variant="outline">{sourceMode === "remote" ? `${selectedRemoteItems.length} 个目标任务` : manualAnalysis?.item ? "人工案情" : "待解析"}</Badge>
              </div>

              <div className="mt-4 grid gap-4 lg:grid-cols-[minmax(0,0.92fr)_minmax(0,1.08fr)]">
                <div className="rounded-2xl border border-slate-200 bg-slate-50/80 p-4 dark:border-slate-800 dark:bg-slate-900/60">
                  {sourceMode === "remote" ? (
                    <div className="space-y-4">
                      <div className="flex items-center justify-between gap-2">
                        <div className="text-sm font-semibold text-slate-900 dark:text-slate-100">目标任务清单</div>
                        <Badge variant="outline">逐案制定</Badge>
                      </div>
                      <div className="max-h-[520px] space-y-2 overflow-y-auto pr-1">
                        {selectedRemoteItems.length ? selectedRemoteItems.map((item) => (
                          <button
                            key={`selected-${item.id}`}
                            type="button"
                            onClick={() => setActiveRemoteItemId(item.id)}
                            className={`w-full rounded-xl border px-3 py-3 text-left text-xs leading-6 transition ${activePlanRemoteItem?.id === item.id ? "border-emerald-600 bg-emerald-100 shadow-md ring-2 ring-emerald-300 dark:border-emerald-300 dark:bg-emerald-950/50 dark:ring-emerald-800" : "border-slate-200 bg-white hover:border-emerald-300 hover:bg-emerald-50/60 dark:border-slate-800 dark:bg-gray-950 dark:hover:border-emerald-800 dark:hover:bg-emerald-950/20"}`}
                          >
                            <div className="flex items-start justify-between gap-3">
                              <div className="min-w-0 flex-1">
                                <div className="font-semibold text-slate-900 dark:text-slate-100">{item.title}</div>
                                <div className="mt-1 line-clamp-2 text-slate-600 dark:text-slate-300">{item.summary}</div>
                              </div>
                              <Badge variant="outline">已选 {getSelectedAnalysisPlanIds(getRemotePlanTargetKey(item.id)).length}</Badge>
                            </div>
                          </button>
                        )) : (
                          <div className="rounded-2xl border border-dashed border-slate-300 p-5 text-sm text-slate-500 dark:border-slate-700 dark:text-slate-400">
                            先在“选择案源”页勾选目标案件，再进入这里逐案制定分析方案。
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

                      <div className="rounded-xl border border-dashed border-slate-300 px-3 py-2 text-[11px] leading-5 text-slate-500 dark:border-slate-700 dark:text-slate-400">
                        “导入本地生成任务”会将勾选目标写入本地线索池并生成队列任务；发送到主分析输入框只针对当前选中的单个目标方案。
                      </div>
                    </div>
                  ) : (
                    <div className="space-y-4">
                      <div className="text-sm font-semibold text-slate-900 dark:text-slate-100">人工案情目标</div>
                      <Textarea className="min-h-[260px] text-xs leading-6" value={manualFeatureText} readOnly placeholder="提交解析后，这里会出现结构化案情摘要。" />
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
                  {sourceMode === "remote" ? (
                    activePlanRemoteItem ? (
                      <div className="space-y-4">
                        <div className="flex flex-wrap items-start justify-between gap-3">
                          <div className="min-w-0">
                            <div className="text-sm font-semibold text-slate-900 dark:text-slate-100">{activePlanRemoteItem.title}</div>
                            <div className="mt-2 text-xs leading-6 text-slate-600 dark:text-slate-300">{activePlanRemoteItem.summary}</div>
                          </div>
                          <Badge variant="outline">严重度 {activePlanRemoteItem.severity}</Badge>
                        </div>
                        {renderAnalysisPlanChecklist(getRemotePlanTargetKey(activePlanRemoteItem.id))}
                        <div className="rounded-2xl border border-cyan-200 bg-cyan-50 px-4 py-3 dark:border-cyan-900 dark:bg-cyan-950/30">
                          <div className="text-xs font-medium uppercase tracking-[0.18em] text-cyan-700 dark:text-cyan-300">当前案情已识别抓手</div>
                          <div className="mt-3 flex flex-wrap gap-2">
                            {currentFeatureClues.length ? currentFeatureClues.map((item) => <Badge key={item} variant="outline">{item}</Badge>) : <span className="text-xs text-cyan-800 dark:text-cyan-200">选择目标任务后，这里会列出主体、商品、路径与标签抓手。</span>}
                          </div>
                        </div>
                        <div className="flex flex-wrap justify-end gap-2">
                          <Button variant="outline" size="sm" onClick={() => openPromptPreview({ kind: "remote", item: activePlanRemoteItem })}>
                            <CircleHelp className="mr-2 h-3.5 w-3.5" />
                            预览推送 Prompt
                          </Button>
                          <Button size="sm" onClick={() => applyRemoteCaseAsSource(activePlanRemoteItem)} disabled={!onApplyManualCaseAnalysis}>
                            <Send className="mr-2 h-3.5 w-3.5" />
                            发送到分析界面
                          </Button>
                        </div>
                        <Textarea readOnly value={activePlanRemoteBlueprint?.promptText || ""} className="min-h-[260px] text-xs leading-6" />
                      </div>
                    ) : (
                      <div className="flex min-h-[360px] items-center justify-center text-sm text-slate-500 dark:text-slate-400">请选择左侧目标任务制定分析方案。</div>
                    )
                  ) : (
                    <div className="space-y-4">
                      {renderAnalysisPlanChecklist(manualPlanTargetKey)}
                      <div className="flex flex-wrap justify-end gap-2">
                        <Button variant="outline" size="sm" onClick={() => setIsManualCaseDialogOpen(true)}>
                          <PenSquare className="mr-2 h-3.5 w-3.5" />
                          修改案情
                        </Button>
                        <Button size="sm" onClick={pushManualAnalysisPlan} disabled={!manualAnalysis || !onApplyManualCaseAnalysis}>
                          <Send className="mr-2 h-3.5 w-3.5" />
                          发送到分析界面
                        </Button>
                      </div>
                      <Textarea readOnly value={buildManualAnalysisPlanPrompt()} className="min-h-[360px] text-xs leading-6" placeholder="提交解析并选择分析角度后，这里会展示可推送 Prompt。" />
                    </div>
                  )}
                </div>
              </div>
            </div>
            ) : null}
          </section>

          <section className="space-y-4">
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
                            预览推送 Prompt
                          </Button>
                          <Button size="sm" onClick={() => applySelectedCaseAsSource()}>
                            <Send className="mr-2 h-3.5 w-3.5" />
                            发送到分析界面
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
                                  <span className={`rounded-full border px-2 py-0.5 text-[10px] ${statusClass(task.status)}`}>{statusLabel(task.status)}</span>
                                </div>
                                <div className="mt-1 text-[11px] leading-5 text-slate-600 dark:text-slate-300">{task.objective}</div>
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

            <div className="rounded-2xl border border-slate-200 bg-white p-4 shadow-sm dark:border-slate-800 dark:bg-gray-950">
              <div className="flex items-center gap-2 text-sm font-medium text-slate-900 dark:text-slate-100"><FileText className="h-4 w-4 text-cyan-600" />多个案件分析进度</div>
              <div className="mt-3 flex flex-wrap items-center justify-between gap-2">
                <div className="flex flex-wrap gap-1.5 text-[10px] text-slate-500 dark:text-slate-400">
                  <span className="rounded-full border border-slate-200 px-2 py-0.5 dark:border-slate-700">待入队 {overview?.draft_tasks || 0}</span>
                  <span className="rounded-full border border-slate-200 px-2 py-0.5 dark:border-slate-700">已入队待分析 {overview?.queued_tasks || 0}</span>
                  <span className="rounded-full border border-slate-200 px-2 py-0.5 dark:border-slate-700">执行中 {overview?.running_tasks || 0}</span>
                  <span className="rounded-full border border-slate-200 px-2 py-0.5 dark:border-slate-700">已完成 {overview?.completed_tasks || 0}</span>
                  <span className="rounded-full border border-slate-200 px-2 py-0.5 dark:border-slate-700">失败 {overview?.failed_tasks || 0}</span>
                </div>
                <div className="flex flex-wrap gap-2">
                  <Button variant="outline" size="sm" onClick={toggleSelectAllQueueTasks} disabled={!queueSelectableTasks.length || isEnqueueingTasks}>
                    {selectedTaskIds.length === queueSelectableTasks.length && queueSelectableTasks.length ? "取消全选" : "全选待入队"}
                  </Button>
                  <Button size="sm" onClick={() => void enqueueTasks(selectedTaskIds)} disabled={!selectedTaskIds.length || isEnqueueingTasks}>
                    {isEnqueueingTasks ? <Loader2 className="mr-2 h-3.5 w-3.5 animate-spin" /> : <ListChecks className="mr-2 h-3.5 w-3.5" />}
                    推送作业队列
                  </Button>
                </div>
              </div>
              <div className="mt-3 flex flex-wrap gap-2">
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
              <div className="mt-3 rounded-xl border border-slate-200 px-3 py-3 dark:border-slate-800">
                <div className="flex items-center justify-between text-[11px] text-slate-500 dark:text-slate-400">
                  <span>任务完成率</span>
                  <span>{overview?.completion_rate || 0}%</span>
                </div>
                <Progress value={overview?.completion_rate || 0} className="mt-2 h-2" />
              </div>
              <div className="mt-3 space-y-2">
                {filteredMonitorTasks.length === 0 ? (
                  <div className="rounded-lg border border-dashed border-slate-300 p-4 text-sm text-slate-500 dark:border-slate-700 dark:text-slate-400">当前状态下暂无任务。</div>
                ) : filteredMonitorTasks.map((task) => {
                  const isSelectable = ["draft", "updated", "failed"].includes(String(task.status || "").toLowerCase());
                  const taskProgress = typeof task.progress === "number" ? Math.max(0, Math.min(100, task.progress)) : 0;
                  return (
                    <div key={task.id} className="rounded-lg border border-slate-200 p-3 dark:border-slate-800">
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
                          <div className="mt-2 text-[11px] leading-5 text-slate-600 dark:text-slate-300">{task.progress_label || task.objective}</div>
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