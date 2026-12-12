# Lexical data / stage 02

The compiler uses a versioned SQLite graph, not a graph database. It records
lexemes (lemma and POS), distinct senses, synsets, source metadata, directed
typed synset/sense relations and upstream word forms. The normalized lookup
does not merge separate senses or spellings. Synonymy is represented by synset
membership, not a complete graph. Relations that are not recognized retain
their original label as kind=other; no relation by itself implies gameplay
equivalence.

Reserved tables for lemma-level derivations, Wikidata aliases and manual
overrides are present; their importers and policy are subsequent work.
No transitive closure or contextual disambiguation is implemented here.

## Sources and licenses

| Resource | Version | Data license | Status |
| --- | --- | --- | --- |
| [Open English WordNet](https://en-word.net/downloads) | 2024 | CC BY 4.0; retain upstream attribution and Princeton notices | WN-LMF XML / gzip adapter |
| [RuWordNet](https://www.ruwordnet.ru/en/) | 2.0 / 2021 | CC BY-SA 4.0 as stated on site; Russian site describes XML access for non-commercial use; clarify distribution/access terms before release | Local XML directory adapter |
| [DeriNet.RU](https://ufal.mff.cuni.cz/derinet) | 0.5 | CC BY-NC-SA 3.0 | Not enabled; commercial-use restriction |
| [DerivBaseRu](https://github.com/s231644/DerivBaseRu) | TBD | Verify code and data licenses separately | Not enabled |
| Wikidata | TBD | CC0 for structured data; confirm selected exports | Not enabled |

The RuWordNet XML layout follows the documented upstream conversion tooling:
https://github.com/avidale/python-ruwordnet/blob/master/conversion.py.
No copyrighted source archives or generated full databases are committed.

## Usage

Install the compiler as in the main README, then:

```sh
censorly lexicon sources
mkdir -p data/lexicons
curl --fail --location --output data/lexicons/oewn-2024.xml.gz https://en-word.net/static/english-wordnet-2024.xml.gz
censorly lexicon import --db data/lexicons/lexical.sqlite --source oewn-2024 --input data/lexicons/oewn-2024.xml.gz
censorly lexicon import --db data/lexicons/lexical.sqlite --source ruwordnet-2.0 --input data/lexicons/ruwordnet-2021
censorly lexicon stats --db data/lexicons/lexical.sqlite
censorly lexicon lookup --db data/lexicons/lexical.sqlite --lang ru лук
```

Obtain RuWordNet XML via its provider. Extract the N/V/A synsets, senses and
synset_relations XML files into the specified directory. Optional
derived_from.xml and composed_of.xml are loaded when present. ILI is not
imported; no automatic cross-language matching.

The importer records SHA-256 of the file (for a directory, a deterministic
digest of filename/content-digest pairs). Use --sha256 to enforce a previously
trusted fingerprint. The initial fetch must be verified and pinned before a
release. Importing the same source twice is rejected; rebuild a new database
to change it. Input is local trusted data, not a public upload.

Imports are atomic for source content; a failed first import may leave an
empty initialized database. Missing sense membership is an error. Dangling
relation targets are errors by default; --allow-dangling explicitly skips and
reports them, for diagnosis of upstream optional/external edges. Unrecognized
relation types are preserved. No production acceptance based on synthetic
fixtures alone.

Tests use independently authored synthetic XML with the upstream layouts.
A separate GitHub Actions workflow imports the full English archive and
checks the graph. The full Russian import requires the archive from its
provider. Do not equate fixture success with linguistic coverage.
