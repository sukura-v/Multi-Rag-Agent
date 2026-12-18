# Multi-hop RAG Agent

基于 **MultiHop-RAG** 数据集的多跳检索增强问答（RAG）智能体：智能体主控（LangGraph）+ 大模型 API + MCP 工具服务 + Skills，CPU 可运行，无需训练模型。

> 课程大作业项目 · 深度学习引论 · 截止 2026-12-19

## 项目结构

```
├── main.py                        # 命行入口：单次提问 / 查看工具
├── download_data.py               # 下载 MultiHop-RAG 数据集到 data/
├── process_data.py                # 阶段一：清洗、去重、切块
├── retriever.py                   # 三种检索：BM25 / TF-IDF / 向量
├── mcp_server.py                  # MCP 工具服务（stdio，FastMCP）
├── agent/                         # 智能体主控（手写工具调用循环，不依赖 Agent 框架）
│   ├── graph.py                   #   入口封装：run_query
│   ├── node.py                    #   多跳主控循环、上下文与轨迹、停止条件
│   ├── llm.py                     #   大模型接入（OpenAI 兼容，默认硅基流动）
│   └── tools.py                   #   MCP 客户端（官方 mcp SDK，stdio 持久会话）
├── skills/                        # Skills：任务操作说明（按任务加载）
│   ├── data_preparation.md        #   数据准备
│   ├── rag_qa.md                  #   RAG 问答（多跳策略/引用/停止条件）
│   └── experiment_eval.md         #   实验评价
├── experiments/                   # 对照实验
│   ├── eval_core.py               #   题集抽样、证据匹配、指标计算
│   ├── run_retrieval_eval.py      #   检索评估：Hit@K / Recall@K / MRR
│   ├── run_qa_eval.py             #   问答评估：EM / F1 / 耗时 / 调用次数
│   └── analyze_errors.py          #   错误案例分析
├── data/                          # 数据与索引（不入库）
└── outputs/                       # 实验逐题结果与汇总（不入库）
```

## 快速开始

```bash
# 1. 安装依赖（建议 Python 3.10+）
pip install -r requirements.txt

# 2. 配置模型 API：复制 .env.example 为 .env 并填写 Key
#    默认硅基流动 https://api.siliconflow.cn/v1

# 3. 下载数据集（609 篇新闻 + 2556 条问答）
python download_data.py

# 4. 清洗切块，建立三种索引（向量索引首次构建需联网下载句向量模型）
python process_data.py
python main.py --list-tools          # 启动智能体即会拉起 MCP 服务

# 5. 提问（多跳问题示例）
python main.py --q "Did Engadget report a MacBook Air discount before The Verge reported Galaxy Buds 2?"
```

## 对照实验

```bash
# 检索评估：三种方法 × Hit@5 / Recall@5 / MRR（固定 100 题，seed=42）
python experiments/run_retrieval_eval.py --methods BM25 TFIDF VECTOR --top-k 5 --n 100

# 问答评估：无知识库 / 单轮 RAG / 多轮 RAG × EM / F1 / 耗时 / 调用次数（固定 30 题）
python experiments/run_qa_eval.py --mode all --method BM25 --n 30

# 错误案例分析（检索 / 问答各导出 5 个最差案例）
python experiments/analyze_errors.py --eval-type retrieval --top-n 5
python experiments/analyze_errors.py --eval-type qa --top-n 5
```

结果保存在 `outputs/`：`retrieval_eval_top5.csv`、`retrieval_eval_summary.json`、
`qa_eval_<mode>.csv`、`qa_eval_summary.json`、`error_cases_*.md`。

## 设计说明

- **智能体主控（手写实现）**：不依赖 LangGraph 等框架，手写 `init → think → route ⇄ tools` 工具调用循环——大模型经 OpenAI 兼容 API 做 function calling 决策，主控执行 MCP 工具并把结果写回上下文进入下一跳；维护完整上下文与执行轨迹（trace）；停止条件为「模型不再发起工具调用」或「达到最大跳数（默认 3）后强制基于已有证据作答」；保留普通问答能力。
- **MCP 工具服务**：`mcp_server.py` 用官方 `mcp` SDK 实现，stdio 传输；智能体经手写 MCP 客户端（`agent/tools.py`，后台线程持久会话）调用。工具覆盖阶段一（`kb_overview`/`build_index`/`query_index_status`）、阶段二（`retrieve`/`read_evidence`，返回片段、文档 ID、分数与来源）与评估（`run_retrieval_eval`/`run_qa_eval`/`get_error_cases`）。
- **Skills**：`skills/` 下三个 Markdown 说明适用场景、调用顺序、检索策略、证据引用与停止条件；`rag_qa.md` 在运行时注入系统提示词，驱动多跳行为。
- **检索**：BM25（rank-bm25）、TF-IDF（scikit-learn）、向量（sentence-transformers/all-MiniLM-L6-v2，CPU）；切块步长 250 / 块大小 300 词，块继承文档全部来源元数据，保证引用可追溯。
- **评估**：题集抽样种子固定 42 保证对照可比；证据命中判定为「URL 匹配 或 证据事实片段包含」；指标含 Hit@K / Recall@K / MRR / EM / F1 / 平均耗时 / 平均调用次数 / 无答案识别率（模型回答 "Insufficient information" 的比例——数据集本身无不可答题，该值过高说明检索失败）；汇总同时按问题类型（inference / comparison / temporal / null_query）分组统计。

## 对应报告章节

| 报告章节 | 对应实现 |
|---|---|
| 问题描述与数据介绍 | `download_data.py`、`process_data.py` |
| 系统与方法 | `agent/`、`mcp_server.py`、`skills/` |
| 实验设置 | `experiments/eval_core.py`、`retriever.py` |
| 实验结果与分析 | `outputs/` 下的逐题结果、汇总与 `analyze_errors.py` |
