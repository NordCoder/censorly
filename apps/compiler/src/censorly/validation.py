"""Validate the private artifact boundary, including semantic invariants."""

from jsonschema import Draft202012Validator

from .normalization import normalize


def validate_puzzle(puzzle: dict, schema: dict) -> None:
    Draft202012Validator(schema).validate(puzzle)
    tokens = puzzle["tokens"]
    if [token["id"] for token in tokens] != list(range(len(tokens))):
        raise ValueError("token IDs must be dense and ordered")
    title = set(puzzle["titleTokenIds"])
    hints = set(puzzle["hintEligibleTokenIds"])
    index = puzzle["answerIndex"]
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
