"""Immutable execution ledger with explicit evidence-based acceptance."""
from __future__ import annotations

from copy import deepcopy

from .artifacts import strong_artifact, valid_artifact
from .contracts import (LedgerError, MAX_TASKS, changed, flatten_plan, identifier,
                        leaves, require_run, task_at, text)

MAX_TASK_DEPTH = 12


def create_ledger(plan, run_id):
    return {'schema_version': 1, 'tracking': 'tracked', 'active_run_id': identifier(run_id, '运行编号'),
            'run_status': 'active', 'revision': 0, 'original_plan': deepcopy(plan),
            'tasks': flatten_plan(plan), 'evidence': [], 'events': [], 'run_history': [run_id]}


def start_task(ledger, task_id, *, run_id):
    require_run(ledger, run_id)
    task = task_at(ledger, task_id)
    if task['status'] == 'completed':
        raise LedgerError('已完成任务不能重复开始')
    if any(item['status'] == 'in_progress' and item['id'] != task_id for item in leaves(ledger)):
        raise LedgerError('已有进行中的任务')
    ordered = leaves(ledger)
    previous = ordered[:next(index for index, item in enumerate(ordered) if item['id'] == task_id)]
    if any(item['status'] not in ('completed', 'blocked', 'skipped') for item in previous):
        raise LedgerError('前序任务尚未完成验收或说明受阻原因')
    return changed(ledger, task_id, {'status': 'in_progress', 'reason': ''}, event='task_started')


def record_execution(ledger, task_id, *, run_id, round_index, block_index,
                     language, success, artifacts=(), summary='', error=''):
    require_run(ledger, run_id)
    task = task_at(ledger, task_id)
    if task['status'] not in ('in_progress', 'awaiting_review'):
        raise LedgerError('任务尚未开始，不能登记执行证据')
    if type(success) is not bool or any(type(value) is not int or value < 0 for value in (round_index, block_index)):
        raise LedgerError('执行结果无效')
    if not isinstance(artifacts, (list, tuple)) or len(artifacts) > 100:
        raise LedgerError('产物数量无效')
    if any(not valid_artifact(item, {}) for item in artifacts):
        raise LedgerError('产物未通过服务端检查')
    evidence = {'id': f'e{len(ledger["evidence"]) + 1}', 'kind': 'execution',
                'task_id': task_id, 'run_id': run_id, 'round_index': round_index,
                'block_index': block_index, 'language': text(language, '执行语言', 32),
                'success': success, 'artifacts': deepcopy(list(artifacts)),
                'summary': text(summary, '执行摘要', 20000, True),
                'error': text(error, '执行错误', 20000, True)}
    return changed(ledger, task_id, {'status': 'awaiting_review' if success else 'in_progress'},
                   event='execution_recorded', details={'evidence_id': evidence['id'], 'success': success},
                   evidence=[*ledger['evidence'], evidence])


def record_review(ledger, task_id, *, run_id, check, passed, evidence_ids, summary, details=None):
    """Only trusted server checks call this; model progress does not accept reviews."""
    require_run(ledger, run_id)
    task_at(ledger, task_id)
    if type(passed) is not bool:
        raise LedgerError('审查结果无效')
    referenced = _successful_evidence(ledger, task_id, evidence_ids)
    evidence = {'id': f'e{len(ledger["evidence"]) + 1}', 'kind': 'review',
                'task_id': task_id, 'run_id': run_id, 'check': identifier(check, '审查规则'),
                'success': passed, 'evidence_ids': [item['id'] for item in referenced],
                'summary': text(summary, '审查说明', 20000), 'details': deepcopy(details or {})}
    return changed(ledger, event='review_recorded', details={'evidence_id': evidence['id']},
                   evidence=[*ledger['evidence'], evidence])


def _successful_evidence(ledger, task_id, evidence_ids):
    if not isinstance(evidence_ids, (list, tuple)) or not evidence_ids:
        raise LedgerError('验收需要成功证据')
    evidence = [item for item in ledger['evidence'] if item['id'] in evidence_ids]
    if (len(evidence) != len(set(evidence_ids)) or any(
            item['task_id'] != task_id or not item['success'] or item.get('stale') for item in evidence)):
        raise LedgerError('验收引用了缺失、失败或其他任务的证据，必须提供成功证据')
    return evidence


def _requirement_passes(requirement, evidence):
    if requirement['kind'] == 'execution':
        return any(item['kind'] == 'execution' for item in evidence)
    if requirement['kind'] == 'artifact':
        return any(valid_artifact(artifact, requirement) for item in evidence
                   if item['kind'] == 'execution' for artifact in item.get('artifacts', []))
    return any(item['kind'] == 'review' and item['check'] == requirement['review_check']
               and (not requirement.get('column') or item.get('details', {}).get('column') == requirement['column'])
               for item in evidence)


