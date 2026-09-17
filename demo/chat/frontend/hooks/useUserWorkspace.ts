'use client';

import { useCallback, useEffect, useRef, useState } from 'react';
import { getStoredAuthToken } from '@/lib/auth';
import { errorMessage } from '@/lib/knowledge-api';
import { artifactCollectionKey, eligibleArtifact, filterDirectoryFiles, MAX_ARTIFACT_BYTES, MAX_SNAPSHOT_BYTES, scopedArtifactUrl, type UserWorkspaceEntry, type WorkspaceArtifact } from '@/lib/user-workspace';
import { readDirectory, writeSnapshot, type WorkspaceDirectoryHandle, type WorkspacePickerWindow } from '@/lib/user-workspace-filesystem';

export type WorkspaceSyncItem = { key: string; path: string; status: 'pending' | 'saving' | 'saved' | 'error'; message?: string };
export type UserWorkspaceController = ReturnType<typeof useUserWorkspace>;

export function useUserWorkspace({ accountId, sessionId }: { accountId: string; sessionId: string }) {
  const [directoryName, setDirectoryName] = useState('');
  const [entries, setEntries] = useState<UserWorkspaceEntry[]>([]);
  const [truncated, setTruncated] = useState(false);
  const [writable, setWritable] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [syncItems, setSyncItems] = useState<WorkspaceSyncItem[]>([]);
  const rootRef = useRef<WorkspaceDirectoryHandle | null>(null);
  const controllerRef = useRef(new AbortController());
  const seenRef = useRef<Set<string>>(new Set());
  const tailRef = useRef<Promise<void>>(Promise.resolve());
  const artifactsRef = useRef<WorkspaceArtifact[]>([]);
  const identityRef = useRef({ accountId, sessionId });
  const latestIdentityRef = useRef({ accountId, sessionId });
  latestIdentityRef.current = { accountId, sessionId };

  const invalidate = useCallback(() => {
    controllerRef.current.abort();
    controllerRef.current = new AbortController();
    seenRef.current = new Set();
    tailRef.current = Promise.resolve();
    setSyncItems([]);
    setBusy(false);
    setError('');
  }, []);

  useEffect(() => {
    const changedAccount = identityRef.current.accountId !== accountId;
    invalidate();
    artifactsRef.current = [];
    identityRef.current = { accountId, sessionId };
    if (changedAccount) {
      rootRef.current = null;
      setDirectoryName(''); setEntries([]); setWritable(false); setTruncated(false);
    }
    return () => controllerRef.current.abort();
  }, [accountId, sessionId, invalidate]);

  const isCurrent = useCallback((signal: AbortSignal, account: string, session: string) => !signal.aborted
    && latestIdentityRef.current.accountId === account && latestIdentityRef.current.sessionId === session, []);

  const syncArtifacts = useCallback((files: WorkspaceArtifact[]) => {
    artifactsRef.current = [...files];
    const root = rootRef.current;
    if (!root || !accountId || !sessionId) return;
    const selected = files.filter(file => eligibleArtifact(file.relativePath));
    if (!selected.length) return;
    let key: string;
    try { key = artifactCollectionKey(selected); }
    catch (cause) { setError(errorMessage(cause)); return; }
    if (seenRef.current.has(key)) return;
    seenRef.current = new Set([...seenRef.current, key]);
    const signal = controllerRef.current.signal;
    const token = getStoredAuthToken();
    const update = (status: WorkspaceSyncItem['status'], message?: string) => {
      if (isCurrent(signal, accountId, sessionId)) setSyncItems(items => items.map(item => item.key === key ? { ...item, status, message } : item));
    };
    setSyncItems(items => [...items, { key, path: `${selected.length} 个产物的完整快照`, status: 'pending' }]);
    tailRef.current = tailRef.current.then(async () => {
      if (!isCurrent(signal, accountId, sessionId)) return;
      update('saving', '正在下载并校验完整产物集…');
      try {
        let downloaded: { relativePath: string; blob: Blob }[] = [];
        let totalBytes = 0;
        for (const file of selected) {
          const url = scopedArtifactUrl(file.url, window.location.origin, accountId, sessionId, file.relativePath);
          const blob = await fetchArtifact(url, token, signal);
          totalBytes += blob.size;
          if (totalBytes > MAX_SNAPSHOT_BYTES) throw new Error('产物集超过 250 MB，未写入快照，请从文件面板手动下载。');
          downloaded = [...downloaded, { relativePath: file.relativePath, blob }];
        }
        if (!isCurrent(signal, accountId, sessionId)) return;
        const savedPath = await writeSnapshot(root, accountId, sessionId, downloaded, signal);
        update('saved', savedPath);
      } catch (cause) { if (!signal.aborted) update('error', errorMessage(cause)); }
    });
  }, [accountId, sessionId, isCurrent]);

  const refresh = useCallback(async () => {
    const root = rootRef.current;
    if (!root) return;
    const signal = controllerRef.current.signal;
    setBusy(true); setError('');
    try {
      const inventory = await readDirectory(root, signal);
      if (!isCurrent(signal, accountId, sessionId)) return;
      setEntries(inventory.entries); setTruncated(inventory.truncated);
    } catch (cause) { if (isCurrent(signal, accountId, sessionId)) setError(errorMessage(cause)); }
    finally { if (isCurrent(signal, accountId, sessionId)) setBusy(false); }
  }, [accountId, sessionId, isCurrent]);

  const chooseDirectory = useCallback(async () => {
    const picker = (window as WorkspacePickerWindow).showDirectoryPicker;
    if (!window.isSecureContext || !picker) { setError('当前浏览器不支持目录自动写回，请使用“选择目录文件”。'); return; }
    let operationSignal = controllerRef.current.signal;
    try {
      const root = await picker.call(window, { mode: 'readwrite' });
      if (!isCurrent(operationSignal, accountId, sessionId)) return;
      invalidate();
      rootRef.current = root;
      setDirectoryName(root.name); setWritable(true); setEntries([]);
      const signal = controllerRef.current.signal;
      operationSignal = signal;
      setBusy(true);
      const inventory = await readDirectory(root, signal);
      if (!isCurrent(signal, accountId, sessionId)) return;
      setEntries(inventory.entries); setTruncated(inventory.truncated); setBusy(false);
      syncArtifacts(artifactsRef.current);
    } catch (cause) {
      if (cause instanceof DOMException && cause.name === 'AbortError') return;
      if (isCurrent(operationSignal, accountId, sessionId)) {
        setBusy(false); setError(errorMessage(cause));
      }
    }
  }, [accountId, sessionId, invalidate, isCurrent, syncArtifacts]);

  const selectDirectoryFiles = useCallback((files: File[]) => {
    try {
      const inventory = filterDirectoryFiles(files);
      invalidate(); rootRef.current = null;
      setDirectoryName(files[0]?.webkitRelativePath.split('/')[0] || '所选文件');
      setEntries(inventory.entries); setTruncated(inventory.truncated); setWritable(false);
    } catch (cause) { setError(errorMessage(cause)); }
  }, [invalidate]);

  const disconnect = useCallback(() => {
    invalidate(); rootRef.current = null; setDirectoryName(''); setEntries([]); setWritable(false); setTruncated(false);
  }, [invalidate]);
  const retrySync = useCallback(() => {
    const failed = new Set(syncItems.filter(item => item.status === 'error').map(item => item.key));
    seenRef.current = new Set([...seenRef.current].filter(key => !failed.has(key)));
    setSyncItems(items => items.filter(item => !failed.has(item.key)));
    syncArtifacts(artifactsRef.current);
  }, [syncArtifacts, syncItems]);

  return { directoryName, entries, truncated, writable, busy, error, syncItems,
    chooseDirectory, selectDirectoryFiles, refresh, disconnect, syncArtifacts, retrySync };
}

async function fetchArtifact(url: string, token: string | null, signal: AbortSignal): Promise<Blob> {
  const response = await fetch(url, { headers: { Authorization: `Bearer ${token || ''}` }, signal, cache: 'no-store', redirect: 'error' });
  if (!response.ok) throw new Error(`产物下载失败（${response.status}），请检查登录状态后重试。`);
  if (Number(response.headers.get('content-length')) > MAX_ARTIFACT_BYTES) throw new Error('产物超过 100 MB，请从文件面板手动下载。');
  const reader = response.body?.getReader();
  if (!reader) throw new Error('产物响应为空。');
  let chunks: Uint8Array<ArrayBuffer>[] = [];
  let total = 0;
  try {
    while (true) {
      signal.throwIfAborted();
      const { done, value } = await reader.read();
      if (done) break;
      total += value.byteLength;
      if (total > MAX_ARTIFACT_BYTES) throw new Error('产物超过 100 MB，请从文件面板手动下载。');
      chunks = [...chunks, value as Uint8Array<ArrayBuffer>];
    }
  } finally { await reader.cancel().catch(() => undefined); reader.releaseLock(); }
  return new Blob(chunks, { type: response.headers.get('content-type') || 'application/octet-stream' });
}
