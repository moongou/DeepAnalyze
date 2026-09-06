'use client';
import { useEffect, useState } from 'react';
import { z } from 'zod';
import { Button } from '@/components/ui/button';
import { Input } from '@/components/ui/input';
import { Textarea } from '@/components/ui/textarea';
import { assuranceRequest, textValue } from '@/lib/analysis-assurance';

const candidateSchema = z.object({ id: z.string(), version: z.number(), status: z.string(), kind: z.string(), title: z.string() }).passthrough();
type Candidate = z.infer<typeof candidateSchema>;
export function LearningPanel({ runId }: { runId?: string }) {
  const [items, setItems] = useState<Candidate[]>([]);
  const [permissions, setPermissions] = useState({ can_review_business: false, can_review_skills: false });
  const [reason, setReason] = useState('');
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  const [revision, setRevision] = useState(0);
  useEffect(() => {
    const controller = new AbortController(); setBusy(true);
    Promise.all([assuranceRequest('/v1/analysis-learning/candidates', controller.signal), assuranceRequest('/v1/analysis-learning/capabilities', controller.signal)])
      .then(([candidates, capabilities]) => { if (controller.signal.aborted) return;
        setItems(z.object({ data: z.array(candidateSchema) }).parse(candidates).data);
        setPermissions(z.object({ data: z.object({ can_review_business: z.boolean(), can_review_skills: z.boolean() }) }).parse(capabilities).data); setError(''); })
      .catch(e => { if (!controller.signal.aborted && e.name !== 'AbortError') setError('无法读取学习候选，请检查登录权限后重试'); })
      .finally(() => { if (!controller.signal.aborted) setBusy(false); });
    return () => controller.abort();
  }, [revision]);
  const review = async (candidate: Candidate, action: string) => {
    setBusy(true); setError('');
    try { await assuranceRequest(`/v1/analysis-learning/candidates/${encodeURIComponent(candidate.id)}/${action}`, new AbortController().signal, { version: candidate.version, reason }); setRevision(v => v + 1); }
    catch (e) { if (!(e instanceof DOMException && e.name === 'AbortError')) setError(e instanceof Error ? e.message : '审核失败'); }
    finally { setBusy(false); }
  };
  return <section className="space-y-4"><div className="flex flex-wrap justify-between gap-2"><h2 className="font-semibold">候选知识和技能</h2><Button variant="outline" disabled={busy} onClick={() => setRevision(v => v + 1)}>刷新候选</Button></div>
    <p className="text-sm text-muted-foreground">业务定义和风险规则须审核后生效；技能还须通过测试与权限检查。模型回答本身不能证明经验正确。</p>
    {error && <p role="alert" className="text-red-700 text-sm">{error}</p>}{busy && <p role="status" className="text-sm">正在读取或保存…</p>}
    <label className="block space-y-2"><span className="text-sm">审核理由</span><Input value={reason} onChange={e => setReason(e.target.value)} placeholder="说明依据、适用范围或撤销原因" /></label>
    <div className="divide-y">{items.map(item => <article key={item.id} className="py-4 space-y-2"><h3 className="font-medium">{item.title} · 版本 {item.version}</h3><p className="text-sm">{({ candidate: '待验证', validated: '已验证待审核', approved: '已生效', revoked: '已撤销' } as Record<string, string>)[item.status] || item.status}</p>
      <details><summary className="cursor-pointer text-sm">查看内容、来源与适用范围</summary><pre className="whitespace-pre-wrap break-all bg-muted p-3 text-xs">{textValue(item)}</pre></details>
      {(item.kind === 'skill' ? permissions.can_review_skills : permissions.can_review_business) && <div className="flex flex-wrap gap-2">{(item.status === 'candidate' ? [['validate', '运行验证']] : item.status === 'validated' ? [['approve', '审核生效']] : item.status === 'approved' ? [['revoke', '撤销版本']] : []).map(([action, label]) => <Button variant="outline" key={action} disabled={busy || !reason.trim()} onClick={() => void review(item, action)}>{label}</Button>)}</div>}
    </article>)}{!busy && !items.length && <p className="py-4 text-sm text-muted-foreground">暂无学习候选。已完成分析和人工核查后可逐步积累。</p>}</div>
    <FeedbackForm runId={runId} />
  </section>;
}
function FeedbackForm({ runId }: { runId?: string }) {
  const [object, setObject] = useState(''); const [note, setNote] = useState('');
  const [outcome, setOutcome] = useState('unreviewed'); const [message, setMessage] = useState(''); const [busy, setBusy] = useState(false);
  const submit = async () => {
    setBusy(true); setMessage('');
    try { await assuranceRequest('/v1/analysis-learning/feedback', new AbortController().signal, { object_ref: object, outcome, note, ...(runId ? { run_id: runId } : {}) }); setMessage('核查反馈已保存'); }
    catch (e) { if (!(e instanceof DOMException && e.name === 'AbortError')) setMessage(e instanceof Error ? e.message : '保存失败'); }
    finally { setBusy(false); }
  };
  return <form className="border-t pt-6 space-y-3 max-w-2xl" onSubmit={e => { e.preventDefault(); void submit(); }}><h3 className="font-semibold">回填人工核查结果</h3>
    <label className="block space-y-1"><span className="text-sm">核查对象标识</span><Input required value={object} onChange={e => setObject(e.target.value)} /></label>
    <label className="block space-y-1"><span className="text-sm">核查结论</span><select className="block h-10 w-full rounded border bg-background px-3 text-sm" value={outcome} onChange={e => setOutcome(e.target.value)}><option value="unreviewed">尚未核查</option><option value="confirmed_issue">确认问题</option><option value="excluded">排除问题</option><option value="inconclusive">证据不足</option></select></label>
    <label className="block space-y-1"><span className="text-sm">依据和说明</span><Textarea value={note} onChange={e => setNote(e.target.value)} /></label><p className="text-xs text-muted-foreground">尚未核查不会作为正常样本，当前反馈不会直接生成违法概率。</p>
    <Button disabled={busy || !object.trim()} type="submit">保存核查反馈</Button>{message && <p role="status" className="text-sm">{message}</p>}
  </form>;
}
