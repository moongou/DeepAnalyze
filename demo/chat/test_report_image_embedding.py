"""Regression: a caption immediately before an image must not consume its block."""
from pathlib import Path
import sys
from zipfile import ZipFile

import pytest
from PIL import Image
from pypdf import PdfReader

sys.path.insert(0, str(Path(__file__).resolve().parent))
from docx_utils import clean_md_text_for_docx, extract_markdown_blocks, generate_docx
from pdf_utils import clean_md_text, extract_markdown_sections, generate_pdf


@pytest.mark.parametrize("extract,clean", [
    (extract_markdown_sections, clean_md_text),
    (extract_markdown_blocks, clean_md_text_for_docx),
])
@pytest.mark.parametrize("gap", ["\n", "\n\n"])
def test_caption_followed_by_images_keeps_three_separate_blocks(extract, clean, gap):
    markdown = "# 报告\n\n" + "\n\n".join(
        f"图 {index}：来源国分析{gap}![图{index}](chart{index}.png)"
        for index in range(1, 4)
    )
    blocks = extract(clean(markdown))
    images = [block for block in blocks if block["type"] == "image"]
    assert [block["content"] for block in images] == [f"chart{i}.png" for i in range(1, 4)]
    assert all("![" not in str(block["content"]) for block in blocks if block["type"] == "paragraph")


@pytest.mark.parametrize("reference_style", ["basename", "generated", "absolute", "duplicated"])
def test_pdf_and_word_embed_all_charts_after_caption(tmp_path, reference_style):
    generated = tmp_path / "generated"
    generated.mkdir()
    paths = [generated / f"图表 ({index}).png" for index in range(3)]
    for index, path in enumerate(paths):
        Image.new("RGB", (80, 40), (index * 80, 100, 200)).save(path)
    references = {
        "basename": [path.name for path in paths],
        "generated": [f"generated/{path.name}" for path in paths],
        "absolute": [str(path) for path in paths],
        "duplicated": [f"generated/generated/{path.name}" for path in paths],
    }[reference_style]
    markdown = "# 图表报告\n\n" + "\n\n".join(
        f"图 {index + 1}：分析结果\n![图{index + 1}]({reference})"
        for index, reference in enumerate(references)
    )
    pdf_path, docx_path = generated / "report.pdf", generated / "report.docx"
    assert generate_pdf(markdown, str(pdf_path), add_table_of_contents=False)
    assert generate_docx(markdown, str(docx_path), add_table_of_contents=False)
    image_ids = {
        name for page in PdfReader(pdf_path).pages
        for name, obj in page.get("/Resources", {}).get("/XObject", {}).items()
        if obj.get_object().get("/Subtype") == "/Image"
        and (obj.get_object().get("/Width"), obj.get_object().get("/Height")) == (80, 40)
    }
    assert len(image_ids) == 3
    with ZipFile(docx_path) as archive:
        assert len([name for name in archive.namelist() if name.startswith("word/media/")]) == 3
