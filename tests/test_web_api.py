from __future__ import annotations

from fastapi.testclient import TestClient

from papertriage.webapp.main import create_app
from papertriage.webapp.service import AnalysisError


class StubService:
    def __init__(self, error=None):
        self.error = error
        self.called = False

    def analyze(self, **kwargs):
        self.called = True
        if self.error:
            raise self.error
        return {
            "status": "completed",
            "instruction": {"repository": "CALEBY9/RTPR", "analysis_target": "LitMOF"},
            "markdown": "# Test result",
        }


def test_analyze_endpoint_accepts_instruction_target_and_local_files():
    service = StubService()
    client = TestClient(create_app(service_factory=lambda: service))
    response = client.post(
        "/api/analyze",
        data={
            "instruction": "调用 https://github.com/CALEBY9/RTPR，分析 LitMOF 对我们研究的有用内容",
            "local_paths": "[]",
        },
        files=[
            ("target_pdf", ("paper.pdf", b"%PDF-1.4 fake", "application/pdf")),
            ("local_files", ("project.md", b"# Local project", "text/markdown")),
        ],
    )
    assert response.status_code == 200
    assert response.json()["status"] == "completed"
    assert service.called


def test_analyze_endpoint_returns_structured_error():
    service = StubService(AnalysisError("analysis_target_unclear", "分析对象不明确。", 422))
    client = TestClient(create_app(service_factory=lambda: service))
    response = client.post(
        "/api/analyze",
        data={"instruction": "调用 https://github.com/CALEBY9/RTPR，分析", "local_paths": "[]"},
        files=[("target_pdf", ("paper.pdf", b"%PDF-1.4 fake", "application/pdf"))],
    )
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "analysis_target_unclear"


def test_analyze_endpoint_rejects_non_pdf_target():
    service = StubService()
    client = TestClient(create_app(service_factory=lambda: service))
    response = client.post(
        "/api/analyze",
        data={"instruction": "调用 https://github.com/CALEBY9/RTPR，分析 LitMOF", "local_paths": "[]"},
        files=[("target_pdf", ("paper.txt", b"not pdf", "text/plain"))],
    )
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "target_must_be_pdf"


def test_local_file_picker_only_exposes_configured_research_root(tmp_path, monkeypatch):
    root = tmp_path / "research"
    root.mkdir()
    (root / "notes.md").write_text("Research notes", encoding="utf-8")
    monkeypatch.setenv("RTPR_RESEARCH_ROOT", str(root))
    client = TestClient(create_app(service_factory=StubService))
    response = client.get("/api/local-files")
    assert response.status_code == 200
    assert response.json()["files"][0]["path"] == "notes.md"



def test_analyze_endpoint_rejects_too_many_uploaded_files():
    service = StubService()
    client = TestClient(create_app(service_factory=lambda: service))
    files = [("target_pdf", ("paper.pdf", b"%PDF-1.4 fake", "application/pdf"))]
    files.extend(
        ("local_files", (f"project-{index}.md", b"project evidence", "text/markdown"))
        for index in range(41)
    )
    response = client.post(
        "/api/analyze",
        data={
            "instruction": "调用 https://github.com/CALEBY9/RTPR，分析 LitMOF",
            "local_paths": "[]",
        },
        files=files,
    )
    assert response.status_code == 413
    assert response.json()["error"]["code"] == "too_many_local_files"
    assert not service.called



def test_analyze_endpoint_rejects_cross_origin_request():
    service = StubService()
    client = TestClient(create_app(service_factory=lambda: service))
    response = client.post(
        "/api/analyze",
        headers={"Origin": "https://evil.example"},
        data={
            "instruction": "调用 https://github.com/CALEBY9/RTPR，分析 LitMOF",
            "local_paths": "[]",
        },
        files=[("target_pdf", ("paper.pdf", b"%PDF-1.4 fake", "application/pdf"))],
    )
    assert response.status_code == 403
    assert response.json()["error"]["code"] == "cross_origin_request_blocked"
    assert not service.called
