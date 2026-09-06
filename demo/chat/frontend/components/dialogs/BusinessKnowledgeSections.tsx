"use client";

import { useId, useState, type FormEvent } from "react";
import { Search, Trash2 } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { KNOWLEDGE_PAGE_SIZE, type KnowledgeDocument, type KnowledgeHit, type KnowledgeSearchScope, type KnowledgeTableStructure } from "@/lib/businessKnowledge";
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

type SearchGroupKey = "table" | "field" | "meaning" | "definition" | "rule" | "other";
type SearchScope = KnowledgeSearchScope;
type SearchGroup = Readonly<{ key: SearchGroupKey; label: string; description: string; hits: readonly KnowledgeHit[] }>;
const SEARCH_RESULT_PAGE_SIZE = 10;

const SEARCH_SCOPES: readonly Readonly<{ value: SearchScope; label: string }>[] = [
  { value: "all", label: "全部知识" }, { value: "table", label: "数据表名" },
  { value: "field", label: "英文字段名" }, { value: "meaning", label: "中文字段名 / 字段说明" },
  { value: "definition", label: "字段定义 / 代码" }, { value: "rule", label: "业务规范" },
];

const SEARCH_GROUP_COPY: Readonly<Record<SearchGroupKey, Readonly<{ label: string; description: string }>>> = {
  table: { label: "数据表名", description: "按已导入的数据表名命中" },
  field: { label: "英文字段名", description: "按物理字段名、字段代码命中" },
  meaning: { label: "中文字段名 / 字段说明", description: "按中文名、业务含义、字段说明命中" },
  definition: { label: "字段定义 / 代码", description: "按数据类型、默认值、代码取值命中" },
  rule: { label: "业务规范", description: "按业务规则、规范片段命中" },
  other: { label: "其他关联记录", description: "原文摘录中关联命中，建议核验来源" },
};

function matched(value: string, query: string) {
  return value.toLocaleLowerCase().includes(query.toLocaleLowerCase());
}

function searchGroupKey(hit: KnowledgeHit, query: string): SearchGroupKey {
  if (["rule", "business_rule"].includes(hit.kind)) return "rule";
  if (matched(hit.table_name, query)) return "table";
  if (matched(hit.field_name, query)) return "field";
  if (matched(hit.description, query)) return "meaning";
  if (matched(hit.data_type, query) || matched(hit.code_values, query)) return "definition";
  return "other";
}

function groupedSearchResults(results: readonly KnowledgeHit[], query: string, scope: SearchScope): readonly SearchGroup[] {
  const groups = results.reduce<Readonly<Record<SearchGroupKey, readonly KnowledgeHit[]>>>((current, hit) => {
    const key = searchGroupKey(hit, query);
    return { ...current, [key]: [...current[key], hit] };
  }, { table: [], field: [], meaning: [], definition: [], rule: [], other: [] });
  const keys = scope === "all" ? Object.keys(SEARCH_GROUP_COPY) as SearchGroupKey[] : [scope];
  return keys.map((key) => ({ key, ...SEARCH_GROUP_COPY[key], hits: groups[key] })).filter((group) => group.hits.length > 0);
}

type TableSearchSummary = Readonly<{ table_name: string; field_total: number; row_count: number | null; description: string; sources: readonly string[] }>;

function recordedTableRowCount(text: string): number | null {
  const match = /(?:^|[；;\s])(数据行数|记录数|row_count|rowcount|行数)\s*[:：=]\s*([0-9][0-9,，]*)/i.exec(text);
  return match ? Number(match[2].replace(/[，,]/g, "")) : null;
}

function tableSearchSummaries(hits: readonly KnowledgeHit[]): readonly TableSearchSummary[] {
  return Object.values(hits.reduce<Record<string, TableSearchSummary>>((current, hit) => {
    const previous = current[hit.table_name];
    const rowCount = recordedTableRowCount(hit.text);
    const source = [hit.source_path, hit.sheet_name].filter(Boolean).join(" · ");
    const sources = previous ? [...previous.sources, source].filter((value, index, values) => value && values.indexOf(value) === index) : (source ? [source] : []);
    return { ...current, [hit.table_name]: {
      table_name: hit.table_name,
      field_total: Math.max(previous?.field_total || 0, hit.table_field_total || 0),
      row_count: previous?.row_count ?? rowCount,
      description: previous?.description || hit.description,
      sources,
    } };
  }, {})).sort((left, right) => left.table_name.localeCompare(right.table_name));
}

