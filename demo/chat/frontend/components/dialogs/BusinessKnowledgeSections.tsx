"use client";

import { useId, useState, type FormEvent } from "react";
import { Search, Trash2 } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { KNOWLEDGE_PAGE_SIZE, type KnowledgeDocument, type KnowledgeHit } from "@/lib/businessKnowledge";
import type { useBusinessKnowledge } from "@/hooks/useBusinessKnowledge";

type Knowledge = ReturnType<typeof useBusinessKnowledge>;
const SELECT_STYLE = "h-9 min-w-0 rounded-md border border-input bg-background px-3 text-sm focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-emerald-600 disabled:opacity-50";
export const STATUS_LABELS = { ready: "已就绪", imported: "已导入", updated: "已更新", unchanged: "已跳过", failed: "导入失败", needs_conversion: "待格式处理" };

function NamespaceFilter({ id, value, values, onChange }: { id: string; value: string; values: readonly string[]; onChange: (value: string) => void }) {
  return <select id={id} value={value} onChange={(event) => onChange(event.target.value)} className={SELECT_STYLE}>
    <option value="">全部知识域</option>
    {values.map((namespace) => <option key={namespace} value={namespace}>{namespace}</option>)}
  </select>;
}

function DocumentRow({ item, disabled, onDelete }: { item: KnowledgeDocument; disabled: boolean; onDelete: (item: KnowledgeDocument) => void }) {
  const parsedDate = new Date(item.updated_at);
  const date = Number.isNaN(parsedDate.getTime()) ? "未知时间" : parsedDate.toLocaleString("zh-CN", { hour12: false });
  return <li className="flex min-w-0 items-start justify-between gap-3 py-3">
    <div className="min-w-0 space-y-1 text-sm">
      <p className="break-all font-medium">{item.source_path}</p>
      <p className="flex flex-wrap gap-x-3 gap-y-1 text-xs text-muted-foreground">
        <span className="break-all">{item.namespace}</span><span>{item.entry_count.toLocaleString("zh-CN")} 条知识</span>
        <span>版本 {item.revision}</span><time dateTime={item.updated_at}>{date}</time>
      </p>
      <p className={item.status === "ready" ? "text-emerald-700 dark:text-emerald-400" : "text-amber-800 dark:text-amber-300"}>
        {STATUS_LABELS[item.status]}{item.status !== "ready" && item.revision > 0 ? " · 旧版本仍可检索" : ""}
      </p>
      {item.error && <p className="break-words text-red-700 dark:text-red-400">{item.error}</p>}
      {item.warnings.slice(0, 3).map((warning) => <p key={warning} className="break-words text-amber-800 dark:text-amber-300">{warning}</p>)}
      {item.warnings.length > 3 && <p className="text-xs text-muted-foreground">另有 {item.warnings.length - 3} 条解析提示。</p>}
    </div>
    <Button type="button" variant="ghost" size="icon" title={`删除资料 ${item.source_path}`}
      aria-label={`删除资料 ${item.source_path}`} disabled={disabled} onClick={() => onDelete(item)}>
      <Trash2 aria-hidden="true" />
    </Button>
  </li>;
}

export function KnowledgeDocuments({ knowledge, onDelete }: { knowledge: Knowledge; onDelete: (item: KnowledgeDocument) => void }) {
  const filterId = useId(), pages = Math.max(1, Math.ceil(knowledge.total / KNOWLEDGE_PAGE_SIZE));
  return <section className="space-y-3 border-t py-5" aria-labelledby={filterId + "-heading"}>
    <div className="flex flex-wrap items-end justify-between gap-3">
      <h3 id={filterId + "-heading"} className="text-base font-semibold">资料清单 · 共 {knowledge.total.toLocaleString("zh-CN")} 份</h3>
      <div className="flex min-w-0 flex-wrap items-center gap-2"><label htmlFor={filterId} className="text-sm">文档知识域</label>
        <NamespaceFilter id={filterId} value={knowledge.namespace} values={knowledge.stats?.namespaces || []} onChange={knowledge.setNamespace} />
      </div>
    </div>
    {knowledge.documentsLoading && <p role="status" className="text-sm text-muted-foreground">正在加载资料清单…</p>}
    {!knowledge.documentsLoading && !knowledge.error && knowledge.documents.length === 0 && <div className="py-6 text-center text-sm text-muted-foreground">
      <p className="font-medium">{knowledge.namespace ? "该知识域暂无资料" : "尚未导入资料"}</p><p className="mt-1">选择表结构文件或业务规范，建立本项目的离线知识。</p>
    </div>}
    <ul data-testid="knowledge-documents" className="min-w-0 divide-y" aria-busy={knowledge.documentsLoading}>
      {knowledge.documents.map((item) => <DocumentRow key={item.id} item={item} disabled={knowledge.acting || knowledge.importing} onDelete={onDelete} />)}
    </ul>
    <nav aria-label="资料分页" className="flex flex-wrap items-center justify-between gap-3 text-sm">
      <span className="text-muted-foreground">第 {knowledge.page + 1} / {pages} 页 · 每页 {KNOWLEDGE_PAGE_SIZE} 份</span>
      <div className="flex gap-2">
        <Button type="button" variant="outline" size="sm" aria-label="上一页资料" disabled={knowledge.page === 0 || knowledge.documentsLoading} onClick={() => knowledge.setPage(knowledge.page - 1)}>上一页</Button>
        <Button type="button" variant="outline" size="sm" aria-label="下一页资料" disabled={knowledge.page + 1 >= pages || knowledge.documentsLoading} onClick={() => knowledge.setPage(knowledge.page + 1)}>下一页</Button>
      </div>
    </nav>
  </section>;
}

