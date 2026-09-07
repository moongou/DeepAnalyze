from llm_stream_progress import StreamProgress


def test_continuous_reasoning_still_emits_heartbeat_and_visible_code_resets_wait():
    state = StreamProgress.start(0, heartbeat_seconds=5, content_timeout_seconds=20)
    heartbeats = []
    for second in range(1, 13):
        state = state.observe(second, reasoning=True)
        state, event = state.poll(second)
        if event:
            heartbeats.append(event)
    assert len(heartbeats) == 2
    assert all(event['activity'] == 'reasoning' for event in heartbeats)
    state = state.observe(13, content=True)
    state, event = state.poll(21)
    assert event['kind'] == 'heartbeat'
    assert event['seconds_without_content'] == 8


def test_reasoning_or_metadata_never_extends_content_deadline():
    for reasoning in (True, False):
        state = StreamProgress.start(0, content_timeout_seconds=20)
        for second in range(1, 21):
            state = state.observe(second, reasoning=reasoning)
            state, event = state.poll(second)
        assert event['kind'] == 'timeout'
        assert event['seconds_without_content'] == 20


def test_silence_and_metadata_are_distinguished_without_reasoning_text():
    state = StreamProgress.start(0)
    state, event = state.poll(5)
    assert event['activity'] == 'silent'
    state = state.observe(6)
    state, event = state.poll(10)
    assert event['activity'] == 'metadata'
    assert set(event) == {'kind', 'activity', 'seconds_without_content'}


def test_content_wait_configuration_is_bounded(monkeypatch):
    from llm_stream_progress import content_wait_timeout
    for value, expected in [('bad', 300), ('nan', 300), ('0', 30), ('900', 900), ('99999', 1800)]:
        monkeypatch.setenv('DEEPANALYZE_LLM_CONTENT_WAIT_SECONDS', value)
        assert content_wait_timeout() == expected
