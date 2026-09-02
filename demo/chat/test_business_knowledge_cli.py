"""Administrator batch imports and portable offline migration CLI."""

import json
import os
from pathlib import Path
import subprocess
import sys
import gzip

import pytest
from openpyxl import Workbook

sys.path.insert(0, str(Path(__file__).resolve().parent))

from business_knowledge.cli import main  # noqa: E402


CSV = "表名,字段名,字段含义\nTRADE,TRADE_ID,贸易编号\n"


def invoke(capsys, *arguments):
    result = main(list(arguments))
    lines = tuple(json.loads(line) for line in capsys.readouterr().out.splitlines())
    return result, lines


def test_recursive_import_is_incremental_and_skips_symlinks(tmp_path, capsys):
    root = tmp_path / "kb"
    incoming = tmp_path / "incoming"
    (incoming / "nested").mkdir(parents=True)
    (incoming / "a.csv").write_text(CSV, encoding="utf-8")
    (incoming / "nested" / "b.csv").write_text(CSV, encoding="utf-8")
    (incoming / ".DS_Store").write_bytes(b"metadata")
    (incoming / "link.csv").symlink_to(incoming / "a.csv")
    code, lines = invoke(capsys, "--root", str(root), "import", str(incoming), "--namespace", "trade")
    assert code == 0 and lines[-1]["summary"]["imported"] == 2
    assert {line["source_path"] for line in lines[:-1]} == {"a.csv", "nested/b.csv"}
    repeated, progress = invoke(capsys, "--root", str(root), "import", str(incoming), "--namespace", "trade")
    assert repeated == 0 and progress[-1]["summary"]["unchanged"] == 2


def test_bad_file_does_not_abort_batch_and_returns_nonzero(tmp_path, capsys):
    incoming = tmp_path / "incoming"
    incoming.mkdir()
    (incoming / "good.csv").write_text(CSV, encoding="utf-8")
    (incoming / "bad.xlsx").write_bytes(b"broken")
    (incoming / "alien.exe").write_bytes(b"MZ")
    code, lines = invoke(capsys, "--root", str(tmp_path / "kb"), "import", str(incoming))
    assert code == 1
    assert lines[-1]["summary"]["imported"] == 1
    assert lines[-1]["summary"]["failed"] == 2
    assert all(line["error"] for line in lines[:-1] if line["status"] == "failed")


def test_cli_auto_mode_uses_configured_llm_only_for_ambiguous_spreadsheet(tmp_path, capsys, monkeypatch):
    from business_knowledge import cli
    from business_knowledge.interpretation import LLMLayoutInterpreter

    workbook = Workbook()
    workbook.active.append(["甲", "乙", "丙"])
    workbook.active.append(["T_ORDER", "ORDER_ID", "BIGINT"])
    source = tmp_path / "ambiguous.xlsx"
    workbook.save(source)
    workbook.close()
    calls = []

    def completion(_system, _profile):
        calls.append(True)
        return json.dumps({"sheets": [{
            "sheet_name": "Sheet", "layout_type": "fields", "header_row": 1,
            "column_roles": {"0": "table_name", "1": "field_name", "2": "data_type"},
            "confidence": 0.9,
        }]})

    monkeypatch.setattr(cli, "openai_interpreter", lambda _: LLMLayoutInterpreter(completion, "cli-test"))
    code, lines = invoke(capsys, "--root", str(tmp_path / "kb"), "import", str(source), "--understanding", "auto")

    assert code == 0 and calls and lines[0]["status"] == "imported"


def test_stats_search_backup_and_restore_commands(tmp_path, capsys):
    path = tmp_path / "schema.csv"
    path.write_text(CSV, encoding="utf-8")
    root = str(tmp_path / "kb")
    assert invoke(capsys, "--root", root, "import", str(path))[0] == 0
    code, lines = invoke(capsys, "--root", root, "stats")
    assert code == 0 and lines[0]["documents"] == 1
    code, lines = invoke(capsys, "--root", root, "search", "TRADE_ID", "--limit", "1")
    assert code == 0 and len(lines[0]["results"]) == 1
    backup = str(tmp_path / "portable.sqlite3")
    assert invoke(capsys, "--root", root, "backup", backup)[0] == 0
    restored = str(tmp_path / "restored")
    assert invoke(capsys, "--root", restored, "restore", backup)[0] == 0
    code, lines = invoke(capsys, "--root", restored, "search", "贸易")
    assert code == 0 and lines[0]["results"]
    assert invoke(capsys, "--root", root, "backup", backup)[0] != 0


def test_missing_input_and_symlink_directory_are_rejected(tmp_path, capsys):
    root = str(tmp_path / "kb")
    assert invoke(capsys, "--root", root, "import", str(tmp_path / "missing"))[0] != 0
    linked = tmp_path / "link"
    linked.symlink_to(tmp_path, target_is_directory=True)
    assert invoke(capsys, "--root", root, "import", str(linked))[0] != 0


def test_python_module_entrypoint_has_no_external_service_dependencies(tmp_path):
    environment = {**os.environ, "PYTHONPATH": str(Path(__file__).resolve().parent)}
    result = subprocess.run(
        [sys.executable, "-m", "business_knowledge", "--root", str(tmp_path / "kb"), "stats"],
        env=environment, text=True, capture_output=True, timeout=10, check=False,
    )
    assert result.returncode == 0, result.stderr
    assert json.loads(result.stdout)["entries"] == 0
    assert not (tmp_path / "kb").exists()


