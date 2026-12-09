from __future__ import annotations

from hashlib import sha256
from pathlib import Path
from typing import Any

import pymupdf

from ..document import (
    BoundingBox,
    DocumentBlock,
    DocumentModel,
    DocumentPage,
    DocumentTable,
    FigureReference,
    PageQuality,
    TableCell,
)
from ..structure import classify_text_block


def _box(values: Any) -> BoundingBox | None:
    if values is None:
        return None
    try:
        x0, y0, x1, y1 = values
        return BoundingBox(x0=float(x0), y0=float(y0), x1=float(x1), y1=float(y1))
    except (TypeError, ValueError):
        return None


def _table_caption(blocks: list[DocumentBlock], table_box: BoundingBox | None) -> str | None:
    if table_box is None:
        return None
    candidates = [
        block for block in blocks
        if block.block_type == "table_caption"
        and block.bbox is not None
        and block.bbox.y1 <= table_box.y0
    ]
    return candidates[-1].text if candidates else None


def _extract_tables(page: Any, page_number: int, blocks: list[DocumentBlock]) -> tuple[list[DocumentTable], list[str]]:
    tables: list[DocumentTable] = []
    warnings: list[str] = []
    if not hasattr(page, "find_tables"):
        return tables, ["PyMuPDF table detection is unavailable in this version."]
    try:
        finder = page.find_tables()
        found = getattr(finder, "tables", []) or []
        for table_number, table in enumerate(found, 1):
            rows = table.extract() or []
            row_count = len(rows)
            column_count = max((len(row) for row in rows), default=0)
            rectangles = getattr(table, "cells", []) or []
            cells: list[TableCell] = []
            for row_index, row in enumerate(rows, 1):
                for column_index, value in enumerate(row, 1):
                    flat_index = (row_index - 1) * column_count + (column_index - 1)
                    rect = rectangles[flat_index] if flat_index < len(rectangles) else None
                    cells.append(TableCell(
                        row_index=row_index,
                        column_index=column_index,
                        text="" if value is None else str(value).strip(),
                        bbox=_box(rect),
                    ))
            table_box = _box(getattr(table, "bbox", None))
            tables.append(DocumentTable(
                table_id=f"p{page_number:04d}t{table_number:04d}",
                page_number=page_number,
                bbox=table_box,
                row_count=row_count,
                column_count=column_count,
                cells=cells,
                caption=_table_caption(blocks, table_box),
            ))
    except (AttributeError, RuntimeError, TypeError, ValueError) as error:  # parser failure is recorded; text extraction remains usable
        warnings.append(f"Table extraction failed ({type(error).__name__}).")
    return tables, warnings


class PyMuPDFAdapter:
    name = "pymupdf"

    def parse(self, path: Path) -> DocumentModel:
        content = path.read_bytes()
        with pymupdf.open(stream=content, filetype="pdf") as pdf:
            if not pdf.is_pdf:
                raise ValueError("input is not a PDF")
            if pdf.needs_pass:
                raise ValueError("encrypted PDF requires an unlocked copy")
            if len(pdf) < 1:
                raise ValueError("PDF contains no pages")

            pages: list[DocumentPage] = []
            document_warnings: list[str] = []
            flags = pymupdf.TEXTFLAGS_BLOCKS & ~pymupdf.TEXT_PRESERVE_IMAGES
            for page_number, page in enumerate(pdf, 1):
                raw_blocks = page.get_text("blocks", flags=flags, sort=True)
                blocks: list[DocumentBlock] = []
                figures: list[FigureReference] = []
                current_section = "unclassified"
                for reading_order, raw in enumerate(raw_blocks):
                    if len(raw) < 5:
                        continue
                    text = str(raw[4]).strip()
                    if not text:
                        continue
                    block_type, next_section = classify_text_block(text, current_section)
                    if block_type == "heading":
                        current_section = next_section
                    block_id = f"p{page_number:04d}b{len(blocks) + 1:04d}"
                    block = DocumentBlock(
                        block_id=block_id,
                        page_number=page_number,
                        block_type=block_type,
                        text=text,
                        bbox=_box(raw[:4]),
                        reading_order=reading_order,
                        section_path=[current_section],
                    )
                    blocks.append(block)
                    if block_type == "figure_caption":
                        figures.append(FigureReference(
                            figure_id=f"p{page_number:04d}f{len(figures) + 1:04d}",
                            page_number=page_number,
                            caption=text,
                            block_id=block_id,
                            bbox=block.bbox,
                        ))

                tables, table_warnings = _extract_tables(page, page_number, blocks)
                document_warnings.extend(
                    f"Page {page_number}: {warning}" for warning in table_warnings
                )
                table_chars = sum(len(cell.text) for table in tables for cell in table.cells)
                text_chars = sum(len(block.text) for block in blocks) + table_chars
                empty = text_chars == 0
                page_warnings = list(table_warnings)
                if empty:
                    page_warnings.append("No native text or extractable table cells detected; OCR may be required.")
                quality = PageQuality(
                    text_char_count=text_chars,
                    block_count=len(blocks),
                    table_count=len(tables),
                    is_empty=empty,
                    ocr_suggested=empty,
                    status="empty" if empty else ("review_required" if page_warnings else "ok"),
                    warnings=page_warnings,
                )
                pages.append(DocumentPage(
                    page_number=page_number,
                    width=float(page.rect.width),
                    height=float(page.rect.height),
                    rotation=int(page.rotation),
                    blocks=blocks,
                    tables=tables,
                    figures=figures,
                    quality=quality,
                ))

            first_text = next(
                (block.text.splitlines()[0] for page in pages for block in page.blocks),
                path.stem,
            )
            title = ((pdf.metadata or {}).get("title") or first_text).strip() or path.stem

        digest = sha256(content).hexdigest()
        return DocumentModel(
            document_id=digest,
            file_name=path.name,
            sha256=digest,
            title=title,
            page_count=len(pages),
            parser_name=self.name,
            parser_version=str(getattr(pymupdf, "VersionBind", "unknown")),
            pages=pages,
            warnings=document_warnings,
        )