function TableSearchResults({ group, page, onPageChange }: { group: SearchGroup; page: number; onPageChange: (page: number) => void }) {
  const summaries = tableSearchSummaries(group.hits), pages = Math.max(1, Math.ceil(summaries.length / SEARCH_RESULT_PAGE_SIZE));
  const currentPage = Math.min(page, pages - 1), offset = currentPage * SEARCH_RESULT_PAGE_SIZE;
  const rows = summaries.slice(offset, offset + SEARCH_RESULT_PAGE_SIZE);
  return <section id={`knowledge-search-${group.key}`} className="space-y-2" aria-label={`${group.label}检索结果`}>
    <div className="flex flex-wrap items-baseline justify-between gap-x-3 gap-y-1"><h4 className="text-sm font-semibold">{group.label}</h4>
      <p className="text-xs text-muted-foreground">匹配 {summaries.length.toLocaleString("zh-CN")} 张表；每页显示 {SEARCH_RESULT_PAGE_SIZE} 张。</p>
    </div>
    <div className="overflow-x-auto rounded-md border" tabIndex={0} aria-label="数据表名结果表格">
      <table data-testid="knowledge-search-table-summary" className="min-w-[900px] w-full border-collapse text-left text-sm">
        <thead className="bg-muted/60 text-xs text-muted-foreground"><tr>
          <th className="w-14 px-3 py-2 font-medium">序号</th><th className="min-w-52 px-3 py-2 font-medium">数据表名</th>
          <th className="min-w-28 px-3 py-2 font-medium">字段数量</th><th className="min-w-36 px-3 py-2 font-medium">数据行数</th>
          <th className="min-w-64 px-3 py-2 font-medium">表说明</th><th className="min-w-64 px-3 py-2 font-medium">资料来源</th>
        </tr></thead>
        <tbody>{rows.map((table, index) => <tr key={table.table_name} className="border-t align-top">
          <td className="px-3 py-2 tabular-nums text-muted-foreground">{offset + index + 1}</td>
          <td className="px-3 py-2 break-all font-mono font-medium">{table.table_name}</td>
          <td className="px-3 py-2 tabular-nums">{table.field_total ? table.field_total.toLocaleString("zh-CN") : "未统计"}</td>
          <td className="px-3 py-2 tabular-nums">{table.row_count === null ? "资料中未记录" : table.row_count.toLocaleString("zh-CN")}</td>
          <td className="px-3 py-2 whitespace-pre-wrap break-words">{table.description || "—"}</td>
          <td className="px-3 py-2 text-xs leading-5 text-muted-foreground">{table.sources.join("；") || "—"}</td>
        </tr>)}</tbody>
      </table>
    </div>
    <SearchResultPagination group={group} page={currentPage} pages={pages} onPageChange={onPageChange} />
  </section>;
}

function SearchResultPagination({ group, page, pages, onPageChange }: { group: SearchGroup; page: number; pages: number; onPageChange: (page: number) => void }) {
  return <nav aria-label={`${group.label}结果分页`} className="flex flex-wrap items-center justify-between gap-3 text-sm">
    <span className="text-muted-foreground">第 {page + 1} / {pages} 页</span>
    <div className="flex gap-2"><Button type="button" variant="outline" size="sm" disabled={page === 0} onClick={() => onPageChange(page - 1)}>上一页</Button>
      <Button type="button" variant="outline" size="sm" disabled={page + 1 >= pages} onClick={() => onPageChange(page + 1)}>下一页</Button></div>
  </nav>;
}

