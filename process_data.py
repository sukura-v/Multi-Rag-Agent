# -*- coding: utf-8 -*-
"""阶段一：知识库准备 —— 清洗、去重、切块。

输入：data/corpus.json（MultiHop-RAG 的 609 篇英文新闻）
输出：data/processed/chunks.json（带 doc_id / chunk_id / 来源元数据的文本块）

用法：
    python process_data.py --corpus data/corpus.json --step 250 --chunk-size 300
"""

import argparse
import json
from pathlib import Path

STEP = 250      # 相邻块的起始词偏移（重叠 = CHUNK_SIZE - STEP）
CHUNK_SIZE = 300  # 每块最大词数

DATA_DIR = Path("data")
PROCESSED_DIR = DATA_DIR / "processed"


def load(path):
    """加载原始 JSON 数据。"""
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


def clean_docx(data):
    """以 url 为唯一键去重，content 缺失时用 title+fact 兜底，保留来源元数据。

    注意：MultiHop-RAG corpus.json 的正文字段名为 body（content 字段不存在）。
    """
    docx = []
    seen = set()
    for item in data:
        url = item.get("url")
        if not url or url in seen:
            continue
        seen.add(url)
        content = (item.get("body") or item.get("content") or "").strip()
        if not content:
            content = " ".join(
                t for t in (item.get("title") or "", item.get("fact") or "") if t
            ).strip()

        docx.append({
            "id": len(docx),
            "title": item.get("title"),
            "author": item.get("author"),
            "source": item.get("source"),
            "url": url,
            "published_at": item.get("published_at"),
            "category": item.get("category"),
            "content": content,
        })
    return docx


def chunk(docx, step=STEP, chunk_size=CHUNK_SIZE):
    """按滑动窗口把每篇文档切成小块，块继承文档的全部来源元数据。"""
    chunks = []
    for doc in docx:
        words = (doc.get("content") or "").split()
        for i in range(0, len(words), step):
            chunk_words = words[i:i + chunk_size]
            if not chunk_words:
                continue
            chunks.append({
                "id": len(chunks),
                "doc_id": doc.get("id"),
                "title": doc.get("title"),
                "author": doc.get("author"),
                "source": doc.get("source"),
                "url": doc.get("url"),
                "published_at": doc.get("published_at"),
                "category": doc.get("category"),
                "content": " ".join(chunk_words),
            })
    return chunks


def save_chunks(chunks, out_path=None):
    out_path = Path(out_path) if out_path else PROCESSED_DIR / "chunks.json"
    out_path.parent.mkdir(parents=True, exist_ok=True)
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(chunks, f, ensure_ascii=False)
    return out_path


def prepare(corpus_path, step=STEP, chunk_size=CHUNK_SIZE, out_path=None):
    """清洗 + 切块 + 保存，返回 (docx, chunks)。"""
    raw = load(corpus_path)
    docx = clean_docx(raw)
    chunks = chunk(docx, step=step, chunk_size=chunk_size)
    out = save_chunks(chunks, out_path)
    print(f"原始文档 {len(raw)} 篇 -> 去重后 {len(docx)} 篇 -> 切块 {len(chunks)} 块")
    print(f"已保存到 {out}")
    return docx, chunks


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="MultiHop-RAG 数据清洗与切块")
    parser.add_argument("--corpus", default=str(DATA_DIR / "corpus.json"))
    parser.add_argument("--step", type=int, default=STEP)
    parser.add_argument("--chunk-size", type=int, default=CHUNK_SIZE)
    parser.add_argument("--out", default=None)
    args = parser.parse_args()
    prepare(args.corpus, step=args.step, chunk_size=args.chunk_size, out_path=args.out)
