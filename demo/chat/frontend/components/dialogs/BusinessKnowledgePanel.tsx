"use client";

import { useId, useRef, useState, type ChangeEvent } from "react";
import { Download, FolderOpen, Loader2, RefreshCw, Upload } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Switch } from "@/components/ui/switch";
import { AlertDialog, AlertDialogAction, AlertDialogCancel, AlertDialogContent, AlertDialogDescription, AlertDialogFooter, AlertDialogHeader, AlertDialogTitle } from "@/components/ui/alert-dialog";
import { useBusinessKnowledge } from "@/hooks/useBusinessKnowledge";
import { KNOWLEDGE_ACCEPT, namespaceError, type ImportProgress, type KnowledgeDocument, type KnowledgeStats } from "@/lib/businessKnowledge";
import type { ModelProviderConfig } from "@/lib/config";
import { KnowledgeDocuments, KnowledgeSearch, KnowledgeTableRecordPreview, STATUS_LABELS } from "./BusinessKnowledgeSections";

type Knowledge = ReturnType<typeof useBusinessKnowledge>;

function Statistics({ stats }: { stats?: KnowledgeStats }) {
  const metrics = [["资料文件", stats?.documents], ["数据表", stats?.tables], ["字段", stats?.fields], ["业务规则", stats?.rules], ["需处理文件", stats?.failed_documents]] as const;
  return <dl className="grid grid-cols-2 gap-4 border-y bg-muted/30 px-4 py-4 sm:grid-cols-5">
    {metrics.map(([label, value]) => <div key={label}><dt className="text-xs text-muted-foreground">{label}</dt>
      <dd className="mt-1 text-xl font-semibold tabular-nums">{value === undefined ? "—" : value.toLocaleString("zh-CN")}</dd>
    </div>)}
  </dl>;
}

function KnowledgeHeader({ knowledge }: { knowledge: Knowledge }) {
  const id = useId(), restoreInput = useRef<HTMLInputElement>(null);
  const selectRestore = (event: ChangeEvent<HTMLInputElement>) => {
    const file = event.currentTarget.files?.[0];
    event.currentTarget.value = "";
    if (file) void knowledge.restore(file);
  };
  return <header className="space-y-4 py-4">
    <div className="flex flex-wrap items-start justify-between gap-3">
      <div className="min-w-0 space-y-1"><h2 className="text-base font-semibold">离线业务知识库</h2>
        <p className="text-sm leading-6 text-muted-foreground">将表结构、字段解释、代码定义和业务规范保存到本项目，无需外部知识库服务；这是可追溯的资料检索，不是训练模型。</p>
      </div>
      <div className="flex flex-wrap gap-2">
        <Button type="button" size="sm" variant="outline" aria-label="刷新知识库" disabled={knowledge.loading || knowledge.importing} onClick={knowledge.refresh}>
          {knowledge.loading ? <Loader2 className="animate-spin" aria-hidden="true" /> : <RefreshCw aria-hidden="true" />}刷新
        </Button>
        <Button type="button" size="sm" variant="outline" disabled={knowledge.acting || knowledge.importing || !knowledge.stats?.documents} onClick={() => void knowledge.export()}><Download aria-hidden="true" />备份离线业务数据知识</Button>
        <Button type="button" size="sm" variant="outline" disabled={knowledge.acting || knowledge.importing} onClick={() => restoreInput.current?.click()}><Upload aria-hidden="true" />还原离线业务数据知识</Button>
        <input ref={restoreInput} type="file" accept=".sqlite3,.sqlite3.gz,application/vnd.sqlite3,application/gzip" className="sr-only" tabIndex={-1} aria-label="选择离线业务数据知识备份" data-testid="knowledge-restore-input" disabled={knowledge.acting || knowledge.importing} onChange={selectRestore} />
      </div>
    </div>
    <div className="flex flex-wrap items-center justify-between gap-3">
      <div className="min-w-0"><label htmlFor={id} className="text-sm font-medium">在分析中使用</label>
        <p className="mt-1 text-xs text-muted-foreground">按本次分析问题检索相关知识；关闭后仍可在这里查看和维护。</p>
      </div>
      <Switch id={id} checked={knowledge.stats?.enabled ?? false} disabled={!knowledge.stats || knowledge.acting || knowledge.importing} onCheckedChange={(enabled) => void knowledge.toggle(enabled)} />
    </div>
    <p className="text-xs leading-5 text-muted-foreground">备份默认采用 gzip 压缩，包含提取知识、出处和启用状态，不包含原始文件、账户配置或密钥；还原同时支持旧版 SQLite 备份。完全一致的来源会覆盖；同一来源但内容不同会以备份版本追加，原有知识不丢失。</p>
    {knowledge.restoreSummary && <p role="status" className="text-xs text-emerald-800 dark:text-emerald-300">还原完成：覆盖 {knowledge.restoreSummary.overwritten} 份，追加 {knowledge.restoreSummary.appended} 份。</p>}
    {knowledge.stats && !knowledge.stats.fts_available && <p role="alert" className="text-sm text-red-700">当前 SQLite 缺少 FTS5，请检查离线运行环境。</p>}
  </header>;
}

