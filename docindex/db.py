"""PostgreSQL + pgvector storage and search for document chunks."""

from dataclasses import dataclass

import psycopg
from pgvector import Vector
from pgvector.psycopg import register_vector
from psycopg import errors as pg_errors

from .chunking import Chunk
from .config import PROJECT_ROOT, redact
from .errors import DatabaseError

SCHEMA_FILE = PROJECT_ROOT / "sql" / "schema.sql"
RRF_K = 60              # standard Reciprocal Rank Fusion constant
HYBRID_CANDIDATES = 20  # results taken from each list before fusing
HNSW_EF_SEARCH = 40     # pgvector's default candidate list size

_VECTOR_SQL = """
WITH hits AS MATERIALIZED (
    SELECT id, filename, split_strategy, chunk_index, chunk_text, embedding <=> %(q)s AS distance
    FROM document_chunks
    WHERE %(strategy)s::text IS NULL OR split_strategy = %(strategy)s
    ORDER BY embedding <=> %(q)s
    LIMIT %(k)s
)
SELECT id, filename, split_strategy, chunk_index, chunk_text, 1 - distance AS score
FROM hits
ORDER BY distance
"""

_HYBRID_SQL = """
WITH vec AS (
    SELECT id, row_number() OVER (ORDER BY distance) AS rnk
    FROM (
        SELECT id, embedding <=> %(q)s AS distance
        FROM document_chunks
        WHERE %(strategy)s::text IS NULL OR split_strategy = %(strategy)s
        ORDER BY embedding <=> %(q)s
        LIMIT %(n)s
    ) v
),
kw AS (
    SELECT id, row_number() OVER (ORDER BY rank DESC) AS rnk
    FROM (
        SELECT id, ts_rank_cd(search_vector, query) AS rank
        FROM document_chunks, websearch_to_tsquery('english', %(text)s) AS query
        WHERE search_vector @@ query
          AND (%(strategy)s::text IS NULL OR split_strategy = %(strategy)s)
        ORDER BY rank DESC
        LIMIT %(n)s
    ) k
),
fused AS (
    SELECT id, sum(1.0 / (%(rrf_k)s + rnk)) AS score
    FROM (SELECT id, rnk FROM vec UNION ALL SELECT id, rnk FROM kw) ranked
    GROUP BY id
)
SELECT c.id, c.filename, c.split_strategy, c.chunk_index, c.chunk_text, f.score
FROM fused f JOIN document_chunks c ON c.id = f.id
ORDER BY f.score DESC, c.id
LIMIT %(k)s
"""


@dataclass(frozen=True)
class SearchResult:
    id: int
    filename: str
    strategy: str
    chunk_index: int
    text: str
    score: float


