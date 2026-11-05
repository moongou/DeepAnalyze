"""Parser model references come from the authenticated account and stay pinned."""
from io import BytesIO
import json

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from openpyxl import Workbook

import hub_resources
from business_knowledge import api
from business_knowledge.interpretation import openai_interpreter


LAYOUT = {'sheets':[{'sheet_name':'Sheet','layout_type':'fields','header_row':1,
                    'column_roles':{'0':'table_name','1':'field_name','2':'data_type'},'confidence':0.95}]}


def workbook_bytes():
    book=Workbook()
    book.active.append(['甲','乙','丙'])
    book.active.append(['T_ORDER','ORDER_ID','BIGINT'])
    content=BytesIO()
    book.save(content)
    book.close()
    return content.getvalue()


@pytest.fixture
def hub(monkeypatch):
    calls=[]
    class Hub:
        def resolve(self,capability,task=None):
            calls.append(('resolve',task))
            return {'primary':{'resource_id':'default-parser','model_name':'default-model'},
                    'candidates':[{'resource_id':'owned-parser','model_name':'parser-model','eligible':True}]}
        def invoke(self,capability,operation,payload,**kwargs):
            calls.append(('invoke',payload,kwargs))
            return {'success':True,'resource_id':kwargs.get('resource_id') or 'default-parser',
                    'actual_model':'parser-model','result':{'content':json.dumps(LAYOUT)}}
    monkeypatch.setattr(hub_resources,'get_hub',lambda **kwargs:Hub())
    return calls


def test_interpreter_preserves_explicit_hub_resource_and_parser_task(hub):
    interpreter=openai_interpreter({'providerType':'hub','hub_resource_id':'owned-parser',
                                    'hub_task':'parser','model':'hub-route'})
    interpreter.completion('system','profile')
    invoke=next(call for call in hub if call[0]=='invoke')
    assert invoke[2] == {'task':'parser','purpose':'business','resource_id':'owned-parser'}
    assert 'model' not in invoke[1]


def test_default_cli_interpreter_follows_live_hub_parser_route(hub):
    interpreter=openai_interpreter({})
    assert interpreter.completion('system','profile')
    assert ('resolve','parser') in hub
    invoke=next(call for call in hub if call[0]=='invoke')
    assert invoke[2] == {'task':'parser','purpose':'business'}


def test_api_uses_token_account_parser_preference_and_ignores_forged_provider(tmp_path,hub):
    from hub_model_connections import runtime_model_provider
    root=tmp_path/'alice'
    root.mkdir()
    (root/'hub_resource_preferences.json').write_text(json.dumps({'model_resources':{'parser':'owned-parser'}}))
    app=FastAPI()
    app.include_router(api.create_router(lambda user:tmp_path/user,
        lambda request:'alice' if request.headers.get('authorization')=='Bearer alice' else None,
        interpreter_factory=openai_interpreter,
        provider_for_owner=lambda owner:runtime_model_provider(owner,'parser',root_for_user=lambda user:tmp_path/user)))
    with TestClient(app) as client:
        response=client.post('/api/business-knowledge/import',headers={'Authorization':'Bearer alice'},
            data={'understanding':'llm','username':'bob','model_provider':json.dumps({
                'hub_resource_id':'forged','hub_task':'analysis','apiKey':'SECRET'})},
            files=[('files',('ambiguous.xlsx',workbook_bytes()))])
        assert response.status_code==200
        assert response.json()['summary']['imported']==1
    invoke=next(call for call in hub if call[0]=='invoke')
    assert invoke[2]['resource_id']=='owned-parser' and invoke[2]['task']=='parser'
    assert 'SECRET' not in str(invoke)
    assert not (tmp_path/'bob').exists()


def test_provider_resolution_failure_keeps_auto_import_rules_fallback(tmp_path,hub):
    def unavailable(_owner):
        raise ValueError('private config')
    app=FastAPI()
    app.include_router(api.create_router(lambda user:tmp_path/user,lambda request:'alice',
        interpreter_factory=openai_interpreter,provider_for_owner=unavailable))
    with TestClient(app) as client:
        response=client.post('/api/business-knowledge/import',data={'understanding':'auto'},
            files=[('files',('ambiguous.xlsx',workbook_bytes()))])
    assert response.status_code==200
    assert 'private config' not in response.text
    assert not any(call[0]=='invoke' for call in hub)
