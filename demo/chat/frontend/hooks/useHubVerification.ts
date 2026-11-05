'use client';

import { useEffect, useRef, useState } from 'react';
import { getStoredAuthToken } from '@/lib/auth';
import { ResourceApiError, resourceRequest, type HubVerification } from '@/lib/hub-connections';

let globalRequest: AbortController | null = null;
const BUSY_EVENT = 'hub-resource-verification-busy';
const COMPLETE_EVENT = 'hub-resource-verification-completed';
function release(controller: AbortController) {
  if (globalRequest === controller) { globalRequest = null; window.dispatchEvent(new Event(BUSY_EVENT)); }
}

export function useHubVerification(identity: string, initial?: HubVerification) {
  const [result, setResult] = useState<HubVerification | undefined>(initial);
  const [testing, setTesting] = useState(false);
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(Boolean(globalRequest));
  const active = useRef<AbortController | null>(null);
  useEffect(() => {
    const observe = () => setBusy(Boolean(globalRequest));
    window.addEventListener(BUSY_EVENT, observe); observe();
    return () => window.removeEventListener(BUSY_EVENT, observe);
  }, []);
  useEffect(() => {
    setResult(initial); setError(''); setTesting(false);
    return () => { const controller = active.current; if (controller) { controller.abort(); release(controller); } active.current = null; };
  }, [identity, initial?.tested_at]);
  const run = async (path: string, body: unknown, timeoutMs = 130000) => {
    if (active.current || globalRequest) return;
    const controller = new AbortController(); active.current = controller;
    globalRequest = controller; window.dispatchEvent(new Event(BUSY_EVENT));
    let timedOut = false;
    const timer = window.setTimeout(() => { timedOut = true; controller.abort(); }, timeoutMs);
    setTesting(true); setError(''); setResult(undefined);
    try {
      const response = await resourceRequest<{ verification?: HubVerification }>(path, getStoredAuthToken(), { method: 'POST', body, signal: controller.signal });
      if (active.current !== controller) return;
      if (!response.verification) throw new Error('服务器未返回完整验证结果，请刷新后重试。');
      setResult(response.verification);
      return response.verification;
    } catch (reason) {
      if (active.current !== controller) return;
      if (reason instanceof ResourceApiError && reason.verification) {
        setResult(reason.verification);
        setError((reason.statusCode || 200) >= 400 || reason.verification.status === 'failed' ? reason.message : '');
        return reason.verification;
      }
      else setError(timedOut ? '验证等待超时，结果尚未确认。请稍后刷新状态或重试；上游请求可能仍在完成。' : reason instanceof Error ? reason.message : '验证失败，请检查 Hub 配置后重试。');
    } finally {
      window.clearTimeout(timer);
      if (active.current === controller) { active.current = null; setTesting(false); release(controller); window.dispatchEvent(new Event(COMPLETE_EVENT)); }
    }
  };
  return { result, testing, busy, error, run };
}
