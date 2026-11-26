"""Gemini embeddings (gemini-embedding-001): batched, retried, L2-normalized."""

import math

import httpx2
from google import genai
from google.genai import errors, types

from .config import redact
from .errors import EmbeddingError

MODEL = "gemini-embedding-001"
DIMENSIONS = 768    # Matryoshka size; keeps pgvector's HNSW index usable (max 2000 dims)
BATCH_SIZE = 100    # max texts per batchEmbedContents request

# the SDK retries 408, 429, 5xx and connection errors with exponential backoff
_RETRY = types.HttpRetryOptions(attempts=4, initial_delay=2.0, max_delay=30.0)


class Embedder:
    def __init__(self, api_key: str, client=None):
        self._api_key = api_key
        self._client = client or genai.Client(
            api_key=api_key,
            http_options=types.HttpOptions(timeout=60_000, retry_options=_RETRY),
        )
        self.requests = 0

    def embed_documents(self, texts: list[str], title: str | None = None) -> list[list[float]]:
        """Embed chunks for storage (RETRIEVAL_DOCUMENT), in input order."""
        vectors = []
        for i in range(0, len(texts), BATCH_SIZE):
            vectors.extend(self._embed(texts[i:i + BATCH_SIZE], "RETRIEVAL_DOCUMENT", title))
        return vectors

    def embed_query(self, query: str) -> list[float]:
        """Embed a search query (RETRIEVAL_QUERY)."""
        return self._embed([query], "RETRIEVAL_QUERY")[0]

    def _embed(self, batch: list[str], task_type: str, title: str | None = None) -> list[list[float]]:
        config = types.EmbedContentConfig(
            task_type=task_type,
            output_dimensionality=DIMENSIONS,
            title=title if task_type == "RETRIEVAL_DOCUMENT" else None,
        )
        try:
            response = self._client.models.embed_content(model=MODEL, contents=batch, config=config)
        except errors.APIError as e:
            reason = redact(f"{e.code} {e.status}: {e.message}", self._api_key)
            raise EmbeddingError(f"embedding failed ({reason})") from None
        except httpx2.TransportError as e:
            raise EmbeddingError(f"embedding failed (network error: {type(e).__name__})") from None
        finally:
            self.requests += 1

        vectors = [e.values for e in (response.embeddings or [])]
        if len(vectors) != len(batch) or any(not v or len(v) != DIMENSIONS for v in vectors):
            raise EmbeddingError(
                f"embedding failed (expected {len(batch)} vectors of {DIMENSIONS} dims, got {len(vectors)})")
        return [normalize(v) for v in vectors]


def normalize(vector: list[float]) -> list[float]:
    """Scale to length 1; Gemini only normalizes the full 3072-dim output."""
    norm = math.sqrt(sum(x * x for x in vector))
    if norm == 0:
        raise EmbeddingError("embedding failed (model returned a zero vector)")
    return [x / norm for x in vector]
