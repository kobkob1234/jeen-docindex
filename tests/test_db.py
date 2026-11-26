"""Integration tests against the PostgreSQL in POSTGRES_URL. Skipped when it is not reachable."""

import os
import random

import pytest
from dotenv import dotenv_values

from docindex.chunking import Chunk
from docindex.config import PROJECT_ROOT
from docindex.db import ChunkStore
from docindex.embeddings import DIMENSIONS, normalize
from docindex.errors import DatabaseError

pytestmark = pytest.mark.integration
PREFIX = "__test__"


@pytest.fixture
def store():
    url = os.environ.get("POSTGRES_URL") or dotenv_values(PROJECT_ROOT / ".env").get("POSTGRES_URL")
    if not url:
        pytest.skip("POSTGRES_URL is not set")
    try:
        s = ChunkStore(url)
    except DatabaseError:
        pytest.skip("PostgreSQL is not reachable")
    yield s
    s.conn.execute("DELETE FROM document_chunks WHERE filename LIKE %s", (PREFIX + "%",))
    s.close()


def unit(i):
    v = [0.0] * DIMENSIONS
    v[i] = 1.0
    return v


def chunks(*texts):
    return [Chunk(index=i, text=t, heading=None) for i, t in enumerate(texts)]


def rows(store, filename):
    return store.conn.execute("SELECT count(*) FROM document_chunks WHERE filename = %s", (filename,)).fetchone()[0]


def test_reindex_replaces_instead_of_duplicating(store):
    name = PREFIX + "a.pdf"
    store.replace_chunks(name, "fixed", "h1" * 32, chunks("one", "two"), [unit(0), unit(1)])
    store.replace_chunks(name, "fixed", "h2" * 32, chunks("one", "two", "three"), [unit(0), unit(1), unit(2)])
    assert rows(store, name) == 3
    assert store.has_chunks(name, "fixed", "h2" * 32) and not store.has_chunks(name, "fixed", "h1" * 32)


def test_failed_write_leaves_previous_rows(store):
    name = PREFIX + "b.pdf"
    store.replace_chunks(name, "fixed", "h1" * 32, chunks("one", "two"), [unit(0), unit(1)])
    with pytest.raises(DatabaseError, match="nothing was changed"):
        store.replace_chunks(name, "fixed", "h2" * 32, chunks("one", "bad"), [unit(0), [1.0] * 10])
    assert rows(store, name) == 2 and store.has_chunks(name, "fixed", "h1" * 32)


def test_vector_search_ranks_by_cosine_similarity(store):
    name = PREFIX + "c.pdf"
    store.replace_chunks(name, "paragraph", "h" * 64, chunks("zero", "one", "two"), [unit(0), unit(1), unit(2)])
    query = normalize([0.1, 1.0, 0.3] + [0.0] * (DIMENSIONS - 3))
    results = [r for r in store.search(query, 50, "paragraph") if r.filename == name]
    assert [r.text for r in results] == ["one", "two", "zero"]
    assert results[0].score == pytest.approx(1.0 / (1.0 + 0.01 + 0.09) ** 0.5)


def test_strategy_filter(store):
    name = PREFIX + "d.pdf"
    store.replace_chunks(name, "fixed", "h" * 64, chunks("fixed text"), [unit(0)])
    store.replace_chunks(name, "sentence", "h" * 64, chunks("sentence text"), [unit(0)])
    assert {r.strategy for r in store.search(unit(0), 20, "sentence")} == {"sentence"}


def test_hybrid_search_finds_an_exact_code(store):
    name = PREFIX + "e.pdf"
    texts = ["Error ERR-401 means the session expired.", "Billing questions.", "Password reset steps."]
    store.replace_chunks(name, "paragraph", "h" * 64, chunks(*texts), [unit(5), unit(6), unit(7)])
    # the query vector points away from the ERR-401 chunk; only the keyword side can find it
    results = store.search_hybrid(unit(7), "ERR-401", 3, "paragraph")
    assert texts[0] in [r.text for r in results]


def test_filtered_search_uses_hnsw_and_still_returns_k(store):
    name = PREFIX + "bulk.pdf"
    rng = random.Random(0)
    vectors = [normalize([rng.gauss(0, 1) for _ in range(DIMENSIONS)]) for _ in range(3000)]
    store.replace_chunks(name, "fixed", "h" * 64, chunks(*[f"row {i}" for i in range(3000)]), vectors)
    store.replace_chunks(PREFIX + "few.pdf", "sentence", "h" * 64, chunks("a", "b", "c", "d", "e"), vectors[:5])
    store.conn.execute("ANALYZE document_chunks")
    plan = "\n".join(r[0] for r in store.conn.execute(
        "EXPLAIN SELECT id FROM document_chunks ORDER BY embedding <=> %s::vector LIMIT 5",
        (str(vectors[0]),)).fetchall())
    assert "document_chunks_embedding_idx" in plan
    # 5 sentence rows among 3000 fixed ones: post-filtering alone would return fewer than 5
    assert len(store.search(vectors[100], 5, "sentence")) == 5
    # more than hnsw.ef_search (40) rows, with and without a filter, in both modes
    assert len(store.search(vectors[100], 50)) == 50
    assert len(store.search_hybrid(vectors[100], "nothing like this", 5, "sentence")) == 5
