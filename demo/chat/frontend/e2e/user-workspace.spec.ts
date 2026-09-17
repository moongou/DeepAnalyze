import { expect, test } from '@playwright/test';
import { artifactCollectionKey, workspaceScope, scopedArtifactUrl, eligibleArtifact, filterDirectoryFiles, safeRelativePath, safeArtifactUrl } from '../lib/user-workspace';

test('workspace paths reject traversal, absolute paths and hidden inputs', () => {
  for (const value of ['../secret', '/etc/passwd', 'a/../b', 'a\\b', 'C:/x', 'a//b', 'a\0b']) {
    expect(() => safeRelativePath(value)).toThrow();
  }
  expect(safeRelativePath('资料/企业.csv')).toBe('资料/企业.csv');
  const files = ['root/资料/a.csv', 'root/.env', 'root/node_modules/a.csv', 'root/DeepAnalyze输出/report.pdf']
    .map(webkitRelativePath => ({ webkitRelativePath, name: webkitRelativePath.split('/').at(-1)! } as File));
  expect(filterDirectoryFiles(files).entries.map(entry => entry.relativePath)).toEqual(['资料/a.csv']);
});

test('only generated report and data artifacts may be synchronized', () => {
  expect(eligibleArtifact('generated/图表.png')).toBe(true);
  for (const path of ['raw.csv', 'generated/script.py', 'generated/../secrets.txt', 'generated/.env', 'inputs/a.pdf']) {
    expect(eligibleArtifact(path)).toBe(false);
  }
  expect(workspaceScope('rfg', 'session_1')).toEqual(['DeepAnalyze输出', 'rfg', 'session_1']);
});

test('authenticated downloads cannot be redirected to another origin', () => {
  expect(safeArtifactUrl('/workspace-files/rfg/session_1/generated/a.pdf', 'https://intranet'))
    .toBe('/workspace-files/rfg/session_1/generated/a.pdf');
  for (const path of ['https://outside/workspace-files/a.pdf', 'data:text/plain,a', '/api/configs', '/workspace-files/../api/private']) {
    expect(() => safeArtifactUrl(path, 'https://intranet')).toThrow();
  }
});

test('directory inventory is capped and reports truncation', () => {
  const files = Array.from({ length: 1001 }, (_, i) => ({ name: `${i}.txt`, webkitRelativePath: `root/${i}.txt` } as File));
  const result = filterDirectoryFiles(files);
  expect(result.entries).toHaveLength(1000);
  expect(result.truncated).toBe(true);
});

import { readDirectory, writeSnapshot, type WorkspaceDirectoryHandle, type WorkspaceFileHandle } from '../lib/user-workspace-filesystem';

function memoryDirectory(name = '本机', files = new Map<string, Blob>(), prefix = '', onCreate?: () => void): WorkspaceDirectoryHandle {
  const children = new Map<string, WorkspaceDirectoryHandle>();
  return {
    kind: 'directory', name,
    queryPermission: async () => 'granted',
    removeEntry: async filename => { files.delete(`${prefix}/${filename}`); },
    async *values() { for (const child of children.values()) yield child; },
    async getDirectoryHandle(child) {
      if (!children.has(child)) children.set(child, memoryDirectory(child, files, `${prefix}/${child}`, onCreate));
      return children.get(child)!;
    },
    async getFileHandle(filename, options) {
      const path = `${prefix}/${filename}`;
      if (!files.has(path) && !options?.create) throw new DOMException('missing', 'NotFoundError');
      if (!files.has(path)) { files.set(path, new Blob()); onCreate?.(); }
      return {
        kind: 'file', name: filename,
        getFile: async () => files.get(path) as File,
        createWritable: async () => {
          let pending: Blob;
          return { write: async data => { pending = data; }, close: async () => { files.set(path, pending); }, abort: async () => undefined };
        },
      } as WorkspaceFileHandle;
    },
  };
}
const report = (text: string) => [{ relativePath: 'generated/report.pdf', blob: new Blob([text]) }];

test('snapshot is idempotent and changed content receives a separate version', async () => {
  const files = new Map<string, Blob>();
  const directory = memoryDirectory('本机', files);
  const signal = new AbortController().signal;
  const first = await writeSnapshot(directory, 'rfg', 'session_a', report('first'), signal);
  expect(await writeSnapshot(directory, 'rfg', 'session_a', report('first'), signal)).toBe(first);
  expect(files.size).toBe(2);
  const second = await writeSnapshot(directory, 'rfg', 'session_a', report('second'), signal);
  expect(first).not.toBe(second);
  expect(files.size).toBe(4);
  expect([...files.keys()].filter(path => path.endsWith('DeepAnalyze快照.json'))).toHaveLength(2);
});

