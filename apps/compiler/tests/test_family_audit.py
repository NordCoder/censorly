from censorly.lexicon.family_audit import FamilyAudit, DSU, UDER, MORPHY, ASPECT
import sqlite3


def fixture():
    db = sqlite3.connect(":memory:")
    db.row_factory = sqlite3.Row
    db.executescript("""
        CREATE TABLE derivation_nodes(source_id,node_id,lemma,normalized,pos);
        CREATE TABLE derivation_edges(source_id,parent_id,child_id,raw_kind);
        CREATE TABLE sources(id,version,license,url,sha256);
    """)
    nodes = [(UDER,"a","лук"), (UDER,"b","лучник"), (UDER,"c","лук"),
             (UDER,"d","луковица"), (UDER,"e","стрелок"), (UDER,"f","корень"),
             (MORPHY,"x","лучник"), (MORPHY,"y","луковица"), (MORPHY,"z","лук"),
             (ASPECT,"p","видеть"), (ASPECT,"q","увидеть")]
    db.executemany("INSERT INTO derivation_nodes VALUES (?,?,?,?,?)",
                   [(s,i,w,w,"NOUN") for s,i,w in nodes])
    db.executemany("INSERT INTO derivation_edges VALUES (?,?,?,?)", [
        (UDER,"a","b","d"), (UDER,"b","e","d"), (UDER,"c","d","d"),
        (MORPHY,"x","z","d"), (MORPHY,"z","y","d"), (ASPECT,"p","q","aspect:reciprocal")])
    audit = FamilyAudit(db)
    db.close()
    return audit


def test_dsu_transitive_and_idempotent():
    dsu = DSU(6)
    assert dsu.union(0,1)
    assert dsu.union(1,2)
    assert dsu.union(3,4)
    assert dsu.union(2,4)
    assert not dsu.union(0,3)
    assert dsu.size[dsu.find(4)] == 5
    assert dsu.find(5) != dsu.find(0)


def test_native_homonyms_are_lookup_only():
    audit = fixture()
    membership, families, stats = audit.build((UDER,))
    lookup = lambda word: audit.lookup(word, (), membership)
    assert stats["components"] == 3
    assert stats["max"] == 3
    assert len(lookup("лук")) == 2
    assert lookup("лучник") & lookup("стрелок")
    assert not lookup("лучник") & lookup("луковица")
    assert len(lookup("лук") & lookup("луковица")) == 1
    assert audit.lookup("лучниками", [("лучник","NOUN")], membership) == lookup("лучник")


def test_cross_source_bridge_is_auditable_and_guarded():
    audit = fixture()
    naive, _, stats = audit.build((UDER,MORPHY), align=True)
    assert stats["merge_counts"]["ambiguous_keys"] == 1
    assert stats["merge_counts"]["morphy_components_with_multiple_uder_anchors"] == 1
    assert naive[audit.ids[UDER,"a"]] == naive[audit.ids[UDER,"c"]]
    guarded, _, stats = audit.build((UDER,MORPHY), align=True, guarded=True)
    assert guarded[audit.ids[UDER,"a"]] != guarded[audit.ids[UDER,"c"]]
    assert stats["merge_counts"]["guarded_alignment_skipped"] == 2
    # Guard does not repair ambiguous edges already native to MorphyNet.
    assert audit.lookup("лучник", (), guarded) & audit.lookup("луковица", (), guarded)
    again, _, _ = audit.build((UDER,MORPHY), align=True, guarded=True)
    assert again == guarded


def test_native_witness_reports_real_edges():
    audit = fixture()
    path = audit.native_witness("лучник", "стрелок", lambda _: (), UDER)
    assert len(path) == 1
    assert path[0]["direction"] == "down"
    assert path[0]["from"][1] == "b"
    assert audit.native_witness("лучник", "луковица", lambda _: (), UDER) is None


