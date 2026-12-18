# -*- coding: utf-8 -*-
"""实验评估公共模块：题集加载、证据匹配、指标计算。"""

import json
import random
import re
import string
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT / "data"
OUTPUT_DIR = ROOT / "outputs"
QUERIES_PATH = DATA_DIR / "query.json"
SEED = 42
DEFAULT_EVAL_N = 100
DEFAULT_QA_N = 30


def load_queries():
    with open(QUERIES_PATH, "r", encoding="utf-8") as f:
        return json.load(f)


def sample_subset(queries, n):
    """固定随机种子抽样，保证对照实验可复现。"""
    n = min(n, len(queries))
    rng = random.Random(SEED)
    return rng.sample(queries, n)


def evidence_urls(item):
    return {ev.get("url") for ev in item.get("evidence_list", []) if ev.get("url")}


def evidence_facts(item):
    return [ev.get("fact") for ev in item.get("evidence_list", []) if ev.get("fact")]


def _norm_text(s):
    return re.sub(r"\s+", " ", (s or "").lower()).strip()


def chunk_hit(chunk, item):
    """判断一个检索块是否命中该题的证据：URL 匹配 或 证据事实被包含在片段中。"""
    if chunk.get("url") and chunk["url"] in evidence_urls(item):
        return True
    content = _norm_text(chunk.get("content"))
    if content:
        for fact in evidence_facts(item):
            fact = _norm_text(fact)
            # fact 常带省略号，取最长连续片段（≥20字符）做包含判断
            segs = [seg.strip(" .…") for seg in fact.split("…")]
            segs = [s for s in segs if len(s) >= 20]
            if any(s in content for s in segs):
                return True
    return False


def compute_retrieval_metrics(hit_ranks, num_evidence, top_k):
    """单题指标：hit@k、recall@k、mrr。hit_ranks 为命中的排名列表（1-based）。"""
    hit = 1 if hit_ranks else 0
    recall = len(set(hit_ranks)) / num_evidence if num_evidence else 0.0
    mrr = 1.0 / min(hit_ranks) if hit_ranks else 0.0
    return {"hit": hit, "recall": recall, "mrr": mrr}


# ---------- EM / F1（SQuAD 风格归一化） ----------

def normalize_answer(s):
    s = (s or "").lower()
    s = s.translate(str.maketrans("", "", string.punctuation))
    s = re.sub(r"\b(a|an|the)\b", " ", s)
    return " ".join(s.split())


def em_score(prediction, ground_truth):
    return float(normalize_answer(prediction) == normalize_answer(ground_truth))


def f1_score(prediction, ground_truth):
    pred_tokens = normalize_answer(prediction).split()
    gt_tokens = normalize_answer(ground_truth).split()
    if not pred_tokens or not gt_tokens:
        return float(pred_tokens == gt_tokens)
    common = set(pred_tokens) & set(gt_tokens)
    if not common:
        return 0.0
    precision = len(common) / len(pred_tokens)
    recall = len(common) / len(gt_tokens)
    return 2 * precision * recall / (precision + recall)


def parse_answer(text):
    """从模型输出中解析第一行 “Answer: ...”。"""
    text = (text or "").strip()
    m = re.search(r"Answer\s*[:：]\s*(.+)", text, flags=re.IGNORECASE)
    if m:
        return m.group(1).strip().strip('"')
    return text.splitlines()[0].strip() if text else ""


def is_insufficient(prediction):
    """无答案识别：模型是否回答“证据不足”（Insufficient information）。"""
    p = (prediction or "").lower()
    return ("insufficient" in p) or ("无法" in (prediction or "")) \
        or ("不知道" in (prediction or ""))


def group_by_type(rows, metric_fields):
    """按 question_type 分组统计（PPT 要求“按类型分析”）。

    rows: 每题结果列表（含 question_type 与数值指标字段）
    metric_fields: 需要求均值的指标字段名列表
    返回 {类型: {"num": n, 指标: 均值, ...}}
    """
    groups = {}
    for r in rows:
        t = r.get("question_type") or "unknown"
        groups.setdefault(t, []).append(r)
    out = {}
    for t, rs in groups.items():
        entry = {"num": len(rs)}
        for f in metric_fields:
            vals = []
            for r in rs:
                try:
                    vals.append(float(r[f]))
                except (KeyError, TypeError, ValueError):
                    pass
            entry[f] = round(sum(vals) / len(vals), 4) if vals else 0.0
        out[t] = entry
    return out
