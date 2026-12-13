"""Russian forms and conservative endings from dictionary paradigms.

A paradigm suffix is NOT necessarily a grammatical ending. Only its
intersection with a POS/case/tense-specific ending inventory is eligible.
Unknown or ambiguous analyses produce no ending instead of guessing.
"""

from functools import lru_cache

from ..normalization import normalize
from .model import Span
from .comparatives import degree_forms

_POS = {
    "NOUN": {"NOUN"}, "PROPN": {"NOUN"}, "ADJ": {"ADJF", "ADJS", "COMP", "PRTF", "PRTS"},
    "VERB": {"VERB", "INFN", "GRND", "PRTF", "PRTS"}, "AUX": {"VERB", "INFN"},
    "ADV": {"ADVB", "COMP"}, "NUM": {"NUMR"}, "PRON": {"NPRO", "ADJF"},
}
_FEATURES = {
    "Case": {"Nom": "nomn", "Gen": "gent", "Dat": "datv", "Acc": "accs",
             "Ins": "ablt", "Loc": "loct", "Voc": "voct"},
    "Number": {"Sing": "sing", "Plur": "plur"},
    "Gender": {"Masc": "masc", "Fem": "femn", "Neut": "neut"},
    "Tense": {"Past": "past", "Pres": "pres", "Fut": "futr"},
    "Person": {"1": "1per", "2": "2per", "3": "3per"},
}
_NOUN_ENDINGS = {
    "nomn": ("ья", "ие", "а", "я", "о", "е", "ы", "и"),
    "gent": ("ьев", "ов", "ев", "ей", "а", "я", "ы", "и"),
    "datv": ("ам", "ям", "у", "ю", "е", "и"),
    "accs": ("ов", "ев", "ей", "а", "я", "у", "ю", "о", "е", "ы", "и"),
    "ablt": ("ами", "ями", "ьми", "ми", "ою", "ею", "ой", "ей", "ом", "ем", "ю"),
    "loct": ("ах", "ях", "е", "и", "у", "ю"),
}
_ADJ_ENDINGS = ("ыми", "ими", "ого", "его", "ому", "ему", "ую", "юю", "ая", "яя",
                "ое", "ее", "ые", "ие", "ым", "им", "ых", "их", "ой", "ей",
                "ом", "ем", "ый", "ий", "а", "о", "ы", "и")
_VERB_ENDINGS = ("ете", "ите", "ешь", "ишь", "ёшь", "ем", "им", "ём", "ет", "ит",
                 "ёт", "ут", "ют", "ат", "ят", "у", "ю")


def compatible(parse, pos: str) -> bool:
    return parse.tag.POS in _POS.get(pos, set())


def feature_matches(parse, features: dict[str, str]) -> bool:
    for name, mapping in _FEATURES.items():
        expected = mapping.get(features.get(name, ""))
        if expected is None:
            continue
        actual = getattr(parse.tag, {"Case": "case", "Number": "number", "Gender": "gender",
                                     "Tense": "tense", "Person": "person"}[name])
        if actual is not None and actual != expected:
            if (expected, actual) not in {("gent", "gen2"), ("loct", "loc2"), ("accs", "acc2")}:
                return False
    return True


class RussianMorphology:
    def __init__(self):
        import pymorphy3
        self.analyzer = pymorphy3.MorphAnalyzer()

    @lru_cache(maxsize=16384)
    def forms(self, lemma: str, pos: str) -> tuple[str, ...]:
        result = {normalize(lemma)} | degree_forms("ru", lemma, pos)
        for parse in self.analyzer.parse(lemma):
            if (parse.is_known and compatible(parse, pos)
                    and normalize(parse.normal_form) == normalize(lemma)):
                for form in parse.lexeme:
                    # Do not silently include a different UD part of speech.
                    if compatible(form, pos):
                        result.add(normalize(form.word))
        return tuple(sorted(result - {""}))

    @lru_cache(maxsize=4096)
    def known_surface_forms(self, word: str) -> tuple[str, ...]:
        """Known analyses of the actual surface, not a predicted token lemma.

        Used for exact/inflection fallback only; these forms never seed an
        additional word-formation family. Include every known paradigm.
        """
        result = {normalize(word)}
        for spelling in {word.lower(), normalize(word)}:
            for parse in self.analyzer.parse(spelling):
                if parse.is_known:
                    result.update(normalize(form.word) for form in parse.lexeme)
        return tuple(sorted(result - {""}))

    @lru_cache(maxsize=16384)
    def is_ordinal(self, word: str, lemma: str) -> bool:
        # OpenCorpora marks ordinal adjectives with Anum. Require a known
        # analysis of the actual surface and the selected lemma.
        return any(p.is_known and "Anum" in p.tag and
                   normalize(p.normal_form)==normalize(lemma)
                   for p in self.analyzer.parse(word))

    def endings(self, word: str, lemma: str, pos: str,
                features: dict[str, str], show_postfixes: bool) -> tuple[Span, ...]:
        if not word.isalpha() or pos not in {"NOUN", "PROPN", "ADJ", "VERB", "AUX"}:
            return ()
        candidates = []
        for parse in self.analyzer.parse(word):
            if not (parse.is_known and compatible(parse, pos)
                    and normalize(parse.normal_form) == normalize(lemma)
                    and feature_matches(parse, features)):
                continue
            stack = parse.methods_stack
            if len(stack) != 1 or stack[0][0].__class__.__name__ != "DictionaryAnalyzer":
                candidates.append(())
                continue
            _, _, paradigm, index = stack[0]
            _, _, suffix = self.analyzer.dictionary.build_paradigm_info(paradigm)[index]
            candidates.append(_ending(word, suffix, parse.tag, pos, show_postfixes))
        return candidates[0] if candidates and all(c == candidates[0] for c in candidates) else ()


def _ending(word: str, suffix: str, tag, pos: str, show_postfixes: bool) -> tuple[Span, ...]:
    lower = word.lower()
    if not suffix or not lower.endswith(suffix.lower()):
        return ()
    postfix = ""
    if pos in {"VERB", "AUX"} and lower.endswith(("ся", "сь")) and suffix.endswith(("ся", "сь")):
        postfix = lower[-2:]
    core = lower[:-len(postfix)] if postfix else lower
    suffix = suffix[:-len(postfix)] if postfix else suffix
    allowed: tuple[str, ...] = ()
    if pos in {"NOUN", "PROPN"}:
        # Some paradigm suffixes include stem material; use conservative
        # grammatical endings. -ья/-ие/-ьев are not whole endings.
        allowed = tuple(x for x in _NOUN_ENDINGS.get(tag.case, ()) if x not in {"ья", "ие", "ьев", "ьми"})
    elif pos == "ADJ" and tag.POS in {"ADJF", "ADJS", "PRTF", "PRTS"}:
        allowed = _ADJ_ENDINGS
    elif pos in {"VERB", "AUX"} and tag.POS == "VERB":
        allowed = ("а", "о", "и") if tag.tense == "past" else _VERB_ENDINGS
    ending = next((x for x in sorted(allowed, key=len, reverse=True)
                   if suffix.lower().endswith(x) and core.endswith(x)), "")
    spans = []
    if ending:
        spans.append(Span(len(core) - len(ending), len(core)))
    if postfix and show_postfixes:
        spans.append(Span(len(core), len(word)))
    return tuple(spans)
