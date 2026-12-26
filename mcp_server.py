# -*- coding: utf-8 -*-
"""MCP 工具服务：MultiHopRAG

基于官方 mcp SDK 的 FastMCP 实现，通过 stdio 传输，供智能体主控（agent/tools.py）
使用 langchain-mcp-adapters 连接。所有工具返回 JSON 字符串。

工具一览：
    阶段一（知识库）  kb_overview / build_index / index_status
    阶段二（检索）    retrieve / read_evidence
    评估（实验）      run_retrieval_eval / run_qa_eval / get_error_cases

启动方式（单独调试）：
    python mcp_server.py
"""

import json
import sys
from pathlib import Path
from typing import Literal

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

load_dotenv(ROOT / ".env")

from mcp.server.mcpserver import MCPServer  # noqa: E402  (mcp>=2: FastMCP 更名 MCPServer)

from retriever import Retriever, index_status, VALID_METHODS  # noqa: E402

mcp = MCPServer("MultiHopRAG")

_retriever = None


def get_retriever():
    global _retriever
    if _retriever is None:
        _retriever = Retriever()
    return _retriever


def _dump(obj):
    return json.dumps(obj, ensure_ascii=False, indent=2)


# ---------------- 阶段一：知识库准备 ----------------

@mcp.tool()
def kb_overview() -> str:
    """知识库概览与基础统计：文档数、切块数、媒体来源分布、类目分布、索引状态。"""
    r = get_retriever()
    chunks = r.chunks
    doc_ids = {c.get("doc_id") for c in chunks}
    sources, categories = {}, {}
    for c in chunks:
        s = c.get("source") or "unknown"
        k = c.get("category") or "unknown"
        sources[s] = sources.get(s, 0) + 1
        categories[k] = categories.get(k, 0) + 1
    return _dump({
        "num_docs": len(doc_ids),
        "num_chunks": len(chunks),
        "top_sources": dict(sorted(sources.items(), key=lambda x: -x[1])[:10]),
        "categories": categories,
        "index_status": index_status()["indexes"],
        "chunk_overlap_note": "切块步长250 / 块大小300词，块继承文档来源元数据",
    })


@mcp.tool()
def build_index(method: Literal["BM25", "TFIDF", "VECTOR", "all"] = "all") -> str:
    """清洗切块后建立检索索引（BM25 / TF-IDF / 向量 / 全部），并保存到 data/index/。"""
    return get_retriever().build(method)


@mcp.tool()
def query_index_status() -> str:
    """查询索引状态：切块是否就绪、各检索索引是否存在、块数量。"""
    return _dump(index_status())


# ---------------- 阶段二：检索增强问答 ----------------

@mcp.tool()
def retrieve(
    query: str,
    top_k: int = 5,
    method: Literal["BM25", "TFIDF", "VECTOR", "HYBRID", "MULTIQUERY"] = "MULTIQUERY",
) -> str:
    """按指定检索方法返回 Top-K 相关证据片段，含片段内容、chunk_id、doc_id、分数与来源。

    method 说明：BM25/TFIDF/VECTOR 为单路检索；HYBRID 为 BM25+向量 RRF 融合；
    MULTIQUERY 为 LLM 拆解多查询 + HYBRID + 文档级去重补位（效果最优，默认）。
    """
    results = get_retriever().search(query, top_k=top_k, method=method)
    return _dump({"query": query, "method": method, "top_k": top_k, "results": results})


@mcp.tool()
def read_evidence(doc_id: int) -> str:
    """按 doc_id 读取整篇文档全文，用于多跳问答中核对完整证据与引用来源。"""
    doc = get_retriever().read_doc(doc_id)
    if doc is None:
        return _dump({"error": f"doc_id={doc_id} 不存在"})
    return _dump(doc)


# ---------------- 评估：实验工具 ----------------

@mcp.tool()
def run_retrieval_eval(
    method: Literal["BM25", "TFIDF", "VECTOR", "all"] = "all",
    top_k: int = 5,
    num_questions: int = 100,
) -> str:
    """按固定题集运行检索评估（Hit@K / Recall@K / MRR），保存逐题结果与汇总。"""
    from experiments.run_retrieval_eval import run_eval

    return run_eval(method=method, top_k=top_k, num_questions=num_questions)


@mcp.tool()
def run_qa_eval(
    mode: Literal["no_kb", "single_rag", "multi_rag", "all"] = "all",
    method: Literal["BM25", "TFIDF", "VECTOR"] = "BM25",
    num_questions: int = 30,
) -> str:
    """按固定题集运行问答评估（三种问答方式 × EM/F1/耗时/调用次数）。需要配置大模型 API。"""
    from experiments.run_qa_eval import run_eval

    return run_eval(mode=mode, method=method, num_questions=num_questions)


@mcp.tool()
def get_error_cases(
    eval_type: Literal["retrieval", "qa"] = "retrieval",
    top_n: int = 5,
) -> str:
    """导出得分最差的失败案例，用于定位检索 / 证据选择 / 回答生成环节的问题。"""
    from experiments.analyze_errors import export_error_cases

    return export_error_cases(eval_type=eval_type, top_n=top_n)


if __name__ == "__main__":
    mcp.run()  # stdio 传输
