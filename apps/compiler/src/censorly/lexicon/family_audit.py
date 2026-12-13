"""Offline v4 component experiments; never used by the game or compiler.

Nodes are source-specific identities. Surface forms are lookup keys, never
union edges. Candidate cross-source policies are measured, not promoted.
"""
from collections import Counter, defaultdict, deque
from dataclasses import dataclass
from functools import lru_cache
import heapq
import math
import time

from ..normalization import normalize
from .wordformation import UDER, ASPECT, morph_source

MORPHY = morph_source("ru")
SOURCES = (UDER, MORPHY, ASPECT)


@dataclass(frozen=True)
class Node:
    source: str
    id: str
    lemma: str
    normalized: str
    pos: str


class DSU:
    def __init__(self, count):
        self.parent = list(range(count))
        self.size = [1] * count

    def find(self, node):
        while self.parent[node] != node:
            self.parent[node] = self.parent[self.parent[node]]
            node = self.parent[node]
        return node

    def union(self, a, b):
        a, b = self.find(a), self.find(b)
        if a == b:
            return False
        if (self.size[a], -a) < (self.size[b], -b):
            a, b = b, a
        self.parent[b] = a
        self.size[a] += self.size[b]
        return True


class FamilyAudit:
    def __init__(self, db):
        self.nodes = [Node(*r) for r in db.execute("""
            SELECT source_id,node_id,lemma,normalized,pos FROM derivation_nodes
            WHERE source_id IN (?,?,?) ORDER BY source_id,node_id
        """, SOURCES)]
        self.ids = {(n.source, n.id): i for i, n in enumerate(self.nodes)}
        self.by_source = defaultdict(list)
        self.by_key = defaultdict(lambda: defaultdict(list))
        self.by_lemma = defaultdict(list)
        for i, n in enumerate(self.nodes):
            self.by_source[n.source].append(i)
            self.by_key[(n.normalized, n.pos)][n.source].append(i)
            self.by_lemma[n.normalized].append(i)
        self.edges = [(source, self.ids[source, a], self.ids[source, b], kind)
                      for source, a, b, kind in db.execute("""
            SELECT source_id,parent_id,child_id,raw_kind FROM derivation_edges
            WHERE source_id IN (?,?,?) ORDER BY source_id,parent_id,child_id,raw_kind
        """, SOURCES)]
        self.provenance = [dict(r) for r in db.execute(
            "SELECT id,version,license,url,sha256 FROM sources WHERE id IN (?,?,?) ORDER BY id", SOURCES)]
        self.edge_counts = Counter(e[0] for e in self.edges)

    def label(self, i):
        n = self.nodes[i]
        return [n.source, n.id, n.lemma, n.pos]

    def build(self, sources, *, align=False, guarded=False):
        """Guarded policy blocks a Morphy component anchoring multiple UDer roots.

        Explicit reciprocal aspect pairs still may join roots in this policy.
        Ambiguous lexical keys never become union edges, even when lookup
        returns all their families. Alignment candidates use native nodes,
        not dynamically changing root multiplicity.
        """
        started = time.perf_counter()
        selected = frozenset(sources)
        if not selected or not selected <= set(SOURCES):
            raise ValueError("invalid source selection")
        active = sorted(i for s in selected for i in self.by_source[s])
        dsu = DSU(len(self.nodes))
        largest_merges = []
        counts = Counter()
        sequence = 0

        def join(a, b, kind, evidence):
            nonlocal sequence
            ra, rb = dsu.find(a), dsu.find(b)
            if ra == rb:
                counts[kind + "_redundant"] += 1
                return
            left, right = sorted((dsu.size[ra], dsu.size[rb]))
            counts[kind + "_merged"] += 1
            dsu.union(a, b)
            sequence += 1
            # Keep the largest mergers by the smaller side, not just edges
            # attaching a single leaf to an already large component.
            item = (left, right, sequence, {
                "kind": kind, "evidence": evidence,
                "left": self.label(a), "right": self.label(b),
                "sizes_before": [left, right],
                "size_after": left + right,
            })
            if len(largest_merges) < 30:
                heapq.heappush(largest_merges, item)
            elif item[:3] > largest_merges[0][:3]:
                heapq.heapreplace(largest_merges, item)

        for source, a, b, kind in self.edges:
            if source in selected:
                join(a, b, "native:" + source, kind)
        if align:
            anchors = defaultdict(set)
            candidates = []
            aspects = []
            for key, mapping in sorted(self.by_key.items()):
                present = [(s, mapping[s]) for s in SOURCES if s in selected and s in mapping]
                if len(present) < 2:
                    continue
                if any(len(ids) != 1 for _, ids in present):
                    counts["ambiguous_keys"] += 1
                    continue
                counts["unambiguous_keys"] += 1
                unique = {s: ids[0] for s, ids in present}
                if UDER in unique and MORPHY in unique:
                    a, b = unique[UDER], unique[MORPHY]
                    root = dsu.find(b)
                    anchors[root].add(dsu.find(a))
                    candidates.append((a, b, root, key))
                if ASPECT in unique:
                    for s in (UDER, MORPHY):
                        if s in unique:
                            aspects.append((unique[s], unique[ASPECT], key))
            counts["morphy_components_with_multiple_uder_anchors"] = sum(
                len(roots) > 1 for roots in anchors.values())
            for a, b, root, key in candidates:
                if guarded and len(anchors[root]) > 1:
                    counts["guarded_alignment_skipped"] += 1
                    continue
                join(a, b, "alignment:uder-morphy", list(key))
            for a, b, key in aspects:
                join(a, b, "alignment:aspect", list(key))
        groups = defaultdict(list)
        for i in active:
            groups[dsu.find(i)].append(i)
        # Stable logical IDs use smallest original ordered node, not DSU root.
        families = {members[0]: members for members in groups.values()}
        membership = {i: family for family, members in families.items() for i in members}
        sizes = sorted(map(len, families.values()))
        if not sizes:
            raise ValueError("empty family graph")
        quantile = lambda p: sizes[max(0, math.ceil(len(sizes) * p) - 1)]
        stats = {
            "nodes": len(active), "edges": sum(self.edge_counts[s] for s in selected),
            "components": len(sizes), "singletons": sizes.count(1),
            "mean": len(active) / len(sizes), "median": (sizes[(len(sizes)-1)//2] + sizes[len(sizes)//2]) / 2,
            "p90": quantile(.9), "p95": quantile(.95), "p99": quantile(.99), "max": sizes[-1],
            "size_distribution": dict(sorted(Counter(sizes).items())),
            "merge_counts": dict(sorted(counts.items())),
            "largest_merges": [item[3] for item in sorted(largest_merges, reverse=True)],
            "largest_components": [
                {"id": family, "size": len(members),
                 "distinct_lemmas": len({self.nodes[i].normalized for i in members}),
                 "sources": dict(Counter(self.nodes[i].source for i in members)),
                 "sample": sorted({self.nodes[i].lemma for i in members})[:35]}
                for family, members in sorted(families.items(), key=lambda x: (-len(x[1]), x[0]))[:10]
            ],
            "seconds": time.perf_counter() - started,
        }
        return membership, families, stats

    def node_lookup(self, word, analyses):
        indices = set(self.by_lemma.get(normalize(word), ()))
        for lemma, pos in analyses:
            for ids in self.by_key.get((normalize(lemma), pos), {}).values():
                indices.update(ids)
        return indices

    def native_witness(self, guess, target, analyses, source):
        """Shortest source-native path, retaining upstream edge metadata."""
        starts = sorted(i for i in self.node_lookup(guess, analyses(guess))
                        if self.nodes[i].source == source)
        goals = {i for i in self.node_lookup(target, analyses(target))
                 if self.nodes[i].source == source}
        if not starts or not goals:
            return None
        adjacency = defaultdict(list)
        for origin, a, b, kind in self.edges:
            if origin == source:
                adjacency[a].append((b, kind, "down"))
                adjacency[b].append((a, kind, "up"))
        previous = {i: None for i in starts}
        queue = deque(starts)
        while queue:
            node = queue.popleft()
            if node in goals:
                path = []
                while previous[node] is not None:
                    parent, kind, direction = previous[node]
                    path.append({"from": self.label(parent), "to": self.label(node),
                                 "kind": kind, "direction": direction})
                    node = parent
                return list(reversed(path))
            for neighbor, kind, direction in adjacency[node]:
                if neighbor not in previous:
                    previous[neighbor] = (node, kind, direction)
                    queue.append(neighbor)
        return None

    def aspect_overlays(self, membership, families):
        """One reciprocal aspect pair may add an overlapping family.

        Snapshot the independent memberships. Never feed an overlay back into
        subsequent unions: a chain of aspect pairs cannot merge all roots.
        Ambiguous source keys are not used to anchor the overlay.
        """
        overlays = {}
        skipped = Counter()
        for source, a, b, kind in self.edges:
            if source != ASPECT or kind != "aspect:reciprocal":
                continue
            endpoints = []
            for i in (a, b):
                node = self.nodes[i]
                mapping = self.by_key[(node.normalized, node.pos)]
                anchors = set()
                for s in (UDER, MORPHY):
                    ids = mapping.get(s, ())
                    if len(ids) == 1 and ids[0] in membership:
                        anchors.add(membership[ids[0]])
                    elif len(ids) > 1:
                        skipped["ambiguous_source_anchor"] += 1
                endpoints.append(anchors)
            # Pair itself is confirmed. Include only one native family on
            # each side per overlay, rather than unioning every anchor.
            left, right = endpoints
            for x in sorted(left or {None}):
                for y in sorted(right or {None}):
                    members = {a, b}
                    for family in (x, y):
                        if family is not None:
                            members.update(families[family])
                    key = tuple(sorted(members))
                    overlays.setdefault(key, (a, b))
        result = {family: list(members) for family, members in families.items()}
        multi = {i: {family} for i, family in membership.items()}
        for number, (members, pair) in enumerate(sorted(overlays.items()), len(self.nodes)):
            result[number] = list(members)
            for i in members:
                multi.setdefault(i, set()).add(number)
        return multi, result, {"overlay_count": len(overlays), "skipped": dict(skipped),
                               "max_overlay": max(map(len, overlays), default=0),
                               "memberships": sum(map(len, multi.values()))}

    def lookup(self, word, analyses, membership):
        # Exact lexical spelling and ALL confirmed dictionary analyses.
        # Neither spaCy's chosen POS nor inferred unknown-word stems enter.
        result = set()
        for i in self.node_lookup(word, analyses):
            family = membership.get(i)
            if isinstance(family, set):
                result.update(family)
            elif family is not None:
                result.add(family)
        return result

    def evaluate(self, cases, analyses, membership):
        rows = []
        for case in cases:
            a = self.lookup(case["guess"], analyses(case["guess"]), membership)
            b = self.lookup(case["target"], analyses(case["target"]), membership)
            shared = sorted(a & b)
            exact = normalize(case["guess"]) == normalize(case["target"])
            actual = bool(shared) or exact
            rows.append(dict(case, actual=actual, shared_families=shared,
                             guess_families=sorted(a), target_families=sorted(b),
                             reason="exact" if exact else "shared_family" if shared else
                             "missing_both" if not a and not b else "missing_guess" if not a else
                             "missing_target" if not b else "different_families"))
        required = [r for r in rows if r["expected"] is not None]
        positive = [r for r in required if r["expected"]]
        negative = [r for r in required if not r["expected"]]
        return {"positive_hits": sum(r["actual"] for r in positive), "positives": len(positive),
                "false_positives": sum(r["actual"] for r in negative), "negatives": len(negative),
                "optional_matches": sum(r["actual"] for r in rows if r["expected"] is None),
                "cases": rows}


def known_analyses():
    """Query-time diagnostic approximation of a future surface-form index."""
    import pymorphy3
    from ..morphology.russian import compatible
    morph = pymorphy3.MorphAnalyzer()

    @lru_cache(maxsize=16384)
    def lookup(word):
        result = set()
        for spelling in {word.lower(), normalize(word)}:
            for parse in morph.parse(spelling):
                if parse.is_known:
                    for pos in ("NOUN", "VERB", "ADJ", "ADV", "NUM"):
                        if compatible(parse, pos):
                            result.add((normalize(parse.normal_form), pos))
        return tuple(sorted(result))
    return lookup


def dictionary_probe(words):
    """Distinguish unknown surface, known lemma, and generated paradigm forms."""
    import pymorphy3
    from ..morphology.russian import compatible
    morph = pymorphy3.MorphAnalyzer()
    result = {}
    for word in sorted(set(words)):
        rows = []
        for p in morph.parse(word):
            rows.append({"word": p.word, "lemma": p.normal_form, "tag": str(p.tag),
                         "known": p.is_known, "methods": [x[0].__class__.__name__ for x in p.methods_stack],
                         "known_compatible_pos": [pos for pos in ("NOUN","VERB","ADJ","ADV","NUM")
                                                  if p.is_known and compatible(p,pos)]})
        result[word] = rows
    return result


def paradigm_probe(audit, seed, surfaces, analyses):
    """Check forward dictionary paradigms from native neighbors of a seed.

    This is not a full reverse index. Never manufacture forms for unknown
    dictionary lemmas. An absent known form remains a reported limitation.
    """
    import pymorphy3
    from ..morphology.russian import compatible
    morph = pymorphy3.MorphAnalyzer()
    indices = audit.node_lookup(seed, analyses(seed))
    nearby = set(indices)
    for _, a, b, _ in audit.edges:
        if a in indices:
            nearby.add(b)
        if b in indices:
            nearby.add(a)
    targets = {normalize(w) for w in surfaces}
    out = []
    for i in sorted(nearby):
        node = audit.nodes[i]
        hits = set()
        known = False
        for p in morph.parse(node.lemma.lower()):
            if p.is_known and normalize(p.normal_form) == node.normalized and compatible(p,node.pos):
                known = True
                hits.update(normalize(f.word) for f in p.lexeme if normalize(f.word) in targets)
        out.append({"node": audit.label(i), "known_paradigm": known, "hits": sorted(hits)})
    return out
