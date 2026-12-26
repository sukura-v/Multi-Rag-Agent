# -*- coding: utf-8 -*-
"""问答评估：三种问答方式对照 × EM / F1 / 耗时 / 调用次数。

    no_kb      无知识库：模型直接凭参数知识作答（1 次调用）
    single_rag 单轮 RAG：检索一次 Top-K 片段拼入上下文后作答（1 次调用 + 1 次检索）
    multi_rag  多轮 RAG：Skill 驱动的多跳智能体（手写主控循环，多次检索）

固定题集（seed=42），逐题结果存 outputs/qa_eval_<mode>.csv，
汇总存 outputs/qa_eval_summary.json。需要 .env 中配置大模型 API。

用法：
    python experiments/run_qa_eval.py --mode all --method BM25 --n 30
"""

import argparse
import csv
import json
import os
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from agent.llm import chat as llm_chat  # noqa: E402  导入即加载 .env
from experiments.eval_core import (  # noqa: E402
    DEFAULT_QA_N, OUTPUT_DIR, em_score, f1_score, group_by_type,
    is_insufficient, load_queries, parse_answer, sample_subset,
)

QA_SYSTEM_PROMPT = """你是问答助手。请只依据提供的证据回答问题。
要求：
- 第一行输出 “Answer: <简短答案>”，答案必须尽可能短：是/否类问题只写 Yes 或 No；
  问哪个媒体/产品/日期就只写该名称或日期，禁止附加解释、从句或标点。
- 判断标准：证据中包含能直接回答问题的具体事实（如某媒体对某产品的具体降价报道、
  具体日期、具体名称）就给出该简短答案，不要因细节缺失而拒绝；
  若证据只是相关话题但不含能回答问题的具体事实，回答 “Insufficient information”。
- 之后逐条列出证据（Evidence: 标题 | 媒体 | url）。
"""


def _answer_item(item, context_text):
    """构造问题+上下文并调用一次模型，返回 (回答文本, 调用次数)。"""
    question = item["query"]
    prompt = f"问题：{question}\n\n参考资料：\n{context_text}\n\n请作答。"
    response = llm_chat([
        {"role": "system", "content": QA_SYSTEM_PROMPT},
        {"role": "user", "content": prompt},
    ])
    return response.choices[0].message.content or "", 1


def eval_no_kb(questions):
    rows = []
    for item in questions:
        t0 = time.time()
        raw, calls = _answer_item(item, "（无知识库，仅凭你自己的知识回答）")
        latency = time.time() - t0
        rows.append(_make_row(item, raw, calls, latency, "no_kb"))
    return rows


def eval_single_rag(questions, retriever, method, top_k=5):
    rows = []
    for item in questions:
        t0 = time.time()
        results = retriever.search(item["query"], top_k=top_k, method=method)
        context = "\n\n".join(
            f"[{r['rank']}] {r['title']} | {r['source']} | {r['url']} | {r['published_at']}\n{r['content']}"
            for r in results
        )
        raw, calls = _answer_item(item, context)
        latency = time.time() - t0
        row = _make_row(item, raw, calls, latency, "single_rag")
        row["retrieval_hit"] = int(any(
            r.get("url") and r["url"] in {ev.get("url") for ev in item.get("evidence_list", [])}
            for r in results
        ))
        rows.append(row)
    return rows


def eval_multi_rag(questions, max_hop=3):
    """多轮 RAG：使用手写主控循环（agent/graph.py）。"""
    from agent.graph import run_query  # 延迟导入，避免拉起 MCP 子进程

    rows = []
    for item in questions:
        t0 = time.time()
        state = run_query(item["query"], max_hop=max_hop)
        latency = time.time() - t0
        raw = state["results"]
        calls = len([s for s in state["trace"] if s.get("action") == "llm"])
        rows.append(_make_row(item, raw, calls, latency, "multi_rag"))
    return rows


def _make_row(item, raw, calls, latency, mode):
    pred = parse_answer(raw)
    gold = item.get("answer", "")
    return {
        "mode": mode,
        "query": item["query"],
        "question_type": item.get("question_type", ""),
        "gold_answer": gold,
        "prediction": pred,
        "raw_output": raw.replace("\n", " ")[:500],
        "em": round(em_score(pred, gold), 4),
        "f1": round(f1_score(pred, gold), 4),
        "insufficient": int(is_insufficient(pred)),
        "llm_calls": calls,
        "latency_sec": round(latency, 3),
    }


def save_results(rows, mode):
    OUTPUT_DIR.mkdir(exist_ok=True)
    csv_path = OUTPUT_DIR / f"qa_eval_{mode}.csv"
    with open(csv_path, "w", newline="", encoding="utf-8-sig") as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
        writer.writeheader()
        writer.writerows(rows)
    return csv_path


def summarize(rows, mode):
    n = len(rows)
    return {
        "mode": mode,
        "num_questions": n,
        "em": round(sum(r["em"] for r in rows) / n, 4),
        "f1": round(sum(r["f1"] for r in rows) / n, 4),
        "insufficient_rate": round(sum(r["insufficient"] for r in rows) / n, 4),
        "avg_llm_calls": round(sum(r["llm_calls"] for r in rows) / n, 2),
        "avg_latency_sec": round(sum(r["latency_sec"] for r in rows) / n, 2),
        "per_type": group_by_type(rows, ["em", "f1", "insufficient"]),
    }


def _append_summary(summary):
    summary_path = OUTPUT_DIR / "qa_eval_summary.json"
    summaries = []
    if summary_path.exists():
        try:
            summaries = json.loads(summary_path.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            summaries = []
    summaries = [s for s in summaries if s["mode"] != summary["mode"]]
    summaries.append(summary)
    summary_path.write_text(json.dumps(summaries, ensure_ascii=False, indent=2),
                            encoding="utf-8")
    return summary_path


def run_eval(mode="all", method="BM25", num_questions=DEFAULT_QA_N):
    """供 MCP 工具与命令行共同使用的入口。"""
    if not os.getenv("OPENAI_API_KEY"):
        return ("未配置大模型 API：请复制 .env.example 为 .env，"
                "填写 OPENAI_API_KEY / OPENAI_API_BASE / OPENAI_MODEL_NAME 后重试")

    questions = sample_subset(load_queries(), num_questions)
    modes = ["no_kb", "single_rag", "multi_rag"] if mode == "all" else [mode]

    output = ["=" * 60, f"问答评估：题数={len(questions)}, 方法={method}, seed=42"]
    for m in modes:
        if m == "no_kb":
            rows = eval_no_kb(questions)
        elif m == "single_rag":
            from retriever import Retriever
            rows = eval_single_rag(questions, Retriever(), method)
        elif m == "multi_rag":
            rows = eval_multi_rag(questions)
        else:
            return f"未知问答方式: {m}"
        if not rows:
            continue
        csv_path = save_results(rows, m)
        summary = summarize(rows, m)
        _append_summary(summary)
        output.append(json.dumps(summary, ensure_ascii=False))
        output.append(f"逐题结果: {csv_path}")
    output.append("汇总: outputs/qa_eval_summary.json")
    return "\n".join(output)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--mode", default="all",
                        choices=["no_kb", "single_rag", "multi_rag", "all"])
    parser.add_argument("--method", default="BM25",
                        choices=["BM25", "TFIDF", "VECTOR", "HYBRID", "MULTIQUERY"])
    parser.add_argument("--n", type=int, default=DEFAULT_QA_N)
    args = parser.parse_args()
    print(run_eval(mode=args.mode, method=args.method, num_questions=args.n))