function ImportFeedback({ progress, onStop }: { progress: ImportProgress; onStop: () => void }) {
  const active = ["running", "waiting", "stopping"].includes(progress.phase);
  const remaining = progress.total - progress.processed;
  const phase = { running: "正在导入", waiting: `请求受限，等待 ${progress.waitingSeconds || 1} 秒后自动继续`, stopping: "等待当前批次完成", completed: "本次导入结束", stopped: "已停止后续批次", failed: "本次导入中断" }[progress.phase];
  return <div className="space-y-3 text-sm">
    <div data-testid="knowledge-import-progress" role="status" aria-live="polite" className="space-y-2">
      <div className="flex flex-wrap items-center justify-between gap-2"><p>{phase} · 已处理 {progress.processed} / {progress.total}</p>
        {active && <Button type="button" variant="outline" size="sm" disabled={progress.phase === "stopping"} onClick={onStop}>停止后续批次</Button>}
      </div>
      <progress aria-label="导入进度" value={progress.processed} max={Math.max(progress.total, 1)} className="h-2 w-full accent-emerald-600" />
      <p className="text-muted-foreground">新增 {progress.summary.imported} · 更新 {progress.summary.updated} · 跳过 {progress.summary.unchanged} · 失败 {progress.summary.failed} · 待转换 {progress.summary.needs_conversion}</p>
      {!active && remaining > 0 && <p>未发送 {remaining} 份资料。已完成内容已保留，可重新选择同一批资料继续。</p>}
    </div>
    {progress.error && <p role="alert" className="break-words text-red-700 dark:text-red-400">{progress.error}</p>}
    <p className="text-xs text-muted-foreground">最近 {progress.recent.length} 项结果；完整文件状态见下方分页清单。</p>
    <ol data-testid="knowledge-import-results" className="max-h-64 space-y-2 overflow-y-auto">
      {progress.recent.map((result, index) => <li key={`${result.source_path}-${index}`} className="min-w-0 border-l-2 border-emerald-600 pl-3">
        <p className="break-all">{result.source_path} <span className="font-medium">· {STATUS_LABELS[result.status]}</span></p>
        {result.error && <p className="break-words text-red-700 dark:text-red-400">{result.error}</p>}
        {result.warnings.slice(0, 3).map((warning) => <p key={warning} className="break-words text-amber-800 dark:text-amber-300">{warning}</p>)}
      </li>)}
    </ol>
  </div>;
}

