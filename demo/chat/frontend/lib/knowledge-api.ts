import { getStoredAuthToken } from './auth';

export class KnowledgeApiError extends Error {
  constructor(message: string, readonly status: number) {
    super(message);
    this.name = 'KnowledgeApiError';
  }
}

export async function knowledgeResponse(path: string, init: RequestInit = {}): Promise<Response> {
  const headers = new Headers(init.headers);
  headers.set('Authorization', `Bearer ${getStoredAuthToken()}`);
  if (typeof init.body === 'string') headers.set('Content-Type', 'application/json');
  const response = await fetch(path, { ...init, headers, cache: 'no-store' });
  if (!response.ok) {
    const payload = await response.json().catch(() => ({}));
    throw new KnowledgeApiError(typeof payload.detail === 'string' ? payload.detail : '操作未完成，请重试或检查运行诊断。', response.status);
  }
  return response;
}

export async function knowledgeJson<T>(path: string, init: RequestInit = {}): Promise<T> {
  return (await knowledgeResponse(path, init)).json();
}

export async function downloadKnowledge(path: string, filename: string, signal?: AbortSignal) {
  const response = await knowledgeResponse(path, { signal });
  const blob = await response.blob();
  signal?.throwIfAborted();
  const url = URL.createObjectURL(blob);
  const anchor = document.createElement('a');
  anchor.href = url;
  anchor.download = filename;
  anchor.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

export function errorMessage(error: unknown) {
  return error instanceof Error ? error.message : '操作未完成，请重试。';
}
