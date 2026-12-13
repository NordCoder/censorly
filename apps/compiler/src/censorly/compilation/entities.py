"""Precision-first entity spans. Only explicit, reviewed surface anchors."""

from ..normalization import normalize

# America and US/us are NOT automatic anchors (ambiguous).
ANCHORS={
    "ru":{"сша":"Q30","соединенные штаты америки":"Q30","соединенные штаты":"Q30"},
    "en":{"usa":"Q30","united states of america":"Q30","united states":"Q30"},
}


def alias_postings(graph, tokens, language, title_count):
    anchors=ANCHORS.get(language,{})
    result={}
    i=0
    while i<len(tokens):
        hit=False
        for size in range(min(4,len(tokens)-i),0,-1):
            span=tokens[i:i+size]
            if i<title_count<i+size:
                continue
            if any(not t.whitespace_after or "\n" in t.whitespace_after for t in span[:-1]):
                continue
            key=normalize(" ".join(t.text for t in span))
            entity=anchors.get(key)
            if not entity:
                continue
            aliases=graph.db.execute(
                "SELECT normalized FROM entity_aliases WHERE entity_id=? AND language=? ORDER BY normalized",
                (entity,language)).fetchall()
            ids={t.id for t in span if not t.initially_visible}
            for row in aliases:
                result.setdefault(row[0],set()).update(ids)
            i+=size
            hit=True
            break
        if not hit:
            i+=1
    return {k:v for k,v in result.items() if v}
