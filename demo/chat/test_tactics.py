"""Behavioral tests for private reviewed methods and portable learning assets."""
import io
import json
import zipfile
from pathlib import Path

import pytest

from tactics.store import TacticsStore, build_tactics_context
from tactics.archive import export_archive, import_archive
from tactics.documents import add_source
from tactics.learning import learn


def docx_bytes(text='检查商品规格和币种后比较进口价格，验证合理商业解释。'):
    from docx import Document
    output = io.BytesIO()
    document = Document()
    document.add_paragraph(text)
    document.save(output)
    return output.getvalue()


def test_folder_cycles_and_private_ownership(tmp_path):
    store = TacticsStore(tmp_path/'alice')
    folder = store.create({'kind':'folder','title':'价格'})
    child = store.create({'kind':'folder','title':'子目录','parent_id':folder['id']})
    with pytest.raises(ValueError):
        store.update(folder['id'], {'parent_id':child['id']})
    with pytest.raises(ValueError):
        store.delete(folder['id'])
    with pytest.raises(KeyError):
        TacticsStore(tmp_path/'bob').get(folder['id'])


def test_only_reviewed_versions_are_retrieved_and_edit_withdraws(tmp_path):
    store = TacticsStore(tmp_path)
    node = store.create({'title':'进口价格异常','content':'币种规格一致后检查价格偏离和反证。'})
    assert build_tactics_context(tmp_path,'进口价格') == ''
    store.publish(node['id'])
    context = build_tactics_context(tmp_path,'进口价格',run_id='run1')
    assert '币种规格一致' in context and node['id'] in context
    assert store.usages()[0]['run_id'] == 'run1'
    store.update(node['id'],{'content':'新的待审核分析方法'})
    assert build_tactics_context(tmp_path,'进口价格') == ''
    assert len(store.history(node['id'])) == 3


def test_sources_and_backup_round_trip_preserve_bytes_and_require_review(tmp_path):
    original = TacticsStore(tmp_path/'mac')
    data = docx_bytes()
    source = add_source(original,'分析报告.docx',data)
    node = original.create({'title':'进口价格','content':'先验证再延伸','source_ids':[source['id']]})
    original.publish(node['id'])
    package = export_archive(original)
    target = TacticsStore(tmp_path/'linux')
    result = import_archive(target,package)
    assert result == {'imported_nodes':1,'imported_sources':1}
    imported = target.list_nodes()[0]
    assert imported['status'] == 'draft'
    assert target.source_path(imported['source_ids'][0]).read_bytes() == data


@pytest.mark.parametrize('filename', ['../escape', '/tmp/escape', 'sources/../../escape'])
def test_import_rejects_unsafe_names(tmp_path,filename):
    package = io.BytesIO()
    with zipfile.ZipFile(package,'w') as archive:
        archive.writestr(filename,b'unsafe')
        archive.writestr('manifest.json',json.dumps({'format':'deepanalyze-tactics','version':1,'nodes':[],'sources':[]}))
    with pytest.raises(ValueError):
        import_archive(TacticsStore(tmp_path),package.getvalue())


def test_learning_covers_every_source_and_stays_draft(tmp_path):
    store = TacticsStore(tmp_path)
    sources = [add_source(store,f'{i}.docx',docx_bytes(f'文档{i}：低价检验、单位换算和反证。')) for i in range(2)]
    prompts = []
    def model(owner,system,prompt):
        prompts.append(prompt)
        if '本轮为最终合成' in system:
            from tactics.learning import FINAL_FIELDS
            return json.dumps({key:'逐项检查规格、汇率与合理解释，记录来源证据。' for key in FINAL_FIELDS},ensure_ascii=False)
        return json.dumps({'content':'## 分析方法\n逐项检查规格、汇率与合理解释。\n## 来源\n'+ '\n'.join(source['id'] for source in sources)},ensure_ascii=False)
    result = learn(store,'alice',{'title':'低价战法','source_ids':[s['id'] for s in sources]},model)
    assert result['status'] == 'draft'
    assert all(source['id'] in '\n'.join(prompts) for source in sources)
    assert len(prompts) == 3  # each article, then synthesis


def test_upload_rejects_paths_and_bad_docx(tmp_path):
    store = TacticsStore(tmp_path)
    for filename,data in [('../report.docx',docx_bytes()),('fake.docx',b'bad'),('code.py',b'print(1)')]:
        with pytest.raises(ValueError):
            add_source(store,filename,data)
    assert store.sources() == []


def test_pdf_all_pages_and_blank_page_are_explicit(tmp_path):
    from reportlab.pdfgen import canvas
    from tactics.documents import extract_segments
    output = io.BytesIO()
    pdf = canvas.Canvas(output)
    for text in ('Comparable price and units','Alternative explanations and evidence'):
        pdf.drawString(40,700,text)
        pdf.showPage()
    pdf.save()
    source = add_source(TacticsStore(tmp_path),'method.pdf',output.getvalue())
    assert [s['anchor'] for s in source['segments']] == ['page:1','page:2']
    output = io.BytesIO()
    pdf = canvas.Canvas(output)
    pdf.showPage()
    pdf.save()
    with pytest.raises(ValueError,match='无可提取文字'):
        extract_segments('empty.pdf',output.getvalue())


