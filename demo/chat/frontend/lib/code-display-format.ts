import { getStoredAuthToken } from './auth';

export type CodeDisplayFormat = { formatted: string; status: 'ready' | 'fallback' };
type Job = { key: string; code: string; token: string; signal: AbortSignal;
  resolve: (value: CodeDisplayFormat) => void; reject: (reason: unknown) => void; cleanup: () => void };
type Cached = { key: string; value: CodeDisplayFormat };
const MAX_PENDING = 64;
const MAX_CODE_CHARACTERS = 200_000;
const MAX_CACHE_ENTRIES = 64;
const REQUEST_TIMEOUT_MS = 10_000;
let state: { running: boolean; pending: Job[]; cache: Cached[] } = { running: false, pending: [], cache: [] };
const abortError = () => new DOMException('Code display cancelled', 'AbortError');

async function requestFormat(job: Job): Promise<CodeDisplayFormat> {
  if (getStoredAuthToken() !== job.token || job.signal.aborted) throw abortError();
  const controller = new AbortController();
  const cancel = () => controller.abort();
  job.signal.addEventListener('abort', cancel, { once: true });
  const timer = setTimeout(cancel, REQUEST_TIMEOUT_MS);
  try {
    const response = await fetch('/v1/code/format', { method: 'POST', signal: controller.signal,
      headers: { Authorization: `Bearer ${job.token}`, 'Content-Type': 'application/json' },
      body: JSON.stringify({ code: job.code, language: 'python' }), cache: 'no-store' });
    if (!response.ok) return { formatted: job.code, status: 'fallback' };
    const data: unknown = await response.json();
    if (job.signal.aborted || getStoredAuthToken() !== job.token) throw abortError();
    const value = data as { formatted_code?: unknown; original_code?: unknown; status?: unknown };
    const safe = value.original_code === job.code && typeof value.formatted_code === 'string' && ['formatted', 'unchanged'].includes(String(value.status));
    return { formatted: safe ? value.formatted_code as string : job.code, status: safe ? 'ready' : 'fallback' };
  } finally {
    clearTimeout(timer);
    job.signal.removeEventListener('abort', cancel);
  }
}

async function drainQueue() {
  if (state.running) return;
  state = { ...state, running: true };
  while (state.pending.length) {
    const [job, ...pending] = state.pending;
    state = { ...state, pending };
    try {
      if (job.signal.aborted) throw abortError();
      const cached = state.cache.find(item => item.key === job.key);
      const result = cached?.value || await requestFormat(job);
      if (job.signal.aborted) throw abortError();
      if (result.status === 'ready' && !cached) state = { ...state,
        cache: [...state.cache, { key: job.key, value: result }].slice(-MAX_CACHE_ENTRIES) };
      job.resolve(result);
    } catch (error) { job.reject(error); }
    finally { job.cleanup(); }
  }
  state = { ...state, running: false };
}

export function formatCodeForDisplay(code: string, scope: string, token: string, signal: AbortSignal): Promise<CodeDisplayFormat> {
  if (signal.aborted) return Promise.reject(abortError());
  if (!token || code.length > MAX_CODE_CHARACTERS || state.pending.length >= MAX_PENDING) return Promise.resolve({ formatted: code, status: 'fallback' });
  const key = JSON.stringify([scope, token, code]);
  const cached = state.cache.find(item => item.key === key);
  if (cached) return Promise.resolve(cached.value);
  return new Promise((resolve, reject) => {
    const cancel = () => { state = { ...state, pending: state.pending.filter(item => item !== job) }; reject(abortError()); };
    const job: Job = { key, code, token, signal, resolve, reject, cleanup: () => signal.removeEventListener('abort', cancel) };
    signal.addEventListener('abort', cancel, { once: true });
    state = { ...state, pending: [...state.pending, job] };
    void drainQueue();
  });
}
