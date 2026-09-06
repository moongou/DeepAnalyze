import { z } from 'zod';
import { getStoredAuthToken } from './auth';

const record = z.record(z.unknown());
const step = z.object({ id: z.string(), title: z.string(), status: z.string().default('pending') }).passthrough();
export const runSchema = z.object({
  id: z.string(), status: z.string(), prompt: z.string(), spec: record.nullish(),
  steps: z.array(step).default([]), evidence: z.array(record).default([]),
  findings: z.array(record).default([]), review: record.nullish(), report_markdown: z.string().nullish(),
  error: z.string().nullish(), revision: z.number().optional(), spec_version: z.number().optional(),
}).passthrough();
export type AnalysisRun = z.infer<typeof runSchema>;
export type Source = { id: string; label: string; db_type: string };
export const statusLabel: Record<string, string> = {
  draft: '草稿', planning: '理解任务中', queued: '排队中', running: '分析中', paused: '已暂停',
  completed: '已完成', failed: '执行失败', cancelled: '已取消', pending: '待执行',
  invalidated: '待重算', verified: '审校通过', conditional: '条件性结论', blocked: '待补充条件',
};
export const textValue = (value: unknown): string => value == null ? '未提供' : typeof value === 'string' ? value : JSON.stringify(value, null, 2);
export function sessionChanged(token: string): boolean { return getStoredAuthToken() !== token; }

export async function assuranceRequest(path: string, signal: AbortSignal, body?: unknown, method?: string): Promise<unknown> {
  const token = getStoredAuthToken();
  if (!token) throw new Error('请先在主界面登录');
  const response = await fetch(path, { signal, method: method || (body === undefined ? 'GET' : 'POST'),
    headers: { Authorization: `Bearer ${token}`, ...(body === undefined ? {} : { 'Content-Type': 'application/json' }) },
    ...(body === undefined ? {} : { body: JSON.stringify(body) }), cache: 'no-store' });
  if (sessionChanged(token)) throw new DOMException('账户已切换', 'AbortError');
  if (!response.ok) {
    const messages: Record<number, string> = { 401: '登录已过期，请返回主界面重新登录', 403: '当前账户没有此操作权限',
      404: '任务不存在或当前账户不可访问', 409: '任务状态已变化，请刷新后重试', 422: '内容未通过校验，请检查任务说明和步骤', 429: '请求较多，请稍后重试' };
    throw new Error(messages[response.status] || `服务暂不可用（${response.status}），请稍后重试或检查运行自检`);
  }
  const result = await response.json();
  if (result.success === false) throw new Error('操作未完成，请刷新状态后重试');
  return result;
}
export async function fetchRun(path: string, signal: AbortSignal, body?: unknown, method?: string): Promise<AnalysisRun> {
  const result = await assuranceRequest(path, signal, body, method);
  return z.object({ run: runSchema }).parse(result).run;
}
export async function downloadReport(id: string, format: string, signal: AbortSignal): Promise<void> {
  const token = getStoredAuthToken();
  const response = await fetch(`/v1/analysis-runs/${encodeURIComponent(id)}/report?format=${format}`, {
    signal, headers: { Authorization: `Bearer ${token}` }, cache: 'no-store',
  });
  if (sessionChanged(token)) throw new DOMException('账户已切换', 'AbortError');
  if (!response.ok) throw new Error('报告尚不可导出，请检查审校结果或重试');
  const blob = await response.blob();
  if (sessionChanged(token)) throw new DOMException('账户已切换', 'AbortError');
  const url = URL.createObjectURL(blob);
  const link = Object.assign(document.createElement('a'), { href: url, download: `专项分析-${id}.${format}` });
  link.click(); setTimeout(() => URL.revokeObjectURL(url), 1000);
}
