# -*- coding: utf-8 -*-
"""工具接入：通过 langchain-mcp-adapters 连接本项目的 MCP 服务（mcp_server.py, stdio）。

启动智能体时自动拉起 MCP 子进程并列出全部工具，供 LangGraph 的 ToolNode 调用。
"""

import asyncio
import sys
from pathlib import Path

from langchain_mcp_adapters.client import MultiServerMCPClient

ROOT = Path(__file__).resolve().parent.parent


def load_mcp_tools():
    client = MultiServerMCPClient({
        "multihoprag": {
            "command": sys.executable,
            "args": [str(ROOT / "mcp_server.py")],
            "transport": "stdio",
        }
    })
    tools = asyncio.run(client.get_tools())
    if not tools:
        raise RuntimeError("未从 MCP 服务获取到任何工具，请检查 mcp_server.py")
    return tools


if __name__ == "__main__":
    for t in load_mcp_tools():
        print(f"- {t.name}: {t.description[:60]}...")
