# -*- coding: utf-8 -*-
"""命令行入口：交互式/单次多跳 RAG 问答。

用法：
    python main.py --q "Did Engadget report a MacBook Air discount before The Verge reported Galaxy Buds 2?"
    python main.py --q "你好，介绍一下你自己" --max-hop 2
    python main.py --list-tools        # 查看智能体可用的 MCP 工具
"""

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from agent.graph import run_query  # noqa: E402


def list_tools():
    from agent.node import get_agent
    agent = get_agent()
    print(f"智能体共 {len(agent.tools)} 个 MCP 工具：")
    for t in agent.tools:
        print(f"- {t.name}: {(t.description or '').splitlines()[0]}")


def main():
    parser = argparse.ArgumentParser(description="Multi-hop RAG 智能体")
    parser.add_argument("--q", help="要提问的问题")
    parser.add_argument("--max-hop", type=int, default=3, help="最大检索跳数")
    parser.add_argument("--list-tools", action="store_true", help="列出可用工具")
    args = parser.parse_args()

    if args.list_tools:
        list_tools()
        return

    if not args.q:
        parser.print_help()
        return

    state = run_query(args.q, max_hop=args.max_hop)
    print("=" * 60)
    print(state["results"])
    print("=" * 60)
    print("执行轨迹：")
    for step in state["trace"]:
        calls = step.get("tool_calls") or [{"name": step.get("action"), "args": ""}]
        for c in calls:
            print(f"  hop {step['hop']}: {c.get('name')} {c.get('args') or ''}")


if __name__ == "__main__":
    main()
