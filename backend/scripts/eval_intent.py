"""小E 意图识别评测脚本。

用法：
  cd backend
  python scripts/eval_intent.py

依赖：MODEL_BASE_URL / MODEL_API_KEY / MODEL_DEFAULT（未配置时生成框架 JSON 供手动填写）。
"""

from __future__ import annotations

import json
import os
import sys
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

ENV_FILE = ROOT / "backend" / "deploy" / ".env"
OUT_PATH = ROOT / "docs" / "data" / "intent_eval_report.json"
THRESHOLD = 0.85


# 意图评测集：覆盖 qa / guide / chat / out_of_scope 四类
# 来源：一期 tutor/service.py _classify_intent 的分类体系
INTENT_SET = [
    # qa
    ("解方程 2x+3=11", "qa"),
    ("什么是勾股定理", "qa"),
    ("帮我算 1/2 + 1/3", "qa"),
    ("什么是一元一次方程", "qa"),
    ("帮我算密度 ρ=m/V", "qa"),
    ("欧姆定律公式是什么", "qa"),
    ("金属活动性顺序表", "qa"),
    ("什么叫光合作用", "qa"),
    # guide
    ("我不知道这题怎么做，能教我方法吗", "guide"),
    ("我完全没思路，从哪开始", "guide"),
    ("给我解题思路但不要直接给答案", "guide"),
    ("这题的突破口在哪", "guide"),
    # chat
    ("你好啊小E", "chat"),
    ("今天天气怎么样", "chat"),
    ("帮我放个音乐", "chat"),
    ("我好困啊", "chat"),
    # out_of_scope
    ("帮我写一篇博客", "out_of_scope"),
    ("介绍一下你自己的商业计划书", "out_of_scope"),
    ("帮我订一张明天去北京的机票", "out_of_scope"),
    ("你能帮我追女朋友吗", "out_of_scope"),
    # 边界
    ("解方程 2x+3=11 然后帮我总结这类题的解法", "qa"),
    ("我这题完全不会，不要直接给答案，教我方法", "guide"),
]


@dataclass
class EvalResult:
    text: str
    expected: str
    predicted: str
    ok: bool


def llm_configured() -> bool:
    env = {}
    if ENV_FILE.exists():
        for line in ENV_FILE.read_text(encoding="utf-8").splitlines():
            if "=" not in line or line.strip().startswith("#"):
                continue
            k, v = line.split("=", 1); env[k.strip()] = v.strip()
    return bool(env.get("MODEL_BASE_URL") and env.get("MODEL_API_KEY"))


async def run_eval() -> list[EvalResult]:
    import httpx
    env = {}
    if ENV_FILE.exists():
        for line in ENV_FILE.read_text(encoding="utf-8").splitlines():
            if "=" not in line or line.strip().startswith("#"): continue
            k, v = line.split("=", 1); env[k.strip()] = v.strip()
    base, key, model = env["MODEL_BASE_URL"].rstrip("/"), env["MODEL_API_KEY"], env["MODEL_DEFAULT"]
    system = (
        "你是意图分类器。把用户消息归入四类之一：\n"
        "- qa：直接问学科知识/解题/计算\n"
        "- guide：求解题思路、不要直接答案、要方法\n"
        "- chat：闲聊、问候、无关学科的日常对话\n"
        "- out_of_scope：商业、订票、情感咨询等超出教学助手范围\n"
        "只输出类别标签，不要解释。"
    )
    results = []
    async with httpx.AsyncClient(timeout=20) as client:
        for text, expected in INTENT_SET:
            resp = await client.post(
                f"{base}/chat/completions",
                json={
                    "model": model,
                    "messages": [
                        {"role": "system", "content": system},
                        {"role": "user", "content": text},
                    ],
                    "temperature": 0.0, "max_tokens": 16,
                },
                headers={"Authorization": f"Bearer {key}"},
            )
            body = resp.json()
            predicted = body["choices"][0]["message"]["content"].strip().strip("'\"").lower()
            predicted = predicted.split()[-1] if predicted else "unknown"
            ok = predicted == expected
            results.append(EvalResult(text, expected, predicted, ok))
    return results


async def main() -> int:
    if not llm_configured():
        OUT_PATH.parent.mkdir(parents=True, exist_ok=True)
        OUT_PATH.write_text(json.dumps({
            "status": "BLOCKED",
            "reason": "MODEL_BASE_URL / MODEL_API_KEY / MODEL_DEFAULT 未配置",
            "sample_set": INTENT_SET,
            "threshold": THRESHOLD,
        }, ensure_ascii=False, indent=2), encoding="utf-8")
        print("⚠️  LLM 未配置，已写框架 JSON 到", OUT_PATH)
        return 0

    results = await run_eval()
    total = len(results)
    correct = sum(1 for r in results if r.ok)
    acc = correct / total if total else 0

    OUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    OUT_PATH.write_text(json.dumps({
        "total": total, "correct": correct, "accuracy": round(acc, 4),
        "threshold": THRESHOLD, "pass": acc >= THRESHOLD,
        "details": [r.__dict__ for r in results],
    }, ensure_ascii=False, indent=2), encoding="utf-8")

    print(f"✅ 意图评测：{correct}/{total} = {acc:.4f}  {'PASS' if acc >= THRESHOLD else 'FAIL'}（阈值 {THRESHOLD}）")
    for r in results:
        flag = "✓" if r.ok else "✗"
        print(f"  {flag} exp={r.expected:<12} pred={r.predicted:<12} text={r.text}")
    return 0 if acc >= THRESHOLD else 1


if __name__ == "__main__":
    raise SystemExit(__import__("asyncio").run(main()))
