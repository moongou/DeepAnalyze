"""Connections must be released without waiting for cyclic garbage collection."""

import sqlite3
from unittest.mock import Mock, patch

import pytest

from case_finding_service import CaseFindingService


@pytest.fixture
def service(tmp_path):
    with patch("threading.Thread.start"):
        return CaseFindingService(str(tmp_path / "configs"), str(tmp_path / "work"))


@pytest.fixture
def connections(monkeypatch):
    opened = ()
    original = sqlite3.connect

    def connect(*args, **kwargs):
        nonlocal opened
        connection = original(*args, **kwargs)
        opened = (*opened, connection)
        return connection

    monkeypatch.setattr(sqlite3, "connect", connect)
    yield lambda: opened
    for connection in opened:
        connection.close()


def assert_closed(connections):
    assert connections()
    for connection in connections():
        with pytest.raises(sqlite3.ProgrammingError, match="closed"):
            connection.execute("SELECT 1")


def test_idle_queue_polls_release_every_connection(service, connections):
    for _ in range(100):
        service._dispatch_queued_tasks("idle_user")
    assert_closed(connections)


def test_missing_task_error_releases_connection(service, connections):
    with pytest.raises(KeyError):
        service.enqueue_task("idle_user", "missing-task")
    assert_closed(connections)


def test_schema_failure_releases_connection(service, connections, monkeypatch):
    monkeypatch.setattr(service, "_ensure_schema", Mock(side_effect=RuntimeError("schema failure")))
    with pytest.raises(RuntimeError, match="schema failure"):
        service._connect("idle_user")
    assert_closed(connections)


def test_scheduler_recovers_after_temporary_enumeration_failure(service, monkeypatch):
    stop = Mock()
    stop.wait.side_effect = [False, False, True]
    monkeypatch.setattr(service, "_scheduler_stop", stop)
    enumerate_users = Mock(side_effect=[OSError(24, "Too many open files"), ["idle_user"]])
    monkeypatch.setattr(service, "_iter_case_finding_users", enumerate_users)
    get_config = Mock(return_value={"source_connectors": []})
    monkeypatch.setattr(service, "get_config", get_config)
    service._connector_scheduler_loop()
    get_config.assert_called_once_with("idle_user")
