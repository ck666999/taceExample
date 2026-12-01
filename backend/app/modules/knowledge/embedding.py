"""R5 向量 RAG — Embedding 统一接口。

支持两种模式：
- `local`：Chroma 内置 ONNX DefaultEmbeddingFunction（all-MiniLM-L6-v2，约 80MB，自动下载）
- `cloud`：走 MODEL_BASE_URL（如 text-embedding-3-small 兼容接口）

任何 Embedding 异常或初始化失败都会静默降级（R5 要求 Chroma 不可用时 tutor 回退 LIKE 检索）。
"""

from __future__ import annotations

import hashlib
from typing import Protocol

import numpy as np
from app.core.config import settings


class EmbeddingProvider(Protocol):
    async def embed(self, texts: list[str]) -> np.ndarray:
        """返回 shape=(len(texts), dim) 的 float32 矩阵。"""


class LocalEmbedding:
    """本地 ONNX all-MiniLM-L6-v2（384 维）。首次调用会自动下载约 80MB 模型权重。"""

    def __init__(self) -> None:
        self._ef = None
        self._dim = 384
        self._loaded = False

    def _lazy_load(self) -> None:
        if self._loaded:
            return
        try:
            from chromadb.utils.embedding_functions import DefaultEmbeddingFunction

            self._ef = DefaultEmbeddingFunction()
            self._loaded = True
        except Exception:  # noqa: S110 - 模型下载失败静默降级
            self._loaded = False

    async def embed(self, texts: list[str]) -> np.ndarray:
        self._lazy_load()
        if not self._loaded or self._ef is None:
            return self._hash_embed(texts)

        # chroma 的 embedding 函数是同步的
        raw = self._ef(texts)
        arr = np.asarray(raw, dtype=np.float32)
        if arr.ndim == 1:
            arr = arr.reshape(1, -1)
        return arr

    def _hash_embed(self, texts: list[str], dim: int = 128) -> np.ndarray:
        """Model 不可用时的 hash 降级 embedding（碰撞多但足够触发 Chroma 空结果 → tutor 回退）。"""
        out = np.zeros((len(texts), dim), dtype=np.float32)
        for i, t in enumerate(texts):
            h = hashlib.sha256(t.encode("utf-8")).digest()  # noqa: S324 - 仅降级用
            for j in range(dim):
                out[i, j] = float(h[j % len(h)] % 256) / 256.0
        norm = np.linalg.norm(out, axis=1, keepdims=True) + 1e-6
        return out / norm


class CloudEmbedding:
    """云端 Embedding（需 MODEL_BASE_URL + 兼容接口）。"""

    def __init__(self, base_url: str, api_key: str, model: str = "text-embedding-3-small") -> None:
        self.base_url = base_url.rstrip("/")
        self.api_key = api_key
        self.model = model
        self._dim = 1536

    async def embed(self, texts: list[str]) -> np.ndarray:
        import httpx

        async with httpx.AsyncClient(timeout=30.0) as client:
            resp = await client.post(
                f"{self.base_url}/embeddings",
                headers={
                    "Authorization": f"Bearer {self.api_key}",
                    "Content-Type": "application/json",
                },
                json={"model": self.model, "input": texts},
            )
            resp.raise_for_status()
            data = resp.json()
            vecs = [d["embedding"] for d in data.get("data", [])]
            return np.asarray(vecs, dtype=np.float32)


def build_embedding() -> EmbeddingProvider:
    """按 settings 构造 EmbeddingProvider。任何异常都返回 LocalEmbedding（带 hash 降级）。"""
    if settings.embedding_model == "cloud" and settings.model_base_url and settings.model_api_key:
        try:
            return CloudEmbedding(settings.model_base_url, settings.model_api_key)
        except Exception:  # noqa: S110
            pass
    return LocalEmbedding()
