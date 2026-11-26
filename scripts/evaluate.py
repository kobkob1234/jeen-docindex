"""Retrieval quality per strategy and search mode: hit@1, hit@5 and MRR on labeled queries.

Index the sample documents with all three strategies first, then:
    python scripts/evaluate.py
A result counts as relevant when its chunk contains the query's "expect" phrase.
"""

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from docindex.chunking import STRATEGIES  # noqa: E402
from docindex.config import load_settings  # noqa: E402
from docindex.db import ChunkStore  # noqa: E402
from docindex.embeddings import Embedder  # noqa: E402
from docindex.errors import DocIndexError  # noqa: E402


def first_hit(results, expect: str) -> int | None:
    for rank, r in enumerate(results, 1):
        if expect.lower() in r.text.lower():
            return rank
    return None


def evaluate(store, embedder, queries, top_k):
    labeled = [q for q in queries if q["expect"]]
    unrelated = [q for q in queries if not q["expect"]]
    vectors = {q["query"]: embedder.embed_query(q["query"]) for q in queries}

    rows, misses = [], []
    for strategy in STRATEGIES:
        if store.count(strategy) == 0:
            continue
        for mode in ("vector", "hybrid"):
            ranks = []
            for q in labeled:
                if mode == "vector":
                    results = store.search(vectors[q["query"]], top_k, strategy)
                else:
                    results = store.search_hybrid(vectors[q["query"]], q["query"], top_k, strategy)
                rank = first_hit(results, q["expect"])
                ranks.append(rank)
                if rank is None:
                    misses.append(f"{strategy}/{mode}: {q['query']!r}")
            n = len(ranks)
            rows.append((strategy, mode,
                         sum(r == 1 for r in ranks) / n,
                         sum(r is not None for r in ranks) / n,
                         sum(1 / r for r in ranks if r) / n))

    # top-1 cosine score of related vs unrelated queries: why there is no fixed relevance cutoff
    def top_score(q):
        return store.search(vectors[q["query"]], 1)[0].score
    related = [top_score(q) for q in labeled]
    unrelated_scores = [(q["query"], top_score(q)) for q in unrelated]
    return rows, misses, related, unrelated_scores


def main() -> int:
    parser = argparse.ArgumentParser(description="Evaluate retrieval quality on labeled queries.")
    parser.add_argument("--queries", type=Path, default=Path(__file__).resolve().parent / "eval_queries.json")
    parser.add_argument("--top-k", type=int, default=5)
    args = parser.parse_args()
    queries = json.loads(args.queries.read_text())

    try:
        settings = load_settings()
        with ChunkStore(settings.postgres_url) as store:
            if store.count() == 0:
                print("The table is empty; index the sample documents first.")
                return 1
            rows, misses, related, unrelated = evaluate(store, Embedder(settings.gemini_api_key), queries, args.top_k)
    except DocIndexError as e:
        print(f"Error: {e}", file=sys.stderr)
        return e.exit_code

    n = sum(1 for q in queries if q["expect"])
    print(f"{n} labeled queries, top-{args.top_k}\n")
    print(f"| strategy | mode | hit@1 | hit@{args.top_k} | MRR |")
    print("|---|---|---|---|---|")
    for strategy, mode, hit1, hitk, mrr in rows:
        print(f"| {strategy} | {mode} | {hit1:.2f} | {hitk:.2f} | {mrr:.2f} |")
    if misses:
        print("\nMissed (not in top-k): " + "; ".join(misses))
    print(f"\nTop-1 cosine score, related queries: min {min(related):.3f}, max {max(related):.3f}")
    for query, score in unrelated:
        print(f"Top-1 cosine score, unrelated query {query!r}: {score:.3f}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
