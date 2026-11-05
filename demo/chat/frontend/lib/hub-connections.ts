import type { ModelProviderConfig } from './config';

export type HubTask = 'analysis' | 'chat' | 'parser';
export interface HubDatabaseConfig {
  connection_mode: 'hub';
  hub_resource_id: string;
  hub_task: 'analysis';
  database: string;
}
export interface HubSavedConnection {
  id: string;
  dbType: string;
  label: string;
  config: HubDatabaseConfig;
}
export interface HubResource {
  resource_id: string;
  resource_name: string;
  model_name?: string | null;
  eligible: boolean;
  reason?: string;
  health?: string;
  repair_hint?: string;
  configuration_identity?: string;
  last_verification?: HubVerification | null;
  verification_warning?: string;
}
export interface HubDatabaseResource extends HubResource {
  db_type: string;
  database?: string;
}
export interface HubModelRole {
  resources: HubResource[];
  primary?: HubResource | null;
  selected_resource_id?: string | null;
  error?: string;
  last_verification?: HubVerification | null;
  verification_error?: string;
}
export interface HubModelCatalog { roles: Partial<Record<HubTask, HubModelRole>> }

export type VerificationStatus = 'passed' | 'partial' | 'failed';
export interface HubVerificationCheck {
  stage: 'route' | 'connection' | 'metadata' | 'query' | 'model' | 'invocation' | 'response' | 'persistence' | string;
  status: VerificationStatus | 'skipped';
  message: string;
  repair_hint?: string;
  latency_ms?: number;
}
export interface HubVerification {
  status: VerificationStatus;
  tested_at: string;
  started_at?: string;
  latency_ms: number;
  resource_id: string;
  resource_name?: string;
  actual_model?: string;
  trace_id?: string;
  configuration_identity?: string;
  message: string;
  suggestion?: string;
  error_code?: string;
  checks: HubVerificationCheck[];
}
export class ResourceApiError extends Error {
  constructor(message: string, readonly verification?: HubVerification, readonly statusCode?: number) {
    super(message); this.name = 'ResourceApiError';
  }
}

export function resourceErrorMessage(value: unknown, fallback = '连接请求失败，请刷新后检查 Hub 配置。'): string {
  const source = value && typeof value === 'object' ? value as Record<string, unknown> : {};
  const detail = source.detail && typeof source.detail === 'object' ? source.detail as Record<string, unknown> : {};
  const verification = detail.verification || source.verification;
  const verificationMessage = verification && typeof verification === 'object' ? (verification as Record<string, unknown>).message : undefined;
  return [source.message, typeof source.detail === 'string' ? source.detail : detail.message, verificationMessage]
    .find((message): message is string => typeof message === 'string' && Boolean(message.trim())) || fallback;
}

export function healthLabel(health?: string) {
  return ({ healthy: '健康', degraded: '降级', unhealthy: '异常', disabled: '已停用', cooldown: '冷却中', unknown: '未探测' } as Record<string, string>)[health || 'unknown'] || '未探测';
}

export function matchingVerification(verification: HubVerification | null | undefined, resource?: HubResource | null) {
  if (!verification || !resource || verification.resource_id !== resource.resource_id) return undefined;
  const identity = resource.configuration_identity;
  return identity && verification.configuration_identity && verification.configuration_identity === identity ? verification : undefined;
}

export function hubModelProvider(task: HubTask, role?: HubModelRole): ModelProviderConfig {
  const selected = role?.selected_resource_id || '';
  const resource = selected ? role?.resources.find(item => item.resource_id === selected) : role?.primary;
  const enabled = resource?.eligible === true;
  return { id: `hub-${task}`, providerType: 'hub', baseUrl: 'hub://router', model: 'hub-route', apiKey: '', headers: {},
    label: enabled ? `Hub · ${resource.resource_name || resource.model_name}` : 'Hub · 资源不可用',
    description: '模型路由与凭据由 Agent Resource Hub 管理。', providerLabel: 'Agent Resource Hub',
    hub_resource_id: selected, hub_task: task, enabled, isLocal: false, connectionStatus: 'untested' };
}

export function hubDatabaseConfig(source: Record<string, unknown>): HubDatabaseConfig {
  const resourceId = String(source.hub_resource_id || '').trim();
  if (!resourceId) throw new Error('请先选择 Hub 数据库资源。');
  const task = String(source.hub_task || 'analysis');
  if (task !== 'analysis') throw new Error('当前数据库路由任务无效，请重新选择资源。');
  return { connection_mode: 'hub', hub_resource_id: resourceId, hub_task: 'analysis',
    database: String(source.database || resourceId).trim() || resourceId };
}

export function hubDatabasePayload(dbType: string, source: Record<string, unknown>) {
  return { db_type: dbType, config: hubDatabaseConfig(source) };
}

export async function resourceRequest<T = Record<string, unknown>>(
  path: string, token: string,
  options: { method?: string; body?: unknown; signal?: AbortSignal } = {},
): Promise<T> {
  if (!token) throw new Error('请先登录后管理资源连接。');
  const response = await fetch(path, {
    method: options.method || 'GET', signal: options.signal,
    headers: { Authorization: `Bearer ${token}`, 'Content-Type': 'application/json' },
    ...(options.body === undefined ? {} : { body: JSON.stringify(options.body) }),
  });
  const data = await response.json().catch(() => ({}));
  if (!response.ok || data?.success === false) {
    const detail = data?.detail && typeof data.detail === 'object' ? data.detail : {};
    throw new ResourceApiError(resourceErrorMessage(data), detail.verification || data?.verification, response.status);
  }
  return data as T;
}
