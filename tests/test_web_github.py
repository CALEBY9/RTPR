from __future__ import annotations

import base64

import pytest

from papertriage.webapp.github import GitHubProjectClient, GitHubProjectError


def encoded(value: str) -> str:
    return base64.b64encode(value.encode("utf-8")).decode("ascii")


def test_github_adapter_recognizes_rtp_repository():
    files = {
        "README.md": "# RTPR\nAnchor Card project-driven literature triage.",
        "pyproject.toml": '[project]\nname = "rtpr"\nversion = "0.3.0"\n',
        "src/papertriage/engine.py": "class Engine:\n    def run(self):\n        pass\n",
        "src/papertriage/schema.py": "class Anchor: pass\nclass AuditDraft: pass\n",
        "src/papertriage/resources/audit.md": "Assess transferability and applicability.",
    }

    def fetch(url):
        if url.endswith("/repos/CALEBY9/RTPR"):
            return {
                "full_name": "CALEBY9/RTPR",
                "default_branch": "main",
                "description": "Project-driven literature triage",
                "archived": False,
            }
        if "/contents/" in url:
            path = url.split("/contents/", 1)[1].split("?", 1)[0]
            return {"type": "file", "encoding": "base64", "content": encoded(files[path])}
        if url.endswith("/commits/main"):
            return {"sha": "a" * 40}
        raise AssertionError(url)

    descriptor = GitHubProjectClient(fetch_json=fetch).inspect("https://github.com/CALEBY9/RTPR")
    assert descriptor.full_name == "CALEBY9/RTPR"
    assert descriptor.commit_sha == "a" * 40
    assert "项目相关性与缺口匹配" in descriptor.capabilities
    assert descriptor.execution_mode == "local_installed_rtpr_engine"


def test_github_adapter_rejects_non_rtpr_repository():
    def fetch(url):
        if url.endswith("/repos/example/other"):
            return {"full_name": "example/other", "default_branch": "main", "archived": False}
        if "/contents/" in url:
            path = url.split("/contents/", 1)[1].split("?", 1)[0]
            contents = {
                "README.md": "# Another tool",
                "pyproject.toml": '[project]\nname = "other"\nversion = "1.0"\n',
                "src/papertriage/engine.py": "print('hello')",
                "src/papertriage/schema.py": "",
                "src/papertriage/resources/audit.md": "",
            }
            return {"type": "file", "encoding": "base64", "content": encoded(contents[path])}
        raise AssertionError(url)

    with pytest.raises(GitHubProjectError) as error:
        GitHubProjectClient(fetch_json=fetch).inspect("https://github.com/example/other")
    assert error.value.code == "unsupported_repository"


def test_github_adapter_reports_unavailable_repository():
    def fetch(url):
        if url.endswith("/repos/example/missing"):
            raise GitHubProjectError(
                "repository_not_found_or_private",
                "GitHub 仓库不存在、地址错误，或当前凭据无权访问。",
                404,
            )
        raise AssertionError(url)

    with pytest.raises(GitHubProjectError) as error:
        GitHubProjectClient(fetch_json=fetch).inspect("https://github.com/example/missing")
    assert error.value.status_code == 404



def test_github_adapter_rejects_remote_local_runtime_version_mismatch(monkeypatch):
    files = {
        "README.md": "# RTPR\nAnchor Card project-driven literature triage.",
        "pyproject.toml": '[project]\nname = "rtpr"\nversion = "9.9.9"\n',
        "src/papertriage/engine.py": "class Engine:\n    def run(self):\n        pass\n",
        "src/papertriage/schema.py": "class Anchor: pass\nclass AuditDraft: pass\n",
        "src/papertriage/resources/audit.md": "Assess transferability and applicability.",
    }

    def fetch(url):
        if url.endswith("/repos/CALEBY9/RTPR"):
            return {"full_name": "CALEBY9/RTPR", "default_branch": "main", "archived": False}
        if "/contents/" in url:
            path = url.split("/contents/", 1)[1].split("?", 1)[0]
            return {"type": "file", "encoding": "base64", "content": encoded(files[path])}
        if url.endswith("/commits/main"):
            return {"sha": "a" * 40}
        raise AssertionError(url)

    with pytest.raises(GitHubProjectError) as error:
        GitHubProjectClient(fetch_json=fetch).inspect("https://github.com/CALEBY9/RTPR")
    assert error.value.code == "runtime_version_mismatch"
