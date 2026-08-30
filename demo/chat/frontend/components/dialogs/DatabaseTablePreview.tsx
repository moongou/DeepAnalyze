"use client";

import { useEffect, useId, useState, type FormEvent } from "react";
import { useQuery } from "@tanstack/react-query";
import { Table2 } from "lucide-react";
import { getStoredAuthToken } from "@/lib/auth";
import {
  findKnowledgeTables,
  KnowledgeApiError,
  previewKnowledgeTable,
  type KnowledgeTablePreview,
} from "@/lib/businessKnowledge";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";

export type DatabasePreviewSource = Readonly<{ id: string; label: string }>;

const SELECT_STYLE = "h-9 min-w-0 rounded-md border border-input bg-background px-3 text-sm focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-emerald-600 disabled:opacity-50";

function previewError(error: unknown): string {
  return error instanceof KnowledgeApiError ? error.message : "无法读取数据库预览，请检查本机服务后重试。";
}

function PreviewValue({ value }: { value: unknown }) {
  return <>{value === null || value === undefined || value === "" ? "—" : String(value)}</>;
}

function PreviewRows({ preview, loading }: { preview: KnowledgeTablePreview | null; loading: boolean }) {
  if (loading) return <p role="status" className="text-sm text-muted-foreground">正在读取最多 10 行样例…</p>;
  if (!preview) return null;
  if (preview.rows.length === 0) return <p role="status" className="text-sm text-muted-foreground">该表当前没有可展示的数据行。</p>;
  return <div data-testid="database-table-preview" className="space-y-2">
    <p className="text-xs text-muted-foreground">数据源：{preview.source_label || preview.source_id} · 表：{preview.display_name || preview.table_id} · 最多展示 {preview.row_limit} 行，不写入、不发送给模型。</p>
    <div className="max-h-80 overflow-auto rounded-md border" role="region" aria-label={`${preview.display_name || preview.table_id} 样例数据`}>
      <table className="min-w-full border-collapse text-left text-xs">
        <thead className="sticky top-0 bg-muted/95 text-foreground"><tr>{preview.columns.map((column) => <th key={column} className="whitespace-nowrap border-b px-3 py-2 font-medium">{column}</th>)}</tr></thead>
        <tbody>{preview.rows.map((row, index) => <tr key={index} className="border-b last:border-0">{preview.columns.map((column) =>
          <td key={column} className="max-w-80 whitespace-pre-wrap break-words px-3 py-2 align-top"><PreviewValue value={row[column]} /></td>)}</tr>)}</tbody>
      </table>
    </div>
  </div>;
}

