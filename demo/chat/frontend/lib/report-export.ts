interface ReportExportPayload {
  readonly username: string;
  readonly session_id: string;
  readonly title: string;
  readonly messages: readonly { readonly role: string; readonly content: string }[];
  readonly analysis_language: string;
  readonly report_types: readonly string[];
}

const MAX_ERROR_MESSAGE_LENGTH = 400;

function record(value: unknown): Record<string, unknown> {
  return value !== null && typeof value === 'object' && !Array.isArray(value)
    ? value as Record<string, unknown> : {};
}

function exportError(payload: Record<string, unknown>, status: number): string {
  const candidates = [payload.detail, record(payload.detail).message, payload.message];
  const message = candidates.find((value): value is string => typeof value === 'string' && Boolean(value.trim()));
  return message
    ? message.replace(/[\u0000-\u001f\u007f]/g, ' ').trim().slice(0, MAX_ERROR_MESSAGE_LENGTH)
    : `报告导出失败（HTTP ${status}），请稍后重试。`;
}

export async function requestReportExport(
  url: string, payload: ReportExportPayload, authorization: string,
  isCurrent: () => boolean, fetcher: typeof fetch = fetch,
): Promise<{ md: string } | null> {
  if (!isCurrent()) return null;
  if (!authorization.trim()) throw new Error('请先登录，再导出报告。');
  if (!payload.username.trim() || !payload.session_id.trim()) throw new Error('当前会话不可用，请重新打开分析后导出。');
  let response: Response;
  try {
    response = await fetcher(url, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json', Authorization: authorization },
      body: JSON.stringify(payload),
    });
  } catch {
    if (!isCurrent()) return null;
    throw new Error('报告导出请求未完成，请检查连接后重试。');
  }
  const data = record(await response.json().catch(() => null));
  if (!isCurrent()) return null;
  if (!response.ok || data.success === false) throw new Error(exportError(data, response.status));
  if (typeof data.md !== 'string' || !data.md.trim()) throw new Error('导出服务未返回报告文件，请重试。');
  return { md: data.md.trim() };
}
