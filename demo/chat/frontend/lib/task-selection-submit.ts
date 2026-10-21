import type { TaskRequirement, TaskTreeNode } from './task-tree';

function copyRequirement(requirement: TaskRequirement): TaskRequirement {
  if (requirement.allow_empty !== undefined && typeof requirement.allow_empty !== 'boolean') throw new Error('Invalid empty-result acceptance');
  return { ...requirement, ...(requirement.columns ? { columns: [...requirement.columns] } : {}) };
}

export function buildTaskSelectionSubmission(
  nodes: TaskTreeNode[], selected: ReadonlySet<string>, language: string,
) {
  const selectNodes = (items: TaskTreeNode[]): TaskTreeNode[] => items.flatMap(node => {
    const children = selectNodes(node.children || []);
    if (!selected.has(node.id)) return children;
    return [{ ...node, children,
      ...(node.requirements ? { requirements: node.requirements.map(copyRequirement) } : {}) }];
  });
  const collect = (items: TaskTreeNode[], depth: number): string[] => items.flatMap(node => {
    const included = selected.has(node.id);
    const description = node.description.trim();
    const own = included ? [`${'  '.repeat(depth)}- [${node.id}] ${node.name}${description ? ` — ${description}` : ''}`] : [];
    return [...own, ...collect(node.children || [], included ? depth + 1 : depth)];
  });
  const intro = language === 'en'
    ? 'The user selected the following analysis tasks (execute strictly in this order and hierarchy; parent tasks are section groups; user-added tasks without subtasks must be decomposed into subtasks first):'
    : '用户选择了以下分析任务（请严格按以下顺序与层级执行，父任务为章节分组，用户添加的无子任务任务须先分解出子任务再执行）：';
  const continuation = language === 'en'
    ? 'Continue the original analysis goal, confirmed constraints, definitions and sources in this conversation. Execute this selection without asking for the same selection again.'
    : '继续本会话原始分析目标及已确认的筛选条件、业务口径和数据源；按本清单执行，不重复要求确认同一任务选择。';
  return {
    message: `${intro}\n${collect(nodes, 0).join('\n')}\n\n${continuation}`,
    options: { bypassSourceSelectionDialog: true, sourceSelectionConfirmed: true, taskPlan: { tasks: selectNodes(nodes) } },
  };
}
