'use client';

import { Loader2 } from 'lucide-react';
import { Button } from '@/components/ui/button';
import { healthLabel, type HubVerification } from '@/lib/hub-connections';

const STAGES: Record<string, string> = { route: '路由', connection: '连接', metadata: '结构', query: '查询', model: '模型', invocation: '发送请求', response: '响应校验', persistence: '保存验证结果' };
const LABELS = { passed: '通过', partial: '部分通过', failed: '失败', skipped: '未执行' };
const RESULT_LABELS = { passed: '验证通过', partial: '部分通过', failed: '验证失败' };
export function verificationTime(value?: string) {
  if (!value) return '尚未验证';
  const date = new Date(value);
  return Number.isNaN(date.getTime()) ? '验证时间未提供' : date.toLocaleString('zh-CN', { timeZone: 'Asia/Shanghai', hour12: false });
}
export function HubResourceHealth({ health }: { health?: string }) {
  return <span className="text-xs"><span className="text-muted-foreground">健康：</span><span>{healthLabel(health)}</span></span>;
}
interface Props { label: string; result?: HubVerification; testing?: boolean; busy?: boolean; error?: string; onRetry?: () => void }
export default function HubVerificationResult({ label, result, testing, busy, error, onRetry }: Props) {
  if (!result && !testing && !error) return <p className="text-xs text-muted-foreground">最近人工验证：尚未验证</p>;
  return <section aria-label={`${label}验证结果`} className="space-y-2 border-t py-3 text-sm" aria-busy={testing}>
    {testing && <p role="status" className="flex items-center gap-2"><Loader2 aria-hidden="true" className="h-4 w-4 animate-spin" />验证进行中，等待服务器返回分步结果…</p>}
    {error && <p role="alert" className="text-red-700 dark:text-red-400">{error}</p>}
    {result && <>
      <p role="status" className={result.status === 'passed' ? 'font-medium text-emerald-700 dark:text-emerald-400' : result.status === 'partial' ? 'font-medium text-amber-700 dark:text-amber-400' : 'font-medium text-red-700 dark:text-red-400'}>{RESULT_LABELS[result.status]}</p>
      <p>{result.message}</p>
      {result.status !== 'passed' && typeof result.error_code === 'string' && /^[A-Z][A-Z0-9_]{0,63}$/.test(result.error_code) && <p className="text-xs text-muted-foreground">错误码：{result.error_code}</p>}
      <p className="text-xs text-muted-foreground">最近人工验证：{verificationTime(result.tested_at)} · 耗时 {Number.isFinite(result.latency_ms) ? result.latency_ms : '未提供'} 毫秒</p>
      <p className="break-all text-xs text-muted-foreground">{result.status === 'passed' ? '实际资源' : '资源'}：{result.resource_name || result.resource_id || '未选定'}{result.actual_model ? ` · 实际模型：${result.actual_model}` : ''}{result.trace_id ? ` · Trace：${result.trace_id}` : ''}</p>
      {result.checks?.length > 0 && <div className="overflow-x-auto"><table className="w-full text-left text-xs"><thead><tr><th className="py-2">检查步骤</th><th>结果</th><th>说明与修复</th></tr></thead>
        <tbody>{result.checks.map((check, index) => <tr key={`${check.stage}:${index}`} className="border-t"><td className="whitespace-nowrap py-2 pr-3">{STAGES[check.stage] || '其他检查'}</td><td className="whitespace-nowrap pr-3">{LABELS[check.status] || '未确认'}</td><td className="py-2">{check.message}{check.repair_hint && <p className="mt-1 text-muted-foreground">{check.repair_hint}</p>}</td></tr>)}</tbody></table></div>}
      {result.suggestion && <p className="text-xs text-muted-foreground">下一步：{result.suggestion}</p>}
    </>}
    {(error || (result && result.status !== 'passed')) && onRetry && <Button size="sm" variant="outline" onClick={onRetry} disabled={testing || busy}>重新验证{label}</Button>}
    <p className="text-xs text-muted-foreground">人工验证只说明本次检查结果，不等同于业务成功证据，也不会自动选择分析数据源。</p>
  </section>;
}
