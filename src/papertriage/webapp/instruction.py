from __future__ import annotations

import re
from dataclasses import dataclass
from urllib.parse import urlparse


class InstructionError(ValueError):
    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code
        self.message = message


@dataclass(frozen=True)
class GitHubRepository:
    owner: str
    name: str
    url: str

    @property
    def full_name(self) -> str:
        return f"{self.owner}/{self.name}"


@dataclass(frozen=True)
class ParsedInstruction:
    repository: GitHubRepository
    analysis_target: str
    original_text: str


_URL_PATTERN = re.compile(r"https?://[^\s<>\u3000，。；、,;!?！？]+", re.IGNORECASE)
_REPO_PART = re.compile(r"^[A-Za-z0-9_.-]+$")
_ANALYSIS_PATTERN = re.compile(
    r"(?:分析|评估|比较|对比|研究|审视)\s*(?:一下|下)?\s*(?:对象)?\s*[:：]?\s*(.*)$",
    re.DOTALL,
)
_SUFFIX_PATTERNS = (
    r"\s*对(?:我们|我|当前|本项目|在研项目|本研究)(?:的)?"
    r"(?:研究|项目)?(?:有什么|有何|的)?(?:有用内容|帮助|价值|借鉴价值|参考价值|启发|作用|差异|关联).*$",
    r"\s*该(?:篇)?(?:文章|论文|研究)对(?:我们|我|当前|本项目|在研项目).*$",
    r"\s*与(?:我们|我|当前|本项目|在研项目)(?:的)?(?:研究|项目)?"
    r"(?:有什么|有何)?(?:关联|差异|关系|契合度).*$",
    r"\s*(?:对我们研究的有用内容|对我们研究的借鉴价值|对当前项目的借鉴价值).*$",
    r"\s*(?:的有用内容|的借鉴价值|的参考价值|对我们有什么帮助).*$",
)
_PLACEHOLDERS = {
    "", "xxx", "xxxx", "待分析", "待定", "这篇文章", "该文章", "这篇论文",
    "该论文", "这项研究", "该研究", "文章", "论文", "它", "某篇论文",
}


def parse_github_repository_url(value: str) -> GitHubRepository:
    candidate = value.strip().rstrip("，。；;,.!?！？)]}】」』")
    parsed = urlparse(candidate)
    if parsed.scheme != "https" or parsed.hostname not in {"github.com", "www.github.com"}:
        raise InstructionError(
            "invalid_repository_url",
            "GitHub 项目地址无效。请使用 https://github.com/用户名/仓库名。",
        )
    if parsed.query or parsed.fragment:
        candidate = candidate.split("?", 1)[0].split("#", 1)[0]
        parsed = urlparse(candidate)
    parts = [part for part in parsed.path.split("/") if part]
    if len(parts) != 2:
        raise InstructionError(
            "invalid_repository_url",
            "目前只接受 GitHub 仓库根地址，例如 https://github.com/CALEBY9/RTPR。",
        )
    owner, repository = parts
    if repository.endswith(".git"):
        repository = repository[:-4]
    if not _REPO_PART.fullmatch(owner) or not _REPO_PART.fullmatch(repository):
        raise InstructionError("invalid_repository_url", "GitHub 用户名或仓库名包含无效字符。")
    if owner in {".", ".."} or repository in {".", ".."}:
        raise InstructionError("invalid_repository_url", "GitHub 仓库地址无效。")
    canonical = f"https://github.com/{owner}/{repository}"
    return GitHubRepository(owner=owner, name=repository, url=canonical)


def _extract_target(text_without_url: str) -> str:
    explicit = re.search(r"(?:分析对象|研究对象|目标论文)\s*[:：]\s*(.+)$", text_without_url, re.DOTALL)
    if explicit:
        target = explicit.group(1)
    else:
        match = _ANALYSIS_PATTERN.search(text_without_url)
        if not match:
            raise InstructionError(
                "analysis_target_unclear",
                "没有识别到明确的分析对象。请在指令中写明“分析 论文标题/DOI/研究主题”。",
            )
        target = match.group(1)

    target = target.strip()
    target = re.sub(r"^[\s，,。；;：:]+", "", target)
    for pattern in _SUFFIX_PATTERNS:
        target = re.sub(pattern, "", target, flags=re.IGNORECASE | re.DOTALL).strip()
    target = re.sub(r"^[\s，,。；;：:]+|[\s，,。；;]+$", "", target)
    target = re.sub(r"^(?:请帮我|帮我|请|一下)\s*", "", target)
    if target.lower() in _PLACEHOLDERS or len(target) < 2:
        raise InstructionError(
            "analysis_target_unclear",
            "分析对象不明确。请提供具体论文标题、DOI、研究主题，或上传待分析论文 PDF。",
        )
    return target


def parse_instruction(text: str) -> ParsedInstruction:
    if not isinstance(text, str) or not text.strip():
        raise InstructionError("instruction_empty", "请先输入研究分析指令。")

    urls = _URL_PATTERN.findall(text)
    github_urls = [
        url for url in urls
        if urlparse(url.rstrip("，。；;,.!?！？)]}】」』")).hostname in {"github.com", "www.github.com"}
    ]
    if not github_urls:
        if urls:
            raise InstructionError(
                "invalid_repository_url",
                "检测到 URL，但没有有效的 GitHub 仓库地址。请使用 https://github.com/用户名/仓库名。",
            )
        raise InstructionError(
            "repository_url_missing",
            "指令中没有 GitHub 项目地址。示例：调用 https://github.com/CALEBY9/RTPR，分析某篇论文对我们研究的借鉴价值。",
        )
    if len(github_urls) > 1:
        raise InstructionError(
            "multiple_repository_urls",
            "检测到多个 GitHub 地址。请一次指定一个要调用的研究项目。",
        )

    repository = parse_github_repository_url(github_urls[0])
    without_url = text.replace(github_urls[0], " ")
    without_url = re.sub(r"^[\s，,。；;：:]+", "", without_url)
    target = _extract_target(without_url)
    return ParsedInstruction(
        repository=repository,
        analysis_target=target,
        original_text=text,
    )
