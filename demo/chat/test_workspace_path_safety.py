"""Workspace routes must not provide a side door into account knowledge files."""

import ast
import asyncio
import io
import os
from pathlib import Path, PurePosixPath, PureWindowsPath
import re
import shutil
from typing import Any, Dict, List, Optional, Tuple

from fastapi import FastAPI, File, HTTPException, Query, UploadFile
import pytest


UNSAFE_COMPONENTS = (".", "..", "../configs/victim", "a/b", "a\\b", "C:\\secret", "a:b", "bad\x00name", "bad\nname")
UNSAFE_FILENAMES = ("", ".", "..", "../escape.csv", "a/b.csv", "a\\b.csv", "C:\\escape.csv", "a:b.csv", "bad\x00name", "bad\nname")


@pytest.fixture
def workspace_backend(tmp_path):
    """Execute the real helpers/routes without backend import-time servers or DBs."""
    names = {
        "canonicalize_username", "_validate_workspace_component", "get_session_workspace",
        "uniquify_path", "_workspace_upload_destination", "upload_files", "upload_to_dir",
    }
    source = (Path(__file__).parent / "backend.py").read_text(encoding="utf-8")
    functions = [node for node in ast.parse(source).body
                 if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name in names]
    namespace = {
        "__name__": "workspace_path_safety_test", "app": FastAPI(), "os": os, "Path": Path,
        "PurePosixPath": PurePosixPath, "PureWindowsPath": PureWindowsPath, "re": re,
        "shutil": shutil, "HTTPException": HTTPException, "Query": Query, "File": File,
        "UploadFile": UploadFile, "List": List, "Optional": Optional, "Dict": Dict,
        "Any": Any, "Tuple": Tuple, "WORKSPACE_BASE_DIR": str(tmp_path / "workspace"),
        "LEGACY_SUPERUSER_USERNAME_ALIASES": {"rainforgrain": "rfg"},
        "convert_to_utf8": lambda path, _: (path, "binary"),
        "_load_encoding_map_summary": lambda _: {"files": []},
        "_persist_encoding_map_entries": lambda _, entries: {"files": entries},
    }
    future = ast.ImportFrom(module="__future__", names=[ast.alias(name="annotations")], level=0)
    module = ast.fix_missing_locations(ast.Module(body=[future, *functions], type_ignores=[]))
    exec(compile(module, "backend-workspace-path-test", "exec"), namespace)
    return namespace


@pytest.mark.parametrize("username,session,user_dir,session_dir", [
    ("alice", "session-123", "alice", "session-123"),
    ("中文用户", "会话_123", "中文用户", "会话_123"),
    ("rainforgrain", "default", "rfg", "default"),
    ("alice", "", "alice", "default"),
    ("alice", None, "alice", "default"),
    ("", "session", "default", "session"),
])
def test_workspace_path_preserves_normal_and_legacy_session_behavior(workspace_backend, tmp_path, username, session, user_dir, session_dir):
    result = workspace_backend["get_session_workspace"](session, username)

    assert Path(result).resolve() == tmp_path / "workspace" / user_dir / session_dir
    assert Path(result).is_dir()


@pytest.mark.parametrize("component", UNSAFE_COMPONENTS)
@pytest.mark.parametrize("position", ["username", "session"])
def test_workspace_rejects_unsafe_components_before_creating_directories(workspace_backend, tmp_path, component, position):
    username, session = (component, "session") if position == "username" else ("alice", component)
    before = set(tmp_path.rglob("*"))

    with pytest.raises(HTTPException) as error:
        workspace_backend["get_session_workspace"](session, username)

    assert error.value.status_code == 400
    assert set(tmp_path.rglob("*")) == before


@pytest.mark.parametrize("position", ["username", "session"])
def test_workspace_rejects_absolute_components_without_creating_external_directories(workspace_backend, tmp_path, position):
    outside = tmp_path / "outside-must-not-be-created"
    username, session = (str(outside), "session") if position == "username" else ("alice", str(outside))

    with pytest.raises(HTTPException) as error:
        workspace_backend["get_session_workspace"](session, username)

    assert error.value.status_code == 400
    assert not outside.exists()


