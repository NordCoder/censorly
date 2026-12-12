"""Local ONNX E5 encoder and content-addressed persistent vector cache."""

from collections.abc import Sequence
from contextlib import closing
import hashlib
import math
from pathlib import Path
import sqlite3
import struct
from typing import Protocol

DIMENSION = 384


class Encoder(Protocol):
    fingerprint: str
    dimension: int

    def encode(self, texts: Sequence[str], *, role: str) -> list[tuple[float, ...]]: ...


def unit_vector(values, dimension: int) -> tuple[float, ...]:
    vector = tuple(float(v) for v in values)
    if len(vector) != dimension or not all(math.isfinite(v) for v in vector):
        raise ValueError("invalid embedding dimensions or values")
    norm = math.sqrt(sum(v * v for v in vector))
    if not math.isfinite(norm) or norm <= 0:
        raise ValueError("zero or invalid embedding norm")
    return tuple(v / norm for v in vector)


def cosine(a, b) -> float:
    if len(a) != len(b):
        raise ValueError("embedding dimension mismatch")
    return max(-1.0, min(1.0, sum(x*y for x,y in zip(a,b))))


class E5Encoder:
    """CPU inference, local assets only, mean pooling and L2 normalization."""

    dimension = DIMENSION

    def __init__(self, directory: Path, *, threads: int = 2, max_length: int = 256,
                 batch_size: int = 16):
        if not (1 <= threads <= 64 and 16 <= max_length <= 512 and 1 <= batch_size <= 128):
            raise ValueError("invalid encoder settings")
        model, tokenizer = directory / "model.onnx", directory / "tokenizer.json"
        if not model.is_file() or not tokenizer.is_file():
            raise ValueError("E5 requires local model.onnx and tokenizer.json")
        import numpy as np
        import onnxruntime as ort
        from tokenizers import Tokenizer
        from importlib.metadata import version
        self.np = np
        self.batch_size = batch_size
        self.tokenizer = Tokenizer.from_file(str(tokenizer))
        pad = self.tokenizer.token_to_id("<pad>")
        if pad is None:
            raise ValueError("expected E5/XLM-R padding token")
        self.tokenizer.enable_truncation(max_length=max_length)
        self.tokenizer.enable_padding(pad_id=pad, pad_token="<pad>")
        options = ort.SessionOptions()
        options.intra_op_num_threads = threads
        options.inter_op_num_threads = 1
        self.session = ort.InferenceSession(str(model), sess_options=options,
                                            providers=["CPUExecutionProvider"])
        self.inputs = {item.name for item in self.session.get_inputs()}
        if not {"input_ids", "attention_mask"} <= self.inputs or self.inputs - {
            "input_ids", "attention_mask", "token_type_ids"
        }:
            raise ValueError(f"unexpected E5 ONNX inputs: {self.inputs}")
        if "last_hidden_state" not in {o.name for o in self.session.get_outputs()}:
            raise ValueError("expected last_hidden_state ONNX output")
        hashes = []
        for path in (model, tokenizer):
            with path.open("rb") as stream:
                hashes.append(hashlib.file_digest(stream, "sha256").hexdigest())
        descriptor = ":".join(("e5-mean-v1", *hashes, str(max_length),
                               version("onnxruntime"), version("tokenizers")))
        self.fingerprint = hashlib.sha256(descriptor.encode()).hexdigest()

    def encode(self, texts: Sequence[str], *, role: str) -> list[tuple[float, ...]]:
        if role not in {"query", "passage"}:
            raise ValueError("invalid E5 role")
        vectors = []
        np = self.np
        for offset in range(0, len(texts), self.batch_size):
            batch = self.tokenizer.encode_batch(
                [f"{role}: {t}" for t in texts[offset:offset+self.batch_size]])
            masks = np.asarray([b.attention_mask for b in batch], dtype=np.int64)
            feed = {"input_ids": np.asarray([b.ids for b in batch], dtype=np.int64),
                    "attention_mask": masks}
            if "token_type_ids" in self.inputs:
                feed["token_type_ids"] = np.asarray([b.type_ids for b in batch], dtype=np.int64)
            hidden, = self.session.run(["last_hidden_state"], feed)
            if hidden.ndim != 3 or hidden.shape[:2] != masks.shape or hidden.shape[-1] != self.dimension:
                raise ValueError("unexpected E5 output shape")
            weights = masks[..., None]
            pooled = (hidden * weights).sum(axis=1) / weights.sum(axis=1)
            vectors.extend(unit_vector(v, self.dimension) for v in pooled)
        return vectors


class VectorCache:
    """Separate writable cache; source lexical DB stays read-only."""

    def __init__(self, path: Path):
        path.parent.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(path)
        try:
            version = self.db.execute("PRAGMA user_version").fetchone()[0]
            if version == 0:
                if self.db.execute("SELECT 1 FROM sqlite_master WHERE type='table'").fetchone():
                    raise ValueError("not a vector cache database")
                self.db.executescript("""
                    BEGIN;
                    CREATE TABLE vectors (
                        model TEXT NOT NULL, passage_hash TEXT NOT NULL,
                        dimension INTEGER NOT NULL, vector BLOB NOT NULL,
                        PRIMARY KEY(model,passage_hash)
                    ) WITHOUT ROWID;
                    PRAGMA user_version=1;
                    COMMIT;
                """)
            elif version != 1:
                raise ValueError("unsupported vector cache version")
        except BaseException:
            self.db.close()
            raise

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.db.close()

    @staticmethod
    def key(text: str) -> str:
        return hashlib.sha256(text.encode("utf-8")).hexdigest()

    def passages(self, encoder: Encoder, texts: Sequence[str]) -> list[tuple[float, ...]]:
        keys = [self.key(text) for text in texts]
        found = {}
        missing = {}
        for key, text in zip(keys, texts):
            if key in found or key in missing:
                continue
            row = self.db.execute(
                "SELECT dimension,vector FROM vectors WHERE model=? AND passage_hash=?",
                (encoder.fingerprint, key)).fetchone()
            if row:
                if row[0] != encoder.dimension or len(row[1]) != 4*encoder.dimension:
                    raise ValueError("corrupt cached vector")
                found[key] = unit_vector(struct.unpack(f"<{row[0]}f", row[1]), encoder.dimension)
            else:
                missing[key] = text
        if missing:
            generated = encoder.encode(list(missing.values()), role="passage")
            if len(generated) != len(missing):
                raise ValueError("encoder returned wrong number of vectors")
            with self.db:
                for key, vector in zip(missing, generated):
                    vector = unit_vector(vector, encoder.dimension)
                    packed = struct.pack(f"<{encoder.dimension}f", *vector)
                    # Use the same float32 representation for fresh and cached values.
                    found[key] = unit_vector(struct.unpack(f"<{encoder.dimension}f", packed),
                                             encoder.dimension)
                    self.db.execute("INSERT OR REPLACE INTO vectors VALUES (?,?,?,?)",
                                    (encoder.fingerprint,key,encoder.dimension,packed))
        return [found[key] for key in keys]
