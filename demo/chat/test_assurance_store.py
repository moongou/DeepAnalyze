"""Durable assurance contracts, isolation and invalidation."""
import sys
from pathlib import Path

import pytest
from pydantic import ValidationError

sys.path.insert(0, str(Path(__file__).resolve().parent))
from analysis_assurance.models import AnalysisSpec, Finding, PlanStep
from analysis_assurance.store import AssuranceStore


def spec(text='价格异常'):
    return AnalysisSpec(goal='核查', source_ids=['db'], constraints=[{'id':'c1','text':text}, {'id':'c2','text':'数量增长'}])


def steps():
    return [PlanStep(id='s1',title='查询价格',constraint_ids=['c1'],tool='sql'), PlanStep(id='s2',title='复核价格',depends_on=['s1'],tool='review'), PlanStep(id='s3',title='查询数量',constraint_ids=['c2'],tool='sql')]


@pytest.fixture
def ready(tmp_path):
    store=AssuranceStore(tmp_path)
    run=store.create_run('alice','完整原始要求',['db'],'request-1')
    store.set_spec('alice',run['id'],spec(),steps())
    return store,run['id']


def test_create_idempotent_and_account_isolation(ready):
    store,rid=ready
    assert store.create_run('alice','完整原始要求',['db'],'request-1')['id']==rid
    with pytest.raises(ValueError): store.create_run('alice','changed',['db'],'request-1')
    with pytest.raises(KeyError): store.get_run('bob',rid)
    with pytest.raises(ValueError): store.list_runs('../alice')
    assert store.get_run('alice',rid)['prompt']=='完整原始要求'


def test_success_requires_running_and_dependencies(ready):
    store,rid=ready
    with pytest.raises(ValueError): store.save_step_result('alice',rid,'s1',{})
    with pytest.raises(ValueError): store.mark_step_running('alice',rid,'s2')
    store.mark_step_running('alice',rid,'s1')
    store.save_step_result('alice',rid,'s1',{'rows':[]})
    assert store.mark_step_running('alice',rid,'s2')['status']=='running'
    with pytest.raises(ValueError): store.update_status('alice',rid,'completed')


def test_revision_invalidates_transitive_dependents_only(ready):
    store,rid=ready
    for sid in ['s1','s2','s3']:
        store.mark_step_running('alice',rid,sid)
        store.save_step_result('alice',rid,sid,{'ok':True})
    run=store.set_spec('alice',rid,spec('不同价格口径'),steps())
    assert run['spec_version']==2
    assert {s['id']:s['status'] for s in run['steps']}=={'s1':'invalidated','s2':'invalidated','s3':'completed'}
    assert len(store.spec_versions('alice',rid))==2


def test_invalid_plan_rolls_back(ready):
    store,rid=ready
    with pytest.raises(ValueError): store.set_spec('alice',rid,spec(),[PlanStep(id='s1',title='坏依赖',depends_on=['s1'],tool='sql')])
    assert store.get_run('alice',rid)['spec_version']==1


def test_recovery_and_failed_steps(ready):
    store,rid=ready
    store.update_status('alice',rid,'running')
    store.mark_step_running('alice',rid,'s1')
    reopened=AssuranceStore(store.root)
    assert reopened.recover_running()==1
    run=reopened.get_run('alice',rid)
    assert run['status']=='paused'
    assert run['steps'][0]['status']=='invalidated'
    reopened.mark_step_running('alice',rid,'s1')
    assert reopened.save_step_result('alice',rid,'s1',{},error='timeout')['status']=='failed'


def test_models_forbid_unknown_probability_and_recursive_logic():
    with pytest.raises(ValidationError): AnalysisSpec(goal='x',unknown=True)
    with pytest.raises(ValidationError): Finding(id='f1',statement='x',probability=.9)
    value=AnalysisSpec(goal='x',constraints=[{'id':'c','text':'复合条件','expression':{'op':'and','children':[{'op':'predicate','field':'amount','operator':'gt','value':10},{'op':'not','children':[{'op':'predicate','field':'code','operator':'eq','value':'001'}]}]}}])
    assert value.constraints[0].expression.children[1].children[0].value=='001'
    with pytest.raises(ValidationError): AnalysisSpec(goal='x',constraints=[{'id':'c','text':'x','expression':{'op':'not','children':[]}}])


