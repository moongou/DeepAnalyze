from time import sleep
import pytest
from execution_progress import run_with_progress


def test_slow_tool_keeps_stream_alive_and_returns_result_once():
    events=list(run_with_progress(lambda: (sleep(.03), 'done')[1], interval=.005))
    assert any(kind=='progress' for kind,_ in events)
    assert events[-1]==('result','done')
    assert sum(kind=='result' for kind,_ in events)==1


def test_tool_errors_do_not_become_success():
    def fail(): raise ValueError('bad tool')
    with pytest.raises(ValueError,match='bad tool'):
        list(run_with_progress(fail,interval=.005))
