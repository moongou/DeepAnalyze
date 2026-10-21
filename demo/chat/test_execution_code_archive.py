"""Original execution source archives must remain private and auditable."""

import hashlib
import json
import os
import stat
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest

sys.path = [str(Path(__file__).resolve().parent), *sys.path]

from execution_code_archive import CodeArchiveError, MAX_CODE_BYTES, save_execution_code


def save(root: Path, code: str, **overrides) -> dict:
    arguments = {
        "configs_root": root,
        "owner": "alice",
        "session": "session_1",
        "run_id": "run_1",
        "code": code,
        "round_index": 1,
        "block_index": 0,
        **overrides,
    }
    return save_execution_code(**arguments)


def test_saves_exact_original_utf8_bytes_hash_and_private_mode(tmp_path) -> None:
    code = "# 原始模型代码\r\nx=1; y=2  \nprint('你好')\r\n"

    result = save(tmp_path / "configs", code)

    digest = hashlib.sha256(code.encode("utf-8")).hexdigest()
    relative = (
        Path("task_execution_code") / "session_1" / "run_1" / f"r1-b0-{digest}.py"
    )
    target = tmp_path / "configs" / "alice" / relative
    assert result == {"raw_code_hash": digest, "raw_code_path": relative.as_posix()}
    assert target.read_bytes() == code.encode("utf-8")
    assert stat.S_IMODE(target.stat().st_mode) == 0o600
    assert stat.S_IMODE(target.parent.stat().st_mode) == 0o700
    assert list(target.parent.iterdir()) == [target]


def test_never_executes_archived_source(tmp_path) -> None:
    sentinel = tmp_path / "must-not-exist"
    code = f"from pathlib import Path\nPath({str(sentinel)!r}).touch()\n"

    save(tmp_path / "configs", code)

    assert not sentinel.exists()


def test_duplicate_archive_is_idempotent_without_replacing_existing_file(
    tmp_path,
) -> None:
    result = save(tmp_path, "x=1\n")
    target = tmp_path / "alice" / result["raw_code_path"]
    before = target.stat()

    duplicate = save(tmp_path, "x=1\n")

    assert duplicate == result
    assert target.stat().st_ino == before.st_ino
    assert target.stat().st_mtime_ns == before.st_mtime_ns


def test_accounts_sessions_runs_and_blocks_do_not_overwrite_each_other(
    tmp_path,
) -> None:
    result = save(tmp_path, "x=1\n")
    another_owner = save(tmp_path, "x=2\n", owner="bob")
    another_session = save(tmp_path, "x=3\n", session="session_2")
    another_run = save(tmp_path, "x=4\n", run_id="run_2")
    another_block = save(tmp_path, "x=5\n", block_index=1)

    for owner, metadata, code in (
        ("alice", result, b"x=1\n"),
        ("bob", another_owner, b"x=2\n"),
        ("alice", another_session, b"x=3\n"),
        ("alice", another_run, b"x=4\n"),
        ("alice", another_block, b"x=5\n"),
    ):
        assert (tmp_path / owner / metadata["raw_code_path"]).read_bytes() == code


@pytest.mark.parametrize("field", ["owner", "session", "run_id"])
@pytest.mark.parametrize(
    "invalid",
    [
        "",
        ".",
        "..",
        "../bob",
        "a/b",
        "a\\b",
        "/tmp",
        "a:b",
        "a\x00b",
        "a\nb",
        "a" * 129,
    ],
)
def test_invalid_path_components_are_rejected_before_any_write(
    tmp_path, field, invalid
) -> None:
    with pytest.raises(CodeArchiveError):
        save(tmp_path / "configs", "x=1\n", **{field: invalid})

    assert not (tmp_path / "configs").exists()


@pytest.mark.parametrize("field", ["round_index", "block_index"])
@pytest.mark.parametrize("invalid", [-1, True, 1.5, "1", None, 1000001])
def test_invalid_indices_are_rejected_before_any_write(
    tmp_path, field, invalid
) -> None:
    with pytest.raises(CodeArchiveError):
        save(tmp_path / "configs", "x=1\n", **{field: invalid})

    assert not (tmp_path / "configs").exists()


