"""Account-isolated durable task state with transactional evidence provenance."""
from __future__ import annotations

import json
from pathlib import Path
from uuid import uuid4

from .migrations import account_path, connect
from .models import AnalysisSpec, EvidenceItem, Finding, PlanStep, ReviewFeedback
from .store_helpers import (encode, event, invalidated_steps, invalidate_evidence, now,
                            payload, require_run, require_step, run_dict, step_dict, validate_plan)

STATUSES = frozenset({'draft','planning','ready','waiting_input','queued','running','paused','completed','failed','cancelled'})


class AssuranceStore:
    def __init__(self, root):
        self.root = Path(root)

    def create_run(self, owner, prompt, source_ids, idempotency_key):
        if not isinstance(prompt, str) or not prompt.strip() or len(prompt) > 100000:
            raise ValueError('请输入有效的分析要求')
        if not isinstance(idempotency_key, str) or not 1 <= len(idempotency_key) <= 200:
            raise ValueError('幂等标识无效')
        source_ids = list(AnalysisSpec(goal=prompt, source_ids=source_ids).source_ids)
        with connect(self.root, owner) as db:
            previous = db.execute('SELECT * FROM runs WHERE idempotency_key=?', (idempotency_key,)).fetchone()
            if previous:
                if previous['prompt'] != prompt or json.loads(previous['source_ids']) != source_ids:
                    raise ValueError('相同请求标识已用于不同分析要求')
                return run_dict(db, owner, previous['id'])
            identifier, timestamp = uuid4().hex, now()
            db.execute('INSERT INTO runs(id,owner,prompt,source_ids,idempotency_key,created_at,updated_at) VALUES(?,?,?,?,?,?,?)',
                       (identifier,owner,prompt,encode(source_ids),idempotency_key,timestamp,timestamp))
            event(db, identifier, 'created', {})
            return run_dict(db, owner, identifier)

    def get_run(self, owner, run_id):
        if not account_path(self.root, owner).exists():
            raise KeyError('分析任务不存在')
        with connect(self.root, owner) as db:
            return run_dict(db, owner, run_id)

    def list_runs(self, owner):
        if not account_path(self.root, owner).exists():
            return []
        with connect(self.root, owner) as db:
            rows = db.execute('SELECT id FROM runs WHERE owner=? ORDER BY created_at DESC LIMIT 200', (owner,)).fetchall()
            return [run_dict(db, owner, row['id']) for row in rows]

    def set_spec(self, owner, run_id, spec, steps):
        parsed_spec = AnalysisSpec.model_validate(spec)
        spec = parsed_spec.model_copy(update={'constraints': tuple(c.model_copy(update={'status':'pending'}) for c in parsed_spec.constraints)})
        steps = tuple(PlanStep.model_validate(s) for s in steps)
        validate_plan(spec, steps)
        with connect(self.root, owner) as db:
            run = require_run(db, owner, run_id)
            if run['status'] in ('running','queued'):
                raise ValueError('请先暂停任务再修改要求')
            if list(spec.source_ids) != json.loads(run['source_ids']):
                raise ValueError('分析说明中的数据源与任务不一致')
            previous = db.execute('SELECT payload FROM specs WHERE run_id=? AND version=?', (run_id,run['spec_version'])).fetchone()
            old_steps = {row['id']:row for row in db.execute('SELECT * FROM steps WHERE run_id=?', (run_id,))}
            changed = invalidated_steps(payload(previous) if previous else {}, spec, old_steps, steps)
            version = run['spec_version'] + 1
            db.execute('INSERT INTO specs VALUES(?,?,?,?)', (run_id,version,encode(spec),now()))
            invalidate_evidence(db, run_id, changed | (old_steps.keys() - {s.id for s in steps}))
            db.execute('DELETE FROM steps WHERE run_id=?', (run_id,))
            for step in steps:
                old = old_steps.get(step.id)
                status = ('invalidated' if old else 'pending') if step.id in changed else old['status']
                result = old['result'] if old and step.id not in changed else None
                db.execute('INSERT INTO steps VALUES(?,?,?,?,?,?,?)', (run_id,step.id,encode(step),status,result,None,version))
            db.execute('UPDATE runs SET spec_version=?,status=?,review=NULL,report_markdown=?,error=NULL,updated_at=? WHERE id=?',
                       (version,'ready','',now(),run_id))
            event(db, run_id, 'spec_updated', {'version':version,'invalidated_steps':sorted(changed)})
            return run_dict(db, owner, run_id)

    def spec_versions(self, owner, run_id):
        with connect(self.root, owner) as db:
            require_run(db, owner, run_id)
            return [{'version':r['version'],'spec':payload(r),'created_at':r['created_at']}
                    for r in db.execute('SELECT * FROM specs WHERE run_id=? ORDER BY version', (run_id,))]

    def update_status(self, owner, run_id, status, error=None):
        if status not in STATUSES:
            raise ValueError('任务状态无效')
        with connect(self.root, owner) as db:
            run = require_run(db, owner, run_id)
            if status == 'completed':
                rows = db.execute('SELECT status FROM steps WHERE run_id=?', (run_id,)).fetchall()
                if not rows or any(r['status'] != 'completed' for r in rows) or not run['review']:
                    raise ValueError('任务步骤或审校尚未完成')
            db.execute('UPDATE runs SET status=?,error=?,updated_at=? WHERE id=?', (status,error,now(),run_id))
            event(db, run_id, 'status', {'status':status,'error':error})
            return run_dict(db, owner, run_id)

    def mark_step_running(self, owner, run_id, step_id):
        with connect(self.root, owner) as db:
            require_run(db, owner, run_id)
            step = require_step(db, run_id, step_id)
            if step['status'] in ('running','completed'):
                raise ValueError('步骤正在执行或已经完成')
            if any(require_step(db,run_id,dep)['status'] != 'completed' for dep in payload(step)['depends_on']):
                raise ValueError('前置步骤尚未成功')
            db.execute('UPDATE steps SET status=?,error=NULL WHERE run_id=? AND id=?', ('running',run_id,step_id))
            event(db,run_id,'step_running',{'step_id':step_id})
            return step_dict(require_step(db,run_id,step_id))

    def save_step_result(self, owner, run_id, step_id, result, error=None):
        result_json = encode(result)
        with connect(self.root, owner) as db:
            require_run(db, owner, run_id)
            step = require_step(db, run_id, step_id)
            target = 'failed' if error is not None else 'completed'
            if step['status'] == target and step['result'] == result_json and step['error'] == error:
                return step_dict(step)
            if step['status'] != 'running':
                raise ValueError('步骤未开始执行，不能保存完成结果')
            db.execute('UPDATE steps SET status=?,result=?,error=? WHERE run_id=? AND id=?',
                       (target,result_json,error,run_id,step_id))
            event(db,run_id,'step_result',{'step_id':step_id,'status':target,'spec_version':step['spec_version'],'result':result,'error':error})
            return step_dict(require_step(db,run_id,step_id))

    def add_evidence(self, owner, run_id, evidence):
        evidence = EvidenceItem.model_validate(evidence)
        with connect(self.root, owner) as db:
            run = require_run(db, owner, run_id)
            step = require_step(db,run_id,evidence.step_id)
            if step['status'] != 'completed':
                raise ValueError('只能登记已成功执行步骤的证据')
            if evidence.source_id and evidence.source_id not in json.loads(run['source_ids']):
                raise ValueError('证据数据源不属于任务')
            return self._save_item(db,run,'evidence',evidence)

    def add_finding(self, owner, run_id, finding):
        finding = Finding.model_validate(finding)
        with connect(self.root, owner) as db:
            run = require_run(db, owner, run_id)
            for identifier in finding.evidence_ids + finding.counter_evidence_ids:
                row = db.execute('SELECT stale FROM evidence WHERE run_id=? AND id=?', (run_id,identifier)).fetchone()
                if row is None or row['stale']:
                    raise ValueError('发现引用了不存在或过期的证据')
            if not finding.evidence_ids and not finding.missing_checks:
                raise ValueError('无证据发现必须列明待核实事项')
            self._validate_finding_references(db, run, finding)
            return self._save_item(db,run,'findings',finding)

    def _validate_finding_references(self, db, run, finding):
        spec = db.execute('SELECT payload FROM specs WHERE run_id=? AND version=?', (run['id'],run['spec_version'])).fetchone()
        valid_constraints = {c['id'] for c in payload(spec)['constraints']} if spec else set()
        if not set(finding.constraint_ids).issubset(valid_constraints):
            raise ValueError('发现引用了不存在的条件')
        for ref in finding.metric_refs:
            if ref.evidence_id not in finding.evidence_ids:
                raise ValueError('指标必须引用支持证据')
            evidence = db.execute('SELECT * FROM evidence WHERE run_id=? AND id=?', (run['id'],ref.evidence_id)).fetchone()
            if not evidence or evidence['stale'] or ref.metric not in payload(evidence)['metrics']:
                raise ValueError('发现引用了不存在或过期的指标')

    def _save_item(self, db, run, table, item):
        if table not in ('evidence','findings'):
            raise ValueError('Invalid table')
        previous = db.execute(f'SELECT * FROM {table} WHERE run_id=? AND id=?', (run['id'],item.id)).fetchone()
        if previous:
            if previous['payload'] != encode(item) or previous['stale']:
                raise ValueError('证据与发现不可覆盖，请使用新的编号')
            return {**item.model_dump(mode='json'),'stale':False,'spec_version':previous['spec_version']}
        db.execute(f'INSERT INTO {table} VALUES(?,?,?,?,?)', (run['id'],item.id,encode(item),0,run['spec_version']))
        event(db,run['id'],table+'_added',{'id':item.id})
        return {**item.model_dump(mode='json'),'stale':False,'spec_version':run['spec_version']}

    def save_review(self, owner, run_id, review, report_markdown):
        if not isinstance(review, dict) or not isinstance(report_markdown, str):
            raise ValueError('审校结果格式无效')
        with connect(self.root, owner) as db:
            require_run(db, owner, run_id)
            db.execute('UPDATE runs SET review=?,report_markdown=?,updated_at=? WHERE id=?',
                       (encode(review),report_markdown,now(),run_id))
            event(db,run_id,'review_saved',{})
            return run_dict(db, owner, run_id)

    def events(self, owner, run_id):
        with connect(self.root, owner) as db:
            require_run(db, owner, run_id)
            return [{**dict(row),'payload':payload(row)} for row in db.execute('SELECT * FROM events WHERE run_id=? ORDER BY id', (run_id,))]

    def add_feedback(self, owner, run_id, feedback):
        feedback = ReviewFeedback.model_validate(feedback)
        with connect(self.root, owner) as db:
            require_run(db, owner, run_id)
            if feedback.finding_id and not db.execute('SELECT 1 FROM findings WHERE run_id=? AND id=?', (run_id,feedback.finding_id)).fetchone():
                raise ValueError('反馈对象不存在')
            identifier, timestamp = uuid4().hex, now()
            db.execute('INSERT INTO feedback VALUES(?,?,?,?)', (identifier,run_id,encode(feedback),timestamp))
            event(db,run_id,'feedback_added',{'id':identifier})
            return {'id':identifier,**feedback.model_dump(mode='json'),'created_at':timestamp}

    def recover_running(self, owner=None):
        owners = [owner] if owner else [p.name for p in self.root.iterdir() if p.is_dir() and not p.is_symlink()] if self.root.exists() else []
        return sum(self._recover_owner(account) for account in owners)

    def _recover_owner(self, owner):
        if not account_path(self.root, owner).exists():
            return 0
        with connect(self.root, owner) as db:
            rows = db.execute("SELECT id FROM runs WHERE owner=? AND status IN ('running','planning','queued')", (owner,)).fetchall()
            for row in rows:
                db.execute("UPDATE runs SET status='paused',updated_at=? WHERE id=?", (now(),row['id']))
                db.execute("UPDATE steps SET status='invalidated',result=NULL,error=NULL WHERE run_id=? AND status='running'", (row['id'],))
                event(db,row['id'],'recovered',{'reason':'服务重启，等待恢复'})
            return len(rows)
