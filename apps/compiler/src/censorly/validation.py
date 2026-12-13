"""Validate the private artifact boundary, including semantic invariants."""

import hashlib
import unicodedata

from jsonschema import Draft202012Validator

from .normalization import normalize
from .answer_index import expand_groups


# Unicode White_Space, matching the runtime loaders (not Python's
# broader str.isspace(), which includes additional ASCII controls).
_WHITESPACE = frozenset("\t\n\v\f\r \u0085\u00a0\u1680\u2000\u2001\u2002\u2003\u2004\u2005\u2006\u2007\u2008\u2009\u200a\u2028\u2029\u202f\u205f\u3000")


def validate_puzzle(puzzle: dict, schema: dict) -> None:
    Draft202012Validator(schema).validate(puzzle)
    tokens = puzzle["tokens"]
    if not 2 <= len(tokens) <= 10000:
        raise ValueError("invalid puzzle dimensions")
    if any(type(token["id"]) is not int for token in tokens) or [token["id"] for token in tokens] != list(range(len(tokens))):
        raise ValueError("token IDs must be dense and ordered")
    title = set(puzzle["titleTokenIds"])
    hints = set(puzzle["hintEligibleTokenIds"])
    index = puzzle["answerIndex"] if puzzle["schemaVersion"]==1 else expand_groups(puzzle["answerGroups"])
    ids = set(range(len(tokens)))
    if (any(type(i) is not int for i in puzzle["titleTokenIds"]+puzzle["hintEligibleTokenIds"])
            or puzzle["titleTokenIds"] != list(range(len(title))) or len(title)>=len(tokens)):
        raise ValueError("title must be a contiguous token prefix")
    if not title <= ids or not hints <= ids or title & hints:
        raise ValueError("invalid title or hint targets")
    if all(tokens[i]["initiallyVisible"] for i in title):
        raise ValueError("title must contain at least one hidden token")
    if not any(not t["initiallyVisible"] for t in tokens[len(title):]):
        raise ValueError("body must contain at least one hidden token")
    postings = 0
    for key, targets in index.items():
        postings += len(targets)
        if postings > 5_000_000:
            raise ValueError("answer index exceeds posting limit")
        if (not key or len(key)>512 or normalize(key) != key
                or any(type(i) is not int for i in targets) or not set(targets) <= ids
                or any(unicodedata.category(c) in {"Cc","Cs"} for c in key)):
            raise ValueError("invalid answer index")
        if any(tokens[i]["initiallyVisible"] for i in targets):
            raise ValueError("index contains already visible token")
    for token in tokens:
        if len(token["text"])>512 or any(
                c in _WHITESPACE or unicodedata.category(c) in {"Cc","Cs"} for c in token["text"]):
            raise ValueError("invalid token characters or length")
        if any(c not in _WHITESPACE for c in token["whitespaceAfter"]):
            raise ValueError("invalid whitespace gap")
        previous = 0
        visible = 0
        for span in token["visibleRanges"]:
            start, end = span["start"], span["end"]
            if type(start) is not int or type(end) is not int or not previous <= start < end <= len(token["text"]):
                raise ValueError("invalid visible range")
            previous = end
            visible += end - start
        if not token["initiallyVisible"]:
            if visible >= len(token["text"]):
                raise ValueError("hidden token is fully visible")
            if token["id"] not in index.get(normalize(token["text"]), []):
                raise ValueError("hidden token has no exact answer")
        elif token["id"] in hints:
            raise ValueError("hint target is initially visible")

    previous=max(title)+1
    for section in puzzle.get("sections",[]):
        start,end=section["startTokenId"],section["endTokenId"]
        if (any(type(i) is not int for i in (start,end,section["level"]))
                or not previous<=start<end<len(tokens) or set(range(start,end)) & title):
            raise ValueError("invalid section range")
        if "\n\n" not in tokens[start-1]["whitespaceAfter"] or "\n\n" not in tokens[end-1]["whitespaceAfter"]:
            raise ValueError("section must occupy its own block")
        if any("\n" in t["whitespaceAfter"] for t in tokens[start:end-1]):
            raise ValueError("multiline section heading")
        previous=end

    if "compilation" in puzzle:
        n=len(title)
        if puzzle["titleTokenIds"]!=list(range(n)) or n>=len(tokens):
            raise ValueError("compiled title must be a contiguous token prefix")
        if tokens[n-1]["whitespaceAfter"]!="\n\n":
            raise ValueError("compiled title must end with a paragraph break")
        title_text="".join(t["text"]+t["whitespaceAfter"] for t in tokens[:n])[:-2]
        if title_text!=puzzle["source"]["article"]:
            raise ValueError("compiled title and source title differ")
        if puzzle["compilation"]["options"].get("visibilityVersion")=="family-answer-protection-v1":
            hidden_title={i for i in title if not tokens[i]["initiallyVisible"]}
            visible_body={normalize(t["text"]) for t in tokens[n:] if t["initiallyVisible"]}
            for guess,targets in index.items():
                if hidden_title.intersection(targets):
                    if hints.intersection(targets):
                        raise ValueError("family hint intersects title answers")
                    if guess in visible_body:
                        raise ValueError("visible body surface reveals title answer")
        reconstructed="".join(t["text"]+t["whitespaceAfter"] for t in tokens)
        actual=hashlib.sha256(reconstructed.encode("utf-8")).hexdigest()
        if actual!=puzzle["compilation"]["sourceTextSha256"]:
            raise ValueError("compiled source text checksum mismatch")
