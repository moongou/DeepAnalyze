'use client';

import { Fragment, useCallback, useEffect, useRef, useState } from 'react';
import { RefreshCw } from 'lucide-react';
import { Button } from '@/components/ui/button';
import { getStoredAuthToken } from '@/lib/auth';
import { useHubVerification } from '@/hooks/useHubVerification';
import { matchingVerification, resourceRequest, type HubModelCatalog, type HubModelRole, type HubResource, type HubTask } from '@/lib/hub-connections';
import HubVerificationResult, { HubResourceHealth, verificationTime } from './HubVerificationResult';

type Requirement = { capability: string; task?: string | null; route_available: boolean; business_verified: boolean;
  primary?: HubResource | null; last_business_success?: { resource_id?: string; created_at?: string } | null };
type Status = { registered: boolean; requirements: Requirement[]; management_url?: string };
const TASK_LABELS: Record<HubTask, string> = { analysis: '分析模型', chat: '聊天模型', parser: '解析模型' };
const VERIFICATION_LABELS = { passed: '通过', partial: '部分通过', failed: '失败' };

function ModelStatusRow({ item, role, loading }: { item: Requirement; role?: HubModelRole; loading: boolean }) {
  const task = item.task as HubTask;
  const selected = role?.selected_resource_id || '';
  const resource = selected ? role?.resources.find(value => value.resource_id === selected) : role?.primary;
  const label = TASK_LABELS[task];
  const identity = `${task}:${selected ? "fixed:" + selected : "default:" + (resource?.resource_id || "")}:${resource?.configuration_identity || ""}`;
  const validation = useHubVerification(identity, matchingVerification(role?.last_verification, resource));
  const verify = () => void validation.run('/v1/resource-connections/models/test', { task, resource_id: selected });
  const business = Boolean(resource && item.business_verified && item.last_business_success?.resource_id === resource.resource_id);
  const alternate = Boolean(validation.result && resource && validation.result.resource_id !== resource.resource_id);
  const actualName = validation.result?.resource_name || role?.resources.find(value => value.resource_id === validation.result?.resource_id)?.resource_name || validation.result?.actual_model || validation.result?.resource_id;
  return <Fragment>
    <tr className="border-t align-top">
      <td className="px-2 py-3">{item.capability} / {task}</td>
      <td className="px-2 py-3">{resource?.resource_name || (selected ? '已选资源已失效' : '暂无可用资源')}<p className="text-xs text-muted-foreground">{resource?.model_name || ''}</p>{(role?.verification_error || role?.error) && <p role="alert" className="mt-1 text-amber-700 dark:text-amber-400">{role.verification_error || role.error}</p>}</td>
      <td className="px-2 py-3"><HubResourceHealth health={resource?.health} /></td>
      <td className="px-2 py-3">{resource?.eligible ? '路由可用' : '待配置或不可用'}</td>
      <td className="px-2 py-3">{validation.result ? <><span>{alternate ? '备选资源' : ''}{VERIFICATION_LABELS[validation.result.status]}</span>{alternate && <p className="text-xs text-muted-foreground">实际：{actualName}；当前主资源尚未验证通过</p>}<p className="text-xs text-muted-foreground">{verificationTime(validation.result.tested_at)}</p></> : validation.testing ? '验证中…' : '尚未验证'}</td>
      <td className="px-2 py-3">{business ? '已有业务成功证据' : '尚无业务成功证据'}</td>
      <td className="px-2 py-3"><Button size="sm" variant="outline" aria-label={`验证${label}`} onClick={verify} disabled={loading || validation.busy || (!resource && !selected)}>{validation.testing ? '验证中…' : `验证${label}`}</Button></td>
    </tr>
    {(validation.result || validation.testing || validation.error) && <tr><td colSpan={7} className="px-2"><HubVerificationResult label={label} {...validation} onRetry={verify} /></td></tr>}
  </Fragment>;
}

