from __future__ import annotations

import pytest

from papertriage.webapp.instruction import InstructionError, parse_github_repository_url, parse_instruction


def test_parses_repository_and_long_analysis_title():
    parsed = parse_instruction(
        "请调用 https://github.com/CALEBY9/RTPR，分析 LitMOF: An LLM Multi-Agent for Literature-Validated "
        "Metal-Organic Frameworks Database Correction and Expansion 对我们研究的有用内容"
    )
    assert parsed.repository.full_name == "CALEBY9/RTPR"
    assert parsed.analysis_target.startswith("LitMOF:")
    assert "对我们研究" not in parsed.analysis_target


def test_parses_doi_as_analysis_target():
    parsed = parse_instruction(
        "调用 https://github.com/CALEBY9/RTPR 分析 DOI:10.1016/j.example.2026.123456 对当前项目的借鉴价值"
    )
    assert parsed.analysis_target == "DOI:10.1016/j.example.2026.123456"


def test_rejects_missing_repository_url():
    with pytest.raises(InstructionError) as error:
        parse_instruction("分析 LitMOF 对我们研究有什么帮助")
    assert error.value.code == "repository_url_missing"


def test_rejects_unclear_analysis_target():
    with pytest.raises(InstructionError) as error:
        parse_instruction("调用 https://github.com/CALEBY9/RTPR，分析 xxx 对我们研究的有用内容")
    assert error.value.code == "analysis_target_unclear"


def test_rejects_multiple_repository_urls():
    with pytest.raises(InstructionError) as error:
        parse_instruction(
            "调用 https://github.com/CALEBY9/RTPR 和 https://github.com/example/other，分析 LitMOF"
        )
    assert error.value.code == "multiple_repository_urls"


@pytest.mark.parametrize(
    "url",
    [
        "http://github.com/CALEBY9/RTPR",
        "https://gitlab.com/CALEBY9/RTPR",
        "https://github.com/CALEBY9",
        "https://github.com/CALEBY9/RTPR/tree/main",
        "https://github.com/../RTPR",
    ],
)
def test_rejects_invalid_repository_urls(url):
    with pytest.raises(InstructionError):
        parse_github_repository_url(url)



def test_doi_url_can_be_the_analysis_target_alongside_github_url():
    parsed = parse_instruction(
        "调用 https://github.com/CALEBY9/RTPR，分析 https://doi.org/10.1234/example.2026 对我们研究的借鉴价值"
    )
    assert parsed.repository.full_name == "CALEBY9/RTPR"
    assert parsed.analysis_target == "https://doi.org/10.1234/example.2026"
