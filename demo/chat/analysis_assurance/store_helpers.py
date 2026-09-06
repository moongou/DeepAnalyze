"""Pure plan validation and SQLite serialization helpers."""
from datetime import datetime, timezone
import json


def now():
    return datetime.now(timezone.utc).isoformat()


def encode(value):
    if hasattr(value, 'model_dump'):
        value = value.model_dump(mode='json')
    return json.dumps(value, ensure_ascii=False, sort_keys=True, allow_nan=False)


def payload(row):
    return json.loads(row['payload'])


def event(connection, run_id, kind, value):
    connection.execute('INSERT INTO events(run_id,kind,payload,created_at) VALUES(?,?,?,?)',
                       (run_id, kind, encode(value), now()))


def require_run(connection, owner, run_id):
    row = connection.execute('SELECT * FROM runs WHERE id=? AND owner=?', (run_id, owner)).fetchone()
    if row is None:
        raise KeyError('分析任务不存在')
    return row


def require_step(connection, run_id, step_id):
    row = connection.execute('SELECT * FROM steps WHERE run_id=? AND id=?', (run_id, step_id)).fetchone()
    if row is None:
        raise KeyError('分析步骤不存在')
    return row


def step_dict(row):
    return {**payload(row), 'status': row['status'], 'result': json.loads(row['result']) if row['result'] else None,
            'error': row['error'], 'spec_version': row['spec_version']}


def run_dict(connection, owner, run_id):
    row = require_run(connection, owner, run_id)
    spec = connection.execute('SELECT payload FROM specs WHERE run_id=? AND version=?', (run_id,row['spec_version'])).fetchone()
    steps = connection.execute('SELECT * FROM steps WHERE run_id=? ORDER BY rowid', (run_id,)).fetchall()
    def items(table):
        if table not in ('evidence', 'findings'):
            raise ValueError('Invalid table')
        rows = connection.execute(f'SELECT * FROM {table} WHERE run_id=? ORDER BY rowid', (run_id,)).fetchall()
        return [{**payload(item), 'stale': bool(item['stale']), 'spec_version': item['spec_version']} for item in rows]
    return {**dict(row), 'source_ids': json.loads(row['source_ids']), 'spec': payload(spec) if spec else None,
            'steps': [step_dict(step) for step in steps], 'evidence': items('evidence'),
            'findings': items('findings'), 'review': json.loads(row['review']) if row['review'] else None}


def validate_plan(spec, steps):
    names = {s.id for s in steps}
    if not steps or len(names) != len(steps) or len(steps) > 100:
        raise ValueError('步骤数量无效或编号重复')
    constraints = {c.id for c in spec.constraints}
    for step in steps:
        if not set(step.depends_on).issubset(names) or not set(step.constraint_ids).issubset(constraints):
            raise ValueError('步骤引用不存在的依赖或条件')
    ready = set()
    while len(ready) < len(steps):
        expanded = ready | {s.id for s in steps if set(s.depends_on).issubset(ready)}
        if expanded == ready:
            raise ValueError('步骤依赖存在循环')
        ready = expanded


def invalidated_steps(old_spec, spec, old_steps, steps):
    previous = {c['id']: c for c in old_spec.get('constraints', [])}
    current = {c.id: c.model_dump(mode='json') for c in spec.constraints}
    changed_constraints = {key for key in previous.keys() | current.keys() if previous.get(key) != current.get(key)}
    global_changed = any(old_spec.get(key) != spec.model_dump(mode='json').get(key)
                         for key in ('goal','source_ids','entity_grain','time_range','metrics','joins','assumptions'))
    changed = {s.id for s in steps if global_changed or s.id not in old_steps
               or payload(old_steps[s.id]) != s.model_dump(mode='json')
               or bool(set(s.constraint_ids) & changed_constraints)}
    while True:
        expanded = changed | {s.id for s in steps if set(s.depends_on) & changed}
        if expanded == changed:
            return changed
        changed = expanded


def invalidate_evidence(connection, run_id, step_ids):
    evidence = connection.execute('SELECT * FROM evidence WHERE run_id=?', (run_id,)).fetchall()
    stale = {r['id'] for r in evidence if payload(r)['step_id'] in step_ids or r['stale']}
    for identifier in stale:
        connection.execute('UPDATE evidence SET stale=1 WHERE run_id=? AND id=?', (run_id,identifier))
    for row in connection.execute('SELECT * FROM findings WHERE run_id=?', (run_id,)).fetchall():
        value = payload(row)
        if stale & set(value['evidence_ids'] + value['counter_evidence_ids']):
            connection.execute('UPDATE findings SET stale=1 WHERE run_id=? AND id=?', (run_id,row['id']))
