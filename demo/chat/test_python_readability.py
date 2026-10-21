"""Display-only formatting must never execute or replace analysis source."""

import ast
import hashlib
import json
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

sys.path = [str(Path(__file__).resolve().parent), *sys.path]

import python_readability as readability


def assert_fallback(result: dict, code: str, status: str) -> None:
    assert result["original_code"] == code
    assert result["formatted_code"] == code
    assert result["original_hash"] == result["formatted_hash"]
    assert result["changed"] is False
    assert result["status"] == status


def mock_worker(monkeypatch, payload, returncode: int = 0) -> None:
    completed = SimpleNamespace(
        returncode=returncode, stdout=json.dumps(payload).encode()
    )
    monkeypatch.setattr(
        readability.subprocess, "run", lambda *args, **kwargs: completed
    )


def test_formats_semicolons_indentation_and_long_calls_without_changing_source() -> (
    None
):
    code = (
        "# 读取数据\nvalues=[1,2,3]; total=sum(values)\n"
        "if total: print(total); print('中文')\n"
        "result=dict(first_business_measurement=total,"
        "second_business_measurement=values,third_business_measurement='00123')\n"
    )

    result = readability.format_python_for_display(code)

    assert result["status"] == "formatted"
    assert result["changed"] is True
    assert result["original_code"] == code
    assert "values = [1, 2, 3]\ntotal = sum(values)" in result["formatted_code"]
    assert "if total:\n    print(total)\n    print('中文')" in result["formatted_code"]
    assert "result = dict(\n" in result["formatted_code"]
    assert ast.dump(ast.parse(code)) == ast.dump(ast.parse(result["formatted_code"]))
    assert result["formatter_version"] == readability.BLACK_VERSION
    assert result["original_hash"] == hashlib.sha256(code.encode()).hexdigest()
    assert result["formatted_hash"] != result["original_hash"]


def test_repeated_formatting_is_identical() -> None:
    first = readability.format_python_for_display("x=1; y=2\n")

    second = readability.format_python_for_display(first["formatted_code"])

    assert second["status"] == "unchanged"
    assert second["changed"] is False
    assert second["formatted_code"] == first["formatted_code"]


def test_display_line_width_preserves_a_complete_call_between_89_and_100_columns() -> (
    None
):
    code = 'result = summarize(first=monthly_revenue, second=monthly_volume, third=monthly_margin, label="同比")\n'
    assert 88 < len(code.rstrip("\n")) <= 100

    result = readability.format_python_for_display(code)

    assert result["status"] == "unchanged"
    assert result["formatted_code"] == code


def test_preserves_multiline_string_bytes_and_never_executes_source(tmp_path) -> None:
    sentinel = tmp_path / "must-not-exist.txt"
    code = (
        "from pathlib import Path\n"
        f"Path({str(sentinel)!r}).write_text('executed')\n"
        "text = '''首行\n  00123; 保留  空格\n尾行'''\n"
    )

    result = readability.format_python_for_display(code)

    assert result["status"] in {"formatted", "unchanged"}
    assert "'''首行\n  00123; 保留  空格\n尾行'''" in result["formatted_code"]
    assert not sentinel.exists()


@pytest.mark.parametrize("code", ["", " \t\n"])
def test_empty_source_skips_worker(monkeypatch, code: str) -> None:
    def unexpected(*args, **kwargs):
        pytest.fail("empty input must not start a formatter")

    monkeypatch.setattr(readability.subprocess, "run", unexpected)

    assert_fallback(readability.format_python_for_display(code), code, "empty")


@pytest.mark.parametrize("code", ["if True:\n", 'print("半段', "%matplotlib inline\n"])
def test_incomplete_or_non_python_source_falls_back(code: str) -> None:
    assert_fallback(readability.format_python_for_display(code), code, "invalid_syntax")


