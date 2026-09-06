from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_parquet_is_pinned_and_preflighted():
    assert 'pyarrow==22.0.0' in (ROOT / 'requirements_python.txt').read_text()
    recipe = (ROOT / 'docker/Dockerfile.local').read_text()
    assert '--only-binary=pyarrow' in recipe
    assert 'parquet_smoke.py' in recipe


def test_dependencies_cache_before_application_copy():
    recipe = (ROOT / 'docker/Dockerfile.local').read_text()
    assert recipe.index('npm ci') < recipe.index('COPY . /app/')
    assert '--mount=type=cache' in recipe


def test_bundle_targets_arm64_and_checks_export_architecture():
    script = (ROOT / 'scripts/package_local_docker_bundle.sh').read_text()
    assert 'PLATFORM="linux/arm64"' in script
    assert 'Image platform does not match requested target' in script
    assert '--platform "$IMAGE_OS/$IMAGE_ARCH"' in script
    assert (ROOT / 'docker/OFFLINE_OPERATIONS.md').exists()


def test_skip_build_rejects_wrong_arch_before_export(tmp_path):
    import subprocess
    script = ROOT / 'scripts/package_local_docker_bundle.sh'
    # Function exported to bash is independent from the script's PATH bootstrap.
    command = '''docker() {
      case "$*" in
        *'{{.Os}}'*) echo linux;;
        *'{{.Architecture}}'*) echo amd64;;
        'image inspect '*) return 0;;
        *) echo unexpected-docker-call >&2; return 99;;
      esac
    }
    export -f docker
    bash "$1" --skip-build --output-dir "$2"
    '''
    result = subprocess.run(['bash', '-c', command, 'test', str(script), str(tmp_path / 'bundle')],
                            text=True, capture_output=True)
    assert result.returncode == 1
    assert 'Image platform does not match requested target' in result.stderr
    assert 'unexpected-docker-call' not in result.stderr
    assert not tuple((tmp_path / 'bundle').glob('*.tar.gz'))


def test_runtime_state_is_not_shipped_in_image():
    assert 'demo/chat/state/' in (ROOT / '.dockerignore').read_text().splitlines()


def test_legacy_build_script_matches_local_dockerfile_runtime():
    script = (ROOT / 'docker/build_image.sh').read_text()
    assert 'BASE_IMAGE_DEFAULT="python:3.12-bookworm"' in script
    assert 'DOCKER_BUILDKIT=1' in script


def test_entrypoint_rejects_internal_port_override_before_startup():
    import os
    import subprocess
    result = subprocess.run(['bash', str(ROOT / 'docker/local-entrypoint.sh')],
                            env={**os.environ, 'DEEPANALYZE_API_PORT': '9200'},
                            text=True, capture_output=True)
    assert result.returncode == 1
    assert '8200' in result.stderr and '宿主' in result.stderr
    assert 'mkdir' not in result.stderr
