import { normalizeWorkspaceFileUrl, workspaceFetchUrl } from './workspace-file-url';

export type UserWorkspaceEntry = { file: File; relativePath: string };
export type WorkspaceArtifact = { relativePath: string; url: string; size?: number; modified?: string | number };
export type WorkspaceInventory = { entries: UserWorkspaceEntry[]; truncated: boolean };
export const MAX_WORKSPACE_FILES = 1000;
export const MAX_ARTIFACT_BYTES = 100 * 1024 * 1024;
export const OUTPUT_DIRECTORY = 'DeepAnalyze输出';
const SKIPPED = new Set(['node_modules', 'vendor', '__pycache__', 'venv', 'env', 'configs', OUTPUT_DIRECTORY]);
const OUTPUT_EXTENSIONS = /\.(pdf|docx?|pptx?|xlsx?|odt|ods|odp|csv|tsv|parquet|json|txt|md|html?|png|jpe?g|gif|webp|svg)$/i;

export function safeRelativePath(value: string): string {
  const parts = value.split('/');
  if (!value || value.length > 1024 || /[\\:\x00-\x1f\x7f]/.test(value)
    || parts.some(part => !part || part === '.' || part === '..' || part.length > 255)) {
    throw new Error('文件路径无效，请重新选择目录。');
  }
  return parts.join('/');
}

export function excludedPath(value: string): boolean {
  return value.split('/').some(part => part.startsWith('.') || SKIPPED.has(part));
}

export function filterDirectoryFiles(files: readonly File[]): WorkspaceInventory {
  const entries = files.flatMap(file => {
    const path = file.webkitRelativePath || file.name;
    const relativePath = safeRelativePath(path.includes('/') ? path.slice(path.indexOf('/') + 1) : path);
    return excludedPath(relativePath) ? [] : [{ file, relativePath }];
  });
  return { entries: entries.slice(0, MAX_WORKSPACE_FILES), truncated: entries.length > MAX_WORKSPACE_FILES };
}

export function eligibleArtifact(relativePath: string): boolean {
  try {
    const path = safeRelativePath(relativePath);
    return path.startsWith('generated/') && !excludedPath(path) && OUTPUT_EXTENSIONS.test(path);
  } catch { return false; }
}

export function workspaceScope(account: string, session: string): string[] {
  const scope = [account, session].map(value => {
    safeRelativePath(value);
    if (value.includes('/')) throw new Error('工作空间归属无效。');
    return value;
  });
  return [OUTPUT_DIRECTORY, ...scope];
}

export function safeArtifactUrl(raw: string, origin: string): string {
  const parsed = new URL(raw, origin);
  if (parsed.origin !== new URL(origin).origin || !['http:', 'https:'].includes(parsed.protocol)) {
    throw new Error('仅允许从当前系统下载分析产物。');
  }
  if (!parsed.pathname.startsWith('/workspace-files/')) throw new Error('产物下载地址无效。');
  safeRelativePath(decodeURIComponent(parsed.pathname.slice('/workspace-files/'.length)));
  return workspaceFetchUrl(normalizeWorkspaceFileUrl(parsed.pathname + parsed.search, '/workspace-files', origin), origin, '/v1');
}

export const MAX_SNAPSHOT_BYTES = 250 * 1024 * 1024;
export function artifactCollectionKey(files: readonly WorkspaceArtifact[]): string {
  const selected = files.filter(file => eligibleArtifact(file.relativePath));
  if (selected.length > MAX_WORKSPACE_FILES) throw new Error('产物超过 1000 个，无法完整自动同步，请使用文件面板手动下载。');
  if (new Set(selected.map(file => file.relativePath)).size !== selected.length) throw new Error('产物列表包含重复路径，请刷新后重试。');
  return JSON.stringify(selected.map(file => [file.relativePath, file.url, file.size, file.modified])
    .sort((a, b) => String(a[0]).localeCompare(String(b[0]))));
}

export function scopedArtifactUrl(raw: string, origin: string, account: string, session: string, relativePath: string): string {
  const url = safeArtifactUrl(raw, origin);
  const path = decodeURIComponent(new URL(url, origin).pathname);
  if (path !== `/workspace-files/${account}/${session}/${safeRelativePath(relativePath)}`) {
    throw new Error('产物不属于当前账户与会话，请刷新文件列表。');
  }
  return url;
}
