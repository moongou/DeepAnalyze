"use client";
import { useState } from 'react';
import { Button } from '@/components/ui/button';
import { Input } from '@/components/ui/input';
import { Textarea } from '@/components/ui/textarea';
import ReactMarkdown from 'react-markdown';
import { folderOptions, type TacticNode, type TacticSource } from '@/lib/tactics';
import { knowledgeJson, errorMessage } from '@/lib/knowledge-api';

interface Props {
  draft: TacticNode; nodes: TacticNode[]; sources: TacticSource[]; busy: boolean; dirty: boolean;
  onChange: (node: TacticNode) => void; onSave: () => void; onPublish: () => void; onWithdraw: () => void; onDelete: () => void;
  onPreview: (source: TacticSource) => void;
}
export function TacticEditor({ draft, nodes, sources, busy, dirty, onChange, onSave, onPublish, onWithdraw, onDelete, onPreview }: Props) {
  const [preview, setPreview] = useState(false);
  const [history, setHistory] = useState<TacticNode[]>([]);
  const [error, setError] = useState('');
  async function loadHistory() {
    try { const data = await knowledgeJson<{items: Array<TacticNode & {payload?: TacticNode}>}>(`/v1/tactics/nodes/${encodeURIComponent(draft.id)}/history`); setHistory(data.items.map(item => ({ ...(item.payload || item), version: item.version, created_at: item.created_at }))); setError(''); }
    catch (err) { setError(errorMessage(err)); }
  }
  return <section className="flex min-h-0 flex-1 flex-col gap-3" aria-label="战法编辑">
    <div className="flex flex-wrap items-center gap-2"><span className="text-sm font-medium">{draft.kind === 'folder' ? '目录' : '战法'} · {draft.status === 'published' ? '已发布，供类似分析参考' : '草稿，尚不参与分析'} · v{draft.version}</span>{dirty && <span className="text-xs text-amber-700">有未保存修改</span>}</div>
    <div className="grid grid-cols-1 gap-3 md:grid-cols-2"><label className="space-y-1 text-sm">名称<Input aria-label="战法名称" value={draft.title} maxLength={200} onChange={event => onChange({ ...draft, title: event.target.value })} /></label>
      <label className="space-y-1 text-sm">所属目录<select aria-label="战法所属目录" className="h-10 w-full rounded-md border bg-background px-2" value={draft.parent_id || ''} onChange={event => onChange({ ...draft, parent_id: event.target.value || null })}><option value="">根目录</option>{folderOptions(nodes, draft.kind === 'folder' ? draft.id : '').map(item => <option key={item.id} value={item.id}>{item.label}</option>)}</select></label></div>
    {draft.kind === 'tactic' && <>
      <div className="flex items-center justify-between"><label htmlFor="tactic-content" className="text-sm">分析方法与推理内容（Markdown）</label><Button size="sm" variant="ghost" onClick={() => setPreview(value => !value)}>{preview ? '继续编辑' : '阅读预览'}</Button></div>
      {preview ? <article className="prose prose-sm dark:prose-invert min-h-48 flex-1 overflow-auto rounded-md border p-4"><ReactMarkdown>{draft.content}</ReactMarkdown></article> : <Textarea id="tactic-content" className="min-h-48 flex-1 resize-none font-mono text-sm" value={draft.content} onChange={event => onChange({ ...draft, content: event.target.value })} />}
      <div className="space-y-1"><h4 className="text-sm font-medium">学习来源</h4>{draft.source_ids.length ? draft.source_ids.map(id => { const source = sources.find(item => item.id === id); return source ? <button key={id} type="button" className="block text-left text-sm text-emerald-700 underline dark:text-emerald-300" onClick={() => onPreview(source)}>{source.filename} · 查看原文</button> : <p key={id} className="text-xs text-amber-700">来源 {id} 暂不可用</p>; }) : <p className="text-xs text-muted-foreground">人工录入；未关联学习文章。</p>}</div>
      <p className="text-xs text-muted-foreground">审核适用范围、推理步骤和正反验证后发布。编辑保存将回到草稿；文章中的案例结论不作为新任务事实。</p>
    </>}
    <div className="flex flex-wrap gap-2"><Button size="sm" onClick={onSave} disabled={busy || !draft.title.trim() || (draft.kind === 'tactic' && !draft.content.trim())}>保存{draft.kind === 'tactic' ? '草稿' : '目录'}</Button>
      {draft.kind === 'tactic' && draft.id && <><Button size="sm" variant="outline" onClick={onPublish} disabled={busy || dirty || draft.status === 'published'}>审核并发布</Button><Button size="sm" variant="outline" onClick={onWithdraw} disabled={busy || dirty || draft.status !== 'published'}>撤销发布</Button><Button size="sm" variant="ghost" onClick={loadHistory}>版本记录</Button></>}
      {draft.id && <Button size="sm" variant="ghost" className="text-red-600" disabled={busy} onClick={onDelete}>删除{draft.kind === 'folder' ? '目录' : '战法'}</Button>}</div>
    {error && <p role="alert" className="text-sm text-red-600">{error}</p>}
    {!!history.length && <details className="max-h-48 overflow-auto border-t pt-2"><summary className="text-sm">历史版本（{history.length}）</summary>{history.map(item => <details key={item.version} className="py-2"><summary className="text-xs">v{item.version} · {item.status} · {item.updated_at || item.created_at}</summary><pre className="whitespace-pre-wrap text-xs">{item.content}</pre><Button size="sm" variant="ghost" onClick={() => onChange({ ...draft, content: item.content })}>以此内容恢复为待保存草稿</Button></details>)}</details>}
  </section>;
}
