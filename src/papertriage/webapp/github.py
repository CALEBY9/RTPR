from __future__ import annotations

import base64
import importlib.metadata
import tomllib
from dataclasses import dataclass
from collections.abc import Callable
from urllib.error import HTTPError, URLError
from urllib.parse import quote
from urllib.request import Request, urlopen

from .instruction import GitHubRepository, InstructionError, parse_github_repository_url


class GitHubProjectError(RuntimeError):
    def __init__(self, code: str, message: str, status_code: int = 502):
        super().__init__(message)
        self.code = code
        self.message = message
        self.status_code = status_code


@dataclass(frozen=True)
class ProjectDescriptor:
    full_name: str
    repository_url: str
    description: str
    default_branch: str
    commit_sha: str
    remote_version: str
    local_runtime_version: str
    capabilities: tuple[str, ...]
    execution_mode: str = "local_installed_rtpr_engine"


class GitHubProjectClient:
    """Read-only GitHub adapter. It inspects remote source but never executes it."""

    REQUIRED_FILES = (
        "README.md",
        "pyproject.toml",
        "src/papertriage/engine.py",
        "src/papertriage/schema.py",
        "src/papertriage/resources/audit.md",
    )

    def __init__(
        self,
        token: str | None = None,
        timeout: float = 15,
        fetch_json: Callable[[str], dict] | None = None,
    ):
        self.token = token
        self.timeout = timeout
        self._fetch_json_override = fetch_json

    def _get_json(self, url: str) -> dict:
        if self._fetch_json_override is not None:
            return self._fetch_json_override(url)
        headers = {
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": "2022-11-28",
            "User-Agent": "RTPR-Research-Workbench",
        }
        if self.token:
            headers["Authorization"] = f"Bearer {self.token}"
        request = Request(url, headers=headers)
        try:
            with urlopen(request, timeout=self.timeout) as response:
                import json
                return json.loads(response.read().decode("utf-8"))
        except HTTPError as error:
            if error.code == 404:
                raise GitHubProjectError(
                    "repository_not_found_or_private",
                    "GitHub 仓库不存在、地址错误，或当前凭据无权访问。请检查仓库地址和 GITHUB_TOKEN。",
                    404,
                ) from None
            if error.code in {401, 403}:
                raise GitHubProjectError(
                    "github_access_denied",
                    "GitHub 拒绝访问该仓库，可能是权限不足或 API 速率限制。请检查 GITHUB_TOKEN 和仓库权限。",
                    403,
                ) from None
            raise GitHubProjectError(
                "github_api_error",
                f"GitHub API 请求失败（HTTP {error.code}）。",
                502,
            ) from None
        except (URLError, TimeoutError, OSError):
            raise GitHubProjectError(
                "github_unavailable",
                "暂时无法连接 GitHub。请检查网络后重试。",
                502,
            ) from None
        except (ValueError, UnicodeError):
            raise GitHubProjectError(
                "github_invalid_response",
                "GitHub 返回的数据无法解析，未继续分析。",
                502,
            ) from None

    def _read_file(self, owner: str, repo: str, branch: str, path: str) -> str:
        encoded_path = quote(path, safe="/")
        url = (
            f"https://api.github.com/repos/{owner}/{repo}/contents/"
            f"{encoded_path}?ref={quote(branch, safe='')}"
        )
        payload = self._get_json(url)
        if payload.get("type") != "file" or payload.get("encoding") != "base64":
            raise GitHubProjectError(
                "repository_file_unavailable",
                f"仓库缺少可读取的必要文件：{path}",
                422,
            )
        try:
            return base64.b64decode(payload["content"], validate=False).decode("utf-8")
        except (KeyError, ValueError, UnicodeError):
            raise GitHubProjectError(
                "repository_file_invalid",
                f"仓库文件无法解码：{path}",
                422,
            ) from None

    def inspect(self, repository_url: str) -> ProjectDescriptor:
        try:
            repository: GitHubRepository = parse_github_repository_url(repository_url)
        except InstructionError as error:
            raise GitHubProjectError(error.code, error.message, 422) from None

        base = f"https://api.github.com/repos/{repository.owner}/{repository.name}"
        metadata = self._get_json(base)
        if metadata.get("archived"):
            raise GitHubProjectError(
                "repository_archived",
                "指定的 GitHub 仓库已归档，不能作为当前 RTPR 分析引擎。",
                422,
            )
        branch = metadata.get("default_branch")
        if not branch:
            raise GitHubProjectError(
                "repository_branch_missing",
                "GitHub 仓库没有可读取的默认分支。",
                422,
            )

        files = {
            path: self._read_file(repository.owner, repository.name, branch, path)
            for path in self.REQUIRED_FILES
        }
        try:
            project_metadata = tomllib.loads(files["pyproject.toml"])
            project = project_metadata.get("project", {})
            remote_version = str(project.get("version", "unknown"))
            project_name = str(project.get("name", "")).lower()
        except (tomllib.TOMLDecodeError, AttributeError, TypeError):
            raise GitHubProjectError(
                "repository_manifest_invalid",
                "仓库 pyproject.toml 无法解析，无法确认项目功能。",
                422,
            ) from None

        readme = files["README.md"]
        engine_source = files["src/papertriage/engine.py"]
        schema_source = files["src/papertriage/schema.py"]
        audit_prompt = files["src/papertriage/resources/audit.md"]
        compatible = (
            project_name == "rtpr"
            and "Anchor Card" in readme
            and "class Engine" in engine_source
            and "def run(" in engine_source
            and "class Anchor" in schema_source
            and "class AuditDraft" in schema_source
            and "transferability" in audit_prompt
        )
        if not compatible:
            raise GitHubProjectError(
                "unsupported_repository",
                "该 GitHub 仓库未声明 RTPR 分析引擎所需的 Anchor Card、Screen/Audit 和迁移评估接口。当前不会执行任意远程仓库代码。",
                422,
            )

        commit = self._get_json(f"{base}/commits/{quote(branch, safe='')}")
        commit_sha = str(commit.get("sha", ""))
        if not commit_sha:
            raise GitHubProjectError(
                "repository_commit_unavailable",
                "无法确认 GitHub 默认分支的当前 Commit，已停止分析。",
                502,
            )
        try:
            local_version = importlib.metadata.version("rtpr")
        except importlib.metadata.PackageNotFoundError:
            local_version = "source checkout"
        if local_version != "source checkout" and local_version != remote_version:
            raise GitHubProjectError(
                "runtime_version_mismatch",
                f"GitHub RTPR 版本为 {remote_version}，本地运行版本为 {local_version}。请先更新本地安装，再重新分析。",
                409,
            )

        capabilities = (
            "Anchor Card 项目锚点",
            "两阶段 Screen / Audit 文献分诊",
            "项目相关性与缺口匹配",
            "科研经验提炼和迁移边界评估",
            "PDF 原文与页码证据核验",
            "A/B/C/D/Pending 分流",
        )
        return ProjectDescriptor(
            full_name=str(metadata.get("full_name") or repository.full_name),
            repository_url=repository.url,
            description=str(metadata.get("description") or "RTPR project-driven literature analysis"),
            default_branch=branch,
            commit_sha=commit_sha,
            remote_version=remote_version,
            local_runtime_version=local_version,
            capabilities=capabilities,
        )