def test_scope_backup_preserves_history_and_omits_other_sources(tmp_path):
    store = TacticsStore(tmp_path/'original')
    source = add_source(store,'a.docx',docx_bytes())
    add_source(store,'b.docx',docx_bytes('另一个主题的风险分析方法'))
    folder = store.create({'kind':'folder','title':'价格'})
    node = store.create({'title':'单位','content':'首先验证所有价格与数量的单位一致。','parent_id':folder['id'],'source_ids':[source['id']]})
    store.publish(node['id'])
    store.update(node['id'],{'content':'先确认单位，再检验规格和替代解释。'})
    package = export_archive(store,node['id'])
    target = TacticsStore(tmp_path/'imported')
    assert import_archive(target,package)=={'imported_nodes':1,'imported_sources':1}
    imported = target.list_nodes()[0]
    assert imported['parent_id'] is None
    assert len(target.history(imported['id']))==4
    assert imported['version']==4


def test_import_hash_and_cycle_failure_leave_no_partial_nodes(tmp_path):
    source = TacticsStore(tmp_path/'source')
    item = add_source(source,'a.docx',docx_bytes())
    source.create({'title':'规则','content':'验证','source_ids':[item['id']]})
    package = export_archive(source)
    def altered(change):
        output = io.BytesIO()
        with zipfile.ZipFile(io.BytesIO(package)) as old, zipfile.ZipFile(output,'w') as new:
            for name in old.namelist():
                value = old.read(name)
                if name=='manifest.json':
                    manifest = json.loads(value)
                    change(manifest)
                    value = json.dumps(manifest).encode()
                new.writestr(name,value)
        return output.getvalue()
    target = TacticsStore(tmp_path/'target')
    with pytest.raises(ValueError):
        import_archive(target,altered(lambda manifest:manifest['sources'][0].update({'sha256':'a'*64})))
    with pytest.raises(ValueError):
        import_archive(target,altered(lambda manifest:manifest['nodes'][0].update({'parent_id':manifest['nodes'][0]['id']})))
    assert target.list_nodes()==[] and target.sources()==[]


def test_method_context_retains_counterevidence_and_short_keyword_search(tmp_path):
    from tactics.store import _excerpt
    content = '## 分析步骤\n'+'读取比较数据并校验。'*400+'\n## 反证验证\n检查合理商业解释和不同币种。\n## 延伸边界\n只有能验证的联系才延伸。'
    excerpt = _excerpt(content,600)
    assert '反证验证' in excerpt and '延伸边界' in excerpt and len(excerpt)<650
    store = TacticsStore(tmp_path)
    a = store.create({'title':'进口价格','content':'确认贸易条件后比较进口价格。'})
    b = store.create({'title':'税率','content':'校验税率是否一致并查询适用版本。'})
    store.publish(a['id'])
    store.publish(b['id'])
    assert {n['id'] for n in store.search('进口价格 税率')}=={a['id'],b['id']}


def test_model_invalid_structure_and_invented_source_are_rejected(tmp_path):
    from tactics.learning import _response, _final_response, _check_references, validate_request
    store = TacticsStore(tmp_path)
    source = add_source(store,'a.docx',docx_bytes())
    with pytest.raises(ValueError):
        _response('invalid')
    with pytest.raises(ValueError):
        _final_response('{"content":"遗漏反证"}')
    with pytest.raises(ValueError):
        _check_references('[source:invented page:99]',[source])
    with pytest.raises(ValueError):
        _check_references(f"[source:{source['id']} paragraph:999]",[source])
    with pytest.raises(ValueError):
        validate_request(store,{'source_ids':[source['id'],source['id']]})


def test_published_version_conflicts_and_source_validation(tmp_path):
    store = TacticsStore(tmp_path)
    node = store.create({'title':'人工方法','content':'对照原数据完成核查'})
    with pytest.raises(ValueError):
        store.update(node['id'],{'version':99,'content':'新的内容'})
    with pytest.raises(ValueError):
        store.update(node['id'],{'status':'published'})
    with pytest.raises(ValueError):
        store.create({'title':'方法','source_ids':['other-account']})
    store.publish(node['id'])
    assert store.publish(node['id'],False)['status']=='draft'
    store.delete(node['id'])
    assert store.history(node['id'])[0]['action']=='deleted'


def test_archive_handles_historical_folder_reparenting(tmp_path):
    store = TacticsStore(tmp_path/'original')
    outer = store.create({'kind':'folder','title':'原外层'})
    inner = store.create({'kind':'folder','title':'原内层','parent_id':outer['id']})
    store.update(inner['id'],{'parent_id':None})
    store.update(outer['id'],{'parent_id':inner['id']})
    target = TacticsStore(tmp_path/'imported')
    assert import_archive(target,export_archive(store))['imported_nodes']==2


def test_batch_upload_validation_does_not_leave_partial_sources(tmp_path):
    from tactics.documents import add_sources
    store = TacticsStore(tmp_path)
    with pytest.raises(ValueError):
        add_sources(store,(('good.docx',docx_bytes()),('bad.docx',b'broken')))
    assert store.sources()==[]


def test_final_schema_correction_and_reference_errors(tmp_path):
    from tactics.learning import _synthesize, FINAL_FIELDS
    calls = []
    def model(owner,system,prompt):
        calls.append(prompt)
        if len(calls)==1:
            return '{"content":"缺少反证章节"}'
        return json.dumps({key:'本章节需要结合实际数据验证，当前为方法建议。' for key in FINAL_FIELDS})
    result = _synthesize(model,'alice','生成完整方法')
    assert len(calls)==2 and '反证与合理解释' in result
