"""R5 向量 RAG — VectorStore 封装 Chroma HTTP 客户端。

Chroma 通过 `chroma_url`（Compose 容器 chroma:8000）连接；
未配置 chroma_url 时所有方法静默 no-op（返回空结果或 0），
让上层 tutor 服务可感知降级 → 回退 MySQL LIKE 检索。

集合（collections）：
- `questions`       — 题库向量化（stem + analysis）
- `knowledge_points` — 知识点向量化
- `history_qa`      — 历史对话向量化（用户提问 + 小E回答）
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from app.core.config import settings
from app.modules.knowledge.embedding import EmbeddingProvider, build_embedding


@dataclass
class VectorHit:
    id: str
    score: float  # cosine distance（越小越相似）
    metadata: dict[str, Any]


class VectorStore:
    """Chroma 向量检索抽象。无 chroma_url 时全部方法返回空结果。"""

    COLLECTIONS = ("questions", "knowledge_points", "history_qa")

    def __init__(
        self, chroma_url: str | None = None, embedding: EmbeddingProvider | None = None
    ) -> None:
        self.chroma_url = chroma_url if chroma_url else settings.chroma_url
        self.embedding = embedding or build_embedding()
        self._client = None
        # 初始设 True，_get_client 会尝试 Chroma/PersistentClient，均失败才置 False
        self._available = True

    @property
    def available(self) -> bool:
        return self._available

    def _get_client(self):
        if self._client is not None:
            return self._client
        import chromadb

        try:
            # 有 URL → HTTP client；无 URL → 直接 PersistentClient
            if self.chroma_url:
                host = (
                    self.chroma_url.split("://", 1)[-1].split(":", 1)[0]
                    if "://" in self.chroma_url
                    else self.chroma_url
                )
                port = (
                    int(self.chroma_url.rsplit(":", 1)[-1])
                    if ":" in self.chroma_url.rsplit("/", 1)[0]
                    else 8000
                )
                self._client = chromadb.HttpClient(host=host, port=port)
                self._client.heartbeat()
            else:
                self._client = chromadb.PersistentClient(path=".chroma_local")
            return self._client
        except Exception:  # noqa: S110
            # 降级：PersistentClient（即使 chroma_url 给了也尝试本地）
            try:
                self._client = chromadb.PersistentClient(path=".chroma_local")
                return self._client
            except Exception:  # noqa: S110
                self._available = False
                return None

    # —— 集合管理 ——

    def get_or_create(self, name: str):
        if not self.available:
            return None
        client = self._get_client()
        if client is None:
            return None
        try:
            return client.get_or_create_collection(name=name)
        except Exception:  # noqa: S110
            return None

    # —— 写入 ——

    async def upsert(
        self,
        collection_name: str,
        ids: list[str],
        texts: list[str],
        metadatas: list[dict[str, Any]] | None = None,
    ) -> None:
        """向量写入（批量）。"""
        col = self.get_or_create(collection_name)
        if col is None or not texts:
            return
        vecs = await self.embedding.embed(texts)
        col.upsert(
            ids=ids,
            documents=texts,
            embeddings=[vecs[i].tolist() for i in range(len(texts))],
            metadatas=metadatas,
        )

    async def delete(self, collection_name: str, ids: list[str]) -> None:
        col = self.get_or_create(collection_name)
        if col is None or not ids:
            return
        try:
            col.delete(ids=ids)
        except Exception:  # noqa: S110
            pass

    # —— 查询 ——

    async def query(
        self,
        collection_name: str,
        query_texts: list[str],
        n_results: int = 5,
        where: dict[str, Any] | None = None,
        min_score: float = 1.0,  # cosine distance 阈值（默认 1.0 = 不筛）
    ) -> list[list[VectorHit]]:
        """批量查询，返回 VectorHit 列表。不可用时返回 [[], ...]。"""
        empty = [[] for _ in query_texts]
        col = self.get_or_create(collection_name)
        if col is None:
            return empty

        try:
            query_vecs = await self.embedding.embed(query_texts)
            kwargs: dict[str, Any] = {
                "query_embeddings": [query_vecs[i].tolist() for i in range(len(query_texts))],
                "n_results": n_results,
                "include": ["documents", "metadatas", "distances"],
            }
            if where:
                kwargs["where"] = where
            result = col.query(**kwargs)
        except Exception:  # noqa: S110
            return empty

        hits_all: list[list[VectorHit]] = []
        for i in range(len(query_texts)):
            hits = []
            ids = result.get("ids", [[]])[i] or []
            dists = result.get("distances", [[]])[i] or []
            metas = result.get("metadatas", [[]])[i] or []
            for j, hid in enumerate(ids):
                d = dists[j] if j < len(dists) else 1.0
                if d > min_score:
                    continue
                hits.append(VectorHit(id=str(hid), score=float(d), metadata=metas[j] or {}))
            hits_all.append(hits)
        return hits_all

    async def count(self, collection_name: str) -> int:
        col = self.get_or_create(collection_name)
        if col is None:
            return 0
        try:
            return col.count()
        except Exception:  # noqa: S110
            return 0
