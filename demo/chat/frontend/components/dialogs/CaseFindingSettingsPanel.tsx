"use client";

import { useEffect, useMemo, useState } from "react";
import { Button } from "@/components/ui/button";
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Switch } from "@/components/ui/switch";
import { Textarea } from "@/components/ui/textarea";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { API_URLS, type ModelConfigRole, type ModelProviderConfig } from "@/lib/config";
import { CalendarClock, Database, FileText, Inbox, ListChecks, Loader2, PenSquare, RefreshCw, Save, Search, Send, Settings2, Webhook, Workflow } from "lucide-react";

interface CaseFindingConnector {
  id: string;
  name: string;
  type: "webhook" | "fetch" | "manual" | string;
  enabled: boolean;
  endpoint?: string;
  url?: string;
  interval_minutes?: number;
  last_status?: string;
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
  entities?: Record<string, unknown>;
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
  item?: Record<string, unknown>;
}

interface CaseFindingSettingsPanelProps {
  currentUser: string | null;
  reloadToken?: number;
  manualAnalyzeModelConfigs?: Record<ModelConfigRole, ModelProviderConfig> | null;
  selectedDatabaseSources?: Array<Record<string, unknown>>;
  onApplyManualCaseAnalysis?: (analysisPrompt: string) => void;
}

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
  const [isLoading, setIsLoading] = useState(false);
  const [isSaving, setIsSaving] = useState(false);
  const [isIngesting, setIsIngesting] = useState(false);
  const [isManualCaseDialogOpen, setIsManualCaseDialogOpen] = useState(false);
  const [manualCaseInput, setManualCaseInput] = useState("");
  const [isAnalyzingManualCase, setIsAnalyzingManualCase] = useState(false);
  const [manualAnalysis, setManualAnalysis] = useState<ManualCaseAnalysisResult | null>(null);
  const [manualFeatureText, setManualFeatureText] = useState("");
  const [message, setMessage] = useState("");

  const enabledConnectorCount = useMemo(
    () => config.source_connectors.filter((connector) => connector.enabled).length,
    [config.source_connectors],
  );

  const loadOverview = async () => {
    setIsLoading(true);
    setMessage("");
    try {
      const response = await fetch(`${API_URLS.CASE_FINDING_OVERVIEW}?username=${encodeURIComponent(username)}`);
      const payload = await response.json().catch(() => ({}));
      if (!response.ok || payload?.success === false) {
        throw new Error(payload?.detail || payload?.message || "以案找案状态加载失败");
      }
      setConfig({ ...emptyConfig, ...(payload.config || {}) });
      setOverview(payload.overview || null);
    } catch (error) {
      setMessage(error instanceof Error ? error.message : "以案找案状态加载失败");
    } finally {
      setIsLoading(false);
    }
  };

  useEffect(() => {
    void loadOverview();
  }, [reloadToken, username]);

  const saveConfig = async () => {
    setIsSaving(true);
    setMessage("");
    try {
      const response = await fetch(API_URLS.CASE_FINDING_CONFIG, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ username, config }),
      });
      const payload = await response.json().catch(() => ({}));
      if (!response.ok || payload?.success === false) {
        throw new Error(payload?.detail || payload?.message || "配置保存失败");
      }
      setConfig({ ...emptyConfig, ...(payload.config || {}) });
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
    } catch (error) {
      setMessage(error instanceof Error ? error.message : "案件线索入库失败");
    } finally {
      setIsIngesting(false);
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

  return (
    <div className="flex h-full min-h-0 flex-col overflow-hidden">
      <div className="shrink-0 border-b border-slate-200 bg-white px-1 pb-3 dark:border-slate-800 dark:bg-gray-950">
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div className="min-w-0">
            <div className="flex items-center gap-2 text-sm font-semibold text-slate-900 dark:text-slate-100">
              <Search className="h-4 w-4 text-cyan-600" />
              以案找案
            </div>
            <div className="mt-1 text-xs text-slate-500 dark:text-slate-400">
              外部案件源、假设生成、任务队列、项目快照与报告输出配置集中管理。
            </div>
          </div>
          <div className="flex items-center gap-2">
            <Button variant="outline" size="sm" onClick={() => setIsManualCaseDialogOpen(true)}>
              <PenSquare className="mr-2 h-3.5 w-3.5" />
              手动输入案件
            </Button>
            <Button variant="outline" size="sm" onClick={loadOverview} disabled={isLoading}>
              {isLoading ? <Loader2 className="mr-2 h-3.5 w-3.5 animate-spin" /> : <RefreshCw className="mr-2 h-3.5 w-3.5" />}
              刷新
            </Button>
            <Button size="sm" onClick={saveConfig} disabled={isSaving}>
              {isSaving ? <Loader2 className="mr-2 h-3.5 w-3.5 animate-spin" /> : <Save className="mr-2 h-3.5 w-3.5" />}
              保存配置
            </Button>
          </div>
        </div>
        {message ? <div className="mt-3 rounded-md border border-cyan-200 bg-cyan-50 px-3 py-2 text-xs text-cyan-700 dark:border-cyan-900 dark:bg-cyan-950/30 dark:text-cyan-300">{message}</div> : null}
      </div>

      <Dialog open={isManualCaseDialogOpen} onOpenChange={setIsManualCaseDialogOpen}>
        <DialogContent className="max-w-3xl">
          <DialogHeader>
            <DialogTitle>手动输入案件</DialogTitle>
            <DialogDescription>
              请输入或粘贴案件原文，最长支持 10000 字。系统将调用当前向量模型抽取案件要素、行为特征和建议分析方向。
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

      <div className="min-h-0 flex-1 overflow-y-auto py-4 pr-1">
        <div className="grid gap-3 md:grid-cols-4">
          <div className="rounded-lg border border-slate-200 bg-white p-3 dark:border-slate-800 dark:bg-gray-950">
            <div className="flex items-center gap-2 text-xs text-slate-500 dark:text-slate-400"><Inbox className="h-4 w-4" />案件线索</div>
            <div className="mt-2 text-2xl font-semibold text-slate-900 dark:text-slate-100">{overview?.items || 0}</div>
          </div>
          <div className="rounded-lg border border-slate-200 bg-white p-3 dark:border-slate-800 dark:bg-gray-950">
            <div className="flex items-center gap-2 text-xs text-slate-500 dark:text-slate-400"><Workflow className="h-4 w-4" />待验证假设</div>
            <div className="mt-2 text-2xl font-semibold text-slate-900 dark:text-slate-100">{overview?.hypotheses || 0}</div>
          </div>
          <div className="rounded-lg border border-slate-200 bg-white p-3 dark:border-slate-800 dark:bg-gray-950">
            <div className="flex items-center gap-2 text-xs text-slate-500 dark:text-slate-400"><ListChecks className="h-4 w-4" />队列任务</div>
            <div className="mt-2 text-2xl font-semibold text-slate-900 dark:text-slate-100">{overview?.queued_tasks || 0}</div>
          </div>
          <div className="rounded-lg border border-slate-200 bg-white p-3 dark:border-slate-800 dark:bg-gray-950">
            <div className="flex items-center gap-2 text-xs text-slate-500 dark:text-slate-400"><Settings2 className="h-4 w-4" />启用来源</div>
            <div className="mt-2 text-2xl font-semibold text-slate-900 dark:text-slate-100">{enabledConnectorCount}</div>
          </div>
        </div>

        <div className="mt-4 grid gap-4 xl:grid-cols-[minmax(0,0.95fr)_minmax(0,1.05fr)]">
          <section className="space-y-4">
            <div className="rounded-lg border border-slate-200 bg-white p-4 dark:border-slate-800 dark:bg-gray-950">
              <div className="flex items-center justify-between gap-3">
                <div>
                  <div className="text-sm font-medium text-slate-900 dark:text-slate-100">自动化总开关</div>
                  <div className="mt-1 text-xs text-slate-500 dark:text-slate-400">{config.enabled ? "已启用" : "已停用"}</div>
                </div>
                <Switch checked={config.enabled} onCheckedChange={(checked) => setConfig((prev) => ({ ...prev, enabled: Boolean(checked) }))} />
              </div>
              <div className="mt-4 grid gap-3 sm:grid-cols-2">
                <div className="space-y-1.5">
                  <Label className="text-xs">运行模式</Label>
                  <Select value={config.automation_mode} onValueChange={(value) => setConfig((prev) => ({ ...prev, automation_mode: value }))}>
                    <SelectTrigger className="h-9"><SelectValue /></SelectTrigger>
                    <SelectContent>
                      <SelectItem value="review_first">先复核后执行</SelectItem>
                      <SelectItem value="auto_queue">自动入队</SelectItem>
                      <SelectItem value="full_auto">全自动触发</SelectItem>
                    </SelectContent>
                  </Select>
                </div>
                <div className="space-y-1.5">
                  <Label className="text-xs">队列并发</Label>
                  <Input className="h-9" type="number" min={1} max={8} value={config.queue.concurrency} onChange={(event) => setConfig((prev) => ({ ...prev, queue: { ...prev.queue, concurrency: Math.max(1, Number(event.target.value || 1)) } }))} />
                </div>
              </div>
              <div className="mt-4 grid gap-2 text-xs sm:grid-cols-2">
                <label className="flex items-center justify-between rounded-md border border-slate-200 px-3 py-2 dark:border-slate-800">
                  自动入队
                  <Switch checked={config.queue.auto_enqueue} onCheckedChange={(checked) => setConfig((prev) => ({ ...prev, queue: { ...prev.queue, auto_enqueue: Boolean(checked) } }))} />
                </label>
                <label className="flex items-center justify-between rounded-md border border-slate-200 px-3 py-2 dark:border-slate-800">
                  生成任务单
                  <Switch checked={config.outputs.auto_export_plan} onCheckedChange={(checked) => setConfig((prev) => ({ ...prev, outputs: { ...prev.outputs, auto_export_plan: Boolean(checked) } }))} />
                </label>
              </div>
            </div>

            <div className="rounded-lg border border-slate-200 bg-white p-4 dark:border-slate-800 dark:bg-gray-950">
              <div className="flex items-center gap-2 text-sm font-medium text-slate-900 dark:text-slate-100"><Database className="h-4 w-4 text-cyan-600" />输出与项目快照</div>
              <div className="mt-3 grid gap-3 sm:grid-cols-2">
                <div className="space-y-1.5">
                  <Label className="text-xs">项目名前缀</Label>
                  <Input className="h-9" value={config.outputs.project_prefix} onChange={(event) => setConfig((prev) => ({ ...prev, outputs: { ...prev.outputs, project_prefix: event.target.value } }))} />
                </div>
                <div className="space-y-1.5">
                  <Label className="text-xs">本地输出目录</Label>
                  <Input className="h-9" value={config.outputs.output_dir} onChange={(event) => setConfig((prev) => ({ ...prev, outputs: { ...prev.outputs, output_dir: event.target.value } }))} />
                </div>
                <div className="space-y-1.5 sm:col-span-2">
                  <Label className="text-xs">阅读平台 / 回传地址</Label>
                  <Input className="h-9" value={config.outputs.reader_platform} onChange={(event) => setConfig((prev) => ({ ...prev, outputs: { ...prev.outputs, reader_platform: event.target.value } }))} placeholder="可选" />
                </div>
              </div>
            </div>

            <div className="rounded-lg border border-slate-200 bg-white p-4 dark:border-slate-800 dark:bg-gray-950">
              <div className="flex items-start justify-between gap-3">
                <div>
                  <div className="flex items-center gap-2 text-sm font-medium text-slate-900 dark:text-slate-100"><Send className="h-4 w-4 text-cyan-600" />案件要素及行为特征</div>
                  <div className="mt-1 text-xs text-slate-500 dark:text-slate-400">
                    手动提交案件原文后，系统会提炼可用于数据分析的关键要素、风险信号、行为特征和优先分析方向。
                  </div>
                </div>
                <Button variant="outline" size="sm" onClick={() => setIsManualCaseDialogOpen(true)}>
                  <PenSquare className="mr-2 h-3.5 w-3.5" />
                  {manualAnalysis ? "重新输入" : "输入案件"}
                </Button>
              </div>
              <Textarea
                className="mt-3 min-h-[220px] text-xs leading-6"
                value={manualFeatureText}
                readOnly
                placeholder="提交案件原文后，这里会输出案件要素及行为特征。"
              />
              <div className="mt-3 flex items-center justify-between gap-3">
                <div className="text-[11px] text-slate-500 dark:text-slate-400">
                  {manualAnalysis?.analysis_targets?.length
                    ? `建议优先方向：${manualAnalysis.analysis_targets.join("、")}`
                    : "当前尚未生成案件要素，请先点击“手动输入案件”。"}
                </div>
                <Button size="sm" onClick={ingestPayload} disabled={isIngesting || !manualAnalysis?.item}>
                  {isIngesting ? <Loader2 className="mr-2 h-3.5 w-3.5 animate-spin" /> : <Send className="mr-2 h-3.5 w-3.5" />}
                  入库并生成任务
                </Button>
              </div>
            </div>
          </section>

          <section className="space-y-4">
            <div className="rounded-lg border border-slate-200 bg-white p-4 dark:border-slate-800 dark:bg-gray-950">
              <div className="flex items-center gap-2 text-sm font-medium text-slate-900 dark:text-slate-100"><Webhook className="h-4 w-4 text-cyan-600" />信息源连接器</div>
              <div className="mt-3 space-y-2">
                {config.source_connectors.map((connector) => (
                  <div key={connector.id} className="rounded-lg border border-slate-200 p-3 dark:border-slate-800">
                    <div className="flex items-start justify-between gap-3">
                      <div className="min-w-0">
                        <div className="flex items-center gap-2 text-xs font-medium text-slate-900 dark:text-slate-100">
                          {connectorIcon(connector.type)}
                          <span className="truncate">{connector.name}</span>
                        </div>
                        <div className="mt-1 truncate font-mono text-[11px] text-slate-500 dark:text-slate-400" title={connector.endpoint || connector.url || connector.id}>
                          {connector.endpoint || connector.url || connector.id}
                        </div>
                      </div>
                      <Switch checked={connector.enabled} onCheckedChange={(checked) => updateConnector(connector.id, { enabled: Boolean(checked) })} />
                    </div>
                    {connector.type === "fetch" ? (
                      <div className="mt-3 grid gap-2 sm:grid-cols-[minmax(0,1fr)_96px]">
                        <Input className="h-8 text-xs" value={connector.url || ""} onChange={(event) => updateConnector(connector.id, { url: event.target.value })} placeholder="https://..." />
                        <Input className="h-8 text-xs" type="number" min={5} value={connector.interval_minutes || 60} onChange={(event) => updateConnector(connector.id, { interval_minutes: Math.max(5, Number(event.target.value || 60)) })} />
                      </div>
                    ) : null}
                  </div>
                ))}
              </div>
            </div>

            <div className="rounded-lg border border-slate-200 bg-white p-4 dark:border-slate-800 dark:bg-gray-950">
              <div className="flex items-center gap-2 text-sm font-medium text-slate-900 dark:text-slate-100"><Inbox className="h-4 w-4 text-cyan-600" />最新案件源</div>
              <div className="mt-3 space-y-2">
                {(overview?.latest_items || []).length === 0 ? (
                  <div className="rounded-lg border border-dashed border-slate-300 p-4 text-sm text-slate-500 dark:border-slate-700 dark:text-slate-400">暂无案件线索。</div>
                ) : overview?.latest_items.map((item) => (
                  <div key={item.id} className="rounded-lg border border-slate-200 p-3 dark:border-slate-800">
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
                      <span className="rounded-full border border-slate-200 px-2 py-0.5 dark:border-slate-700">{formatTime(item.updated_at)}</span>
                    </div>
                  </div>
                ))}
              </div>
            </div>

            <div className="rounded-lg border border-slate-200 bg-white p-4 dark:border-slate-800 dark:bg-gray-950">
              <div className="flex items-center gap-2 text-sm font-medium text-slate-900 dark:text-slate-100"><FileText className="h-4 w-4 text-cyan-600" />分析任务队列</div>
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
          </section>
        </div>
      </div>
    </div>
  );
}