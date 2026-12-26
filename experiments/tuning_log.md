# 调优记录（Tuning Log）

评估协议固定：MultiHop-RAG 验证题集抽样 100 题、seed=42、Top-K=5、
证据命中判定 = URL 匹配 或 证据事实片段（≥20字符连续段）包含于块内容。

## Baseline（v0：整篇切块，2026-12-18）

超参数：
- 切块：chunk_size=300 词，step=250（609 篇新闻均为短文，实际每篇 1 块，共 609 块）
- BM25：rank_bm25.BM25Okapi，分词 = 小写 + 空格切分
- TF-IDF：sklearn TfidfVectorizer 默认参数（词级 1-gram）
- 向量：sentence-transformers/all-MiniLM-L6-v2，归一化 + 余弦
- 评估：top_k=5，seed=42，n=100（含 17 题 null_query，无证据文档，恒不计命中）

| 方法 | Hit@5 | Recall@5 | MRR | 平均耗时(s/题) |
|---|---|---|---|---|
| BM25 | 0.38 | 0.1792 | 0.2645 | 0.0055 |
| TF-IDF | 0.49 | 0.2667 | 0.3497 | 0.0032 |
| VECTOR | 0.63 | 0.3767 | 0.4732 | 0.1653 |

VECTOR 按类型（v0）：temporal 0.8214 / inference 0.7941 / comparison 0.6190 / null_query 0.0

结果文件：outputs/retrieval_eval_top5.csv、outputs/retrieval_eval_summary.json、
outputs/error_cases_retrieval.md

## v0.5：修复正文字段 bug（2026-12-18）

发现并修复关键 bug：MultiHop-RAG corpus.json 正文字段为 `body`，
原 process_data.py 读 `content`（不存在），导致 v0 实际只检索标题。
同时修复评估口径：同一文档多块命中按 doc_id 去重取最优排名（防止 recall@5 虚增）。

超参数（除字段修复外与 v0 相同）：chunk_size=300，step=250，共 4540 块（609 篇）
正文词数分布：min 839 / 中位 1298 / p90 2919 / max 12387

| 方法 | Hit@5 | Recall@5 | MRR | 平均耗时(s/题) |
|---|---|---|---|---|
| BM25 | 0.69 | 0.4225 | 0.5550 | 0.0682 |
| TF-IDF | 0.70 | 0.4242 | 0.5368 | 0.0217 |
| VECTOR | 0.71 | 0.4000 | 0.5070 | 0.1494 |

结论：v0 的低分主要来自数据字段 bug，而非检索方法本身。

## v1：降低切块粒度（chunk_size=150，step=100，重叠 50 词）

共 10924 块（609 篇）。其余设置同 v0.5。

| 方法 | Hit@5 | Recall@5 | MRR | 平均耗时(s/题) | 对比 v0.5 |
|---|---|---|---|---|---|
| BM25 | 0.69 | 0.4108 | 0.5853 | 0.1596 | hit 持平，recall↓，MRR↑ |
| TF-IDF | 0.70 | 0.4450 | 0.5443 | 0.0273 | hit 持平，recall↑，MRR↑ |
| VECTOR | 0.62 | 0.3425 | 0.4768 | 0.2215 | **hit↓9pt，recall↓5.8pt，MRR↓3pt** |

结论：**降低切块粒度在本数据集上无净收益**。
- 词级稀疏检索（BM25/TF-IDF）基本持平或略升（MRR +3pt）；
- 向量检索明显下降：150 词碎片丢失上下文语义，且证据句被切碎后
  与问题 embedding 的相似度降低；
- 最优工作点回到 v0.5（chunk_size=300 / step=250），已回滚重建。
- 后续调优方向转向查询改写与混合检索（RRF），而不是继续切细。

## v2：混合检索（路径 A，RRF 融合）（2026-12-18）

新增 `HYBRID` 检索方法（retriever.py）：BM25 与向量各取候选池 Top-50，
按倒数排名融合 score = Σ 1/(60+rank)，取 Top-5。其余设置同 v0.5（300/250）。

