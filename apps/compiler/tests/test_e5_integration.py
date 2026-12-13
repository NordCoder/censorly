"""Smoke test of real local E5 assets, not a WSD accuracy benchmark."""

import os
from pathlib import Path

import pytest

from censorly.disambiguation.embeddings import E5Encoder, VectorCache, cosine

pytestmark = pytest.mark.e5


def test_real_e5_cpu(tmp_path):
    model = os.environ.get("CENSORLY_E5_MODEL")
    if not model:
        pytest.skip("local E5 model is not configured")
    encoder = E5Encoder(Path(model))
    queries = encoder.encode(["An archer aimed an arrow at a target.",
                              "Повар нарезал репчатый лук для супа."], role="query")
    assert len(queries) == 2 and all(len(q) == 384 for q in queries)
    texts = ["A bow is a weapon used to shoot arrows.",
             "An onion is a vegetable used in cooking.",
             "Лук — овощное растение, используется в кулинарии.",
             "Лук — оружие для метания стрел."]
    with VectorCache(tmp_path / "vectors.sqlite") as cache:
        first = cache.passages(encoder,texts)
        assert first == cache.passages(encoder,texts)
    assert cosine(queries[0],first[0]) > cosine(queries[0],first[1])
    assert cosine(queries[1],first[2]) > cosine(queries[1],first[3])
    assert all(abs(cosine(q,q)-1) < 1e-5 for q in queries)
