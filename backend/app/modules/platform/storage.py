"""文件存储适配：MinIO 优先，本地磁盘降级。

业务代码只依赖 Storage 协议；切换后端不影响上传/下载逻辑。
"""

from __future__ import annotations

import asyncio
from functools import lru_cache
from pathlib import Path
from typing import Protocol

from app.core.config import settings


class Storage(Protocol):
    async def put(self, key: str, data: bytes, content_type: str) -> None: ...

    async def read(self, key: str) -> bytes | None: ...


class LocalStorage:
    """开发与单机试点使用；下载由应用读取后返回。"""

    def __init__(self, root: Path) -> None:
        self._root = root

    def _resolve(self, key: str) -> Path:
        target = (self._root / key).resolve()
        if self._root.resolve() not in target.parents and target != self._root.resolve():
            raise ValueError("非法的对象键")
        return target

    async def put(self, key: str, data: bytes, content_type: str) -> None:
        path = self._resolve(key)
        path.parent.mkdir(parents=True, exist_ok=True)
        await asyncio.to_thread(path.write_bytes, data)

    async def read(self, key: str) -> bytes | None:
        path = self._resolve(key)
        if not path.exists():
            return None
        return await asyncio.to_thread(path.read_bytes)


class MinioStorage:
    """对象存储实现；minio 客户端为同步库，统一放到线程池执行。"""

    def __init__(self, endpoint: str, access_key: str, secret_key: str, bucket: str) -> None:
        from minio import Minio

        # minio 7.x 的 endpoint 不允许带协议头，由 secure 参数区分 http/https
        secure = endpoint.startswith("https://")
        host = endpoint.split("://", 1)[-1].rstrip("/")
        self._client = Minio(host, access_key=access_key, secret_key=secret_key, secure=secure)
        self._bucket = bucket
        self._bucket_ready = False

    def _ensure_bucket(self) -> None:
        if not self._bucket_ready:
            if not self._client.bucket_exists(self._bucket):
                self._client.make_bucket(self._bucket)
            self._bucket_ready = True

    async def put(self, key: str, data: bytes, content_type: str) -> None:
        import io

        def _put() -> None:
            self._ensure_bucket()
            self._client.put_object(
                self._bucket, key, io.BytesIO(data), length=len(data), content_type=content_type
            )

        await asyncio.to_thread(_put)

    async def read(self, key: str) -> bytes | None:
        from minio.error import S3Error

        def _get() -> bytes | None:
            try:
                response = self._client.get_object(self._bucket, key)
            except S3Error as exc:
                if exc.code in {"NoSuchKey", "NoSuchBucket"}:
                    return None
                raise
            try:
                return response.read()
            finally:
                response.close()
                response.release_conn()

        return await asyncio.to_thread(_get)


@lru_cache
def get_storage() -> Storage:
    if settings.s3_access_key and settings.s3_secret_key:
        return MinioStorage(
            settings.s3_endpoint,
            settings.s3_access_key,
            settings.s3_secret_key,
            settings.s3_bucket,
        )
    return LocalStorage(Path(settings.file_storage_dir))
