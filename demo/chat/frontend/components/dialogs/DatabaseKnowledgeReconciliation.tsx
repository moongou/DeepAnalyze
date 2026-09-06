"use client";

import { useEffect, useId, useMemo, useState } from "react";
import { useMutation } from "@tanstack/react-query";
import { ClipboardCheck, Search, ShieldCheck } from "lucide-react";
import { getStoredAuthToken } from "@/lib/auth";
import {
  applyDatabaseReconciliation,
  createDatabaseReconciliation,
  fullSyncDatabaseKnowledge,
  knowledgeError,
  type DatabaseFullSync,
  type DatabaseReconciliationFinding,
  type DatabaseReconciliationReport,
} from "@/lib/businessKnowledge";
import { Button } from "@/components/ui/button";
import type { DatabasePreviewSource } from "./DatabaseTablePreview";


const SELECT_STYLE = "h-9 min-w-0 rounded-md border border-input bg-background px-3 text-sm focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-emerald-600 disabled:opacity-50";
const SEVERITY_STYLE: Readonly<Record<DatabaseReconciliationFinding["severity"], string>> = {
  error: "border-red-200 bg-red-50 text-red-900 dark:border-red-900 dark:bg-red-950/40 dark:text-red-100",
  warning: "border-amber-200 bg-amber-50 text-amber-900 dark:border-amber-900 dark:bg-amber-950/40 dark:text-amber-100",
  info: "border-sky-200 bg-sky-50 text-sky-900 dark:border-sky-900 dark:bg-sky-950/40 dark:text-sky-100",
};
const SEVERITY_LABEL: Readonly<Record<DatabaseReconciliationFinding["severity"], string>> = {
  error: "需处理", warning: "需核对", info: "结构补全",
};


function findingSubject(finding: DatabaseReconciliationFinding): string {
  return [finding.table_name, finding.field_name].filter(Boolean).join(".") || "数据库结构";
}

function ReportSummary({ report }: { report: DatabaseReconciliationReport }) {
  const scope = report.scope;
  return <div className="grid gap-2 text-xs sm:grid-cols-4" data-testid="database-reconciliation-summary">
    <div className="rounded-md border p-2"><span className="text-muted-foreground">探查表</span><div className="mt-1 font-medium">{scope.tables_examined} / {scope.tables_available}</div></div>
    <div className="rounded-md border p-2"><span className="text-muted-foreground">订正建议</span><div className="mt-1 font-medium">{report.summary.applyable}</div></div>
    <div className="rounded-md border p-2"><span className="text-muted-foreground">人工核对</span><div className="mt-1 font-medium">{report.summary.warning + report.summary.error}</div></div>
    <div className="rounded-md border p-2"><span className="text-muted-foreground">报告状态</span><div className="mt-1 font-medium">{report.status === "applied" ? "已采纳" : "待确认"}</div></div>
  </div>;
}

function FullSyncSummary({ sync }: { sync: DatabaseFullSync }) {
  return <div className="space-y-2" data-testid="database-full-sync-summary">
    <div className="grid gap-2 text-xs sm:grid-cols-4">
      <div className="rounded-md border p-2"><span className="text-muted-foreground">已同步表</span><div className="mt-1 font-medium">{sync.tables_synced} / {sync.tables_available}</div></div>
      <div className="rounded-md border p-2"><span className="text-muted-foreground">已记录字段</span><div className="mt-1 font-medium">{sync.fields_synced}</div></div>
      <div className="rounded-md border p-2"><span className="text-muted-foreground">确认有数据的表</span><div className="mt-1 font-medium">{sync.sampled_tables}</div></div>
      <div className="rounded-md border p-2"><span className="text-muted-foreground">未读取成功</span><div className="mt-1 font-medium">{sync.failed_tables}</div></div>
    </div>
    <p className={sync.complete ? "text-xs text-emerald-700 dark:text-emerald-300" : "text-xs text-amber-700 dark:text-amber-300"}>
      {sync.complete ? "全量结构同步完成。" : `部分表未能读取，已同步其余表；可在修复权限或连接后再次同步。${sync.failed_table_examples.length ? ` 示例：${sync.failed_table_examples.join("、")}` : ""}`}
      {" "}本次每表最多读取 {sync.sample_row_limit} 行，仅记录是否存在样本，不保存样本值。
    </p>
  </div>;
}