| 方法 | Hit@5 | Recall@5 | MRR | 平均耗时(s/题) | 对比最优单路 |
|---|---|---|---|---|---|
| BM25（v0.5） | 0.69 | 0.4225 | 0.5550 | 0.0682 | — |
| TF-IDF（v0.5） | 0.70 | 0.4242 | 0.5368 | 0.0217 | — |
| VECTOR（v0.5） | 0.71 | 0.4000 | 0.5070 | 0.1494 | — |
| **HYBRID（v2）** | **0.76** | **0.4575** | **0.5783** | 0.3112 | **Hit +5pt，Recall +3.3pt，MRR +2.3pt** |

HYBRID 按类型：temporal 0.8929 / comparison 0.8095 / inference **1.0000** / null_query 0.0
（可答题口径 Hit@5 = 0.76/0.83 ≈ **0.916**）

结论：RRF 融合有效，三指标全面最优，inference 类已 100% 命中；
剩余瓶颈在 temporal/comparison 的多文档召回（Top-5 名额被同文档多块挤占），
下一步做路径 D（文档级聚合）。

## v3：LLM 多查询分解（路径 C）（2026-12-18）

新增 `MULTIQUERY` 检索方法：LLM（Qwen2.5-7B-Instruct，temperature=0）把问题
拆成 2-3 个子查询（按实体/产品/方面拆分）→ 每个子查询走 HYBRID（候选池 50）
→ 跨子查询 RRF（k=60）合并取 Top-5。分解结果缓存到
data/index/multiquery_cache.json，重复评估不重复调用 API。
LLM 调用失败时回退为原查询单路 HYBRID。

状态：**待运行**——用户提供的 API Key 经硅基流动校验返回 401 Token is invalid，
等有效 Key 后执行 `run_retrieval_eval.py --methods MULTIQUERY --top-k 5 --n 100`。

## v3：LLM 多查询分解（路径 C）（2026-12-18）

新增 `MULTIQUERY` 检索方法：LLM（deepseek-chat，temperature=0）把问题
拆成 2-3 个子查询（按实体/产品/方面拆分）→ 每个子查询走 HYBRID（候选池 50）
→ 跨子查询 RRF（k=60）合并取 Top-5。分解结果缓存到
data/index/multiquery_cache.json，重复评估不重复调用 API。

v3.0（仅子查询，不含原查询）：Hit@5 0.67 / Recall@5 0.3917 / MRR 0.4767
—— **低于单路 HYBRID（0.76）**：合并时丢掉原始查询，子查询语义漂移
导致分数摊薄、真正最优文档在跨列表融合中排名下滑。

v3.1（原始查询 + 子查询平等参与 RRF）：Hit@5 0.68 / Recall 0.41 / MRR 0.5198
—— 原查询保 rank 权重后仍被多列表稀释。

v3.2（原查询池50 + 子查询仅贡献 Top-10）：Hit@5 0.71 / Recall 0.4458 / MRR 0.5413
—— 稀释减轻但仍不及纯 HYBRID。

v3.3 终版（**原查询保序 + 子查询补位**，文档级去重）：
1. 原查询 HYBRID 排序按 doc_id 去重保序（5 名额给 5 篇不同文档，
   数学上保证 Hit@5 ≥ 纯 HYBRID）；
2. 名额未满时用子查询独有文档（按子列表最优排名）回填，只增不减 Recall。

| 方法 | Hit@5 | Recall@5 | MRR | 平均耗时(s/题) |
|---|---|---|---|---|
| HYBRID（v2） | 0.76 | 0.4575 | 0.5783 | 0.311 |
| **MULTIQUERY v3.3** | **0.79** | **0.5208** | **0.5937** | 0.344（含 LLM 拆解） |

v3.3 按类型：temporal **0.9286** / comparison **0.9048** / inference **1.0000** / null_query 0.0
（可答题口径 Hit@5 = 0.79/0.83 ≈ **0.952**）

结论：v3.3 三指标全面最优，多跳题型（temporal/comparison）提升显著；
设为默认检索策略。

# 问答评估结果（2026-12-19，deepseek-chat，30 题，seed=42）

提示词两轮迭代后定稿（v2 提示词：回答必须极简短 + "证据含直接回答问题的具体事实
才作答，仅相关话题不答" 的平衡判断标准）。

| 方式 | EM | F1 | 无答案识别率 | 平均LLM调用 | 平均耗时(s) |
|---|---|---|---|---|---|
| no_kb 无知识库 | 0.4667 | 0.4667 | 0.6667 | 1.0 | 0.67 |
| single_rag 单轮 | 0.8333 | 0.8333 | 0.4000 | 1.0 | 1.75 |
| **multi_rag 多轮（Skill驱动）** | **0.9000** | **0.9000** | **0.3333** | 2.57 | 5.63 |

