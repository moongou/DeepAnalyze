"""Never certify a backup missing application data as a successful upgrade anchor."""
from pathlib import Path
import importlib.util
import json
from subprocess import CompletedProcess
import pytest

MODULE = Path(__file__).resolve().parents[1] / 'scripts' / 'offline_bundle.py'
spec = importlib.util.spec_from_file_location('offline_bundle_backup_test', MODULE)
bundle = importlib.util.module_from_spec(spec)
spec.loader.exec_module(bundle)


@pytest.mark.parametrize('missing', ['configs', 'workspace', 'projects', 'state'])
def test_missing_critical_directory_aborts_backup(tmp_path, monkeypatch, missing):
    monkeypatch.setattr(bundle.subprocess, 'check_output', lambda *a, **k: json.dumps([
        {'State': {'Running': False}, 'Image': 'test', 'Config': {'Image': 'test'}}]))
    def copy(args, **kwargs):
        absent = args[2].endswith('/' + missing + '/.')
        return CompletedProcess(args, int(absent), '', 'No such container:path' if absent else '')
    monkeypatch.setattr(bundle.subprocess, 'run', copy)
    target = tmp_path / 'backup'
    with pytest.raises(ValueError, match='critical data directory'):
        bundle.backup_container('synthetic', target)
    assert not (target / 'snapshot.json').exists()


def test_missing_optional_logs_are_recorded(tmp_path, monkeypatch):
    monkeypatch.setattr(bundle.subprocess, 'check_output', lambda *a, **k: json.dumps([
        {'State': {'Running': False}, 'Image': 'test', 'Config': {'Image': 'test'}}]))
    def copy(args, **kwargs):
        absent = args[2].endswith('/logs/.')
        return CompletedProcess(args, int(absent), '', 'No such container:path' if absent else '')
    monkeypatch.setattr(bundle.subprocess, 'run', copy)
    target = tmp_path / 'backup'
    bundle.backup_container('synthetic', target)
    assert json.loads((target / 'snapshot.json').read_text())['missing_parts'] == ['logs']
