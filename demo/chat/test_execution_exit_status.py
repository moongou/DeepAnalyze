"""Exercise real executor wrappers with fake subprocesses, never a business query."""
import ast
import os
from pathlib import Path
import subprocess
import sys
import tempfile
from types import SimpleNamespace

import pytest


def executor(language, result):
    name = 'execute_code_safe' if language == 'python' else 'execute_r_code_safe'
    source = ast.parse(Path(__file__).with_name('backend.py').read_text())
    function = next(node for node in source.body if isinstance(node, ast.FunctionDef) and node.name == name)
    def run(*args, **kwargs):
        if isinstance(result, Exception):
            raise result
        return result
    def no_r_home(*args, **kwargs):
        raise RuntimeError('no R probe in tests')
    environment = dict(os=os, sys=sys, tempfile=tempfile, __file__=__file__,
        subprocess=SimpleNamespace(run=run, check_output=no_r_home, TimeoutExpired=subprocess.TimeoutExpired),
        shutil=SimpleNamespace(which=lambda _: '/test/Rscript'),
        _prepare_python_code_for_execution=lambda code: code,
        _ensure_runtime_cli_shims=lambda *_: None)
    exec(compile(ast.fix_missing_locations(ast.Module(body=[function], type_ignores=[])), '<executor>', 'exec'), environment)
    return environment[name]


@pytest.mark.parametrize('language', ['python', 'r'])
def test_nonzero_exit_never_becomes_success_even_after_output(tmp_path, language):
    result = SimpleNamespace(returncode=1, stdout='清单已保存\n', stderr='')
    output = executor(language, result)('print(1)', str(tmp_path))
    assert 'Error]' in output and 'exit code 1' in output
    assert '清单已保存' in output


@pytest.mark.parametrize('language', ['python', 'r'])
def test_zero_exit_preserves_normal_output(tmp_path, language):
    result = SimpleNamespace(returncode=0, stdout='ok\n', stderr='')
    assert executor(language, result)('print(1)', str(tmp_path)) == 'ok\n'


@pytest.mark.parametrize('language', ['python', 'r'])
def test_timeout_is_explicit(tmp_path, language):
    output = executor(language, subprocess.TimeoutExpired('test', 1))('print(1)', str(tmp_path))
    assert 'Timeout]' in output
