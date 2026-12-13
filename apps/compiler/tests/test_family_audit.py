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


def test_guarded_neighborhoods_split_collapsed_native_homonym():
    from censorly.lexicon.family_candidates import category_neighborhoods, ambiguous_morphy_nodes
    audit = fixture()
    assert ambiguous_morphy_nodes(audit)=={audit.ids[MORPHY,"z"]}
    before, _, _=category_neighborhoods(audit)
    after, families, stats=category_neighborhoods(audit,guard_homonyms=True)
    lookup=lambda word,m:audit.lookup(word,(),m)
    assert lookup("лучник",before)&lookup("луковица",before)
    assert not lookup("лучник",after)&lookup("луковица",after)
    assert lookup("лук",after)&lookup("лучник",after)
    assert lookup("лук",after)&lookup("луковица",after)
    assert lookup("лучник",after)&lookup("стрелок",after)
    assert stats["ambiguous_pivots"]==1
    assert stats["guarded_edges"]==2
    assert category_neighborhoods(audit,guard_homonyms=True)[1]==families


def test_guarded_neighborhoods_preserve_branch_across_category_conversion():
    from censorly.lexicon.family_candidates import category_neighborhoods
    db=sqlite3.connect(":memory:")
    db.row_factory=sqlite3.Row
    db.executescript("""
        CREATE TABLE derivation_nodes(source_id,node_id,lemma,normalized,pos);
        CREATE TABLE derivation_edges(source_id,parent_id,child_id,raw_kind);
        CREATE TABLE sources(id,version,license,url,sha256);
    """)
    nodes=[(UDER,"u1","base","NOUN"),(UDER,"u2","base","NOUN"),
           (MORPHY,"m","base","NOUN"),(MORPHY,"a","branch-a","NOUN"),
           (MORPHY,"b","branch-b","ADJ"),(MORPHY,"c","branch-c","NOUN"),
           (MORPHY,"d","branch-d","NOUN")]
    db.executemany("INSERT INTO derivation_nodes VALUES (?,?,?,?,?)",
                   [(source,ident,lemma,lemma,pos) for source,ident,lemma,pos in nodes])
    db.executemany("INSERT INTO derivation_edges VALUES (?,?,?,?)",[
        (MORPHY,"m","a","suffix"),(MORPHY,"m","b","suffix"),
        (MORPHY,"b","c","suffix"),(MORPHY,"c","d","suffix")])
    audit=FamilyAudit(db)
    db.close()
    membership,_,stats=category_neighborhoods(audit,guard_homonyms=True)
    lookup=lambda word:audit.lookup(word,(),membership)
    assert stats["ambiguous_pivots"]==1
    assert lookup("base")&lookup("branch-a")
    assert lookup("base")&lookup("branch-c")
    assert lookup("branch-b")&lookup("branch-d")
    assert not lookup("branch-a")&lookup("branch-b")
    assert not lookup("branch-a")&lookup("branch-c")
    assert not lookup("branch-a")&lookup("branch-d")


def test_directed_fork_adds_only_source_attested_endpoints():
    from censorly.lexicon.family_candidates import category_neighborhoods, directed_fork_overlays
    db=sqlite3.connect(":memory:")
    db.row_factory=sqlite3.Row
    db.executescript("""
        CREATE TABLE derivation_nodes(source_id,node_id,lemma,normalized,pos);
        CREATE TABLE derivation_edges(source_id,parent_id,child_id,raw_kind);
        CREATE TABLE sources(id,version,license,url,sha256);
    """)
    nodes=[("parent","VERB"),("left","NOUN"),("bridge","ADJ"),
           ("right","NOUN"),("deeper","VERB"),("other","NOUN"),
           ("inward","ADJ")]
    db.executemany("INSERT INTO derivation_nodes VALUES (?,?,?,?,?)",
                   [(UDER,w,w,w,pos) for w,pos in nodes])
    db.executemany("INSERT INTO derivation_edges VALUES (?,?,?,?)",[
        (UDER,"parent","left","d"),(UDER,"parent","bridge","d"),
        (UDER,"bridge","right","d"),(UDER,"right","deeper","d"),
        (UDER,"deeper","other","d"),(UDER,"inward","parent","d")])
    audit=FamilyAudit(db)
    db.close()
    base,families,_=category_neighborhoods(audit,guard_homonyms=True)
    lookup=lambda word,m:audit.lookup(word,(),m)
    assert not lookup("left",base)&lookup("right",base)
    extra,all_families,stats=directed_fork_overlays(audit,base,families)
    assert lookup("left",extra)&lookup("right",extra)
    assert not lookup("left",extra)&lookup("other",extra)
    assert not lookup("left",extra)&lookup("deeper",extra)
    assert not lookup("left",base)&lookup("right",base)
    assert stats["directed_fork_pairs"]==1
    assert len(all_families)==len(families)+1
    assert directed_fork_overlays(audit,base,families)[1]==all_families
    import pytest
    with pytest.raises(ValueError,match="pair budget"):
        directed_fork_overlays(audit,base,families,max_new_pairs=0)


