"""Semantic search over indexed chunks.

    python search.py --query "login issue"
"""

import argparse
import sys
import textwrap

from docindex.chunking import STRATEGIES
from docindex.config import load_settings
from docindex.db import ChunkStore, SearchResult
from docindex.embeddings import Embedder
from docindex.errors import DocIndexError

SNIPPET_CHARS = 300


def parse_args(argv=None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Semantic search over indexed documents.")
    parser.add_argument("--query", required=True, help="what to search for")
    parser.add_argument("--top-k", type=int, default=5, help="number of results (default: 5)")
    parser.add_argument("--strategy", choices=STRATEGIES + ("all",), default="paragraph",
                        help="search chunks made by this strategy, or all of them (default: paragraph)")
    parser.add_argument("--mode", choices=("vector", "hybrid"), default="vector",
                        help="vector: cosine similarity (default); hybrid: vector + full-text, fused with RRF")
    args = parser.parse_args(argv)
    args.query = args.query.strip()
    if not args.query:
        parser.error("--query must not be empty")
    if not 1 <= args.top_k <= 50:
        parser.error("--top-k must be between 1 and 50")
    return args


def run_search(args: argparse.Namespace) -> tuple[list[SearchResult], str | None]:
    """Returns the results, or no results and the reason."""
    settings = load_settings()
    # one strategy by default: the same passage indexed three ways would fill the results three times
    strategy = None if args.strategy == "all" else args.strategy
    with ChunkStore(settings.postgres_url) as store:
        # an empty table needs no embedding call
        if store.count(strategy) == 0:
            if strategy and store.count():
                return [], (f"no chunks were indexed with --strategy {strategy} "
                            "(use --strategy all to search every strategy)")
            return [], "the table is empty; index a document first with index_documents.py"
        query_vector = Embedder(settings.gemini_api_key).embed_query(args.query)
        if args.mode == "hybrid":
            results = store.search_hybrid(query_vector, args.query, args.top_k, strategy)
        else:
            results = store.search(query_vector, args.top_k, strategy)
    return results, None if results else "nothing matched"


def format_results(query: str, mode: str, results: list[SearchResult]) -> str:
    score_name = "cosine similarity" if mode == "vector" else "RRF score"
    noun = "result" if len(results) == 1 else "results"
    lines = [f'Top {len(results)} {noun} for "{query}" ({score_name}):', ""]
    for rank, r in enumerate(results, 1):
        snippet = " ".join(r.text.split())
        if len(snippet) > SNIPPET_CHARS:
            snippet = snippet[:SNIPPET_CHARS].rsplit(" ", 1)[0] + " ..."
        lines.append(f"{rank}. score {r.score:.4f} | {r.filename} | {r.strategy} | chunk {r.chunk_index} | id {r.id}")
        lines.append(textwrap.indent(textwrap.fill(snippet, 100, break_on_hyphens=False), "   "))
        lines.append("")
    return "\n".join(lines).rstrip()


def main(argv=None) -> int:
    args = parse_args(argv)
    try:
        results, reason = run_search(args)
    except DocIndexError as e:
        print(f"Error: {e}", file=sys.stderr)
        return e.exit_code
    if not results:
        print(f'No results for "{args.query}": {reason}.')
        return 0
    print(format_results(args.query, args.mode, results))
    return 0


if __name__ == "__main__":
    sys.exit(main())
