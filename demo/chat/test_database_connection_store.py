"""Database connection settings survive invalid files, failed writes and concurrent edits."""
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
import json
from pathlib import Path
import time

import pytest

import database_connection_store as store


@pytest.fixture
def root_for(tmp_path):
    return lambda owner: tmp_path / owner


def connection(identifier="source-a"):
    return {"id": identifier, "dbType": "sqlite", "config": {"database": "sample.sqlite"}}


def test_missing_file_uses_independent_default_without_creating_file(root_for):
    default = {"connections": [], "metadata": {"version": 1}}
    first = store.read_config(root_for, "alice", default=default)
    assert first == default and first is not default and first["metadata"] is not default["metadata"]
    assert not Path(root_for("alice")).exists()


def test_read_and_atomic_write_preserve_legacy_and_unknown_fields(root_for):
    data = {"connections": [connection(), {"dbType": "sqlite", "config": {"database": "legacy.sqlite"}}],
            "metadata": {"version": 2}}
    original = deepcopy(data)
    path = store.write_config(root_for, "alice", store.FILENAME, data)
    assert Path(path).name == store.FILENAME
    assert store.read_config(root_for, "alice") == data
    assert data == original
    assert not list(Path(root_for("alice")).glob("*.tmp"))


@pytest.mark.parametrize("payload", [b"{broken", b"[]", b'{"connections":{}}',
    b'{"connections":[3]}', b'{"connections":[{"id":"a","config":null}]}',
    b'{"connections":[{"id":12,"config":{}}]}', b'{"connections":[],"bad":NaN}', b"\xff"])
def test_corrupt_settings_raise_instead_of_becoming_empty(root_for, payload):
    directory = root_for("alice")
    directory.mkdir()
    path = directory / store.FILENAME
    path.write_bytes(payload)
    with pytest.raises(store.DatabaseConnectionStoreError):
        store.read_config(root_for, "alice", default={"connections": []})
    assert path.read_bytes() == payload


@pytest.mark.parametrize("filename", ["other.json", "../database_connections.json", "database_connections.json.tmp"])
def test_only_database_connection_filename_is_allowed(root_for, filename):
    with pytest.raises(ValueError):
        store.read_config(root_for, "alice", filename)
    with pytest.raises(ValueError):
        store.write_config(root_for, "alice", filename, {"connections": []})


@pytest.mark.parametrize("owner", ["", ".", "..", " .. ", " alice ", "../bob", "alice/bob", "alice\\bob", "a\x00b"])
def test_unsafe_account_segments_are_rejected(root_for, owner):
    with pytest.raises(ValueError):
        store.read_config(root_for, owner)


@pytest.mark.parametrize("failure", ["replace", "fsync"])
def test_failed_save_preserves_old_file_and_cleans_temporary(root_for, monkeypatch, failure):
    path = Path(store.write_config(root_for, "alice", store.FILENAME, {"connections": [connection()]}))
    previous = path.read_bytes()
    monkeypatch.setattr(store.os, failure, lambda *args, **kwargs: (_ for _ in ()).throw(OSError("disk failure")))
    with pytest.raises(store.DatabaseConnectionStoreError):
        store.write_config(root_for, "alice", store.FILENAME, {"connections": [connection("new") ]})
    assert path.read_bytes() == previous
    assert sorted(item.name for item in path.parent.iterdir()) == [store.FILENAME]


def test_file_and_account_symlinks_are_rejected(root_for, tmp_path):
    external = tmp_path / "external.json"
    external.write_text('{"connections":[]}')
    root_for("alice").mkdir()
    (root_for("alice") / store.FILENAME).symlink_to(external)
    for operation in (lambda: store.read_config(root_for, "alice"),
                      lambda: store.write_config(root_for, "alice", store.FILENAME, {"connections": []})):
        with pytest.raises(store.DatabaseConnectionStoreError):
            operation()
    root_for("bob").symlink_to(root_for("alice"), target_is_directory=True)
    with pytest.raises(store.DatabaseConnectionStoreError):
        store.read_config(root_for, "bob")