function useResourceStatus() {
  const [status, setStatus] = useState<Status | null>(null);
  const [models, setModels] = useState<HubModelCatalog | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  const [version, setVersion] = useState(0);
  const controller = useRef<AbortController | null>(null);
  const load = useCallback(async (manual = false) => {
    if (manual) setVersion(previous => previous + 1);
    controller.current?.abort();
    const next = new AbortController(); controller.current = next;
    setLoading(true); setError('');
    const results = await Promise.allSettled([
      resourceRequest<Status>('/v1/resources', getStoredAuthToken(), { signal: next.signal }),
      resourceRequest<HubModelCatalog>('/v1/resource-connections/models', getStoredAuthToken(), { signal: next.signal }),
    ]);
    if (next.signal.aborted) return;
    setStatus(results[0].status === 'fulfilled' ? results[0].value : null);
    setModels(results[1].status === 'fulfilled' ? results[1].value : null);
    if (results.some(value => value.status === 'rejected')) setError('部分 Hub 状态读取失败，请检查服务后刷新。');
    setLoading(false);
  }, []);
  useEffect(() => {
    void load();
    const refresh = () => void load();
    window.addEventListener('hub-model-selection-changed', refresh);
    window.addEventListener('hub-resource-verification-completed', refresh);
    return () => { controller.current?.abort(); window.removeEventListener('hub-model-selection-changed', refresh); window.removeEventListener('hub-resource-verification-completed', refresh); };
  }, [load]);
  return { status, models, loading, error, load, version };
}

export default function HubResourceStatus() {
  const { status, models, loading, error, load, version } = useResourceStatus();
  return <section aria-label="共享资源状态" className="space-y-3 border-b p-4">
    <div className="flex flex-wrap items-center justify-between gap-3"><div><h2 className="text-base font-semibold">共享资源 · Agent Resource Hub</h2>
      <p className="mt-1 text-xs text-muted-foreground">模型、搜索与凭据在 Hub 管理；当前模型按本账户已保存的选择显示。</p></div>
      <Button size="sm" variant="outline" onClick={() => void load(true)} disabled={loading}><RefreshCw className={loading ? 'animate-spin' : ''} aria-hidden="true" />刷新资源状态</Button></div>
    <a className="text-sm underline" href={status?.management_url || 'http://127.0.0.1:5680/#projects'} target="_blank" rel="noreferrer">打开 Hub 管理入口 ↗</a>
    {error && <p role="alert" className="text-sm text-red-700 dark:text-red-400">{error}</p>}
    {loading && <p role="status" className="text-sm">正在读取资源状态…</p>}
    {status && <><p className="text-xs text-muted-foreground">项目：{status.registered ? '已注册' : '未注册'}。健康、路由、人工验证和业务成功分别记录。</p>
      <div className="overflow-x-auto"><table className="w-full text-left text-xs"><thead><tr>{['能力 / 任务', '当前资源', '健康', '路由', '最近人工验证', '业务成功证据', '操作'].map(name => <th key={name} className="whitespace-nowrap px-2 py-2 font-medium">{name}</th>)}</tr></thead>
        <tbody>{(status.requirements || []).map(item => item.capability === 'llm.chat' && TASK_LABELS[item.task as HubTask]
          ? <ModelStatusRow key={`${item.capability}:${item.task}:${version}`} item={item} role={models?.roles[item.task as HubTask]} loading={loading} />
          : <tr key={`${item.capability}:${item.task || ''}`} className="border-t"><td className="px-2 py-3">{item.capability} / {item.task || '默认'}</td><td className="px-2">{item.primary?.resource_name || '未提供'}</td><td className="px-2"><HubResourceHealth health={item.primary?.health} /></td><td className="px-2">{item.route_available ? '路由可用' : '待配置或不可用'}</td><td className="px-2">请到对应连接面板验证</td><td className="px-2">{item.business_verified ? '已有业务成功证据' : '尚无业务成功证据'}</td><td /></tr>)}</tbody></table></div>
      {!status.requirements?.length && <p className="text-sm text-muted-foreground">尚未声明业务能力需求，请到 Hub 登记。</p>}</>}
    <p className="text-xs text-muted-foreground">只有点击验证才会发送一次最小模型请求，可能产生费用，通常在两分钟内返回；人工验证成功不会计为业务成功证据。</p>
  </section>;
}
