"use client";

import { useRef, useState } from "react";
import { Button } from "@/components/ui/button";
import { Checkbox } from "@/components/ui/checkbox";
import { Input } from "@/components/ui/input";
import { Textarea } from "@/components/ui/textarea";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";
import { useToast } from "@/hooks/use-toast";
import type { SavedDatabaseConnection } from "@/lib/database-connections";
import { TableDescriptionEditor } from "./TableDescriptionEditor";
import { useTableDescriptions } from "@/hooks/useTableDescriptions";
import type { DocumentItem, JobDocument, UploadResult } from "@/lib/tableDescriptions";
import { FileText, Loader2, Plus, RefreshCw, Search, Trash2, Upload, X } from "lucide-react";

const STATUS_FILTERS: ReadonlyArray<readonly [string, string]> = [
  ["", "全部状态"], ["draft", "待确认"], ["confirmed", "已确认"],
];
const LINK_FILTERS: ReadonlyArray<readonly [string, string]> = [
  ["", "全部"], ["linked", "已对应到物理表"], ["unlinked", "未对应"],
];
const DOCUMENT_STATUS: Record<string, string> = { ready: "待整理", organized: "已整理", failed: "整理失败" };
const JOB_STATUS: Record<string, string> = {
  queued: "排队中", running: "整理中", done: "已完成", failed: "中断", cancelled: "已停止",
};
const JOB_DOCUMENT_STATUS: Record<string, string> = {
  pending: "未整理", running: "整理中", done: "已整理", failed: "失败", missing: "资料已删除",
};

function droppedText(dropped: Record<string, number> | undefined): string {
  if (!dropped) return "";
  const parts: string[] = [];
  if (dropped.bad_name) parts.push(`表名在资料里找不到 ${dropped.bad_name} 张`);
  if (dropped.no_evidence) parts.push(`没有逐字引文 ${dropped.no_evidence} 张`);
  if (dropped.bad_field) parts.push(`字段名对不上 ${dropped.bad_field} 个`);
  if (dropped.bad_quote) parts.push(`引文与原文不一致 ${dropped.bad_quote} 条`);
  return parts.join("；");
}

function StatusBadge({ status }: { status: "draft" | "confirmed" }) {
  return (
    <span className={
      status === "confirmed"
        ? "shrink-0 rounded bg-emerald-100 px-1.5 py-0.5 text-[11px] text-emerald-800 dark:bg-emerald-900/60 dark:text-emerald-200"
        : "shrink-0 rounded bg-amber-100 px-1.5 py-0.5 text-[11px] text-amber-800 dark:bg-amber-900/60 dark:text-amber-200"
    }>
      {status === "confirmed" ? "已确认" : "待确认"}
    </span>
  );
}

