"""Contextual tokenization and POS; deterministic visibility and forms."""

from importlib.metadata import version
from pathlib import Path
import re

from ..normalization import normalize
from .comparatives import degree_lemma, degree_forms
from .english import EnglishMorphology, endings as english_endings
from .model import Document, Token
from .russian import RussianMorphology
from .slovorez import SlovorezEndings
from .visibility import VisibilityPolicy, safe_ranges

_MODELS = {"ru": "ru_core_news_sm", "en": "en_core_web_sm"}
_POS = frozenset("ADJ ADP ADV AUX CCONJ DET INTJ NOUN NUM PART PRON PROPN PUNCT SCONJ SYM VERB X".split())


def load_pipeline(language: str):
    if language not in _MODELS:
        raise ValueError(f"unsupported language: {language}")
    try:
        import spacy
        return spacy.load(_MODELS[language])
    except (ImportError, OSError) as exc:
        raise ValueError(f"install NLP extra and {_MODELS[language]} before analysis") from exc


def token_language(text: str, document_language: str) -> str:
    has_ru = bool(re.search("[А-Яа-яЁё]", text))
    has_en = bool(re.search("[A-Za-z]", text))
    if has_ru and has_en:
        return "und"
    if has_ru:
        return "ru"
    if has_en:
        return "en"
    return document_language


def analyze_document(text: str, language: str, *, policy: VisibilityPolicy | None = None,
                     nlp=None, slovorez_path: Path | None = None,
                     generate_forms: bool = True,
                     russian_morphology: RussianMorphology | None = None) -> Document:
    policy = policy or VisibilityPolicy()
    if language not in _MODELS:
        raise ValueError(f"unsupported language: {language}")
    if nlp is None:
        nlp = load_pipeline(language)
    if getattr(nlp, "lang", language) != language:
        raise ValueError("language pipeline mismatch")
    if russian_morphology is not None and language != "ru":
        raise ValueError("Russian morphology requires Russian analysis")
    ru = (russian_morphology or RussianMorphology()) if language == "ru" else None
    en = EnglishMorphology() if language == "en" else None
    segmenter = SlovorezEndings(slovorez_path) if slovorez_path and language == "ru" else None
    if slovorez_path and language != "ru":
        raise ValueError("Slovorez is Russian-only")
    doc = nlp(text)
    sentence_ids = {t.i: i for i, sentence in enumerate(doc.sents) for t in sentence}
    raw = [t for t in doc if not t.is_space]
    result = []
    for i, item in enumerate(raw):
        end = item.idx + len(item.text)
        next_start = raw[i + 1].idx if i + 1 < len(raw) else len(text)
        lang = token_language(item.text, language)
        pos = item.pos_ if item.pos_ in _POS else "X"
        if lang != language:
            # Do not trust a monolingual model's grammatical analysis of a
            # foreign word; keep it guessable only by its exact form for now.
            pos = "X"
        lemma = (item.lemma_ or item.text) if lang == language else item.text
        features = item.morph.to_dict() if lang == language else {}
        if lang == language:
            lemma = degree_lemma(lang, item.text, lemma, pos, item.tag_, features)
        ordinal = bool(ru and lang=="ru" and pos in {"ADJ","NUM"} and
                       ru.is_ordinal(item.text,lemma))
        if lang=="en" and pos in {"ADJ","NUM"}:
            ordinal=features.get("NumType")=="Ord"
        visible = policy.visible(item.text, pos, ordinal=ordinal)
        if any(char.isspace() for char in item.text):
            # Preserve intra-token spaces as gaps. An analysis of the whole
            # span cannot supply reliable lemmas for its individual parts.
            pieces = list(re.finditer(r"\S+", item.text))
            for j, piece in enumerate(pieces):
                start = item.idx + piece.start()
                stop = item.idx + piece.end()
                following = item.idx + pieces[j + 1].start() if j + 1 < len(pieces) else next_start
                part = piece.group()
                result.append(Token(len(result), part, part, "X", "", {},
                                    start, stop, sentence_ids.get(item.i, 0), text[stop:following],
                                    token_language(part, language), policy.visible(part, pos),
                                    (), (normalize(part),)))
            continue
        ranges = ()
        source = "none"
        forms = {normalize(item.text)}
        if not visible:
            if generate_forms:
                forms.update(degree_forms(lang, lemma, pos))
            if ru and lang == "ru" and item.text.isalpha():
                if generate_forms:
                    forms.update(ru.forms(lemma, pos))
                if policy.show_endings:
                    if segmenter and pos in {"NOUN", "PROPN", "ADJ", "VERB", "AUX"}:
                        ranges = segmenter.endings(item.text, policy.show_postfixes)
                        source = "slovorez"
                    else:
                        ranges = ru.endings(item.text, lemma, pos, features, policy.show_postfixes)
                        source = "pymorphy3-paradigm"
            elif en and lang == "en" and item.text.isalpha():
                if generate_forms:
                    forms.update(en.forms(lemma, pos))
                if policy.show_endings:
                    ranges = english_endings(item.text, lemma, item.tag_)
                    source = "english-rules"
        ranges = safe_ranges(item.text, ranges)
        result.append(Token(len(result), item.text, lemma, pos, item.tag_, features, item.idx,
                            end, sentence_ids.get(item.i, 0), text[end:next_start],
                            lang, visible, ranges, tuple(sorted(forms - {""})),
                            source if ranges else "none"))
    models = {"spacy": version("spacy"), _MODELS[language]: str(nlp.meta.get("version", "unknown")),
              "pymorphy3" if ru else "lemminflect": version("pymorphy3" if ru else "lemminflect")}
    if ru:
        models["pymorphy3-dicts-ru"] = version("pymorphy3-dicts-ru")
    if segmenter:
        models["slovorez"] = version("slovorez")
    leading = text[:raw[0].idx] if raw else text
    output = Document(language, leading, tuple(result), models)
    if output.reconstruct() != text:
        raise ValueError("tokenization lost original text")
    return output