function FindingList({
  report, selected, toggle,
}: {
  report: DatabaseReconciliationReport; selected: readonly string[]; toggle: (id: string) => void;
}) {
  return <div className="max-h-[32rem] space-y-2 overflow-auto pr-1" data-testid="database-reconciliation-findings">
    {report.findings.map((finding) => {
      const applicable = finding.action === "append_observation";
      const checked = selected.includes(finding.id);
      return <div key={finding.id} className={`rounded-md border p-3 text-sm ${SEVERITY_STYLE[finding.severity]}`}>
        <div className="flex items-start gap-3">
          {applicable ? <input
            aria-label={`采纳 ${findingSubject(finding)} 的数据库探查订正`}
            type="checkbox" checked={checked} disabled={report.status === "applied"}
            onChange={() => toggle(finding.id)} className="mt-1 h-4 w-4 accent-emerald-700"
          /> : <span className="mt-1 h-4 w-4 rounded-full border border-current/30" aria-hidden="true" />}
          <div className="min-w-0 flex-1 space-y-1">
            <div className="flex flex-wrap items-center gap-2"><span className="font-medium">{findingSubject(finding)}</span><span className="rounded-full border border-current/20 px-1.5 py-0.5 text-[11px]">{SEVERITY_LABEL[finding.severity]}</span></div>
            <p className="leading-5">{finding.detail}</p>
            <p className="text-xs opacity-80">{applicable ? "可采纳：将作为可追溯的“数据库探查订正”来源追加，不改写原导入文件。" : "仅提示人工核对，不会自动修改知识库。"}</p>
          </div>
        </div>
      </div>;
    })}
  </div>;
}

