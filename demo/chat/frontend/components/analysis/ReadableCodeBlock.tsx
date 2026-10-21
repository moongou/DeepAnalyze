'use client';

import { memo, useState } from 'react';
import { Prism as SyntaxHighlighter } from 'react-syntax-highlighter';
import { oneDark, oneLight } from 'react-syntax-highlighter/dist/esm/styles/prism';
import { Check, ChevronDown, ChevronRight, Copy, Edit, WrapText } from 'lucide-react';
import { Button } from '@/components/ui/button';
import { useToast } from '@/hooks/use-toast';
import { useFormattedCode } from '@/hooks/useFormattedCode';

export type ReadableCodeBlockProps = {
  language: string; code: string; isDarkMode: boolean; onEdit: (code: string) => void;
  showHeader?: boolean; complete?: boolean; scope?: string;
};

function CodeLines({ code, wrap }: { code: string; wrap: boolean }) {
  return <pre className="m-0 overflow-x-auto p-3 font-mono text-sm leading-6" style={{ whiteSpace: wrap ? 'pre-wrap' : 'pre' }}>
    {code.split('\n').map((line, index) => <span key={index} className="flex">
      <span aria-hidden="true" className="mr-4 min-w-8 select-none text-right text-muted-foreground">{index + 1}</span>
      <span className="min-w-0 flex-1" style={{ overflowWrap: wrap ? 'anywhere' : 'normal' }}>{line || '\u200b'}</span>
    </span>)}
  </pre>;
}

export const ReadableCodeBlock = memo(function ReadableCodeBlock({
  language, code, isDarkMode, onEdit, showHeader = true, complete = true, scope = '',
}: ReadableCodeBlockProps) {
  const { toast } = useToast();
  const formatted = useFormattedCode(code, language, complete, scope);
  const [view, setView] = useState<'formatted' | 'original'>('formatted');
  const [wrap, setWrap] = useState(true);
  const [collapsed, setCollapsed] = useState(false);
  const [copied, setCopied] = useState(false);
  const python = ['python', 'py', 'python3'].includes(language.toLowerCase());
  const displayed = view === 'formatted' && formatted?.status === 'ready' ? formatted.formatted : code;
  const large = displayed.length > 8_000;
  const copy = async () => {
    try { await navigator.clipboard.writeText(displayed); setCopied(true); toast({ description: '已复制当前代码视图' }); }
    catch { toast({ description: '复制失败，请检查剪贴板权限', variant: 'destructive' }); }
  };
  return <div data-testid="readable-code" className="code-block my-3 min-w-0 overflow-hidden rounded-lg border border-border">
    {(showHeader || python) && <div className="flex flex-wrap items-center justify-between gap-2 border-b border-border bg-muted/40 px-3 py-2 text-xs">
      <div className="flex flex-wrap items-center gap-2">
        <Button aria-label={collapsed ? '展开代码' : '折叠代码'} title={collapsed ? '展开代码' : '折叠代码'} variant="ghost" size="sm" className="h-7 w-7 p-0" onClick={() => setCollapsed(!collapsed)}>
          {collapsed ? <ChevronRight className="h-4 w-4" /> : <ChevronDown className="h-4 w-4" />}
        </Button><span className="font-mono">{language || 'text'}</span>
        {python && <div role="group" aria-label="代码视图" className="flex rounded border border-border">
          <Button size="sm" variant="ghost" className="h-7 px-2 text-xs" aria-pressed={view === 'formatted'} disabled={!complete} onClick={() => { setView('formatted'); setCopied(false); }}>排版</Button>
          <Button size="sm" variant="ghost" className="h-7 px-2 text-xs" aria-pressed={view === 'original'} onClick={() => { setView('original'); setCopied(false); }}>原文</Button>
        </div>}
      </div>
      <div className="flex items-center gap-1">
        <Button title="自动换行" aria-label="自动换行" aria-pressed={wrap} size="sm" variant="ghost" className="h-7 w-7 p-0" onClick={() => setWrap(!wrap)}><WrapText className="h-4 w-4" /></Button>
        <Button title="复制当前视图" aria-label="复制当前视图" size="sm" variant="ghost" className="h-7 w-7 p-0" onClick={() => void copy()}>{copied ? <Check className="h-4 w-4" /> : <Copy className="h-4 w-4" />}</Button>
        <Button title="编辑原文；运行与报错行号以原文为准" aria-label="编辑原文" size="sm" variant="ghost" className="h-7 w-7 p-0" onClick={() => onEdit(code)}><Edit className="h-4 w-4" /></Button>
      </div>
      {python && <p role="status" className="basis-full text-muted-foreground">{!complete ? '生成中，显示原文' : formatted?.status === 'loading' ? '整理排版中…' : formatted?.status === 'fallback' ? '排版暂不可用，显示原文' : '排版仅用于阅读；编辑、运行及报错行号以原文为准。'}</p>}
    </div>}
    {!collapsed && <div data-testid="code-content" className="min-w-0 overflow-x-auto">
      {large || !complete ? <CodeLines code={displayed} wrap={wrap} /> : <SyntaxHighlighter language={language || 'text'} style={isDarkMode ? oneDark : oneLight}
        showLineNumbers wrapLongLines={wrap} lineNumberStyle={{ minWidth: '2.5em', paddingRight: '1em', userSelect: 'none', opacity: 0.6 }}
        customStyle={{ margin: 0, padding: '12px', background: 'transparent', fontSize: '14px', lineHeight: '24px', whiteSpace: wrap ? 'pre-wrap' : 'pre' }}
        codeTagProps={{ style: { fontFamily: 'var(--font-mono)', fontSize: '14px', lineHeight: '24px', whiteSpace: wrap ? 'pre-wrap' : 'pre', overflowWrap: wrap ? 'anywhere' : 'normal' } }}>
        {displayed}
      </SyntaxHighlighter>}
    </div>}
  </div>;
});
