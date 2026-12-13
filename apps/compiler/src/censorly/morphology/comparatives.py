"""Small, explicit suppletive degree families (not fuzzy stemming)."""

from ..normalization import normalize

_FAMILIES = {
    ("en", "ADJ"): (("good", "better", "best"), ("bad", "worse", "worst")),
    ("en", "ADV"): (("well", "better", "best"), ("badly", "worse", "worst")),
    ("ru", "ADJ"): (("хороший", "лучше", "лучший", "наилучший"),
                    ("плохой", "хуже", "худший", "наихудший")),
    ("ru", "ADV"): (("хорошо", "лучше"), ("плохо", "хуже")),
}


def degree_forms(language, lemma, pos):
    word = normalize(lemma)
    for family in _FAMILIES.get((language,pos), ()):
        if word in family:
            return set(family)
    return set()


def degree_lemma(language, surface, lemma, pos, tag, features):
    word = normalize(surface)
    if language == "en" and tag not in {"JJR","JJS","RBR","RBS"}:
        return lemma
    if language == "ru" and features.get("Degree") not in {"Cmp","Sup"} and word not in {
        "лучше","хуже","лучший","худший","наилучший","наихудший"
    }:
        return lemma
    for family in _FAMILIES.get((language,pos), ()):
        if word in family[1:]:
            return family[0]
    return lemma
