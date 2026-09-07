'use client';

import { useEffect, useState } from 'react';
import { officePreviewUrl, fetchOfficePreview } from '@/lib/office-preview';

type Props = { title: string; downloadUrl: string; sessionId: string; authorization: string };
type Preview = { url: string; error: string; loading: boolean };

/** Local conversion only. Closing or switching revokes the private preview and cancels its request. */
export function OfficeFilePreview({ title, downloadUrl, sessionId, authorization }: Props) {
  const [preview, setPreview] = useState<Preview>({ url: '', error: '', loading: true });
  const [attempt, setAttempt] = useState(0);
  useEffect(() => {
    const controller = new AbortController();
    let current = true;
    let objectUrl = '';
    const timeout = window.setTimeout(() => controller.abort(), 360000);
    setPreview({ url: '', error: '', loading: true });
    const load = async () => {
      try {
        const blob = await fetchOfficePreview(officePreviewUrl(downloadUrl, sessionId), authorization, controller.signal);
        if (!current) return;
        objectUrl = URL.createObjectURL(blob);
        setPreview({ url: objectUrl, error: '', loading: false });
      } catch (error) {
        if (!current) return;
        setPreview({ url: '', error: controller.signal.aborted ? '预览转换等待超时，请稍后重试或下载原文件。' : error instanceof Error ? error.message : '文档预览失败，请下载原文件。', loading: false });
      } finally {
        window.clearTimeout(timeout);
      }
    };
    void load();
    return () => {
      current = false;
      window.clearTimeout(timeout);
      controller.abort();
      if (objectUrl) URL.revokeObjectURL(objectUrl);
    };
  }, [downloadUrl, sessionId, authorization, attempt]);
  const spreadsheet = /\.(xlsx?|ods)$/i.test(title);
  return (
    <section className="flex h-full min-h-0 flex-col" aria-label="Office 文档预览">
      <div className="flex flex-wrap items-center justify-between gap-2 border-b px-4 py-2 text-xs text-gray-600 dark:text-gray-300">
        <span>{spreadsheet ? '表格打印视图；完整工作表、公式及筛选请下载原文件查看。' : '本地转换预览，保留文档与幻灯片版式。'}</span>
        <a href={downloadUrl} download={title} className="shrink-0 underline focus-visible:ring-2">下载原文件</a>
      </div>
      {preview.loading ? <div role="status" className="flex flex-1 items-center justify-center p-6 text-sm">正在本地生成预览，首次转换可能需要约 1 分钟…</div>
        : preview.error ? <div role="alert" className="flex flex-1 flex-col items-center justify-center gap-3 p-6 text-sm"><p>{preview.error}</p><button type="button" className="rounded border px-3 py-2 hover:bg-gray-100 focus-visible:ring-2 dark:hover:bg-gray-800" onClick={() => setAttempt(value => value + 1)}>重试预览</button></div>
        : <iframe src={preview.url} title={`${title} 文档预览`} className="min-h-0 w-full flex-1 border-0" />}
    </section>
  );
}
