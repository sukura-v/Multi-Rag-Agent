# -*- coding: utf-8 -*-
"""检索评估：三种检索方法 × Hit@K / Recall@K / MRR。

固定题集（seed=42），逐题结果存 outputs/retrieval_eval_top{k}.csv，
汇总存 outputs/retrieval_eval_summary.json。

用法：
    python experiments/run_retrieval_eval.py --methods BM25 TFIDF VECTOR --top-k 5 --n 100
"""

import argparse
import csv
import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from experiments.eval_core import (  # noqa: E402
    DEFAULT_EVAL_N, OUTPUT_DIR, chunk_hit, compute_retrieval_metrics,
    evidence_urls, group_by_type, load_queries, sample_subset,
)
from retriever import Retriever, VALID_METHODS  # noqa: E402


def evaluate_method(retriever, questions, method, top_k):
    rows = []
    t0 = time.time()
    for i, item in enumerate(questions):
        results = retriever.search(item["query"], top_k=top_k, method=method)
        # 同一文档可能被切成多块，按 doc_id 去重，只保留最优（最小）命中排名，
        # 否则 recall@k 会把同一文档的多个块重复计数而虚增。
        hit_ranks = []
        seen_docs = set()
        for r in results:
            if chunk_hit(r, item) and r["doc_id"] not in seen_docs:
                seen_docs.add(r["doc_id"])
                hit_ranks.append(r["rank"])
        num_ev = max(len(evidence_urls(item)), 1)
        metrics = compute_retrieval_metrics(hit_ranks, num_ev, top_k)
        rows.append({
            "query": item["query"],
            "question_type": item.get("question_type", ""),
            "answer": item.get("answer", ""),
            "num_evidence": num_ev,
            "hit_ranks": ";".join(map(str, hit_ranks)) or "-",
            "hit@k": metrics["hit"],
            "recall@k": round(metrics["recall"], 4),
            "mrr": round(metrics["mrr"], 4),
            "top1_title": results[0]["title"] if results else "",
        })
        if (i + 1) % 20 == 0:
            print(f"  [{method}] {i + 1}/{len(questions)}")
    elapsed = time.time() - t0

    n = len(rows)
    summary = {
        "method": method,
        "top_k": top_k,
        "num_questions": n,
        f"hit@{top_k}": round(sum(r["hit@k"] for r in rows) / n, 4),
        f"recall@{top_k}": round(sum(r["recall@k"] for r in rows) / n, 4),
        "mrr": round(sum(r["mrr"] for r in rows) / n, 4),
        "avg_latency_sec": round(elapsed / n, 4),
        "total_latency_sec": round(elapsed, 2),
        "per_type": group_by_type(rows, ["hit@k", "recall@k", "mrr"]),
    }
    return rows, summary


def save_results(rows, summary):
    OUTPUT_DIR.mkdir(exist_ok=True)
    csv_path = OUTPUT_DIR / f"retrieval_eval_top{summary['top_k']}.csv"
    with open(csv_path, "w", newline="", encoding="utf-8-sig") as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
        writer.writeheader()
        writer.writerows(rows)

    summary_path = OUTPUT_DIR / "retrieval_eval_summary.json"
    summaries = []
    if summary_path.exists():
        try:
            summaries = json.loads(summary_path.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            summaries = []
    summaries = [s for s in summaries
                 if not (s["method"] == summary["method"] and s["top_k"] == summary["top_k"])]
    summaries.append(summary)
    summary_path.write_text(json.dumps(summaries, ensure_ascii=False, indent=2),
                            encoding="utf-8")
    return csv_path, summary_path


def run_eval(method="all", top_k=5, num_questions=DEFAULT_EVAL_N):
    """供 MCP 工具与命令行共同使用的入口。"""
    methods = list(VALID_METHODS) if method == "all" else [method]
    retriever = Retriever()
    questions = sample_subset(load_queries(), num_questions)

    output = ["=" * 60, f"检索评估：题数={len(questions)}, Top-K={top_k}, seed=42"]
    for m in methods:
        rows, summary = evaluate_method(retriever, questions, m, top_k)
        csv_path, summary_path = save_results(rows, summary)
        output.append(json.dumps(summary, ensure_ascii=False))
        output.append(f"逐题结果: {csv_path}")
    output.append(f"汇总: {summary_path}")
    return "\n".join(output)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--methods", nargs="+", default=list(VALID_METHODS))
    parser.add_argument("--top-k", type=int, default=5)
    parser.add_argument("--n", type=int, default=DEFAULT_EVAL_N)
    args = parser.parse_args()
    for m in args.methods:
        print(run_eval(method=m, top_k=args.top_k, num_questions=args.n))
