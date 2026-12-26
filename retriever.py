# -*- coding: utf-8 -*-
"""统一检索模块：BM25 / TF-IDF / 向量 三种检索方法。

索引文件保存在 data/index/：
    bm25.pkl            —— rank_bm25 倒排索引
    tfidf.pkl           —— TfidfVectorizer + 稀疏矩阵
    embeddings.npy      —— 向量检索的块向量矩阵
    embedding_model.txt —— 使用的向量化模型名

所有检索结果统一返回：片段内容 + chunk_id / doc_id / 分数 / 来源（标题、媒体、url、时间）。
"""

import json
import os
import pickle
from pathlib import Path

import numpy as np
from rank_bm25 import BM25Okapi
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics.pairwise import cosine_similarity

DATA_DIR = Path(os.getenv("DATA_DIR", "data"))
PROCESSED_DIR = DATA_DIR / "processed"
INDEX_DIR = DATA_DIR / "index"

CHUNKS_PATH = PROCESSED_DIR / "chunks.json"
BM25_PATH = INDEX_DIR / "bm25.pkl"
TFIDF_PATH = INDEX_DIR / "tfidf.pkl"
EMB_PATH = INDEX_DIR / "embeddings.npy"
EMB_MODEL_PATH = INDEX_DIR / "embedding_model.txt"

VECTOR_MODEL_DEFAULT = "sentence-transformers/all-MiniLM-L6-v2"
VALID_METHODS = ("BM25", "TFIDF", "VECTOR")

# 混合检索（RRF）参数：每路取候选池大小，RRF 融合常数 k
HYBRID_POOL = 50
RRF_K = 60


def _tokenize(text):
    """英文新闻的简单分词（小写 + 去空），CPU 可运行。"""
    return [t for t in text.lower().replace("/", " ").split() if t]


