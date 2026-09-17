import { workspaceScope, eligibleArtifact, excludedPath, MAX_ARTIFACT_BYTES, MAX_SNAPSHOT_BYTES, MAX_WORKSPACE_FILES, safeRelativePath, type WorkspaceInventory } from './user-workspace';

// Local interfaces keep browser-specific APIs optional without augmenting global types.
export interface WorkspaceFileHandle {
  kind: 'file'; name: string;
  getFile(): Promise<File>;
  createWritable(): Promise<{ write(data: Blob): Promise<void>; close(): Promise<void>; abort(): Promise<void> }>;
}
export interface WorkspaceDirectoryHandle {
  kind: 'directory'; name: string;
  values(): AsyncIterable<WorkspaceDirectoryHandle | WorkspaceFileHandle>;
  getDirectoryHandle(name: string, options?: { create: boolean }): Promise<WorkspaceDirectoryHandle>;
  getFileHandle(name: string, options?: { create: boolean }): Promise<WorkspaceFileHandle>;
  queryPermission(options: { mode: 'readwrite' }): Promise<PermissionState>;
  removeEntry(name: string): Promise<void>;
}
export type WorkspacePickerWindow = Window & {
  showDirectoryPicker?: (options: { mode: 'readwrite' }) => Promise<WorkspaceDirectoryHandle>;
};

export async function readDirectory(root: WorkspaceDirectoryHandle, signal: AbortSignal): Promise<WorkspaceInventory> {
  let entries: WorkspaceInventory['entries'] = [];
  let inspected = 0;
  let truncated = false;
  const visit = async (directory: WorkspaceDirectoryHandle, prefix: string, depth: number): Promise<void> => {
    if (depth > 12) { truncated = true; return; }
    for await (const handle of directory.values()) {
      signal.throwIfAborted();
      if (++inspected > MAX_WORKSPACE_FILES * 4 || entries.length >= MAX_WORKSPACE_FILES) { truncated = true; return; }
      const relativePath = safeRelativePath(prefix ? `${prefix}/${handle.name}` : handle.name);
      if (excludedPath(relativePath)) continue;
      if (handle.kind === 'directory') await visit(handle, relativePath, depth + 1);
      else entries = [...entries, { relativePath, file: await handle.getFile() }];
    }
  };
  await visit(root, '', 0);
  return { entries, truncated };
}

export async function contentHash(blob: Blob): Promise<string> {
  const digest = await crypto.subtle.digest('SHA-256', await blob.arrayBuffer());
  return Array.from(new Uint8Array(digest), byte => byte.toString(16).padStart(2, '0')).join('');
}

export type SnapshotFile = { relativePath: string; blob: Blob };

/** A content-addressed snapshot preserves all original names and relative resource links. */
export async function writeSnapshot(root: WorkspaceDirectoryHandle, account: string, session: string,
  files: readonly SnapshotFile[], signal: AbortSignal,
  onSaved?: (relativePath: string, outputPath: string) => void): Promise<string> {
  signal.throwIfAborted();
  if (files.length > MAX_WORKSPACE_FILES || files.some(file => !eligibleArtifact(file.relativePath) || file.blob.size > MAX_ARTIFACT_BYTES)
    || files.reduce((total, file) => total + file.blob.size, 0) > MAX_SNAPSHOT_BYTES) throw new Error('快照包含不支持的产物或超过容量限制。');
  if (await root.queryPermission({ mode: 'readwrite' }) !== 'granted') throw new Error('目录写入权限已失效，请重新选择目录。');
  const hashed = await Promise.all(files.map(async file => ({ ...file, hash: await contentHash(file.blob) })));
  const manifest = hashed.map(file => ({ path: safeRelativePath(file.relativePath), size: file.blob.size, sha256: file.hash }))
    .sort((left, right) => left.path.localeCompare(right.path));
  const scope = workspaceScope(account, session);
  const snapshotHash = await contentHash(new Blob([JSON.stringify(manifest)]));
  const folder = [...scope, `快照--${snapshotHash}`];
  for (const file of hashed) {
    const parts = [...folder, ...safeRelativePath(file.relativePath).split('/')];
    await writeVerifiedFile(root, parts, file.blob, file.hash, signal);
    onSaved?.(file.relativePath, parts.join('/'));
  }
  signal.throwIfAborted();
  const marker = new Blob([JSON.stringify({ complete: true, files: manifest }, null, 2)], { type: 'application/json' });
  await writeVerifiedFile(root, [...folder, 'DeepAnalyze快照.json'], marker, await contentHash(marker), signal);
  return folder.join('/');
}

async function writeVerifiedFile(root: WorkspaceDirectoryHandle, parts: string[], blob: Blob, hash: string, signal: AbortSignal): Promise<void> {
  let directory = root;
  for (const name of parts.slice(0, -1)) {
    signal.throwIfAborted();
    directory = await directory.getDirectoryHandle(name, { create: true });
  }
  signal.throwIfAborted();
  const filename = parts.at(-1)!;
  const existing = await findFile(directory, filename);
  if (existing) {
    if (await contentHash(await existing.getFile()) !== hash) throw new Error('同名快照文件已被本机修改，已保留原文件，请另选输出目录。');
    signal.throwIfAborted();
    return;
  }
  signal.throwIfAborted();
  const target = await directory.getFileHandle(filename, { create: true });
  try {
    signal.throwIfAborted();
    await writeNewFile(target, blob, signal);
  } catch (error) {
    // Remove only the empty placeholder created by this attempt, never an existing input.
    if ((await target.getFile()).size === 0) await directory.removeEntry(filename);
    throw error;
  }
}

async function findFile(directory: WorkspaceDirectoryHandle, name: string): Promise<WorkspaceFileHandle | undefined> {
  try { return await directory.getFileHandle(name); }
  catch (error) {
    if (error instanceof DOMException && error.name === 'NotFoundError') return undefined;
    throw error;
  }
}

async function writeNewFile(target: WorkspaceFileHandle, blob: Blob, signal: AbortSignal): Promise<void> {
  const writer = await target.createWritable();
  try {
    signal.throwIfAborted();
    await writer.write(blob);
    signal.throwIfAborted();
    await writer.close();
  } catch (error) {
    await writer.abort().catch(() => undefined);
    throw error;
  }
}
