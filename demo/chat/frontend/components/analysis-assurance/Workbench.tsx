'use client';
import { useState } from 'react';
import Link from 'next/link';
import { z } from 'zod';
import { ArrowLeft, RefreshCw } from 'lucide-react';
import { Button } from '@/components/ui/button';
import { Textarea } from '@/components/ui/textarea';
import { assuranceRequest, downloadReport, fetchRun, statusLabel, textValue } from '@/lib/analysis-assurance';
import { useWorkbench } from './useWorkbench';
import { RunDetail } from './RunDetail';
import { LearningPanel } from './LearningPanel';

export default function Workbench() {
  const state = useWorkbench();
  return <main className="min-h-screen bg-background text-foreground">
    <header className="border-b px-4 py-4 sm:px-8"><div className="mx-auto max-w-7xl flex flex-wrap items-center justify-between gap-4">
      <div className="flex items-center gap-4"><Link href="/" className="inline-flex items-center gap-1 text-sm rounded focus-visible:outline focus-visible:outline-2"><ArrowLeft size={16} />返回主界面</Link><h1 className="text-xl font-semibold">专项分析工作台</h1></div>
      <p className="text-sm text-muted-foreground">任务说明 · 数据验证 · 证据报告 · 业务反馈</p>
    </div></header>
    {state.token ? <Workspace key={state.token} state={state} /> : <div className="mx-auto max-w-7xl p-8"><p>请先在主界面登录</p><Link href="/" className="underline text-sm">返回登录后再打开专项分析工作台</Link></div>}
  </main>;
}
type State = ReturnType<typeof useWorkbench>;
function Workspace({ state }: { state: State }) {
  const [view, setView] = useState<'analysis' | 'learning'>('analysis');
  const [readiness, setReadiness] = useState<Record<string, unknown> | null>(null);
  const diagnose = () => state.perform(async signal => {
    const data = await assuranceRequest('/v1/analysis-runs/readiness', signal);
    setReadiness(z.record(z.unknown()).parse(data));
  });
  return <div className="mx-auto max-w-7xl px-4 py-6 sm:px-8 space-y-4">
    <nav className="flex flex-wrap gap-2" aria-label="工作台导航"><Button variant={view === 'analysis' ? 'secondary' : 'ghost'} onClick={() => setView('analysis')}>专项分析</Button><Button variant={view === 'learning' ? 'secondary' : 'ghost'} onClick={() => setView('learning')}>知识审核与反馈</Button><Button variant="outline" disabled={state.busy} onClick={diagnose}>运行自检</Button></nav>
    {state.error && <p role="alert" className="rounded border border-red-200 bg-red-50 p-3 text-sm text-red-800">{state.error}</p>}
    {state.busy && <p role="status" className="text-sm text-muted-foreground">正在处理，请稍候…</p>}
    {readiness && <section className="border-y bg-muted/30 p-4"><div className="flex justify-between"><h2 className="font-medium">运行自检结果</h2><Button variant="ghost" size="sm" onClick={() => setReadiness(null)}>收起自检</Button></div><pre className="mt-2 whitespace-pre-wrap break-all text-sm">{textValue(readiness)}</pre></section>}
    {view === 'learning' ? <LearningPanel runId={state.run?.id} /> : <div className="grid gap-8 lg:grid-cols-[280px_minmax(0,1fr)]">
      <aside className="min-w-0 space-y-6 lg:border-r lg:pr-6"><CreateForm state={state} /><section><div className="flex items-center justify-between"><h2 className="font-semibold">近期任务</h2><Button aria-label="刷新任务列表" title="刷新任务列表" variant="ghost" size="icon" disabled={state.busy} onClick={state.refresh}><RefreshCw size={16} /></Button></div>
        <div className="max-h-80 overflow-auto divide-y">{state.runs.map(run => <button key={run.id} type="button" disabled={state.busy} className={`block w-full py-3 px-2 text-left rounded focus-visible:outline focus-visible:outline-2 hover:bg-muted disabled:opacity-50 ${state.run?.id === run.id ? 'bg-muted' : ''}`} onClick={() => state.select(run.id)}><span className="block break-words text-sm">{run.prompt}</span><span className="text-xs text-muted-foreground">{statusLabel[run.status] || run.status}</span></button>)}{!state.runs.length && <p className="py-4 text-sm text-muted-foreground">暂无任务，填写要求开始。</p>}</div>
      </section></aside>
      {state.run ? <RunDetail key={state.run.id} run={state.run} busy={state.busy} mutate={state.mutate} download={format => void state.perform(signal => downloadReport(state.run!.id, format, signal))} /> : <section className="py-12 min-h-64"><h2 className="text-lg font-medium">从业务目标开始，得到可核查的分析报告</h2><p className="mt-3 text-sm text-muted-foreground">说明分析对象、时间范围、筛选与排除条件。系统将保存任务说明、执行步骤和证据，可暂停后继续。</p></section>}
    </div>}
  </div>;
}
function CreateForm({ state }: { state: State }) {
  const [prompt, setPrompt] = useState('');
  const [selected, setSelected] = useState<string[]>([]);
  const create = () => state.perform(async signal => {
    const run = await fetchRun('/v1/analysis-runs', signal, { prompt, source_ids: selected, idempotency_key: crypto.randomUUID() });
    state.accept(run); setPrompt('');
  });
  return <form onSubmit={e => { e.preventDefault(); void create(); }} className="space-y-3"><h2 className="font-semibold">新建专项分析</h2>
    <label className="block space-y-2"><span className="text-sm">专项分析要求</span><Textarea value={prompt} maxLength={20000} required className="min-h-36" placeholder="例如：比较近一年同类商品单价，识别持续低价且进口量增长的企业，排除退运并核查合理解释。" onChange={e => setPrompt(e.target.value)} /></label>
    <fieldset><legend className="text-sm mb-2">已保存的数据源</legend>{state.sources.map(source => <label key={source.id} className="flex items-center gap-2 py-1 text-sm"><input type="checkbox" checked={selected.includes(source.id)} onChange={e => setSelected(ids => e.target.checked ? [...ids, source.id] : ids.filter(id => id !== source.id))} />{source.label}</label>)}{!state.sources.length && <p className="text-xs text-muted-foreground">尚未配置数据源，请在主界面的数据库设置中保存连接。</p>}</fieldset>
    <Button type="submit" disabled={state.busy || !prompt.trim() || selected.length === 0} className="w-full">创建专项分析</Button>
  </form>;
}
