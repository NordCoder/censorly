"""Experimental answer-level sense agreement; no unrestricted sense union.

Only existing allowed graph paths can authorize a guess. A candidate is
compared against every compatible sense, not merely the runner-up sense.
This policy remains opt-in until independent quality evaluation.
"""

from dataclasses import dataclass, replace
import math

from .engine import Evidence, MatchEngine, MatchTarget

_DIRECT = frozenset({"synonym", "cross_pos_synonym", "derivation"})


@dataclass(frozen=True)
class ContrastPolicy:
    min_score: float = 0.80
    min_margin: float = 0.02
    max_synsets: int = 24

    def __post_init__(self):
        if not (-1 <= self.min_score <= 1 and 0 < self.min_margin <= 2
                and 2 <= self.max_synsets <= 64):
            raise ValueError("invalid answer contrast policy")


def sense_groups(engine: MatchEngine, target: MatchTarget):
    groups = {}
    for row in engine.graph.lookup(target.language, target.lemma, target.pos):
        groups.setdefault(row["synset_id"], []).append(row["sense_id"])
    return {k: tuple(sorted(v)) for k,v in sorted(groups.items())}


class ContextualMatcher:
    def __init__(self, engine: MatchEngine, policy: ContrastPolicy | None = None):
        self.engine = engine
        self.policy = policy or ContrastPolicy()

    def candidates(self, target: MatchTarget, resolution) -> dict[str, Evidence]:
        result = self.engine.candidates(replace(target, sense_ids=resolution.sense_ids))
        # Never override an explicit WSD decision or assume a missing sense.
        if resolution.method != "abstain" or resolution.sense_ids:
            return result
        groups = sense_groups(self.engine, target)
        if not 2 <= len(groups) <= self.policy.max_synsets:
            return result
        supports: dict[str, dict[str, Evidence]] = {}
        for ident, senses in groups.items():
            for guess, evidence in self.engine.candidates(
                replace(target, sense_ids=senses)
            ).items():
                if guess not in result and evidence.kind in _DIRECT and len(evidence.path) == 1:
                    supports.setdefault(guess, {})[ident] = evidence
        scores = {s.synset_id: s.e5_score for s in resolution.scores}
        complete = set(scores) == set(groups) and all(
            isinstance(v, (int,float)) and math.isfinite(v) and -1 <= v <= 1
            for v in scores.values())
        for guess, support in sorted(supports.items()):
            # A global denial still applies to every candidate map; a
            # sense-specific denial makes that particular sense non-supporting.
            if set(support) == set(groups):
                evidence = next(iter(support.values()))
                result[guess] = replace(evidence, reason="answer supported by every compatible synset")
                continue
            if not complete:
                continue
            best = max(support, key=lambda ident: (scores[ident],ident))
            competitor = max(scores[ident] for ident in groups if ident not in support)
            if scores[best] >= self.policy.min_score and scores[best]-competitor >= self.policy.min_margin:
                result[guess] = replace(support[best], reason=(
                    f"answer contrast: supporting={scores[best]:.6f}, competing={competitor:.6f}, "
                    f"supporting_synsets={len(support)}/{len(groups)}"))
        return dict(sorted(result.items()))

    def match(self, guess, target, resolution):
        from ..normalization import normalize
        return self.candidates(target,resolution).get(normalize(guess))
