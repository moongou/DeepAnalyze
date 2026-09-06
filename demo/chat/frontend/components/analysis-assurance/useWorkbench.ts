'use client';
import { useCallback, useEffect, useRef, useState } from 'react';
import { z } from 'zod';
import { getStoredAuthToken } from '@/lib/auth';
import { assuranceRequest, fetchRun, runSchema, type AnalysisRun, type Source } from '@/lib/analysis-assurance';

export function useWorkbench() {
  const [token, setToken] = useState('');
  const [runs, setRuns] = useState<AnalysisRun[]>([]);
  const [run, setRun] = useState<AnalysisRun | null>(null);
  const [sources, setSources] = useState<Source[]>([]);
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  const abort = useRef(new AbortController());
  const selection = useRef(0);
  const perform = useCallback(async (action: (signal: AbortSignal) => Promise<void>) => {
    const controller = abort.current;
    if (controller.signal.aborted) return;
    setBusy(true); setError('');
    try { await action(controller.signal); }
    catch (e) { if (!controller.signal.aborted && !(e instanceof DOMException && e.name === 'AbortError')) setError(e instanceof Error ? e.message : '操作失败，请重试'); }
    finally { if (controller === abort.current) setBusy(false); }
  }, []);
  useEffect(() => {
    const sync = () => setToken(getStoredAuthToken());
    sync(); window.addEventListener('storage', sync); window.addEventListener('focus', sync);
    const timer = setInterval(sync, 1000);
    return () => { clearInterval(timer); window.removeEventListener('storage', sync); window.removeEventListener('focus', sync); };
  }, []);
  const refresh = useCallback(async (signal: AbortSignal) => {
    const [items, options] = await Promise.all([
      assuranceRequest('/v1/analysis-runs', signal), assuranceRequest('/v1/analysis-runs/sources', signal),
    ]);
    if (signal.aborted) return;
    setRuns(z.object({ runs: z.array(runSchema) }).parse(items).runs);
    setSources(z.object({ sources: z.array(z.object({ id: z.string(), label: z.string(), db_type: z.string() })) }).parse(options).sources);
  }, []);
  useEffect(() => {
    abort.current.abort(); abort.current = new AbortController(); selection.current += 1;
    setRun(null); setRuns([]); setSources([]); setError(''); setBusy(false);
    if (token) void perform(refresh);
    return () => abort.current.abort();
  }, [token, perform, refresh]);
  const accept = useCallback((value: AnalysisRun) => {
    setRun(value); setRuns(items => [value, ...items.filter(item => item.id !== value.id)]);
  }, []);
  const select = (id: string) => {
    const current = ++selection.current;
    void perform(async signal => { const next = await fetchRun(`/v1/analysis-runs/${encodeURIComponent(id)}`, signal); if (current === selection.current) accept(next); });
  };
  useEffect(() => {
    if (!run || !['running', 'queued', 'planning'].includes(run.status)) return;
    const current = selection.current;
    const timer = setInterval(() => {
      const signal = abort.current.signal;
      void fetchRun(`/v1/analysis-runs/${encodeURIComponent(run.id)}`, signal).then(next => {
        if (current === selection.current && !signal.aborted) accept(next);
      }).catch(e => { if (!signal.aborted && e.name !== 'AbortError') setError('任务状态更新失败，已保存的结果仍可查看，请刷新重试'); });
    }, 4000);
    return () => clearInterval(timer);
  }, [run?.id, run?.status, accept]);
  const mutate = (suffix: string, body?: unknown, method?: string) => {
    if (!run) return;
    void perform(async signal => accept(await fetchRun(`/v1/analysis-runs/${encodeURIComponent(run.id)}${suffix}`, signal, body ?? {}, method)));
  };
  return { token, runs, run, sources, error, busy, perform, accept, select, mutate, refresh: () => perform(refresh) };
}
