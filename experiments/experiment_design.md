# 实验构造总览（Multi-hop RAG Agent 课程大作业）

日期：2026-12-19　项目根：E:\Multi-hop RAG Agent

## 1. 数据构造

| 项 | 值 | 来源/说明 |
|---|---|---|
| 语料库 | 609 篇新闻文档 | MultiHop-RAG 官方 corpus.json |
| 切块策略 | 300 词/块，步长 250（滑动重叠） | process_data.py；正文取 **body** 字段（曾修复 content 字段 bug） |
| 总块数 | 4540 块 | data/processed/chunks.json |
| 索引 | BM25（jieba 不适用，英文 BM25Okapi）、TF-IDF、向量（all-MiniLM-L6-v2，384 维） | data/index/{bm25.pkl, tfidf.pkl, embeddings.npy} |
| 检索评估题集 | 100 题（固定 seed=42 抽样） | run_retrieval_eval.py |
| 问答评估题集 | 30 题（同 seed=42） | run_qa_eval.py |
| 题目类型分布（100 题） | inference 34 / temporal 28 / comparison 21 / null 17 | 评估 summary per_type |

## 2. 评测协议

- 检索指标：Hit@K（top-K 内命中至少 1 个 gold 文档的题数占比）、Recall@K（按 doc_id 去重后命中 gold 文档比例，防同文档多块虚增）、MRR（首个 gold 的倒数排名均值）；null 类无 gold，指标按 0 计
- 问答指标：EM（标准化精确匹配）、F1、无答案识别率（模型输出 insufficient 的比例）、平均 LLM 调用次数、平均耗时
- 生成端：deepseek-chat，temperature=0；环境变量固定（HF_HOME 指向项目内缓存，离线模式）
- 已知非确定性：DeepSeek 服务端在 temp=0 仍有波动（问答 EM 两轮 0.900/0.833）；检索管线重跑完全一致

## 3. 实验设计：1 个最终实验 + 3 组对照实验

### 最终实验（固定最优配置）
- 配置：MULTIQUERY（LLM 拆解 2–3 子查询 → 每个子查询 HYBRID 检索 → RRF k=60 融合 → 文档级保序合并 + 子查询补位）+ Top-K=5
- 结果：Hit@5 0.79 / Recall@5 0.5208 / MRR 0.5937；问答 multi_rag EM 0.900 / F1 0.900 / 无答案率 0.333
- 产物：outputs/final_experiment/

### 对照实验 A：检索方法对比（K=5）
5 种方法 × 100 题：BM25 0.69 / TF-IDF 0.70 / VECTOR 0.62 / HYBRID 0.76 / MULTIQUERY 0.79（Hit@5）

### 对照实验 B：Top-K 超参数（K ∈ {1,3,5,10} × 5 方法）
- 结论：Hit/Recall 随 K 单调升，MRR K=5 后饱和；MULTIQUERY 全 K 领先；K=10 Recall@10 0.691
- 图：outputs/figures/topk_lines.png（三联折线）、topk_heatmap.png（K×指标热力表）

### 对照实验 C：问答三模式（30 题）
no_kb 0.467 → single_rag 0.833 → multi_rag 0.900（EM），隔离"闭卷 → 单次检索 → 智能体多轮检索"的增益

### 对照实验 D（消融/调优史，见 tuning_log.md）
v0 字段 bug（Hit@5 0.38–0.63）→ v0.5 修复 body + doc_id 去重 → v1 细粒度切块 150/100 无净收益（回滚）→ v2 +HYBRID（0.76）→ v3 +MULTIQUERY 迭代 4 版（0.67→0.68→0.71→0.79）→ 问答提示词两轮迭代（0.90 定稿）

## 4. 结果存档清单（均已落盘 E:\Multi-hop RAG Agent\outputs\）

- retrieval_eval_summary.json：5 方法 × 4 个 K 全部条目
- retrieval_eval_top5.csv 等：逐题结果
- qa_eval_summary.json + 3 个 mode 的逐题 csv
- error_cases_retrieval.md（5 例）/ error_cases_qa.md（5 例）
- snapshot_1219_final/：提交前完整快照（9 文件）
- final_experiment/：最终实验正式结果 + final_summary.md
- figures/：topk_lines.png、topk_heatmap.png
- experiments/tuning_log.md：v0–v5 全部迭代记录