def test_aspect_overlay_does_not_union_chains():
    audit = fixture()
    # Synthetic known pairs attach to different native components. Reuse
    # fixture labels, not any production dictionary or exceptional words.
    from censorly.lexicon.family_audit import Node
    db = sqlite3.connect(":memory:")
    db.row_factory = sqlite3.Row
    db.executescript("""
        CREATE TABLE derivation_nodes(source_id,node_id,lemma,normalized,pos);
        CREATE TABLE derivation_edges(source_id,parent_id,child_id,raw_kind);
        CREATE TABLE sources(id,version,license,url,sha256);
    """)
    nodes = [(UDER,"a","a"),(UDER,"aa","aa"),(UDER,"b","b"),(UDER,"bb","bb"),
             (UDER,"c","c"),(UDER,"cc","cc"),
             (ASPECT,"a","a"),(ASPECT,"b","b"),(ASPECT,"c","c")]
    db.executemany("INSERT INTO derivation_nodes VALUES (?,?,?,?,?)",
                   [(s,i,w,w,"VERB") for s,i,w in nodes])
    db.executemany("INSERT INTO derivation_edges VALUES (?,?,?,?)", [
        (UDER,"a","aa","d"),(UDER,"b","bb","d"),(UDER,"c","cc","d"),
        (ASPECT,"a","b","aspect:reciprocal"),(ASPECT,"b","c","aspect:reciprocal")])
    audit = FamilyAudit(db)
    db.close()
    membership, families, _ = audit.build((UDER,))
    multi, overlays, stats = audit.aspect_overlays(membership, families)
    lookup = lambda word: audit.lookup(word, (), multi)
    assert lookup("aa") & lookup("bb")
    assert lookup("bb") & lookup("cc")
    assert not lookup("aa") & lookup("cc")
    assert stats["overlay_count"] == 2
    assert stats["max_overlay"] == 6


def test_category_neighborhoods_are_nontransitive():
    from censorly.lexicon.family_candidates import category_neighborhoods
    db = sqlite3.connect(":memory:")
    db.row_factory = sqlite3.Row
    db.executescript("""
        CREATE TABLE derivation_nodes(source_id,node_id,lemma,normalized,pos);
        CREATE TABLE derivation_edges(source_id,parent_id,child_id,raw_kind);
        CREATE TABLE sources(id,version,license,url,sha256);
    """)
    nodes = [("a","VERB"),("b","VERB"),("c","VERB"),("d","NOUN"),
             ("e","ADJ"),("f","NOUN"),("g","VERB")]
    db.executemany("INSERT INTO derivation_nodes VALUES (?,?,?,?,?)",
                   [(UDER,w,w,w,pos) for w,pos in nodes])
    db.executemany("INSERT INTO derivation_edges VALUES (?,?,?,?)",
                   [(UDER,a,b,"d") for a,b in zip("abcdef","bcdefg")])
    audit = FamilyAudit(db)
    db.close()
    pair, _, _ = category_neighborhoods(audit,star=False)
    star, _, _ = category_neighborhoods(audit,star=True)
    lookup = lambda word, membership: audit.lookup(word,(),membership)
    assert lookup("a",pair) & lookup("d",pair)
    assert not lookup("a",pair) & lookup("e",pair)
    assert lookup("a",star) & lookup("e",star)
    assert not lookup("a",star) & lookup("f",star)
    assert not lookup("a",star) & lookup("g",star)


def test_lexical_anchoring_rejects_unattested_predictions():
    import pytest
    pymorphy3 = pytest.importorskip("pymorphy3")
    from censorly.lexicon.family_candidates import anchored_analyses, lexical_paradigms
    morph = pymorphy3.MorphAnalyzer()
    forms, provenance = lexical_paradigms(morph,"пингвиновый","ADJ")
    assert {"пингвиновые","пингвиновыми"} <= forms
    assert provenance in {"known","anchored_suffix"}
    audit = fixture()
    lookup = anchored_analyses(audit,lambda _: (),morph)
    assert ("пингвиновый","ADJ") not in lookup("пингвиновые")
    # Add an attested graph key, not an exception in the matcher.
    from censorly.lexicon.family_audit import Node
    idx = len(audit.nodes)
    audit.nodes.append(Node(MORPHY,"new","пингвиновый","пингвиновый","ADJ"))
    audit.by_key[("пингвиновый","ADJ")][MORPHY].append(idx)
    # Construct a new lookup because cached results are snapshot-specific.
    lookup = anchored_analyses(audit,lambda _: (),morph)
    assert ("пингвиновый","ADJ") in lookup("пингвиновые")