def test_evidence_requires_completed_step_and_known_source(ready):
    store,rid=ready
    e={'id':'e1','step_id':'s1','source_id':'db','summary':'数据','metrics':{'count':2}}
    with pytest.raises(ValueError): store.add_evidence('alice',rid,e)
    store.mark_step_running('alice',rid,'s1'); store.save_step_result('alice',rid,'s1',{'count':2})
    assert store.add_evidence('alice',rid,e)['id']=='e1'
    with pytest.raises(ValueError): store.add_finding('alice',rid,{'id':'f1','statement':'未知引用','evidence_ids':['missing']})
    assert store.add_finding('alice',rid,{'id':'f1','statement':'发现','evidence_ids':['e1']})['id']=='f1'
    run=store.set_spec('alice',rid,spec('变化'),steps())
    assert run['evidence'][0]['stale'] is True
    assert run['findings'][0]['stale'] is True


def test_feedback_review_events_and_completion(ready):
    store,rid=ready
    for sid in ('s1','s2','s3'):
        store.mark_step_running('alice',rid,sid)
        store.save_step_result('alice',rid,sid,{'count':2})
        assert store.save_step_result('alice',rid,sid,{'count':2})['status']=='completed'
    store.add_evidence('alice',rid,{'id':'e1','step_id':'s1','source_id':'db','metrics':{'count':2}})
    store.add_finding('alice',rid,{'id':'f1','statement':'异常','evidence_ids':['e1'], 'metric_refs':[{'evidence_id':'e1','metric':'count'}], 'constraint_ids':['c1']})
    with pytest.raises(ValueError):
        store.add_finding('alice',rid,{'id':'f2','statement':'假指标','evidence_ids':['e1'],'metric_refs':[{'evidence_id':'e1','metric':'missing'}]})
    with pytest.raises(ValueError): store.add_feedback('alice',rid,{'outcome':'normal'})
    store.add_feedback('alice',rid,{'finding_id':'f1','outcome':'not_reviewed'})
    with pytest.raises(ValueError): store.add_feedback('alice',rid,{'finding_id':'other','outcome':'excluded_issue'})
    store.save_review('alice',rid,{'passed':True},'# 报告')
    assert store.update_status('alice',rid,'completed')['report_markdown']=='# 报告'
    assert any(e['kind']=='feedback_added' for e in store.events('alice',rid))
    assert len(store.list_runs('alice'))==1
    assert store.list_runs('nobody')==[]


def test_client_verified_status_is_never_trusted(ready):
    store,rid=ready
    forged=spec().model_dump(mode='json')
    forged['constraints']=[{**c,'status':'verified'} for c in forged['constraints']]
    assert all(c['status']=='pending' for c in store.set_spec('alice',rid,forged,steps())['spec']['constraints'])


def test_parallel_replayed_create_has_one_record(tmp_path):
    from concurrent.futures import ThreadPoolExecutor
    store=AssuranceStore(tmp_path)
    store.create_run('alice','first',[],'first')
    with ThreadPoolExecutor(max_workers=4) as pool:
        ids=list(pool.map(lambda _:store.create_run('alice','same',[],'same')['id'],range(10)))
    assert len(set(ids))==1
    assert len(store.list_runs('alice'))==2


def test_reject_symlink_and_invalid_artifact_identifiers(tmp_path):
    (tmp_path/'alice').symlink_to(tmp_path/'outside',target_is_directory=True)
    with pytest.raises(ValueError): AssuranceStore(tmp_path).list_runs('alice')
    with pytest.raises(ValidationError): PlanStep(id='../escape',title='no',tool='sql')


def test_evidence_is_immutable_and_source_scoped(ready):
    store,rid=ready
    store.mark_step_running('alice',rid,'s1');store.save_step_result('alice',rid,'s1',{})
    e={'id':'e1','step_id':'s1','source_id':'db','summary':'原始证据'}
    store.add_evidence('alice',rid,e)
    assert store.add_evidence('alice',rid,e)['summary']=='原始证据'
    with pytest.raises(ValueError): store.add_evidence('alice',rid,{**e,'summary':'更改'})
    with pytest.raises(ValueError): store.add_evidence('alice',rid,{**e,'id':'e2','source_id':'other'})
    with pytest.raises(ValueError): store.add_finding('alice',rid,{'id':'f','statement':'无依据'})


def test_source_version_change_marks_previous_snapshot_stale(ready):
    store,rid=ready
    for sid in ('s1','s3'):
        store.mark_step_running('alice',rid,sid);store.save_step_result('alice',rid,sid,{})
    store.add_evidence('alice',rid,{'id':'e1','step_id':'s1','source_id':'db','source_version':'old'})
    store.add_finding('alice',rid,{'id':'f','statement':'旧结论','evidence_ids':['e1']})
    store.add_evidence('alice',rid,{'id':'e2','step_id':'s3','source_id':'db','source_version':'new'})
    run=store.get_run('alice',rid)
    assert {e['id']:e['stale'] for e in run['evidence']}=={'e1':True,'e2':False}
    assert run['findings'][0]['stale'] is True
