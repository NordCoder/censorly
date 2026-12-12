"""Optional local Slovorez adapter; explicit model path, no auto-download."""

from functools import lru_cache
from pathlib import Path

from ..normalization import normalize
from .model import Span
from .visibility import safe_ranges


class SlovorezEndings:
    def __init__(self, path: Path, minimum_score: float = 0.85):
        if not path.exists():
            raise ValueError(f"Slovorez model path does not exist: {path}")
        from slovorez import Slovorez
        self.model = Slovorez.from_pretrained(str(path))
        self.minimum_score = minimum_score

    @lru_cache(maxsize=16384)
    def endings(self, word: str, show_postfixes: bool) -> tuple[Span, ...]:
        predictions = self.model.predict(word, use_viterbi=True)
        return extract_ranges(word, predictions, self.minimum_score, show_postfixes)


def extract_ranges(word: str, predictions, threshold: float,
                   show_postfixes: bool) -> tuple[Span, ...]:
    if len(predictions) != 1 or not word.isalpha():
        return ()
    item = predictions[0]
    if normalize(item["word"]) != normalize(word):
        return ()
    spans = []
    cursor = 0
    pieces = item["morphemes"]
    if normalize("".join(m.text for m in pieces)) != normalize(word):
        return ()
    for m in pieces:
        end = cursor + len(m.text)
        kind = getattr(m.type, "name", str(m.type)).split(".")[-1]
        if m.score >= threshold and (kind == "END" or (show_postfixes and kind == "POSTFIX")):
            spans.append(Span(cursor, end))
        cursor = end
    return safe_ranges(word, tuple(spans))
