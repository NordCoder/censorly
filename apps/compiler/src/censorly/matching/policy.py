"""Bounded paths. A relation in the dictionary is not a game rule."""

from dataclasses import dataclass
import json
from pathlib import Path

from ..normalization import normalize

DIRECT = frozenset({"synonym", "cross_pos_synonym", "derivation", "pertainym"})
COMPOSITE = frozenset({
    ("synonym", "derivation"), ("derivation", "synonym"),
    ("cross_pos_synonym", "derivation"), ("derivation", "cross_pos_synonym"),
    ("synonym", "pertainym"), ("pertainym", "synonym"),
})
BLOCKED = frozenset({
    "antonym", "hypernym", "hyponym", "instance_hypernym", "instance_hyponym",
    "holonym", "meronym",
})


@dataclass(frozen=True)
class Override:
    language: str
    guess: str
    target: str
    decision: str
    reason: str
    sense_id: str | None = None


@dataclass(frozen=True)
class MatchingPolicy:
    direct: frozenset[str] = DIRECT
    composite: frozenset[tuple[str, str]] = COMPOSITE
    overrides: tuple[Override, ...] = ()
    version: str = "2"
    reviewed_derivations: bool = True
    derivation_agreement: bool = True

    def __post_init__(self):
        if type(self.reviewed_derivations) is not bool or type(self.derivation_agreement) is not bool:
            raise ValueError("invalid derivation flags")
        if not self.direct <= DIRECT or not self.composite <= COMPOSITE:
            raise ValueError("policy cannot enable unsafe or unbounded paths")
        if any(not set(path) <= self.direct for path in self.composite):
            raise ValueError("composite paths require their direct relations")
        seen = set()
        for o in self.overrides:
            key = (o.language, o.guess, o.target, o.sense_id)
            if (o.language not in {"ru", "en"} or o.decision not in {"allow", "deny"}
                    or not o.reason.strip() or not o.guess or not o.target
                    or normalize(o.guess) != o.guess or normalize(o.target) != o.target
                    or key in seen):
                raise ValueError("invalid or duplicate matching override")
            seen.add(key)

    def permits(self, path: tuple[str, ...]) -> bool:
        return (len(path) == 1 and path[0] in self.direct) or path in self.composite

    @classmethod
    def load(cls, path: Path):
        data = json.loads(path.read_text(encoding="utf-8"))
        if set(data) - {"version", "direct", "composite", "overrides", "reviewed_derivations", "derivation_agreement"}:
            raise ValueError("unknown matching policy field")
        return cls(
            direct=frozenset(data.get("direct", sorted(DIRECT))),
            composite=frozenset(tuple(p) for p in data.get("composite", sorted(COMPOSITE))),
            overrides=tuple(Override(**o) for o in data.get("overrides", [])),
            version=str(data.get("version", "2")),
            reviewed_derivations=data.get("reviewed_derivations", True),
            derivation_agreement=data.get("derivation_agreement", True),
        )