function UploadControls({ knowledge }: { knowledge: Knowledge }) {
  const id = useId(), [namespace, setNamespace] = useState("default");
  const files = useRef<HTMLInputElement>(null), folder = useRef<HTMLInputElement>(null);
  const error = namespaceError(namespace), disabled = knowledge.importing || knowledge.acting || Boolean(error);
  const selected = (event: ChangeEvent<HTMLInputElement>) => {
    const chosen = Array.from(event.currentTarget.files || []);
    event.currentTarget.value = "";
    if (!error) void knowledge.beginImport(chosen, namespace);
  };
  return <section className="space-y-4 py-5" aria-labelledby={id + "-heading"}>
    <h3 id={id + "-heading"} className="text-base font-semibold">批量导入资料</h3>
    <div className="flex flex-col gap-3 sm:flex-row sm:items-end">
      <div className="min-w-0 flex-1 space-y-1"><label htmlFor={id} className="text-sm">导入知识域</label>
        <Input id={id} value={namespace} maxLength={100} disabled={knowledge.importing} onChange={(event) => setNamespace(event.target.value)} aria-invalid={Boolean(error)} aria-describedby={error ? id + "-error" : undefined} placeholder="例如：海关业务库、财务库" />
      </div>
      <div className="flex flex-wrap gap-2">
        <Button type="button" disabled={disabled} onClick={() => files.current?.click()} className="bg-emerald-700 text-white hover:bg-emerald-800"><Upload aria-hidden="true" />选择文件</Button>
        <Button type="button" disabled={disabled} variant="outline" onClick={() => folder.current?.click()}><FolderOpen aria-hidden="true" />选择文件夹</Button>
      </div>
      <input ref={files} type="file" multiple accept={KNOWLEDGE_ACCEPT} className="sr-only" tabIndex={-1} aria-label="上传知识文件" data-testid="knowledge-file-input" disabled={disabled} onChange={selected} />
      <input ref={folder} type="file" multiple {...{ webkitdirectory: "" }} className="sr-only" tabIndex={-1} aria-label="上传知识文件夹" data-testid="knowledge-folder-input" disabled={disabled} onChange={selected} />
    </div>
    {error && <p id={id + "-error"} role="alert" className="text-sm text-red-700 dark:text-red-400">{error}</p>}
    <div className="space-y-1 text-xs leading-5 text-muted-foreground">
      <p>支持 XLSX、XLS、ET、CSV、DOCX、DOC、TXT、Markdown、JSON。单文件 ≤ 32 MiB；每批 ≤ 20 个文件且 ≤ 48 MiB，自动串行上传。</p>
      <p>1 MiB = 1,048,576 字节。文件夹导入保留相对路径；同一知识域内再次选择相同资料，会跳过成功且未变化的文件。</p>
      <p>表格默认使用“智能理解”导入：规则先识别常规、多 Sheet、表名向下继承和分段表结构；发现歧义时，再调用系统设置中的“解析模型”判定表头、列角色与分段方式。模型只返回布局 JSON，实际表名和字段值仍逐格取自原文件并保留 Sheet、行号与置信度。</p>
      <p>ET 会先直接读取；遇到 WPS 专有格式时，系统使用本机 LibreOffice 自动转换后再导入，无需手工另存。模型不可用或返回无效布局时会保留规则解析结果并提示复核，不会把猜测伪装成已确认知识。配置公网模型会把有限的代表行发送给该模型；隔离网络请配置内网或本机解析模型。</p>
    </div>
    <details className="border-l-2 border-emerald-700 bg-emerald-50/60 px-3 py-2 text-sm text-foreground dark:bg-emerald-950/20">
      <summary className="cursor-pointer font-medium focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-emerald-600">超过 2 万份资料？使用本机管理员命令更稳定</summary>
      <div data-testid="knowledge-cli-guide" className="mt-3 space-y-2 text-xs leading-5 text-muted-foreground">
        <p>浏览器导入适合小批抽样；它受浏览器会话、网络上传和每批 20 文件 / 48 MiB 限制影响。CLI 直接读取本机目录、逐文件入库并输出进度；单个坏文件不会中断其余资料，重复运行会跳过未变化的成功文件。</p>
        <p>CLI 默认同样使用 <code>auto</code>：规则可高置信识别时不调用模型；遇到未知表头、缺少表名等歧义时，调用系统环境配置的 OpenAI 兼容解析模型。这样能兼顾准确性、速度和调用成本。</p>
        <p>ET 的自动转换也完全在本机完成：优先直接读取，只有不兼容的专有格式才启动 LibreOffice。这样更省时；转换失败的单个文件会记录原因，不影响其余资料继续导入。</p>
        <pre className="overflow-x-auto rounded bg-background p-2 text-[11px] leading-5 text-foreground"><code>{[
          "PYTHONPATH=demo/chat .venv/bin/python -m business_knowledge \\",
          "  --root demo/chat/configs/<你的账户名>/business_knowledge \\",
          "  import /资料目录 --namespace 海关数仓 --understanding auto",
        ].join("\n")}</code></pre>
        <p>在项目根目录执行；将 <code>&lt;你的账户名&gt;</code>、<code>/资料目录</code> 和知识域替换为实际值。CLI 默认读取 <code>DEEPANALYZE_DEFAULT_MODEL_BASE_URL</code>、<code>DEEPANALYZE_DEFAULT_MODEL_NAME</code> 和 <code>DEEPANALYZE_DEFAULT_MODEL_API_KEY</code>；也可追加 <code>--llm-config /安全目录/parsing-model.json</code>。只想离线规则解析时改为 <code>--understanding rules</code>。</p>
      </div>
    </details>
    {knowledge.progress && <ImportFeedback progress={knowledge.progress} onStop={knowledge.stopImport} />}
  </section>;
}

