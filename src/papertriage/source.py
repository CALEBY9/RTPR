from __future__ import annotations

import re
from dataclasses import dataclass
from hashlib import sha256
from pathlib import Path

import pymupdf


SECTIONS = {
    "abstract": "abstract",
    "summary": "abstract",
    "introduction": "introduction",
    "background": "introduction",
    "methods": "methods",
    "methodology": "methods",
    "materials and methods": "methods",
    "results": "results",
    "discussion": "discussion",
    "results and discussion": "discussion",
    "limitations": "limitations",
    "limitations of the study": "limitations",
    "study limitations": "limitations",
    "conclusion": "discussion",
    "conclusions": "discussion",
    "references": "references",
    "bibliography": "references",
    "摘要": "abstract",
    "引言": "introduction",
    "方法": "methods",
    "材料与方法": "methods",
    "结果": "results",
    "讨论": "discussion",
    "局限性": "limitations",
    "结论": "discussion",
    "参考文献": "references",
}
CAPTION = re.compile(r"^(?:(?:fig(?:ure)?\.?|table)\s+S?\d+\b|[图表]\s*\d+)", re.I)
PREFIX = re.compile(r"^\s*(?:\d+(?:\.\d+)*\.?\s+)?")
AUDIT_ORDER = (
    "caption", "limitations", "methods", "discussion", "results",
    "abstract", "introduction", "unclassified", "references",
)


@dataclass(frozen=True)
class Snippet:
    page: int
    section: str
    text: str


@dataclass(frozen=True)
class Source:
    name: str
    sha256: str
    title: str
    pages: tuple[tuple[str, ...], ...]

    @property
    def blank_pages(self) -> list[int]:
        return [page for page, blocks in enumerate(self.pages, 1) if not blocks]

    def context(self, stage: str, limit: int) -> dict:
        snippets = self.snippets()
        if stage == "screen":
            order = ("abstract", "limitations")
            only_preview = not any(item.section == "abstract" for item in snippets)
            eligible = [item for item in snippets if item.section in order]
            if only_preview:
                preview = snippets[0]
                eligible.insert(0, Snippet(preview.page, "first_text_preview", preview.text[:2000]))
                order = ("first_text_preview", *order)
        else:
            eligible = snippets
            total = sum(len(item.text) for item in eligible)
            order = AUDIT_ORDER if total > limit else None

        if order:
            eligible.sort(key=lambda item: order.index(item.section))
        selected = []
        for item in eligible:
            if limit <= 0:
                break
            text = item.text[:limit]
            selected.append({"pdf_page": item.page, "section": item.section, "text": text})
            limit -= len(text)
        return {
            "title_hint": self.title,
            "pdf_pages": len(self.pages),
            "empty_text_pages": self.blank_pages,
            "context_is_partial": (
                stage == "screen"
                or len(selected) != len(eligible)
                or sum(len(item["text"]) for item in selected) < sum(len(item.text) for item in eligible)
            ),
            "snippets": selected,
        }

    def snippets(self) -> list[Snippet]:
        current = "unclassified"
        snippets = []
        for page, blocks in enumerate(self.pages, 1):
            for block in blocks:
                first = block.split("\n", 1)[0]
                label = PREFIX.sub("", first).strip()
                normalized = label.casefold().rstrip(":.")
                heading = SECTIONS.get(normalized)
                if heading:
                    current = heading
                    snippets.append(Snippet(page, current, block))
                elif CAPTION.match(label) and current != "references":
                    snippets.append(Snippet(page, "caption", block))
                elif re.match(r"^(abstract|摘要)\s*[:：]", label, re.I):
                    current = "abstract"
                    snippets.append(Snippet(page, current, block))
                else:
                    snippets.append(Snippet(page, current, block))
        return snippets


def read_source(pdf: Path) -> Source:
    content = pdf.read_bytes()
    with pymupdf.open(stream=content, filetype="pdf") as document:
        if not document.is_pdf:
            raise ValueError("input is not a PDF")
        if document.needs_pass:
            raise ValueError("encrypted PDF requires an unlocked copy")
        flags = pymupdf.TEXTFLAGS_BLOCKS & ~pymupdf.TEXT_PRESERVE_IMAGES
        pages = tuple(
            tuple(
                block[4].strip()
                for block in page.get_text("blocks", flags=flags, sort=True)
                if block[4].strip()
            )
            for page in document
        )
        if not any(pages):
            raise ValueError("PDF contains no extractable text. Supply an OCR-processed copy.")
        first_block = next(blocks[0] for blocks in pages if blocks)
        title = (document.metadata or {}).get("title") or first_block.splitlines()[0]
    return Source(pdf.name, sha256(content).hexdigest(), title.strip() or pdf.stem, pages)
