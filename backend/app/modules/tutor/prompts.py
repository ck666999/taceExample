"""提示词与离线兜底：模型未接入时也必须给出确定、可审计的引导式回复。

约束：
- 不代写作业，只给思路、步骤与下一步问题；
- 不编造教材页码、题目出处；不确定就明确说明；
- 离线兜底输出带「离线示例模式」标识，便于识别。
"""

from app.modules.tutor.schemas import ChatMode, Intent

SYSTEM_PROMPT = """你是「智教小E」，面向中小学生的教学助手。
要求：
1. 只围绕学习内容回答，不代写作业、不直接给出整份作业答案；
2. 先讲思路，再给关键步骤，最后用一个问题引导学生自己完成；
3. 遇到情绪困扰先共情，再给出可执行的小步骤；
4. 不编造教材页码或题目来源，不确定时明确说明。"""

_GRADE_HINT = "你先把完整解答步骤发给我，我按步骤标出对错和可改进的地方。"

_LOCAL_TEMPLATES: dict[Intent, str] = {
    Intent.EXPLAIN: (
        "（离线示例模式）这道题可以按三步拆开看：\n"
        "1. 先把已知条件和要求的量列清楚；\n"
        "2. 找到把它们联系起来的公式或定理；\n"
        "3. 代入、计算并检查单位与范围。\n"
        "你先试着写出第一步，我再根据你的写法给出下一步提示。"
    ),
    Intent.GRADE: (
        "（离线示例模式）我可以帮你按步骤核对，但不会直接替你重写。\n"
        f"{_GRADE_HINT}\n"
        "重点检查：条件是否用全、计算是否有跳步、结论是否回答了题目所问。"
    ),
    Intent.GENERATE: (
        "（离线示例模式）我先给你一个同类型的练习方向：\n"
        "保持当前知识点不变，把已知条件里的一个数值改成需要先求出的量。\n"
        "你可以先写出解题框架，我来帮你判断思路是否可行；确认后再换难度。"
    ),
    Intent.SUPPORT: (
        "（离线示例模式）听起来你现在有些压力，先不用急着刷题。\n"
        "可以先把今天要做的内容缩到最小：只完成一道最熟悉的题，做完再决定下一步。\n"
        "你愿意先说说最卡住你的是哪一部分吗？"
    ),
}

_DIRECT_HINT = "如果你希望我直接讲结论，可以切换到「直接回答」模式。"


def local_answer(
    intent: Intent,
    *,
    mode: ChatMode = ChatMode.GUIDED,
    grade: str | None = None,
    subject: str | None = None,
) -> str:
    """模型未接入时的确定性回复，不访问网络。"""
    parts = [f"（{grade or '当前年级'}·{subject or '通用'}）"]
    parts.append(_LOCAL_TEMPLATES.get(intent, _LOCAL_TEMPLATES[Intent.SUPPORT]))
    if mode == ChatMode.DIRECT:
        parts.append(_DIRECT_HINT)
    return "\n".join(parts)


def build_messages(
    *,
    intent: Intent,
    text: str,
    history: list[dict[str, str]],
    grade: str | None,
    subject: str | None,
    mode: ChatMode,
) -> list[dict[str, str]]:
    """组装模型输入：系统提示 + 最近历史 + 当前问题。"""
    context = (
        f"当前意图：{intent.value}；年级：{grade or '未提供'}；"
        f"学科：{subject or '未提供'}；模式：{mode.value}。"
    )
    messages = [{"role": "system", "content": f"{SYSTEM_PROMPT}\n{context}"}]
    messages.extend(history[-6:])
    messages.append({"role": "user", "content": text})
    return messages
