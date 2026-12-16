# Skill：数据准备（data_preparation）

## 适用场景
- 首次运行项目，`data/` 下还没有 `corpus.json` / `query.json`。
- 需要清洗原始新闻、切块、建立检索索引（BM25 / TF-IDF / 向量）。
- 需要查看知识库规模与索引状态。

## 调用顺序
1. **获取数据**：运行 `python download_data.py`，把 MultiHop-RAG 的 `corpus.json`（609 篇新闻）和 `query.json`（2556 条问答）下载到 `data/`。
2. **清洗切块**：运行 `python process_data.py`（默认步长 250、块大小 300 词），生成 `data/processed/chunks.json`。
3. **建立索引**：调用 MCP 工具 `build_index(method="all")`，生成 `data/index/` 下的三类索引。
4. **确认状态**：调用 `query_index_status()` 或 `kb_overview()` 核对块数量与索引文件。

## 注意事项
- 清洗以 `url` 为唯一键去重；`content` 缺失时用 `title + fact` 兜底，保证每块可追溯。
- 每个块继承文档的 `title / author / source / url / published_at / category`，回答时必须引用这些来源字段。
- 向量索引首次构建会自动下载 CPU 句向量模型（sentence-transformers/all-MiniLM-L6-v2），约 90MB，之后离线可用。

## 停止条件
- `query_index_status()` 显示三个索引均为 `true` 且块数量正确，即视为知识库就绪，进入 RAG 问答阶段。