export function DatabaseTablePreview({ sources }: { sources: readonly DatabasePreviewSource[] }) {
  const id = useId();
  const [token, setToken] = useState("");
  const [sourceId, setSourceId] = useState(sources[0]?.id || "");
  const [query, setQuery] = useState("");
  const [lookup, setLookup] = useState<{ sourceId: string; query: string } | null>(null);
  const [previewRequest, setPreviewRequest] = useState<{ sourceId: string; tableId: string } | null>(null);
  const hasSelectedSource = sources.some((source) => source.id === sourceId);
  const firstSourceId = sources[0]?.id || "";
  useEffect(() => { setToken(getStoredAuthToken()); }, []);
  useEffect(() => {
    if (!hasSelectedSource) {
      setSourceId(firstSourceId);
      setLookup(null);
      setPreviewRequest(null);
    }
  }, [firstSourceId, hasSelectedSource]);
  const options = useQuery({
    queryKey: ["database-table-options", token, lookup?.sourceId, lookup?.query],
    queryFn: ({ signal }) => findKnowledgeTables(token, signal, lookup!.sourceId, lookup!.query),
    enabled: Boolean(token && lookup?.sourceId && lookup?.query), retry: false, gcTime: 0, networkMode: "always" as const,
  });
  const preview = useQuery({
    queryKey: ["database-table-preview", token, previewRequest?.sourceId, previewRequest?.tableId],
    queryFn: ({ signal }) => previewKnowledgeTable(token, signal, previewRequest!.sourceId, previewRequest!.tableId),
    enabled: Boolean(token && previewRequest?.sourceId && previewRequest?.tableId), retry: false, gcTime: 0, networkMode: "always" as const,
  });
  const submit = (event: FormEvent) => {
    event.preventDefault();
    const normalized = query.trim();
    if (sourceId && normalized && normalized.length <= 100) {
      setPreviewRequest(null);
      setLookup({ sourceId, query: normalized });
    }
  };
  const error = options.error || preview.error;
  return <section className="space-y-3 rounded-lg border border-slate-200 bg-white p-4 dark:border-slate-800 dark:bg-slate-950" aria-labelledby={id + "-heading"}>
    <div className="space-y-1"><h3 id={id + "-heading"} className="text-sm font-semibold">连接数据库样例预览</h3>
      <p className="text-xs leading-5 text-muted-foreground">按英文物理表名或已导入的中文表名查找实际连接数据库中的表；选中后只读展示最多 10 行，不执行自定义 SQL。</p>
    </div>
    {sources.length === 0 ? <p role="status" className="text-sm text-muted-foreground">请先保存一个可访问的数据源连接，再查看表样例。</p> : <>
      <form onSubmit={submit} className="flex flex-col gap-3 lg:flex-row lg:items-end">
        <div className="flex min-w-0 flex-col gap-1 lg:w-64"><label htmlFor={id + "-source"} className="text-sm">数据源</label>
          <select id={id + "-source"} value={sourceId} onChange={(event) => {
            setSourceId(event.target.value);
            setLookup(null);
            setPreviewRequest(null);
          }} className={SELECT_STYLE}>
            {sources.map((source) => <option key={source.id} value={source.id}>{source.label}</option>)}
          </select>
        </div>
        <div className="min-w-0 flex-1 space-y-1"><label htmlFor={id + "-query"} className="text-sm">数据表名称</label>
          <Input id={id + "-query"} value={query} onChange={(event) => setQuery(event.target.value)} maxLength={100} placeholder="英文表名或中文表名，如 CUSTOMS_DECL、报关单" />
        </div>
        <Button type="submit" variant="outline" disabled={!token || !sourceId || !query.trim() || options.isFetching} aria-label="查找连接数据库数据表"><Table2 aria-hidden="true" />查找数据表</Button>
      </form>
      {!token && <p role="alert" className="text-sm text-red-700 dark:text-red-400">请先登录后再查看连接数据库的样例数据。</p>}
      {options.isFetching && <p role="status" className="text-sm text-muted-foreground">正在核对离线知识与数据库实际表…</p>}
      {lookup && !options.isFetching && options.data && options.data.tables.length === 0 && <p role="status" className="text-sm text-muted-foreground">未找到匹配的数据表。请尝试更短的英文表名或中文业务名。</p>}
      {error && <p role="alert" className="text-sm text-red-700 dark:text-red-400">{previewError(error)}</p>}
      <ul data-testid="database-table-options" className="divide-y rounded-md border">
        {(options.data?.tables || []).map((table) => <li key={table.id} className="p-2"><button type="button" className="w-full rounded-sm px-2 py-1 text-left hover:bg-muted focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-emerald-600"
          onClick={() => setPreviewRequest({ sourceId, tableId: table.id })}>
          <span className="font-medium">{table.display_name || table.table_name}</span>{table.comment ? <span className="ml-2 text-xs text-muted-foreground">{table.comment}</span> : null}
          {table.match_sources.length > 0 ? <span className="ml-2 text-xs text-emerald-700 dark:text-emerald-400">{table.match_sources.join("、")}</span> : null}
        </button></li>)}
      </ul>
      <PreviewRows preview={preview.data?.preview || null} loading={preview.isFetching} />
    </>}
  </section>;
}
