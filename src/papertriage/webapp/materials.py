from __future__ import annotations

import csv
import hashlib
import io
import json
import zipfile
from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path, PurePosixPath
from unicodedata import normalize
from xml.etree import ElementTree

import pymupdf


SUPPORTED_EXTENSIONS = {
    ".pdf", ".docx", ".xlsx", ".txt", ".md", ".markdown", ".rst", ".tex",
    ".bib", ".csv", ".tsv", ".yaml", ".yml", ".json", ".py", ".r",
    ".qmd", ".ipynb",
}
MAX_FILE_BYTES = 25 * 1024 * 1024
MAX_TOTAL_BYTES = 100 * 1024 * 1024
MAX_FILES = 40
MAX_EXCERPTS_PER_FILE = 40
MAX_EXCERPT_CHARS = 3000
MAX_TOTAL_CONTEXT_CHARS = 90_000
_SKIPPED_DIRS = {".git", ".venv", "venv", "node_modules", "__pycache__", ".cache"}


class MaterialError(ValueError):
    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code
        self.message = message


@dataclass(frozen=True)
class MaterialExcerpt:
    source_id: str
    source_name: str
    locator: str
    text: str


@dataclass(frozen=True)
class LocalMaterial:
    source_id: str
    name: str
    kind: str
    sha256: str
    excerpts: tuple[MaterialExcerpt, ...]
    possibly_truncated: bool = False

    @property
    def text(self) -> str:
        return "\n".join(item.text for item in self.excerpts)


def normalize_evidence_text(value: str) -> str:
    return " ".join(normalize("NFKC", value).split())


def safe_display_name(name: str) -> str:
    normalized = name.replace("\\", "/")
    base = PurePosixPath(normalized).name.strip()
    if not base or base in {".", ".."}:
        raise MaterialError("invalid_local_filename", "本地研究文件名无效。")
    return base[:180]


def _chunk_lines(name: str, source_id: str, content: str) -> list[MaterialExcerpt]:
    lines = content.splitlines()
    excerpts: list[MaterialExcerpt] = []
    chunk_size = 35
    for start in range(0, len(lines), chunk_size):
        segment = "\n".join(lines[start:start + chunk_size]).strip()
        if not segment:
            continue
        excerpts.append(MaterialExcerpt(
            source_id=source_id,
            source_name=name,
            locator=f"行 {start + 1}-{min(start + chunk_size, len(lines))}",
            text=segment[:MAX_EXCERPT_CHARS],
        ))
        if len(excerpts) >= MAX_EXCERPTS_PER_FILE:
            break
    return excerpts


def _extract_docx(name: str, source_id: str, content: bytes) -> list[MaterialExcerpt]:
    try:
        with zipfile.ZipFile(io.BytesIO(content)) as archive:
            xml = archive.read("word/document.xml")
        root = ElementTree.fromstring(xml)
    except (zipfile.BadZipFile, KeyError, ElementTree.ParseError):
        raise MaterialError("local_document_unreadable", f"{name} 不是可读取的 DOCX 文件。") from None

    ns = {"w": "http://schemas.openxmlformats.org/wordprocessingml/2006/main"}
    paragraphs = []
    for index, paragraph in enumerate(root.findall(".//w:p", ns), 1):
        text = "".join(node.text or "" for node in paragraph.findall(".//w:t", ns)).strip()
        if text:
            paragraphs.append(MaterialExcerpt(
                source_id=source_id,
                source_name=name,
                locator=f"段落 {index}",
                text=text[:MAX_EXCERPT_CHARS],
            ))
        if len(paragraphs) >= MAX_EXCERPTS_PER_FILE:
            break
    return paragraphs


def _extract_xlsx(name: str, source_id: str, content: bytes) -> list[MaterialExcerpt]:
    try:
        from openpyxl import load_workbook
        from openpyxl.utils.exceptions import InvalidFileException
    except ImportError:
        raise MaterialError(
            "xlsx_support_unavailable",
            "读取 XLSX 需要安装 Web 扩展依赖：pip install \".[web]\"。",
        ) from None
    try:
        workbook = load_workbook(io.BytesIO(content), read_only=True, data_only=True)
    except (InvalidFileException, OSError, ValueError, KeyError, zipfile.BadZipFile):
        raise MaterialError("local_document_unreadable", f"{name} 不是可读取的 XLSX 文件。") from None

    excerpts: list[MaterialExcerpt] = []
    try:
        for sheet in workbook.worksheets:
            for row_number, row in enumerate(sheet.iter_rows(min_row=1, max_row=201, max_col=40, values_only=True), 1):
                values = ["" if value is None else str(value) for value in row]
                if not any(value.strip() for value in values):
                    continue
                excerpts.append(MaterialExcerpt(
                    source_id=source_id,
                    source_name=name,
                    locator=f"工作表 {sheet.title} / 行 {row_number}",
                    text=" | ".join(values)[:MAX_EXCERPT_CHARS],
                ))
                if len(excerpts) >= MAX_EXCERPTS_PER_FILE:
                    return excerpts
    finally:
        workbook.close()
    return excerpts