function SearchResultsTable({ group, page, onPageChange }: { group: SearchGroup; page: number; onPageChange: (page: number) => void }) {
  const pages = Math.max(1, Math.ceil(group.hits.length / SEARCH_RESULT_PAGE_SIZE));
  const currentPage = Math.min(page, pages - 1), offset = currentPage * SEARCH_RESULT_PAGE_SIZE;
  const rows = group.hits.slice(offset, offset + SEARCH_RESULT_PAGE_SIZE);
  return <section id={`knowledge-search-${group.key}`} className="space-y-2" aria-label={`${group.label}检索结果`}>
    <div className="flex flex-wrap items-baseline justify-between gap-x-3 gap-y-1"><h4 className="text-sm font-semibold">{group.label}</h4>
      <p className="text-xs text-muted-foreground">共 {group.hits.length.toLocaleString("zh-CN")} 条候选记录；每页显示 {SEARCH_RESULT_PAGE_SIZE} 条。</p>
    </div>
    <div className="overflow-x-auto rounded-md border" tabIndex={0} aria-label={`${group.label}结果表格`}>
      <table data-testid="knowledge-search-result-table" className="min-w-[1180px] w-full border-collapse text-left text-sm">
        <thead className="bg-muted/60 text-xs text-muted-foreground"><tr>
          <th className="w-14 px-3 py-2 font-medium">序号</th><th className="min-w-40 px-3 py-2 font-medium">数据表名</th>
          <th className="min-w-40 px-3 py-2 font-medium">英文字段名</th><th className="min-w-52 px-3 py-2 font-medium">中文字段名 / 字段说明</th>
          <th className="min-w-40 px-3 py-2 font-medium">字段定义 / 类型</th><th className="min-w-52 px-3 py-2 font-medium">代码取值 / 默认值</th>
          <th className="min-w-64 px-3 py-2 font-medium">备注与来源</th>
        </tr></thead>
        <tbody>{rows.map((hit, index) => {
          const sourcePosition = ["rule", "business_rule"].includes(hit.kind) ? "片段" : "行";
          return <tr key={hit.id} className="border-t align-top">
            <td className="px-3 py-2 tabular-nums text-muted-foreground">{offset + index + 1}</td>
            <td className="px-3 py-2 break-all font-mono font-medium">{hit.table_name || hit.title || "—"}</td>
            <td className="px-3 py-2 break-all font-mono">{hit.field_name || "—"}</td>
            <td className="px-3 py-2 whitespace-pre-wrap break-words">{hit.description || "—"}</td>
            <td className="px-3 py-2 whitespace-pre-wrap break-all font-mono">{hit.data_type || "—"}</td>
            <td className="px-3 py-2 whitespace-pre-wrap break-words">{hit.code_values || "—"}</td>
            <td className="px-3 py-2 text-xs leading-5 text-muted-foreground"><p className="break-all">{hit.source_path} · {hit.namespace}{hit.sheet_name ? ` · ${hit.sheet_name}` : ""}{hit.row_number > 0 ? ` · 第 ${hit.row_number} ${sourcePosition}` : ""}</p>
              <p>{hit.confidence === "explicit" ? "原文记录" : "推断，待核验"}{hit.retained_previous_version ? " · 旧版本（新导入失败）" : ""}</p>
              {hit.text && <details><summary className="w-fit cursor-pointer rounded-sm focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-emerald-600">查看原文摘录</summary><p className="mt-1 whitespace-pre-wrap break-all text-foreground">{hit.text}</p></details>}
            </td>
          </tr>;
        })}</tbody>
      </table>
    </div>
    <SearchResultPagination group={group} page={currentPage} pages={pages} onPageChange={onPageChange} />
  </section>;
}

