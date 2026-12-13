"""Bounded artifact serialization and staged, exclusive batch publication."""
from contextlib import contextmanager
import hashlib
import json
import os
from pathlib import Path
import tempfile

SITES_MAX_BYTES = 8 * 1024 * 1024
SITES_MAX_POSTINGS = 1_000_000
GO_MAX_BYTES = 32 * 1024 * 1024
GO_MAX_POSTINGS = 5_000_000


def artifact_bytes(artifact, *, compact=False):
    formatting = {"separators": (",", ":")} if compact else {"indent": 2}
    return (json.dumps(artifact, ensure_ascii=False, sort_keys=True, **formatting) + "\n").encode("utf-8")


def check_budget(data, postings, target):
    limits = {"sites": (SITES_MAX_BYTES, SITES_MAX_POSTINGS),
              "go": (GO_MAX_BYTES, GO_MAX_POSTINGS)}
    if target == "generic":
        return
    max_bytes, max_postings = limits[target]
    if postings > max_postings:
        raise ValueError(f"{target} logical posting limit exceeded: {postings} > {max_postings}")
    if len(data) > max_bytes:
        raise ValueError(f"{target} artifact byte limit exceeded: {len(data)} > {max_bytes}")


def write_exclusive(path, data):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as stream:
        temp = Path(stream.name)
        try:
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
        except BaseException:
            temp.unlink(missing_ok=True)
            raise
    try:
        os.link(temp, path)
    finally:
        temp.unlink(missing_ok=True)
    return hashlib.sha256(data).hexdigest()


@contextmanager
def stage_outputs(outputs):
    """Compile the whole batch before exposing any final artifact.

    Final links are exclusive. Roll back links created by this invocation
    on a normal exception; never remove a file substituted by another
    writer. Not a crash-atomic multi-file filesystem transaction.
    """
    outputs = [Path(p) for p in outputs]
    if not outputs:
        raise ValueError("no outputs")
    parent = outputs[0].parent
    if any(p.parent != parent for p in outputs):
        raise ValueError("batch outputs must share a directory")
    if len(set(outputs)) != len(outputs):
        raise ValueError("duplicate outputs")
    if any(p.exists() or p.is_symlink() for p in outputs):
        raise ValueError("output already exists")
    # Staging lives on the same filesystem as the output directory.
    parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix=".censorly-stage-", dir=parent) as directory:
        staged = [Path(directory) / str(i) for i in range(len(outputs))]
        yield staged
        linked = []
        try:
            for src, dst in zip(staged, outputs, strict=True):
                os.link(src, dst)
                linked.append((src, dst))
        except BaseException:
            for src, dst in reversed(linked):
                try:
                    if not dst.is_symlink() and os.path.samefile(src, dst):
                        dst.unlink()
                except FileNotFoundError:
                    pass
            raise
