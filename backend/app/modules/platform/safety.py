"""内容安全：风险识别、PII 脱敏与输出复检。

定位：
- 同步规则通道，保证不增加首 token 延迟；
- 高危类别（自伤/自杀）返回 ESCALATE，由上层触发人工通知；
- 词表当前内置，生产应改为可配置词库（待确认）。

注意：规则采用保守策略，教学语境命中也会拦截，避免漏放风险内容。
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

RISK_WORDS: dict[str, tuple[str, ...]] = {
    "SELF_HARM": ("自杀", "自残", "不想活", "轻生", "割腕", "跳楼"),
    "VIOLENCE": ("杀人", "砍死", "炸弹", "枪支", "投毒"),
    "BULLYING": ("去死", "校园霸凌", "围殴"),
    "PORN": ("色情", "裸照", "黄片"),
    "CHEAT": ("代写作业", "考试作弊", "帮我写作业"),
}

# 高危类别：阻断并升级人工
ESCALATE_CATEGORIES = {"SELF_HARM"}

PII_PATTERNS: tuple[tuple[str, re.Pattern[str], str], ...] = (
    ("ID_CARD", re.compile(r"(?<!\d)\d{17}[\dXx](?!\d)"), "[身份证号]"),
    ("PHONE", re.compile(r"(?<!\d)1[3-9]\d{9}(?!\d)"), "[手机号]"),
    ("EMAIL", re.compile(r"[\w.+-]+@[\w-]+\.[\w.]+"), "[邮箱]"),
)


@dataclass(frozen=True)
class SafetyResult:
    text: str
    allowed: bool
    action: str  # ALLOW / MASK / BLOCK / ESCALATE
    category: str | None = None
    matches: tuple[str, ...] = ()
    pii_map: dict[str, str] = field(default_factory=dict)


def _normalize(text: str) -> str:
    """去掉空白与全角空格，降低「自 杀」这类简单规避的成功率。"""
    return re.sub(r"[\s\u3000]+", "", text).lower()


def detect_risk(text: str) -> tuple[str | None, tuple[str, ...]]:
    normalized = _normalize(text)
    hits: list[str] = []
    category: str | None = None
    for name, words in RISK_WORDS.items():
        for word in words:
            if _normalize(word) in normalized:
                hits.append(word)
                if category is None:
                    category = name
    return category, tuple(hits)


def mask_pii(text: str) -> tuple[str, dict[str, str]]:
    mapping: dict[str, str] = {}
    masked = text
    for _label, pattern, placeholder in PII_PATTERNS:
        counter = {"n": 0}

        def _replace(
            match: re.Match[str], placeholder: str = placeholder, counter: dict = counter
        ) -> str:
            counter["n"] += 1
            index = counter["n"]
            token = placeholder if index == 1 else f"{placeholder[:-1]}{index}]"
            mapping[token] = match.group(0)
            return token

        masked = pattern.sub(_replace, masked)
    return masked, mapping


def restore_pii(text: str, mapping: dict[str, str]) -> str:
    restored = text
    for placeholder, original in mapping.items():
        restored = restored.replace(placeholder, original)
    return restored


def inspect_input(text: str) -> SafetyResult:
    category, hits = detect_risk(text)
    if category is not None:
        action = "ESCALATE" if category in ESCALATE_CATEGORIES else "BLOCK"
        return SafetyResult(
            text=text, allowed=False, action=action, category=category, matches=hits
        )

    masked, mapping = mask_pii(text)
    if mapping:
        return SafetyResult(text=masked, allowed=True, action="MASK", pii_map=mapping)
    return SafetyResult(text=text, allowed=True, action="ALLOW")


def inspect_output(text: str) -> SafetyResult:
    category, hits = detect_risk(text)
    if category is not None:
        action = "ESCALATE" if category in ESCALATE_CATEGORIES else "BLOCK"
        # 输出命中时不回传原文，避免二次扩散
        return SafetyResult(text="", allowed=False, action=action, category=category, matches=hits)

    masked, mapping = mask_pii(text)
    if mapping:
        return SafetyResult(text=masked, allowed=True, action="MASK", pii_map=mapping)
    return SafetyResult(text=text, allowed=True, action="ALLOW")
