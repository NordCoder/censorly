"""Candidate nontransitive family policies and lexical-anchored paradigms.

Offline research only. Never infer a new derivation edge from spelling.
"""
from collections import defaultdict
from functools import lru_cache

from ..normalization import normalize
from ..morphology.russian import compatible
from .family_audit import DSU, UDER, MORPHY


def ambiguous_morphy_nodes(audit):
    """Detect homonym collapse using independent source-native identities.

    MorphyNet keys by spelling/POS, not sense. Multiple disconnected UDer
    identities for that lexical key are positive evidence of ambiguity.
    A singleton identity still counts: it may be a genuine homonym with
    no listed derivatives. Never align or union the two sources.
    """
    roots = DSU(len(audit.nodes))
    for source, a, b, _ in audit.edges:
        if source == UDER:
            roots.union(a, b)
    return {i for key, mapping in audit.by_key.items()
            if len({roots.find(j) for j in mapping.get(UDER, ())}) > 1
            for i in mapping.get(MORPHY, ())}


def category_neighborhoods(audit, *, split_sources=(UDER, MORPHY), star=True, guard_homonyms=False):
    """Keep same-POS components; add local overlays for category conversions.

    A pair overlay contains two components connected by a source-native
    conversion. A star overlay contains a center and its adjacent components.
    Neither strategy unions the overlays or propagates through them. Long
    same-category paths remain possible; chains of successive category
    conversions are not treated as unconditional word-family equivalence.
    """
    sources = (UDER, MORPHY)
    split = frozenset(split_sources)
    dsu = DSU(len(audit.nodes))
    active = sorted(i for source in sources for i in audit.by_source[source])
    conversions = []
    guarded_edges = []
    pivots = ambiguous_morphy_nodes(audit) if guard_homonyms else set()
    for source, a, b, _ in audit.edges:
        if source not in sources:
            continue
        # A collapsed pivot is never a union edge or a star center.
        if a in pivots or b in pivots:
            guarded_edges.append((a,b))
        elif source in split and audit.nodes[a].pos != audit.nodes[b].pos:
            conversions.append((a,b))
        else:
            dsu.union(a,b)
    groups = defaultdict(list)
    for i in active:
        groups[dsu.find(i)].append(i)
    families = {members[0]: members for members in groups.values()}
    native = {i: family for family, members in families.items() for i in members}
    links = defaultdict(set)
    for a,b in conversions:
        a,b = native[a],native[b]
        if a != b:
            links[a].add(b)
            links[b].add(a)
    if star:
        overlays = {tuple(sorted({center} | neighbors)) for center,neighbors in links.items()}
    else:
        overlays = {tuple(sorted((center,neighbor))) for center,neighbors in links.items()
                    for neighbor in neighbors}
    # Each ambiguous lexical vertex remains accessible from its attested
    # incident branch, but no family contains the union of its branches.
    # An ordinary neighbor's existing local neighborhood may contain the
    # pivot as an endpoint (e.g. noun -> adjective -> derived noun).
    # No edge through the pivot is used to form another neighborhood.
    guarded_overlays = set()
    for a,b in guarded_edges:
        left,right = native[a],native[b]
        if a in pivots and b in pivots:
            guarded_overlays.add(tuple(sorted({left,right})))
        else:
            pivot,branch = (left,right) if a in pivots else (right,left)
            neighborhood = {pivot,branch}
            if star:
                neighborhood.update(links.get(branch,()))
            guarded_overlays.add(tuple(sorted(neighborhood)))
    overlays.update(guarded_overlays)
    multi = {i: {family} for i,family in native.items()}
    for family, components in enumerate(sorted(overlays), len(audit.nodes)):
        members = sorted(i for component in components for i in families[component])
        # Every component is disjoint before overlays.
        for i in members:
            multi[i].add(family)
        # Store only in separate map during generation, because overlays must
        # never be considered neighbors or base components.
        families[family] = members
    sizes = sorted(map(len, families.values()))
    return multi, families, {
        "base_components": len(groups), "overlay_count": len(overlays),
        "conversion_edges": len(conversions), "families": len(families),
        "ambiguous_pivots": len(pivots), "guarded_edges": len(guarded_edges),
        "guarded_overlays": len(guarded_overlays),
        "max": sizes[-1] if sizes else 0,
        "p95": sizes[max(0,(95*len(sizes)+99)//100-1)] if sizes else 0,
        "memberships": sum(map(len,multi.values())),
    }


def directed_fork_overlays(audit, membership, families, *, max_new_pairs=250_000):
    """Experimental source-identity fork, never an unrestricted depth increase.

    Two same-POS derivatives may be at different depths from one actual
    lexical parent: parent -> left and parent -> bridge -> right.
    Require all three edges to be category conversions and source-native
    UDer directions. Materialize just the endpoint pair, not either
    endpoint's families, and never use an overlay as evidence for another.
    This is an additive candidate, not part of the production RC2 policy.
    """
    children = defaultdict(set)
    for source, parent, child, _ in audit.edges:
        if source == UDER and audit.nodes[parent].pos != audit.nodes[child].pos:
            children[parent].add(child)
    pairs = set()
    for parent, first in sorted(children.items()):
        for bridge in sorted(first):
            for right in sorted(children.get(bridge, ())):
                if right in {parent, bridge}:
                    continue
                for left in sorted(first - {bridge, right}):
                    if audit.nodes[left].pos != audit.nodes[right].pos:
                        continue
                    if membership[left] & membership[right]:
                        continue
                    pairs.add(tuple(sorted((left, right))))
                    if len(pairs) > max_new_pairs:
                        raise ValueError("directed fork candidate exceeds pair budget")
    result = dict(families)
    multi = {node: set(ids) for node, ids in membership.items()}
    for family, members in enumerate(sorted(pairs), max(families, default=-1)+1):
        result[family] = list(members)
        for node in members:
            multi[node].add(family)
    return multi, result, {"directed_fork_pairs":len(pairs),
                           "families":len(result),
                           "max":max(map(len,result.values()),default=0),
                           "memberships":sum(map(len,multi.values()))}


def endpoint_path_overlays(audit, membership, families, *, same_pos="consensus", max_pairs=500_000):
    """Add exact endpoints of two directed category conversions.

    A path is u -> v [-- w] -> x, where v,w have the same POS and the
    optional central edge is native (in either direction). The outer
    endpoints are never expanded to their same-POS components. This
    differs fundamentally from a star over three entire components.

    Same-category endpoint relations are more prone to homonym drift.
    Default to independent corroboration of the exact lexical endpoint
    keys in both sources. Different-category endpoints require one
    source-native witness. All pivots detected by the independent
    identity guard are forbidden as interior nodes. No output pair
    becomes a new path or a union edge.
    """
    if same_pos not in {"consensus","none","any"}:
        raise ValueError("invalid endpoint corroboration policy")
    pivots=ambiguous_morphy_nodes(audit)
    outgoing=defaultdict(set)
    interior=defaultdict(set)
    starts=set()
    for source,u,v,_ in audit.edges:
        if source not in {UDER,MORPHY}:
            continue
        if audit.nodes[u].pos==audit.nodes[v].pos:
            if u not in pivots and v not in pivots:
                interior[u].add(v)
                interior[v].add(u)
        else:
            outgoing[u].add(v)
            if v not in pivots:
                starts.add((u,v))
    candidates=set()
    corroboration=defaultdict(set)
    def key(i):
        n=audit.nodes[i]
        return n.normalized,n.pos
    def lexical_pair(u,x):
        return tuple(sorted((key(u),key(x))))
    for u,v in sorted(starts):
        for w in sorted({v}|interior.get(v,set())):
            for x in sorted(outgoing.get(w,())):
                if x in {u,v,w}:
                    continue
                pair=tuple(sorted((u,x)))
                candidates.add(pair)
                if len(candidates)>max_pairs:
                    raise ValueError("endpoint path candidate exceeds pair budget")
                if audit.nodes[u].pos==audit.nodes[x].pos:
                    corroboration[lexical_pair(u,x)].add(audit.nodes[u].source)
    additions=set()
    skipped=0
    for u,x in sorted(candidates):
        if membership[u]&membership[x]:
            continue
        if audit.nodes[u].pos==audit.nodes[x].pos:
            if same_pos=="none" or (same_pos=="consensus" and len(corroboration[lexical_pair(u,x)])<2):
                skipped+=1
                continue
        additions.add((u,x))
    result=dict(families)
    multi={i:set(ids) for i,ids in membership.items()}
    for family,pair in enumerate(sorted(additions),max(families,default=-1)+1):
        result[family]=list(pair)
        for i in pair:
            multi[i].add(family)
    return multi,result,{"endpoint_candidates":len(candidates),"endpoint_pairs":len(additions),
                        "endpoint_uncorroborated":skipped,"same_pos_policy":same_pos,
                        "families":len(result),"max":max(map(len,result.values()),default=0),
                        "memberships":sum(map(len,multi.values()))}


def guarded_endpoint_families(audit, *, same_pos="consensus", forks=True):
    """RC3 candidate: pair neighborhoods plus endpoint-only native evidence."""
    multi,families,stats=category_neighborhoods(audit,star=False,guard_homonyms=True)
    multi,families,extra=endpoint_path_overlays(audit,multi,families,same_pos=same_pos)
    stats.update(extra)
    if forks:
        multi,families,extra=directed_fork_overlays(audit,multi,families)
        stats.update(extra)
    return multi,families,stats


def suffix_prediction(parse):
    # Only suffix analogies from pymorphy, not prefix stripping,
    # hyphen guesses, unknown-word analyzers or arbitrary stems.
    methods = {item[0].__class__.__name__ for item in parse.methods_stack}
    return (not parse.is_known and "KnownSuffixAnalyzer" in methods
            and methods <= {"FakeDictionary", "KnownSuffixAnalyzer", "DictionaryAnalyzer"})


def lexical_paradigms(morph, lemma, pos):
    """Return known or conservative consensus suffix-analogy forms.

    Caller must supply a lemma/POS attested in a pinned derivation source.
    Only lemma-identical parses are considered; unknown lemmas require
    agreement of all eligible predicted paradigms and reverse validation.
    Known paradigms take precedence. No guessed derivation edges are added.
    """
    key = normalize(lemma)
    known, predicted = [], []
    for p in morph.parse(lemma.lower()):
        if normalize(p.normal_form) != key or not compatible(p,pos):
            continue
        if p.is_known:
            known.append(p)
        elif suffix_prediction(p):
            predicted.append(p)
    def forms(p):
        return {normalize(f.word) for f in p.lexeme if compatible(f,pos)} - {""}
    if known:
        return set().union(*(forms(p) for p in known)) | {key}, "known"
    if not predicted:
        return {key}, "lemma_only"
    candidates = set.intersection(*(forms(p) for p in predicted))
    checked = {key}
    for surface in candidates:
        if any(normalize(p.normal_form) == key and compatible(p,pos)
               and (p.is_known or suffix_prediction(p)) for p in morph.parse(surface)):
            checked.add(surface)
    return checked, "anchored_suffix"


def anchored_analyses(audit, known_lookup, morph=None):
    """Diagnostic reverse lookup: verify predicted forms via forward paradigm.

    Final builder must materialize the forward index offline. No runtime use.
    """
    if morph is None:
        import pymorphy3
        morph = pymorphy3.MorphAnalyzer()

    @lru_cache(maxsize=16384)
    def forms(lemma,pos):
        return lexical_paradigms(morph,lemma,pos)[0]

    @lru_cache(maxsize=16384)
    def lookup(word):
        result = set(known_lookup(word))
        for spelling in {word.lower(),normalize(word)}:
            for p in morph.parse(spelling):
                if not suffix_prediction(p):
                    continue
                lemma = normalize(p.normal_form)
                for pos in ("NOUN","VERB","ADJ","ADV","NUM"):
                    if not compatible(p,pos):
                        continue
                    mapping = audit.by_key.get((lemma,pos),{})
                    nodes = [i for source in (UDER,MORPHY) for i in mapping.get(source,())]
                    if any(normalize(word) in forms(audit.nodes[i].lemma,pos) for i in nodes):
                        result.add((lemma,pos))
        return tuple(sorted(result))
    return lookup
