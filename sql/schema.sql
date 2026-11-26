-- Run automatically by index_documents.py / search.py; safe to run more than once.
CREATE EXTENSION IF NOT EXISTS vector;

CREATE TABLE IF NOT EXISTS document_chunks (
    id BIGSERIAL PRIMARY KEY,
    chunk_text TEXT NOT NULL,
    embedding vector(768) NOT NULL,
    filename TEXT NOT NULL,
    split_strategy TEXT NOT NULL CHECK (split_strategy IN ('fixed', 'sentence', 'paragraph')),
    chunk_index INTEGER NOT NULL,
    content_hash CHAR(64) NOT NULL,
    -- keyword index for --mode hybrid
    search_vector tsvector GENERATED ALWAYS AS (to_tsvector('english', chunk_text)) STORED,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- cosine distance (<=>) needs the vector_cosine_ops operator class to use the index
CREATE INDEX IF NOT EXISTS document_chunks_embedding_idx
    ON document_chunks USING hnsw (embedding vector_cosine_ops);
CREATE INDEX IF NOT EXISTS document_chunks_search_idx
    ON document_chunks USING gin (search_vector);
CREATE INDEX IF NOT EXISTS document_chunks_file_idx
    ON document_chunks (filename, split_strategy);