export function KnowledgeSearch({ knowledge }: { knowledge: Knowledge }) {
  const id = useId(), [query, setQuery] = useState(""), [namespace, setNamespace] = useState(""), [scope, setScope] = useState<SearchScope>("all");
  const [selectedGroup, setSelectedGroup] = useState<SearchGroupKey | null>(null), [resultPage, setResultPage] = useState(0);
  const submit = (event: FormEvent) => { event.preventDefault(); knowledge.submitSearch(query, namespace, scope); setSelectedGroup(null); setResultPage(0); };
  const searchedQuery = knowledge.searchQuery || query.trim();
  const groups = groupedSearchResults(knowledge.searchResults, searchedQuery, scope);
  const activeGroup = groups.find((group) => group.key === selectedGroup) || groups[0] || null;
  return <section className="space-y-3 border-t py-5" aria-labelledby={id + "-heading"}>
    <div className="space-y-1"><h3 id={id + "-heading"} className="text-base font-semibold">检索与核验</h3>
      <p className="text-xs leading-5 text-muted-foreground">先按命中位置分类，再点击顶部卡片查看该类结果表格。字段定义、代码和来源会直接显示在表格中。</p>
    </div>
    <form onSubmit={submit} className="flex flex-col gap-3 lg:flex-row lg:items-end">
      <div className="min-w-0 flex-1 space-y-1"><label htmlFor={id + "-query"} className="text-sm">检索词</label>
        <Input id={id + "-query"} value={query} onChange={(event) => setQuery(event.target.value)} maxLength={1000} placeholder="表名、字段名、业务含义或代码，如 001" />
      </div>
      <div className="flex min-w-0 flex-col gap-1"><label htmlFor={id + "-namespace"} className="text-sm">检索知识域</label>
        <NamespaceFilter id={id + "-namespace"} value={namespace} values={knowledge.stats?.namespaces || []} onChange={setNamespace} />
      </div>
      <div className="flex min-w-0 flex-col gap-1"><label htmlFor={id + "-scope"} className="text-sm">检索目标</label>
        <select id={id + "-scope"} value={scope} onChange={(event) => { setScope(event.target.value as SearchScope); setSelectedGroup(null); setResultPage(0); }} className={SELECT_STYLE}>
          {SEARCH_SCOPES.map((option) => <option key={option.value} value={option.value}>{option.label}</option>)}
        </select>
      </div>
      <Button type="submit" variant="outline" disabled={!query.trim() || knowledge.searchLoading} aria-label="检索知识"><Search aria-hidden="true" />检索</Button>
    </form>
    {knowledge.searchLoading && <p role="status" className="text-sm text-muted-foreground">正在检索…</p>}
    {knowledge.searched && !knowledge.searchLoading && !knowledge.error && knowledge.searchResults.length === 0 && <p role="status" className="text-sm text-muted-foreground">没有匹配的知识，请尝试表名、字段名或更短的业务词。</p>}
    {knowledge.searched && !knowledge.searchLoading && knowledge.searchResults.length > 0 && <div data-testid="knowledge-search-results" className="min-w-0 space-y-3" aria-busy={knowledge.searchLoading}>
      <nav className="overflow-x-auto border-b" aria-label="检索结果分类"><div data-testid="knowledge-search-groups" className="flex min-w-max gap-2 px-1 pb-2" role="tablist">
        {groups.map((group) => <button key={group.key} type="button" role="tab" aria-selected={activeGroup?.key === group.key} aria-controls={`knowledge-search-${group.key}`}
          onClick={() => { setSelectedGroup(group.key); setResultPage(0); }}
          className={"min-w-48 rounded-t-md border px-3 py-2 text-left text-sm transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-emerald-600 " + (activeGroup?.key === group.key ? "border-emerald-700 bg-emerald-700 text-white" : "bg-muted/30 hover:bg-muted") }>
          <span className="flex items-center justify-between gap-3"><span className="font-medium">{group.label}</span><span className="tabular-nums">{group.hits.length}</span></span>
          <span className={"mt-1 block text-xs " + (activeGroup?.key === group.key ? "text-emerald-50" : "text-muted-foreground")}>{group.description}</span>
        </button>)}
      </div></nav>
      <p className="text-xs text-muted-foreground">本次返回 {knowledge.searchResults.length} 条候选记录（最多显示 50 条）。</p>
      {activeGroup ? (activeGroup.key === "table" ? <TableSearchResults group={activeGroup} page={resultPage} onPageChange={setResultPage} /> : <SearchResultsTable group={activeGroup} page={resultPage} onPageChange={setResultPage} />) : <p className="py-5 text-sm text-muted-foreground">当前检索目标下没有匹配项；可切换为“全部知识”查看关联记录。</p>}
    </div>}
  </section>;
}