function DeleteConfirmation({ item, knowledge, close }: { item: KnowledgeDocument | null; knowledge: Knowledge; close: () => void }) {
  return <AlertDialog open={Boolean(item)} onOpenChange={(open) => { if (!open && !knowledge.acting) close(); }}>
    <AlertDialogContent><AlertDialogHeader><AlertDialogTitle>确认删除离线知识？</AlertDialogTitle>
      <AlertDialogDescription className="break-all">将删除“{item?.source_path}”在离线业务知识库 SQLite 中的整份导入记录，以及由它提取的表、字段、规则和检索索引。此操作不会删除电脑上的原始文件；如未备份，知识内容无法恢复。</AlertDialogDescription>
      {knowledge.error && <p role="alert" className="break-words text-sm text-red-700 dark:text-red-400">{knowledge.error}</p>}
    </AlertDialogHeader><AlertDialogFooter><AlertDialogCancel disabled={knowledge.acting}>取消</AlertDialogCancel>
      <AlertDialogAction disabled={knowledge.acting} onClick={async (event) => { event.preventDefault(); if (item && await knowledge.remove(item.id)) close(); }}>确认删除</AlertDialogAction>
    </AlertDialogFooter></AlertDialogContent>
  </AlertDialog>;
}

function KnowledgeSession({ currentUser, modelProvider }: { currentUser: string; modelProvider: ModelProviderConfig }) {
  const knowledge = useBusinessKnowledge(currentUser, modelProvider);
  const [deleting, setDeleting] = useState<KnowledgeDocument | null>(null);
  if (knowledge.resolvingToken) return <p role="status" className="py-6 text-sm">正在读取登录状态…</p>;
  if (!knowledge.authenticated) return <p role="alert" className="py-6 text-sm">请先登录后再访问业务知识库。</p>;
  return <div className="min-w-0 px-1 text-foreground" data-testid="business-knowledge-panel">
    <KnowledgeHeader knowledge={knowledge} />
    {knowledge.error && <p role="alert" className="mb-4 break-words border-l-2 border-red-600 pl-3 text-sm text-red-700 dark:text-red-400">{knowledge.error}</p>}
    <Statistics stats={knowledge.stats} />
    <UploadControls knowledge={knowledge} />
    <KnowledgeSearch knowledge={knowledge} />
    <KnowledgeTableRecordPreview knowledge={knowledge} />
    <KnowledgeDocuments knowledge={knowledge} onDelete={setDeleting} />
    <DeleteConfirmation item={deleting} knowledge={knowledge} close={() => setDeleting(null)} />
  </div>;
}

export function BusinessKnowledgePanel({ currentUser, modelProvider }: { currentUser: string | null; modelProvider: ModelProviderConfig }) {
  return currentUser ? <KnowledgeSession key={currentUser} currentUser={currentUser} modelProvider={modelProvider} />
    : <p role="status" className="py-6 text-sm">请先登录后再访问业务知识库。</p>;
}
