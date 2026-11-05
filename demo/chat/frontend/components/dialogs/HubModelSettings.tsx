'use client';

import { useCallback, useEffect, useId, useRef, useState } from 'react';
import { RefreshCw } from 'lucide-react';
import { Button } from '@/components/ui/button';
import { getStoredAuthToken } from '@/lib/auth';
import { useHubVerification } from '@/hooks/useHubVerification';
import { matchingVerification, resourceRequest, type HubModelCatalog, type HubModelRole, type HubTask } from '@/lib/hub-connections';
import HubVerificationResult, { HubResourceHealth } from './HubVerificationResult';

const TASKS: { task: HubTask; label: string; detail: string }[] = [
  { task: 'analysis', label: '分析模型', detail: '用于分析、SQL 生成与报告。' },
  { task: 'chat', label: '聊天模型', detail: '用于普通聊天。' },
  { task: 'parser', label: '解析模型', detail: '用于资料解析与战法草案。' },
];
const SELECT_STYLE = 'h-9 w-full rounded-md border bg-background px-3 text-sm focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring disabled:opacity-50';
type RowProps = { task: HubTask; label: string; detail: string; role?: HubModelRole; selected: string; loading: boolean; pending: boolean;
  onSelect: (value: string) => void; onSave: () => void };
function ModelRoleSection({ task, label, detail, role, selected, loading, pending, onSelect, onSave }: RowProps) {
  const id = useId();
  const resource = selected ? role?.resources.find(item => item.resource_id === selected) : role?.primary;
  const validation = useHubVerification(`${task}:${selected ? "fixed:" + selected : "default:" + (resource?.resource_id || "")}:${resource?.configuration_identity || ""}`, matchingVerification(role?.last_verification, resource));
  const verify = () => void validation.run('/v1/resource-connections/models/test', { task, resource_id: selected });
  const missing = Boolean(selected && !resource);
  return <div className="space-y-2 border-t pt-4">
    <label htmlFor={id} className="text-sm font-medium">{label}</label>
    <p className="text-xs text-muted-foreground">{detail} Hub 默认：{role?.primary?.resource_name || '尚无可用路由'}{role?.primary?.model_name ? ` / ${role.primary.model_name}` : ''}</p>
    <div className="flex flex-col gap-2 sm:flex-row">
      <select id={id} className={SELECT_STYLE} value={selected} disabled={loading || pending || validation.busy} onChange={event => onSelect(event.target.value)}>
        <option value="">跟随 Hub 默认路由</option>
        {missing && <option value={selected}>已保存资源已失效，请重新选择</option>}
        {(role?.resources || []).map(item => <option key={item.resource_id} value={item.resource_id}>{item.resource_name}{item.model_name ? ` / ${item.model_name}` : ''}{!item.eligible ? `（${item.reason || '不可用'}）` : ''}</option>)}
      </select>
      <Button variant="outline" onClick={verify} disabled={loading || pending || validation.busy || (!resource && !selected)} aria-label={`验证${label}`}>{validation.testing ? '验证中…' : '验证'}</Button>
      <Button onClick={onSave} disabled={loading || pending || validation.busy || missing || (Boolean(selected) && !resource?.eligible)} aria-label={`保存${label}`}>{pending ? '保存中…' : '保存选择'}</Button>
    </div>
    <div className="flex flex-wrap items-center gap-3"><HubResourceHealth health={resource?.health} /><p className="text-xs text-muted-foreground">{resource?.eligible ? '路由可用' : resource?.reason || '路由暂不可用，请检查项目绑定。'}</p></div>
    {(role?.error || role?.verification_error) && <p role="alert" className="text-xs text-red-700 dark:text-red-400">{role.error || role.verification_error}</p>}
    {validation.result && resource && validation.result.resource_id !== resource.resource_id && <p className="text-xs text-amber-700 dark:text-amber-400">本次请求由备选资源 {validation.result.resource_name || validation.result.actual_model || validation.result.resource_id} 完成；当前主资源 {resource.resource_name} 尚未验证通过。</p>}
    <HubVerificationResult label={label} {...validation} onRetry={verify} />
  </div>;
}

