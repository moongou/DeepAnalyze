'use client';
import { useState } from 'react';
import { Button } from '@/components/ui/button';
import { Input } from '@/components/ui/input';
import { Textarea } from '@/components/ui/textarea';
import { AnalysisRun, textValue } from '@/lib/analysis-assurance';

const labels: Record<string, string> = { entity_grain: '分析对象与粒度', time_range: '时间与比较窗口',
  metrics: '指标口径', joins: '关联规则', output_requirements: '输出要求', assumptions: '假设与限制', clarifications: '需澄清事项' };
export function SpecEditor({ run, busy, save }: { run: AnalysisRun; busy: boolean; save: (body: unknown) => void }) {
  const original = run.spec || {};
  const [goal, setGoal] = useState(String(original.goal || run.prompt));
  const initial = Array.isArray(original.constraints) ? original.constraints as Record<string, unknown>[] : [];
  const [constraints, setConstraints] = useState(initial);
  const [advanced, setAdvanced] = useState(JSON.stringify(original, null, 2));
  const [advancedChanged, setAdvancedChanged] = useState(false);
  const [error, setError] = useState('');
  const submit = () => {
    try {
      const spec = advancedChanged ? JSON.parse(advanced) : { ...original, goal, constraints };
      if (!spec || Array.isArray(spec) || typeof spec !== 'object' || !String(spec.goal || '').trim()) throw new Error('请提供有效分析目标');
      save({ spec, steps: run.steps.map(({ status, result, error, ...step }) => step) }); setError('');
    } catch { setError('说明书格式不正确，请检查 JSON 对象和分析目标'); }
  };
  return <div className="space-y-4">
    <p className="text-sm text-muted-foreground">修改后保存新版本，相关步骤将重新验证。执行中的任务请先暂停。</p>
    <label className="block space-y-2"><span>分析目标</span><Input value={goal} disabled={busy || advancedChanged} onChange={e => setGoal(e.target.value)} /></label>
    <fieldset className="space-y-3" disabled={busy || advancedChanged}><legend className="mb-2 font-medium">条件与排除项</legend>
      {constraints.map((item, index) => <label key={String(item.id || index)} className="block space-y-1"><span className="text-sm">要求 {String(item.id || index + 1)}</span><Textarea value={String(item.text || '')} onChange={e => setConstraints(items => items.map((old, i) => i === index ? { ...old, text: e.target.value } : old))} /></label>)}
      {!constraints.length && <p className="text-sm text-muted-foreground">模型理解任务后会列出各项要求。</p>}
    </fieldset>
    <dl className="grid gap-3 sm:grid-cols-2">{Object.entries(labels).map(([field, label]) => <div key={field} className="border-b pb-3"><dt className="text-sm font-medium">{label}</dt><dd className="whitespace-pre-wrap break-words mt-1 text-sm text-muted-foreground">{textValue(original[field])}</dd></div>)}</dl>
    <details><summary className="cursor-pointer text-sm">完整说明书编辑（包含复杂条件逻辑）</summary><label className="block mt-2"><span className="text-sm">完整说明书 JSON</span><Textarea className="min-h-64 font-mono text-xs" disabled={busy} value={advanced} onChange={e => { setAdvanced(e.target.value); setAdvancedChanged(true); }} /></label></details>
    {error && <p role="alert" className="text-sm text-red-700">{error}</p>}
    <Button disabled={busy || !goal.trim()} onClick={submit}>保存说明书新版本</Button>
  </div>;
}
