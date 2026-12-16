# -*- coding: utf-8 -*-
"""智能体入口（手写主控的便捷封装，保留 run_query 接口供实验与 CLI 使用）。"""

import agent.node as node


def run_query(query: str, max_hop: int = 3):
    """执行一次多跳 RAG 问答，返回最终状态（含 results 与 trace）。"""
    return node.get_agent().run(query, max_hop=max_hop)


if __name__ == "__main__":
    state = run_query("Which magazine reported a discount on MacBook Air, Engadget or The Verge?")
    print(state["results"])
    for step in state["trace"]:
        print(step)