def test_upsert_and_delete_are_immutable_and_preserve_account_metadata(root_for):
    previous = {"connections": [connection(), connection("keep")], "metadata": {"version": 3}}
    before = deepcopy(previous)
    saved = []
    def load(owner, filename, default):
        assert owner == "alice" and filename == store.FILENAME
        return previous
    def save(owner, filename, data):
        saved.append(data)
        return "saved-path"
    replacement = {**connection(), "label": "更新"}
    updated = store.update_connection("alice", replacement, load, save)
    assert updated == {"connection": replacement, "path": "saved-path"}
    assert saved[-1]["connections"] == [replacement, connection("keep")]
    assert saved[-1]["metadata"] == previous["metadata"]
    assert previous == before and replacement == updated["connection"]
    removed = store.delete_connection("alice", "source-a", load, save)
    assert removed == {"deleted": True, "path": "saved-path"}
    assert saved[-1]["connections"] == [connection("keep")]
    assert previous == before


def test_new_connection_without_id_gets_a_stable_returned_id(root_for):
    draft = {"dbType": "sqlite", "config": {"database": "new.sqlite"}}
    def load(owner, filename, default):
        return default
    saved = []
    def save(owner, filename, data):
        saved.append(data)
        return "saved-path"
    result = store.update_connection("alice", draft, load, save)
    assert result["connection"]["id"] and "id" not in draft
    assert saved[0]["connections"][0] == result["connection"]


def test_delete_unknown_id_leaves_configuration_unchanged(root_for):
    previous = {"connections": [connection()]}
    saved = []
    result = store.delete_connection("alice", "missing", lambda *args: previous,
                                     lambda owner, filename, data: saved.append(data) or "saved-path")
    assert not result["deleted"]
    assert saved == []


def test_concurrent_upserts_and_delete_do_not_lose_changes():
    current = {"connections": [connection("remove"), connection("keep")]}
    def load(owner, filename, default):
        snapshot = deepcopy(current)
        time.sleep(0.002)
        return snapshot
    def save(owner, filename, data):
        nonlocal current
        current = deepcopy(data)
        return "saved-path"
    with ThreadPoolExecutor(max_workers=8) as pool:
        futures = [pool.submit(store.update_connection, "alice", connection(f"new-{index}"), load, save)
                   for index in range(24)]
        futures.append(pool.submit(store.delete_connection, "alice", "remove", load, save))
        for future in futures:
            future.result()
    assert {item["id"] for item in current["connections"]} == {"keep", *(f"new-{index}" for index in range(24))}


def test_invalid_update_never_overwrites_existing_settings():
    saved = []
    for invalid in (None, [], {"id": "x"}, {"id": "x", "config": None}):
        with pytest.raises((ValueError, store.DatabaseConnectionStoreError)):
            store.update_connection("alice", invalid, lambda *args: {"connections": []},
                                    lambda *args: saved.append(args))
    assert not saved


def test_update_uses_strict_read_so_corruption_cannot_erase_previous_bytes(root_for):
    directory = root_for("alice")
    directory.mkdir()
    path = directory / store.FILENAME
    path.write_text("{broken")
    def load(owner, filename, default):
        return store.read_config(root_for, owner, filename, default)
    def save(owner, filename, data):
        return store.write_config(root_for, owner, filename, data)
    with pytest.raises(store.DatabaseConnectionStoreError):
        store.update_connection("alice", connection("new"), load, save)
    with pytest.raises(store.DatabaseConnectionStoreError):
        store.delete_connection("alice", "old", load, save)
    assert path.read_text() == "{broken"


def test_duplicate_ids_and_oversized_files_are_explicit(root_for, monkeypatch):
    with pytest.raises(store.DatabaseConnectionStoreError):
        store.write_config(root_for, "alice", store.FILENAME, {"connections": [connection(), connection()]})
    monkeypatch.setattr(store, "MAX_CONFIG_BYTES", 20)
    with pytest.raises(store.DatabaseConnectionStoreError):
        store.write_config(root_for, "alice", store.FILENAME, {"connections": [connection()]})
    root_for("alice").mkdir()
    (root_for("alice") / store.FILENAME).write_text(json.dumps({"connections": [connection()]}))
    with pytest.raises(store.DatabaseConnectionStoreError):
        store.read_config(root_for, "alice")


def test_unserializable_values_and_empty_ids_fail_before_write(root_for):
    for config in ({"extra": object()}, {"extra": float("inf")}):
        with pytest.raises(store.DatabaseConnectionStoreError):
            store.write_config(root_for, "alice", store.FILENAME, {"connections": [], **config})
    for identifier in ("", " ", 1):
        with pytest.raises(ValueError):
            store.update_connection("alice", {**connection(), "id": identifier}, lambda *args: {}, lambda *args: None)
    for identifier in ("", None, 1):
        with pytest.raises(ValueError):
            store.delete_connection("alice", identifier, lambda *args: {}, lambda *args: None)
