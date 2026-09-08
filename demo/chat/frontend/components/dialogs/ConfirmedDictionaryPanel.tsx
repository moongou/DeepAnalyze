"use client";

import { useEffect, useState } from 'react';
import { Button } from '@/components/ui/button';
import { Input } from '@/components/ui/input';
import { knowledgeJson, errorMessage } from '@/lib/knowledge-api';

interface Source { source_id: string; source_label: string; refreshed_at: string; table_count: number; column_count: number }
interface Table { table_name: string; chinese_name: string; description: string; column_count: number; conflict_count: number }
interface Field {
  field_name: string; data_type: string; data_length: string | number | null; chinese_name: string;
  description: string; code_values: string; db_comment: string; is_partition: boolean;
  conflicts: unknown[]; provenance: Array<{filename?: string; source_path?: string; sheet_name?: string; row_number?: number; match?: string}>;
}
const PAGE = 50;
const searchFields = [['all', '全部内容'], ['table_name', '表名'], ['field_name', '字段名'], ['data_type', '数据类型'], ['data_length', '数据长度'], ['chinese_name', '中文名'], ['description', '定义 / 备注'], ['code_values', '代码解释'], ['source', '知识来源']];
const selectClass = 'h-9 rounded-md border bg-background px-2 text-sm';

function Pagination({ offset, total, onChange }: { offset: number; total: number; onChange: (offset: number) => void }) {
  return <div className="flex items-center justify-between gap-2 py-2 text-xs text-muted-foreground">
    <span>{total ? `${offset + 1}–${Math.min(offset + PAGE, total)} / ${total}` : '0 条'}</span>
    <div className="flex gap-2"><Button size="sm" variant="outline" disabled={!offset} onClick={() => onChange(Math.max(0, offset - PAGE))}>上一页</Button>
      <Button size="sm" variant="outline" disabled={offset + PAGE >= total} onClick={() => onChange(offset + PAGE)}>下一页</Button></div>
  </div>;
}

