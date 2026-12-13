"""Reverse lookup candidates for an occurrence, not an unrestricted graph closure."""

from collections import deque
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from functools import lru_cache

from ..lexicon import Lexicon
from ..normalization import normalize
from .policy import BLOCKED, MatchingPolicy
from . import word_families


@dataclass(frozen=True)
class MatchTarget:
    language: str
    text: str
    lemma: str
    pos: str
    forms: tuple[str, ...] = ()
    # None = not yet resolved; () = explicitly uncertain; nonempty = selected.
    sense_ids: tuple[str, ...] | None = None
    entity_id: str | None = None


@dataclass(frozen=True)
class Step:
    kind: str
    origin: str
    destination: str
    source: str


@dataclass(frozen=True)
class Evidence:
    kind: str
    candidate: str
    path: tuple[Step, ...] = ()
    source: str = ""
    reason: str = ""


FormProvider = Callable[[str, str, str], Iterable[str]]


class MatchEngine:
    def __init__(self, graph: Lexicon, policy: MatchingPolicy | None = None,
                 forms: FormProvider | None = None, *, supplemental_derivations: bool = False,
                 supplemental_synonyms: bool = False):
        self.graph = graph
        self.policy = policy or MatchingPolicy()
        self.form_provider = forms
        self.supplemental_derivations = supplemental_derivations
        self.supplemental_synonyms = supplemental_synonyms

    @lru_cache(maxsize=32768)
    def _sense(self, ident: str) -> dict:
        row = self.graph.db.execute("""
            SELECT s.id AS sense_id, s.synset_id, s.source_id, l.id AS lexeme_id,
                   l.language, l.lemma, l.normalized, l.pos
            FROM senses s JOIN lexemes l ON l.id=s.lexeme_id WHERE s.id=?
        """, (ident,)).fetchone()
        if row is None:
            raise ValueError(f"unknown sense: {ident}")
        return dict(row)

    @lru_cache(maxsize=32768)
    def _members(self, synset: str) -> tuple[str, ...]:
        return tuple(m["sense_id"] for m in self.graph.members(synset))

    @lru_cache(maxsize=32768)
    def _forms(self, language: str, lemma: str, pos: str, lexeme_id: int) -> tuple[str, ...]:
        rows = self.graph.db.execute(
            "SELECT normalized FROM word_forms WHERE lexeme_id=?", (lexeme_id,))
        values = {normalize(lemma), *(r[0] for r in rows)}
        if self.form_provider:
            values.update(normalize(form) for form in self.form_provider(language, lemma, pos))
        return tuple(sorted(values - {""}))

    @lru_cache(maxsize=32768)
    def _edges(self, ident: str) -> tuple[Step, ...]:
        sense = self._sense(ident)
        synset = sense["synset_id"]
        edges = [Step("synonym", ident, other, sense["source_id"])
                 for other in self._members(synset) if other != ident]
        for relation in self.graph.relations("sense", ident):
            if relation["kind"] not in self.policy.direct | BLOCKED:
                continue
            other = relation["target_id"] if relation["origin_id"] == ident else relation["origin_id"]
            if other != ident:
                edges.append(Step(relation["kind"], ident, other, relation["source_id"]))
        for relation in self.graph.relations("synset", synset):
            if relation["kind"] not in self.policy.direct | BLOCKED:
                continue
            other_set = relation["target_id"] if relation["origin_id"] == synset else relation["origin_id"]
            if other_set != synset:
                edges.extend(Step(relation["kind"], ident, other, relation["source_id"])
                             for other in self._members(other_set))
        # A lemma-level derivation is safe only when both endpoint lexemes have
        # exactly one sense. Never use a homonym as a bridge between synsets.
        own = self.graph.db.execute(
            "SELECT id FROM senses WHERE lexeme_id=?", (sense["lexeme_id"],)).fetchall()
        if len(own) == 1:
            for relation in self.graph.relations("lexeme", sense["lexeme_id"]):
                other_lexeme = (relation["target_id"] if relation["origin_id"] == sense["lexeme_id"]
                                else relation["origin_id"])
                others = self.graph.db.execute(
                    "SELECT id FROM senses WHERE lexeme_id=?", (other_lexeme,)).fetchall()
                if len(others) == 1 and others[0][0] != ident:
                    kind = relation["kind"]
                    if kind == "derivation_candidate":
                        if not self.supplemental_derivations:
                            continue
                        kind = "derivation"
                    if kind == "synonym_candidate":
                        if not self.supplemental_synonyms:
                            continue
                        kind = "synonym"
                    edges.append(Step(kind, ident, others[0][0], relation["source_id"]))
        return tuple(sorted(set(edges), key=lambda e: (e.kind, e.destination, e.source)))

    @lru_cache(maxsize=2048)
    def _from_sense(self, ident: str, language: str) -> dict[str, Evidence]:
        result: dict[str, Evidence] = {}
        # Direct incompatible relations take priority over a derived path for
        # this pair of senses. Other senses of the same guessed word remain valid.
        forbidden = {e.destination for e in self._edges(ident) if e.kind in BLOCKED}
        frontier = deque([(ident, ())])
        while frontier:
            current, path = frontier.popleft()
            if path:
                if current in forbidden:
                    continue
                sense = self._sense(current)
                if sense["language"] != language:
                    continue
                kind = path[0].kind if len(path) == 1 else "composite"
                for form in self._forms(language, sense["lemma"], sense["pos"], sense["lexeme_id"]):
                    evidence = Evidence(kind, form, path, path[-1].source)
                    old = result.get(form)
                    if old is None or len(path) < len(old.path):
                        result[form] = evidence
            if len(path) >= 2:
                continue
            visited = {ident, *(step.destination for step in path)}
            for step in self._edges(current):
                if step.destination in visited or step.destination in forbidden:
                    continue
                # A rule-generated supplemental edge must never form a chain.
                if path and (step.source.startswith(("uder-","wiktionary-")) or any(e.source.startswith(("uder-","wiktionary-")) for e in path)):
                    continue
                kinds = tuple(e.kind for e in path) + (step.kind,)
                if self.policy.permits(kinds):
                    frontier.append((step.destination, path + (step,)))
        return result

    @lru_cache(maxsize=32768)
    def _direct_family_targets(self, ident: str, language: str):
        """Only explicit sense-to-sense derivations, not synset expansion."""
        forbidden = {e.destination for e in self._edges(ident) if e.kind in BLOCKED}
        result = {}
        for edge in self.graph.relations("sense", ident):
            kind = edge["kind"]
            if kind not in {"derivation", "pertainym"} or kind not in self.policy.direct:
                continue
            other = edge["target_id"] if edge["origin_id"] == ident else edge["origin_id"]
            if other == ident or other in forbidden:
                continue
            sense = self._sense(other)
            if sense["language"] != language:
                continue
            key = (sense["normalized"], sense["pos"])
            result.setdefault(key, (sense, Step(kind, ident, other, edge["source_id"])))
        return result

    def _agreement(self, target: MatchTarget):
        # A WSD abstention need not block an explicit derivation shared by
        # EVERY compatible sense. Intersect lemma/POS, not homographic forms.
        senses = tuple(sorted({r["sense_id"] for r in
                               self.graph.lookup(target.language, target.lemma, target.pos)}))
        if not 2 <= len(senses) <= 24:
            return {}
        groups = [self._direct_family_targets(ident, target.language) for ident in senses]
        common = set(groups[0]).intersection(*(set(g) for g in groups[1:]))
        result = {}
        for key in sorted(common):
            sense, step = groups[0][key]
            for form in self._forms(target.language, sense["lemma"], sense["pos"], sense["lexeme_id"]):
                result[form] = Evidence(step.kind, form, (step,), step.source,
                                        "direct derivation shared by all compatible senses")
        return result

    @lru_cache(maxsize=16384)
    def _reviewed_forms(self, language: str, lemma: str, pos: str):
        values = {normalize(lemma)}
        if self.form_provider:
            values.update(normalize(form) for form in self.form_provider(language, lemma, pos))
        for row in self.graph.db.execute("""
            SELECT f.normalized FROM word_forms f JOIN lexemes l ON l.id=f.lexeme_id
            WHERE l.language=? AND l.normalized=? AND l.pos=?
        """, (language, normalize(lemma), pos)):
            values.add(row[0])
        return tuple(sorted(values - {""}))

    def _selected(self, target: MatchTarget) -> tuple[str, ...]:
        candidates = self.graph.lookup(target.language, target.lemma, target.pos)
        available = {r["sense_id"] for r in candidates}
        if target.sense_ids is None:
            # Even two synonymous-looking senses are not merged without WSD.
            return tuple(available) if len(available) == 1 else ()
        if not set(target.sense_ids) <= available:
            raise ValueError("selected sense does not belong to target lemma/POS/language")
        return tuple(sorted(set(target.sense_ids)))

    def candidates(self, target: MatchTarget) -> dict[str, Evidence]:
        if target.language not in {"ru", "en"} or not normalize(target.text) or not normalize(target.lemma):
            raise ValueError("invalid match target")
        exact = normalize(target.text)
        lemma = normalize(target.lemma)
        # Exact and supplied morphologically validated forms always survive.
        forms = {lemma, *(normalize(form) for form in target.forms)} - {""}
        result = {form: Evidence("inflection", form) for form in sorted(forms)}
        result[exact] = Evidence("exact", exact)
        protected = set(result)
        selected = self._selected(target)
        if selected:
            groups = [self._from_sense(sense, target.language) for sense in selected]
            # Multiple plausible senses: only evidence supported by ALL survives.
            common = set(groups[0]).intersection(*(set(g) for g in groups[1:]))
            for form in sorted(common):
                result.setdefault(form, groups[0][form])
        elif self.policy.derivation_agreement:
            for form, evidence in self._agreement(target).items():
                result.setdefault(form, evidence)
        if self.policy.reviewed_derivations and "derivation" in self.policy.direct:
            for related, pos in word_families.related(target.language, lemma, target.pos):
                for form in self._reviewed_forms(target.language, related, pos):
                    result.setdefault(form, Evidence("reviewed_derivation", form,
                        source=word_families.REVISION,
                        reason=f"direct reviewed lexical pair: {lemma}/{target.pos} ↔ {related}/{pos}"))
        if target.entity_id:
            for row in self.graph.db.execute("""
                SELECT normalized, source_id FROM entity_aliases
                WHERE entity_id=? AND language=? ORDER BY normalized, source_id
            """, (target.entity_id, target.language)):
                result.setdefault(row[0], Evidence("entity_alias", row[0], source=row[1],
                                                   reason=target.entity_id))
        applicable = [o for o in self.policy.overrides
                      if o.language == target.language and o.target == lemma
                      and (o.sense_id is None or selected == (o.sense_id,))]
        for override in applicable:
            if override.decision == "allow":
                result.setdefault(override.guess, Evidence(
                    "override", override.guess, source=f"policy:{self.policy.version}", reason=override.reason))
        # Denials apply after allowances, never to exact/inflection matches.
        for override in applicable:
            if override.decision == "deny" and override.guess not in protected:
                result.pop(override.guess, None)
        for row in self.graph.db.execute("""
            SELECT guess, decision, reason FROM matching_overrides
            WHERE language=? AND target=? ORDER BY guess
        """, (target.language, lemma)):
            if row["decision"] == "allow" and not any(
                o.guess == row["guess"] and o.decision == "deny" for o in applicable):
                result.setdefault(row["guess"], Evidence("override", row["guess"],
                                                         source="local-db", reason=row["reason"]))
            elif row["decision"] == "deny" and row["guess"] not in protected:
                result.pop(row["guess"], None)
        return dict(sorted(result.items()))

    def match(self, guess: str, target: MatchTarget) -> Evidence | None:
        return self.candidates(target).get(normalize(guess))
