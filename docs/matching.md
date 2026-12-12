# Matching engine / stage 04

The engine enumerates normalized accepted guesses for a target occurrence.
It never uses embedding similarity as permission to reveal a word.

Priority: exact and validated inflections; sense-specific typed paths;
explicit entity aliases; curated overrides. Denials win over semantic
allowances, but not exact/inflection. Paths are limited to one or two
edges with explicit permitted sequences. Synset membership is a synonym
edge; cross-POS synset links and derivation edges preserve sense identity.
Direct antonym, hypernym, hyponym, meronym and holonym conflicts block
the corresponding semantic candidate sense. Unknown, related, similar,
domain and composition edges are not permitted. Lemma-level derivations
are only used if both lexemes have a single known sense.

An unresolved ambiguous target has no semantic expansion; a selected
sense must belong to its lemma/POS/language. Multiple selected senses
use the intersection of accepted guesses, not their union. An isolated
guess has no user context, so one valid path to the target sense is enough.
Stage 05 supplies per-occurrence sense selections; stage 07 builds reverse
indexes and handles entity spans and multiword aliases. Exact normalized
surface guesses remain available regardless of sense.

```sh
censorly aliases-import --db data/lexicons/lexical.sqlite --input config/aliases/ru-v1.json
censorly match --db data/lexicons/lexical.sqlite --lang ru --pos NOUN пёс собака
censorly match --db data/lexicons/lexical.sqlite --lang ru --pos ADJ --lemma заметный --policy config/matching-policies/default.json примечание заметного
censorly match --db data/lexicons/lexical.sqlite --lang ru --pos PROPN --entity Q30 Америка США
censorly candidates --db data/lexicons/lexical.sqlite --lang en --pos NOUN --with-forms dog
```

CLI expects a lemma or explicit --lemma. --sense selects a known sense ID
from lexicon lookup; --uncertain disables expansion. --with-forms loads
the optional NLP packages and generates inflections of both target and
semantic candidates. Without it, target lemma/surface and dictionary
candidate forms are available. Production compilation passes the
morphology token's forms and a cached form provider.

The versioned policy file has directional explicit compatibility exceptions
based on user observations and published game examples, not invented
dictionary links. The default engine without a file has no exceptions.
The alias seeds are deliberately small, project-curated, and require an
explicit target entity ID. They are NOT an entity linker or a full Wikidata
import; no general cross-language matching. Full Russian lexical archive
and benchmark coverage are still prerequisites for release.

Synthetic tests prove rule behavior, not coverage of real RuWordNet.
The full English data workflow also exercises matching on real data.
