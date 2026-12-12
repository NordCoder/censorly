"""Build stable, sense-specific descriptions from lexical data."""

from dataclasses import dataclass
from functools import lru_cache
import re

from ..lexicon import Lexicon
from ..normalization import normalize

_WORD = re.compile(r"[^\W\d_]+", re.UNICODE)
_STOP = frozenset(("a an the of to in on at for and or with by from is are was were "
                   "be as it that this which и в во на не ни по из за от до к ко "
                   "с со о об при для или а но как что это тот").split())


def terms(text: str) -> frozenset[str]:
    return frozenset(t for t in _WORD.findall(normalize(text))
                     if len(t) > 1 and t not in _STOP)


@dataclass(frozen=True)
class Profile:
    synset_id: str
    language: str
    definition: str
    label: str
    members: tuple[str, ...]
    related_terms: tuple[str, ...]

    def primary(self) -> frozenset[str]:
        return terms(" ".join((self.definition, self.label, *self.members)))

    def expanded(self) -> frozenset[str]:
        return terms(" ".join(self.related_terms)) - self.primary()

    def passage(self) -> str:
        # Keep the description bounded and order stable for cache keys.
        main = " ; ".join(x for x in (self.definition, self.label, ", ".join(self.members)) if x)
        related = ", ".join(self.related_terms)
        return (" ; ".join(x for x in (main, related) if x))[:1800]


class Profiles:
    def __init__(self, graph: Lexicon):
        self.graph = graph

    @lru_cache(maxsize=16384)
    def get(self, synset_id: str) -> Profile:
        row = self.graph.db.execute("""
            SELECT y.definition,y.label,s.language FROM synsets y
            JOIN sources s ON s.id=y.source_id WHERE y.id=?
        """, (synset_id,)).fetchone()
        if row is None:
            raise ValueError(f"unknown synset: {synset_id}")
        members = tuple(sorted({normalize(m["lemma"]) for m in self.graph.members(synset_id)}))
        # Hierarchy helps interpret a meaning, but does NOT authorize game matches.
        # Only outgoing hypernyms and direct cross-POS links; bounded expansion.
        related = set()
        for edge in self.graph.relations("synset", synset_id):
            if edge["kind"] == "hypernym" and edge["origin_id"] == synset_id:
                other = edge["target_id"]
            elif edge["kind"] == "cross_pos_synonym":
                other = edge["target_id"] if edge["origin_id"] == synset_id else edge["origin_id"]
            else:
                continue
            related.update(normalize(m["lemma"]) for m in self.graph.members(other))
        return Profile(synset_id, row["language"], row["definition"], row["label"],
                       members, tuple(sorted(related)[:24]))
