"""R7 — AI 可观测性：ejqw_ai_* 指标族。

挂接到 ModelGateway.chat() 自动采集。指标含义：
- ejqw_ai_requests_total     — 按 task/model/tenant/result 分维计数
- ejqw_ai_tokens_in          — prompt tokens（Counter，按 task/model）
- ejqw_ai_tokens_out         — completion tokens（Counter）
- ejqw_ai_latency_seconds    — 请求耗时（Histogram）
- ejqw_ai_quota_exceeded     — 配额耗尽次数（Counter）
"""

from __future__ import annotations

from prometheus_client import Counter, Histogram

REQUESTS = Counter(
    "ejqw_ai_requests_total",
    "Total AI gateway requests by task, model, tenant and result.",
    ["task", "model", "tenant_id", "result"],
)

TOKENS_IN = Counter(
    "ejqw_ai_tokens_in",
    "Total prompt tokens consumed by task and model.",
    ["task", "model"],
)

TOKENS_OUT = Counter(
    "ejqw_ai_tokens_out",
    "Total completion tokens consumed by task and model.",
    ["task", "model"],
)

LATENCY = Histogram(
    "ejqw_ai_latency_seconds",
    "AI gateway request latency in seconds.",
    ["task", "model"],
    buckets=(0.1, 0.25, 0.5, 1.0, 2.0, 3.0, 5.0, 8.0, 12.0, 20.0, 40.0),
)

QUOTA_EXCEEDED = Counter(
    "ejqw_ai_quota_exceeded",
    "Tenant quota exceeded events.",
    ["tenant_id"],
)


def record_call(
    *,
    task: str,
    model: str,
    tenant_id: int,
    tokens_in: int,
    tokens_out: int,
    latency_s: float,
    ok: bool,
) -> None:
    """在 ModelGateway.chat() 返回后调用一次，采集全量指标。"""
    result = "ok" if ok else "error"
    REQUESTS.labels(task=task, model=model, tenant_id=str(tenant_id), result=result).inc()
    if tokens_in > 0:
        TOKENS_IN.labels(task=task, model=model).inc(tokens_in)
    if tokens_out > 0:
        TOKENS_OUT.labels(task=task, model=model).inc(tokens_out)
    LATENCY.labels(task=task, model=model).observe(latency_s)


def record_quota_exceeded(*, tenant_id: int) -> None:
    QUOTA_EXCEEDED.labels(tenant_id=str(tenant_id)).inc()
