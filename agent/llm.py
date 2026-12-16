# -*- coding: utf-8 -*-
"""大模型接入：OpenAI 兼容接口（默认硅基流动 SiliconFlow）。

配置项从项目根目录 .env 读取（见 .env.example）：
    OPENAI_API_BASE   模型服务地址，如 https://api.siliconflow.cn/v1
    OPENAI_MODEL_NAME 模型名，如 Qwen/Qwen2.5-7B-Instruct
    OPENAI_API_KEY    API Key（不要提交到 GitHub）
"""

import os

from dotenv import load_dotenv
from langchain_openai import ChatOpenAI

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
load_dotenv(os.path.join(ROOT, ".env"))


def build_llm():
    return ChatOpenAI(
        model=os.getenv("OPENAI_MODEL_NAME", "Qwen/Qwen2.5-7B-Instruct"),
        openai_api_base=os.getenv("OPENAI_API_BASE", "https://api.siliconflow.cn/v1"),
        openai_api_key=os.getenv("OPENAI_API_KEY", ""),
        temperature=0.0,
        max_tokens=1024,
        timeout=60,
    )


llm = build_llm()
