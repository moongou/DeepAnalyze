"""analysis_methodology 模块单元测试。"""

import analysis_methodology
from analysis_methodology import build_analysis_methodology_prompt


def test_zh_prompt_is_default_and_nonempty():
    prompt = build_analysis_methodology_prompt()
    assert prompt
    assert "见数再言" in prompt
    assert "相关≠因果" in prompt


def test_zh_prompt_for_other_languages():
    prompt = build_analysis_methodology_prompt("zh-CN")
    assert "十二条铁律" in prompt


def test_en_prompt():
    prompt = build_analysis_methodology_prompt("en")
    assert prompt
    assert "See before you say" in prompt
    assert "Correlation is not causation" in prompt
    assert "见数再言" not in prompt


def test_prompt_is_compact_enough_for_standalone_system_message():
    # 作为独立 system 消息注入，保持紧凑：中文 < 2500 字，英文 < 5000 字符。
    assert len(build_analysis_methodology_prompt()) < 2500
    assert len(build_analysis_methodology_prompt("en")) < 5000


def test_builder_never_raises_on_odd_input():
    # 异常输入不应抛出，最多返回空串或正常文本（防御主流程）。
    result = build_analysis_methodology_prompt(None)  # type: ignore[arg-type]
    assert isinstance(result, str)


def test_module_exports():
    assert "build_analysis_methodology_prompt" in analysis_methodology.__all__