/** 系统设置 › 数据字典 › 表描述：上传或粘贴资料，由解析模型整理成每张表的业务描述，确认后用于分析。 */
export function TableDescriptionPanel({
  currentUser, savedDbConnections,
}: {
  currentUser: string | null;
  savedDbConnections: SavedDatabaseConnection[];
}) {
  const model = useTableDescriptions(currentUser);
  const { toast } = useToast();
  const [files, setFiles] = useState<File[]>([]);
  const [uploading, setUploading] = useState(false);
  const [uploadErrors, setUploadErrors] = useState<UploadResult[]>([]);
  const [dragging, setDragging] = useState(false);
  const [pasteTitle, setPasteTitle] = useState("");
  const [pasteText, setPasteText] = useState("");
  const fileInput = useRef<HTMLInputElement | null>(null);
  const importInput = useRef<HTMLInputElement | null>(null);
  const stats = model.stats?.stats;
  const formats = model.stats?.formats || [];
  const accept = formats.join(",");
  const working = model.busy || uploading;
  // 同一账户同时只有一个整理任务；进行中时关掉会再次发起整理的入口，免得点了才报“已有资料正在整理”。
  const organizing = model.jobRunning;

  const takeFiles = (incoming: FileList | File[] | null) => {
    if (!incoming) return;
    setUploadErrors([]);
    setFiles((current) => {
      const seen = new Set(current.map((file) => `${file.name}:${file.size}:${file.lastModified}`));
      return [...current, ...Array.from(incoming).filter((file) => !seen.has(`${file.name}:${file.size}:${file.lastModified}`))];
    });
  };

  const uploadAndOrganize = async () => {
    if (!files.length) return;
    setUploading(true);
    const { results, ids } = await model.upload(files);
    setUploading(false);
    const failed = results.filter((item) => !item.ok);
    const repeated = results.filter((item) => item.ok && item.duplicate).length;
    setUploadErrors(failed);
    setFiles([]);
    if (results.length) {
      toast({
        description: `读取成功 ${ids.length} 份${repeated ? `（其中 ${repeated} 份之前已上传，沿用原件）` : ""}${failed.length ? `，没有读取成功 ${failed.length} 份` : ""}。`,
        variant: failed.length ? "destructive" : "default",
      });
    }
    if (ids.length) await model.organize(ids);
  };

  const paste = async () => {
    const text = pasteText.trim();
    if (!text) return;
    const id = await model.paste(pasteTitle.trim() || "粘贴文本", text);
    if (id) {
      setPasteTitle("");
      setPasteText("");
      await model.organize([id]);
    }
  };

  const retry = async () => {
    const ids = (model.job?.documents || [])
      .filter((item) => item.status === "pending" || item.status === "failed")
      .map((item) => item.document_id)
      .filter(Boolean);
    if (ids.length) await model.organize(ids);
  };

  const removeDocument = async (entry: DocumentItem) => {
    if (window.confirm(`删除资料《${entry.filename}》？由它整理出的表描述会保留，只是不能再对照原文。`)) {
      await model.removeDocument(entry.id);
    }
  };

  const job = model.job;
  const percent = job && job.total ? Math.round((100 * job.done) / job.total) : 0;

  return (
    <div className="space-y-4 p-1">
      <section className="space-y-3 rounded-lg border bg-white p-4 dark:bg-gray-950">
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div className="min-w-0">
            <div className="text-sm font-medium">表描述</div>
            <div className="text-xs text-gray-500 dark:text-gray-400">
              上传关于数据表的业务说明，或直接粘贴文字，由解析模型整理成每张表的描述（表名、业务名、粒度、口径、注意事项、字段释义和原文出处）。
              分析时模型会先读这些描述，再确定口径、写 SQL 和解释结果。
            </div>
          </div>
          <div className="flex shrink-0 flex-col items-end gap-2 text-xs">
            <label className="flex items-center gap-2">
              <Checkbox
                checked={stats?.enabled ?? true} disabled={!stats || model.busy} aria-label="在分析中使用"
                onCheckedChange={(value) => void model.saveSettings(value === true, stats?.confirmed_only ?? false)}
              />
              在分析中使用
            </label>
            <label className="flex items-center gap-2">
              <Checkbox
                checked={stats?.confirmed_only ?? false} disabled={!stats || model.busy} aria-label="仅使用已确认的表描述"
                onCheckedChange={(value) => void model.saveSettings(stats?.enabled ?? true, value === true)}
              />
              仅使用已确认的表描述
            </label>
          </div>
        </div>
        <div className="flex flex-wrap items-center gap-x-4 gap-y-1 text-xs text-gray-600 dark:text-gray-400">
          <span>整理模型：{model.stats?.model ? model.stats.model : "尚未设置（在“模型设置”的“解析模型”里设置）"}</span>
          <span>支持：{formats.length ? formats.join(" ") : "Word、Excel、CSV、文本、Markdown、HTML、OFD"}</span>
          {model.stats?.limits ? <span>单个文件文字不超过 {Math.round(model.stats.limits.text_chars / 10000)} 万字符</span> : null}
          <span className="text-amber-700 dark:text-amber-300">不做 PDF 识别；整理会把资料文字发给当前账户的解析模型。</span>
        </div>
        <div className="flex flex-wrap items-center gap-2 text-xs">
          <span className="text-gray-600 dark:text-gray-400">
            资料 {model.documents.length} 份 · 表描述 {stats ? stats.tables.draft + stats.tables.confirmed : 0} 条（待确认 {stats?.tables.draft ?? 0}，已确认 {stats?.tables.confirmed ?? 0}）
          </span>
          <Button size="sm" variant="outline" disabled={working} onClick={() => model.exportFile()}>
            导出
          </Button>
          <Button size="sm" variant="outline" disabled={working} onClick={() => importInput.current?.click()}>
            导入
          </Button>
          <input
            ref={importInput} type="file" accept=".json,application/json" className="hidden" aria-label="导入文件"
            onChange={(event) => {
              const file = event.target.files?.[0];
              event.target.value = "";
              if (file) void model.importFile(file).then((ok) => ok && toast({ description: "导入完成。" }));
            }}
          />
          <Button size="sm" variant="ghost" aria-label="刷新" onClick={model.refresh}>
            <RefreshCw className="h-3.5 w-3.5" />
          </Button>
        </div>
        {model.error ? (
          <div className="flex items-start justify-between gap-2 rounded border border-red-200 bg-red-50 px-2 py-1.5 text-xs text-red-700 dark:border-red-900 dark:bg-red-950 dark:text-red-300">
            <span className="break-all">{model.error}</span>
            <Button size="icon" variant="ghost" className="h-5 w-5 shrink-0" aria-label="关闭提示" onClick={model.clearError}>
              <X className="h-3.5 w-3.5" />
            </Button>
          </div>
        ) : null}
      </section>

      <section className="space-y-3 rounded-lg border bg-white p-4 dark:bg-gray-950" aria-label="添加资料">
        <div className="text-sm font-medium">添加资料</div>
        <div
          role="button" tabIndex={0} aria-label="选择或拖入资料文件"
          className={
            "flex cursor-pointer flex-col items-center gap-1 rounded-lg border border-dashed px-4 py-6 text-center text-xs text-gray-500 dark:text-gray-400 " +
            (dragging ? "border-blue-400 bg-blue-50 dark:bg-blue-950" : "border-gray-300 dark:border-gray-700")
          }
          onClick={() => fileInput.current?.click()}
          onKeyDown={(event) => { if (event.key === "Enter" || event.key === " ") fileInput.current?.click(); }}
          onDragOver={(event) => { event.preventDefault(); setDragging(true); }}
          onDragLeave={() => setDragging(false)}
          onDrop={(event) => {
            event.preventDefault();
            setDragging(false);
            takeFiles(event.dataTransfer.files);
          }}
        >
          <Upload className="h-5 w-5" />
          <span>把资料拖到这里，或点击选择文件（可多选）</span>
          <span>上传后自动开始整理；也可以先上传，稍后再整理。</span>
          <input
            ref={fileInput} type="file" multiple accept={accept} className="hidden" aria-label="资料文件"
            // 先把文件列表取成数组再清空输入框：FileList 是随输入框实时变化的，清空后再取就是空的。
            onChange={(event) => { takeFiles(Array.from(event.target.files || [])); event.target.value = ""; }}
          />
        </div>
        {files.length > 0 ? (
          <ul className="space-y-1 text-xs">
            {files.map((file, index) => (
              <li key={`${file.name}:${file.size}:${file.lastModified}`} className="flex items-center justify-between gap-2 rounded border border-gray-200 px-2 py-1 dark:border-gray-800">
                <span className="flex min-w-0 items-center gap-2">
                  <FileText className="h-3.5 w-3.5 shrink-0" />
                  <span className="truncate break-all">{file.name}</span>
                  <span className="shrink-0 text-gray-500">{Math.ceil(file.size / 1024)} KB</span>
                </span>
                <Button size="icon" variant="ghost" className="h-5 w-5 shrink-0" aria-label={`移除 ${file.name}`}
                  onClick={() => setFiles((current) => current.filter((_, position) => position !== index))}>
                  <X className="h-3.5 w-3.5" />
                </Button>
              </li>
            ))}
          </ul>
        ) : null}
        {uploadErrors.length > 0 ? (
          <ul className="space-y-1 text-xs text-red-700 dark:text-red-300">
            {uploadErrors.map((item) => (
              <li key={`${item.filename}:${item.error}`} className="break-all">{item.filename}：{item.error}</li>
            ))}
          </ul>
        ) : null}
        <div className="flex flex-wrap items-center gap-2">
          <Button size="sm" disabled={working || organizing || files.length === 0} onClick={() => void uploadAndOrganize()}>
            {uploading ? <Loader2 className="mr-1 h-3.5 w-3.5 animate-spin" /> : null}
            上传并整理
          </Button>
          <Button size="sm" variant="outline" disabled={working} onClick={model.createDraft}>
            <Plus className="mr-1 h-3.5 w-3.5" /> 手工新建表描述
          </Button>
          {files.length > 0 ? (
            <Button size="sm" variant="ghost" onClick={() => setFiles([])}>清空已选</Button>
          ) : null}
        </div>
        <div className="space-y-2 border-t pt-3">
          <div className="text-xs text-gray-600 dark:text-gray-400">或者直接粘贴文字</div>
          <Input value={pasteTitle} placeholder="给这段文字起个名字（可不填）" aria-label="粘贴资料的标题"
            onChange={(event) => setPasteTitle(event.target.value)} />
          <Textarea
            value={pasteText} rows={4} aria-label="粘贴的资料"
            placeholder={"例如：\ndwd_cus_decl_d 报关单明细表，一票报关单的一个商品项一行。\n统计报关单数量要按 decl_no 去重；金额单位是美元。"}
            onChange={(event) => setPasteText(event.target.value)}
          />
          <Button size="sm" variant="outline" disabled={working || organizing || !pasteText.trim()} onClick={() => void paste()}>
            保存为资料并整理
          </Button>
        </div>
      </section>

      {job ? (
        <section className="space-y-2 rounded-lg border bg-white p-4 dark:bg-gray-950" aria-label="整理进度" data-job-id={job.id}>
          <div className="flex flex-wrap items-center justify-between gap-2 text-sm font-medium">
            <span>
              整理进度 · {JOB_STATUS[job.status] || job.status}
              {job.status === "running" && job.current ? `：${job.current}` : ""}
            </span>
            <span className="text-xs font-normal text-gray-600 dark:text-gray-400">
              {job.done} / {job.total} 份{job.model ? ` · ${job.model}` : ""}
            </span>
          </div>
          <div className="h-1.5 w-full overflow-hidden rounded bg-gray-200 dark:bg-gray-800" role="progressbar" aria-valuemin={0} aria-valuemax={job.total} aria-valuenow={job.done}>
            <div className="h-full bg-blue-500 transition-all" style={{ width: `${percent}%` }} />
          </div>
          {model.jobRunning ? (
            <div className="text-xs text-gray-600 dark:text-gray-400">
              整理进行中，结束后才能再次发起；可以先选好文件或写好文字，等这一批结束再提交。
            </div>
          ) : null}
          {job.status === "failed" ? (
            <div className="text-xs text-red-700 dark:text-red-300">
              {job.error}
              <Button size="sm" variant="outline" className="ml-2" disabled={working} onClick={() => void retry()}>重试未完成的资料</Button>
            </div>
          ) : null}
          <ul className="space-y-1 text-xs">
            {job.documents.map((item) => (
              <JobDocumentLine key={`${job.id}:${item.document_id}:${item.filename}`} item={item} />
            ))}
          </ul>
          <div className="flex items-center gap-2">
            {model.jobRunning ? (
              <Button size="sm" variant="outline" disabled={model.busy} onClick={() => void model.cancelJob()}>停止</Button>
            ) : null}
            <Button size="sm" variant="ghost" onClick={() => void retry()} disabled={working || organizing || job.status === "done"}>
              重新整理这些资料
            </Button>
          </div>
        </section>
      ) : null}

      <section className="space-y-2 rounded-lg border bg-white p-4 dark:bg-gray-950" aria-label="资料列表">
        <div className="text-sm font-medium">资料（{model.documents.length}）</div>
        {model.documents.length === 0 ? (
          <div className="text-xs text-gray-500 dark:text-gray-400">还没有上传资料。</div>
        ) : (
          <ul className="space-y-1 text-xs">
            {model.documents.map((entry) => (
              <li key={entry.id} className="flex flex-wrap items-center gap-2 rounded border border-gray-200 px-2 py-1.5 dark:border-gray-800">
                <FileText className="h-3.5 w-3.5 shrink-0" />
                <span className="min-w-0 break-all">{entry.filename}</span>
                <span className={
                  entry.status === "failed" ? "shrink-0 rounded bg-red-100 px-1.5 py-0.5 text-[11px] text-red-800 dark:bg-red-900/60 dark:text-red-200"
                    : entry.status === "organized" ? "shrink-0 rounded bg-emerald-100 px-1.5 py-0.5 text-[11px] text-emerald-800 dark:bg-emerald-900/60 dark:text-emerald-200"
                      : "shrink-0 rounded bg-gray-100 px-1.5 py-0.5 text-[11px] text-gray-700 dark:bg-gray-800 dark:text-gray-300"
                }>
                  {DOCUMENT_STATUS[entry.status] || entry.status}
                </span>
                <span className="shrink-0 text-gray-500 dark:text-gray-400">
                  {entry.chars} 字{entry.status === "organized" ? ` · 整理出 ${entry.tables} 张表` : ""}
                </span>
                {entry.notes.length > 0 ? (
                  <span className="text-gray-500 dark:text-gray-400" title={entry.notes.join("\n")}>整体说明 {entry.notes.length} 条</span>
                ) : null}
                {entry.error ? <span className="break-all text-red-700 dark:text-red-300">{entry.error}</span> : null}
                <span className="ml-auto flex shrink-0 items-center gap-1">
                  <Button size="sm" variant="ghost" disabled={working || organizing} onClick={() => void model.organize([entry.id])}>
                    {entry.status === "organized" ? "重新整理" : "整理"}
                  </Button>
                  <Button size="icon" variant="ghost" aria-label={`删除资料 ${entry.filename}`} disabled={working} onClick={() => void removeDocument(entry)}>
                    <Trash2 className="h-3.5 w-3.5" />
                  </Button>
                </span>
              </li>
            ))}
          </ul>
        )}
      </section>

      {model.selected ? (
        <TableDescriptionEditor model={model} savedDbConnections={savedDbConnections} onClose={model.close} />
      ) : null}
      <section className="space-y-2 rounded-lg border bg-white p-4 dark:bg-gray-950" aria-label="表描述列表">
        <div className="flex flex-wrap items-center gap-2">
          <div className="text-sm font-medium">表描述</div>
          <div className="relative min-w-[200px] flex-1">
            <Search className="absolute left-2 top-1/2 h-3.5 w-3.5 -translate-y-1/2 text-gray-400" />
            <Input
              value={model.q} aria-label="检索表描述" className="pl-7" placeholder="按表名、业务名、字段或描述内容检索"
              onChange={(event) => model.setQuery(event.target.value)}
            />
          </div>
          <Select value={model.status || "all"} onValueChange={(value) => model.setStatus(value === "all" ? "" : value)}>
            <SelectTrigger className="w-[130px]" aria-label="按状态筛选"><SelectValue /></SelectTrigger>
            <SelectContent>
              {STATUS_FILTERS.map(([value, label]) => <SelectItem key={value || "all"} value={value || "all"}>{label}</SelectItem>)}
            </SelectContent>
          </Select>
          <Select value={model.link || "all"} onValueChange={(value) => model.setLink(value === "all" ? "" : value)}>
            <SelectTrigger className="w-[170px]" aria-label="按对应情况筛选"><SelectValue /></SelectTrigger>
            <SelectContent>
              {LINK_FILTERS.map(([value, label]) => <SelectItem key={value || "all"} value={value || "all"}>{label}</SelectItem>)}
            </SelectContent>
          </Select>
          <span className="text-xs text-gray-500 dark:text-gray-400">
            共 {model.total} 条{model.listLoading ? " · 读取中…" : ""}
          </span>
          <span className="ml-auto flex items-center gap-1 text-xs">
            <Button size="sm" variant="ghost" disabled={model.page <= 0 || model.listLoading} onClick={() => model.setPage(model.page - 1)}>上一页</Button>
            <span className="text-gray-500 dark:text-gray-400">第 {model.page + 1} / {model.pages} 页</span>
            <Button size="sm" variant="ghost" disabled={model.page + 1 >= model.pages || model.listLoading} onClick={() => model.setPage(model.page + 1)}>下一页</Button>
          </span>
        </div>
        {model.items.length === 0 ? (
          <div className="text-xs text-gray-500 dark:text-gray-400">
            {model.q || model.status || model.link ? "没有符合条件的表描述。" : "还没有表描述：上传资料整理，或手工新建。"}
          </div>
        ) : (
          <ul className="space-y-1 text-xs">
            {model.items.map((item) => (
              <li key={item.id}>
                <button
                  type="button" className="flex w-full flex-wrap items-center gap-2 rounded border border-gray-200 px-2 py-1.5 text-left hover:bg-gray-50 dark:border-gray-800 dark:hover:bg-gray-900"
                  aria-label={`打开表描述 ${item.name}`} onClick={() => void model.open(item.id)}
                >
                  <span className="font-mono font-medium break-all">{item.name}</span>
                  {item.business_name ? <span className="text-gray-600 dark:text-gray-300">{item.business_name}</span> : null}
                  <StatusBadge status={item.status} />
                  {item.links.length > 0 ? (
                    <span className="min-w-0 break-all text-gray-500 dark:text-gray-400">
                      {item.links.slice(0, 2).map((link) => `${link.label || link.source_id} › ${link.physical}${link.manual ? "（人工）" : ""}`).join("；")}
                      {item.links.length > 2 ? ` 等 ${item.links.length} 处` : ""}
                    </span>
                  ) : (
                    <span className="shrink-0 text-amber-700 dark:text-amber-300">未对应到物理表</span>
                  )}
                  <span className="ml-auto shrink-0 text-gray-500 dark:text-gray-400">
                    {item.fields.length} 个字段释义 · 出处 {item.evidence_count} 处
                  </span>
                </button>
              </li>
            ))}
          </ul>
        )}
      </section>

      {model.detailLoading && !model.selected ? (
        <div className="flex items-center gap-2 text-xs text-gray-500"><Loader2 className="h-3.5 w-3.5 animate-spin" /> 读取中…</div>
      ) : null}
    </div>
  );
}

function JobDocumentLine({ item }: { item: JobDocument }) {
  const dropped = droppedText(item.dropped);
  return (
    <li className="flex flex-wrap items-center gap-2">
      <span className="min-w-0 break-all">{item.filename}</span>
      <span className={
        item.status === "failed" ? "text-red-700 dark:text-red-300" : item.status === "done" ? "text-emerald-700 dark:text-emerald-300" : "text-gray-500 dark:text-gray-400"
      }>
        {JOB_DOCUMENT_STATUS[item.status] || item.status}
        {item.status === "running" || item.status === "done" ? ` ${item.chunks_done}/${item.chunks_total} 段` : ""}
        {item.status === "done" ? ` · ${item.tables} 张表` : ""}
      </span>
      {dropped ? <span className="text-gray-500 dark:text-gray-400">未采用：{dropped}</span> : null}
      {item.error ? <span className="break-all text-red-700 dark:text-red-300">{item.error}</span> : null}
    </li>
  );
}
