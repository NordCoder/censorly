# Family lexicon RC

```sh
censorly build-family-lexicon --db data/wordformation/native.sqlite --output data/wordformation/family.sqlite
censorly family-lookup --db data/wordformation/family.sqlite пингвиновые
```

A separate versioned SQLite application/schema (family-star-v4.0-rc1).
Native source IDs, external IDs, original spellings, and native edges are
retained. Original UDer spelling is preserved on fresh imports; rebuild
native.sqlite from pinned source files rather than reusing a normalized
old import. Lexemes share only morphology, not graph identity. Families
are source-local same-POS components plus nontransitive star overlays.
Surface forms point to lexemes, not copied per family. Forms distinguish
literal lemma, known paradigm and lexically anchored suffix analogy.

Stable family keys hash policy, source, kind and sorted external IDs.
A logical snapshot fingerprint hashes identity, source provenance,
ordered rows and materialized forms. Build via same-directory temporary
file, foreign-key and integrity checks, atomic replacement. Refuse to
overwrite native or unrelated DBs. Lookup is read-only and needs no NLP.
No global DSU, WSD, semantic aliases, handwritten word pairs or runtime
morphology. Source licenses and versions are retained; do not redistribute
the DB until licensing is reviewed. CI uploads only aggregate diagnostics,
not the DB. Old puzzle compiler remains untouched. Full materialization
quality and build resources must be assessed before promotion.
