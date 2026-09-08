/** Resolve recorded artifact locations without inventing a generated directory. */
export function normalizeWorkspaceFileUrl(
  rawUrl: string,
  fileBase = '/workspace-files',
  origin = 'http://localhost',
): string {
  const base = fileBase.replace(/\/+$/, '');
  const raw = String(rawUrl || '').trim();
  if (!raw) return base;
  const basePath = new URL(base || '/', origin).pathname.replace(/\/+$/, '');
  const absolute = /^(?:https?:)?\/\//i.test(raw);
  if (/^[a-z][a-z0-9+.-]*:/i.test(raw) && !absolute) return raw;
  const parsed = absolute ? new URL(raw, origin) : null;
  const path = parsed ? parsed.pathname : raw.replace(/^\.\//, '').split(/[?#]/, 1)[0];
  const suffix = parsed ? parsed.search + parsed.hash : raw.slice(raw.indexOf(path) + path.length);
  const rootedPath = `/${path.replace(/^\/+/, '')}`;
  const prefixes = [...new Set([basePath, '/workspace-files'])].filter(Boolean);
  const managedPrefix = prefixes.find(prefix => rootedPath === prefix || rootedPath.startsWith(`${prefix}/`));
  const legacyWorkspace = /^\/?workspace\//.test(path);
  const legacySession = /^\/?(?:[^/]+\/)?session_[^/]+\//.test(path);
  if (absolute && !managedPrefix && !legacyWorkspace && !legacySession) return raw;
  const relative = managedPrefix ? rootedPath.slice(managedPrefix.length) : path;
  const workspaceRelative = relative.replace(/^\/+/, '').replace(/^workspace\//, '');
  return `${base}/${workspaceRelative}${suffix}`;
}

/** Fetch local artifacts directly; only external HTTP files need the proxy. */
export function workspaceFetchUrl(target: string, origin: string, backendBase: string): string {
  const parsed = new URL(target, origin);
  if (!['http:', 'https:'].includes(parsed.protocol)) {
    throw new Error('不支持的文件链接协议');
  }
  if (parsed.origin === new URL(origin).origin) {
    return parsed.pathname + parsed.search + parsed.hash;
  }
  return `${backendBase.replace(/\/+$/, '')}/proxy?url=${encodeURIComponent(parsed.href)}`;
}
