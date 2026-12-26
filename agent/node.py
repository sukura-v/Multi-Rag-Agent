# -*- coding: utf-8 -*-
"""智能体主控（手写实现，不依赖任何 Agent 框架）。

对应作业要求"组织模型与工具调用循环 / 维护上下文与证据 / 记录执行轨迹 /
处理停止条件 / 保留普通问答能力"，循环流程：

    1. init  ：组装系统提示词（注入 skills/rag_qa.md）与用户问题
    2. think ：调用大模型，模型决定发起工具调用（检索/读证据）或直接作答
    3. route ：有 tool_calls 则逐个执行 MCP 工具，把结果写回上下文，进入下一跳
               无 tool_calls 则输出最终答案
    4. 停止条件：模型不再发起工具调用，或达到 max_hop 后强制无工具作答
"""

import json
import os

from agent.llm import chat
from agent.tools import MCPClient

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SKILL_PATH = os.path.join(ROOT, "skills", "rag_qa.md")

BASE_PROMPT = """你是一个 Multi-hop RAG 智能体，负责基于本地新闻知识库回答问题。

工作流程：
1. 分析问题：判断是否需要多跳（比较/关联/推断多个文档中的事实）。
2. 若需要多跳，先把问题拆解成多个子查询，逐个调用 retrieve 工具检索证据。
3. 需要看某篇文档全文以核对事实或获取日期等细节时，调用 read_evidence 工具。
4. 检索策略：默认用 MULTIQUERY（自动拆解+混合融合，效果最优）；需要精确实体词匹配时可用 BM25，语义泛化时可用 VECTOR 或 HYBRID。
5. 拿到足够证据后停止检索，禁止无意义的重复检索。

回答要求：
- 只依据检索到的证据作答，禁止凭空编造。
- 答案第一行必须是 “Answer: <你的答案>”，答案必须极其简短：是/否类问题只写 Yes 或 No，
  问哪个媒体/产品/日期就只写该名称或日期，禁止附加解释或从句。
- 判断标准：证据中包含能直接回答问题的具体事实（如某媒体对某产品的具体降价报道、
  具体日期、具体名称）就给出该简短答案，不要因细节缺失而拒绝；
  若证据只是相关话题但不含能回答问题的具体事实，回答 “Insufficient information”。
- 之后逐条列出所引用的证据（Evidence: 标题 | 媒体 | url）。
"""


def _load_skill():
    """按任务加载 Skill 文档（rag_qa.md），作为系统提示词的一部分。"""
    try:
        with open(SKILL_PATH, "r", encoding="utf-8") as f:
            return f.read()
    except FileNotFoundError:
        return ""


SYSTEM_PROMPT = BASE_PROMPT + "\n\n" + _load_skill()


def tools_to_openai_schema(mcp_tools):
    """把 MCP 工具描述转换为 OpenAI function calling 的 tools 参数格式。"""
    schemas = []
    for t in mcp_tools:
        schemas.append({
            "type": "function",
            "function": {
                "name": t.name,
                "description": t.description or "",
                "parameters": (getattr(t, "input_schema", None)
                               or getattr(t, "inputSchema", None)
                               or {"type": "object", "properties": {}}),
            },
        })
    return schemas


def _safe_json(arguments):
    """模型的工具参数是 JSON 字符串，解析失败时回退为空参数。"""
    if isinstance(arguments, dict):
        return arguments
    try:
        return json.loads(arguments or "{}")
    except json.JSONDecodeError:
        return {}


def _tool_result_text(result):
    """MCP CallToolResult -> 纯文本。"""
    parts = []
    for item in result.content or []:
        text = getattr(item, "text", None)
        if text:
            parts.append(text)
    text = "\n".join(parts) if parts else str(result.content)
    if getattr(result, "isError", False):
        return "[工具错误] " + text
    return text


class MultiHopAgent:
    """手写的多跳 RAG 主控：连接大模型与 MCP 工具，维护上下文与执行轨迹。"""

    def __init__(self):
        self.mcp = MCPClient()
        self.mcp.start()
        self.tools = self.mcp.list_tools()
        self.tool_schemas = tools_to_openai_schema(self.tools)
        self.system_prompt = SYSTEM_PROMPT

    def run(self, query, max_hop=3):
        """执行一次完整的多跳问答，返回最终状态（results + trace）。"""
        messages = [
            {"role": "system", "content": self.system_prompt},
            {"role": "user", "content": query},
        ]
        trace = []
        hop = 0

        while True:
            hop += 1

            # 停止条件：达到最大跳数，去掉工具能力，强制基于已有证据作答
            if hop > max_hop:
                messages.append({
                    "role": "user",
                    "content": "已达到最大检索轮数，请立即基于已获得的证据作答。",
                })
                response = chat(messages, tools=None)
                trace.append({"hop": hop, "action": "force_answer"})
                content = response.choices[0].message.content or ""
                break

            # think：模型决策
            response = chat(messages, tools=self.tool_schemas)
            msg = response.choices[0].message
            messages.append(msg.model_dump(exclude_none=True))

            tool_calls = msg.tool_calls or []
            if tool_calls:
                # route -> tools：执行工具并写回结果，进入下一跳
                trace.append({
                    "hop": hop,
                    "action": "llm",
                    "tool_calls": [
                        {"name": tc.function.name,
                         "args": _safe_json(tc.function.arguments)}
                        for tc in tool_calls
                    ],
                })
                for tc in tool_calls:
                    result = self.mcp.call_tool(
                        tc.function.name, _safe_json(tc.function.arguments)
                    )
                    messages.append({
                        "role": "tool",
                        "tool_call_id": tc.id,
                        "content": result,
                    })
                continue

            # route -> final_output：模型直接给出答案
            trace.append({"hop": hop, "action": "answer"})
            content = msg.content or ""
            if isinstance(content, list):
                content = "".join(
                    b.get("text", "") if isinstance(b, dict) else str(b)
                    for b in content
                )
            break

        return {
            "query": query,
            "messages": messages,
            "results": content,
            "trace": trace,
            "hop_count": hop,
            "max_hop": max_hop,
        }


_agent = None


def get_agent():
    """进程内单例：避免每次提问都重新拉起 MCP 子进程。"""
    global _agent
    if _agent is None:
        _agent = MultiHopAgent()
    return _agent
