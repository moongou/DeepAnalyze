'use client';

import { useEffect, useId, useMemo, useRef, useState } from 'react';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import { getStoredAuthToken } from '@/lib/auth';
import { cancelTaskExecution, getTaskLedger } from '@/lib/task-execution';

export function useTaskExecution(currentUser: string, sessionId: string, active: boolean) {
  const client = useQueryClient();
  const identity = useId();
  const [auth, setAuth] = useState<{ user: string; token: string } | null>(null);
  const wasActive = useRef(active);
  const scope = useRef(`${currentUser}:${sessionId}`);
  scope.current = `${currentUser}:${sessionId}`;
  const key = useMemo(() => ['task-execution', identity, currentUser, sessionId], [identity, currentUser, sessionId]);
  useEffect(() => {
    setAuth({ user: currentUser, token: getStoredAuthToken() });
    return () => {
      void client.cancelQueries({ queryKey: key });
      client.removeQueries({ queryKey: key });
    };
  }, [client, currentUser, key]);
  const token = auth?.user === currentUser ? auth.token : '';
  const query = useQuery({
    queryKey: key, queryFn: ({ signal }) => getTaskLedger(sessionId, token, signal),
    enabled: Boolean(token && currentUser && sessionId), retry: false, gcTime: 0, staleTime: 0,
    refetchInterval: active ? 2_000 : false, refetchOnWindowFocus: true, networkMode: 'always',
  });
  useEffect(() => {
    if (wasActive.current && !active && token) void query.refetch();
    wasActive.current = active;
  }, [active, token, query.refetch]);
  const cancelTrackedRun = () => {
    // Capture the already fetched identity at the instant Stop is pressed; never fetch a run to cancel.
    const runId = query.data?.tracking === 'tracked' ? query.data.active_run_id : null;
    if (!runId || !token || auth?.user !== currentUser) return Promise.resolve(false);
    const expectedScope = `${currentUser}:${sessionId}`;
    return cancelTaskExecution(sessionId, runId, token).then(cancelled => {
      if (cancelled && scope.current === expectedScope && getStoredAuthToken() === token) void query.refetch();
      return cancelled;
    });
  };
  return { ...query, cancelTrackedRun };
}

export type TaskExecutionQuery = ReturnType<typeof useTaskExecution>;
