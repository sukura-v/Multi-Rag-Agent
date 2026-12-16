# -*- coding: utf-8 -*-
"""智能体主控图：init -> think -> (tools <-> think) -> final_output。

与作业要求的 LangGraph 检索智能体流程一致：
    START -> init -> think -有工具调用-> tools -> think（多跳循环）
                          -无工具调用-> final_output -> END
"""

from langgraph.graph import END, START, StateGraph
from langgraph.prebuilt import ToolNode

import agent.node as node

tool_node = ToolNode(tools=node.TOOLS)

graph = StateGraph(node.State)
graph.add_node("init", node.init)
graph.add_node("think", node.think)
graph.add_node("final_output", node.output)
graph.add_node("tools", tool_node)

graph.add_edge(START, "init")
graph.add_edge("init", "think")

graph.add_conditional_edges(
    "think",
    node.route_action,
    {"tools": "tools", "final_output": "final_output"},
)

graph.add_edge("tools", "think")
graph.add_edge("final_output", END)

app = graph.compile()


def run_query(query: str, max_hop: int = 3):
    """便捷入口：执行一次多跳 RAG 问答，返回最终状态（含 results 与 trace）。"""
    config = {"recursion_limit": max(30, max_hop * 10)}
    return app.invoke(
        {"query": query, "max_hop": max_hop,
         "messages": [], "results": "", "trace": []},
        config=config,
    )


if __name__ == "__main__":
    state = run_query("Which magazine reported a discount on MacBook Air, Engadget or The Verge?")
    print(state["results"])
    for step in state["trace"]:
        print(step)