export function DatabaseKnowledgeReconciliation({ sources }: { sources: readonly DatabasePreviewSource[] }) {
  const id = useId();
  const [token, setToken] = useState("");
  const [sourceId, setSourceId] = useState(sources[0]?.id || "");
  const [mode, setMode] = useState<"quick" | "full">("quick");
  const [sampleRows, setSampleRows] = useState(10);
  const [report, setReport] = useState<DatabaseReconciliationReport | null>(null);
  const [fullSync, setFullSync] = useState<DatabaseFullSync | null>(null);
  const [selected, setSelected] = useState<readonly string[]>([]);
  const firstSourceId = sources[0]?.id || "";
  const hasSelectedSource = sources.some((source) => source.id === sourceId);
  useEffect(() => { setToken(getStoredAuthToken()); }, []);
  useEffect(() => {
    if (!hasSelectedSource) {
      setSourceId(firstSourceId);
      setReport(null);
      setFullSync(null);
      setSelected([]);
    }
  }, [firstSourceId, hasSelectedSource]);

  const explore = useMutation({
    mutationFn: ({ signal, id: nextSourceId, rows }: { signal: AbortSignal; id: string; rows: number }) => createDatabaseReconciliation(token, signal, nextSourceId, rows),
    onSuccess: ({ report: nextReport }) => {
      setReport(nextReport);
      setSelected(nextReport.findings.filter((finding) => finding.action === "append_observation").map((finding) => finding.id));
    },
  });
  const sync = useMutation({
    mutationFn: ({ signal, id: nextSourceId, rows }: { signal: AbortSignal; id: string; rows: number }) => fullSyncDatabaseKnowledge(token, signal, nextSourceId, rows),
    onSuccess: ({ sync: nextSync }) => setFullSync(nextSync),
  });
  const apply = useMutation({
    mutationFn: ({ signal, runId, findingIds }: { signal: AbortSignal; runId: string; findingIds: readonly string[] }) =>
      applyDatabaseReconciliation(token, signal, runId, findingIds),
    onSuccess: ({ result }) => setReport((previous) => previous ? {
      ...previous, status: result.status, applied_document_id: result.document_id, applied_at: new Date().toISOString(),
    } : previous),
  });
  const applicableCount = useMemo(() => report?.findings.filter((finding) => finding.action === "append_observation").length || 0, [report]);
  const error = explore.error || sync.error || apply.error;
  const startExploration = () => {
    if (!sourceId || !token || explore.isPending || sync.isPending) return;
    if (mode === "full") {
      sync.reset();
      setFullSync(null);
      setReport(null);
      void sync.mutateAsync({ signal: new AbortController().signal, id: sourceId, rows: sampleRows });
      return;
    }
    explore.reset();
    setReport(null);
    setFullSync(null);
    setSelected([]);
    void explore.mutateAsync({ signal: new AbortController().signal, id: sourceId, rows: sampleRows });
  };
  const toggle = (findingId: string) => setSelected((previous) => previous.includes(findingId)
    ? previous.filter((item) => item !== findingId)
    : [...previous, findingId]);
  const applySelected = () => {
    if (!report || !selected.length || report.status === "applied" || apply.isPending) return;
    apply.reset();
    void apply.mutateAsync({ signal: new AbortController().signal, runId: report.id, findingIds: selected });
  };

  return <section className="space-y-3 rounded-lg border border-slate-200 bg-white p-4 dark:border-slate-800 dark:bg-slate-950" aria-labelledby={id + "-heading"}>
    <div className="space-y-1"><h3 id={id + "-heading"} className="flex items-center gap-2 text-sm font-semibold"><Search className="h-4 w-4" aria-hidden="true" />数据库探查与离线知识订正</h3>
      <p className="text-xs leading-5 text-muted-foreground">快速核对用于逐项确认；全量结构同步会遍历该连接中全部可读取表和字段。两种方式都不接受自定义 SQL，不保存或发送样本值给模型。</p>
    </div>
    {sources.length === 0 ? <p role="status" className="text-sm text-muted-foreground">请先保存一个可访问的数据源连接，再开始探查。</p> : <>
      <div className="grid gap-3 sm:grid-cols-3">
        <div className="flex min-w-0 flex-1 flex-col gap-1"><label htmlFor={id + "-source"} className="text-sm">数据源</label>
          <select id={id + "-source"} value={sourceId} className={SELECT_STYLE} onChange={(event) => { setSourceId(event.target.value); setReport(null); setFullSync(null); setSelected([]); }}>
            {sources.map((source) => <option key={source.id} value={source.id}>{source.label}</option>)}
          </select>
        </div>
        <div className="flex min-w-0 flex-col gap-1"><label htmlFor={id + "-mode"} className="text-sm">任务</label>
          <select id={id + "-mode"} value={mode} className={SELECT_STYLE} onChange={(event) => { const next = event.target.value === "full" ? "full" : "quick"; setMode(next); setSampleRows(next === "full" ? 1 : 10); setReport(null); setFullSync(null); setSelected([]); }}>
            <option value="quick">快速核对（前 50 表，逐项确认）</option>
            <option value="full">全量结构同步（全部可读表）</option>
          </select>
        </div>
        <div className="flex min-w-0 flex-col gap-1"><label htmlFor={id + "-rows"} className="text-sm">每表样本行</label>
          <select id={id + "-rows"} value={sampleRows} className={SELECT_STYLE} onChange={(event) => setSampleRows(Number(event.target.value))}>
            <option value={1}>1 行</option><option value={5}>5 行</option><option value={10}>10 行</option>
          </select>
        </div>
      </div>
      <Button type="button" variant="outline" disabled={!token || !sourceId || explore.isPending || sync.isPending} onClick={startExploration}>
        <ClipboardCheck aria-hidden="true" />{explore.isPending || sync.isPending ? "正在探查…" : mode === "full" ? "全量探查并同步离线知识" : "生成订正报告"}
      </Button>
      <p className="text-xs leading-5 text-muted-foreground">{mode === "full" ? "全量同步可能耗时较长。它为本数据源更新一份独立的当前探查来源，记录表、全部字段、类型、可空性、主外键、唯一约束、索引及最小样本存在性；不改写原始导入资料。" : `快速核对按名称顺序读取前 50 张表、每表最多 ${sampleRows} 行的聚合样本统计；发现的结构补全和类型差异仍需逐项采纳。`}</p>
      {!token ? <p role="alert" className="text-sm text-red-700 dark:text-red-400">请先登录后再执行数据库探查。</p> : null}
      {error ? <p role="alert" className="text-sm text-red-700 dark:text-red-400">{knowledgeError(error)}</p> : null}
      {report ? <div className="space-y-3">
        <ReportSummary report={report} />
        {report.scope.truncated ? <p className="text-xs text-amber-700 dark:text-amber-300">为保护生产数据库，本次按名称顺序探查前 {report.scope.table_limit} 张表；报告已标记为部分范围。</p> : null}
        {report.findings.length ? <FindingList report={report} selected={selected} toggle={toggle} /> : <p role="status" className="text-sm text-muted-foreground">未发现表结构差异或可提示的数据质量风险。</p>}
        <div className="flex flex-wrap items-center justify-between gap-3 border-t pt-3"><p className="text-xs leading-5 text-muted-foreground"><ShieldCheck className="mr-1 inline h-3.5 w-3.5" aria-hidden="true" />已选 {selected.length} / {applicableCount} 项。采纳后会追加一份带探查时间和数据源标记的来源，原始导入资料保持不变。</p>
          <Button type="button" disabled={!selected.length || report.status === "applied" || apply.isPending} onClick={applySelected}>
            <ShieldCheck aria-hidden="true" />{report.status === "applied" ? "订正已采纳" : apply.isPending ? "正在采纳…" : "采纳已选订正"}
          </Button>
        </div>
      </div> : null}
      {fullSync ? <FullSyncSummary sync={fullSync} /> : null}
    </>}
  </section>;
}
