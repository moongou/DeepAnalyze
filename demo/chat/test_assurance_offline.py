"""Offline startup and sandbox boundary regressions (no Docker daemon required)."""
import asyncio
import base64
import importlib.util
from pathlib import Path
from unittest.mock import patch

import pytest

from analysis_assurance.readiness import check_readiness
from analysis_assurance.executor import validate_job, build_container_command, IsolatedExecutor


async def healthy():
    return True


def test_readiness_requires_real_model_probe(tmp_path):
    report = asyncio.run(check_readiness(data_root=tmp_path, model_probe=None))
    assert report['liveness'] is True
    assert report['analysis_ready'] is False
    assert next(x for x in report['checks'] if x['name'] == 'model')['status'] == 'unavailable'


def test_readiness_hides_provider_secrets_and_handles_timeout(tmp_path):
    async def failure():
        raise RuntimeError('api-key=secret-internal-host')
    report = asyncio.run(check_readiness(data_root=tmp_path, model_probe=failure))
    assert 'secret' not in str(report)
    async def slow():
        await asyncio.sleep(1)
    report = asyncio.run(check_readiness(data_root=tmp_path, model_probe=slow, timeout_seconds=.01))
    assert next(x for x in report['checks'] if x['name'] == 'model')['status'] == 'timeout'


def test_readiness_reports_disk_and_required_dependencies(tmp_path):
    with patch('analysis_assurance.readiness.shutil.disk_usage', return_value=(100, 99, 1)):
        report = asyncio.run(check_readiness(data_root=tmp_path, model_probe=healthy))
    assert not report['analysis_ready']
    assert next(x for x in report['checks'] if x['name'] == 'disk')['status'] == 'failed'


@pytest.mark.parametrize('payload', [
    {'run_id':'../escape','source':'print(1)'},
    {'run_id':'valid','source':'print(1)','command':'sh'},
    {'run_id':'valid','source':'print(1)','image':'attacker'},
    {'run_id':'valid','source':'print(1)','input_files':{'../secret':'eA=='}},
    {'run_id':'valid','source':'print(1)','input_files':{'/secret':'eA=='}},
    {'run_id':'valid','source':'print(1)','input_files':{'main.py':'eA=='}},
    {'run_id':'valid','source':'print(1)','input_files':{'data.csv':'invalid!'}},
])
def test_launcher_rejects_untrusted_control_parameters(payload):
    with pytest.raises(ValueError):
        validate_job(payload)


def test_launcher_builds_fixed_isolated_command(tmp_path):
    command = build_container_command('deepanalyze-executor:1', tmp_path, 'da-job-fixed')
    assert command[0:2] == ['docker', 'run']
    assert command[command.index('--network') + 1] == 'none'
    assert command[command.index('--pull') + 1] == 'never'
    assert '--read-only' in command
    assert 'ALL' in command
    assert 'no-new-privileges' in command
    assert '/var/run/docker.sock' not in str(command)
    assert command[-2:] == ['-I', '/input/main.py']


def test_job_data_round_trip_and_immutability():
    raw = {'run_id':'run-1','source':'print(1)','input_files':{'data.csv':base64.b64encode(b'a,b\n1,2').decode()}}
    validated = validate_job(raw)
    assert validated['input_files']['data.csv'] == b'a,b\n1,2'
    assert isinstance(raw['input_files']['data.csv'], str)


def test_executor_missing_launcher_fails_closed(tmp_path):
    result = asyncio.run(IsolatedExecutor(tmp_path/'missing.sock').execute('run-1','print(1)'))
    assert result['status'] == 'unavailable'
    assert result['exit_code'] is None


def test_offline_dependency_recovery_never_launches_pip(tmp_path):
    root = Path(__file__).resolve().parents[2]
    spec = importlib.util.spec_from_file_location('dependency_recovery', root/'shared_dependency_recovery.py')
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    with patch.object(module.subprocess, 'run') as launch:
        result = module.install_missing_python_packages(['pandas'], str(tmp_path), {'DEEPANALYZE_OFFLINE':'1'})
    launch.assert_not_called()
    assert result['attempted'] is False
    assert result['success'] is False
    assert result['reason'] == 'offline_policy'


def bundle_module():
    root = Path(__file__).resolve().parents[2]
    spec = importlib.util.spec_from_file_location('offline_bundle', root/'scripts/offline_bundle.py')
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_bundle_checks_checksum_architecture_and_extra_files(tmp_path):
    module = bundle_module()
    (tmp_path/'image.tar').write_bytes(b'archive')
    module.write_manifest(tmp_path, platform='linux/amd64', image_ref='local:1')
    module.verify_manifest(tmp_path, expected_platform='linux/amd64')
    with pytest.raises(ValueError):
        module.verify_manifest(tmp_path, expected_platform='linux/arm64')
    (tmp_path/'image.tar').write_bytes(b'tampered')
    with pytest.raises(ValueError):
        module.verify_manifest(tmp_path)


def test_backup_requires_stopped_container(tmp_path):
    module = bundle_module()
    with patch.object(module.subprocess, 'check_output', return_value='[{"State":{"Running":true}}]'):
        with pytest.raises(ValueError, match='Stop'):
            module.backup_container('app', tmp_path/'backup')
    assert not (tmp_path/'backup').exists()


def test_restore_verifies_sqlite_and_preserves_existing_data(tmp_path):
    import json
    import sqlite3
    module = bundle_module()
    source = tmp_path/'backup'
    source.mkdir()
    for part in module.DATA_PARTS:
        (source/part).mkdir()
    with sqlite3.connect(source/'state'/'test.db') as conn:
        conn.execute('CREATE TABLE facts (id INTEGER)')
        conn.execute('INSERT INTO facts VALUES (3)')
    (source/'snapshot.json').write_text(json.dumps({'storage_schema':1,'image_id':'sha256:old',
        'image_ref':'local:1','files':module.inventory(source)}))
    target = tmp_path/'restored'
    result = module.restore_snapshot(source, target)
    assert result['image_id'] == 'sha256:old'
    with sqlite3.connect(target/'state'/'test.db') as conn:
        assert conn.execute('SELECT id FROM facts').fetchone() == (3,)
    with pytest.raises(ValueError, match='existing data'):
        module.restore_snapshot(source, target)


def test_bundle_rejects_symlink(tmp_path):
    module = bundle_module()
    (tmp_path/'link').symlink_to('/etc/passwd')
    with pytest.raises(ValueError, match='Symlinks'):
        module.inventory(tmp_path)