def test_chinese_account_and_zero_indices_are_valid(tmp_path) -> None:
    result = save(tmp_path, "", owner="用户_1", round_index=0, block_index=0)

    assert (tmp_path / "用户_1" / result["raw_code_path"]).read_bytes() == b""


@pytest.mark.parametrize("field", ["owner", "session", "run_id"])
@pytest.mark.parametrize(
    "identifier",
    [
        "alice@example.com",
        "alice+analysis",
        "用户+研究@example.com",
        ".alice",
        "+alice",
        "@alice",
        "-alice",
    ],
)
def test_ledger_compatible_safe_identifiers_archive_without_path_changes(
    tmp_path, field, identifier
) -> None:
    code = "private_business_value=1\n"

    result = save(tmp_path, code, **{field: identifier})

    owner = identifier if field == "owner" else "alice"
    target = tmp_path / owner / result["raw_code_path"]
    assert target.read_bytes() == code.encode("utf-8")
    assert identifier in target.parts


@pytest.mark.parametrize(
    "code",
    ["中" * (MAX_CODE_BYTES // 3 + 1), "x" * (MAX_CODE_BYTES + 1), "\ud800", None],
)
def test_invalid_or_oversized_source_is_rejected_without_logging(
    tmp_path, caplog, code
) -> None:
    with pytest.raises(CodeArchiveError):
        save(tmp_path / "configs", code)

    assert not (tmp_path / "configs").exists()
    assert "private_business_value" not in caplog.text


@pytest.mark.parametrize(
    "component", ["configs", "alice", "task_execution_code", "session_1", "run_1"]
)
def test_symlink_at_any_archive_directory_is_rejected(tmp_path, component) -> None:
    root = tmp_path / "configs"
    chain = (
        root,
        root / "alice",
        root / "alice" / "task_execution_code",
        root / "alice" / "task_execution_code" / "session_1",
        root / "alice" / "task_execution_code" / "session_1" / "run_1",
    )
    linked = next(path for path in chain if path.name == component)
    linked.parent.mkdir(parents=True, exist_ok=True)
    external = tmp_path / "external"
    external.mkdir()
    linked.symlink_to(external, target_is_directory=True)

    with pytest.raises(CodeArchiveError):
        save(root, "x=1\n")

    assert list(external.iterdir()) == []


def test_symlink_at_target_is_rejected_and_external_file_unchanged(tmp_path) -> None:
    code = "x=1\n"
    digest = hashlib.sha256(code.encode()).hexdigest()
    directory = tmp_path / "alice" / "task_execution_code" / "session_1" / "run_1"
    directory.mkdir(parents=True)
    external = tmp_path / "external.py"
    external.write_text("private_business_value", encoding="utf-8")
    target = directory / f"r1-b0-{digest}.py"
    target.symlink_to(external)

    with pytest.raises(CodeArchiveError):
        save(tmp_path, code)

    assert target.is_symlink()
    assert external.read_text() == "private_business_value"


def test_corrupted_existing_archive_is_rejected_and_retained(tmp_path) -> None:
    result = save(tmp_path, "x=1\n")
    target = tmp_path / "alice" / result["raw_code_path"]
    target.write_bytes(b"tampered")

    with pytest.raises(CodeArchiveError):
        save(tmp_path, "x=1\n")

    assert target.read_bytes() == b"tampered"


def test_atomic_replace_failure_cleans_temporary_file(tmp_path, monkeypatch) -> None:
    def fail(*args, **kwargs):
        raise OSError("disk error")

    monkeypatch.setattr(os, "replace", fail)

    with pytest.raises(CodeArchiveError):
        save(tmp_path, "private_business_value=1\n")

    assert list(tmp_path.rglob("*.py")) == []
    assert list(tmp_path.rglob("*.tmp")) == []


def test_concurrent_duplicate_archives_keep_single_complete_source(tmp_path) -> None:
    code = "# 并发证据\n" + "x=1\n" * 1000

    with ThreadPoolExecutor(max_workers=4) as pool:
        results = list(pool.map(lambda unused: save(tmp_path, code), range(8)))

    assert all(result == results[0] for result in results)
    targets = list(tmp_path.rglob("*.py"))
    assert len(targets) == 1
    assert targets[0].read_bytes() == code.encode("utf-8")
    assert list(tmp_path.rglob("*.tmp")) == []


def test_archive_read_and_publication_hold_exclusive_cross_process_directory_lock(
    tmp_path, monkeypatch
) -> None:
    import fcntl
    import execution_code_archive as archive

    original_existing = archive._existing_archive
    original_replace = os.replace

    def verify_exclusive_lock(directory_fd):
        descriptor = os.open(".", os.O_RDONLY | os.O_DIRECTORY, dir_fd=directory_fd)
        try:
            with pytest.raises(BlockingIOError):
                fcntl.flock(descriptor, fcntl.LOCK_EX | fcntl.LOCK_NB)
        finally:
            os.close(descriptor)

    def checked_existing(directory_fd, name, payload):
        verify_exclusive_lock(directory_fd)
        return original_existing(directory_fd, name, payload)

    def checked_replace(*args, **kwargs):
        verify_exclusive_lock(kwargs["dst_dir_fd"])
        return original_replace(*args, **kwargs)

    monkeypatch.setattr(archive, "_existing_archive", checked_existing)
    monkeypatch.setattr(os, "replace", checked_replace)

    result = save(tmp_path, "x=1\n")

    assert (tmp_path / "alice" / result["raw_code_path"]).read_bytes() == b"x=1\n"


def test_concurrent_processes_retain_one_published_inode(tmp_path) -> None:
    script = (
        "import json, sys\n"
        "from pathlib import Path\n"
        "from execution_code_archive import save_execution_code\n"
        "print('ready', flush=True)\n"
        "sys.stdin.readline()\n"
        "root = Path(sys.argv[1])\n"
        "result = save_execution_code(root, 'alice', 'session_1', 'run_1', 'x=1\\n', 1, 0)\n"
        "print(json.dumps({**result, 'inode': (root / 'alice' / result['raw_code_path']).stat().st_ino}))\n"
    )
    processes = [
        subprocess.Popen(
            [sys.executable, "-c", script, str(tmp_path)],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            env={**os.environ, "PYTHONPATH": str(Path(__file__).resolve().parent)},
        )
        for unused in range(6)
    ]
    try:
        assert all(
            process.stdout.readline().strip() == "ready" for process in processes
        )
        for process in processes:
            process.stdin.write("go\n")
            process.stdin.flush()
        outcomes = [process.communicate(timeout=15) for process in processes]
        assert all(process.returncode == 0 for process in processes)
        results = [json.loads(output) for output, error in outcomes]
        assert len({result["inode"] for result in results}) == 1
        assert len(list(tmp_path.rglob("*.py"))) == 1
        assert not list(tmp_path.rglob("*.tmp"))
    finally:
        for process in processes:
            if process.poll() is None:
                process.kill()
                process.wait()


def test_accepts_source_at_exact_byte_limit_without_truncation(tmp_path) -> None:
    code = "x" * MAX_CODE_BYTES

    result = save(tmp_path, code)

    assert (tmp_path / "alice" / result["raw_code_path"]).read_bytes() == code.encode()


def test_existing_unrelated_hardlink_is_rejected(tmp_path) -> None:
    result = save(tmp_path, "x=1\n")
    target = tmp_path / "alice" / result["raw_code_path"]
    os.link(target, tmp_path / "outside.py")

    with pytest.raises(CodeArchiveError):
        save(tmp_path, "x=1\n")

    assert target.read_bytes() == b"x=1\n"


def test_existing_insecure_archive_is_rejected_without_changing_permissions(
    tmp_path,
) -> None:
    result = save(tmp_path, "x=1\n")
    target = tmp_path / "alice" / result["raw_code_path"]
    target.chmod(0o644)

    with pytest.raises(CodeArchiveError):
        save(tmp_path, "x=1\n")

    assert stat.S_IMODE(target.stat().st_mode) == 0o644


def test_existing_fifo_is_rejected_without_blocking(tmp_path) -> None:
    code = "x=1\n"
    digest = hashlib.sha256(code.encode()).hexdigest()
    directory = tmp_path / "alice" / "task_execution_code" / "session_1" / "run_1"
    directory.mkdir(parents=True)
    os.mkfifo(directory / f"r1-b0-{digest}.py", mode=0o600)

    with pytest.raises(CodeArchiveError):
        save(tmp_path, code)