def _extract_ipynb(name: str, source_id: str, content: bytes) -> list[MaterialExcerpt]:
    try:
        notebook = json.loads(content.decode("utf-8-sig"))
    except (UnicodeError, json.JSONDecodeError):
        raise MaterialError("local_document_unreadable", f"{name} 不是可读取的 Jupyter Notebook。") from None
    excerpts = []
    for index, cell in enumerate(notebook.get("cells", []), 1):
        source = cell.get("source", "")
        text = "".join(source) if isinstance(source, list) else str(source)
        if text.strip():
            excerpts.append(MaterialExcerpt(
                source_id=source_id,
                source_name=name,
                locator=f"Notebook 单元格 {index} ({cell.get('cell_type', 'unknown')})",
                text=text[:MAX_EXCERPT_CHARS],
            ))
        if len(excerpts) >= MAX_EXCERPTS_PER_FILE:
            break
    return excerpts


def _extract_csv(name: str, source_id: str, content: bytes, delimiter: str) -> list[MaterialExcerpt]:
    try:
        text = content.decode("utf-8-sig")
        rows = csv.reader(io.StringIO(text), delimiter=delimiter)
        excerpts = []
        for row_number, row in enumerate(rows, 1):
            if not any(cell.strip() for cell in row):
                continue
            excerpts.append(MaterialExcerpt(
                source_id=source_id,
                source_name=name,
                locator=f"行 {row_number}",
                text=" | ".join(row)[:MAX_EXCERPT_CHARS],
            ))
            if len(excerpts) >= MAX_EXCERPTS_PER_FILE:
                break
        return excerpts
    except (UnicodeError, csv.Error):
        raise MaterialError("local_document_unreadable", f"{name} 的文本或表格内容无法读取。") from None


def _extract_pdf(name: str, source_id: str, content: bytes) -> list[MaterialExcerpt]:
    import tempfile

    from ..source import read_source

    try:
        with tempfile.TemporaryDirectory(prefix="rtpr-local-") as directory:
            path = Path(directory) / "source.pdf"
            path.write_bytes(content)
            source = read_source(path)
    except (OSError, ValueError, RuntimeError, pymupdf.FileDataError) as error:
        raise MaterialError(
            "local_pdf_unreadable",
            f"本地研究 PDF {name} 无法解析（{type(error).__name__}）。请检查文件或先进行 OCR。",
        ) from None

    excerpts: list[MaterialExcerpt] = []
    assert source.document is not None
    for page in source.document.pages:
        for block in page.blocks:
            excerpts.append(MaterialExcerpt(
                source_id=source_id,
                source_name=name,
                locator=f"PDF 第 {page.page_number} 页 / {block.block_id}",
                text=block.text[:MAX_EXCERPT_CHARS],
            ))
            if len(excerpts) >= MAX_EXCERPTS_PER_FILE:
                return excerpts
        for table in page.tables:
            for row_index in sorted({cell.row_index for cell in table.cells}):
                cells = sorted(
                    (cell for cell in table.cells if cell.row_index == row_index),
                    key=lambda cell: cell.column_index,
                )
                text = " | ".join(cell.text for cell in cells if cell.text)
                if text:
                    excerpts.append(MaterialExcerpt(
                        source_id=source_id,
                        source_name=name,
                        locator=f"PDF 第 {page.page_number} 页 / 表 {table.table_id} / 行 {row_index}",
                        text=text[:MAX_EXCERPT_CHARS],
                    ))
                if len(excerpts) >= MAX_EXCERPTS_PER_FILE:
                    return excerpts
    if not excerpts:
        raise MaterialError(
            "local_pdf_no_text",
            f"{name} 没有可提取的文本。请先 OCR，或上传可读取的研究文档。",
        )
    return excerpts


