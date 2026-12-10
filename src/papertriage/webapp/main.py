from __future__ import annotations

import json
import os
from pathlib import Path

from fastapi import FastAPI, File, Form, Request, UploadFile
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from .materials import MaterialError, list_local_files, read_local_paths
from .service import AnalysisError, AnalysisService

_WEB_DIR = Path(__file__).parent
_STATIC_DIR = _WEB_DIR / "static"


def create_app(service_factory=None) -> FastAPI:
    factory = service_factory or AnalysisService
    application = FastAPI(
        title="RTPR Research Analysis Workbench",
        version="0.3.0",
        docs_url=None,
        redoc_url=None,
    )
    application.mount("/static", StaticFiles(directory=_STATIC_DIR), name="static")

    @application.exception_handler(AnalysisError)
    async def handle_analysis_error(request, error: AnalysisError):
        return JSONResponse(
            status_code=error.status_code,
            content={"error": {"code": error.code, "message": error.message}},
        )

    @application.exception_handler(MaterialError)
    async def handle_material_error(request, error: MaterialError):
        return JSONResponse(
            status_code=422,
            content={"error": {"code": error.code, "message": error.message}},
        )

    @application.get("/")
    async def index():
        return FileResponse(_WEB_DIR / "static" / "index.html")

    @application.get("/api/health")
    async def health():
        root = os.getenv("RTPR_RESEARCH_ROOT")
        models_path = Path(os.getenv("RTPR_MODELS_FILE", "config/models.yaml")).expanduser()
        return {
            "status": "ok",
            "research_root_configured": bool(root and Path(root).expanduser().is_dir()),
            "models_configured": models_path.is_file(),
            "github_token_configured": bool(os.getenv("GITHUB_TOKEN")),
            "local_only": True,
        }

    @application.get("/api/local-files")
    async def local_files():
        root_value = os.getenv("RTPR_RESEARCH_ROOT")
        if not root_value:
            return JSONResponse(
                status_code=404,
                content={
                    "error": {
                        "code": "research_root_not_configured",
                        "message": "尚未配置本地研究目录。可在启动时使用 --research-root，或直接通过网页上传文件。",
                    }
                },
            )
        try:
            items = list_local_files(Path(root_value))
        except MaterialError as error:
            raise AnalysisError(error.code, error.message, 422) from None
        return {"files": items}

    async def read_limited(upload: UploadFile, limit: int, label: str) -> bytes:
        chunks = []
        total = 0
        while True:
            chunk = await upload.read(1024 * 1024)
            if not chunk:
                break
            total += len(chunk)
            if total > limit:
                raise AnalysisError(
                    "upload_too_large",
                    f"{label} 超过 {limit // (1024 * 1024)} MB 限制。",
                    413,
                )
            chunks.append(chunk)
        return b"".join(chunks)

    @application.post("/api/analyze")
    async def analyze(
        request: Request,
        instruction: str = Form(...),
        target_pdf: UploadFile | None = File(default=None),  # noqa: B008
        local_files: list[UploadFile] | None = File(default=None),  # noqa: B008
        anchor_file: UploadFile | None = File(default=None),  # noqa: B008
        local_paths: str = Form(default="[]"),
    ):
        origin = request.headers.get("origin")
        if origin:
            from urllib.parse import urlsplit

            parsed_origin = urlsplit(origin)
            allowed_hosts = {"localhost", "127.0.0.1", "::1"}
            if (
                parsed_origin.scheme != "http"
                or parsed_origin.hostname not in allowed_hosts
                or parsed_origin.netloc.casefold() != request.headers.get("host", "").casefold()
            ):
                raise AnalysisError(
                    "cross_origin_request_blocked",
                    "跨站请求被拒绝。请从本机 RTPR 页面发起分析请求。",
                    403,
                )

        target_name = target_pdf.filename if target_pdf else None
        target_bytes = await read_limited(target_pdf, 25 * 1024 * 1024, "待分析论文") if target_pdf else None
        if target_pdf and not (target_pdf.filename or "").lower().endswith(".pdf"):
            raise AnalysisError("target_must_be_pdf", "待分析论文必须上传 PDF 文件。", 422)

        if len(local_files or []) + int(anchor_file is not None) > 40:
            raise AnalysisError("too_many_local_files", "一次最多接入 40 个本地研究文件（包括 Anchor Card）。", 413)
        uploaded_items = []
        uploaded_total = 0
        for item in local_files or []:
            if not item.filename:
                continue
            data = await read_limited(item, 25 * 1024 * 1024, item.filename)
            uploaded_total += len(data)
            if uploaded_total > 100 * 1024 * 1024:
                raise AnalysisError("local_materials_too_large", "本次本地研究文件总量超过 100 MB 限制。", 413)
            uploaded_items.append((item.filename, data))

        anchor_name = anchor_file.filename if anchor_file else None
        anchor_bytes = await read_limited(anchor_file, 25 * 1024 * 1024, "Anchor Card") if anchor_file else None
        uploaded_total += len(anchor_bytes or b"")
        if uploaded_total > 100 * 1024 * 1024:
            raise AnalysisError("local_materials_too_large", "本次本地研究文件总量超过 100 MB 限制。", 413)

        try:
            selected_paths = json.loads(local_paths or "[]")
        except json.JSONDecodeError:
            raise AnalysisError("local_paths_invalid", "本地研究文件选择信息无法解析。", 422) from None
        if not isinstance(selected_paths, list) or any(not isinstance(path, str) for path in selected_paths):
            raise AnalysisError("local_paths_invalid", "本地研究文件路径列表格式错误。", 422)

        if len(uploaded_items) + len(selected_paths) + int(anchor_file is not None) > 40:
            raise AnalysisError("too_many_local_files", "一次最多接入 40 个本地研究文件（包括 Anchor Card）。", 413)

        root_value = os.getenv("RTPR_RESEARCH_ROOT")
        if selected_paths and not root_value:
            raise AnalysisError(
                "research_root_not_configured",
                "选择了服务器本地目录文件，但 RTPR_RESEARCH_ROOT 尚未配置。",
                422,
            )
        if selected_paths:
            uploaded_items.extend(
                read_local_paths(
                    Path(root_value),
                    selected_paths,
                    max_total_bytes=100 * 1024 * 1024 - uploaded_total,
                )
            )

        service = factory()
        return service.analyze(
            instruction=instruction,
            target_pdf_name=target_name,
            target_pdf=target_bytes,
            local_items=uploaded_items,
            anchor_file_name=anchor_name,
            anchor_file=anchor_bytes,
        )

    return application


app = create_app()
