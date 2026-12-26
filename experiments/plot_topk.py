# -*- coding: utf-8 -*-
"""Top-K 对照实验图表：折线图 + 热力表（竖轴 Top-K，横轴指标）。

数据源：outputs/retrieval_eval_summary.json
输出：outputs/figures/topk_lines.png / topk_heatmap.png
"""
import json
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

plt.rcParams["font.sans-serif"] = ["SimHei", "Microsoft YaHei"]
plt.rcParams["axes.unicode_minus"] = False

ROOT = Path(__file__).resolve().parent.parent
summary = json.loads((ROOT / "outputs" / "retrieval_eval_summary.json").read_text(encoding="utf-8"))

METHODS = ["BM25", "TFIDF", "VECTOR", "HYBRID", "MULTIQUERY"]
KS = [1, 3, 5, 10]
COLORS = {"BM25": "#888888", "TFIDF": "#4C72B0", "VECTOR": "#55A868",
          "HYBRID": "#C44E52", "MULTIQUERY": "#DD8452"}
LABELS = {"BM25": "BM25", "TFIDF": "TF-IDF", "VECTOR": "向量检索",
          "HYBRID": "混合检索(RRF)", "MULTIQUERY": "多查询分解"}

# summary: [{method, top_k, f"hit@{k}", f"recall@{k}", mrr, ...}]
index = {(s["method"], s["top_k"]): s for s in summary}

def metric(s, k, name):
    if name == "mrr":
        return s["mrr"]
    return s[f"{name}@{k}"]

OUT = ROOT / "outputs" / "figures"
OUT.mkdir(parents=True, exist_ok=True)

# ---- 图 1：折线图（x=Top-K，y=指标，每方法一条线） ----
fig, axes = plt.subplots(1, 3, figsize=(15, 4.2))
titles = {"hit": "Hit@K", "recall": "Recall@K", "mrr": "MRR"}
for ax, m in zip(axes, ["hit", "recall", "mrr"]):
    for meth in METHODS:
        ys = [metric(index[(meth, k)], k, m) for k in KS]
        ax.plot(KS, ys, marker="o", label=LABELS[meth], color=COLORS[meth], linewidth=2)
    ax.set_xlabel("Top-K")
    ax.set_title(titles[m])
    ax.set_xticks(KS)
    ax.set_ylim(0, 1.0)
    ax.grid(alpha=0.3)
axes[0].set_ylabel("得分")
axes[2].legend(loc="lower right", fontsize=9)
fig.suptitle("Top-K 超参数对照实验（MultiHop-RAG 100 题，seed=42）", fontsize=13)
fig.tight_layout()
fig.savefig(OUT / "topk_lines.png", dpi=300)
print("saved", OUT / "topk_lines.png")

# ---- 图 2：热力表（竖轴 Top-K，横轴指标） ----
fig, axes = plt.subplots(1, 5, figsize=(17, 3.6))
metrics_cols = ["Hit@K", "Recall@K", "MRR"]
for ax, meth in zip(axes, METHODS):
    mat = np.array([[metric(index[(meth, k)], k, m) for m in ["hit", "recall", "mrr"]]
                    for k in KS])
    im = ax.imshow(mat, cmap="YlGnBu", vmin=0, vmax=1, aspect="auto")
    ax.set_xticks(range(3), metrics_cols)
    ax.set_yticks(range(len(KS)), [f"K={k}" for k in KS])
    for i in range(len(KS)):
        for j in range(3):
            ax.text(j, i, f"{mat[i, j]:.3f}", ha="center", va="center", fontsize=9,
                    color="white" if mat[i, j] > 0.6 else "black")
    ax.set_title(LABELS[meth], fontsize=11)
fig.suptitle("Top-K × 检索指标 对照表（颜色越深值越高）", fontsize=13)
fig.tight_layout()
fig.savefig(OUT / "topk_heatmap.png", dpi=300)
print("saved", OUT / "topk_heatmap.png")
