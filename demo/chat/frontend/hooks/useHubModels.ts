'use client';

import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { getStoredAuthToken } from '@/lib/auth';
import { hubModelProvider, resourceRequest, type HubModelCatalog, type HubTask } from '@/lib/hub-connections';

export function useHubModels(owner: string | null, enabled: boolean) {
  const [catalog, setCatalog] = useState<HubModelCatalog | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState('');
  const controller = useRef<AbortController | null>(null);
  const scope = `${owner || ''}:${enabled}`;
  const scopeRef = useRef(scope); scopeRef.current = scope;
  const [loadedScope, setLoadedScope] = useState('');
  const reload = useCallback(async () => {
    controller.current?.abort();
    if (!owner || !enabled) { setCatalog(null); setLoadedScope(''); return; }
    const requestScope = scopeRef.current;
    const next = new AbortController(); controller.current = next;
    setLoading(true); setError('');
    try {
      const data = await resourceRequest<HubModelCatalog>('/v1/resource-connections/models', getStoredAuthToken(), { signal: next.signal });
      if (!next.signal.aborted && requestScope === scopeRef.current) { setCatalog(data); setLoadedScope(requestScope); }
    } catch (reason) {
      if (!next.signal.aborted && requestScope === scopeRef.current) { setCatalog(null); setError(reason instanceof Error ? reason.message : 'Hub 模型不可用。'); }
    } finally { if (!next.signal.aborted && requestScope === scopeRef.current) setLoading(false); }
  }, [owner, enabled]);
  useEffect(() => { void reload(); return () => controller.current?.abort(); }, [reload]);
  useEffect(() => {
    const refresh = () => { void reload(); };
    window.addEventListener('focus', refresh);
    return () => window.removeEventListener('focus', refresh);
  }, [reload]);
  const providers = useMemo(() => ({
    analysis: hubModelProvider('analysis', loadedScope === scope ? catalog?.roles.analysis : undefined),
    chat: hubModelProvider('chat', loadedScope === scope ? catalog?.roles.chat : undefined),
    parser: hubModelProvider('parser', loadedScope === scope ? catalog?.roles.parser : undefined),
  }), [catalog, loadedScope, scope]);
  const provider = (task: HubTask) => providers[task];
  return { provider, providers, reload, loading, error };
}
