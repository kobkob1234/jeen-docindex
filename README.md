# Document Indexing & Semantic Search

Indexes PDF and DOCX files into PostgreSQL with pgvector and searches them by meaning: clean text, three chunking
strategies, Gemini `gemini-embedding-001` embeddings, cosine similarity search.

```
index_documents.py:  PDF/DOCX -> clean text -> chunks -> Gemini embeddings -> PostgreSQL (pgvector)
search.py:           query -> Gemini embedding -> nearest chunks -> printed with scores
```

Part 2, the multi-agent support flow in Langflow, is in [`part2/`](part2/README.md).

## Setup

Python 3.10+ and PostgreSQL with [pgvector](https://github.com/pgvector/pgvector).

```bash
git clone https://github.com/kobkob1234/jeen-docindex.git && cd jeen-docindex
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
docker compose up -d          # PostgreSQL + pgvector (or use your own server)
cp .env.example .env          # then fill in GEMINI_API_KEY
```

| Variable | Description |
|---|---|
| `GEMINI_API_KEY` | Gemini API key ([get one](https://aistudio.google.com/apikey)) |
| `POSTGRES_URL` | e.g. `postgresql://postgres:postgres@localhost:5432/docindex` (matches `docker-compose.yml`) |

The table and indexes are created on the first run (`sql/schema.sql`). Keys and connection details are never printed.

## Usage

```bash
python index_documents.py --file ./docs/example.pdf --strategy paragraph
python search.py --query "login issue" --top-k 3
```

- `index_documents.py`: `--strategy fixed|sentence|paragraph` (default `paragraph`), `--chunk-size` (1200
  characters, about 300 tokens), `--overlap` (180, `fixed` only), `--force`. An unchanged file is skipped.
- `search.py`: `--top-k` (5), `--strategy` (`paragraph`, or `all`), `--mode vector|hybrid` (`vector`).

## Example run

The sample documents in `docs/` come from `scripts/generate_sample_docs.py`.

```
$ python index_documents.py --file ./docs/example.pdf --strategy paragraph
Indexed example.pdf: 11 chunks (paragraph, avg 349 chars), 1 embedding request(s), 1.1s
$ python index_documents.py --file ./docs/example.pdf --strategy paragraph
example.pdf (paragraph) is already indexed and unchanged; skipped. Use --force to re-index.

$ python search.py --query "login issue" --top-k 2
Top 2 results for "login issue" (cosine similarity):

1. score 0.6914 | example.pdf | paragraph | chunk 2 | id 26254
   Error ERR-401 (invalid session token) means your session has expired or was opened in another
   browser. Clear the cookies for clouddesk.example.com, close all CloudDesk tabs and sign in again. If
   your company uses single sign-on (SSO), sign in from your company portal instead of the CloudDesk
   page.

2. score 0.6783 | example.pdf | paragraph | chunk 0 | id 26252
   CloudDesk Customer Support Guide 1. Login issues If you cannot sign in to CloudDesk, first check
   that Caps Lock is off and that you are using the email address your account was created with. Most
   sign-in problems come from a mistyped email or a saved password that is out of date in the browser.

$ python search.py --query "איך מאפסים סיסמה" --top-k 1
Top 1 result for "איך מאפסים סיסמה" (cosine similarity):

1. score 0.7485 | hebrew_sample.docx | paragraph | chunk 1 | id 26246
   איפוס סיסמה לחץ על "שכחתי סיסמה" בדף הכניסה והזן את כתובת הדוא"ל של החשבון. הקישור לאיפוס תקף ל-30
   דקות.
```

Stored rows:

```
$ psql "$POSTGRES_URL" -c "SELECT id, split_strategy, chunk_index, left(regexp_replace(chunk_text, '\s+', ' ', 'g'), 40) AS chunk_text, vector_dims(embedding) AS dims FROM document_chunks WHERE filename = 'example.pdf' AND split_strategy = 'paragraph' ORDER BY chunk_index LIMIT 2;"
  id   | split_strategy | chunk_index |                chunk_text                | dims 
-------+----------------+-------------+------------------------------------------+------
 26252 | paragraph      |           0 | CloudDesk Customer Support Guide 1. Logi |  768
 26253 | paragraph      |           1 | After five failed sign-in attempts the a |  768
(2 rows)
```

## How it works

- **Extraction** (`docindex/extract.py`): file type checked by extension and content; PDF lines rejoined into
  paragraphs; DOCX tables read row by row; Unicode normalised, control characters and page numbers removed.
- **Chunking** (`docindex/chunking.py`):
  - `fixed`: character windows with 15% overlap, cut at whitespace.
  - `sentence`: whole sentences packed up to the chunk size.
  - `paragraph`: one paragraph per chunk, with its heading; short ones merged, long ones split by sentence.
  - About 300 tokens holds one support answer without mixing in the next topic.
- **Embeddings** (`docindex/embeddings.py`): 768 dimensions, L2-normalised, `RETRIEVAL_DOCUMENT` / `RETRIEVAL_QUERY`
  task types, the section heading prepended to the embedded text, batches of 100 with retries on 429 and 5xx.
- **Storage** (`sql/schema.sql`): `id`, `chunk_text`, `embedding vector(768)` (HNSW, cosine), `filename`,
  `split_strategy`, `chunk_index`, `content_hash`, `created_at`. A file's chunks are replaced in one transaction.
- **Search** (`docindex/db.py`): one SQL query ordered by `embedding <=> query`, so ranking runs in PostgreSQL.
  `--mode hybrid` adds full-text search and merges both lists with Reciprocal Rank Fusion, for exact strings such
  as error codes.

**Evaluation** (`scripts/evaluate.py`, 13 labelled queries): hybrid search hit@5 1.00, vector 0.92 (it misses
only an invoice number). The three strategies score about the same on a corpus this small.

## Error handling

Each error prints one line and exits with its own code:

| Case | Exit |
|---|---|
| Missing `.env` variable | 1 |
| Invalid arguments | 2 |
| Missing or unreadable file | 3 |
| Unsupported, corrupt or password-protected file | 4 |
| Document with no text (e.g. a scanned PDF) | 5 |
| Embedding failure | 6 |
| Database connection failure | 7 |
| Empty search results | 0, with a message |

## Tests

```bash
pip install -r requirements-dev.txt && pytest
```

Unit tests need no network; `tests/test_db.py` uses `POSTGRES_URL` and is skipped when it is unreachable.

## Limitations

No OCR. Hebrew PDFs can extract in visual order (use DOCX). Files are identified by name.
