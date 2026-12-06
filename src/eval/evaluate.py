"""Evaluación comparativa: BM25 vs vector vs híbrido vs híbrido+semantic ranker.
golden_set.jsonl: {"query": "...", "relevant_sources": ["manual_api_x"]}   (nombre de archivo sin extensión)
Uso: python -m src.eval.evaluate data/golden_set.jsonl --k 5
"""
import argparse
import json
import time

from azure.search.documents.models import VectorizedQuery
from src.common.clients import search_client
from src.common.embeddings import embed_one

MODES = ["bm25", "vector", "hybrid", "hybrid+semantic"]


def run(mode: str, q: str, k: int) -> list[str]:
    kw = dict(select=["title"], top=k)
    vec = embed_one(q) if mode != "bm25" else None
    vq = [VectorizedQuery(vector=vec, k_nearest_neighbors=50, fields="content_vector")] if vec else None
    sc = search_client()
    if mode == "bm25":
        res = sc.search(q, **kw)
    elif mode == "vector":
        res = sc.search(None, vector_queries=vq, **kw)
    elif mode == "hybrid":
        res = sc.search(q, vector_queries=vq, **kw)
    else:
        res = sc.search(q, vector_queries=vq, query_type="semantic", semantic_configuration_name="sem-cfg", **kw)
    return [r["title"] for r in res]


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("golden")
    ap.add_argument("--k", type=int, default=5)
    a = ap.parse_args()
    gold = [json.loads(l) for l in open(a.golden, encoding="utf-8") if l.strip()]
    print(f"{'modo':<18}{'Recall@K':>10}{'Prec@K':>10}{'MRR':>8}{'ms/q':>8}")
    for m in MODES:
        rec = prec = mrr = 0.0
        t0 = time.perf_counter()
        for g in gold:
            rel = set(g["relevant_sources"])
            got = run(m, g["query"], a.k)
            hits = [i for i, t in enumerate(got) if t in rel]
            rec += len(set(got) & rel) / len(rel)
            prec += len([t for t in got if t in rel]) / a.k
            mrr += 1 / (hits[0] + 1) if hits else 0
        n = len(gold)
        ms = (time.perf_counter() - t0) * 1000 / n
        print(f"{m:<18}{rec/n:>10.3f}{prec/n:>10.3f}{mrr/n:>8.3f}{ms:>8.0f}")


if __name__ == "__main__":
    main()
