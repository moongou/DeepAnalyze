import pytest
import json
from task_tree_protocol import parse_task_tree, TaskTreeStream, task_tree_action


def test_real_invalid_tree_with_code_is_not_accepted():
    assert parse_task_tree('- 分析分布\n<Code>print(1)') is None


def test_json_braces_inside_description_and_fences():
    assert parse_task_tree('说明```json\n{"tasks":[{"id":"1","name":"分布","description":"包含 { 和 }"}]}\n```')['tasks'][0]['name'] == '分布'


@pytest.mark.parametrize('text', ['{"tasks":[]}', '{"tasks":[{}]}', '{"tasks":[{"name":"a","id":"1"},{"name":"b","id":"1"}]}', '{"tasks":[{"name":"a","children":"oops"}]}'])
def test_invalid_nodes_rejected(text):
    assert parse_task_tree(text) is None


def test_stream_never_leaks_partial_or_invalid_tasktree():
    stream = TaskTreeStream()
    output = ''.join(stream.feed(c) for c in '<Analyze>ok</Analyze><TaskTree>invalid<Code>bad') + stream.finish()
    assert output == '<Analyze>ok</Analyze>'


def test_regular_stream_is_unchanged():
    stream = TaskTreeStream()
    text = '<Code>print(1)</Code>'
    assert ''.join(stream.feed(c) for c in text) + stream.finish() == text


def test_full_agent_and_selected_interactive_continue():
    assert task_tree_action('full_agent', False, True) == 'continue'
    assert task_tree_action('interactive', True, True) == 'continue'
    assert task_tree_action('interactive', False, True) == 'wait'
    assert task_tree_action('interactive', False, False) == 'repair'


def test_task_acceptance_requirements_survive_plan_validation():
    requirements = [
        {'id': 'entities', 'text': '企业清单', 'kind': 'artifact', 'artifact_suffix': '.csv', 'columns': ['enterprise_id']},
        {'id': 'declarations', 'text': '报关单清单', 'kind': 'artifact', 'artifact_suffix': '.csv', 'columns': ['declaration_no']},
    ]
    plan = {'tasks': [{'id': '5.2', 'name': '重点清单', 'requirements': requirements}]}
    assert parse_task_tree(json.dumps(plan))['tasks'][0]['requirements'] == requirements


@pytest.mark.parametrize('requirements', ['bad', [{}], [{'id': 'r', 'text': 'x', 'kind': 'shell'}]])
def test_malformed_acceptance_requirements_reject_entire_plan(requirements):
    assert parse_task_tree(json.dumps({'tasks': [{'name': 'task', 'requirements': requirements}]})) is None