def _requirement_verified(requirement, evidence):
    if requirement['kind'] == 'execution':
        return False
    if requirement['kind'] == 'artifact':
        return any(strong_artifact(artifact, requirement) for item in evidence
                   if item['kind'] == 'execution' for artifact in item.get('artifacts', []))
    return _requirement_passes(requirement, evidence)


def complete_task(ledger, task_id, requirement_results, *, run_id):
    require_run(ledger, run_id)
    task = task_at(ledger, task_id)
    if task['status'] not in ('in_progress', 'awaiting_review'):
        raise LedgerError('任务尚未开始或已经结束')
    if not isinstance(requirement_results, list) or len(requirement_results) != len(task['requirements']):
        raise LedgerError('验收条件尚未全部提供结果')
    results = {item.get('requirement_id'): item for item in requirement_results if isinstance(item, dict)}
    if set(results) != {item['id'] for item in task['requirements']}:
        raise LedgerError('验收条件缺失或重复')
    checks = []
    for requirement in task['requirements']:
        result = results[requirement['id']]
        text(result.get('conclusion'), '验收结论', 20000)
        evidence = _successful_evidence(ledger, task_id, result.get('evidence_ids'))
        if not _requirement_passes(requirement, evidence):
            raise LedgerError(f'验收未通过：{requirement["text"]}')
        checks = [*checks, _requirement_verified(requirement, evidence)]
    return changed(ledger, task_id, {'status': 'completed', 'reason': '',
                   'acceptance_verified': task.get('acceptance_detailed') is True and all(checks),
                   'conclusions': deepcopy(requirement_results)}, event='task_completed')


def reopen_task(ledger, task_id, *, reason, run_id):
    """Invalidate completed acceptance before correcting the original task's results."""
    require_run(ledger, run_id)
    task = task_at(ledger, task_id)
    if task['status'] != 'completed':
        raise LedgerError('仅已完成的叶任务可以重新验收')
    reason = text(reason, '重新验收原因')
    ordered = leaves(ledger)
    if any(item['status'] in ('in_progress', 'awaiting_review') for item in ordered):
        raise LedgerError('请先完成当前进行中或待验收任务，再重开已完成任务')
    previous = ordered[:next(index for index, item in enumerate(ordered) if item['id'] == task_id)]
    if any(item['status'] not in ('completed', 'blocked', 'skipped') for item in previous):
        raise LedgerError('前序任务尚未完成验收或说明受阻原因，不能重开后序任务')
    identifiers = [item['id'] for item in ledger['evidence'] if item['task_id'] == task_id]
    evidence = [{**item, 'stale': True} if item['task_id'] == task_id else item
                for item in ledger['evidence']]
    return changed(ledger, task_id, {
        'status': 'awaiting_review', 'acceptance_verified': False, 'reason': reason,
    }, event='task_reopened', evidence=evidence, details={
        'reason': reason, 'invalidated_evidence_ids': identifiers,
        'previous_conclusions': task['conclusions'],
        'previous_acceptance_verified': task.get('acceptance_verified', False),
    })


def set_task_status(ledger, task_id, status, reason, *, run_id):
    require_run(ledger, run_id)
    task = task_at(ledger, task_id)
    if status not in ('blocked', 'skipped') or task['status'] == 'completed':
        raise LedgerError('任务状态变更无效')
    reason = text(reason, '受阻或跳过原因')
    return changed(ledger, task_id, {'status': status, 'reason': reason}, event='task_' + status)


def add_derived_task(ledger, task, *, parent_id=None, reason, run_id):
    require_run(ledger, run_id)
    reason = text(reason, '衍生任务原因')
    parent = next((item for item in ledger['tasks'] if item['id'] == parent_id), None)
    if parent_id and (not parent or not parent['child_ids']):
        raise LedgerError('衍生任务父节点无效')
    added = flatten_plan([task], parent_id=parent_id, derived=True)
    if len(ledger['tasks']) + len(added) > MAX_TASKS or {item['id'] for item in added} & {item['id'] for item in ledger['tasks']}:
        raise LedgerError('衍生任务超限或编号重复')
    tasks = [{**item, 'child_ids': [*item['child_ids'], added[0]['id']]}
             if item['id'] == parent_id else item for item in ledger['tasks']]
    parent_index = next((index for index, item in enumerate(tasks) if item['id'] == parent_id), len(tasks) - 1)
    insertion = next((index for index in range(parent_index + 1, len(tasks))
                      if parent_id and not _is_descendant(tasks, tasks[index], parent_id)), len(tasks))
    return changed({**ledger, 'tasks': [*tasks[:insertion], *added, *tasks[insertion:]]},
                   event='task_derived', details={'reason': reason})