export function ConfirmedDictionaryPanel({ currentUser }: { currentUser: string | null }) {
  const [sources, setSources] = useState<Source[]>([]);
  const [sourceId, setSourceId] = useState('');
  const [tables, setTables] = useState<Table[]>([]);
  const [table, setTable] = useState('');
  const [fields, setFields] = useState<Field[]>([]);
  const [tableTotal, setTableTotal] = useState(0);
  const [fieldTotal, setFieldTotal] = useState(0);
  const [tableOffset, setTableOffset] = useState(0);
  const [fieldOffset, setFieldOffset] = useState(0);
  const [query, setQuery] = useState('');
  const [filter, setFilter] = useState({ q: '', field: 'all', match: 'contains' });
  const [revision, setRevision] = useState(0);
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  const [loading, setLoading] = useState(false);
  const [fieldLoading, setFieldLoading] = useState(false);
  useEffect(() => {
    const controller = new AbortController();
    setError('');
    knowledgeJson<{sources: Source[]}>('/v1/confirmed-dictionary/sources', { signal: controller.signal })
      .then(data => { setSources(data.sources); setSourceId(old => data.sources.some(item => item.source_id === old) ? old : data.sources[0]?.source_id || ''); })
      .catch(err => { if (!controller.signal.aborted) setError(errorMessage(err)); });
    return () => controller.abort();
  }, [currentUser, revision]);
  useEffect(() => {
    if (!sourceId) { setTables([]); setFields([]); setTable(''); setTableTotal(0); setFieldTotal(0); return; }
    const controller = new AbortController();
    setLoading(true); setError(''); setTables([]); setTable(''); setFields([]);
    const params = new URLSearchParams({ source_id: sourceId, ...filter, offset: String(tableOffset), limit: String(PAGE) });
    knowledgeJson<{items: Table[]; total: number}>(`/v1/confirmed-dictionary/tables?${params}`, { signal: controller.signal })
      .then(data => { setTables(data.items); setTableTotal(data.total); setTable(data.items[0]?.table_name || ''); setFieldOffset(0); })
      .catch(err => { if (!controller.signal.aborted) setError(errorMessage(err)); })
      .finally(() => { if (!controller.signal.aborted) setLoading(false); });
    return () => controller.abort();
  }, [sourceId, filter, tableOffset, revision]);
  useEffect(() => {
    if (!sourceId || !table) return;
    const controller = new AbortController();
    setFieldLoading(true); setFields([]);
    const params = new URLSearchParams({ source_id: sourceId, table_name: table, ...filter, offset: String(fieldOffset), limit: String(PAGE) });
    knowledgeJson<{items: Field[]; total: number}>(`/v1/confirmed-dictionary/fields?${params}`, { signal: controller.signal })
      .then(data => { setFields(data.items); setFieldTotal(data.total); })
      .catch(err => { if (!controller.signal.aborted) setError(errorMessage(err)); })
      .finally(() => { if (!controller.signal.aborted) setFieldLoading(false); });
    return () => controller.abort();
  }, [sourceId, table, filter, fieldOffset, revision]);
  async function rebuild() {
    setBusy(true); setError('');
    try { await knowledgeJson('/v1/confirmed-dictionary/rebuild', { method: 'POST', body: JSON.stringify({ source_id: sourceId }) }); setRevision(value => value + 1); }
    catch (err) { setError(errorMessage(err)); } finally { setBusy(false); }
  }
  const source = sources.find(item => item.source_id === sourceId);
  return <div className="flex h-[65vh] min-h-0 flex-col gap-3 py-3" aria-label="融合数据字典">
    <p className="text-sm text-muted-foreground">物理表名、字段名、类型与长度以当前数据库为准；同名离线资料补充业务含义。冲突保留来源，供核实。</p>
    <div className="flex flex-wrap items-center gap-2">
      <label className="text-sm" htmlFor="confirmed-source">数据源</label>
      <select id="confirmed-source" className={`${selectClass} min-w-48 max-w-full`} value={sourceId} onChange={event => { setSourceId(event.target.value); setTableOffset(0); setFieldOffset(0); }}>
        {!sources.length && <option value="">暂无实际结构</option>}
        {sources.map(item => <option key={item.source_id} value={item.source_id}>{item.source_label}</option>)}
      </select>
      <Button size="sm" variant="outline" disabled={!sourceId || busy} onClick={rebuild}>{busy ? '正在融合…' : '重新融合当前结构'}</Button>
      <Button size="sm" variant="ghost" onClick={() => setRevision(value => value + 1)}>刷新</Button>
      {source && <span className="text-xs text-muted-foreground">{source.table_count} 表 · {source.column_count} 字段 · {source.refreshed_at || '尚未融合'}</span>}
    </div>
    <form className="flex flex-wrap gap-2" onSubmit={event => { event.preventDefault(); setTableOffset(0); setFieldOffset(0); setFilter(old => ({ ...old, q: query })); }}>
      <Input aria-label="字典查询内容" className="min-w-40 flex-1" placeholder="输入表名、字段、中文含义或代码…" value={query} onChange={event => setQuery(event.target.value)} />
      <select aria-label="字典查询字段" className={selectClass} value={filter.field} onChange={event => { setTableOffset(0); setFieldOffset(0); setFilter(old => ({ ...old, field: event.target.value })); }}>{searchFields.map(([id, label]) => <option key={id} value={id}>{label}</option>)}</select>
      <select aria-label="字典匹配方式" className={selectClass} value={filter.match} onChange={event => { setTableOffset(0); setFieldOffset(0); setFilter(old => ({ ...old, match: event.target.value })); }}><option value="contains">模糊包含</option><option value="exact">精确匹配</option></select>
      <Button size="sm" type="submit">查询</Button>
    </form>
    {error && <p role="alert" className="text-sm text-red-600">{error}</p>}
    {!sources.length && !error ? <p className="p-6 text-sm text-muted-foreground">请先在“当前可用数据知识”读取数据库结构，或在“数据库设置 → 全量结构同步”同步结构，然后刷新。</p> : null}
    <div className="grid min-h-0 flex-1 grid-cols-1 gap-3 md:grid-cols-[240px_minmax(0,1fr)]">
      <section aria-label="数据表列表" className="flex min-h-0 flex-col border-r pr-3">
        <h3 className="text-sm font-medium">{source?.source_label || '数据源'} / 数据表</h3>
        <div className="min-h-0 flex-1 overflow-auto py-2">
          {loading ? <p role="status">正在查询…</p> : !tables.length ? <p className="text-sm text-muted-foreground">没有匹配的表</p> : tables.map(item => <button key={item.table_name} type="button" className={`mb-1 w-full rounded-md p-2 text-left text-sm break-all focus-visible:ring-2 ${table === item.table_name ? 'bg-emerald-50 text-emerald-900 dark:bg-emerald-950 dark:text-emerald-100' : 'hover:bg-muted'}`} aria-pressed={table === item.table_name} onClick={() => { setTable(item.table_name); setFieldOffset(0); }}>
            <span className="block font-mono">{item.table_name}</span><span className="block text-xs text-muted-foreground">{item.chinese_name} · {item.column_count} 字段{item.conflict_count ? ` · ${item.conflict_count} 处冲突` : ''}</span>
          </button>)}
        </div><Pagination offset={tableOffset} total={tableTotal} onChange={setTableOffset} />
      </section>
      <section aria-label="字段详情" className="flex min-h-0 flex-col">
        <h3 className="break-all text-sm font-medium">{table || '选择数据表查看字段'}</h3>
        <div className="min-h-0 flex-1 overflow-auto">
          {fieldLoading ? <p role="status" className="p-3">正在读取字段…</p> : fields.map(item => <details key={item.field_name} className="border-b py-3" open={Boolean(filter.q)}>
            <summary className="cursor-pointer text-sm"><span className="font-mono font-medium">{item.field_name}</span> {item.chinese_name} <span className="text-muted-foreground">{item.data_type} · 长度 {item.data_length ?? '未提供'}</span>{item.is_partition && ' · 分区字段'}{item.conflicts?.length > 0 && <span className="ml-2 text-amber-700">有待核实冲突</span>}</summary>
            <dl className="mt-3 grid grid-cols-[80px_minmax(0,1fr)] gap-2 whitespace-pre-wrap break-words text-sm"><dt className="text-muted-foreground">定义备注</dt><dd>{item.description || '未补充'}</dd><dt className="text-muted-foreground">数据库备注</dt><dd>{item.db_comment || '未提供'}</dd><dt className="text-muted-foreground">代码解释</dt><dd>{item.code_values || '未补充'}</dd><dt className="text-muted-foreground">来源</dt><dd>{item.provenance?.length ? item.provenance.map((entry, i) => <div key={i}>{entry.filename || entry.source_path} {entry.sheet_name} {entry.row_number ? `第 ${entry.row_number} 行` : ''} {entry.match}</div>) : '当前数据库技术结构'}</dd></dl>
            {item.conflicts?.length > 0 && <pre className="mt-2 whitespace-pre-wrap break-all bg-amber-50 p-2 text-xs text-amber-900 dark:bg-amber-950 dark:text-amber-100">{JSON.stringify(item.conflicts, null, 2)}</pre>}
          </details>)}
          {!fieldLoading && table && !fields.length && <p className="p-3 text-sm text-muted-foreground">该表没有符合当前查询条件的字段。</p>}
        </div><Pagination offset={fieldOffset} total={fieldTotal} onChange={setFieldOffset} />
      </section>
    </div>
  </div>;
}
