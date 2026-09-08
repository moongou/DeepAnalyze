import { datasetRelativePath } from './dataset-preview';

export function isOfficePreview(extension: string): boolean {
  return ['doc', 'docx', 'ppt', 'pptx', 'xls', 'xlsx', 'ods', 'odt', 'odp', 'rtf'].includes(extension.toLowerCase().replace(/^\./, ''));
}

export function officePreviewUrl(downloadUrl: string, sessionId: string): string {
  return `/v1/office/preview?${new URLSearchParams({ session_id: sessionId, path: datasetRelativePath(downloadUrl, sessionId) })}`;
}

export async function readOfficePreview(response: Response): Promise<Blob> {
  if (!response.ok) {
    const payload = await response.json().catch(() => null);
    throw new Error(typeof payload?.detail === 'string' ? payload.detail : '本地文档预览转换失败，请重试或下载原文件。');
  }
  if (!response.headers.get('content-type')?.includes('application/pdf')) {
    throw new Error('预览服务未返回 PDF，请检查服务配置；仍可下载原文件。');
  }
  return response.blob();
}

function waitForConversion(delay: number, signal: AbortSignal): Promise<void> {
  return new Promise((resolve, reject) => {
    if (signal.aborted) { reject(new DOMException('预览已取消', 'AbortError')); return; }
    const cancel = () => { clearTimeout(timer); reject(new DOMException('预览已取消', 'AbortError')); };
    const timer = setTimeout(() => { signal.removeEventListener('abort', cancel); resolve(); }, delay);
    signal.addEventListener('abort', cancel, { once: true });
  });
}

export async function fetchOfficePreview(
  url: string, authorization: string, signal: AbortSignal,
  fetcher: typeof fetch = fetch, retryMs = 2000,
): Promise<Blob> {
  const started = performance.now();
  while (!signal.aborted) {
    const response = await fetcher(url, { headers: { Authorization: authorization }, signal });
    if (signal.aborted) throw new DOMException('预览已取消', 'AbortError');
    if (response.status !== 202) return readOfficePreview(response);
    if (performance.now() - started >= 360000) throw new Error('预览转换等待超时，请稍后重试或下载原文件。');
    await waitForConversion(retryMs, signal);
  }
  throw new DOMException('预览已取消', 'AbortError');
}
