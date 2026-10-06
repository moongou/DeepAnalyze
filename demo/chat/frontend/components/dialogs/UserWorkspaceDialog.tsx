'use client';

import { useEffect, useRef, useState } from 'react';
import { FolderOpen, RefreshCw, Upload, Unplug } from 'lucide-react';
import { Dialog, DialogContent, DialogDescription, DialogHeader, DialogTitle } from '@/components/ui/dialog';
import { Button } from '@/components/ui/button';
import type { UserWorkspaceController } from '@/hooks/useUserWorkspace';
import type { UserWorkspaceEntry } from '@/lib/user-workspace';
import type { WorkspacePickerWindow } from '@/lib/user-workspace-filesystem';
import { errorMessage } from '@/lib/knowledge-api';

export function UserWorkspaceDialog({ open, onOpenChange, workspace, onImport }: {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  workspace: UserWorkspaceController;
  onImport: (entries: UserWorkspaceEntry[]) => Promise<void>;
}) {
  const inputRef = useRef<HTMLInputElement>(null);
  const [selected, setSelected] = useState<string[]>([]);
  const [uploading, setUploading] = useState(false);
  const [importError, setImportError] = useState('');
  const [importSuccess, setImportSuccess] = useState('');
  const generationRef = useRef(0);
  const canChoose = typeof window !== 'undefined' && window.isSecureContext && Boolean((window as WorkspacePickerWindow).showDirectoryPicker);
  useEffect(() => {
    generationRef.current += 1;
    setSelected([]); setImportError(''); setImportSuccess(''); setUploading(false);
  }, [workspace.entries]);

  const importSelected = async () => {
    const generation = generationRef.current;
    setUploading(true); setImportError(''); setImportSuccess('');
    try {
      await onImport(workspace.entries.filter(entry => selected.includes(entry.relativePath)));
      if (generation === generationRef.current) setImportSuccess('所选文件工作副本已导入当前会话，可以在消息中指定分析要求。');
    } catch (cause) { if (generation === generationRef.current) setImportError(errorMessage(cause)); }
    finally { if (generation === generationRef.current) setUploading(false); }
  };

  return <Dialog open={open} onOpenChange={onOpenChange}>
    <DialogContent className="sm:max-w-2xl max-h-[90vh] overflow-y-auto">
      <DialogHeader>
        <DialogTitle>本机工作空间</DialogTitle>
        <DialogDescription>选的都是浏览器所在电脑的目录。「设定工作空间」用于接收分析产出，也可取用其中的资料；「指定资料目录」只读取资料供分析，原文件不会被修改。仅勾选并导入的文件会上传工作副本。</DialogDescription>
      </DialogHeader>
      <div className="flex flex-wrap gap-2">
        <Button variant="outline" disabled={!canChoose || workspace.busy || uploading} onClick={() => void workspace.chooseDirectory()}><FolderOpen className="mr-2 h-4 w-4" />设定工作空间</Button>
        <Button variant="outline" disabled={workspace.busy || uploading} onClick={() => inputRef.current?.click()}>指定资料目录</Button>
        {workspace.writable && <Button variant="ghost" disabled={workspace.busy || uploading} onClick={() => void workspace.refresh()} title="重新读取工作空间目录"><RefreshCw className="mr-2 h-4 w-4" />刷新</Button>}
        {workspace.directoryName && <Button variant="ghost" disabled={uploading} onClick={workspace.disconnect}><Unplug className="mr-2 h-4 w-4" />断开</Button>}
        <input ref={inputRef} className="hidden" type="file" multiple aria-label="指定本机资料目录"
          {...{ webkitdirectory: '', directory: '' }} onChange={event => {
            workspace.selectDirectoryFiles(Array.from(event.target.files || [])); event.target.value = '';
          }} />
      </div>
      <div className="text-sm leading-6 text-muted-foreground">
        {workspace.writable ? <p>已连接：<strong className="text-foreground">{workspace.directoryName}</strong>。页面保持打开时，生成的报告、数据和图表自动保存到该目录的「DeepAnalyze输出 / 账户 / 会话 / 快照」下，分析停止推进后保存完整快照，保留原文件名与图表相对路径，内容变化保留新快照。</p>
          : <p>{workspace.directoryName ? `已选择：${workspace.directoryName}。` : ''}当前只读取资料、不写入产出。报告请通过左侧文件面板下载，或用「设定工作空间」启用本机自动写回。</p>}
        {!canChoose && <p>目录自动写回需要支持此功能的浏览器及 HTTPS（本机 localhost 也可）。内网 HTTP 下仍可选文件和下载。</p>}
        <p>刷新或关闭整个页面后需要重新选择目录。新增会话、清空聊天和断开均不会删除本机文件；系统保留服务端工作副本，以支持 Docker 内执行及报告预览。自动快照最多 1000 个产物、单文件 100 MB、合计 250 MB；超限或失败可手动下载。仅带 DeepAnalyze快照.json 完成标识的目录表示同步完整。</p>
      </div>
      {(workspace.error || importError) && <p role="alert" className="text-sm text-destructive">{workspace.error || importError}</p>}
      {importSuccess && <p role="status" className="text-sm text-green-700">{importSuccess}</p>}
      <div className="border-t pt-3">
        <div className="mb-2 flex items-center justify-between text-sm"><span>目录文件 · {workspace.entries.length} 项</span><span>已选 {selected.length} 项</span></div>
        {workspace.truncated && <p role="status" className="mb-2 text-sm text-amber-700">目录较大或层级较深，仅展示受限范围（最多 1000 个文件、12 层）。请选择更具体的子目录。</p>}
        <div className="h-56 overflow-auto rounded-md border p-2" aria-label="工作空间文件列表" aria-busy={workspace.busy}>
          {workspace.busy ? <p className="p-4 text-sm">正在读取目录…</p> : workspace.entries.length === 0 ? <p className="p-4 text-sm text-muted-foreground">请设定工作空间或指定资料目录。隐藏文件、配置及依赖目录、已有输出目录会跳过。</p>
            : workspace.entries.map(entry => <label key={entry.relativePath} className="flex cursor-pointer items-start gap-2 rounded px-2 py-1.5 text-sm hover:bg-muted">
              <input type="checkbox" className="mt-1 accent-primary" checked={selected.includes(entry.relativePath)} disabled={uploading}
                onChange={event => setSelected(values => event.target.checked ? [...values, entry.relativePath] : values.filter(value => value !== entry.relativePath))} />
              <span className="min-w-0 break-all">{entry.relativePath}<span className="ml-2 text-xs text-muted-foreground">{Math.ceil(entry.file.size / 1024)} KB</span></span>
            </label>)}
        </div>
        <Button className="mt-3" disabled={!selected.length || uploading || workspace.busy} onClick={() => void importSelected()}><Upload className="mr-2 h-4 w-4" />{uploading ? '正在导入…' : '导入所选文件到当前会话'}</Button>
      </div>
      {workspace.syncItems.length > 0 && <div className="border-t pt-3">
        <div className="flex items-center justify-between"><h3 className="text-sm font-medium">产物同步</h3><Button variant="ghost" size="sm" onClick={workspace.retrySync} disabled={!workspace.syncItems.some(item => item.status === 'error')}>重试失败项</Button></div>
        <ul className="max-h-36 space-y-2 overflow-auto text-xs" aria-live="polite">{workspace.syncItems.map(item => <li key={item.key} className="break-all">
          <span className={item.status === 'error' ? 'text-destructive' : 'text-muted-foreground'}>{({ pending: '排队中', saving: '正在保存', saved: '已保存', error: '保存失败' })[item.status]}</span> · {item.path}
          {item.message && <div className="text-muted-foreground">{item.message}</div>}
        </li>)}</ul>
      </div>}
    </DialogContent>
  </Dialog>;
}
