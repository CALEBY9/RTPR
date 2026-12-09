from __future__ import annotations

import re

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
PREFIX = re.compile(r"^\s*(?:\d+(?:\.\d+)*\.?\s+)?")
TABLE_CAPTION = re.compile(r"^(?:table\s+S?\d+\b|表\s*\d+)", re.IGNORECASE)
FIGURE_CAPTION = re.compile(r"^(?:fig(?:ure)?\.?\s+S?\d+\b|图\s*\d+)", re.IGNORECASE)
CAPTION = re.compile(r"^(?:(?:fig(?:ure)?\.?|table)\s+S?\d+\b|[图表]\s*\d+)", re.IGNORECASE)
AUDIT_ORDER = (
    "caption", "table", "limitations", "methods", "discussion", "results",
    "abstract", "introduction", "unclassified", "references",
)


def classify_text_block(text: str, current_section: str) -> tuple[str, str]:
    first = text.split("\n", 1)[0]
    label = PREFIX.sub("", first).strip()
    normalized = label.casefold().rstrip(":.")
    heading = SECTIONS.get(normalized)
    if heading:
        return "heading", heading
    if TABLE_CAPTION.match(label):
        return "table_caption", current_section
    if FIGURE_CAPTION.match(label):
        return "figure_caption", current_section
    if re.match(r"^(abstract|摘要)\s*[:：]", label, re.IGNORECASE):
        return "heading", "abstract"
    return "text", current_section
