/** Resolve only paths belonging to the selected session; never submit a server absolute path. */
export function datasetRelativePath(downloadUrl: string, sessionId: string): string {
  const url = new URL(downloadUrl, 'http://workspace.invalid');
  const parts = url.pathname.split('/').filter(Boolean).map(decodeURIComponent);
  const index = parts.lastIndexOf(sessionId);
  if (!sessionId || index < 0) throw new Error('数据集不属于当前会话');
  const relative = parts.slice(index + 1);
  if (!relative.length || relative.some(part => part === '..' || part === '.' || /[\\/]/.test(part))) {
    throw new Error('数据集路径无效');
  }
  return relative.join('/');
}
