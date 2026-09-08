"use client";
import { useEffect, useState } from 'react';
import { Dialog, DialogContent, DialogHeader, DialogTitle, DialogDescription } from '@/components/ui/dialog';
import { Button } from '@/components/ui/button';
import { downloadKnowledge, errorMessage, knowledgeResponse } from '@/lib/knowledge-api';
import type { TacticSource } from '@/lib/tactics';
import { parseExtractedTextPreview, type ExtractedTextPreview } from '@/lib/tactic-source-preview';

export function TacticSourcePreview({ source, onClose }: { source: TacticSource; onClose: () => void }) {
  const [url, setUrl] = useState('');
  const [textPreview, setTextPreview] = useState<ExtractedTextPreview | null>(null);
  const [error, setError] = useState('');
  const [revision, setRevision] = useState(0);
  useEffect(() => {
    const controller = new AbortController();
    let objectUrl = '';
    let timer: ReturnType<typeof setTimeout>;
    const started = Date.now();
    setUrl(''); setTextPreview(null); setError('');
    async function poll() {
      try {
        const response = await knowledgeResponse(`/v1/tactics/sources/${encodeURIComponent(source.id)}/preview`, { signal: controller.signal });
        if (response.status === 202) {
          if (Date.now() - started > 360_000) throw new Error('预览转换耗时较长，请稍后重试或下载原文。');
          timer = setTimeout(poll, 2000); return;
        }
        const contentType = response.headers.get('Content-Type')?.split(';')[0].trim().toLowerCase();
        if (contentType === 'application/json') {
          const preview = parseExtractedTextPreview(await response.json());
          if (!controller.signal.aborted) setTextPreview(preview);
          return;
        }
        if (contentType !== 'application/pdf') throw new Error('来源预览格式不受支持，请下载原文查看。');
        const blob = await response.blob();
        if (controller.signal.aborted) return;
        objectUrl = URL.createObjectURL(blob); setUrl(objectUrl);
      } catch (err) { if (!controller.signal.aborted) setError(errorMessage(err)); }
    }
    void poll();
    return () => { controller.abort(); clearTimeout(timer); if (objectUrl) URL.revokeObjectURL(objectUrl); };
  }, [source.id, revision]);
  return <Dialog open onOpenChange={open => { if (!open) onClose(); }}><DialogContent className="h-[85vh] max-w-5xl flex flex-col">
    <DialogHeader><DialogTitle>{source.filename}</DialogTitle><DialogDescription>学习来源 · 内网本地预览</DialogDescription></DialogHeader>
    <div className="flex gap-2"><Button size="sm" variant="outline" onClick={() => downloadKnowledge(`/v1/tactics/sources/${encodeURIComponent(source.id)}/file`, source.filename).catch(err => setError(errorMessage(err)))}>下载来源原文</Button>{error && <Button size="sm" variant="outline" onClick={() => setRevision(value => value + 1)}>重试预览</Button>}</div>
    {error ? <p role="alert" className="text-sm text-red-600">{error}</p> : textPreview ? <section aria-label="提取正文预览" className="flex min-h-0 flex-1 flex-col gap-3">
      <div className="space-y-1 text-sm text-muted-foreground"><p>提取正文预览，不代表原始版式。</p><p>{textPreview.coverage}</p></div>
      <div className="min-h-0 flex-1 overflow-auto rounded-md border p-4">
        {textPreview.segments.length ? textPreview.segments.map((segment, index) => <section key={`${index}-${segment.anchor}`} className="mb-4 border-b pb-4 last:mb-0 last:border-0">
          <h3 className="mb-2 text-xs font-medium text-muted-foreground">{segment.anchor}</h3>
          <pre className="whitespace-pre-wrap break-words font-sans text-sm leading-6">{segment.text}</pre>
        </section>) : <p className="text-sm text-muted-foreground">未提取到可读正文。请提供文字版，或下载原文核对。</p>}
      </div>
    </section> : url ? <iframe title={`${source.filename} 来源预览`} src={url} className="min-h-0 flex-1 w-full rounded border" /> : <p role="status">正在本地转换来源预览…</p>}
  </DialogContent></Dialog>;
}
