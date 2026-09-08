"use client";
import { useState } from 'react';
import { ChevronDown, ChevronRight, Folder, BookOpen } from 'lucide-react';
import type { TacticNode } from '@/lib/tactics';

export function TacticTree({ nodes, selected, query, onSelect }: { nodes: TacticNode[]; selected: string; query: string; onSelect: (node: TacticNode) => void }) {
  const [collapsed, setCollapsed] = useState<string[]>([]);
  const matches = (node: TacticNode, seen: string[] = []): boolean => {
    if (seen.includes(node.id)) return false;
    if (`${node.title} ${node.content}`.toLocaleLowerCase().includes(query.toLocaleLowerCase())) return true;
    return nodes.filter(item => item.parent_id === node.id).some(item => matches(item, [...seen, node.id]));
  };
  function branch(parent: string | null, seen: string[] = []): React.ReactNode {
    return nodes.filter(node => node.parent_id === parent && !seen.includes(node.id) && matches(node)).map(node => {
      const expanded = Boolean(query) || !collapsed.includes(node.id);
      return <li key={node.id} className="list-none">
        <div className={`flex items-center rounded-md ${selected === node.id ? 'bg-emerald-50 text-emerald-900 dark:bg-emerald-950 dark:text-emerald-100' : 'hover:bg-muted'}`}>
          {node.kind === 'folder' ? <button type="button" className="p-1 focus-visible:ring-2" aria-label={`${expanded ? '折叠' : '展开'} ${node.title}`} aria-expanded={expanded} onClick={() => setCollapsed(old => old.includes(node.id) ? old.filter(id => id !== node.id) : [...old, node.id])}>{expanded ? <ChevronDown size={14} /> : <ChevronRight size={14} />}</button> : <span className="w-6" />}
          <button type="button" className="flex min-w-0 flex-1 items-center gap-2 py-2 pr-2 text-left text-sm focus-visible:ring-2" aria-pressed={selected === node.id} onClick={() => onSelect(node)}>{node.kind === 'folder' ? <Folder size={16} className="shrink-0" /> : <BookOpen size={16} className="shrink-0" />}<span className="break-words">{node.title}</span>{node.kind === 'tactic' && <span className="ml-auto shrink-0 text-xs text-muted-foreground">{node.status === 'published' ? '已发布' : '草稿'}</span>}</button>
        </div>
        {node.kind === 'folder' && expanded && <ul className="ml-3 border-l pl-2">{branch(node.id, [...seen, node.id])}</ul>}
      </li>;
    });
  }
  return <nav aria-label="战法目录"><ul>{branch(null)}</ul>{!nodes.length && <p className="py-6 text-sm text-muted-foreground">还没有战法。可以手动新建，也可以从报告中学习。</p>}</nav>;
}