export function KnowledgeTableRecordPreview({ knowledge }: { knowledge: Knowledge }) {
  const id = useId(), [query, setQuery] = useState("");
  const submit = (event: FormEvent) => { event.preventDefault(); knowledge.previewTableRecords(query); };
  const preview = knowledge.tableRecordPreview;
  return <section className="space-y-3 border-t py-5" aria-labelledby={id + "-heading"}>
    <div className="space-y-1"><h3 id={id + "-heading"} className="text-base font-semibold">已导入表结构预览</h3>
      <p className="text-xs leading-5 text-muted-foreground">仅对离线知识库记录的“数据表名”字段进行中英文模糊过滤，不访问已连接的业务数据库。可输入很短的词，如 a、布控；先选择表名，再完整查看该表全部字段。</p>
    </div>
    <form onSubmit={submit} className="flex flex-col gap-3 sm:flex-row sm:items-end">
      <div className="min-w-0 flex-1 space-y-1"><label htmlFor={id + "-query"} className="text-sm">数据表名筛选</label>
        <Input id={id + "-query"} value={query} onChange={(event) => setQuery(event.target.value)} maxLength={100} placeholder="英文或中文数据表名，如 CUSTOMS_DECL、报关单" />
      </div>
      <Button type="submit" variant="outline" disabled={!query.trim() || knowledge.tableRecordPreviewLoading} aria-label="预览知识库记录"><Search aria-hidden="true" />查看表结构</Button>
    </form>
    {knowledge.tableRecordPreviewLoading && <p role="status" className="text-sm text-muted-foreground">正在读取知识库记录…</p>}
    {knowledge.tablePreviewError ? <p role="alert" className="text-sm text-red-700 dark:text-red-400">表结构预览暂时不可用：{knowledge.tablePreviewError}</p> : null}
    {knowledge.tableRecordPreviewSearched && !knowledge.tableRecordPreviewLoading && preview && <div data-testid="knowledge-table-record-preview" className="space-y-2">
      <p className="text-sm text-muted-foreground">匹配 {preview.table_total.toLocaleString("zh-CN")} 张表；每页显示 10 张。</p>
      {preview.tables.length === 0 ? <p role="status" className="text-sm text-muted-foreground">没有数据表名匹配的已导入字段结构。</p> : <>
        <ul data-testid="knowledge-table-candidates" className="divide-y rounded-md border">
          {preview.tables.map((table) => <li key={table.table_name} className="flex flex-wrap items-center justify-between gap-2 p-3">
            <div className="min-w-0"><p className="break-all font-mono text-sm font-medium">{table.table_name}</p><p className="mt-1 text-xs text-muted-foreground">{table.field_total.toLocaleString("zh-CN")} 个字段</p></div>
            <Button type="button" variant={knowledge.selectedTableName === table.table_name ? "default" : "outline"} size="sm" onClick={() => knowledge.selectPreviewTable(table.table_name)} aria-label={`查看 ${table.table_name} 的表结构`}>
              查看字段
            </Button>
          </li>)}
        </ul>
        <nav aria-label="表名候选分页" className="flex flex-wrap items-center justify-between gap-3 text-sm">
          <span className="text-muted-foreground">第 {Math.floor(preview.offset / preview.limit) + 1} / {Math.max(1, Math.ceil(preview.table_total / preview.limit))} 页</span>
          <div className="flex gap-2"><Button type="button" variant="outline" size="sm" disabled={preview.offset === 0} onClick={() => knowledge.setTablePreviewPage(Math.max(0, preview.offset - preview.limit))}>上一页</Button>
            <Button type="button" variant="outline" size="sm" disabled={preview.offset + preview.limit >= preview.table_total} onClick={() => knowledge.setTablePreviewPage(preview.offset + preview.limit)}>下一页</Button></div>
        </nav>
      </>}
      {knowledge.tableStructureLoading && <p role="status" className="text-sm text-muted-foreground">正在读取所选表的全部字段…</p>}
      {knowledge.tableStructure ? <TableStructure table={knowledge.tableStructure} /> : null}
    </div>}
  </section>;
}

function TableStructure({ table }: { table: KnowledgeTableStructure }) {
  return <section className="space-y-2" aria-label={`${table.table_name} 字段结构`}>
    <div className="flex flex-wrap items-baseline justify-between gap-x-3 gap-y-1"><h4 className="font-mono text-sm font-semibold">{table.table_name}</h4>
      <p className="text-xs text-muted-foreground">共 {table.field_total.toLocaleString("zh-CN")} 个字段，已完整展示。</p>
    </div>
    <div className="overflow-x-auto rounded-md border" tabIndex={0} aria-label={`${table.table_name} 字段列表`}>
      <table className="min-w-[900px] w-full border-collapse text-left text-sm">
        <thead className="bg-muted/60 text-xs text-muted-foreground"><tr>
          <th className="w-14 px-3 py-2 font-medium">序号</th><th className="min-w-40 px-3 py-2 font-medium">英文字段名</th>
          <th className="min-w-52 px-3 py-2 font-medium">中文名 / 字段说明</th><th className="min-w-40 px-3 py-2 font-medium">字段定义 / 类型</th>
          <th className="min-w-52 px-3 py-2 font-medium">代码取值 / 默认值</th><th className="min-w-64 px-3 py-2 font-medium">备注与来源</th>
        </tr></thead>
        <tbody>{table.fields.map((field, index) => <tr key={field.id} className="border-t align-top">
          <td className="px-3 py-2 tabular-nums text-muted-foreground">{index + 1}</td>
          <td className="px-3 py-2 font-mono font-medium break-all">{field.field_name}</td>
          <td className="px-3 py-2 whitespace-pre-wrap break-words">{field.description || "—"}</td>
          <td className="px-3 py-2 font-mono whitespace-pre-wrap break-all">{field.data_type || "—"}</td>
          <td className="px-3 py-2 whitespace-pre-wrap break-words">{field.code_values || "—"}</td>
          <td className="px-3 py-2 text-xs leading-5 text-muted-foreground"><p>{field.source_path}{field.sheet_name ? ` · ${field.sheet_name}` : ""}{field.row_number > 0 ? ` · 第 ${field.row_number} 行` : ""}</p>
            {field.confidence === "database_observed" ? <p className="mt-1">当前数据库探查事实</p> : null}</td>
        </tr>)}</tbody>
      </table>
    </div>
  </section>;
}