class ChunkStore:
    """Connection to the database; creates the schema on first use."""

    def __init__(self, url: str):
        self._url = url
        try:
            self.conn = psycopg.connect(url, connect_timeout=5, autocommit=True)
        except psycopg.Error as e:
            raise DatabaseError(
                f"cannot connect to PostgreSQL ({self._reason(e)}). "
                "Check POSTGRES_URL and that the server is running.") from None
        try:
            self._init_schema()
        except DatabaseError:
            self.conn.close()
            raise

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()

    def close(self) -> None:
        self.conn.close()

    def has_chunks(self, filename: str, strategy: str, content_hash: str) -> bool:
        """True if this exact content is already stored for the file and strategy."""
        row = self._run(
            "SELECT 1 FROM document_chunks "
            "WHERE filename = %s AND split_strategy = %s AND content_hash = %s LIMIT 1",
            (filename, strategy, content_hash)).fetchone()
        return row is not None

    def replace_chunks(self, filename: str, strategy: str, content_hash: str,
                       chunks: list[Chunk], vectors: list[list[float]]) -> int:
        """Replace the file's chunks for this strategy in one transaction."""
        rows = [(c.text, Vector(v), filename, strategy, c.index, content_hash)
                for c, v in zip(chunks, vectors, strict=True)]
        try:
            with self.conn.transaction():
                self.conn.execute(
                    "DELETE FROM document_chunks WHERE filename = %s AND split_strategy = %s",
                    (filename, strategy))
                with self.conn.cursor() as cur:
                    cur.executemany(
                        "INSERT INTO document_chunks "
                        "(chunk_text, embedding, filename, split_strategy, chunk_index, content_hash) "
                        "VALUES (%s, %s, %s, %s, %s, %s)", rows)
        except psycopg.Error as e:
            raise DatabaseError(f"could not store the chunks, nothing was changed ({self._reason(e)})") from None
        return len(rows)

    def count(self, strategy: str | None = None) -> int:
        return self._run(
            "SELECT count(*) FROM document_chunks WHERE %(s)s::text IS NULL OR split_strategy = %(s)s",
            {"s": strategy}).fetchone()[0]

    def search(self, query_vector: list[float], top_k: int, strategy: str | None = None) -> list[SearchResult]:
        """Nearest chunks by cosine similarity (score = 1 - cosine distance)."""
        params = {"q": Vector(query_vector), "k": top_k, "strategy": strategy}
        rows = self._query_vectors(_VECTOR_SQL, params, top_k, strategy)
        return [SearchResult(*row) for row in rows]

    def search_hybrid(self, query_vector: list[float], query_text: str, top_k: int,
                      strategy: str | None = None) -> list[SearchResult]:
        """Vector and full-text results merged with Reciprocal Rank Fusion."""
        n = max(HYBRID_CANDIDATES, top_k)
        params = {"q": Vector(query_vector), "text": query_text, "k": top_k, "strategy": strategy,
                  "n": n, "rrf_k": RRF_K}
        rows = self._query_vectors(_HYBRID_SQL, params, n, strategy)
        return [SearchResult(*row[:5], float(row[5])) for row in rows]

    def _query_vectors(self, sql: str, params: dict, limit: int, strategy: str | None) -> list[tuple]:
        """Run a query that reads `limit` rows from the HNSW index."""
        try:
            with self.conn.transaction():
                # the HNSW scan returns at most ef_search rows (default 40)
                self.conn.execute("SELECT set_config('hnsw.ef_search', %s, true)",
                                  (str(max(HNSW_EF_SEARCH, limit)),))
                if strategy and self._iterative_scan:
                    # without this a filter applied after the HNSW scan can return fewer than k rows
                    self.conn.execute("SELECT set_config('hnsw.iterative_scan', 'relaxed_order', true)")
                return self.conn.execute(sql, params).fetchall()
        except psycopg.Error as e:
            raise DatabaseError(f"search failed ({self._reason(e)})") from None

    def _init_schema(self) -> None:
        try:
            self.conn.execute(SCHEMA_FILE.read_text())
        except (pg_errors.FeatureNotSupported, pg_errors.UndefinedFile):
            raise DatabaseError("the pgvector extension is not installed on this PostgreSQL server") from None
        except pg_errors.InsufficientPrivilege:
            raise DatabaseError("pgvector is not enabled in this database and this user cannot "
                                "run CREATE EXTENSION vector") from None
        except psycopg.Error as e:
            raise DatabaseError(f"could not create the schema ({self._reason(e)})") from None
        register_vector(self.conn)
        version = self.conn.execute("SELECT extversion FROM pg_extension WHERE extname = 'vector'").fetchone()[0]
        self._iterative_scan = tuple(int(p) for p in version.split(".")[:2]) >= (0, 8)

    def _run(self, sql: str, params):
        try:
            return self.conn.execute(sql, params)
        except psycopg.Error as e:
            raise DatabaseError(f"database query failed ({self._reason(e)})") from None

    def _reason(self, e: Exception) -> str:
        first_line = str(e).strip().splitlines()[0] if str(e).strip() else type(e).__name__
        return redact(first_line, self._url)
