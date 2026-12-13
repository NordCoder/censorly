"""Configurable initial visibility, independent of semantic matching."""

from dataclasses import dataclass
import unicodedata

from .model import Span
from ..normalization import normalize

DEFAULT_VISIBLE_POS = frozenset({
    "ADP", "CCONJ", "SCONJ", "PART", "PRON", "DET", "INTJ", "AUX", "PUNCT",
})


# Closed-class vocabulary, not a list of content-word exceptions. A POS
# prediction alone must never expose an arbitrary adjective/noun/verb.
_FUNCTION_WORDS = frozenset(normalize(w) for w in ("""
а и но или либо да ни не же бы б ли ль ведь вот вон уж уже еще только даже
именно пусть пускай разве неужели будто словно точно якобы мол дескать
в во на над под подо при по о об обо от ото до из изо за к ко с со у
без для про через сквозь между меж перед пред около возле вокруг вдоль
посредством ради помимо кроме вследствие благодаря вопреки согласно
ибо чтобы чтоб потому поскольку если когда пока хотя хоть чем как что
кто кого кому кем ком чего чему чем чем-то который которая которое которые
которого которой которому которым которую которых которыми каком какой какая
какое какие какого какой какому каким какую каких какими чей чья чье чьи
чьего чьей чьему чьим чью чьих чьими
я меня мне мной мною ты тебя тебе тобой тобою он она оно они его ее их
ему ей им ими него нее них нему ней ним ними нас нам нами мы вы вас вам вами
себя себе собой собою мой моя мое мои моего моей моему моим мою моих моими
твой твоя твое твои твоего твоей твоему твоим твою твоих твоими наш наша наше
наши нашего нашей нашему нашим нашу наших нашими ваш ваша ваше ваши вашего
вашей вашему вашим вашу ваших вашими свой своя свое свои своего своей своему
своим свою своих своими этот эта это эти этого этой этому этим эту этих этими
тот та то те того той тому тем ту тех теми такой такая такое такие такого
такой такому таким такую таких такими всякий всякая всякое всякие каждый
каждая каждое каждые все весь вся всякого всех всем всеми никакой никакая
никакое никакие никто ничто ничего никого никому нечего некого
сам сама само сами самого самой самому самим саму самих самими
ой ах ох эх увы ура эй алло ага угу ну
быть был была было были буду будешь будет будем будете будут есть
a an the this that these those which who whom whose what whatever whoever
i me my mine myself you your yours yourself yourselves he him his himself she
her hers herself it its itself we us our ours ourselves they them their theirs
themselves some any no none every each either neither both all other another
such much many few little more most less least several
and or but nor yet so for because although though while when whenever if
unless until since as whether than once whereas lest
in on at by to of from with without within into onto upon out off over under
above below beneath between among around through throughout across along
against toward towards past before after during despite per via about beyond
near beside except like unlike concerning regarding
is am are was were be been being have has had having do does did done doing
will would shall should can could may might must ought need dare
not n't n’t 's ’s 're ’re 've ’ve 'll ’ll 'd ’d 'm ’m
yes no oh ah hey wow alas well uh um
""").split())

# Product policy: grammatical ordering and generic determiners provide
# sentence structure, not the topic. Do not expose arbitrary adjectives.
_GENERIC_MODIFIERS = frozenset(normalize(w) for w in """
самый самая самое самые самого самой самому самым самую самых самыми
другой другая другое другие другого другой другому другим другую других другими
иной иная иное иные иного иной иному иным иную иных иными
любой любая любое любые любого любой любому любым любую любых любыми
некоторый некоторая некоторое некоторые некоторого некоторой некоторому некоторым некоторую некоторых некоторыми
каждый каждая каждое каждые каждого каждой каждому каждым каждую каждых каждыми
такой такая такое такие такого такой такому таким такую таких такими
first second third fourth fifth sixth seventh eighth ninth tenth eleventh twelfth
thirteenth fourteenth fifteenth sixteenth seventeenth eighteenth nineteenth twentieth
thirtieth fortieth fiftieth sixtieth seventieth eightieth ninetieth hundredth thousandth
other another same any every each some
""".split())

@dataclass(frozen=True)
class VisibilityPolicy:
    visible_pos: frozenset[str] = DEFAULT_VISIBLE_POS
    show_endings: bool = True
    show_postfixes: bool = True
    show_single_digits: bool = True
    force_hidden: frozenset[str] = frozenset()
    show_generic_modifiers: bool = True

    def visible(self, text: str, pos: str, *, ordinal: bool = False) -> bool:
        if text and all(unicodedata.category(c).startswith("P") for c in text):
            return True
        if self.show_single_digits and len(text) == 1 and text in "0123456789":
            return True
        # A multi-digit year must remain hidden even if the tagger mislabels it.
        if any(c.isdigit() for c in text):
            return False
        if normalize(text) in self.force_hidden:
            return False
        if self.show_generic_modifiers and pos in {"ADJ","NUM","DET","PRON","ADV"}:
            if ordinal or normalize(text) in _GENERIC_MODIFIERS:
                return True
        return pos in self.visible_pos and (pos not in DEFAULT_VISIBLE_POS or
                                             normalize(text) in _FUNCTION_WORDS)


def safe_ranges(text: str, spans: tuple[Span, ...]) -> tuple[Span, ...]:
    """Fail closed for malformed, overlapping or full-word spans."""
    previous = 0
    total = 0
    for span in spans:
        if not previous <= span.start < span.end <= len(text):
            return ()
        if not text[span.start:span.end].isalpha():
            return ()
        previous = span.end
        total += span.end - span.start
    return spans if total < len(text) else ()