def expand_task(ledger, task_id, children, *, reason, run_id):
    """Refine an untouched weak leaf without replacing its original objective."""
    require_run(ledger, run_id)
    reason = text(reason, '任务细化原因')
    parent = task_at(ledger, task_id)
    if parent['status'] != 'pending':
        raise LedgerError('只有待开始的未细化任务可以展开')
    if parent.get('acceptance_detailed') is not False:
        raise LedgerError('已有明确验收条件的任务不能通过展开替换')
    if parent.get('conclusions') or any(item['task_id'] == task_id for item in ledger['evidence']):
        raise LedgerError('已有证据或结论的任务不能展开')
    if not isinstance(children, list):
        raise LedgerError('细化子任务必须是列表')
    added = flatten_plan(children, parent_id=task_id, derived=True)
    existing_ids = {item['id'] for item in ledger['tasks']}
    if len(ledger['tasks']) + len(added) > MAX_TASKS or existing_ids & {item['id'] for item in added}:
        raise LedgerError('细化任务数量超限或编号重复')
    _validate_expansion(ledger['tasks'], added)
    child_ids = [item['id'] for item in added if item['parent_id'] == task_id]
    tasks = [{**item, 'child_ids': child_ids} if item['id'] == task_id else item
             for item in ledger['tasks']]
    insertion = next(index for index, item in enumerate(tasks) if item['id'] == task_id) + 1
    return changed({**ledger, 'tasks': [*tasks[:insertion], *added, *tasks[insertion:]]},
                   task_id, event='task_expanded', details={'reason': reason, 'child_ids': child_ids})


def _validate_expansion(existing, added):
    by_id = {item['id']: item for item in [*existing, *added]}
    for task in added:
        depth, ancestor = 1, task['parent_id']
        while ancestor:
            depth, ancestor = depth + 1, by_id[ancestor]['parent_id']
        if depth > MAX_TASK_DEPTH:
            raise LedgerError('细化后的任务层级超限')
        if not task['child_ids'] and (task.get('acceptance_detailed') is not True
                or not all(_strong_requirement(item) for item in task['requirements'])):
            raise LedgerError('细化叶任务必须明确服务端支持的强验收条件')


def _strong_requirement(requirement):
    if requirement['kind'] == 'review':
        column = requirement['column']
        return (requirement['review_check'] == 'equal_period_days'
                and bool(column) and column == column.strip())
    if requirement['kind'] != 'artifact':
        return False
    suffix, columns = requirement['artifact_suffix'], requirement['columns']
    if suffix in ('.md', '.markdown', '.pdf'):
        return not columns and requirement['min_rows'] == 0
    return (suffix in ('', '.csv', '.parquet') and bool(columns)
            and (requirement['min_rows'] >= 1 or requirement['allow_empty'] is True))


def _is_descendant(tasks, task, parent_id):
    by_id = {item['id']: item for item in tasks}
    ancestor = task['parent_id']
    while ancestor:
        if ancestor == parent_id:
            return True
        ancestor = by_id[ancestor]['parent_id']
    return False


def cancel_ledger(ledger, reason, *, run_id):
    require_run(ledger, run_id)
    reason = text(reason, '停止原因')
    tasks = [{**task, 'status': 'blocked', 'reason': reason, 'interrupted': True}
             if not task['child_ids'] and task['status'] in ('in_progress', 'awaiting_review') else task
             for task in ledger['tasks']]
    return changed({**ledger, 'tasks': tasks}, event='run_cancelled', details={'reason': reason}, run_status='cancelled')


def resume_ledger(ledger, new_run_id):
    new_run_id = identifier(new_run_id, '运行编号')
    if new_run_id in ledger['run_history']:
        raise LedgerError('恢复必须使用新的运行编号')
    tasks = [{**task, 'status': 'pending', 'reason': '', 'interrupted': False}
             if not task['child_ids'] and (task.get('interrupted') or task['status'] in ('in_progress', 'awaiting_review'))
             else task for task in ledger['tasks']]
    completed = {task['id'] for task in tasks if task['status'] == 'completed'}
    evidence = [{**item, 'stale': True} if item['task_id'] not in completed else item for item in ledger['evidence']]
    return changed({**ledger, 'tasks': tasks, 'evidence': evidence}, event='run_resumed', active_run_id=new_run_id,
                   run_status='active', run_history=[*ledger['run_history'], new_run_id])


def ledger_summary(ledger):
    if not ledger:
        return {'tracking': 'legacy_untracked', 'all_completed': False, 'total': 0,
                'completed': 0, 'active_task_id': None, 'next_task_id': None}
    tasks = leaves(ledger)
    states = {status: sum(task['status'] == status for task in tasks)
              for status in ('pending', 'in_progress', 'awaiting_review', 'completed', 'blocked', 'skipped')}
    return {'tracking': 'tracked', 'total': len(tasks), **states,
            'all_completed': bool(tasks) and states['completed'] == len(tasks)
                and all(task.get('acceptance_verified') is True for task in tasks),
            'active_task_id': next((task['id'] for task in tasks if task['status'] == 'in_progress'), None),
            'next_task_id': next((task['id'] for task in tasks if task['status'] not in ('completed', 'skipped', 'blocked')), None)}
