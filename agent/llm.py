# -*- coding: utf-8 -*-
"""大模型接入（手写主控版）：OpenAI 兼容接口直连，默认硅基流动 SiliconFlow。

配置项从项目根目录 .env 读取（见 .env.example）：
    OPENAI_API_BASE   模型服务地址，如 https://api.siliconflow.cn/v1
    OPENAI_MODEL_NAME 模型名，如 Qwen/Qwen2.5-7B-Instruct
    OPENAI_API_KEY    API Key（不要提交到 GitHub）

chat() 是主控循环唯一的模型调用入口：传入消息列表与可选的工具 schema，
返回 OpenAI ChatCompletion 响应对象。
"""

import os

from dotenv import load_dotenv
from openai import OpenAI

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
load_dotenv(os.path.join(ROOT, ".env"))

_client = None


def get_client():
    global _client
    if _client is None:
        _client = OpenAI(
            base_url=os.getenv("OPENAI_API_BASE", "https://api.siliconflow.cn/v1"),
            api_key=os.getenv("OPENAI_API_KEY", ""),
        )
    return _client


def chat(messages, tools=None, temperature=0.0, max_tokens=1024):
    """调用一次大模型。tools 传 OpenAI function calling 格式的工具列表。"""
    kwargs = {
        "model": os.getenv("OPENAI_MODEL_NAME", "Qwen/Qwen2.5-7B-Instruct"),
        "messages": messages,
        "temperature": temperature,
        "max_tokens": max_tokens,
    }
    if tools:
        kwargs["tools"] = tools
        kwargs["tool_choice"] = "auto"
    return get_client().chat.completions.create(**kwargs)


def has_api_key():
    return bool(os.getenv("OPENAI_API_KEY"))