function useModelCatalog(onChanged?: () => void) {
  const [catalog, setCatalog] = useState<HubModelCatalog | null>(null);
  const [draft, setDraft] = useState<Partial<Record<HubTask, string>>>({});
  const [loading, setLoading] = useState(true);
  const [pending, setPending] = useState('');
  const [message, setMessage] = useState('');
  const [error, setError] = useState('');
  const [version, setVersion] = useState(0);
  const controller = useRef<AbortController | null>(null);
  const load = useCallback(async (preserveDraft = false) => {
    if (!preserveDraft) setVersion(previous => previous + 1);
    controller.current?.abort(); const next = new AbortController(); controller.current = next;
    setLoading(true); setError('');
    try {
      const data = await resourceRequest<HubModelCatalog>('/v1/resource-connections/models', getStoredAuthToken(), { signal: next.signal });
      if (!next.signal.aborted) { setCatalog(data); if (!preserveDraft) { setDraft({}); setMessage(''); } }
    } catch (reason) { if (!next.signal.aborted) setError(reason instanceof Error ? reason.message : '模型列表读取失败。'); }
    finally { if (!next.signal.aborted) setLoading(false); }
  }, []);
  useEffect(() => {
    void load(); const refresh = () => void load(true);
    window.addEventListener('hub-resource-verification-completed', refresh);
    return () => { controller.current?.abort(); window.removeEventListener('hub-resource-verification-completed', refresh); };
  }, [load]);
  const save = async (task: HubTask) => {
    const signal = controller.current?.signal;
    const selected = draft[task] ?? catalog?.roles[task]?.selected_resource_id ?? '';
    setPending(task); setError(''); setMessage('');
    try {
      const data = await resourceRequest<{ message?: string }>('/v1/resource-connections/models', getStoredAuthToken(), { method: 'PUT', body: { task, resource_id: selected }, signal });
      if (!signal?.aborted) { setMessage(data.message || '模型选择已保存，后续调用使用此路由。'); onChanged?.(); window.dispatchEvent(new Event('hub-model-selection-changed')); }
    } catch (reason) { if (!signal?.aborted) setError(reason instanceof Error ? reason.message : '模型保存失败。'); }
    finally { if (!signal?.aborted) setPending(''); }
  };
  return { catalog, draft, setDraft, loading, pending, message, error, load, save, version };
}

export default function HubModelSettings({ onChanged }: { onChanged?: () => void }) {
  const state = useModelCatalog(onChanged);
  return <section aria-label="Hub 模型选择" className="space-y-4 p-4">
    <div className="flex flex-wrap items-center justify-between gap-3"><div><h3 className="text-sm font-semibold">选择 Hub 模型</h3>
      <p className="mt-1 text-xs text-muted-foreground">可更换已绑定模型并保存，地址和凭据在 Hub 管理。保存选择不要求先进行付费验证。</p></div>
      <Button variant="outline" size="sm" onClick={() => void state.load()} disabled={state.loading || Boolean(state.pending)}><RefreshCw className={state.loading ? 'animate-spin' : ''} aria-hidden="true" />刷新模型</Button></div>
    {state.loading && <p role="status" className="text-sm">正在读取 Hub 模型…</p>}
    {state.error && <p role="alert" className="text-sm text-red-700 dark:text-red-400">{state.error}</p>}
    {state.message && <p role="status" className="text-sm text-emerald-700 dark:text-emerald-400">{state.message}</p>}
    {state.catalog && TASKS.map(item => <ModelRoleSection key={`${item.task}:${state.version}`} {...item} role={state.catalog?.roles[item.task]}
      selected={state.draft[item.task] ?? state.catalog?.roles[item.task]?.selected_resource_id ?? ''} loading={state.loading} pending={Boolean(state.pending)}
      onSelect={value => { state.setDraft(previous => ({ ...previous, [item.task]: value })); }} onSave={() => void state.save(item.task)} />)}
    <p className="text-xs text-muted-foreground">点击“验证”才会发起一次最小模型请求，可能产生费用；人工验证成功不会计为业务成功证据。</p>
  </section>;
}
