"""Project-authored direct lexical pairs for the game.

These are explicit word-formation / close lexical-family rules, not synonym
sets or a common-root algorithm. Every edge is bidirectional and terminal.
Some pairs have overlapping rather than literally identical meanings; this is
a game policy, not a linguistic claim that all senses are synonymous.
No external dictionary text or data is copied.
"""
from collections import defaultdict
from functools import lru_cache

from ..normalization import normalize

REVISION = "ru-families-v1"
PAIRS = (
    ("солнце", "NOUN", "солнечный", "ADJ"),
    ("луна", "NOUN", "лунный", "ADJ"),
    ("звезда", "NOUN", "звездный", "ADJ"),
    ("планета", "NOUN", "планетный", "ADJ"),
    ("космос", "NOUN", "космический", "ADJ"),
    ("море", "NOUN", "морской", "ADJ"),
    ("океан", "NOUN", "океанический", "ADJ"),
    ("река", "NOUN", "речной", "ADJ"),
    ("озеро", "NOUN", "озерный", "ADJ"),
    ("гора", "NOUN", "горный", "ADJ"),
    ("лес", "NOUN", "лесной", "ADJ"),
    ("степь", "NOUN", "степной", "ADJ"),
    ("пустыня", "NOUN", "пустынный", "ADJ"),
    ("остров", "NOUN", "островной", "ADJ"),
    ("зима", "NOUN", "зимний", "ADJ"),
    ("лето", "NOUN", "летний", "ADJ"),
    ("весна", "NOUN", "весенний", "ADJ"),
    ("осень", "NOUN", "осенний", "ADJ"),
    ("ночь", "NOUN", "ночной", "ADJ"),
    ("утро", "NOUN", "утренний", "ADJ"),
    ("вечер", "NOUN", "вечерний", "ADJ"),
    ("город", "NOUN", "городской", "ADJ"),
    ("село", "NOUN", "сельский", "ADJ"),
    ("деревня", "NOUN", "деревенский", "ADJ"),
    ("государство", "NOUN", "государственный", "ADJ"),
    ("общество", "NOUN", "общественный", "ADJ"),
    ("экономика", "NOUN", "экономический", "ADJ"),
    ("политика", "NOUN", "политический", "ADJ"),
    ("культура", "NOUN", "культурный", "ADJ"),
    ("история", "NOUN", "исторический", "ADJ"),
    ("наука", "NOUN", "научный", "ADJ"),
    ("математика", "NOUN", "математический", "ADJ"),
    ("химия", "NOUN", "химический", "ADJ"),
    ("биология", "NOUN", "биологический", "ADJ"),
    ("география", "NOUN", "географический", "ADJ"),
    ("астрономия", "NOUN", "астрономический", "ADJ"),
    ("медицина", "NOUN", "медицинский", "ADJ"),
    ("музыка", "NOUN", "музыкальный", "ADJ"),
    ("литература", "NOUN", "литературный", "ADJ"),
    ("театр", "NOUN", "театральный", "ADJ"),
    ("университет", "NOUN", "университетский", "ADJ"),
    ("школа", "NOUN", "школьный", "ADJ"),
    ("армия", "NOUN", "армейский", "ADJ"),
    ("транспорт", "NOUN", "транспортный", "ADJ"),
    ("производство", "NOUN", "производственный", "ADJ"),
    ("смерть", "NOUN", "смертный", "ADJ"),
    ("красота", "NOUN", "красивый", "ADJ"),
    ("доброта", "NOUN", "добрый", "ADJ"),
    ("смелость", "NOUN", "смелый", "ADJ"),
    ("молодость", "NOUN", "молодой", "ADJ"),
    ("старость", "NOUN", "старый", "ADJ"),
    ("высота", "NOUN", "высокий", "ADJ"),
    ("ширина", "NOUN", "широкий", "ADJ"),
    ("длина", "NOUN", "длинный", "ADJ"),
    ("глубина", "NOUN", "глубокий", "ADJ"),
    ("полагать", "VERB", "предположение", "NOUN"),
    ("предполагать", "VERB", "предположение", "NOUN"),
    ("предположить", "VERB", "предположение", "NOUN"),
    ("исследовать", "VERB", "исследование", "NOUN"),
    ("исследовать", "VERB", "исследователь", "NOUN"),
    ("наблюдать", "VERB", "наблюдение", "NOUN"),
    ("изучать", "VERB", "изучение", "NOUN"),
    ("описать", "VERB", "описание", "NOUN"),
    ("описывать", "VERB", "описание", "NOUN"),
    ("строить", "VERB", "строительство", "NOUN"),
    ("изобретать", "VERB", "изобретение", "NOUN"),
    ("изобрести", "VERB", "изобретение", "NOUN"),
    ("переводить", "VERB", "переводчик", "NOUN"),
    ("путешествовать", "VERB", "путешествие", "NOUN"),
    ("путешествовать", "VERB", "путешественник", "NOUN"),
    ("публиковать", "VERB", "публикация", "NOUN"),
    ("организовать", "VERB", "организация", "NOUN"),
    ("объединять", "VERB", "объединение", "NOUN"),
    ("развивать", "VERB", "развитие", "NOUN"),
    ("развиваться", "VERB", "развитие", "NOUN"),
    ("объяснять", "VERB", "объяснение", "NOUN"),
    ("объяснить", "VERB", "объяснение", "NOUN"),
    ("решать", "VERB", "решение", "NOUN"),
    ("решить", "VERB", "решение", "NOUN"),
    ("измерять", "VERB", "измерение", "NOUN"),
    ("вычислять", "VERB", "вычисление", "NOUN"),
    ("управлять", "VERB", "управление", "NOUN"),
    ("выбирать", "VERB", "выбор", "NOUN"),
    ("выбрать", "VERB", "выбор", "NOUN"),
    ("записывать", "VERB", "запись", "NOUN"),
    ("записать", "VERB", "запись", "NOUN"),
    ("рисовать", "VERB", "рисунок", "NOUN"),
    ("петь", "VERB", "пение", "NOUN"),
    ("читать", "VERB", "чтение", "NOUN"),
    ("писать", "VERB", "писатель", "NOUN"),
    ("танцевать", "VERB", "танец", "NOUN"),
    ("работать", "VERB", "работа", "NOUN"),
    ("производить", "VERB", "производство", "NOUN"),
    ("умирать", "VERB", "смерть", "NOUN"),
    ("умереть", "VERB", "смерть", "NOUN"),
    ("изобретение", "NOUN", "изобретатель", "NOUN"),
)


@lru_cache(maxsize=1)
def _index():
    index = defaultdict(set)
    for left, left_pos, right, right_pos in PAIRS:
        a, b = (normalize(left), left_pos), (normalize(right), right_pos)
        if a == b:
            raise ValueError("self derivation rule")
        index[a].add(b)
        index[b].add(a)
    return {key: tuple(sorted(values)) for key, values in index.items()}


def related(language: str, lemma: str, pos: str):
    if language != "ru":
        return ()
    return _index().get((normalize(lemma), pos), ())
