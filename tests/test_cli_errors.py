"""Each error case from the assignment, end to end through the CLIs."""

from pathlib import Path

import pytest

import index_documents
import search
from docindex.config import Settings
from docindex.db import SearchResult
from docindex.errors import DatabaseError, EmbeddingError

DOCS = Path(__file__).resolve().parent.parent / "docs"
SECRET_PW = "s3cret-pw"
FAKE_SETTINGS = Settings("AIzaSyFAKE-test-key-0123456789abcdef", f"postgresql://user:{SECRET_PW}@127.0.0.1:1/db")


class FakeStore:
    instances = []

    def __init__(self, url, rows=10, unchanged=False):
        self.rows, self.unchanged, self.stored = rows, unchanged, None
        FakeStore.instances.append(self)

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        pass

    def has_chunks(self, *args):
        return self.unchanged

    def replace_chunks(self, filename, strategy, digest, chunks, vectors):
        self.stored = (filename, strategy, len(chunks), len(vectors))
        return len(chunks)

    def count(self, strategy=None):
        return self.rows if strategy in (None, "paragraph") else 0

    def search(self, vector, top_k, strategy=None):
        return [SearchResult(1, "example.pdf", "paragraph", 0, "1. Login issues\n\nIf you cannot sign in ...", 0.81)]

    search_hybrid = None


class FakeEmbedder:
    fail = False
    created = 0

    def __init__(self, api_key):
        FakeEmbedder.created += 1
        self.requests = 0

    def embed_documents(self, texts, title=None):
        if FakeEmbedder.fail:
            raise EmbeddingError("embedding failed (429 RESOURCE_EXHAUSTED: quota)")
        self.requests = 1
        return [[0.1] * 768 for _ in texts]

    def embed_query(self, query):
        if FakeEmbedder.fail:
            raise EmbeddingError("embedding failed (503 UNAVAILABLE: overloaded)")
        return [0.1] * 768


@pytest.fixture
def fakes(monkeypatch):
    FakeStore.instances.clear()
    FakeEmbedder.fail, FakeEmbedder.created = False, 0
    for module in (index_documents, search):
        monkeypatch.setattr(module, "load_settings", lambda: FAKE_SETTINGS)
        monkeypatch.setattr(module, "ChunkStore", FakeStore)
        monkeypatch.setattr(module, "Embedder", FakeEmbedder)


def run_index(capsys, *args):
    code = index_documents.main(list(args))
    out = capsys.readouterr()
    assert SECRET_PW not in out.err + out.out and FAKE_SETTINGS.gemini_api_key not in out.err + out.out
    return code, out


# indexing

def test_index_success(fakes, capsys):
    code, out = run_index(capsys, "--file", str(DOCS / "example.pdf"), "--strategy", "paragraph")
    assert code == 0 and out.out.startswith("Indexed example.pdf:")
    filename, strategy, n_chunks, n_vectors = FakeStore.instances[0].stored
    assert (filename, strategy) == ("example.pdf", "paragraph") and n_chunks == n_vectors > 0


def test_missing_file(fakes, capsys):
    code, out = run_index(capsys, "--file", "docs/nope.pdf")
    assert code == 3 and "file not found" in out.err


def test_unsupported_file_type(fakes, capsys, tmp_path):
    path = tmp_path / "notes.txt"
    path.write_text("hello")
    code, out = run_index(capsys, "--file", str(path))
    assert code == 4 and "unsupported file type '.txt'" in out.err


def test_document_with_no_text(fakes, capsys):
    code, out = run_index(capsys, "--file", str(DOCS / "scanned_no_text.pdf"))
    assert code == 5 and "no extractable text" in out.err


def test_embedding_failure_stores_nothing(fakes, capsys):
    FakeEmbedder.fail = True
    code, out = run_index(capsys, "--file", str(DOCS / "example.pdf"))
    assert code == 6 and "embedding failed" in out.err
    assert FakeStore.instances[0].stored is None