def test_import_directory_does_not_import_its_own_knowledge_store(tmp_path, capsys):
    (tmp_path / "schema.csv").write_text(CSV, encoding="utf-8")
    root = str(tmp_path / "knowledge")
    assert invoke(capsys, "--root", root, "import", str(tmp_path))[0] == 0
    code, lines = invoke(capsys, "--root", root, "import", str(tmp_path))
    assert code == 0 and lines[-1]["summary"]["total"] == 1
    assert lines[-1]["summary"]["unchanged"] == 1


def test_unreadable_subdirectory_does_not_cancel_remaining_files(tmp_path, capsys, monkeypatch):
    from business_knowledge import cli

    incoming = tmp_path / "incoming"
    blocked = incoming / "blocked"
    blocked.mkdir(parents=True)
    (incoming / "good.csv").write_text(CSV, encoding="utf-8")
    original_scandir = cli.os.scandir

    def blocked_scandir(path):
        if not isinstance(path, int) and Path(path) == blocked:
            raise PermissionError("private internal filesystem location")
        return original_scandir(path)

    monkeypatch.setattr(cli.os, "scandir", blocked_scandir)
    code, lines = invoke(capsys, "--root", str(tmp_path / "kb"), "import", str(incoming))
    assert code == 1 and lines[-1]["summary"]["failed"] == 1
    assert lines[-1]["summary"]["imported"] == 1


def package_bundle(tmp_path, *options):
    """Run the real packaging script with a shell-scoped Docker test double."""
    mock = tmp_path / "docker-mock.sh"
    mock.write_text('''docker() {
      case "$*" in
        *"--format {{.Os}}"*) printf 'linux\\n' ;;
        *"--format {{.Architecture}}"*) printf 'amd64\\n' ;;
        "save "*) printf 'synthetic-docker-image' ;;
        *) return 0 ;;
      esac
    }
    ''', encoding="utf-8")
    repository = Path(__file__).resolve().parents[2]
    return subprocess.run(
        ["bash", str(repository / "scripts/package_local_docker_bundle.sh"),
         "--skip-build", "--output-dir", str(tmp_path / "bundle"), *options],
        env={**os.environ, "BASH_ENV": str(mock), "DEEPANALYZE_PYTHON_BIN": sys.executable},
        text=True, capture_output=True, timeout=20, check=False,
    )


def test_docker_bundle_includes_restorable_knowledge_without_account_secrets(tmp_path):
    from business_knowledge.store import KnowledgeStore

    root = tmp_path / "user" / "business_knowledge"
    source = tmp_path / "schema.csv"
    source.write_text(CSV, encoding="utf-8")
    KnowledgeStore(root).ingest_file(source, namespace="海关")
    (root.parent / "model.json").write_text('{"api_key":"never-package-this-secret"}')
    result = package_bundle(tmp_path, "--knowledge-root", str(root))
    assert result.returncode == 0, result.stderr
    bundle = tmp_path / "bundle"
    metadata = json.loads((bundle / "bundle-metadata.json").read_text())
    assert metadata["knowledge_backup"] == "knowledge.sqlite3.gz"
    backup = bundle / "knowledge.sqlite3.gz"
    assert b"never-package-this-secret" not in gzip.decompress(backup.read_bytes())
    restored = KnowledgeStore(tmp_path / "restored")
    restored.restore(backup)
    assert restored.search("TRADE_ID")[0]["namespace"] == "海关"
    assert (bundle / "BUSINESS_KNOWLEDGE_GUIDE.md").is_file()
    assert (bundle / "knowledge.sqlite3.gz.sha256").read_text().strip().endswith("  knowledge.sqlite3.gz")


def test_docker_bundle_checksums_are_portable_and_config_volume_survives_recreation(tmp_path):
    import hashlib

    result = package_bundle(tmp_path)
    assert result.returncode == 0, result.stderr
    bundle = tmp_path / "bundle"
    metadata = json.loads((bundle / "bundle-metadata.json").read_text())
    archive = bundle / metadata["archive"]
    assert gzip.decompress(archive.read_bytes()) == b"synthetic-docker-image"
    checksum = (bundle / (archive.name + ".sha256")).read_text().strip()
    assert checksum == f"{hashlib.sha256(archive.read_bytes()).hexdigest()}  {archive.name}"
    assert metadata["knowledge_backup"] is None
    for name in ("load-and-run.sh", "load-and-run.ps1"):
        assert "source=deepanalyze-configs,target=/app/demo/chat/configs" in (bundle / name).read_text()


def test_docker_bundle_refuses_to_overwrite_an_existing_knowledge_backup(tmp_path):
    bundle = tmp_path / "bundle"
    bundle.mkdir()
    backup = bundle / "knowledge.sqlite3"
    backup.write_bytes(b"existing-knowledge")
    result = package_bundle(tmp_path)
    assert result.returncode != 0
    assert backup.read_bytes() == b"existing-knowledge"


def test_docker_bundle_rejects_a_missing_knowledge_root_instead_of_exporting_an_empty_database(tmp_path):
    result = package_bundle(tmp_path, "--knowledge-root", str(tmp_path / "misspelled-root"))
    assert result.returncode != 0
    assert not (tmp_path / "bundle" / "knowledge.sqlite3").exists()
    assert not (tmp_path / "bundle" / "knowledge.sqlite3.gz").exists()
