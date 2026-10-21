"use client";
import { useEffect, useRef, useState } from 'react';
import { Button } from '@/components/ui/button';
import { Input } from '@/components/ui/input';
import { Textarea } from '@/components/ui/textarea';
import { downloadKnowledge, errorMessage, knowledgeJson, KnowledgeApiError } from '@/lib/knowledge-api';
import { folderOptions, isActiveTacticJob, mergeTacticSourceSelection, TACTIC_TEMPLATE, toggleTacticSourceSelection, type TacticJob, type TacticNode, type TacticSource } from '@/lib/tactics';
import { TACTIC_SOURCE_ACCEPT } from '@/lib/tactic-source-preview';
import { TacticTree } from './TacticTree';
import { TacticEditor } from './TacticEditor';
import { TacticSourcePreview } from './TacticSourcePreview';

export function TacticsPanel({ currentUser }: { currentUser: string | null }) {
  const [nodes, setNodes] = useState<TacticNode[]>([]);
  const [sources, setSources] = useState<TacticSource[]>([]);
  const [draft, setDraft] = useState<TacticNode | null>(null);
  const [baseline, setBaseline] = useState('');
  const [query, setQuery] = useState('');
  const [loading, setLoading] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [message, setMessage] = useState('');
  const [learn, setLearn] = useState(false);
  const [title, setTitle] = useState('');
  const [parent, setParent] = useState('');
  const [instructions, setInstructions] = useState('');
  const [selectedSources, setSelectedSources] = useState<string[]>([]);
  const [sourcePreview, setSourcePreview] = useState<TacticSource | null>(null);
  const [job, setJob] = useState<TacticJob | null>(null);
  const [jobId, setJobId] = useState('');
  const [revision, setRevision] = useState(0);
  const lifetime = useRef<AbortController | null>(null);
  const dirty = Boolean(draft && JSON.stringify(draft) !== baseline);
  const activeJob = Boolean(jobId && (!job || isActiveTacticJob(job.status)));
  const storageKey = `deepanalyze.tactics.job.${currentUser || ''}`;
  useEffect(() => {
    lifetime.current = new AbortController();
    const saved = localStorage.getItem(storageKey);
    setJobId(saved || '');
    setJob(null);
    return () => lifetime.current?.abort();
  }, [storageKey]);
  useEffect(() => {
    const controller = new AbortController();
    setLoading(true); setError('');
    Promise.all([
      knowledgeJson<{items: TacticNode[]}>('/v1/tactics/nodes', { signal: controller.signal }),
      knowledgeJson<{items: TacticSource[]}>('/v1/tactics/sources', { signal: controller.signal }),
    ]).then(([tree, files]) => { setNodes(tree.items); setSources(files.items); })
      .catch(err => { if (!controller.signal.aborted) setError(errorMessage(err)); })
      .finally(() => { if (!controller.signal.aborted) setLoading(false); });
    return () => controller.abort();
  }, [revision, currentUser]);
  useEffect(() => {
    if (!jobId) return;
    const controller = new AbortController();
    let timer: ReturnType<typeof setTimeout>;
    let failures = 0;
    const retryDelays = [2000, 5000, 10000];
    async function poll() {
      try {
        const result = await knowledgeJson<TacticJob>(`/v1/tactics/jobs/${encodeURIComponent(jobId)}`, { signal: controller.signal });
        if (controller.signal.aborted) return;
        failures = 0;
        setJob(result);
        if (isActiveTacticJob(result.status)) { timer = setTimeout(poll, 2000); return; }
        localStorage.removeItem(storageKey);
        if (result.status === 'completed') { setRevision(value => value + 1); setMessage('战法草稿已生成。请在目录中打开，检查适用范围、来源与验证逻辑后发布。'); }
        else setError(result.error || '学习任务未完成，可重试。');
      } catch (err) {
        if (controller.signal.aborted) return;
        if (err instanceof KnowledgeApiError && [401, 403, 404].includes(err.status)) {
          localStorage.removeItem(storageKey); setJobId(''); setJob(null);
          setError(err.status === 404 ? '历史学习任务已不存在，已清除本页跟踪；可以开始新的学习。' : '登录状态已失效或无权读取该任务，请重新登录。');
          return;
        }
        if (failures >= retryDelays.length) {
          setJobId(''); setJob(null);
          setError('学习状态连续读取失败，已暂停本页跟踪。任务可能仍在运行，请重新打开战法页恢复状态。');
          return;
        }
        setError(`${errorMessage(err)} 正在重试读取学习状态…`);
        timer = setTimeout(poll, retryDelays[failures]); failures += 1;
      }
    }
    void poll();
    return () => { controller.abort(); clearTimeout(timer); };
  }, [jobId, storageKey]);
  function choose(node: TacticNode) {
    if (dirty && !window.confirm('当前修改尚未保存，确认放弃这些修改？')) return;
    setDraft(node); setBaseline(JSON.stringify(node)); setLearn(false); setError('');
  }
  function create(kind: 'folder' | 'tactic') {
    const node = { id: '', parent_id: draft?.kind === 'folder' && draft.id ? draft.id : null, kind, title: '', status: 'draft', content: kind === 'tactic' ? TACTIC_TEMPLATE : '', source_ids: [], version: 1, created_at: '', updated_at: '' } as TacticNode;
    choose(node);
  }
  async function action(operation: (signal: AbortSignal) => Promise<void>) {
    const signal = lifetime.current?.signal;
    if (!signal) return;
    setBusy(true); setError(''); setMessage('');
    try { await operation(signal); }
    catch (err) { if (!signal.aborted) setError(errorMessage(err)); }
    finally { if (!signal.aborted) setBusy(false); }
  }
  async function save() {
    if (!draft) return;
    await action(async signal => {
      const node = await knowledgeJson<TacticNode>(`/v1/tactics/nodes${draft.id ? `/${encodeURIComponent(draft.id)}` : ''}`, {
        signal, method: draft.id ? 'PATCH' : 'POST', body: JSON.stringify({ title: draft.title, ...(draft.id ? { version: draft.version } : { kind: draft.kind }), parent_id: draft.parent_id, content: draft.content, source_ids: draft.source_ids }),
      });
      if (signal.aborted) return;
      setDraft(node); setBaseline(JSON.stringify(node)); setRevision(value => value + 1); setMessage('已保存。');
    });
  }
  async function transition(command: 'publish' | 'unpublish') {
    if (!draft?.id) return;
    await action(async signal => {
      const node = await knowledgeJson<TacticNode>(`/v1/tactics/nodes/${encodeURIComponent(draft.id)}/${command}`, { method: 'POST', signal });
      if (signal.aborted) return;
      setDraft(node); setBaseline(JSON.stringify(node)); setRevision(value => value + 1);
      setMessage(command === 'publish' ? '已发布，相关分析将检索并参考此战法的方法。' : '已撤销发布，后续分析不再采用此版本。');
    });
  }
  async function remove() {
    if (!draft?.id || !window.confirm(`确定删除“${draft.title}”？如仅停止使用，可选择撤销发布。`)) return;
    await action(async signal => {
      await knowledgeJson(`/v1/tactics/nodes/${encodeURIComponent(draft.id)}`, { method: 'DELETE', signal });
      if (signal.aborted) return;
      setDraft(null); setBaseline(''); setRevision(value => value + 1);
    });
  }
  async function upload(files: File[]) {
    if (!files.length) return;
    await action(async signal => {
      const form = new FormData(); files.forEach(file => form.append('files', file));
      const data = await knowledgeJson<{items: TacticSource[]}>('/v1/tactics/sources', { method: 'POST', body: form, signal });
      if (signal.aborted) return;
      setSources(old => [...old.filter(item => !data.items.some(incoming => incoming.id === item.id)), ...data.items]);
      setSelectedSources(old => mergeTacticSourceSelection(old, data.items.map(item => item.id)));
      setMessage(`已上传 ${data.items.length} 篇文章，可开始提炼战法。`);
    });
  }
  async function generate(retry = false) {
    await action(async signal => {
      const data = await knowledgeJson<{job_id: string}>(retry ? `/v1/tactics/jobs/${encodeURIComponent(jobId)}/retry` : '/v1/tactics/generate', {
        signal, method: 'POST', ...(retry ? {} : { body: JSON.stringify({ title, parent_id: parent || null, source_ids: selectedSources, instructions }) }),
      });
      if (signal.aborted) return;
      localStorage.setItem(storageKey, data.job_id); setJob(null); setJobId(data.job_id);
    });
  }
  async function restore(file?: File) {
    if (!file) return;
    await action(async signal => {
      const form = new FormData(); form.append('file', file);
      const data = await knowledgeJson<{imported_nodes: number; imported_sources: number}>('/v1/tactics/import', { method: 'POST', body: form, signal });
      if (signal.aborted) return;
      setRevision(value => value + 1); setMessage(`已导入 ${data.imported_nodes} 项目录/战法及 ${data.imported_sources} 篇来源文章。`);
    });
  }
  return <fieldset disabled={busy} className="flex h-full min-h-0 min-w-0 flex-col gap-3 py-3" aria-label="战法库与生成管理">
    <div><h2 className="text-base font-semibold">战法库与生成</h2><p className="mt-1 text-sm text-muted-foreground">在此查看和管理战法、编辑版本、导入导出，也可从文章生成。天网推送的战法进入草稿；审核发布后，智能体按任务检索方法并用当前数据重新验证。</p></div>
    <div className="flex flex-wrap gap-2"><Button size="sm" onClick={() => create('tactic')} disabled={busy}>手动新建战法</Button><Button size="sm" variant="outline" onClick={() => create('folder')} disabled={busy}>新建目录</Button><Button size="sm" variant="outline" onClick={() => { if (!dirty || window.confirm('当前修改未保存，确认切换？')) { setLearn(true); setDraft(null); } }}>从文章生成</Button><Button size="sm" variant="outline" disabled={busy} onClick={() => action(signal => downloadKnowledge('/v1/tactics/export', '战法技能备份.zip', signal))}>导出备份</Button>{draft?.id && <Button size="sm" variant="outline" disabled={busy} onClick={() => action(signal => downloadKnowledge(`/v1/tactics/export?node_id=${encodeURIComponent(draft.id)}`, `${draft.title}_战法备份.zip`, signal))}>导出选中</Button>}<label className="inline-flex h-9 cursor-pointer items-center rounded-md border px-3 text-sm focus-within:ring-2">导入备份<input aria-label="导入战法备份" type="file" accept=".zip" className="sr-only" disabled={busy} onChange={event => { void restore(event.target.files?.[0]); event.target.value = ''; }} /></label><Button size="sm" variant="ghost" onClick={() => setRevision(value => value + 1)}>刷新</Button></div>
    {busy && <p role="status" className="text-sm text-muted-foreground">正在处理，请稍候…</p>}{error && <p role="alert" className="text-sm text-red-600">{error}</p>}{message && <p role="status" className="text-sm text-emerald-700 dark:text-emerald-300">{message}</p>}
    {jobId && <div className="flex flex-wrap items-center gap-2 border-y py-2 text-sm" role="status"><span>{activeJob ? '正在阅读文章并提炼战法…' : job?.status === 'completed' ? '学习完成，草稿待审核' : '学习未完成'}</span>{job?.progress && <span className="text-muted-foreground">{typeof job.progress === 'string' ? job.progress : JSON.stringify(job.progress)}</span>}{job && ['failed', 'interrupted'].includes(job.status) && <Button size="sm" variant="outline" disabled={busy} onClick={() => generate(true)}>重试学习</Button>}</div>}
    <div className="grid min-h-0 flex-1 grid-cols-1 gap-4 md:grid-cols-[260px_minmax(0,1fr)]">
      <aside className="flex min-h-0 flex-col gap-2 border-r pr-3"><Input aria-label="检索战法" placeholder="按名称或内容检索战法" value={query} onChange={event => setQuery(event.target.value)} /><div className="min-h-0 flex-1 overflow-auto">{loading ? <p role="status">正在读取战法…</p> : <TacticTree nodes={nodes} selected={draft?.id || ''} query={query} onSelect={choose} />}</div></aside>
      <div className="flex min-h-0 flex-col overflow-auto">
        {learn ? <section className="space-y-4" aria-label="文章学习">
          <h3 className="text-sm font-medium">从一篇或多篇报告提炼一项战法</h3><p className="text-xs text-muted-foreground">使用系统已配置的内网模型。原文保存在本地；生成结果先保存为草稿。目前学习文字和表格，图片与图形不参与理解；扫描件请先进行文字识别。</p>
          <label className="block space-y-1 text-sm">战法名称<Input aria-label="生成战法名称" value={title} maxLength={200} onChange={event => setTitle(event.target.value)} /></label>
          <label className="block space-y-1 text-sm">生成到目录<select aria-label="生成战法目录" className="h-10 w-full rounded-md border bg-background px-2" value={parent} onChange={event => setParent(event.target.value)}><option value="">根目录</option>{folderOptions(nodes, '').map(item => <option key={item.id} value={item.id}>{item.label}</option>)}</select></label>
          <label className="block space-y-1 text-sm">上传来源文章（文档、演示、表格或文本）<Input aria-label="上传学习文章" type="file" multiple accept={TACTIC_SOURCE_ACCEPT} disabled={busy || activeJob} onChange={event => { void upload(Array.from(event.target.files || [])); event.target.value = ''; }} /></label>
          <details className="text-xs text-muted-foreground"><summary className="cursor-pointer">支持格式与学习范围</summary>
            <div className="mt-2 space-y-2"><p>文档：PDF、Word（DOC/DOCX）、RTF、ODT；演示：PPT/PPTX、ODP；表格：XLS/XLSX、ODS；文本：TXT、Markdown、CSV/TSV、HTML/XHTML；版式文件：OFD。</p>
              <p>EID 需管理员配置本地转换器后才能读取，未配置时会明确报错。所有解析与转换在本地完成。</p>
              <p>学习以可提取的正文和表格为准，不理解图片与图形。无文字扫描件或缺字 OFD 请提供文字版。文本与网页预览显示提取正文，不还原原始版式，也不执行网页脚本。</p></div>
          </details>
          <fieldset className="max-h-48 overflow-auto space-y-2 border-y py-2"><legend className="text-sm">选择学习来源（已选 {selectedSources.length} / 20 篇）</legend>{sources.map(source => <div key={source.id} className="flex items-center gap-2"><label className="flex min-w-0 flex-1 items-center gap-2 text-sm"><input type="checkbox" checked={selectedSources.includes(source.id)} disabled={!selectedSources.includes(source.id) && selectedSources.length >= 20} onChange={() => setSelectedSources(old => toggleTacticSourceSelection(old, source.id))} /><span className="break-all">{source.filename}</span></label><button className="shrink-0 text-xs text-emerald-700 underline" type="button" onClick={() => setSourcePreview(source)}>查看原文</button></div>)}{!sources.length && <p className="text-sm text-muted-foreground">请先上传来源文章。</p>}</fieldset>
          <label className="block space-y-1 text-sm">希望提炼的主题与关注点<Textarea aria-label="战法学习关注点" value={instructions} onChange={event => setInstructions(event.target.value)} placeholder="例如：低价持续性、合理商业原因排除、关联延伸的边界…" /></label>
          <Button size="sm" disabled={busy || activeJob || !title.trim() || !selectedSources.length} onClick={() => generate()}>阅读并生成战法草稿</Button>
        </section> : draft ? <TacticEditor key={draft.id || draft.kind} draft={draft} nodes={nodes} sources={sources} busy={busy} dirty={dirty} onChange={setDraft} onSave={save} onPublish={() => transition('publish')} onWithdraw={() => transition('unpublish')} onDelete={remove} onPreview={setSourcePreview} /> : <div className="py-12 text-center text-sm text-muted-foreground">选择目录中的战法，查看其分析方法和学习来源；也可新建或从文章中学习。</div>}
      </div>
    </div>
    {sourcePreview && <TacticSourcePreview key={sourcePreview.id} source={sourcePreview} onClose={() => setSourcePreview(null)} />}
  </fieldset>;
}