def load_material(name: str, content: bytes) -> LocalMaterial:
    safe_name = safe_display_name(name)
    if not content:
        raise MaterialError("local_file_empty", f"本地文件 {safe_name} 内容为空。")
    if len(content) > MAX_FILE_BYTES:
        raise MaterialError("local_file_too_large", f"{safe_name} 超过单文件 25 MB 限制。")
    extension = Path(safe_name).suffix.lower()
    if extension not in SUPPORTED_EXTENSIONS:
        raise MaterialError(
            "unsupported_local_file",
            f"暂不支持 {safe_name}。支持 PDF、DOCX、XLSX、MD、TXT、CSV、YAML、JSON、代码和 Notebook 文件。",
        )

    sha = hashlib.sha256(content).hexdigest()
    source_id = f"L-{sha[:16]}"
    if extension == ".pdf":
        excerpts = _extract_pdf(safe_name, source_id, content)
        kind = "pdf"
    elif extension == ".docx":
        excerpts = _extract_docx(safe_name, source_id, content)
        kind = "docx"
    elif extension == ".xlsx":
        excerpts = _extract_xlsx(safe_name, source_id, content)
        kind = "xlsx"
    elif extension == ".ipynb":
        excerpts = _extract_ipynb(safe_name, source_id, content)
        kind = "notebook"
    elif extension in {".csv", ".tsv"}:
        excerpts = _extract_csv(safe_name, source_id, content, "\t" if extension == ".tsv" else ",")
        kind = "table"
    else:
        try:
            text = content.decode("utf-8-sig")
        except UnicodeError:
            raise MaterialError("local_document_encoding", f"{safe_name} 不是有效的 UTF-8 文本。") from None
        excerpts = _chunk_lines(safe_name, source_id, text)
        kind = "text"

    if not excerpts:
        raise MaterialError("local_document_empty", f"{safe_name} 中没有可供比较的文本内容。")
    return LocalMaterial(
        source_id=source_id,
        name=safe_name,
        kind=kind,
        sha256=sha,
        excerpts=tuple(excerpts),
        possibly_truncated=len(excerpts) >= MAX_EXCERPTS_PER_FILE,
    )


def load_materials(items: Iterable[tuple[str, bytes]]) -> list[LocalMaterial]:
    material_items = list(items)
    if not material_items:
        raise MaterialError(
            "local_research_unavailable",
            "没有读取到本地研究材料。请上传当前手稿、研究方案、方法说明、数据字典或相关研究文件。",
        )
    if len(material_items) > MAX_FILES:
        raise MaterialError("too_many_local_files", f"一次最多接入 {MAX_FILES} 个本地研究文件。")
    total = sum(len(content) for _, content in material_items)
    if total > MAX_TOTAL_BYTES:
        raise MaterialError("local_materials_too_large", "本次本地研究文件总量超过 100 MB 限制。")

    materials = []
    seen = set()
    for name, content in material_items:
        material = load_material(name, content)
        identity = (material.name.casefold(), material.sha256)
        if identity in seen:
            continue
        seen.add(identity)
        materials.append(material)
    if not materials:
        raise MaterialError("local_research_unavailable", "没有可读取的本地研究材料。")
    return materials


def resolve_local_path(root: Path, relative_path: str) -> Path:
    root_path = root.expanduser().resolve()
    candidate = Path(relative_path)
    if candidate.is_absolute() or any(part in {"..", ""} for part in candidate.parts):
        raise MaterialError("local_path_invalid", "本地研究文件路径必须是研究目录内的相对路径。")
    try:
        resolved = (root_path / candidate).resolve(strict=True)
    except OSError:
        raise MaterialError("local_file_unavailable", f"本地研究文件无法访问：{relative_path}") from None
    if not resolved.is_relative_to(root_path) or not resolved.is_file():
        raise MaterialError("local_path_outside_root", "拒绝读取研究目录之外的文件或目录。")
    if resolved.suffix.lower() not in SUPPORTED_EXTENSIONS:
        raise MaterialError("unsupported_local_file", f"不支持读取该文件类型：{relative_path}")
    if resolved.stat().st_size > MAX_FILE_BYTES:
        raise MaterialError("local_file_too_large", f"{relative_path} 超过单文件 25 MB 限制。")
    return resolved


