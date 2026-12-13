"""Contextual WSD with conservative abstention and auditable scores."""

from collections import Counter
from dataclasses import dataclass
import math

from ..lexicon import Lexicon
from ..matching import MatchTarget
from ..morphology.model import Document
from ..normalization import normalize
from .embeddings import Encoder, VectorCache, cosine, unit_vector
from .profiles import Profiles, terms


@dataclass(frozen=True)
class ResolverPolicy:
    lesk_min_hits: int = 2
    lesk_min_margin: float = 1.0
    e5_min_score: float = 0.80
    e5_min_margin: float = 0.035

    def __post_init__(self):
        if (self.lesk_min_hits < 1 or not 0 < self.lesk_min_margin
                or not -1 <= self.e5_min_score <= 1 or not 0 < self.e5_min_margin <= 2
                or not all(math.isfinite(v) for v in (
                    self.lesk_min_margin, self.e5_min_score, self.e5_min_margin))):
            raise ValueError("invalid resolver thresholds")


@dataclass(frozen=True)
class SenseScore:
    synset_id: str
    sense_ids: tuple[str, ...]
    lesk_score: float
    unique_hits: tuple[str, ...]
    e5_score: float | None = None


@dataclass(frozen=True)
class Resolution:
    sense_ids: tuple[str, ...]
    method: str
    reason: str
    scores: tuple[SenseScore, ...] = ()


class ContextResolver:
    def __init__(self, graph: Lexicon, *, policy: ResolverPolicy | None = None,
                 encoder: Encoder | None = None, cache: VectorCache | None = None,
                 term_expander=None):
        if cache is not None and encoder is None:
            raise ValueError("embedding cache requires an encoder")
        self.graph = graph
        self.profiles = Profiles(graph)
        self.policy = policy or ResolverPolicy()
        self.encoder = encoder
        self.cache = cache
        self.term_expander = term_expander

    def resolve(self, target: MatchTarget, context: str,
                *, context_lemmas: tuple[str, ...] = ()) -> Resolution:
        rows = self.graph.lookup(target.language, target.lemma, target.pos)
        grouped = {}
        for row in rows:
            grouped.setdefault(row["synset_id"], []).append(row["sense_id"])
        if not grouped:
            return Resolution((), "none", "no lexical candidates for target lemma/POS")
        if len(grouped) == 1:
            return Resolution(tuple(sorted(next(iter(grouped.values())))), "unambiguous",
                              "one compatible synset")
        ids = sorted(grouped)
        profiles = [self.profiles.get(i) for i in ids]
        # Remove the focus word and forms: homonym spelling is not evidence.
        focus = terms(" ".join((target.text, target.lemma, *target.forms)))
        observed = terms(" ".join((context, *context_lemmas))) - focus
        if self.term_expander is None:
            primary = [p.primary() - focus for p in profiles]
            expanded = [p.expanded() - focus for p in profiles]
        else:
            # Compare canonical forms only to avoid counting both a word
            # and its lemma as two independent pieces of evidence.
            focus = self.term_expander(target.lemma) | terms(target.lemma)
            observed = (terms(" ".join(context_lemmas)) if context_lemmas
                        else self.term_expander(context)) - focus
            primary = [self.term_expander(" ".join((p.definition,p.label,*p.members))) - focus
                       for p in profiles]
            expanded = [self.term_expander(" ".join(p.related_terms)) - focus - a
                        for p,a in zip(profiles,primary)]
        frequencies = Counter(term for a,b in zip(primary, expanded) for term in a | b)
        scores = []
        for i, ident in enumerate(ids):
            direct_hits = observed & primary[i]
            related_hits = observed & expanded[i]
            unique = tuple(sorted(t for t in direct_hits | related_hits if frequencies[t] == 1))
            score = sum(1/frequencies[t] for t in direct_hits)
            score += sum(0.35/frequencies[t] for t in related_hits)
            scores.append(SenseScore(ident, tuple(sorted(grouped[ident])), score, unique))
        ranked = sorted(scores, key=lambda s: (-s.lesk_score, s.synset_id))
        first, second = ranked[:2]
        if (len(first.unique_hits) >= self.policy.lesk_min_hits
                and first.lesk_score - second.lesk_score >= self.policy.lesk_min_margin):
            return Resolution(first.sense_ids, "lesk", "distinctive contextual overlap", tuple(ranked))
        if not observed:
            return Resolution((), "abstain", "no informative context", tuple(ranked))
        if self.encoder is None:
            return Resolution((), "abstain", "insufficient Lesk evidence; no encoder", tuple(ranked))
        # A missing description cannot safely compete in an embedding ranking.
        # Require information beyond the shared focus form for every candidate.
        if any(not (a | b) for a,b in zip(primary, expanded)):
            return Resolution((), "abstain", "incomplete candidate descriptions", tuple(ranked))
        passages = [p.passage() for p in profiles]
        query = self.encoder.encode([context], role="query")
        if len(query) != 1:
            raise ValueError("encoder returned wrong query count")
        q = unit_vector(query[0], self.encoder.dimension)
        vectors = (self.cache.passages(self.encoder, passages) if self.cache
                   else self.encoder.encode(passages, role="passage"))
        if len(vectors) != len(scores):
            raise ValueError("encoder returned wrong passage count")
        from dataclasses import replace
        scored = [replace(s, e5_score=cosine(q, unit_vector(v, self.encoder.dimension)))
                  for s,v in zip(scores,vectors)]
        ranked = sorted(scored, key=lambda s: (-s.e5_score, s.synset_id))
        first, second = ranked[:2]
        if (first.e5_score >= self.policy.e5_min_score
                and first.e5_score - second.e5_score >= self.policy.e5_min_margin):
            return Resolution(first.sense_ids, "e5", "similarity and margin passed", tuple(ranked))
        return Resolution((), "abstain", "embedding score or margin insufficient", tuple(ranked))


@dataclass(frozen=True)
class ResolvedToken:
    token_id: int
    target: MatchTarget
    resolution: Resolution


def resolve_document(document: Document, resolver: ContextResolver,
                     *, radius: int = 24) -> tuple[ResolvedToken, ...]:
    if not 1 <= radius <= 128:
        raise ValueError("invalid context radius")
    tokens = document.tokens
    results = []
    for i, token in enumerate(tokens):
        if token.initially_visible or token.language not in {"ru", "en"}:
            continue
        target = MatchTarget(token.language, token.text, token.lemma, token.pos, token.forms)
        window = [t for t in tokens[max(0,i-radius):i+radius+1]
                  if t.sentence_id == token.sentence_id]
        # Mark the exact occurrence; do not resolve a lemma globally.
        context = "".join(
            (f"[{t.text}]" if t.id == token.id else t.text) + t.whitespace_after for t in window
        ).strip()
        lemmas = tuple(t.lemma for t in window if t.id != token.id and t.language == token.language)
        resolution = resolver.resolve(target, context, context_lemmas=lemmas)
        from dataclasses import replace
        results.append(ResolvedToken(token.id, replace(target, sense_ids=resolution.sense_ids), resolution))
    return tuple(results)
