"""Surface-to-family intersection on a materialized immutable snapshot.

No source traversal, contextual POS selection, semantic inference, or expansion
through a second surface. A known inflection fallback is independent evidence.
"""
from functools import lru_cache

from ..normalization import normalize
from .engine import Evidence


class FamilyMatcher:
    def __init__(self,lexicon,known_forms=None):
        self.lexicon = lexicon
        self.known_forms = known_forms
        # Instance-owned cache; discarded with the snapshot, never shared
        # between a replaced DB and its predecessor. Bound total entries.
        self._family_surfaces = lru_cache(maxsize=256)(lexicon.family_surfaces)

    def require_language(self,language):
        if language != "ru":
            raise ValueError("family compilation supports Russian articles only")

    def candidates(self,target):
        self.require_language(target.language)
        exact = normalize(target.text)
        if not exact:
            raise ValueError("invalid target")
        # No token lemma, POS or contextual prediction can seed a family.
        values = {word:Evidence("family",word,reason="shared materialized family")
                  for word in self._family_surfaces(exact)}
        if self.known_forms is not None:
            for word in self.known_forms(target.text):
                key = normalize(word)
                if key:
                    values.setdefault(key,Evidence("inflection",key,reason="known surface paradigm"))
        values[exact] = Evidence("exact",exact)
        return dict(sorted(values.items()))

    def match(self,guess,target):
        return self.candidates(target).get(normalize(guess))
