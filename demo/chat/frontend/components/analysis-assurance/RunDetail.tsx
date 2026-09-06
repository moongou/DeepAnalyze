'use client';
import { useState } from 'react';
import ReactMarkdown from 'react-markdown';
import remarkGfm from 'remark-gfm';
import { Button } from '@/components/ui/button';
import { AnalysisRun, statusLabel, textValue } from '@/lib/analysis-assurance';
import { SpecEditor } from './SpecEditor';

type Props = { run: AnalysisRun; busy: boolean; mutate: (suffix: string, body?: unknown, method?: string) => void; download: (format: string) => void };
const tabs = ['分析报告', '任务说明书', '执行步骤', '证据与发现'] as const;
export function RunDetail({ run, busy, mutate, download }: Props) {
  const [tab, setTab] = useState<typeof tabs[number]>('分析报告');
  const working = ['running', 'queued', 'planning'].includes(run.status);
  return <section className="min-w-0 space-y-4" aria-label="专项分析任务详情">
    <div className="flex flex-wrap items-center justify-between gap-3 border-b pb-4">
      <div><h2 className="text-lg font-semibold break-words">{run.spec?.goal ? textValue(run.spec.goal) : '专项分析任务'}</h2>
        <p className="text-sm text-muted-foreground">{statusLabel[run.status] || run.status} · 说明书版本 {run.spec_version ?? run.revision ?? 0}</p></div>
      <div className="flex flex-wrap gap-2">
        {['draft', 'blocked'].includes(run.status) && <Button disabled={busy} onClick={() => mutate('/start')}>开始分析</Button>}
        {working && <Button variant="outline" disabled={busy} onClick={() => mutate('/pause')}>暂停任务</Button>}
        {['paused', 'failed'].includes(run.status) && <Button disabled={busy} onClick={() => mutate('/resume')}>继续分析</Button>}
        {['draft', 'blocked', 'running', 'queued', 'planning', 'paused', 'failed'].includes(run.status) && <Button variant="outline" disabled={busy} onClick={() => mutate('/cancel')}>取消任务</Button>}
      </div>
    </div>
    {run.error && <p role="alert" className="border-l-4 border-amber-600 p-3 text-sm">任务未完成。请检查运行自检、模型及数据源配置后重试。</p>}
    <nav className="flex flex-wrap gap-1 border-b" aria-label="分析内容视图">{tabs.map(item => <Button key={item} variant={item === tab ? 'secondary' : 'ghost'} aria-pressed={item === tab} onClick={() => setTab(item)}>{item}</Button>)}</nav>
    {tab === '分析报告' && <Report run={run} busy={busy} download={download} />}
    {tab === '任务说明书' && <SpecEditor key={`${run.id}-${run.spec_version}`} run={run} busy={busy || working} save={body => mutate('/spec', body, 'PUT')} />}
    {tab === '执行步骤' && <div className="divide-y">{run.steps.length ? run.steps.map(step => <article key={step.id} className="py-4 space-y-2">
      <h3 className="font-medium">{step.id} · {step.title} <span className="text-sm text-muted-foreground">{statusLabel[step.status] || step.status}</span></h3>
      <p className="text-sm">对应要求：{textValue(step.constraint_ids)}；依赖步骤：{textValue(step.depends_on)}</p>
      <details><summary className="cursor-pointer text-sm focus-visible:outline">执行参数与结果</summary><pre className="whitespace-pre-wrap break-all text-xs p-3 bg-muted">{textValue(step)}</pre></details>
    </article>) : <p className="py-6 text-muted-foreground">任务说明生成后显示执行步骤。</p>}</div>}
    {tab === '证据与发现' && <div className="space-y-6"><Records title="证据账本" values={run.evidence} /><Records title="分析发现与反证" values={run.findings} /></div>}
  </section>;
}
function Report({ run, busy, download }: Pick<Props, 'run' | 'busy' | 'download'>) {
  const verified = run.review?.status === 'verified' && run.status === 'completed';
  return <div className="space-y-4">
    <p className={`border-l-4 p-3 text-sm ${verified ? 'border-emerald-600 bg-emerald-50 text-emerald-950' : 'border-amber-600 bg-amber-50 text-amber-950'}`}>
      {verified ? '审校通过。请结合证据和限制条件开展人工核查。' : '当前为草稿或条件性结果；证据和审校未通过前，不作为正式风险结论。'}</p>
    {run.review && Object.keys(run.review).length > 0 && <details><summary className="cursor-pointer text-sm">查看审校与要求覆盖情况</summary><pre className="whitespace-pre-wrap break-all text-sm p-3 bg-muted">{textValue(run.review)}</pre></details>}
    {run.report_markdown ? <><div className="flex flex-wrap gap-2">{['md', 'pdf', 'docx'].map(format => <Button key={format} variant="outline" disabled={busy} onClick={() => download(format)}>下载{verified ? '报告' : '草稿'} {format.toUpperCase()}</Button>)}</div>
      <article className="space-y-3 break-words [&_p]:my-3 [&_h1]:text-xl [&_h2]:text-lg [&_h2]:font-semibold [&_h3]:font-medium [&_li]:ml-5 [&_ul]:list-disc [&_ol]:list-decimal [&_table]:block [&_table]:overflow-auto [&_td]:border [&_td]:p-2 [&_th]:border [&_th]:p-2 [&_pre]:whitespace-pre-wrap [&_pre]:break-all">
        <ReactMarkdown remarkPlugins={[remarkGfm]} components={{ img: () => <span>[报告图片请在离线导出文件中查看]</span>, a: ({ children }) => <span>{children}</span> }}>{run.report_markdown}</ReactMarkdown>
      </article></> : <div className="min-h-48 py-10"><h3 className="font-medium">尚无可交付报告</h3><p className="mt-2 text-sm text-muted-foreground">完成任务理解、数据验证和审校后，报告会出现在这里。可以先查看任务说明书和执行步骤。</p></div>}
  </div>;
}
function Records({ title, values }: { title: string; values: Record<string, unknown>[] }) {
  return <section><h3 className="font-semibold">{title}</h3>{values.length ? values.map((value, i) => <article key={String(value.id || i)} className="border-b py-3 space-y-2">
    <p>{String(value.id || '')} · {textValue(value.summary || value.statement || value.title)} {value.stale === true && <strong className="text-amber-700">已过期，须重新验证</strong>}</p>
    <details><summary className="cursor-pointer text-sm">来源、指标与限制</summary><pre className="whitespace-pre-wrap break-all bg-muted p-3 text-xs">{textValue(value)}</pre></details>
  </article>) : <p className="py-4 text-sm text-muted-foreground">暂无已登记记录，不代表未发现风险。</p>}</section>;
}
