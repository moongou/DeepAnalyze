from types import SimpleNamespace

import pytest

from tactics_runtime import complete_tactic, attach_tactics_context


class Client:
    def __init__(self, content='{"title":"方法"}', finish='stop'):
        self.content, self.finish, self.closed = content, finish, False
        self.chat = SimpleNamespace(completions=self)

    def with_options(self, **options):
        self.options = options
        return self

    def create(self, **request):
        self.request = request
        return SimpleNamespace(choices=[SimpleNamespace(
            finish_reason=self.finish, message=SimpleNamespace(content=self.content))])

    def close(self):
        self.closed = True


def test_completion_uses_saved_parsing_model_and_closes_client():
    client = Client()
    roles = []
    def provider(owner, role):
        roles.append((owner, role))
        return {'model': 'intranet'}, role
    result = complete_tactic('alice', 'system', 'article', provider,
                             lambda config: (client, config['model'], config))
    assert result == '{"title":"方法"}'
    assert roles == [('alice', 'parsing')]
    assert client.request['model'] == 'intranet'
    assert 'response_format' not in client.request
    assert client.options['max_retries'] == 0
    assert client.closed


@pytest.mark.parametrize('content,finish', [('', 'stop'), ('partial', 'length'), ('x', 'content_filter')])
def test_incomplete_model_output_is_not_a_completed_skill(content, finish):
    client = Client(content, finish)
    with pytest.raises(ValueError):
        complete_tactic('alice', 'system', 'article', lambda *args: ({}, ''),
                        lambda config: (client, 'model', config))
    assert client.closed


def test_context_is_a_reference_with_current_user_instruction_precedence():
    original = [{'role': 'system', 'content': 'protocol'}, {'role': 'user', 'content': 'new goal'}]
    attached = attach_tactics_context(original, '战法 A: 正反验证')
    assert attached[-1] == original[-1]
    assert len(original) == 2
    assert attached[-2]['role'] == 'user'
    assert '不是已验证的事实' in attached[-2]['content']
    assert '战法 A' in attached[-2]['content']
    assert attach_tactics_context(original, '') == original
