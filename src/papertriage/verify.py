from __future__ import annotations

import re
import unicodedata

from rapidfuzz.fuzz import partial_ratio

from .schema import Evidence, HAN, QuoteCheck
from .source import Source


LIGATURES = str.maketrans({"ﬀ": "ff", "ﬁ": "fi", "ﬂ": "fl", "ﬃ": "ffi", "ﬄ": "ffl"})


def normalize(text: str) -> str:
    text = unicodedata.normalize("NFC", text.translate(LIGATURES)).replace("\u00ad", "")
    text = re.sub(r"(?<=\w)-[ \t]*\r?\n[ \t]*(?=\w)", "-", text)
    return " ".join(text.split())


def _word_character(character: str) -> bool:
    return character.isalnum() and HAN.fullmatch(character) is None


def _contains(pattern: re.Pattern, block: str, quote: str) -> bool:
    for match in pattern.finditer(block):
        before, after = block[:match.start()], block[match.end():]
        if before and _word_character(quote[0]) and _word_character(before[-1]):
            continue
        if after and _word_character(quote[-1]) and _word_character(after[0]):
            continue
        if quote[0].isdigit() and len(before) >= 2 and before[-2].isdigit() and before[-1] in ".,":
            continue
        if quote[-1].isdigit() and len(after) >= 2 and after[0] in ".," and after[1].isdigit():
            continue
        return True
    return False


class Verifier:
    def __init__(self, source: Source):
        self.pages = tuple(tuple(normalize(block) for block in page) for page in source.pages)

    def check(self, evidence: Evidence) -> QuoteCheck:
        page = evidence.pdf_page
        if page > len(self.pages):
            return QuoteCheck(status="invalid_page", evidence=evidence)

        quote = normalize(evidence.verbatim_quote)
        pattern = re.compile(re.escape(quote))
        if any(_contains(pattern, text, quote) for text in self.pages[page - 1]):
            return QuoteCheck(status="exact_on_page", evidence=evidence)

        elsewhere = [
            number
            for number, blocks in enumerate(self.pages, 1)
            if number != page and any(_contains(pattern, text, quote) for text in blocks)
        ]
        if elsewhere:
            return QuoteCheck(status="exact_elsewhere", evidence=evidence, candidate_pages=elsewhere)

        score = max((partial_ratio(quote, block) for block in self.pages[page - 1]), default=0.0)
        if score >= 85:
            return QuoteCheck(status="similar_on_page", evidence=evidence, similarity=round(score, 1))
        return QuoteCheck(status="not_found", evidence=evidence)