def test_limits_utf8_bytes_before_starting_worker(monkeypatch) -> None:
    code = "#" + "中" * (readability.MAX_CODE_BYTES // 3 + 1)

    def unexpected(*args, **kwargs):
        pytest.fail("oversized input must not start a formatter")

    monkeypatch.setattr(readability.subprocess, "run", unexpected)

    assert_fallback(readability.format_python_for_display(code), code, "too_large")


def test_timeout_falls_back_and_source_is_only_sent_to_stdin(monkeypatch) -> None:
    code = "private_business_value=123\n"

    def timeout(command, **kwargs):
        assert command[1] == "-I"
        assert code not in " ".join(command)
        assert kwargs["input"] == code.encode("utf-8")
        assert kwargs["timeout"] == readability.FORMAT_TIMEOUT_SECONDS
        assert kwargs["stderr"] == subprocess.DEVNULL
        assert kwargs["shell"] is False
        assert kwargs["env"]["TMPDIR"] == kwargs["cwd"]
        assert Path(kwargs["cwd"]).is_dir()
        raise subprocess.TimeoutExpired(command, kwargs["timeout"])

    monkeypatch.setattr(readability.subprocess, "run", timeout)

    assert_fallback(readability.format_python_for_display(code), code, "timeout")


@pytest.mark.parametrize(
    "failure", [OSError("unavailable"), RuntimeError("worker failed")]
)
def test_process_failure_falls_back_without_logging_source(
    monkeypatch, caplog, failure
) -> None:
    code = "private_business_value=123\n"

    def fail(*args, **kwargs):
        raise failure

    monkeypatch.setattr(readability.subprocess, "run", fail)

    assert_fallback(readability.format_python_for_display(code), code, "error")
    assert code not in caplog.text


@pytest.mark.parametrize("status", ["unavailable", "invalid_syntax", "unsafe", "error"])
def test_worker_failures_preserve_original_code(monkeypatch, status: str) -> None:
    code = "x=1\n"
    mock_worker(monkeypatch, {"status": status, "formatted_code": "changed"})

    assert_fallback(readability.format_python_for_display(code), code, status)


@pytest.mark.parametrize(
    "payload",
    [None, [], {"status": "arbitrary"}, {"status": "formatted", "formatted_code": 42}],
)
def test_malformed_worker_payload_falls_back(monkeypatch, payload) -> None:
    code = "x=1\n"
    mock_worker(monkeypatch, payload)

    assert_fallback(readability.format_python_for_display(code), code, "error")


def test_abnormal_worker_exit_falls_back(monkeypatch) -> None:
    code = "x=1\n"
    mock_worker(monkeypatch, {}, returncode=1)

    assert_fallback(readability.format_python_for_display(code), code, "error")


def test_invalid_worker_json_falls_back(monkeypatch) -> None:
    code = "x=1\n"
    monkeypatch.setattr(
        readability.subprocess,
        "run",
        lambda *args, **kwargs: SimpleNamespace(returncode=0, stdout=b"invalid json"),
    )

    assert_fallback(readability.format_python_for_display(code), code, "error")


def test_non_string_input_is_rejected() -> None:
    with pytest.raises(TypeError):
        readability.format_python_for_display(None)


def test_unencodable_source_falls_back() -> None:
    code = "name='\ud800'\n"

    assert_fallback(readability.format_python_for_display(code), code, "invalid_syntax")


def test_worker_checks_ast_equivalence_even_if_formatter_claims_success(
    monkeypatch,
) -> None:
    import black

    monkeypatch.setattr(
        black, "format_file_contents", lambda *args, **kwargs: "x = 2\n"
    )

    result = readability._format_in_worker("x=1\n")

    assert result["status"] == "unsafe"


def test_worker_rejects_unstable_formatting(monkeypatch) -> None:
    import black

    candidates = iter(["x = 1\n", "x  = 1\n"])
    monkeypatch.setattr(
        black, "format_file_contents", lambda *args, **kwargs: next(candidates)
    )

    result = readability._format_in_worker("x=1\n")

    assert result["status"] == "unsafe"


def test_worker_requires_pinned_version(monkeypatch) -> None:
    import black

    monkeypatch.setattr(black, "__version__", "unexpected")

    assert readability._format_in_worker("x=1\n")["status"] == "unavailable"


def test_missing_black_falls_back(monkeypatch) -> None:
    monkeypatch.setitem(sys.modules, "black", None)

    assert readability._format_in_worker("x=1\n")["status"] == "unavailable"


@pytest.mark.parametrize(
    "code, status", [("x=1\n", "formatted"), ("x = 1\n", "unchanged")]
)
def test_worker_formats_complete_source_and_accepts_unchanged_input(
    code, status
) -> None:
    result = readability._format_in_worker(code)

    assert result["status"] == status
    assert result["formatted_code"] == "x = 1\n"


def test_worker_rejects_partial_syntax_before_importing_formatter(monkeypatch) -> None:
    monkeypatch.setitem(sys.modules, "black", None)

    assert readability._format_in_worker("if True:\n")["status"] == "invalid_syntax"


@pytest.mark.parametrize(
    "kind, status", [("parser", "invalid_syntax"), ("internal", "error")]
)
def test_worker_formatter_exceptions_are_reported_without_source(
    monkeypatch, kind, status
) -> None:
    import black

    def fail(*args, **kwargs):
        if kind == "parser":
            raise black.InvalidInput("private input must not leak")
        raise RuntimeError("private input must not leak")

    monkeypatch.setattr(black, "format_file_contents", fail)

    assert readability._format_in_worker("x=1\n") == {"status": status}


def test_worker_rejects_excessively_expanded_source(monkeypatch) -> None:
    import black

    expanded = "#" + "x" * readability.MAX_FORMATTED_BYTES
    monkeypatch.setattr(black, "format_file_contents", lambda *args, **kwargs: expanded)

    assert readability._format_in_worker("x=1\n")["status"] == "unsafe"


def test_rejects_excessive_worker_response(monkeypatch) -> None:
    code = "x=1\n"
    monkeypatch.setattr(
        readability.subprocess,
        "run",
        lambda *args, **kwargs: SimpleNamespace(
            returncode=0,
            stdout=b"x" * (readability.MAX_WORKER_RESPONSE_BYTES + 1),
        ),
    )

    assert_fallback(readability.format_python_for_display(code), code, "unsafe")


@pytest.mark.parametrize("version", [None, "unexpected"])
def test_rejects_unverified_formatter_version_in_response(monkeypatch, version) -> None:
    code = "x=1\n"
    mock_worker(
        monkeypatch,
        {
            "status": "formatted",
            "formatted_code": "x = 1\n",
            "formatter_version": version,
        },
    )

    assert_fallback(readability.format_python_for_display(code), code, "unsafe")


def test_worker_diagnostic_files_are_cleaned_on_failure(monkeypatch) -> None:
    code = "x=1\n"
    created = []

    def fail(*args, **kwargs):
        nonlocal created
        diagnostic = Path(kwargs["cwd"]) / "black-error.log"
        diagnostic.write_text(code, encoding="utf-8")
        created = [*created, diagnostic]
        raise RuntimeError("formatter failed")

    monkeypatch.setattr(readability.subprocess, "run", fail)

    assert_fallback(readability.format_python_for_display(code), code, "error")
    assert all(not item.exists() for item in created)
