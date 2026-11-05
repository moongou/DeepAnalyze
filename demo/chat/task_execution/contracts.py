"""Bounded task-plan contracts and immutable ledger helpers."""
from __future__ import annotations

from copy import deepcopy
from datetime import datetime, timezone
import re

MAX_TASKS = 200
MAX_REQUIREMENTS = 30
DOCUMENT_ARTIFACT_SUFFIXES = frozenset({'.md', '.markdown', '.pdf'})
STATUSES = frozenset({'pending', 'in_progress', 'awaiting_review', 'completed', 'blocked', 'skipped'})


class LedgerError(ValueError):
    """A task transition or evidence reference failed validation."""


def text(value, label, limit=8000, allow_empty=False):
    if not isinstance(value, str) or len(value) > limit or (not allow_empty and not value.strip()):
        raise LedgerError(f'{label}无效')
    return value.strip()


def identifier(value, label='编号'):
    value = text(value, label, 128)
    if not re.fullmatch(r'[\w@.+:-]+', value) or value in ('.', '..'):
        raise LedgerError(f'{label}无效')
    return value


def requirement(value, task_id, index):
    if isinstance(value, str):
        value = {'text': value}
    if not isinstance(value, dict):
        raise LedgerError('验收条件无效')
    kind = value.get('kind', 'execution')
    if kind not in ('execution', 'artifact', 'review'):
        raise LedgerError('验收类型无效')
    description = text(value.get('text', value.get('description')), '验收说明')
    columns = value.get('columns', [])
    if not isinstance(columns, (list, tuple)) or len(columns) > 256:
        raise LedgerError('验收字段无效')
    columns = [text(column, '验收字段', 256) for column in columns]
    suffix = value.get('artifact_suffix', '')
    if not isinstance(suffix, str) or (suffix and not re.fullmatch(r'\.[a-zA-Z0-9]{1,12}', suffix)):
        raise LedgerError('验收文件类型无效')
    minimum = value.get('min_rows', 0)
    if type(minimum) is not int or not 0 <= minimum <= 10_000_000:
        raise LedgerError('验收行数无效')
    allow_empty = value.get('allow_empty', False)
    if type(allow_empty) is not bool:
        raise LedgerError('空结果验收声明无效')
    check = value.get('review_check', value.get('review_type', ''))
    column = value.get('column', 'period_days' if check == 'equal_period_days' else '')
    if not isinstance(column, str) or len(column) > 256:
        raise LedgerError('审查字段无效')
    if kind == 'artifact' and not (suffix or columns):
        raise LedgerError('产物验收必须指定文件类型或字段')
    if kind == 'review':
        check = identifier(check, '审查规则')
    return {'id': identifier(str(value.get('id', f'{task_id}-r{index + 1}'))),
            'text': description, 'description': description, 'kind': kind,
            'artifact_suffix': suffix.lower(), 'columns': columns,
            **_row_count_metadata(kind, suffix, columns, minimum),
            'allow_empty': allow_empty, 'review_check': check, 'column': column}


def _row_count_metadata(kind, suffix, columns, minimum):
    if kind != 'artifact' or suffix.lower() not in DOCUMENT_ARTIFACT_SUFFIXES or columns or minimum != 1:
        return {'min_rows': minimum}
    return {'min_rows': 0, 'declared_min_rows': minimum,
            'normalization_note': '文档不使用表格行数；原 min_rows=1 声明已保留，'
                                  '按非空 Markdown 内容或有效 PDF 结构验收。'}


def flatten_plan(plan, *, parent_id=None, derived=False):
    items = plan.get('tasks') if isinstance(plan, dict) else plan
    if not isinstance(items, list) or not items:
        raise LedgerError('任务计划不能为空')

    def flatten(nodes, parent, depth):
        if not isinstance(nodes, list) or depth > 12:
            raise LedgerError('任务层级无效')
        groups = [parse_node(node, parent, depth) for node in nodes]
        return [item for group in groups for item in group]

    def parse_node(node, parent, depth):
        if not isinstance(node, dict):
            raise LedgerError('任务格式无效')
        task_id = identifier(str(node.get('id', '')), '任务编号')
        name = text(node.get('name', node.get('title')), '任务名称', 2000)
        description = text(node.get('description', ''), '任务说明', allow_empty=True)
        descendants = flatten(node.get('children', []), task_id, depth + 1)
        if descendants and node.get('requirements'):
            raise LedgerError('分组任务的独立验收条件必须拆成叶任务，不能放在父节点')
        values = node.get('requirements', [description or name])
        if not isinstance(values, list) or not 1 <= len(values) <= MAX_REQUIREMENTS:
            raise LedgerError('验收条件数量无效')
        requirements = [requirement(value, task_id, index) for index, value in enumerate(values)]
        if len({item['id'] for item in requirements}) != len(requirements):
            raise LedgerError('验收条件编号重复')
        current = {'id': task_id, 'name': name, 'description': description, 'parent_id': parent,
                   'child_ids': [item['id'] for item in descendants if item['parent_id'] == task_id],
                   'requirements': requirements, 'status': 'pending', 'reason': '',
                   'conclusions': [], 'derived': derived, 'acceptance_verified': False,
                   'acceptance_detailed': bool(node.get('requirements')) and not descendants}
        return [current, *descendants]

    tasks = flatten(items, parent_id, 0)
    if len(tasks) > MAX_TASKS or len({task['id'] for task in tasks}) != len(tasks):
        raise LedgerError('任务数量超限或编号重复')
    return tasks


def require_run(ledger, run_id):
    if ledger.get('active_run_id') != run_id or ledger.get('run_status') != 'active':
        raise LedgerError('运行已停止或已被新的运行替代')


def task_at(ledger, task_id):
    found = next((task for task in ledger['tasks'] if task['id'] == task_id), None)
    if found is None:
        raise LedgerError('任务不存在')
    if found['child_ids']:
        raise LedgerError('请推进具体子任务')
    return found


def leaves(ledger):
    return [task for task in ledger['tasks'] if not task['child_ids']]


def rollup(tasks):
    result = deepcopy(tasks)
    for index in range(len(result) - 1, -1, -1):
        task = result[index]
        if not task['child_ids']:
            continue
        children = [child for child in result if child['id'] in task['child_ids']]
        states = [child['status'] for child in children]
        status = next((value for value in ('in_progress', 'awaiting_review', 'blocked') if value in states), 'pending')
        if all(value == 'completed' for value in states):
            status = 'completed'
        elif all(value == 'skipped' for value in states):
            status = 'skipped'
        verified = status == 'completed' and all(child.get('acceptance_verified') is True for child in children)
        result = [({**item, 'status': status, 'acceptance_verified': verified}
                   if offset == index else item) for offset, item in enumerate(result)]
    return result


def changed(ledger, task_id=None, update=None, *, event, details=None, **extra):
    tasks = [{**task, **(update or {})} if task['id'] == task_id else task for task in ledger['tasks']]
    timestamp = datetime.now(timezone.utc).isoformat()
    return deepcopy({**ledger, **extra, 'tasks': rollup(tasks), 'revision': ledger['revision'] + 1,
                     'events': [*ledger['events'], {'kind': event, 'task_id': task_id,
                         'run_id': ledger['active_run_id'], 'at': timestamp, 'details': details or {}}]})
