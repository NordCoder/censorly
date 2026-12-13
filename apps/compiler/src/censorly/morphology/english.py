"""English inflections via LemmInflect and conservative orthographic hints."""

from functools import lru_cache

from ..normalization import normalize
from .model import Span
from .comparatives import degree_forms


class EnglishMorphology:
    @lru_cache(maxsize=16384)
    def forms(self, lemma: str, pos: str) -> tuple[str, ...]:
        from lemminflect import getAllInflections
        result = {normalize(lemma)} | degree_forms("en", lemma, pos)
        if pos in {"NOUN", "VERB", "ADJ", "ADV", "AUX"} and lemma.isascii() and lemma.isalpha():
            upos = "VERB" if pos == "AUX" else pos
            for values in getAllInflections(lemma.lower(), upos=upos).values():
                result.update(normalize(form) for form in values)
        return tuple(sorted(result - {""}))


def endings(word: str, lemma: str, tag: str) -> tuple[Span, ...]:
    w, base = word.lower(), lemma.lower()
    if not (w.isascii() and w.isalpha() and base.isascii() and base.isalpha()) or w == base:
        return ()
    options = {
        "NNS": ("s", "es", "ies"), "NNPS": ("s", "es", "ies"),
        "VBZ": ("s", "es", "ies"), "VBD": ("ed", "d", "ied"),
        "VBN": ("ed", "d", "ied"), "VBG": ("ing",),
        "JJR": ("er", "r", "ier"), "RBR": ("er", "r", "ier"),
        "JJS": ("est", "st", "iest"), "RBS": ("est", "st", "iest"),
    }
    for suffix in sorted(options.get(tag, ()), key=len, reverse=True):
        if not w.endswith(suffix):
            continue
        stem = w[:-len(suffix)]
        candidates = {stem}
        if suffix in {"ies", "ied", "ier", "iest"}:
            candidates.add(stem + "y")
        if suffix in {"ing", "ed", "er", "est"}:
            candidates.add(stem + "e")
            if len(stem) > 1 and stem[-1] == stem[-2]:
                candidates.add(stem[:-1])
        if base in candidates and stem:
            return (Span(len(stem), len(w)),)
    return ()
