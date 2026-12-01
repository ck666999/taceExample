"""全局配置：只从环境变量读取，不在代码中硬编码密钥。"""

from functools import lru_cache

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="EJQW_",
        env_file=".env",
        extra="ignore",
        protected_namespaces=(),
    )

    app_env: str = Field(default="dev", description="dev / test / prod")
    debug: bool = False
    api_prefix: str = "/api/v1"
    cors_origins: list[str] = Field(default_factory=list)

    # 数据层
    database_url: str = "mysql+asyncmy://user:pass@127.0.0.1:3306/ejqw"
    db_pool_size: int = 20
    db_max_overflow: int = 10
    redis_url: str = "redis://127.0.0.1:6379/0"
    es_url: str = "http://127.0.0.1:9200"
    es_index_prefix: str = "ejqw"

    # 消息与对象存储
    mq_url: str = "amqp://guest:guest@127.0.0.1:5672//"
    s3_endpoint: str = "http://127.0.0.1:9000"
    s3_access_key: str = ""
    s3_secret_key: str = ""
    s3_bucket: str = "ejqw"
    file_storage_dir: str = "var/files"
    max_upload_bytes: int = 20 * 1024 * 1024
    cache_ttl_seconds: int = 3600
    cache_similarity_threshold: float = 0.9
    cache_min_confidence: float = 0.7

    # 鉴权
    jwt_secret: str = "change-me-in-prod"
    jwt_alg: str = "HS256"
    access_token_ttl_seconds: int = 7200

    # 模型服务（网关统一出口）
    model_base_url: str = ""
    model_api_key: str = ""
    model_default: str = ""
    model_timeout_seconds: int = 60

    # 业务阈值（评审后可调，不进代码）
    grading_low_confidence: float = 0.60
    chat_guided_mode_default: bool = True
    max_context_tokens: int = 6000

    # 二期新增
    quota_enabled: bool = True
    quota_default_daily_tokens: int = 200_000

    # R5 向量 RAG
    chroma_url: str = ""
    embedding_model: str = (
        "local"  # "local" → 本地 ONNX all-MiniLM-L6-v2；"cloud" → 云端 embedding API
    )

    # R12 灰度发布（按 tenant 路由到 canary 模型）
    canary_enabled: bool = False
    canary_tenants: list[int] = Field(default_factory=list)
    canary_model_name: str = ""


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
