'use client';

import { useState } from 'react';
import { useSearchParams } from 'next/navigation';
import { TaskExecutionPanel } from '@/components/analysis/TaskExecutionPanel';
import { ReadableCodeBlock } from '@/components/analysis/ReadableCodeBlock';
import { useTaskExecution } from '@/hooks/useTaskExecution';

export function TaskReadabilityHarness() {
  const search = useSearchParams();
  const [sessionId, setSessionId] = useState('session-a');
  const [edited, setEdited] = useState('');
  const [active, setActive] = useState(false);
  const [stopped, setStopped] = useState(false);
  const execution = useTaskExecution('test-user', sessionId, active);
  const code = search.get('long') === '1' ? `# ${'保留完整内容 '.repeat(1_400)}\nprint('完成')\n` : 'data = [1, 2]; print(data)\n';
  return <main className="mx-auto max-w-3xl p-4">
    <button onClick={() => setSessionId('session-b')}>切换会话</button>
    <button onClick={() => setActive(!active)}>切换执行状态</button>
    <button onClick={() => { void execution.cancelTrackedRun(); setActive(false); setStopped(true); }}>停止任务</button>
    <p data-testid="stop-state">{stopped ? '已立即停止本地请求' : ''}</p>
    <TaskExecutionPanel execution={execution} scope={sessionId} />
    <ReadableCodeBlock language="python" code={code} isDarkMode={false}
      complete={search.get('streaming') !== '1'} scope={sessionId} onEdit={setEdited} />
    <pre data-testid="editor-original">{edited}</pre>
    {search.get('multi') === '1' && Array.from({ length: 22 }, (_, index) => <ReadableCodeBlock key={index}
      language="python" code={`item = ${index}; print(item)\n`} isDarkMode={false} scope={sessionId} onEdit={setEdited} />)}
  </main>;
}
