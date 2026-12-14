# RC6.2 snapshot incident — 2026-12-14

Run 49232696359 failed at the Kaikki capture guard, before classifier
installation or inference: `observed research snapshot changed; review a
new manifest explicitly`. Main CI passed. The former verified raw
compressed SHA256 was 234f0190a951250c1dcec0d1cebf989d8bfc7422cd0c8bcaf6c500def084691b.
The upstream URL is a moving publication endpoint, not an immutable version.
The previous RC4/RC5/RC6 artifacts retained reports, not the complete source
bytes. No exact archived copy of that old source was located.

## Recovery
- Original engines, corpus (10,895 cases, SHA256
  f3b550f404ee92a455670951976ec547679b568300f7ab96ea226bdc6a818a35),
  and historical reports remain immutable. No relabeling or retuning.
- Start an explicitly named research snapshot epoch. Capture metadata
  before and after the download; hash and validate the captured bytes and
  write a manifest before building. Keep unchanged RC3 identity, pinned
  graph sources, model assets, and classifier experiment protocol.
- Rebuild the unchanged RC4 algorithm and rerun RC6.1 and actual
  target-side static predictions on the same captured bytes as RC6.2.
  All new results are same-epoch comparisons. Historical predictions
  are compared only for source drift, per pack, with their original
  fingerprint. If exact historical RC4 fingerprint recurs, prediction
  parity remains mandatory.
- Enforce exact correspondence of evidence DB and RC4 manifest; do not
  fall back to a different snapshot inside a comparison.
- Save validated compressed source and manifest in repository-scoped CI
  cache with a named epoch key, no broad restore prefixes. Validate
  hash and size again after cache restore. Save manifest with every
  result, including failures. The old raw dataset is not added to git,
  and no new raw dictionary artifact is published.
- For strict repeatability after a successful run, pass its
  `expected_snapshot_sha256` to workflow_dispatch. If the cache expires
  or is evicted and upstream no longer supplies those bytes, fail
  rather than silently substitute a new source. Default research
  runs may capture a replacement on a cache miss, which is explicitly
  recorded by the new fingerprint and compared only within that epoch.
- Cache is not permanent archival storage. A durable, licensed snapshot
  store (with attribution and retention policy) is still necessary for
  long-term exact reproduction.

The original 2026-12-13 RC4.7 vs RC6.1 numbers are historical and must
not be represented as measurements from the new dictionary epoch.
No production deployment or changes to the earlier engine code.
