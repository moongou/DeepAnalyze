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
