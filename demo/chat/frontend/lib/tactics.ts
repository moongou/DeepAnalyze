export interface TacticNode {
  id: string; parent_id: string | null; kind: 'folder' | 'tactic'; title: string;
  status: 'draft' | 'published'; content: string; source_ids: string[];
  version: number; created_at: string; updated_at: string;
}
export interface TacticSource { id: string; filename: string; size: number; sha256: string; created_at: string }
export interface TacticJob {
  id: string; status: 'queued' | 'running' | 'completed' | 'failed' | 'interrupted';
  node_id?: string; error?: string; progress?: string;
}
export const TACTIC_TEMPLATE = `## 业务问题与目标

## 适用范围与不适用情形

## 数据要求与指标口径

## 分析步骤与推理链

## 正向验证与反证核查

## 合理解释与不确定性

## 关联延伸的角度与边界

## 输出要求与核查建议
`;

export function folderOptions(nodes: TacticNode[], excludedId: string) {
  const isDescendant = (node: TacticNode): boolean => {
    let current: TacticNode | undefined = node;
    const visited = new Set<string>();
    while (current && !visited.has(current.id)) {
      if (current.id === excludedId) return true;
      visited.add(current.id);
      current = nodes.find(item => item.id === current?.parent_id);
    }
    return false;
  };
  const labelFor = (node: TacticNode, seen: string[] = []): string => {
    if (seen.includes(node.id)) return node.title;
    const parent = nodes.find(item => item.id === node.parent_id);
    return parent ? `${labelFor(parent, [...seen, node.id])} / ${node.title}` : node.title;
  };
  return nodes.filter(node => node.kind === 'folder' && !isDescendant(node))
    .map(node => ({ id: node.id, label: labelFor(node) }));
}

export function toggleTacticSourceSelection(sourceIds: string[], sourceId: string, maxItems = 20) {
  if (sourceIds.includes(sourceId)) return sourceIds.filter((id) => id !== sourceId);
  return [...sourceIds, sourceId].filter((value, index, array) => array.indexOf(value) === index).slice(0, maxItems);
}

export function mergeTacticSourceSelection(sourceIds: string[], incomingIds: string[], maxItems = 20) {
  return [...sourceIds, ...incomingIds].filter((value, index, array) => array.indexOf(value) === index).slice(0, maxItems);
}

export function isActiveTacticJob(status: TacticJob['status']) {
  return status === 'queued' || status === 'running';
}


export function shouldOpenTacticsSettings(search: string, isLoggedIn: boolean) {
  return isLoggedIn && new URLSearchParams(search).get('settings') === 'tactics';
}