def test_database_connection_failure_hides_the_password(capsys, monkeypatch):
    # real ChunkStore against a closed port
    monkeypatch.setattr(index_documents, "load_settings", lambda: FAKE_SETTINGS)
    code, out = run_index(capsys, "--file", str(DOCS / "example.pdf"))
    assert code == 7 and "cannot connect to PostgreSQL" in out.err


def test_unchanged_file_is_skipped_without_embedding(fakes, capsys, monkeypatch):
    monkeypatch.setattr(index_documents, "ChunkStore", lambda url: FakeStore(url, unchanged=True))
    code, out = run_index(capsys, "--file", str(DOCS / "example.pdf"))
    assert code == 0 and "skipped" in out.out and FakeEmbedder.created == 0


def test_missing_env_variable(capsys, monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("GEMINI_API_KEY", "")
    monkeypatch.setenv("POSTGRES_URL", "")
    code, out = run_index(capsys, "--file", str(DOCS / "example.pdf"))
    assert code == 1 and "GEMINI_API_KEY is not set" in out.err


def test_overlap_must_be_smaller_than_chunk_size(capsys):
    with pytest.raises(SystemExit) as info:
        index_documents.main(["--file", "x.pdf", "--strategy", "fixed", "--chunk-size", "200", "--overlap", "200"])
    assert info.value.code == 2


def test_overlap_is_ignored_outside_fixed(fakes, capsys):
    code, out = run_index(capsys, "--file", str(DOCS / "example.pdf"), "--strategy", "paragraph",
                          "--chunk-size", "150")
    assert code == 0 and out.out.startswith("Indexed example.pdf:")


# search

def test_search_prints_results(fakes, capsys):
    assert search.main(["--query", "login issue"]) == 0
    out = capsys.readouterr().out
    assert 'Top 1 result for "login issue" (cosine similarity)' in out
    assert "1. score 0.8100 | example.pdf | paragraph | chunk 0 | id 1" in out


def test_search_on_empty_table_needs_no_embedding(fakes, capsys, monkeypatch):
    monkeypatch.setattr(search, "ChunkStore", lambda url: FakeStore(url, rows=0))
    assert search.main(["--query", "login issue"]) == 0
    assert "the table is empty" in capsys.readouterr().out and FakeEmbedder.created == 0


def test_search_strategy_with_no_chunks(fakes, capsys):
    assert search.main(["--query", "login issue", "--strategy", "sentence"]) == 0
    assert "no chunks were indexed with --strategy sentence" in capsys.readouterr().out


def test_search_with_no_matches(fakes, capsys, monkeypatch):
    monkeypatch.setattr(FakeStore, "search", lambda self, *a, **k: [])
    assert search.main(["--query", "login issue"]) == 0
    assert 'No results for "login issue"' in capsys.readouterr().out


def test_search_embedding_failure(fakes, capsys):
    FakeEmbedder.fail = True
    assert search.main(["--query", "login issue"]) == 6
    assert "embedding failed" in capsys.readouterr().err


def test_search_database_failure(capsys, monkeypatch):
    monkeypatch.setattr(search, "load_settings", lambda: FAKE_SETTINGS)
    assert search.main(["--query", "login issue"]) == 7
    err = capsys.readouterr().err
    assert "cannot connect to PostgreSQL" in err and SECRET_PW not in err


def test_empty_query_is_rejected(capsys):
    with pytest.raises(SystemExit) as info:
        search.main(["--query", "   "])
    assert info.value.code == 2


def test_search_defaults_to_paragraph_and_all_searches_everything(fakes, capsys, monkeypatch):
    seen = []
    monkeypatch.setattr(FakeStore, "search", lambda self, v, k, strategy=None: seen.append(strategy) or [])
    search.main(["--query", "login issue"])
    search.main(["--query", "login issue", "--strategy", "all"])
    assert seen == ["paragraph", None]