def test_endpoint_paths_do_not_extend_outer_components():
    from censorly.lexicon.family_candidates import guarded_endpoint_families
    db=sqlite3.connect(":memory:")
    db.row_factory=sqlite3.Row
    db.executescript("""
        CREATE TABLE derivation_nodes(source_id,node_id,lemma,normalized,pos);
        CREATE TABLE derivation_edges(source_id,parent_id,child_id,raw_kind);
        CREATE TABLE sources(id,version,license,url,sha256);
    """)
    nodes=[("root","NOUN"),("unrelated_branch","NOUN"),("bridge","ADJ"),
           ("derived","NOUN"),("central_a","VERB"),("central_b","VERB"),
           ("science","NOUN"),("scientist","ADJ"),("study","VERB"),
           ("learned","ADJ"),("student","NOUN"),("teacher","NOUN")]
    db.executemany("INSERT INTO derivation_nodes VALUES (?,?,?,?,?)",
                   [(MORPHY,w,w,w,pos) for w,pos in nodes[:8]]+
                   [(UDER,w,w,w,pos) for w,pos in nodes[8:]])
    edges=[("root","unrelated_branch"),("root","bridge"),("bridge","derived"),
           ("science","central_a"),("central_b","central_a"),("central_b","scientist")]
    db.executemany("INSERT INTO derivation_edges VALUES (?,?,?,?)",
                   [(MORPHY,a,b,"d") for a,b in edges]+
                   [(UDER,a,b,"d") for a,b in [("study","learned"),("learned","student"),("study","teacher")]])
    audit=FamilyAudit(db)
    db.close()
    membership,_,stats=guarded_endpoint_families(audit)
    lookup=lambda word:audit.lookup(word,(),membership)
    assert lookup("science")&lookup("scientist")
    assert lookup("study")&lookup("student")
    assert lookup("teacher")&lookup("student")
    assert not lookup("unrelated_branch")&lookup("derived")
    assert not lookup("root")&lookup("derived") # uncorroborated same-POS path
    unrestricted,_,_=guarded_endpoint_families(audit,same_pos="any")
    assert audit.lookup("root",(),unrestricted)&audit.lookup("derived",(),unrestricted)
    assert not audit.lookup("unrelated_branch",(),unrestricted)&audit.lookup("derived",(),unrestricted)
    assert stats["endpoint_pairs"]==2
    assert stats["directed_fork_pairs"]==1


def test_endpoint_consensus_keeps_sources_separate():
    from censorly.lexicon.family_candidates import guarded_endpoint_families
    db=sqlite3.connect(":memory:")
    db.row_factory=sqlite3.Row
    db.executescript("""
        CREATE TABLE derivation_nodes(source_id,node_id,lemma,normalized,pos);
        CREATE TABLE derivation_edges(source_id,parent_id,child_id,raw_kind);
        CREATE TABLE sources(id,version,license,url,sha256);
    """)
    for source in (UDER,MORPHY):
        db.executemany("INSERT INTO derivation_nodes VALUES (?,?,?,?,?)",
                       [(source,w,w,w,pos) for w,pos in [("noun","NOUN"),("verb","VERB"),("result","NOUN")]])
        db.executemany("INSERT INTO derivation_edges VALUES (?,?,?,?)",
                       [(source,"noun","verb","d"),(source,"verb","result","d")])
    audit=FamilyAudit(db)
    db.close()
    multi,families,stats=guarded_endpoint_families(audit)
    assert audit.lookup("noun",(),multi)&audit.lookup("result",(),multi)
    assert stats["endpoint_pairs"]==2
    assert all(len({audit.nodes[i].source for i in members})==1 for members in families.values())
    assert guarded_endpoint_families(audit)[1]==families
