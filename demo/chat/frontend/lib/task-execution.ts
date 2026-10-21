import { z } from 'zod';
import { getStoredAuthToken } from './auth';

const requirement = z.object({ id: z.string(), description: z.string().default(''), text: z.string().optional(), kind: z.string() }).passthrough();
const evidence = z.object({ id: z.string(), task_id: z.string(), kind: z.string(), summary: z.string().default(''),
  round_index: z.number().optional(), language: z.string().optional(), success: z.boolean().optional(),
  error: z.string().optional(), artifacts: z.array(z.object({ path: z.string(), verified: z.boolean().optional() }).passthrough()).default([]),
}).passthrough();
export const taskLedgerSchema = z.object({
  tracking: z.string(), active_run_id: z.string().nullish(), revision: z.number().optional(), run_status: z.string().optional(),
  tasks: z.array(z.object({ id: z.string(), name: z.string(), description: z.string().default(''), parent_id: z.string().nullish(),
    child_ids: z.array(z.string()).default([]), status: z.enum(['pending', 'in_progress', 'awaiting_review', 'completed', 'blocked', 'skipped']),
    reason: z.string().default(''), requirements: z.array(requirement).default([]), derived: z.boolean().default(false),
    acceptance_detailed: z.boolean().default(false),
    acceptance_verified: z.boolean().default(false),
    conclusions: z.array(z.object({ requirement_id: z.string(), evidence_ids: z.array(z.string()).default([]), conclusion: z.string().default('') })).default([]),
  }).passthrough()), evidence: z.array(evidence).default([]),
}).passthrough();
export type TaskLedger = z.infer<typeof taskLedgerSchema>;
export type ExecutionTask = TaskLedger['tasks'][number];
export type TaskEvidence = TaskLedger['evidence'][number];
export const taskStatusLabels: Record<ExecutionTask['status'], string> = {
  pending: '待开始', in_progress: '进行中', awaiting_review: '待验收', completed: '已验收', blocked: '受阻', skipped: '已跳过',
};

export async function getTaskLedger(sessionId: string, token: string, signal: AbortSignal): Promise<TaskLedger | null> {
  const response = await fetch(`/v1/task-execution?session_id=${encodeURIComponent(sessionId)}`, {
    signal, headers: { Authorization: `Bearer ${token}` }, cache: 'no-store',
  });
  if (getStoredAuthToken() !== token) throw new DOMException('账户已切换', 'AbortError');
  if (!response.ok) throw new Error(response.status === 401 ? '登录已过期，请重新登录' : '暂时无法读取任务账本，请稍后刷新');
  const parsed = z.object({ ledger: taskLedgerSchema.nullable() }).parse(await response.json());
  return parsed.ledger;
}

export function ledgerCounts(ledger: TaskLedger) {
  const leaves = ledger.tasks.filter(task => task.child_ids.length === 0);
  return { total: leaves.length, completed: leaves.filter(task => task.status === 'completed' && task.acceptance_verified).length,
    basic: leaves.filter(task => task.status === 'completed' && !task.acceptance_verified).length };
}

export async function cancelTaskExecution(sessionId: string, runId: string, token: string): Promise<boolean> {
  if (!token || getStoredAuthToken() !== token) return false;
  const response = await fetch('/v1/task-execution/cancel', { method: 'POST',
    headers: { Authorization: `Bearer ${token}`, 'Content-Type': 'application/json' },
    body: JSON.stringify({ session_id: sessionId, run_id: runId }), cache: 'no-store' });
  if (getStoredAuthToken() !== token || response.status === 409 || response.status === 400) return false;
  if (!response.ok) throw new Error('后台任务停止确认暂不可用，请检查任务执行状态');
  return true;
}
