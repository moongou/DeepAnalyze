'use client';

import { useEffect, useState } from 'react';
import { getStoredAuthToken } from '@/lib/auth';
import { formatCodeForDisplay } from '@/lib/code-display-format';

type FormatState = { source: string; scope: string; formatted: string; status: 'loading' | 'ready' | 'fallback' };

export function useFormattedCode(code: string, language: string, complete: boolean, scope: string) {
  const [result, setResult] = useState<FormatState | null>(null);
  const python = ['python', 'py', 'python3'].includes(language.toLowerCase());
  useEffect(() => {
    if (!python || !complete || !code.trim()) return;
    const controller = new AbortController();
    const token = getStoredAuthToken();
    setResult({ source: code, scope, formatted: code, status: 'loading' });
    const format = async () => {
      try {
        const result = await formatCodeForDisplay(code, scope, token, controller.signal);
        if (controller.signal.aborted || getStoredAuthToken() !== token) return;
        setResult({ source: code, scope, ...result });
      } catch {
        if (!controller.signal.aborted && getStoredAuthToken() === token) setResult({ source: code, scope, formatted: code, status: 'fallback' });
      }
    };
    void format();
    return () => controller.abort();
  }, [code, complete, python, scope]);
  return result?.source === code && result.scope === scope && complete ? result : null;
}
