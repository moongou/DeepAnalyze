'use client';

import { useCallback, useEffect, useId, useRef, useState } from 'react';
import { RefreshCw } from 'lucide-react';
import { Button } from '@/components/ui/button';
import { getStoredAuthToken } from '@/lib/auth';
import { useHubVerification } from '@/hooks/useHubVerification';
import { matchingVerification, resourceRequest, type HubDatabaseResource, type HubSavedConnection, type HubVerification } from '@/lib/hub-connections';
import HubVerificationResult, { HubResourceHealth } from './HubVerificationResult';

interface Props { onSaved: (connection: HubSavedConnection) => void; selectedResourceId?: string; onVerified?: (verification: HubVerification, configurationIdentity: string) => void; onVerificationStarted?: (resourceId: string) => void }
function useDatabaseCatalog() {
  const [resources, setResources] = useState<HubDatabaseResource[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  const [message, setMessage] = useState('');
  const [warning, setWarning] = useState('');
  const [version, setVersion] = useState(0);
  const controller = useRef<AbortController | null>(null);
  const load = useCallback(async (manual = false) => {
    if (manual) setVersion(previous => previous + 1);
    controller.current?.abort(); const next = new AbortController(); controller.current = next;
    setLoading(true); setError('');
    try {
      const result = await resourceRequest<{ connections: HubDatabaseResource[]; message?: string; verification_warning?: string }>('/v1/resource-connections/databases', getStoredAuthToken(), { signal: next.signal });
      if (!next.signal.aborted) { setResources(result.connections || []); setMessage(result.message || ''); setWarning(result.verification_warning || ''); }
    } catch (reason) { if (!next.signal.aborted) setError(reason instanceof Error ? reason.message : '数据库列表读取失败。'); }
    finally { if (!next.signal.aborted) setLoading(false); }
  }, []);
  useEffect(() => {
    void load(); const refresh = () => void load(); window.addEventListener('hub-resource-verification-completed', refresh);
    return () => { controller.current?.abort(); window.removeEventListener('hub-resource-verification-completed', refresh); };
  }, [load]);
  return { resources, loading, error, message, warning, load, version };
}

function useSaveDatabase(onSaved: Props['onSaved']) {
  const [saving, setSaving] = useState(false);
  const [message, setMessage] = useState('');
  const [error, setError] = useState('');
  const controller = useRef<AbortController | null>(null);
  useEffect(() => () => controller.current?.abort(), []);
  const save = async (resourceId: string) => {
    if (controller.current) return;
    const next = new AbortController(); controller.current = next;
    setSaving(true); setError(''); setMessage('');
    try {
      const result = await resourceRequest<{ connection: HubSavedConnection; message?: string }>('/v1/resource-connections/databases', getStoredAuthToken(), { method: 'POST', signal: next.signal, body: { resource_id: resourceId } });
      if (!next.signal.aborted) { onSaved(result.connection); setMessage(result.message || '已添加到当前账户数据源；验证不会自动选择或保存数据源。'); }
    } catch (reason) { if (!next.signal.aborted) setError(reason instanceof Error ? reason.message : '数据库保存失败。'); }
    finally { if (!next.signal.aborted) setSaving(false); controller.current = null; }
  };
  return { saving, message, error, save, clear: () => { setMessage(''); setError(''); } };
}

export default function HubDatabaseConnections({ onSaved, selectedResourceId = '', onVerified, onVerificationStarted }: Props) {
  const id = useId();
  const catalog = useDatabaseCatalog();
  const saved = useSaveDatabase(onSaved);
  const [selected, setSelected] = useState(selectedResourceId);
  useEffect(() => { setSelected(selectedResourceId); }, [selectedResourceId]);
  const resource = catalog.resources.find(item => item.resource_id === selected);
  const validation = useHubVerification(`${selected}:${resource?.configuration_identity || ""}:${catalog.version}`, matchingVerification(resource?.last_verification, resource));
  const verify = async () => {
    if (validation.busy || !selected) return;
    onVerificationStarted?.(selected);
    const result = await validation.run('/v1/resource-connections/databases/test', { resource_id: selected });
    if (result) onVerified?.(result, resource?.configuration_identity || '');
  };
  return <section aria-label="Hub 数据库连接" className="space-y-3">
    <div className="flex flex-wrap items-center justify-between gap-3"><div><h3 className="text-sm font-semibold">Hub 数据库连接</h3>
      <p className="mt-1 text-xs text-muted-foreground">选择项目已绑定数据库。验证按路由、连接、结构和只读查询检查；保存引用与验证是两个独立操作。</p></div>
      <Button size="sm" variant="outline" onClick={() => void catalog.load(true)} disabled={catalog.loading || saved.saving}><RefreshCw className={catalog.loading ? 'animate-spin' : ''} aria-hidden="true" />刷新数据库</Button></div>
    {catalog.loading && <p role="status" className="text-sm">正在读取 Hub 数据库…</p>}
    {(catalog.error || saved.error) && <p role="alert" className="text-sm text-red-700 dark:text-red-400">{catalog.error || saved.error}</p>}
    {(catalog.warning || resource?.verification_warning) && <p role="alert" className="text-sm text-amber-700 dark:text-amber-400">{catalog.warning || resource?.verification_warning}</p>}
    {(saved.message || catalog.message) && <p role="status" className="text-sm text-muted-foreground">{saved.message || catalog.message}</p>}
    {!catalog.loading && !catalog.resources.length && <p className="text-sm">当前项目尚无可用的 Hub 数据库。请在 <a className="underline" href="http://127.0.0.1:5680/#projects" target="_blank" rel="noreferrer">Hub 项目资源</a>中绑定 db.sql 能力后刷新。</p>}
    <label htmlFor={id} className="block text-sm font-medium">Hub 数据库</label>
    <select id={id} value={selected} onChange={event => { setSelected(event.target.value); saved.clear(); }} disabled={catalog.loading || saved.saving} className="h-9 w-full rounded-md border bg-background px-3 text-sm focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring disabled:opacity-50">
      <option value="">请选择 Hub 数据库</option>
      {selected && !resource && <option value={selected}>当前引用已失效，请重新选择</option>}
      {catalog.resources.map(item => <option key={item.resource_id} value={item.resource_id}>{item.resource_name} / {item.db_type}{!item.eligible ? `（${item.reason || '不可用'}）` : ''}</option>)}
    </select>
    {selected && <div className="space-y-1"><HubResourceHealth health={resource?.health} /><p className="text-xs text-muted-foreground">{resource?.eligible ? '路由可用' : resource?.reason || '当前引用已失效；请检查 Hub 绑定后刷新，或验证以查看失败阶段。'}</p>{resource?.repair_hint && <p className="text-xs text-muted-foreground">修复建议：{resource.repair_hint}</p>}</div>}
    <div className="flex flex-wrap gap-2"><Button variant="outline" aria-label="验证 Hub 数据库" onClick={verify} disabled={!selected || catalog.loading || saved.saving || validation.busy}>{validation.testing ? '验证中…' : '验证 Hub 数据库'}</Button>
      <Button onClick={() => void saved.save(selected)} disabled={!resource?.eligible || saved.saving || validation.busy}>{saved.saving ? '保存中…' : '添加 / 更新为分析数据源'}</Button></div>
    {selected && <HubVerificationResult label="Hub 数据库" {...validation} onRetry={verify} />}
    <p className="text-xs text-muted-foreground">验证不会保存或选择数据源，也不会触发分析。Hub 普通查询最多返回 50 行；达到上限会标明截断，请使用聚合或缩小筛选范围。</p>
  </section>;
}
