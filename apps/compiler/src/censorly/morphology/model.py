"""Intermediate compiler data. Offsets are Unicode code points."""

from dataclasses import dataclass, field


@dataclass(frozen=True, order=True)
class Span:
    start: int
    end: int


@dataclass(frozen=True)
class Token:
    id: int
    text: str
    lemma: str
    pos: str
    tag: str
    morphology: dict[str, str]
    start: int
    end: int
    sentence_id: int
    whitespace_after: str
    language: str
    initially_visible: bool
    visible_ranges: tuple[Span, ...] = ()
    forms: tuple[str, ...] = ()
    ending_source: str = "none"

    def artifact_fields(self) -> dict:
        return {
            "id": self.id, "text": self.text, "lemma": self.lemma,
            "pos": self.pos, "initiallyVisible": self.initially_visible,
            "visibleRanges": [{"start": s.start, "end": s.end} for s in self.visible_ranges],
            "whitespaceAfter": self.whitespace_after,
        }

    def masked(self) -> str:
        if self.initially_visible:
            return self.text
        visible = {i for span in self.visible_ranges for i in range(span.start, span.end)}
        return "".join(char if i in visible else "█" for i, char in enumerate(self.text))


@dataclass(frozen=True)
class Document:
    language: str
    leading_whitespace: str
    tokens: tuple[Token, ...]
    models: dict[str, str] = field(default_factory=dict)

    def reconstruct(self) -> str:
        return self.leading_whitespace + "".join(t.text + t.whitespace_after for t in self.tokens)

    def masked(self) -> str:
        return self.leading_whitespace + "".join(t.masked() + t.whitespace_after for t in self.tokens)