test('markdown and images preserve original names and relative directory structure', async () => {
  const files = new Map<string, Blob>();
  const directory = memoryDirectory('本机', files);
  const snapshot = await writeSnapshot(directory, 'rfg', 'session_a', [
    { relativePath: 'generated/报告.md', blob: new Blob(['![图](images/chart.png)']) },
    { relativePath: 'generated/images/chart.png', blob: new Blob(['image']) },
  ], new AbortController().signal);
  expect(await files.get(`/${snapshot}/generated/报告.md`)?.text()).toBe('![图](images/chart.png)');
  expect(await files.get(`/${snapshot}/generated/images/chart.png`)?.text()).toBe('image');
  expect(JSON.parse(await files.get(`/${snapshot}/DeepAnalyze快照.json`)!.text()).complete).toBe(true);
});

test('modified local snapshot is preserved instead of being overwritten', async () => {
  const files = new Map<string, Blob>();
  const directory = memoryDirectory('本机', files);
  const signal = new AbortController().signal;
  const snapshot = await writeSnapshot(directory, 'rfg', 'session_a', report('report'), signal);
  files.set(`/${snapshot}/generated/report.pdf`, new Blob(['user modified']));
  await expect(writeSnapshot(directory, 'rfg', 'session_a', report('report'), signal)).rejects.toThrow('本机修改');
  expect(await files.get(`/${snapshot}/generated/report.pdf`)!.text()).toBe('user modified');
});

test('account/session cancellation stops writes after asynchronous permission checks', async () => {
  const controller = new AbortController();
  const directory = memoryDirectory();
  let created = false;
  directory.queryPermission = async () => { controller.abort(); return 'granted'; };
  directory.getDirectoryHandle = async () => { created = true; return directory; };
  await expect(writeSnapshot(directory, 'rfg', 'session_a', report('a'), controller.signal)).rejects.toThrow();
  expect(created).toBe(false);
});

test('permission revocation gives an actionable error without writing', async () => {
  const directory = memoryDirectory();
  directory.queryPermission = async () => 'denied';
  await expect(writeSnapshot(directory, 'rfg', 'session_a', report('a'), new AbortController().signal)).rejects.toThrow('重新选择目录');
});

test('directory reader excludes hidden/dependency trees before reading contents', async () => {
  const directory = memoryDirectory();
  let hiddenRead = false;
  directory.values = async function* () {
    yield { kind: 'file', name: '.env', getFile: async () => { hiddenRead = true; return {} as File; } } as WorkspaceFileHandle;
    yield { kind: 'file', name: '公司.csv', getFile: async () => new File(['001'], '公司.csv') } as WorkspaceFileHandle;
  };
  const result = await readDirectory(directory, new AbortController().signal);
  expect(result.entries.map(entry => entry.relativePath)).toEqual(['公司.csv']);
  expect(hiddenRead).toBe(false);
});

test('cancelled creation cleans only its empty placeholder and never marks complete', async () => {
  const files = new Map<string, Blob>();
  const controller = new AbortController();
  const directory = memoryDirectory('root', files, '', () => controller.abort());
  await expect(writeSnapshot(directory, 'rfg', 'session_a', report('a'), controller.signal)).rejects.toThrow();
  expect(files.size).toBe(0);
});

test('collection key ignores ordering but detects same-size updated files', () => {
  const first = { relativePath: 'generated/a.pdf', url: '/workspace-files/u/s/generated/a.pdf', size: 12, modified: 1 };
  const second = { ...first, relativePath: 'generated/b.pdf' };
  expect(artifactCollectionKey([first, second])).toBe(artifactCollectionKey([second, first]));
  expect(artifactCollectionKey([first])).not.toBe(artifactCollectionKey([{ ...first, modified: 2 }]));
  expect(() => artifactCollectionKey([first, first])).toThrow('重复');
});

test('sync URL must belong to exact account/session/file scope', () => {
  expect(scopedArtifactUrl('/workspace-files/rfg/s/generated/%E5%9B%BE.png', 'https://host', 'rfg', 's', 'generated/图.png')).toContain('%E5%9B%BE');
  expect(() => scopedArtifactUrl('/workspace-files/other/s/generated/a.pdf', 'https://host', 'rfg', 's', 'generated/a.pdf')).toThrow('当前账户');
  expect(() => scopedArtifactUrl('/workspace-files/rfg/old/generated/a.pdf', 'https://host', 'rfg', 'new', 'generated/a.pdf')).toThrow('当前账户');
});
