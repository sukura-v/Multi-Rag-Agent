# -*- coding: utf-8 -*-
"""智能体节点：状态定义、初始化、思考（含多跳控制）、路由、最终输出。

设计要点：
- 状态 MessagesState 维护完整对话上下文，另含 query / hop_count / max_hop / trace。
- Skills 按任务注入：默认加载 skills/rag_qa.md 作为系统提示词的一部分。
- 停止条件：模型不再发起工具调用，或达到 max_hop（强制无工具作答）。
- trace 记录每一步的执行轨迹（工具名与参数），便于实验统计调用次数与行为分析。
"""

import os
from typing import Annotated, List, Literal

from langchain_core.messages import HumanMessage, SystemMessage
from langgraph.graph import add_messages
from typing_extensions import TypedDict

from agent.llm import llm
from agent.tools import load_mcp_tools

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SKILL_PATH = os.path.join(ROOT, "skills", "rag_qa.md")

BASE_PROMPT = """你是一个 Multi-hop RAG 智能体，负责基于本地新闻知识库回答问题。

工作流程：
1. 分析问题：判断是否需要多跳（比较/关联/推断多个文档中的事实）。
2. 若需要多跳，先把问题拆解成多个子查询，逐个调用 retrieve 工具检索证据。
3. 需要看某篇文档全文以核对事实或获取日期等细节时，调用 read_evidence 工具。
4. 检索策略：一般先用 BM25；查同义表述或语义类问题时可换 TFIDF 或 VECTOR 再检索一次。
5. 拿到足够证据后停止检索，禁止无意义的重复检索。

回答要求：
- 只依据检索到的证据作答，禁止凭空编造。
- 答案第一行必须是 “Answer: <你的答案>”，答案应尽量简短（如 Yes/No/名称/日期）。
- 之后逐条列出所引用的证据（Evidence: 标题 | 媒体 | url）。
- 若证据不足以回答，明确回答 “Insufficient information”。
"""


def _load_skill():
    """按任务加载 Skill 文档（rag_qa.md），作为系统提示词的一部分。"""
    try:
        with open(SKILL_PATH, "r", encoding="utf-8") as f:
            return f.read()
    except FileNotFoundError:
        return ""


SYSTEM_PROMPT = BASE_PROMPT + "\n\n" + _load_skill()

TOOLS = load_mcp_tools()
llm_with_tools = llm.bind_tools(TOOLS)

TOOL_NAMES = {t.name for t in TOOLS}


class State(TypedDict):
    messages: Annotated[list, add_messages]
    query: str
    hop_count: int
    max_hop: int
    trace: List[dict]
    results: str


def init(state: State):
    """初始化：组装系统提示词 + 用户问题。"""
    return {
        "messages": [SystemMessage(content=SYSTEM_PROMPT),
                     HumanMessage(content=state["query"])],
        "hop_count": 0,
        "trace": [],
    }


def think(state: State):
    """模型决策：选择工具（检索/读证据）或直接作答；到达最大跳数时强制作答。"""
    hop = state.get("hop_count", 0)
    max_hop = state.get("max_hop", 3)
    trace = list(state.get("trace", []))

    if hop >= max_hop:
        # 停止条件：达到最大跳数，去掉工具能力，要求基于已有证据作答
        response = llm.invoke([
            SystemMessage(content=SYSTEM_PROMPT
                          + "\n\n已达到最大检索轮数，请立即基于已获得的证据作答。"),
            *state["messages"][1:],
        ])
        trace.append({"hop": hop + 1, "action": "force_answer"})
        return {"messages": [response], "hop_count": hop + 1, "trace": trace}

    response = llm_with_tools.invoke(state["messages"])
    entry = {"hop": hop + 1, "action": "llm",
             "tool_calls": [
                 {"name": tc.get("name"), "args": tc.get("args")}
                 for tc in (getattr(response, "tool_calls", None) or [])
             ]}
    trace.append(entry)
    return {"messages": [response], "hop_count": hop + 1, "trace": trace}


def route_action(state: State) -> Literal["tools", "final_output"]:
    """条件路由：有工具调用请求则进工具节点，否则输出最终答案。"""
    last = state["messages"][-1]
    if getattr(last, "tool_calls", None):
        return "tools"
    return "final_output"


def output(state: State):
    """最终输出：记录答案文本（引用与轨迹保留在 trace 中）。"""
    content = state["messages"][-1].content
    if isinstance(content, list):
        content = "".join(
            block.get("text", "") if isinstance(block, dict) else str(block)
            for block in content
        )
    return {"results": content}
