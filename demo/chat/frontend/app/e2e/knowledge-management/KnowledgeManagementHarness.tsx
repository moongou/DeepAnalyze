"use client";
import { useState } from 'react';
import { ConfirmedDictionaryPanel } from '@/components/dialogs/ConfirmedDictionaryPanel';
import { TacticsPanel } from '@/components/tactics/TacticsPanel';
export function KnowledgeManagementHarness() {
  const [mode, setMode] = useState('dictionary');
  const [user, setUser] = useState('rfg');
  return <main className="flex h-screen flex-col gap-3 p-4">
    <nav className="flex gap-3"><button onClick={() => setMode('dictionary')}>已确认数据字典</button><button onClick={() => setMode('tactics')}>战法生成</button><button onClick={() => { localStorage.setItem('deepanalyze.authToken', 'second-token'); setUser('second'); }}>切换测试账户</button></nav>
    <div className="min-h-0 flex-1">{mode === 'dictionary' ? <ConfirmedDictionaryPanel key={user} currentUser={user} /> : <TacticsPanel key={user} currentUser={user} />}</div>
  </main>;
}
