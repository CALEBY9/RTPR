from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from ..schema import Record


class BoundingBox(Record):
    x0: float
    y0: float
    x1: float
    y1: float

    @model_validator(mode="after")
    def ordered_coordinates(self):
        if self.x1 < self.x0 or self.y1 < self.y0:
            raise ValueError("bounding-box coordinates must be ordered")
        return self

    def as_list(self) -> list[float]:
        return [self.x0, self.y0, self.x1, self.y1]


class DocumentBlock(Record):
    block_id: str
    page_number: int = Field(ge=1)
    block_type: Literal["text", "heading", "caption", "table_caption", "figure_caption", "unknown"]
    text: str = Field(min_length=1)
    bbox: BoundingBox | None = None
    reading_order: int = Field(ge=0)
    section_path: list[str] = Field(default_factory=list)
    parser_name: str = "pymupdf"


class TableCell(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, str_strip_whitespace=True)

    row_index: int = Field(ge=1)
    column_index: int = Field(ge=1)
    text: str
    bbox: BoundingBox | None = None


class DocumentTable(Record):
    table_id: str
    page_number: int = Field(ge=1)
    bbox: BoundingBox | None = None
    row_count: int = Field(ge=0)
    column_count: int = Field(ge=0)
    cells: list[TableCell] = Field(default_factory=list)
    caption: str | None = None
    extraction_method: str = "pymupdf.find_tables"

    @model_validator(mode="after")
    def cells_within_dimensions(self):
        for cell in self.cells:
            if cell.row_index > self.row_count or cell.column_index > self.column_count:
                raise ValueError("table cell index exceeds declared dimensions")
        return self


class FigureReference(Record):
    figure_id: str
    page_number: int = Field(ge=1)
    caption: str
    block_id: str
    bbox: BoundingBox | None = None


class PageQuality(Record):
    text_char_count: int = Field(ge=0)
    block_count: int = Field(ge=0)
    table_count: int = Field(ge=0)
    is_empty: bool
    ocr_suggested: bool
    status: Literal["ok", "review_required", "empty"]
    warnings: list[str] = Field(default_factory=list)


class DocumentPage(Record):
    page_number: int = Field(ge=1)
    width: float | None = Field(default=None, gt=0)
    height: float | None = Field(default=None, gt=0)
    rotation: int = 0
    blocks: list[DocumentBlock] = Field(default_factory=list)
    tables: list[DocumentTable] = Field(default_factory=list)
    figures: list[FigureReference] = Field(default_factory=list)
    quality: PageQuality

    @model_validator(mode="after")
    def page_items_match_page(self):
        if any(block.page_number != self.page_number for block in self.blocks):
            raise ValueError("document block page number does not match its page")
        if any(table.page_number != self.page_number for table in self.tables):
            raise ValueError("table page number does not match its page")
        if any(figure.page_number != self.page_number for figure in self.figures):
            raise ValueError("figure page number does not match its page")
        return self


class DocumentModel(Record):
    schema_version: str = "1.0"
    document_id: str
    file_name: str
    sha256: str
    title: str
    page_count: int = Field(ge=1)
    parser_name: str
    parser_version: str
    pages: list[DocumentPage]
    warnings: list[str] = Field(default_factory=list)

    @model_validator(mode="after")
    def validate_page_sequence_and_ids(self):
        numbers = [page.page_number for page in self.pages]
        if numbers != list(range(1, self.page_count + 1)):
            raise ValueError("document pages must be sequential and match page_count")
        block_ids = [
            block.block_id
            for page in self.pages
            for block in page.blocks
        ]
        if len(block_ids) != len(set(block_ids)):
            raise ValueError("document block IDs must be unique")
        table_ids = [
            table.table_id
            for page in self.pages
            for table in page.tables
        ]
        if len(table_ids) != len(set(table_ids)):
            raise ValueError("document table IDs must be unique")
        return self

    @property
    def empty_pages(self) -> list[int]:
        return [page.page_number for page in self.pages if page.quality.is_empty]

    @property
    def block_index(self) -> dict[str, DocumentBlock]:
        return {
            block.block_id: block
            for page in self.pages
            for block in page.blocks
        }

    @property
    def table_index(self) -> dict[str, DocumentTable]:
        return {
            table.table_id: table
            for page in self.pages
            for table in page.tables
        }
