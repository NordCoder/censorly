"""Validate the private artifact boundary, including semantic invariants."""

import hashlib

from jsonschema import Draft202012Validator

from .normalization import normalize
from .answer_index import expand_groups


def validate_puzzle(puzzle: dict, schema: dict) -> None:
    Draft202012Validator(schema).validate(puzzle)
    tokens = puzzle["tokens"]
    if [token["id"] for token in tokens] != list(range(len(tokens))):
        raise ValueError("token IDs must be dense and ordered")
    title = set(puzzle["titleTokenIds"])
    hints = set(puzzle["hintEligibleTokenIds"])
    index = puzzle["answerIndex"] if puzzle["schemaVersion"]==1 else expand_groups(puzzle["answerGroups"])
    ids = set(range(len(tokens)))
    if not title <= ids or not hints <= ids or title & hints:
        raise ValueError("invalid title or hint targets")
    if all(tokens[i]["initiallyVisible"] for i in title):
        raise ValueError("title must contain at least one hidden token")
    for key, targets in index.items():
        if not key or normalize(key) != key or not set(targets) <= ids:
            raise ValueError("invalid answer index")
    for token in tokens:
        previous = 0
        visible = 0
        for span in token["visibleRanges"]:
            start, end = span["start"], span["end"]
            if not previous <= start < end <= len(token["text"]):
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
        if not previous<=start<end<len(tokens) or set(range(start,end)) & title:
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
        if any(not t["whitespaceAfter"].isspace() and t["whitespaceAfter"] for t in tokens):
            raise ValueError("invalid whitespace gap")
        if any(t["initiallyVisible"] for targets in index.values() for i in targets for t in (tokens[i],)):
            raise ValueError("compiled index contains already visible token")
        if puzzle["compilation"]["options"].get("visibilityVersion")=="family-answer-protection-v1":
            hidden_title={i for i in title if not tokens[i]["initiallyVisible"]}
            visible_body={normalize(t["text"]) for t in tokens[n:] if t["initiallyVisible"]}
            for guess,targets in index.items():
                if hidden_title.intersection(targets):
                    if hints.intersection(targets):
                        raise ValueError("family hint intersects title answers")
                    if guess in visible_body:
                        raise ValueError("visible body surface reveals title answer")
        if not any(not t["initiallyVisible"] for t in tokens[n:]):
            raise ValueError("compiled body has no hidden token")
        reconstructed="".join(t["text"]+t["whitespaceAfter"] for t in tokens)
        actual=hashlib.sha256(reconstructed.encode("utf-8")).hexdigest()
        if actual!=puzzle["compilation"]["sourceTextSha256"]:
            raise ValueError("compiled source text checksum mismatch")