class Retriever:
    """懒加载式检索器：chunks 必须已由 process_data.prepare 生成。"""

    def __init__(self, chunks_path=CHUNKS_PATH, index_dir=INDEX_DIR):
        self.chunks_path = Path(chunks_path)
        self.index_dir = Path(index_dir)
        if not self.chunks_path.exists():
            raise FileNotFoundError(
                f"未找到 {self.chunks_path}，请先运行: python process_data.py"
            )
        with open(self.chunks_path, "r", encoding="utf-8") as f:
            self.chunks = json.load(f)
        self._bm25 = None
        self._tfidf = None      # (vectorizer, matrix)
        self._model = None      # sentence-transformers 模型

    # ---------- 索引构建 ----------

    def build_bm25(self):
        corpus = [c.get("content") or "" for c in self.chunks]
        self._bm25 = BM25Okapi([_tokenize(t) for t in corpus])
        self.index_dir.mkdir(parents=True, exist_ok=True)
        with open(BM25_PATH, "wb") as f:
            pickle.dump(self._bm25, f)
        return f"BM25 索引已构建并保存到 {BM25_PATH}（共 {len(corpus)} 块）"

    def build_tfidf(self):
        corpus = [c.get("content") or "" for c in self.chunks]
        vectorizer = TfidfVectorizer()
        matrix = vectorizer.fit_transform(corpus)
        self._tfidf = (vectorizer, matrix)
        self.index_dir.mkdir(parents=True, exist_ok=True)
        with open(TFIDF_PATH, "wb") as f:
            pickle.dump({"vectorizer": vectorizer, "matrix": matrix}, f)
        return f"TF-IDF 索引已构建并保存到 {TFIDF_PATH}（矩阵形状 {matrix.shape}）"

    def build_vector(self):
        """向量检索索引（首次运行会自动下载一个小型 CPU 句向量模型）。"""
        from sentence_transformers import SentenceTransformer

        model_name = os.getenv("EMBEDDING_MODEL", VECTOR_MODEL_DEFAULT)
        self._model = SentenceTransformer(model_name)
        corpus = [c.get("content") or "" for c in self.chunks]
        embeddings = self._model.encode(
            corpus, batch_size=64, show_progress_bar=True,
            normalize_embeddings=True,
        )
        self.index_dir.mkdir(parents=True, exist_ok=True)
        np.save(EMB_PATH, embeddings)
        EMB_MODEL_PATH.write_text(model_name, encoding="utf-8")
        return f"向量索引已构建并保存到 {EMB_PATH}（形状 {embeddings.shape}，模型 {model_name}）"

    def build(self, method="all"):
        methods = VALID_METHODS if method == "all" else (method,)
        msgs = []
        for m in methods:
            if m == "BM25":
                msgs.append(self.build_bm25())
            elif m == "TFIDF":
                msgs.append(self.build_tfidf())
            elif m == "VECTOR":
                msgs.append(self.build_vector())
            else:
                raise ValueError(f"未知检索方法: {m}")
        return "\n".join(msgs)

    # ---------- 索引加载（懒加载） ----------

    def _load_bm25(self):
        if self._bm25 is None:
            with open(BM25_PATH, "rb") as f:
                self._bm25 = pickle.load(f)
        return self._bm25

    def _load_tfidf(self):
        if self._tfidf is None:
            with open(TFIDF_PATH, "rb") as f:
                d = pickle.load(f)
            self._tfidf = (d["vectorizer"], d["matrix"])
        return self._tfidf

    def _load_model(self):
        if self._model is None:
            from sentence_transformers import SentenceTransformer

            model_name = os.getenv("EMBEDDING_MODEL", VECTOR_MODEL_DEFAULT)
            self._model = SentenceTransformer(model_name)
        return self._model

    # ---------- 检索 ----------

    def search(self, query, top_k=5, method="BM25"):
        """返回 top_k 个片段，含分数与完整来源信息，按分数降序。

        method=HYBRID 时对 BM25 与向量两路结果做 RRF 融合
        （score = Σ 1/(RRF_K + rank)，各路候选池 HYBRID_POOL）。
        """
        if method == "HYBRID":
            return self._search_hybrid(query, top_k=top_k)
        if method == "MULTIQUERY":
            return self._search_multiquery(query, top_k=top_k)
        if method == "BM25":
            scores = self._load_bm25().get_scores(_tokenize(query))
        elif method == "TFIDF":
            vectorizer, matrix = self._load_tfidf()
            qv = vectorizer.transform([query])
            scores = cosine_similarity(qv, matrix).flatten()
        elif method == "VECTOR":
            model = self._load_model()
            qv = model.encode([query], normalize_embeddings=True)
            emb_path = EMB_PATH
            if not emb_path.exists():
                raise FileNotFoundError("向量索引不存在，请先调用 build_index(method='VECTOR')")
            emb = np.load(emb_path)
            scores = (emb @ qv[0]).flatten()
        else:
            raise ValueError(f"未知检索方法: {method}，可选 {VALID_METHODS}")

        top_indices = np.argsort(scores)[-top_k:][::-1]
        results = []
        for rank, idx in enumerate(top_indices, start=1):
            c = self.chunks[int(idx)]
            results.append({
                "rank": rank,
                "score": round(float(scores[idx]), 4),
                "chunk_id": c["id"],
                "doc_id": c["doc_id"],
                "title": c.get("title"),
                "author": c.get("author"),
                "source": c.get("source"),
                "url": c.get("url"),
                "published_at": c.get("published_at"),
                "category": c.get("category"),
                "content": c.get("content"),
            })
        return results

    def _search_hybrid(self, query, top_k=5):
        """混合检索：BM25 + 向量两路 RRF 融合（倒数排名融合，无需调权）。

        chunk_id 为唯一键；两路均未命中的块不进入融合结果。
        返回结构与单路检索完全一致（rank 从 1 开始，score 为融合分数）。
        """
        bm25_list = self.search(query, top_k=HYBRID_POOL, method="BM25")
        vec_list = self.search(query, top_k=HYBRID_POOL, method="VECTOR")

        fused = {}   # chunk_id -> {"score", "chunk"}
        for lst in (bm25_list, vec_list):
            for r in lst:
                cid = r["chunk_id"]
                entry = fused.setdefault(cid, {"score": 0.0, "chunk": r})
                entry["score"] += 1.0 / (RRF_K + r["rank"])

        ranked = sorted(fused.values(), key=lambda e: -e["score"])[:top_k]
        results = []
        for rank, e in enumerate(ranked, start=1):
            c = dict(e["chunk"])
            c["rank"] = rank
            c["score"] = round(e["score"], 4)
            results.append(c)
        return results

    # ---------- 路径 C：LLM 多查询分解 ----------

    MQ_CACHE_PATH = INDEX_DIR / "multiquery_cache.json"

    _DECOMPOSE_PROMPT = """You are a search query planner for a multi-hop question \
answering system over an English tech-news corpus.

Decompose the question into 2-3 short English keyword search queries. Each query \
should target ONE distinct entity, product or aspect implied by the question, so \
that combining their results covers all evidence documents. Do not answer the \
question. Output ONLY a JSON array of strings, no other text.

Examples:
Question: Did Engadget report a MacBook Air discount before The Verge reported a Galaxy Buds 2 discount?
["MacBook Air discount Engadget", "Galaxy Buds 2 discount The Verge"]

Question: Which outlet reported the Pixel 8 deal first, Wired or TechRadar?
["Pixel 8 deal Wired", "Pixel 8 deal TechRadar"]"""

    def _decompose_query(self, query):
        """LLM 把问题拆成 2-3 个子查询；失败时回退为原查询本身。

        结果缓存到 data/index/multiquery_cache.json，重复评估不重复调用 API。
        """
        cache = {}
        if self.MQ_CACHE_PATH.exists():
            try:
                cache = json.loads(self.MQ_CACHE_PATH.read_text(encoding="utf-8"))
            except json.JSONDecodeError:
                cache = {}
        if query in cache:
            return cache[query]

        sub_queries = None
        try:
            from agent.llm import chat  # 延迟导入，避免无 API 场景也加载
            resp = chat([
                {"role": "system", "content": self._DECOMPOSE_PROMPT},
                {"role": "user", "content": query},
            ], temperature=0.0, max_tokens=200)
            text = resp.choices[0].message.content or ""
            text = text.strip().removeprefix("```json").removeprefix("```").removesuffix("```").strip()
            parsed = json.loads(text)
            if isinstance(parsed, list):
                qs = [str(q).strip() for q in parsed if str(q).strip()]
                if 1 <= len(qs) <= 4:
                    sub_queries = qs
        except Exception:
            sub_queries = None

        if not sub_queries:
            sub_queries = [query]
        cache[query] = sub_queries
        self.index_dir.mkdir(parents=True, exist_ok=True)
        self.MQ_CACHE_PATH.write_text(
            json.dumps(cache, ensure_ascii=False, indent=2), encoding="utf-8")
        return sub_queries

    def _search_multiquery(self, query, top_k=5):
        """多查询检索 v3.3：原查询保序 + 子查询补位（文档级去重）。

        流程：
        1. LLM 把问题拆成 2-3 个子查询（结果缓存，失败回退空列表）；
        2. 原查询走 HYBRID 取候选池，按 doc_id 去重保序——
           保证 5 个名额尽量分给不同文档（不劣于纯 HYBRID 的 Hit@5）；
        3. 若名额未满（原查询 Top-K 有同文档多块挤占），用子查询独有文档
           （按其在子列表中的最优排名排序）回填，只增不减 Recall。
        """
        sub_queries = self._decompose_query(query)
        base = self.search(query, top_k=HYBRID_POOL, method="HYBRID")

        # 子查询命中：chunk_id -> (最优子排名, chunk)
        sub_hits = {}
        for sq in sub_queries:
            for r in self.search(sq, top_k=10, method="HYBRID"):
                cid = r["chunk_id"]
                if cid not in sub_hits or r["rank"] < sub_hits[cid][0]:
                    sub_hits[cid] = (r["rank"], r)

        selected, seen_docs = [], set()
        for r in base:
            if r["doc_id"] not in seen_docs:
                selected.append(r)
                seen_docs.add(r["doc_id"])
            if len(selected) >= top_k:
                break

        # 名额未满时用子查询独有文档回填
        if len(selected) < top_k and sub_hits:
            extras = [(rk, c) for cid, (rk, c) in sub_hits.items()
                      if c["doc_id"] not in seen_docs]
            extras.sort(key=lambda x: x[0])
            for _, c in extras:
                if len(selected) >= top_k:
                    break
                selected.append(c)
                seen_docs.add(c["doc_id"])

        # 兜底：仍不足时按原顺序补 base 剩余块
        for r in base:
            if len(selected) >= top_k:
                break
            if r["chunk_id"] not in {c["chunk_id"] for c in selected}:
                selected.append(r)

        results = []
        for rank, c in enumerate(selected[:top_k], start=1):
            c = dict(c)
            c["rank"] = rank
            results.append(c)
        return results

    def read_doc(self, doc_id):
        """按 doc_id 读取整篇文档（合并其所有块），供智能体读取完整证据。"""
        parts = [c for c in self.chunks if c.get("doc_id") == doc_id]
        if not parts:
            return None
        return {
            "doc_id": doc_id,
            "title": parts[0].get("title"),
            "author": parts[0].get("author"),
            "source": parts[0].get("source"),
            "url": parts[0].get("url"),
            "published_at": parts[0].get("published_at"),
            "category": parts[0].get("category"),
            "content": " ".join(p.get("content") or "" for p in parts),
        }


def index_status():
    """查看知识库与索引状态。"""
    status = {
        "chunks_ready": CHUNKS_PATH.exists(),
        "chunks_path": str(CHUNKS_PATH),
        "num_chunks": None,
        "indexes": {
            "BM25": BM25_PATH.exists(),
            "TFIDF": TFIDF_PATH.exists(),
            "VECTOR": EMB_PATH.exists(),
        },
    }
    if status["chunks_ready"]:
        with open(CHUNKS_PATH, "r", encoding="utf-8") as f:
            status["num_chunks"] = len(json.load(f))
    return status
