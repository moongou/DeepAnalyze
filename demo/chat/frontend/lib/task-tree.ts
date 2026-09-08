export interface TaskTreeNode {
  id: string;
  name: string;
  description: string;
  children?: TaskTreeNode[];
}

function normalizeNodes(value: unknown, ids: Set<string>, depth = 0): TaskTreeNode[] {
  if (!Array.isArray(value) || depth > 12) throw new Error('Invalid children');
  return value.map((item) => {
    if (!item || typeof item !== 'object' || ids.size >= 200) throw new Error('Invalid node');
    const name = item.name ?? item.title;
    const id = String(item.id ?? `task-${ids.size + 1}`);
    if (typeof name !== 'string' || !name.trim() || !id || ids.has(id)) throw new Error('Invalid name/id');
    ids.add(id);
    const description = item.description ?? '';
    if (typeof description !== 'string') throw new Error('Invalid description');
    return { id, name, description, children: normalizeNodes(item.children ?? [], ids, depth + 1) };
  });
}

function jsonEnd(text: string, start: number): number {
  let depth = 0;
  let quoted = false;
  let escaped = false;
  for (let i = start; i < text.length; i++) {
    const char = text[i];
    if (quoted) {
      if (escaped) escaped = false;
      else if (char === '\\') escaped = true;
      else if (char === '"') quoted = false;
    } else if (char === '"') quoted = true;
    else if (char === '{' || char === '[') depth++;
    else if ((char === '}' || char === ']') && --depth === 0) return i + 1;
  }
  return -1;
}

/** Collect all node ids in the tree (depth-first), used for default select-all. */
export function collectTaskIds(nodes: TaskTreeNode[]): Set<string> {
  const ids = new Set<string>();
  const walk = (list: TaskTreeNode[]) =>
    list.forEach((n) => {
      ids.add(n.id);
      if (n.children) walk(n.children);
    });
  walk(nodes);
  return ids;
}

/** Swap a node with its previous/next sibling (same level only; returns original tree at boundary). */
export function moveTaskInTree(
  nodes: TaskTreeNode[],
  taskId: string,
  direction: "up" | "down"
): TaskTreeNode[] {
  const index = nodes.findIndex((n) => n.id === taskId);
  if (index >= 0) {
    const target = index + (direction === "up" ? -1 : 1);
    if (target < 0 || target >= nodes.length) return nodes;
    const next = [...nodes];
    const [item] = next.splice(index, 1);
    next.splice(target, 0, item);
    return next;
  }
  return nodes.map((n) =>
    n.children?.length ? { ...n, children: moveTaskInTree(n.children, taskId, direction) } : n
  );
}

/** Lift a node out of its parent into the parent's sibling level, right after the parent. */
export function promoteTaskInTree(nodes: TaskTreeNode[], taskId: string): TaskTreeNode[] {
  const next: TaskTreeNode[] = [];
  for (const node of nodes) {
    const childIndex = node.children?.findIndex((c) => c.id === taskId) ?? -1;
    if (childIndex >= 0 && node.children) {
      const child = node.children[childIndex];
      next.push({ ...node, children: node.children.filter((_, i) => i !== childIndex) });
      next.push(child);
    } else {
      next.push(
        node.children?.length
          ? { ...node, children: promoteTaskInTree(node.children, taskId) }
          : node
      );
    }
  }
  return next;
}

/** Demote a node into the children of its previous sibling (appended at the end). */
export function demoteTaskInTree(nodes: TaskTreeNode[], taskId: string): TaskTreeNode[] {
  const index = nodes.findIndex((n) => n.id === taskId);
  if (index > 0) {
    const prev = nodes[index - 1];
    const node = nodes[index];
    const mergedPrev: TaskTreeNode = { ...prev, children: [...(prev.children ?? []), node] };
    return [...nodes.slice(0, index - 1), mergedPrev, ...nodes.slice(index + 1)];
  }
  return nodes.map((n) =>
    n.children?.length ? { ...n, children: demoteTaskInTree(n.children, taskId) } : n
  );
}

/** Validate the complete tree, never recover a fragment of a malformed tree. */
export function parseTaskTreeContent(raw: string): { tasks: TaskTreeNode[] } | null {
  if (!raw || raw.length > 100_000) return null;
  const text = raw.trim();
  const start = text.search(/[\[{]/);
  if (start < 0) return null;
  const end = jsonEnd(text, start);
  if (end < 0) return null;
  try {
    const parsed = JSON.parse(text.slice(start, end));
    const tasks = normalizeNodes(Array.isArray(parsed) ? parsed : parsed.tasks, new Set());
    return tasks.length ? { tasks } : null;
  } catch { return null; }
}
