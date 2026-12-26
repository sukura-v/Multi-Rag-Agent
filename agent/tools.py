# -*- coding: utf-8 -*-
"""MCP 客户端（手写实现）：通过官方 mcp SDK 以 stdio 连接本项目 mcp_server.py。

设计：
- 后台线程 + 独立事件循环中维持一个持久 MCP 会话（子进程只拉起一次），
  对外暴露同步接口 list_tools() / call_tool()，供主控循环直接调用。
- 工具执行结果统一取 TextContent 文本返回；若工具报错则加 [工具错误] 前缀，
  由主控把结果写回上下文，让模型自行处理。
"""

import asyncio
import os
import sys
import threading
from contextlib import AsyncExitStack
from pathlib import Path

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

ROOT = Path(__file__).resolve().parent.parent

# 让子进程（MCP 服务）通过继承拿到 HF 缓存/离线等配置
from dotenv import load_dotenv  # noqa: E402
load_dotenv(ROOT / ".env")


class MCPClient:
    """持久化 MCP stdio 客户端（同步接口）。"""

    def __init__(self, server_script=None):
        self.server_script = str(server_script or (ROOT / "mcp_server.py"))
        self._loop = None
        self._thread = None
        self._stack = None
        self._session = None
        self._tools = []

    def start(self):
        if self._loop is not None:
            return
        self._loop = asyncio.new_event_loop()
        self._thread = threading.Thread(target=self._loop.run_forever, daemon=True)
        self._thread.start()
        self._run(self._open(), timeout=120)

    async def _open(self):
        self._stack = AsyncExitStack()
        # 显式继承完整环境变量：mcp 默认最小环境会丢失 HF_HOME / HF_HUB_OFFLINE 等，
        # 导致向量模型加载时触发 huggingface_hub 对 fsspec 的导入而污染 stdio 协议。
        params = StdioServerParameters(
            command=sys.executable, args=[self.server_script],
            env=dict(os.environ),
        )
        read, write = await self._stack.enter_async_context(stdio_client(params))
        session = await self._stack.enter_async_context(ClientSession(read, write))
        await session.initialize()
        self._session = session
        result = await session.list_tools()
        self._tools = list(result.tools)

    def _run(self, coro, timeout=180):
        if self._loop is None:
            raise RuntimeError("MCPClient 未启动，请先调用 start()")
        return asyncio.run_coroutine_threadsafe(coro, self._loop).result(timeout)

    def list_tools(self):
        """返回 MCP 工具对象列表（含 name / description / inputSchema）。"""
        return self._tools

    def call_tool(self, name, arguments=None):
        """同步调用一个 MCP 工具，返回文本结果。"""
        result = self._run(self._session.call_tool(name, arguments or {}))
        parts = []
        for item in result.content or []:
            text = getattr(item, "text", None)
            if text:
                parts.append(text)
        text = "\n".join(parts) if parts else str(result.content)
        if getattr(result, "isError", False):
            return "[工具错误] " + text
        return text

    def close(self):
        if self._stack is not None:
            try:
                self._run(self._stack.aclose(), timeout=30)
            except Exception:
                pass
            self._stack = None
            self._session = None
        if self._loop is not None:
            self._loop.call_soon_threadsafe(self._loop.stop)
            self._thread.join(timeout=5)
            self._loop.close()
            self._loop = None
            self._thread = None


if __name__ == "__main__":
    client = MCPClient()
    client.start()
    for t in client.list_tools():
        print(f"- {t.name}: {(t.description or '').splitlines()[0]}")
    client.close()
