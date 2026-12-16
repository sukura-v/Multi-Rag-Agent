# -*- coding: utf-8 -*-
"""错误案例分析：从评估结果中导出得分最差的案例，定位问题环节。

判定规则：
- 检索错误：该题 Hit@K=0（Top-K 无任何证据命中）→ 疑似「检索」环节问题
- 证据选择错误：检索命中但答案错误 → 疑似「证据选择/上下文整理」问题
- 回答生成错误：证据齐全且答案错误 → 疑似「回答生成」环节问题

用法：
    python experiments/analyze_errors.py --eval-type retrieval --top-n 5
"""

import argparse
import csv
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from experiments.eval_core import OUTPUT_DIR  # noqa: E402


def _load_rows(csv_path):
    with open(csv_path, "r", encoding="utf-8-sig") as f:
        return list(csv.DictReader(f))


def export_error_cases(eval_type="retrieval", top_n=5):
    if eval_type == "retrieval":
        csv_path = OUTPUT_DIR / "retrieval_eval_top5.csv"
        if not csv_path.exists():
            return "未找到检索评估结果，请先运行 run_retrieval_eval"
        rows = _load_rows(csv_path)
        rows.sort(key=lambda r: (float(r["mrr"]), float(r["recall@k"])))
        worst = rows[:top_n]
        lines = ["# 检索环节错误案例分析", ""]
        for i, r in enumerate(worst, 1):
            hit = int(float(r["hit@k"]))
            if hit == 0:
                stage = "**疑似检索问题**：Top-K 无任何证据命中（关键词/语义不匹配）"
            elif float(r["recall@k"]) < 1.0:
                stage = "**疑似证据不全**：多跳证据只命中一部分（需补充检索/改写查询）"
            else:
                stage = "证据基本命中但排名靠后"
            lines += [
                f"## 案例 {i}：{r['question_type']}",
                f"- 问题：{r['query']}",
                f"- 标准答案：{r['answer']}（证据文档数 {r['num_evidence']}）",
                f"- 命中排名：{r['hit_ranks']}，Hit@5={r['hit@k']}，Recall@5={r['recall@k']}，MRR={r['mrr']}",
                f"- Top1 检索结果：{r['top1_title']}",
                f"- 定位：{stage}",
                "",
            ]
    else:  # qa
        csv_path = OUTPUT_DIR / "qa_eval_multi_rag.csv"
        if not csv_path.exists():
            return "未找到多轮 RAG 问答结果，请先运行 run_qa_eval --mode multi_rag"
        rows = _load_rows(csv_path)
        rows.sort(key=lambda r: (float(r["f1"]), float(r["em"])))
        worst = rows[:top_n]
        lines = ["# 问答环节错误案例分析", ""]
        for i, r in enumerate(worst, 1):
            if float(r["f1"]) == 0.0 and int(r.get("retrieval_hit", 1) or 1) == 0:
                stage = "**疑似检索问题**：检索未命中证据，回答必然失败"
            elif float(r["em"]) == 1.0:
                stage = "EM 正确但 F1 偏低：答案表述冗长（需约束答案格式）"
            else:
                stage = "**疑似证据选择或生成问题**：证据相关但答案与标准不一致"
            lines += [
                f"## 案例 {i}：{r['question_type']}",
                f"- 问题：{r['query']}",
                f"- 标准答案：{r['gold_answer']}",
                f"- 模型回答：{r['prediction']}",
                f"- EM={r['em']}，F1={r['f1']}，大模型调用次数={r['llm_calls']}，耗时={r['latency_sec']}s",
                f"- 模型原始输出（截断）：{r['raw_output']}",
                f"- 定位：{stage}",
                "",
            ]

    out_path = OUTPUT_DIR / f"error_cases_{eval_type}.md"
    out_path.parent.mkdir(exist_ok=True)
    out_path.write_text("\n".join(lines), encoding="utf-8")
    return f"已导出 {len(worst)} 个最差案例到 {out_path}"


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--eval-type", default="retrieval",
                        choices=["retrieval", "qa"])
    parser.add_argument("--top-n", type=int, default=5)
    args = parser.parse_args()
    print(export_error_cases(eval_type=args.eval_type, top_n=args.top_n))
