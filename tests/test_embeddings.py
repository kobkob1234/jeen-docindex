import math
from types import SimpleNamespace

import httpx2
import pytest
from google.genai import errors

from docindex.embeddings import DIMENSIONS, MODEL, Embedder
from docindex.errors import EmbeddingError

FAKE_KEY = "AIzaSyFAKE-test-key-0123456789abcdef"


class FakeModels:
    """Returns a vector per text whose first two values encode the text's number."""

    def __init__(self, dims=DIMENSIONS, drop=0, error=None):
        self.calls = []
        self.dims, self.drop, self.error = dims, drop, error

    def embed_content(self, model, contents, config):
        self.calls.append((model, list(contents), config))
        if self.error:
            raise self.error
        vectors = []
        for text in contents[self.drop:]:
            n = int(text.split()[-1])
            vectors.append(SimpleNamespace(values=[float(n + 1), 1.0] + [0.0] * (self.dims - 2)))
        return SimpleNamespace(embeddings=vectors)


def embedder(**kwargs):
    models = FakeModels(**kwargs)
    return Embedder(FAKE_KEY, client=SimpleNamespace(models=models)), models


def test_batches_keep_input_order():
    emb, models = embedder()
    texts = [f"chunk {i}" for i in range(101)]
    vectors = emb.embed_documents(texts, title="Guide")
    assert [len(call[1]) for call in models.calls] == [100, 1]
    assert emb.requests == 2
    for i, v in enumerate(vectors):
        assert v[0] / v[1] == pytest.approx(i + 1), f"vector {i} belongs to another chunk"


def test_vectors_are_normalized_with_expected_dims():
    emb, _ = embedder()
    for v in emb.embed_documents(["chunk 3", "chunk 7"]):
        assert len(v) == DIMENSIONS
        assert math.sqrt(sum(x * x for x in v)) == pytest.approx(1.0)


def test_documents_and_queries_use_their_own_task_type():
    emb, models = embedder()
    emb.embed_documents(["chunk 1"], title="Guide")
    emb.embed_query("query 1")
    (m1, _, doc_cfg), (_, _, query_cfg) = models.calls
    assert m1 == MODEL
    assert doc_cfg.task_type == "RETRIEVAL_DOCUMENT" and doc_cfg.title == "Guide"
    assert query_cfg.task_type == "RETRIEVAL_QUERY" and query_cfg.title is None
    assert doc_cfg.output_dimensionality == query_cfg.output_dimensionality == DIMENSIONS


def test_missing_vectors_are_an_error():
    emb, _ = embedder(drop=1)
    with pytest.raises(EmbeddingError, match="expected 2 vectors"):
        emb.embed_documents(["chunk 1", "chunk 2"])


def test_wrong_dimensions_are_an_error():
    emb, _ = embedder(dims=3072)
    with pytest.raises(EmbeddingError):
        emb.embed_query("query 1")


def test_api_error_is_reported_without_the_key():
    body = {"error": {"code": 400, "status": "INVALID_ARGUMENT",
                      "message": f"API key not valid: {FAKE_KEY}"}}
    emb, _ = embedder(error=errors.ClientError(400, body))
    with pytest.raises(EmbeddingError) as info:
        emb.embed_query("query 1")
    assert "400" in str(info.value) and "API key not valid" in str(info.value)
    assert FAKE_KEY not in str(info.value)


def test_network_error_is_an_embedding_error():
    emb, _ = embedder(error=httpx2.ConnectError("connection refused"))
    with pytest.raises(EmbeddingError, match="network error"):
        emb.embed_query("query 1")


def test_zero_vector_is_an_error():
    class ZeroModels(FakeModels):
        def embed_content(self, model, contents, config):
            return SimpleNamespace(embeddings=[SimpleNamespace(values=[0.0] * DIMENSIONS)])

    emb = Embedder(FAKE_KEY, client=SimpleNamespace(models=ZeroModels()))
    with pytest.raises(EmbeddingError, match="zero vector"):
        emb.embed_query("query 1")
