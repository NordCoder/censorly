"""Configurable initial visibility, independent of semantic matching."""

from dataclasses import dataclass
import unicodedata

from .model import Span

DEFAULT_VISIBLE_POS = frozenset({
    "ADP", "CCONJ", "SCONJ", "PART", "PRON", "DET", "INTJ", "AUX", "PUNCT",
})


@dataclass(frozen=True)
class VisibilityPolicy:
    visible_pos: frozenset[str] = DEFAULT_VISIBLE_POS
    show_endings: bool = True
    show_postfixes: bool = True
    show_single_digits: bool = True

    def visible(self, text: str, pos: str) -> bool:
        if text and all(unicodedata.category(c).startswith("P") for c in text):
            return True
        if self.show_single_digits and len(text) == 1 and text in "0123456789":
            return True
        # A multi-digit year must remain hidden even if the tagger mislabels it.
        if any(c.isdigit() for c in text):
            return False
        return pos in self.visible_pos


def safe_ranges(text: str, spans: tuple[Span, ...]) -> tuple[Span, ...]:
    """Fail closed for malformed, overlapping or full-word spans."""
    previous = 0
    total = 0
    for span in spans:
        if not previous <= span.start < span.end <= len(text):
            return ()
        if not text[span.start:span.end].isalpha():
            return ()
        previous = span.end
        total += span.end - span.start
    return spans if total < len(text) else ()
