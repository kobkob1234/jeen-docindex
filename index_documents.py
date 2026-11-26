"""Index a PDF or DOCX file into PostgreSQL (pgvector) for semantic search.

    python index_documents.py --file ./docs/example.pdf --strategy paragraph
"""

import argparse
import hashlib
import sys
import time
from pathlib import Path

from docindex.chunking import DEFAULT_CHUNK_SIZE, DEFAULT_OVERLAP, STRATEGIES, split_text
from docindex.config import load_settings
from docindex.db import ChunkStore
from docindex.embeddings import DIMENSIONS, MODEL, Embedder
from docindex.errors import DocIndexError, NoTextError
from docindex.extract import load_document


def parse_args(argv=None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Index a PDF or DOCX file for semantic search.")
    parser.add_argument("--file", required=True, type=Path, help="path to a .pdf or .docx file")
    parser.add_argument("--strategy", choices=STRATEGIES, default="paragraph",
                        help="how to split the text (default: paragraph)")
    parser.add_argument("--chunk-size", type=int, default=DEFAULT_CHUNK_SIZE,
                        help=f"chunk size in characters (default: {DEFAULT_CHUNK_SIZE}, ~300 tokens); "
                             "a maximum for fixed and sentence, paragraph keeps a paragraph whole up to 2x")
    parser.add_argument("--overlap", type=int, default=DEFAULT_OVERLAP,
                        help=f"overlap in characters for --strategy fixed (default: {DEFAULT_OVERLAP})")
    parser.add_argument("--force", action="store_true", help="re-embed even if the content is unchanged")
    args = parser.parse_args(argv)
    if args.chunk_size < 100:
        parser.error("--chunk-size must be at least 100")
    if args.strategy != "fixed":
        args.overlap = 0   # only fixed-size windows overlap
    elif not 0 <= args.overlap < args.chunk_size:
        parser.error("--overlap must be >= 0 and smaller than --chunk-size")
    return args


def content_hash(title: str, embed_texts: list[str]) -> str:
    """Hash of exactly what gets embedded, so any change in file, settings or model re-indexes."""
    h = hashlib.sha256(f"{MODEL}:{DIMENSIONS}:{title}".encode())
    for text in embed_texts:
        h.update(b"\x1e" + text.encode())
    return h.hexdigest()


def index_file(args: argparse.Namespace) -> str:
    started = time.perf_counter()
    document = load_document(args.file)
    chunks = split_text(document.text, args.strategy, args.chunk_size, args.overlap)
    if not chunks:
        raise NoTextError(f"no extractable text in {args.file.name}")

    settings = load_settings()
    filename = args.file.name
    texts = [c.embed_text for c in chunks]
    digest = content_hash(document.title, texts)

    # connect before embedding: a database that is down costs no API calls
    with ChunkStore(settings.postgres_url) as store:
        if not args.force and store.has_chunks(filename, args.strategy, digest):
            return f"{filename} ({args.strategy}) is already indexed and unchanged; skipped. Use --force to re-index."
        embedder = Embedder(settings.gemini_api_key)
        vectors = embedder.embed_documents(texts, title=document.title)
        stored = store.replace_chunks(filename, args.strategy, digest, chunks, vectors)

    avg = sum(len(c.text) for c in chunks) // len(chunks)
    return (f"Indexed {filename}: {stored} chunk{'s' if stored != 1 else ''} ({args.strategy}, avg {avg} chars), "
            f"{embedder.requests} embedding request(s), {time.perf_counter() - started:.1f}s")


def main(argv=None) -> int:
    args = parse_args(argv)
    try:
        print(index_file(args))
    except DocIndexError as e:
        print(f"Error: {e}", file=sys.stderr)
        return e.exit_code
    return 0


if __name__ == "__main__":
    sys.exit(main())
