import { normalizeWorkspaceFileUrl } from './workspace-file-url';
import type { WorkspaceArtifact } from './user-workspace';

type Node = { path: string; is_dir: boolean; size?: number; modified?: string; download_url?: string; children?: Node[] };

/** Late tree responses from another account/session must never enter local sync. */
export function workspaceArtifacts(root: Node | null, account: string, session: string): WorkspaceArtifact[] {
  if (!root || !account || !session) return [];
  if (root.is_dir) return (root.children || []).flatMap(node => workspaceArtifacts(node, account, session));
  if (!root.path.startsWith('generated/') || !root.download_url) return [];
  const url = normalizeWorkspaceFileUrl(root.download_url);
  const prefix = `/workspace-files/${encodeURIComponent(account)}/${encodeURIComponent(session)}/`;
  try {
    if (!decodeURIComponent(url).startsWith(decodeURIComponent(prefix))) return [];
  } catch { return []; }
  return [{ relativePath: root.path, url, size: root.size, modified: root.modified }];
}
