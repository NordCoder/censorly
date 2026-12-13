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