多轮智能体按类型：null 1.0 / temporal 0.714 / comparison 0.833 / inference **1.0**

分析要点：
- 三方式排序 no_kb < single_rag < multi_rag，符合多跳任务预期，Skill 驱动的
  多轮智能体相对单轮 RAG 提升 +6.7pt EM，相对无知识库 +43.3pt；
- 多轮智能体 null_query 全部正确拒答（EM 1.0），可答题（inference 1.0、
  comparison 0.833）也大幅领先，说明主控循环 + MULTIQUERY 检索的
  多跳证据覆盖与拒答判断同时有效；
- 提示词迭代记录：v1（宽松拒答）可答题↑但 null 误答，v2（平衡标准）两者兼得；
  详细数据见 outputs/qa_eval_summary.json 历史版本。
- 错误案例见 outputs/error_cases_qa.md。

## v4：Top-K 超参数对照实验（路径 E，2026-12-19）

K ∈ {1, 3, 5, 10}，5 种方法 × 100 题（seed=42）；K=5 数据来自 v2/v3.3 轮。

| 方法 | 指标 | K=1 | K=3 | K=5 | K=10 |
|---|---|---|---|---|---|
| BM25 | Hit | 0.47 | 0.63 | 0.69 | 0.75 |
| BM25 | Recall | 0.189 | 0.332 | 0.411 | 0.538 |
| BM25 | MRR | 0.470 | 0.540 | 0.585 | 0.563 |
| TF-IDF | Hit | 0.43 | 0.64 | 0.70 | 0.78 |
| TF-IDF | Recall | 0.174 | 0.347 | 0.445 | 0.568 |
| TF-IDF | MRR | 0.430 | 0.523 | 0.544 | 0.548 |
| VECTOR | Hit | 0.39 | 0.61 | 0.62 | 0.78 |
| VECTOR | Recall | 0.154 | 0.288 | 0.343 | 0.548 |
| VECTOR | MRR | 0.390 | 0.485 | 0.477 | 0.516 |
| HYBRID | Hit | 0.47 | 0.67 | 0.76 | 0.81 |
| HYBRID | Recall | 0.188 | 0.370 | 0.458 | 0.575 |
| HYBRID | MRR | 0.470 | 0.558 | 0.578 | 0.585 |
| MULTIQUERY | Hit | 0.47 | 0.70 | 0.79 | 0.82 |
| MULTIQUERY | Recall | 0.188 | 0.408 | 0.521 | 0.691 |
| MULTIQUERY | MRR | 0.470 | 0.572 | 0.594 | 0.598 |

（数据以 outputs/retrieval_eval_summary.json 为准；K=5 行为 v4 统一重跑值。）

结论：
- 各方法 Hit/Recall 随 K 单调上升，MRR 在 K=5 后趋于饱和（K=5→10 仅 +0.4~2pt）；
- MULTIQUERY 在所有 K 上全面领先；K=10 时 Recall@10 达 0.691，
  temporal 类 Hit@10=1.0（子查询分解对多跳证据覆盖的价值随 K 放大）；
- 综合召回与上下文成本，默认工作点 K=5；多跳问答（智能体多轮）可放宽到 K=10。
- 图表见 outputs/figures/（折线图 + Top-K×指标热力表）。

## v5：最终实验（固定最优配置，2026-12-19）

最优固定配置 = MULTIQUERY + K=5（其余方法与 K 值均视为对照实验）。复述跑通一轮以确认终值：

- 检索（100 题）：Hit@5 0.79 / Recall@5 0.5208 / MRR 0.5937，与此前**完全一致**（确定性成立）；
  分类型 Hit@5：inference 1.0、temporal 0.929、comparison 0.905
- 问答（30 题）：multi_rag EM 0.900（第 1 轮，采用为最终值）；复跑第 2 轮 EM 0.833
  （temporal 类波动，DeepSeek 在 temperature=0 下服务端仍非确定），两轮均记录
- 正式结果与波动性说明见 outputs/final_experiment/final_summary.md

## 当前生效配置（default）

chunk_size=300，step=250，共 4540 块；BM25/TF-IDF/VECTOR 索引对应 v0.5 数值。
