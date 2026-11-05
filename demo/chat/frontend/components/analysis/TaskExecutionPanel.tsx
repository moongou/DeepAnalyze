'use client';

import type { TaskExecutionQuery } from '@/hooks/useTaskExecution';
import { ChevronDown } from 'lucide-react';
import { ledgerCounts, taskStatusLabels, type ExecutionTask, type TaskEvidence, type TaskLedger } from '@/lib/task-execution';
import { Button } from '@/components/ui/button';
import { Collapsible, CollapsibleContent, CollapsibleTrigger } from '@/components/ui/collapsible';

function EvidenceList({ evidence }: { evidence: TaskEvidence[] }) {
  if (!evidence.length) return <p className="text-muted-foreground">尚无执行证据</p>;
  return <ul className="space-y-2">{evidence.map(item => <li key={item.id} className="break-words">
    <span className="font-mono">{item.id}</span> · {item.summary || (item.kind === 'review' ? '审校记录' : '执行记录')}
    {item.round_index !== undefined && <span> · 第 {item.round_index} 轮</span>}
    {item.success === false && <span className="text-red-700 dark:text-red-300"> · 执行失败</span>}
    {item.artifacts.map(artifact => <p key={artifact.path} className="font-mono text-muted-foreground">{artifact.path}{artifact.verified ? ' · 文件已核验' : ''}</p>)}
  </li>)}</ul>;
}

function TaskDetail({ task, ledger }: { task: ExecutionTask; ledger: TaskLedger }) {
  const evidence = ledger.evidence.filter(item => item.task_id === task.id);
  return <details className="border-t border-border py-2">
    <summary className="flex cursor-pointer items-start gap-2 rounded px-1 py-1 text-sm hover:bg-muted focus-visible:outline focus-visible:outline-2 focus-visible:outline-ring">
      <span className="shrink-0 font-mono text-muted-foreground">{task.id}</span>
      <span className="min-w-0 flex-1 break-words">{task.name}{task.derived ? '（衍生任务）' : ''}</span>
      <span className={`shrink-0 text-xs ${task.status === 'blocked' ? 'text-red-700 dark:text-red-300' : 'text-muted-foreground'}`}>{task.status === 'completed' && !task.acceptance_verified ? (task.child_ids.length ? '子项执行已核验' : '基础执行核验') : taskStatusLabels[task.status]}</span>
    </summary>
    <div className="space-y-3 px-2 pb-2 pt-2 text-xs leading-6">
      {task.description && <p className="whitespace-pre-wrap">{task.description}</p>}
      {!task.acceptance_detailed && !task.child_ids.length && <p role="note" className="text-amber-800 dark:text-amber-300">验收条件待细化：仅核验基础执行证据，尚未验证全部业务交付要求。</p>}
      {task.status === 'completed' && !task.acceptance_verified && !task.child_ids.length && <p role="note" className="text-amber-800 dark:text-amber-300">系统记录执行成功，但没有足够交付证据，尚未完成业务验收。</p>}
      {task.reason && <p role="note" className="whitespace-pre-wrap text-amber-800 dark:text-amber-300">{task.reason}</p>}
      <p className="font-medium">验收条件</p>
      {task.requirements.length ? <ul className="space-y-2">{task.requirements.map(requirement => {
        const accepted = task.conclusions.find(item => item.requirement_id === requirement.id);
        return <li key={requirement.id} className="break-words">
          {accepted ? (task.status === 'completed' && task.acceptance_verified ? '已验收' : '既有核验记录，需重新验收') : '待验收'} · {requirement.description || requirement.text}
          {typeof requirement.normalization_note === 'string' && <p role="note" className="text-muted-foreground">验收口径说明：{requirement.normalization_note}</p>}
          {accepted && <p className="text-muted-foreground">{accepted.conclusion} · 证据 {accepted.evidence_ids.join('、')}</p>}
        </li>;
      })}</ul> : <p className="text-muted-foreground">尚未定义独立验收条件</p>}
      <p className="font-medium">执行证据</p><EvidenceList evidence={evidence} />
    </div>
  </details>;
}

function TaskExecutionBody({ query, ledger }: { query: TaskExecutionQuery; ledger: TaskLedger | null | undefined }) {
  if (query.isPending) return <p role="status" className="py-2 text-xs text-muted-foreground">读取任务账本…</p>;
  if (query.isError) return <div role="alert" className="py-2 text-xs text-muted-foreground">暂时无法读取任务账本。<Button size="sm" variant="ghost" onClick={() => void query.refetch()}>刷新</Button></div>;
  if (ledger?.tracking !== 'tracked') return <p className="py-2 text-xs text-muted-foreground">历史记录未跟踪；完成情况未验证。新确认的任务将按执行证据逐项验收。</p>;
  return <div>{ledger.tasks.map(task => <TaskDetail key={task.id} task={task} ledger={ledger} />)}</div>;
}

export function TaskExecutionPanel({ execution: query, scope = '' }: { execution: TaskExecutionQuery; scope?: string }) {
  const ledger = query.data;
  const tracked = ledger?.tracking === 'tracked';
  const counts = tracked ? ledgerCounts(ledger) : null;
  const identity = `${scope}:${ledger?.owner ?? ''}:${ledger?.session_id ?? ''}:${ledger?.active_run_id ?? 'untracked'}`;
  return <Collapsible key={identity} defaultOpen={false} asChild>
    <section aria-label="任务执行与验收" className="max-h-[42vh] shrink-0 overflow-hidden border-b border-border bg-background">
      <h2 className="text-sm font-medium">
        <CollapsibleTrigger aria-label="任务执行与验收" className="group flex w-full items-center gap-2 px-4 py-2 text-left hover:bg-muted focus-visible:outline focus-visible:outline-2 focus-visible:outline-ring">
          <ChevronDown aria-hidden="true" className="size-4 shrink-0 transition-transform duration-200 ease-out group-data-[state=open]:rotate-180 motion-reduce:transition-none" />
          <span className="shrink-0">任务执行与验收</span>
          <span className="min-w-0 flex-1 truncate text-right text-xs font-normal text-muted-foreground">
            {query.isPending ? <span role="status">读取中…</span>
              : query.isError ? <span role="alert" className="text-amber-800 dark:text-amber-300">读取失败</span>
              : counts ? <>已验收 {counts.completed} / {counts.total}{counts.basic ? ` · 基础执行核验 ${counts.basic} 项` : ''}</>
              : '历史记录未跟踪'}
          </span>
        </CollapsibleTrigger>
      </h2>
      <CollapsibleContent className="max-h-[calc(42vh-3rem)] overflow-auto px-4 pb-3">
        <TaskExecutionBody query={query} ledger={ledger} />
      </CollapsibleContent>
    </section>
  </Collapsible>;
}