@pytest.mark.parametrize("position", ["username", "session"])
@pytest.mark.parametrize("dangling", [False, True])
def test_workspace_rejects_symlink_escape_without_touching_target(workspace_backend, tmp_path, position, dangling):
    workspace = tmp_path / "workspace"
    outside = tmp_path / "private-config"
    if not dangling:
        outside.mkdir()
        (outside / "knowledge.sqlite3").write_bytes(b"private knowledge")
    link = workspace / "alice" if position == "username" else workspace / "alice" / "session"
    link.parent.mkdir(parents=True)
    link.symlink_to(outside, target_is_directory=True)
    before = tuple(outside.rglob("*")) if outside.exists() else ()

    with pytest.raises(HTTPException) as error:
        workspace_backend["get_session_workspace"]("session", "alice")

    assert error.value.status_code == 400
    assert tuple(outside.rglob("*")) == before
    assert outside.exists() is (not dangling)


@pytest.mark.parametrize("filename", UNSAFE_FILENAMES)
def test_upload_destination_rejects_unsafe_filename(workspace_backend, tmp_path, filename):
    destination = tmp_path / "workspace" / "alice" / "session"
    destination.mkdir(parents=True)

    with pytest.raises(HTTPException) as error:
        workspace_backend["_workspace_upload_destination"](destination, filename)

    assert error.value.status_code == 400
    assert tuple(destination.iterdir()) == ()


@pytest.mark.parametrize("handler_name", ["upload_files", "upload_to_dir"])
@pytest.mark.parametrize("filename", UNSAFE_FILENAMES)
def test_both_upload_routes_reject_unsafe_filename(workspace_backend, handler_name, filename):
    upload = UploadFile(file=io.BytesIO(b"uploaded data"), filename=filename)
    kwargs = {"files": [upload], "session_id": "session", "username": "alice"}
    if handler_name == "upload_to_dir":
        kwargs = {**kwargs, "dir": ""}

    with pytest.raises(HTTPException) as error:
        asyncio.run(workspace_backend[handler_name](**kwargs))

    assert error.value.status_code == 400


@pytest.mark.parametrize("handler_name", ["upload_files", "upload_to_dir"])
@pytest.mark.parametrize("absolute", [False, True])
def test_upload_cannot_write_business_knowledge_through_filename(workspace_backend, tmp_path, handler_name, absolute):
    private_dir = tmp_path / "configs" / "victim" / "business_knowledge"
    private_dir.mkdir(parents=True)
    filename = str(private_dir / "knowledge.sqlite3") if absolute else "../../../configs/victim/business_knowledge/knowledge.sqlite3"
    upload = UploadFile(file=io.BytesIO(b"untrusted replacement"), filename=filename)
    kwargs = {"files": [upload], "session_id": "session", "username": "alice"}
    if handler_name == "upload_to_dir":
        kwargs = {**kwargs, "dir": ""}

    try:
        with pytest.raises(HTTPException) as error:
            asyncio.run(workspace_backend[handler_name](**kwargs))
        assert error.value.status_code == 400
    finally:
        assert tuple(private_dir.iterdir()) == ()


@pytest.mark.parametrize("handler_name", ["upload_files", "upload_to_dir"])
def test_upload_still_saves_normal_files_and_keeps_duplicates(workspace_backend, tmp_path, handler_name):
    kwargs = {"session_id": "session", "username": "alice"}
    if handler_name == "upload_to_dir":
        kwargs = {**kwargs, "dir": "nested"}
    first = UploadFile(file=io.BytesIO(b"original"), filename="业务表.csv")
    second = UploadFile(file=io.BytesIO(b"updated"), filename="业务表.csv")

    original = asyncio.run(workspace_backend[handler_name](files=[first], **kwargs))
    duplicate = asyncio.run(workspace_backend[handler_name](files=[second], **kwargs))

    workspace = tmp_path / "workspace" / "alice" / "session"
    first_path = workspace / original["files"][0]["path"]
    second_path = workspace / duplicate["files"][0]["path"]
    assert first_path.read_bytes() == b"original"
    assert second_path.read_bytes() == b"updated"
    assert first_path != second_path