function SearchHit({ hit }: { hit: KnowledgeHit }) {
  const sourcePosition = ["rule", "business_rule"].includes(hit.kind) ? "片段" : "行";
  return <li className="min-w-0 space-y-2 border-t py-3 text-sm">
    <div className="flex flex-wrap items-start gap-2">
      <h4 className="min-w-0 break-all font-semibold">{hit.title || hit.table_name || "参考资料"}</h4>
      <span className="text-xs text-amber-800 dark:text-amber-300">{hit.confidence === "explicit" ? "原文记录" : "推断，待核验"}</span>
      {hit.retained_previous_version && <span className="text-xs font-medium text-amber-800 dark:text-amber-300">旧版本（新导入失败）</span>}
    </div>
    <p className="break-all text-xs text-muted-foreground">
      来源：{hit.source_path} · 知识域：{hit.namespace}{hit.sheet_name ? ` · 工作表：${hit.sheet_name}` : ""}
      {hit.row_number > 0 ? ` · 第 ${hit.row_number} ${sourcePosition}` : ""}{hit.document_revision ? ` · 版本 ${hit.document_revision}` : ""}
    </p>
    <dl className="grid grid-cols-[4rem_minmax(0,1fr)] gap-x-3 gap-y-1">
      {[["表名", hit.table_name], ["字段", hit.field_name], ["类型", hit.data_type], ["字段解释", hit.description], ["代码定义", hit.code_values]].filter(([, value]) => value).map(([label, value]) =>
        <div key={label} className="contents"><dt className="text-muted-foreground">{label}</dt><dd className="min-w-0 whitespace-pre-wrap break-all">{value}</dd></div>)}
    </dl>
    <details className="text-muted-foreground"><summary className="w-fit cursor-pointer rounded-sm focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-emerald-600">查看原文摘录</summary>
      <p className="mt-2 whitespace-pre-wrap break-all text-foreground">{hit.text}</p>
    </details>
  </li>;
}

export function KnowledgeSearch({ knowledge }: { knowledge: Knowledge }) {
  const id = useId(), [query, setQuery] = useState(""), [namespace, setNamespace] = useState("");
  const submit = (event: FormEvent) => { event.preventDefault(); knowledge.submitSearch(query, namespace); };
  return <section className="space-y-3 border-t py-5" aria-labelledby={id + "-heading"}>
    <h3 id={id + "-heading"} className="text-base font-semibold">检索与核验</h3>
    <form onSubmit={submit} className="flex flex-col gap-3 sm:flex-row sm:items-end">
      <div className="min-w-0 flex-1 space-y-1"><label htmlFor={id + "-query"} className="text-sm">检索词</label>
        <Input id={id + "-query"} value={query} onChange={(event) => setQuery(event.target.value)} maxLength={1000} placeholder="表名、字段名、业务含义或代码，如 001" />
      </div>
      <div className="flex min-w-0 flex-col gap-1"><label htmlFor={id + "-namespace"} className="text-sm">检索知识域</label>
        <NamespaceFilter id={id + "-namespace"} value={namespace} values={knowledge.stats?.namespaces || []} onChange={setNamespace} />
      </div>
      <Button type="submit" variant="outline" disabled={!query.trim() || knowledge.searchLoading} aria-label="检索知识"><Search aria-hidden="true" />检索</Button>
    </form>
    {knowledge.searchLoading && <p role="status" className="text-sm text-muted-foreground">正在检索…</p>}
    {knowledge.searched && !knowledge.searchLoading && !knowledge.error && knowledge.searchResults.length === 0 && <p role="status" className="text-sm text-muted-foreground">没有匹配的知识，请尝试表名、字段名或更短的业务词。</p>}
    <ul data-testid="knowledge-search-results" className="min-w-0" aria-busy={knowledge.searchLoading}>{knowledge.searchResults.map((hit) => <SearchHit key={hit.id} hit={hit} />)}</ul>
  </section>;
}
