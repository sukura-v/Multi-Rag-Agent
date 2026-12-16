# Skill：实验评价（experiment_eval）

## 适用场景
- 需要比较三种检索方法（BM25 / TF-IDF / 向量）的检索效果。
- 需要比较三种问答方式（无知识库 no_kb / 单轮 RAG single_rag / 多轮 RAG multi_rag）。
- 需要产出逐题结果、汇总指标与错误案例分析。

## 实验设置（固定参数，保证对照可比）
- 随机种子固定为 42，题集固定：检索评估默认 100 题，问答评估默认 30 题（控制 API 调用量）。
- 检索评估默认 Top-K = 5（可另跑 10 做对比）。
- 模型、温度（0.0）、最大跳数（3）在实验过程中保持不变。

## 调用顺序
1. **检索评估**：调用 MCP 工具 `run_retrieval_eval(method="all", top_k=5, num_questions=100)`
   —— 输出 Hit@K / Recall@K / MRR，逐题结果存 `outputs/retrieval_eval_topk.csv`，汇总存 `outputs/retrieval_eval_summary.json`。
2. **问答评估**：调用 `run_qa_eval(mode="all", method="BM25", num_questions=30)`
   —— 输出 EM / F1 / 平均耗时 / 平均调用次数，逐题结果与汇总存 `outputs/`。
3. **错误分析**：调用 `get_error_cases(eval_type="retrieval", top_n=5)` 与 `get_error_cases(eval_type="qa", top_n=5)`
   —— 导出最差案例到 `outputs/error_cases_retrieval.md` / `error_cases_qa.md`，自动标注疑似问题环节。

## 评价指标定义
- Hit@K：Top-K 结果中至少命中一条证据文档的比例。
- Recall@K：命中的证据文档数 / 该题证据文档总数（多跳题证据 ≥2 条）。
- MRR：第一条命中证据排名倒数的均值。
- EM：答案与标准答案完全一致（大小写、冠词、标点归一化后）。
- F1：答案词级 F1（SQuAD 风格）。
- 成本：平均单题耗时（秒）、平均大模型调用次数。

## 停止条件
- 三种检索方法均产出汇总指标，且三种问答方式均有逐题结果与错误案例，即实验完成。
- 实验前确认知识库已就绪（见数据准备 Skill）；问答评估需配置好 `.env` 中的模型 API。