def list_local_files(root: Path, limit: int = 300) -> list[dict[str, str]]:
    root_path = root.expanduser().resolve()
    if not root_path.exists() or not root_path.is_dir():
        raise MaterialError("research_root_unavailable", "配置的本地研究目录不存在或不可访问。")
    items = []
    for path in sorted(root_path.rglob("*")):
        if any(part in _SKIPPED_DIRS for part in path.parts):
            continue
        if path.is_symlink() or not path.is_file() or path.suffix.lower() not in SUPPORTED_EXTENSIONS:
            continue
        try:
            resolved = path.resolve(strict=True)
            if not resolved.is_relative_to(root_path) or resolved.stat().st_size > MAX_FILE_BYTES:
                continue
            relative = resolved.relative_to(root_path).as_posix()
            items.append({"path": relative, "name": path.name, "kind": path.suffix.lower()})
        except OSError:
            continue
        if len(items) >= limit:
            break
    return items


def read_local_paths(
    root: Path,
    relative_paths: list[str],
    max_total_bytes: int = MAX_TOTAL_BYTES,
) -> list[tuple[str, bytes]]:
    if not relative_paths:
        return []
    if len(relative_paths) > MAX_FILES:
        raise MaterialError("too_many_local_files", f"一次最多读取 {MAX_FILES} 个本地研究文件。")
    result = []
    total = 0
    for relative in relative_paths:
        path = resolve_local_path(root, relative)
        content = path.read_bytes()
        total += len(content)
        if total > max_total_bytes:
            raise MaterialError("local_materials_too_large", "所选本地研究文件与上传材料总量超过 100 MB 限制。")
        result.append((path.name, content))
    return result


def prompt_materials(materials: list[LocalMaterial], max_chars: int = MAX_TOTAL_CONTEXT_CHARS) -> list[dict]:
    remaining = max_chars
    payload = []
    for material in materials:
        if remaining <= 0:
            break
        excerpts = []
        for excerpt in material.excerpts:
            if remaining <= 0:
                break
            text = excerpt.text[:min(MAX_EXCERPT_CHARS, remaining)]
            if not text:
                continue
            excerpts.append({
                "source_id": excerpt.source_id,
                "source_name": excerpt.source_name,
                "locator": excerpt.locator,
                "text": text,
            })
            remaining -= len(text)
        if excerpts:
            payload.append({
                "source_id": material.source_id,
                "name": material.name,
                "kind": material.kind,
                "sha256": material.sha256,
                "possibly_truncated": material.possibly_truncated,
                "excerpts": excerpts,
            })
    return payload


def verify_local_evidence(materials: list[LocalMaterial], source_id: str, locator: str, quote: str) -> bool:
    by_id = {material.source_id: material for material in materials}
    material = by_id.get(source_id)
    if material is None:
        return False
    normalized_quote = normalize_evidence_text(quote)
    if not normalized_quote:
        return False
    for excerpt in material.excerpts:
        locator_match = not locator or locator == excerpt.locator or locator in excerpt.locator
        if locator_match and normalized_quote in normalize_evidence_text(excerpt.text):
            return True
    return False



def material_context_coverage(materials: list[LocalMaterial], max_chars: int) -> dict:
    payload = prompt_materials(materials, max_chars=max_chars)
    included_chars = sum(
        len(excerpt["text"])
        for material in payload
        for excerpt in material["excerpts"]
    )
    available_chars = sum(len(excerpt.text) for material in materials for excerpt in material.excerpts)
    source_truncated = [material.name for material in materials if material.possibly_truncated]
    return {
        "available_chars": available_chars,
        "included_chars": included_chars,
        "context_truncated": included_chars < available_chars,
        "source_extraction_truncated": bool(source_truncated),
        "possibly_truncated_files": source_truncated,
        "included_source_ids": [material["source_id"] for material in payload],
    }



def verify_local_evidence_payload(
    payload: list[dict],
    source_id: str,
    source_name: str,
    locator: str,
    quote: str,
) -> bool:
    normalized_quote = normalize_evidence_text(quote)
    if not normalized_quote:
        return False
    for material in payload:
        if material.get("source_id") != source_id or material.get("name") != source_name:
            continue
        for excerpt in material.get("excerpts", []):
            excerpt_locator = str(excerpt.get("locator", ""))
            locator_match = not locator or locator == excerpt_locator
            if locator_match and normalized_quote in normalize_evidence_text(str(excerpt.get("text", ""))):
                return True
    return False
