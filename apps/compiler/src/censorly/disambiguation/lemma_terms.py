"""Optional contextual lemmatization of dictionary glosses for Lesk only."""

from functools import lru_cache

from .profiles import terms


class LemmaTerms:
    def __init__(self, nlp, language):
        if getattr(nlp,"lang",language)!=language:
            raise ValueError("language pipeline mismatch")
        self.nlp=nlp
        self.language=language

    @lru_cache(maxsize=16384)
    def __call__(self,text):
        original=terms(text)
        if not original:
            return original
        # The existing contextual tagger/lemmatizer is retained. Parsing
        # and entity recognition are not needed for gloss word overlap.
        disabled=[name for name in ("parser","ner","senter") if name in self.nlp.pipe_names]
        with self.nlp.select_pipes(disable=disabled):
            doc=self.nlp(text)
        lemmas=terms(" ".join(t.lemma_ or t.text for t in doc
                              if not t.is_space and not t.is_punct))
        return lemmas
