from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from .ingestion.document import (
    DocumentBlock,
    DocumentModel,
    DocumentPage,
    PageQuality,
)
from .ingestion.registry import DEFAULT_PARSER_REGISTRY
from .ingestion.structure import AUDIT_ORDER, CAPTION, PREFIX, classify_text_block


@dataclass(frozen=True)
class Snippet:
    page: int
    section: str
    text: str
    block_id: str | None = None
    bbox: dict | None = None
    table_id: str | None = None
    row_index: int | None = None
    column_index: int | None = None
    table_header: tuple[str, ...] | None = None
    table_row: tuple[str, ...] | None = None

    @property
    def context_size(self) -> int:
        related = sum(len(value) for value in (self.table_header or ()))
        related += sum(len(value) for value in (self.table_row or ()))
        return len(self.text) + related


@dataclass(frozen=True)
class Source:
    name: str
    sha256: str
    title: str
    pages: tuple[tuple[str, ...], ...]
    document: DocumentModel | None = None

    def __post_init__(self) -> None:
        if self.document is None:
            object.__setattr__(self, "document", self._fixture_document())

    def _fixture_document(self) -> DocumentModel:
        pages: list[DocumentPage] = []
        for page_number, raw_blocks in enumerate(self.pages, 1):
            blocks: list[DocumentBlock] = []
            current_section = "unclassified"
            for reading_order, raw_text in enumerate(raw_blocks):
                text = raw_text.strip()
                if not text:
                    continue
                block_type, next_section = classify_text_block(text, current_section)
                if block_type == "heading":
                    current_section = next_section
                blocks.append(DocumentBlock(
                    block_id=f"p{page_number:04d}b{len(blocks) + 1:04d}",
                    page_number=page_number,
                    block_type=block_type,
                    text=text,
                    reading_order=reading_order,
                    section_path=[current_section],
                    parser_name="synthetic-fixture",
                ))
            char_count = sum(len(block.text) for block in blocks)
            empty = char_count == 0
            pages.append(DocumentPage(
                page_number=page_number,
                blocks=blocks,
                quality=PageQuality(
                    text_char_count=char_count,
                    block_count=len(blocks),
                    table_count=0,
                    is_empty=empty,
                    ocr_suggested=empty,
                    status="empty" if empty else "ok",
                ),
            ))
        if not pages:
            pages.append(DocumentPage(
                page_number=1,
                quality=PageQuality(
                    text_char_count=0,
                    block_count=0,
                    table_count=0,
                    is_empty=True,
                    ocr_suggested=True,
                    status="empty",
                ),
            ))
        return DocumentModel(
            document_id=self.sha256,
            file_name=self.name,
            sha256=self.sha256,
            title=self.title,
            page_count=len(pages),
            parser_name="synthetic-fixture",
            parser_version="1",
            pages=pages,
        )

    @property
    def blank_pages(self) -> list[int]:
        if self.document is not None:
            return self.document.empty_pages
        return [page for page, blocks in enumerate(self.pages, 1) if not blocks]

    def context(self, stage: str, limit: int) -> dict:
        snippets = self.snippets()
        if stage == "screen":
            order = ("abstract", "limitations")
            only_preview = not any(item.section == "abstract" for item in snippets)
            eligible = [item for item in snippets if item.section in order]
            if only_preview and snippets:
                preview = snippets[0]
                eligible.insert(
                    0,
                    Snippet(
                        preview.page,
                        "first_text_preview",
                        preview.text[:2000],
                        preview.block_id,
                        preview.bbox,
                    ),
                )
                order = ("first_text_preview", *order)
        else:
            eligible = snippets
            total = sum(item.context_size for item in eligible)
            order = AUDIT_ORDER if total > limit else None

        if order:
            eligible.sort(key=lambda item: order.index(item.section))
        selected = []
        used = 0
        for item in eligible:
            if limit <= 0:
                break
            if item.table_id:
                if item.context_size > limit:
                    continue
                text = item.text
                consumed = item.context_size
            else:
                text = item.text[:limit]
                consumed = len(text)
            selected.append({
                "pdf_page": item.page,
                "section": item.section,
                "text": text,
                "block_id": item.block_id,
                "bbox": item.bbox,
                "table_id": item.table_id,
                "row_index": item.row_index,
                "column_index": item.column_index,
                "table_header": list(item.table_header) if item.table_header else None,
                "table_row": list(item.table_row) if item.table_row else None,
            })
            limit -= consumed
            used += consumed
        return {
            "title_hint": self.title,
            "pdf_pages": len(self.pages),
            "empty_text_pages": self.blank_pages,
            "context_is_partial": (
                stage == "screen"
                or len(selected) != len(eligible)
                or used < sum(item.context_size for item in eligible)
            ),
            "snippets": selected,
        }

    def snippets(self) -> list[Snippet]:
        assert self.document is not None
        snippets: list[Snippet] = []
        current_section = "unclassified"
        for page in self.document.pages:
            for block in page.blocks:
                if block.block_type == "heading":
                    current_section = block.section_path[-1] if block.section_path else current_section
                    section = current_section
                elif block.block_type in {"table_caption", "figure_caption"} or CAPTION.match(
                    PREFIX.sub("", block.text.split("\n", 1)[0]).strip()
                ):
                    section = "caption"
                else:
                    section = (
                        block.section_path[-1]
                        if block.section_path
                        else current_section
                    )
                snippets.append(Snippet(
                    page=page.page_number,
                    section=section,
                    text=block.text,
                    block_id=block.block_id,
                    bbox=block.bbox.model_dump() if block.bbox else None,
                ))

            for table in page.tables:
                row_indices = sorted({cell.row_index for cell in table.cells})
                for row_index in row_indices:
                    cells = sorted(
                        (cell for cell in table.cells if cell.row_index == row_index),
                        key=lambda cell: cell.column_index,
                    )
                    values = tuple(cell.text for cell in cells)
                    headers = tuple(
                        cell.text for cell in sorted(
                            (cell for cell in table.cells if cell.row_index == 1),
                            key=lambda cell: cell.column_index,
                        )
                    )
                    row_text = " | ".join(value for value in values if value)
                    if row_text:
                        snippets.append(Snippet(
                            page=page.page_number,
                            section="table",
                            text=row_text,
                            table_id=table.table_id,
                            row_index=row_index,
                            table_header=headers or None,
                            table_row=values,
                        ))
        return snippets


def read_source(pdf: Path, parser_name: str = "pymupdf") -> Source:
    document = DEFAULT_PARSER_REGISTRY.parse(parser_name, pdf)
    pages = tuple(
        tuple(block.text for block in page.blocks)
        + tuple(
            row_text
            for table in page.tables
            for row_index in sorted({cell.row_index for cell in table.cells})
            for row_text in [
                " | ".join(
                    cell.text for cell in sorted(
                        (cell for cell in table.cells if cell.row_index == row_index),
                        key=lambda cell: cell.column_index,
                    ) if cell.text
                )
            ]
            if row_text
        )
        for page in document.pages
    )
    if not any(pages):
        raise ValueError("PDF contains no extractable text. Supply an OCR-processed copy.")
    return Source(
        document.file_name,
        document.sha256,
        document.title.strip() or pdf.stem,
        pages,
        document,
    )
