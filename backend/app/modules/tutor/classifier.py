"""意图分类：规则优先、可解释、无外部依赖。

风险内容在进入本模块前已由内容安全通道拦截；这里只做四意图判定。
优先级：情绪支持 > 批改 > 讲解 > 出题 > 通用支持 > 默认支持。
"""

from app.modules.tutor.schemas import Intent

_EMOTION_WORDS = (
    "焦虑",
    "难过",
    "好累",
    "压力",
    "失眠",
    "不想学",
    "没信心",
    "害怕",
    "委屈",
    "崩溃",
    "放弃",
    "烦躁",
    "紧张",
    "心情",
)
_GRADE_WORDS = (
    "批改",
    "打分",
    "评分",
    "判分",
    "得分",
    "几分",
    "对不对",
    "对吗",
    "错在哪",
    "检查答案",
    "看看这道",
    "帮我看看",
    "这道题对",
)
_EXPLAIN_WORDS = (
    "为什么",
    "怎么解",
    "怎么做",
    "怎么算",
    "讲解",
    "解释",
    "思路",
    "步骤",
    "不会",
    "不懂",
    "看不懂",
    "推导",
    "原理",
    "是什么",
    "如何",
)
_GENERATE_WORDS = (
    "出题",
    "出几道",
    "来几道",
    "练习题",
    "再练",
    "变式",
    "同类题",
    "换一道",
    "出一道",
)
_SUPPORT_WORDS = ("计划", "安排", "方法", "建议", "怎么办", "鼓励", "坚持")

_RULES: tuple[tuple[Intent, tuple[str, ...], float], ...] = (
    (Intent.SUPPORT, _EMOTION_WORDS, 0.90),
    (Intent.GRADE, _GRADE_WORDS, 0.85),
    (Intent.EXPLAIN, _EXPLAIN_WORDS, 0.85),
    (Intent.GENERATE, _GENERATE_WORDS, 0.85),
    (Intent.SUPPORT, _SUPPORT_WORDS, 0.75),
)


def classify_intent(text: str) -> tuple[Intent, float, str | None]:
    """返回 (意图, 置信度, 命中词)；无命中时落到 SUPPORT。"""
    normalized = (text or "").strip()
    for intent, words, confidence in _RULES:
        for word in words:
            if word in normalized:
                return intent, confidence, word
    return Intent.SUPPORT, 0.40, None
