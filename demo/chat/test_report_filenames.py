"""Report filenames stay portable while report titles and caller paths stay intact."""

from pathlib import Path
from unittest.mock import Mock

import pytest

import agent_utils


@pytest.mark.parametrize("extension", ["pdf", "docx", "pptx"])
@pytest.mark.parametrize("title", ["完整分析标题" * 200, "analysis_title_" * 200], ids=["chinese", "english"])
def test_automatic_report_paths_bound_filename_bytes_without_truncating_content(
    tmp_path, extension, title
):
    markdown = f"# {title}\n\n完整报告正文。"
    text, path, resolved_title = agent_utils._prepare_report_args(
        markdown, title=title, default_filename=f"analysis_report.{extension}", output_dir=tmp_path
    )

    assert len(Path(path).name.encode("utf-8")) <= 220
    assert Path(path).suffix == f".{extension}"
    assert text == markdown
    assert resolved_title == title


@pytest.mark.parametrize("function", ["generate_report_pdf", "generate_report_docx", "generate_report_pptx"])
def test_explicit_long_output_path_fails_before_creating_directories(tmp_path, function):
    output_dir = tmp_path / "must_not_be_created"
    destination = output_dir / f"{'分析' * 100}.pdf"

    with pytest.raises(ValueError, match="文件名.*UTF-8.*缩短") as error:
        getattr(agent_utils, function)("# 完整报告\n正文", destination)

    assert str(tmp_path) not in str(error.value)
    assert not output_dir.exists()


def test_markdown_compatibility_wrapper_bounds_its_derived_filename(tmp_path, monkeypatch):
    renderer = Mock(return_value=True)
    monkeypatch.setattr(agent_utils, "gen_pdf_rl", renderer)
    monkeypatch.chdir(tmp_path)
    title = "业务研究" * 200

    destination = agent_utils.markdown2pdf("# 完整正文\n内容", title=title)

    assert len(Path(destination).name.encode("utf-8")) <= 220
    assert renderer.call_args.kwargs["title"] == title


def test_valid_explicit_path_is_preserved(tmp_path, monkeypatch):
    renderer = Mock(return_value=True)
    monkeypatch.setattr(agent_utils, "gen_pdf_rl", renderer)
    destination = tmp_path / "真实目录" / "原始 title.v2.pdf"

    assert agent_utils.generate_report_pdf("# 报告\n内容", destination)

    assert renderer.call_args.args[1] == destination
    assert destination.parent.is_dir()


@pytest.mark.parametrize("title", ["中文" * 200, "a" * 1000, "e\u0301" * 400, "🚀" * 200],
                         ids=["chinese", "english", "combining-unicode", "emoji"])
def test_shared_stem_is_valid_utf8_and_reserves_suffix_space(title):
    from report_filenames import safe_report_filename_stem

    stem = safe_report_filename_stem(title, "analysis_report")

    assert stem
    assert len(stem.encode("utf-8")) <= 180
    assert len(f"{stem}_20261021_123456_999999.pptx".encode("utf-8")) <= 220
    assert not any(char in stem for char in '/\\:*?"<>|')


def test_shared_stem_keeps_short_safe_names_and_sanitizes_fallback():
    from report_filenames import safe_report_filename_stem

    assert safe_report_filename_stem("业务分析.v2_2026-10", "fallback") == "业务分析.v2_2026-10"
    assert safe_report_filename_stem("...", "../报告/") == "报告"
    assert safe_report_filename_stem("", "...") == "analysis_report"


def test_truncated_titles_with_same_prefix_get_distinct_stems():
    from report_filenames import safe_report_filename_stem

    prefix = "完整任务标题" * 100
    assert safe_report_filename_stem(prefix + "甲") != safe_report_filename_stem(prefix + "乙")


@pytest.mark.parametrize("max_bytes", [12, 64, 180, 220, 255])
def test_shared_stem_honors_an_explicit_byte_budget(max_bytes):
    from report_filenames import safe_report_filename_stem

    stem = safe_report_filename_stem("文件名" * 200, max_bytes=max_bytes)

    assert len(stem.encode("utf-8")) <= max_bytes
    assert stem == safe_report_filename_stem("文件名" * 200, max_bytes=max_bytes)


@pytest.mark.parametrize("max_bytes", [0, 11, 256])
def test_shared_stem_rejects_unusable_byte_budgets(max_bytes):
    from report_filenames import safe_report_filename_stem

    with pytest.raises(ValueError, match="byte limit"):
        safe_report_filename_stem("报告", max_bytes=max_bytes)


def test_output_filename_alias_is_validated_before_mkdir(tmp_path):
    output_dir = tmp_path / "not_created"

    with pytest.raises(ValueError, match="缩短"):
        agent_utils._prepare_report_args("完整正文", output_filename="中" * 86 + ".docx",
                                         output_dir=output_dir)

    assert not output_dir.exists()


@pytest.mark.parametrize("part", ["x" * 256, "中" * 86])
def test_explicit_path_validator_checks_parent_components_too(tmp_path, part):
    from report_filenames import validate_report_output_path

    with pytest.raises(ValueError, match="文件名.*UTF-8.*缩短"):
        validate_report_output_path(tmp_path / part / "report.pdf")


def test_explicit_path_byte_boundary_is_accepted_without_renaming(tmp_path):
    from report_filenames import validate_report_output_path

    destination = tmp_path / f"{'a' * 251}.pdf"
    assert validate_report_output_path(destination) == destination


@pytest.mark.parametrize("path", ["invalid\x00.pdf", "invalid\ud800.pdf", "", b"report.pdf"])
def test_explicit_path_invalid_encoding_is_actionable(path):
    from report_filenames import validate_report_output_path

    with pytest.raises(ValueError, match="文件名.*无效.*重新命名"):
        validate_report_output_path(path)
