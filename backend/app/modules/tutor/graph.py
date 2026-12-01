"""R6 LangGraph 编排小E。

把 tutor 的顺序执行链重写为 StateGraph，支持：
- 条件分支（安全拦截 → 直接返回）
- 工具路由（搜题、查成绩、普通问答 三条路）
- 节点可单测（每个节点都是纯 async 函数）

未安装 langgraph 时返回 None，service.py 走原顺序链。
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from app.core.errors import ErrorCode
from app.modules.tutor.schemas import Intent


@dataclass
class TutorState:
    """Graph 间传递的状态对象。"""

    tenant_id: int = 0
    user_id: int = 0
    conversation_id: int = 0
    grade_code: str = ""
    subject_code: str = ""
    text: str = ""
    intent: Intent | None = None
    safe: bool | None = None
    blocked_reason: str = ""
    citations: list[Any] = field(default_factory=list)
    tool_result: str = ""
    answer: str = ""
    tokens_in: int = 0
    tokens_out: int = 0
    latency_ms: int = 0
    final_code: ErrorCode = ErrorCode.OK


def build_state_graph() -> Any:
    """构建 LangGraph StateGraph。导入失败返回 None（触发降级）。"""
    try:
        from langgraph.graph import END, START, StateGraph
    except ImportError:
        return None

    graph = StateGraph(TutorState)
    graph.add_node("classify_intent", _node_classify_intent)
    graph.add_node("safety_check", _node_safety_check)
    graph.add_node("retrieve_knowledge", _node_retrieve_knowledge)
    graph.add_node("tool_router", _node_tool_router)
    graph.add_node("llm_call", _node_llm_call)

    graph.add_edge(START, "classify_intent")
    graph.add_edge("classify_intent", "safety_check")

    graph.add_conditional_edges(
        "safety_check",
        lambda s: "END" if s.safe is False else "retrieve_knowledge",
        {"END": END, "retrieve_knowledge": "retrieve_knowledge"},
    )
    graph.add_edge("retrieve_knowledge", "tool_router")
    graph.add_conditional_edges(
        "tool_router",
        lambda s: "END" if s.tool_result else "llm_call",
        {"END": END, "llm_call": "llm_call"},
    )
    graph.add_edge("llm_call", END)
    return graph.compile()


# —— 节点 ——


async def _node_classify_intent(state: TutorState) -> dict[str, Any]:
    from app.modules.tutor.classifier import classify_intent

    intent, *_ = classify_intent(state.text)
    return {"intent": intent}


async def _node_safety_check(state: TutorState) -> dict[str, Any]:
    from app.modules.platform.safety import inspect_input

    result = await inspect_input(state.text, context="tutor")
    if result.get("blocked"):
        return {
            "safe": False,
            "blocked_reason": result.get("reason") or "内容安全拦截",
            "final_code": ErrorCode.CONTENT_BLOCKED,
        }
    return {"safe": True}


async def _node_retrieve_knowledge(state: TutorState) -> dict[str, Any]:
    """向量检索 → Chroma → Top-5；不可用时降级 MySQL LIKE。"""
    try:
        from app.modules.knowledge.vector_store import VectorStore

        store = VectorStore()
        if store.available:
            hits = await store.query(
                "knowledge_points",
                query_texts=[state.text],
                n_results=5,
                where={"tenant_id": state.tenant_id},
            )
            citations = [
                {"source": "vector", "id": h.id, "meta": h.metadata, "score": h.score}
                for h in hits[0]
            ]
            return {"citations": citations}
    except Exception:  # noqa: S110
        pass
    # 降级
    try:
        from app.modules.tutor.repository import TutorRepository

        repo = TutorRepository()
        points = await repo.search_knowledge(state.tenant_id, keyword=state.text[:20])
        citations = [
            {"source": "mysql", "name": p.name, "code": p.code, "level": p.level} for p in points
        ]
        return {"citations": citations}
    except Exception:  # noqa: S110
        return {"citations": []}


async def _node_tool_router(state: TutorState) -> dict[str, Any]:
    from app.modules.tutor.tools import tool_router

    result = await tool_router(state.intent, state.text, state.tenant_id)
    return {"tool_result": result or ""}


async def _node_llm_call(state: TutorState) -> dict[str, Any]:
    from app.core.config import settings
    from app.modules.platform.gateway import HTTPProvider, ModelGateway
    from app.modules.tutor.prompts import build_messages

    if not settings.model_base_url:
        return {"answer": "模型未接入，请稍后重试"}

    messages = build_messages(
        intent=state.intent or Intent.QUIZ,
        text=state.text,
        history=[],
        grade=state.grade_code or None,
        subject=state.subject_code or None,
        mode="GUIDED",
    )
    model = settings.model_default or "default"
    gateway = ModelGateway(
        providers={model: HTTPProvider(settings.model_base_url, settings.model_api_key)},
        default_models=(model,),
    )
    response = await gateway.chat(
        "chat", messages, temperature=0.3, max_tokens=1024, tenant_id=state.tenant_id
    )
    return {
        "answer": response.text,
        "tokens_in": response.prompt_tokens,
        "tokens_out": response.completion_tokens,
        "latency_ms": response.latency_ms,
    }
