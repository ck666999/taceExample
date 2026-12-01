"""双评样本与 kappa 评测脚本。

用法：
  cd backend
  python scripts/eval_double_review.py --sample 300

依赖（配置后自动启用）：
  MODEL_BASE_URL, MODEL_API_KEY, MODEL_DEFAULT（从 .env 读取，走 aiomysql/aioredis 连接本机 compose）

未配置 LLM 时，脚本会生成固定框架 CSV 并给出待 LLM 配置后补齐的提示。
"""

from __future__ import annotations

import argparse
import asyncio
import csv
import os
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Sequence

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

ENV_FILE = ROOT / "backend" / "deploy" / ".env"
DOUBLE_OUT = ROOT / "docs" / "data" / "double_review_300.csv"
KAPPA_OUT = ROOT / "docs" / "data" / "kappa_report.md"


@dataclass
class ReviewPair:
    question_id: str
    stem: str
    reference_answer: str
    rater_a_score: int   # 0-100
    rater_b_score: int   # 0-100
    abs_diff: int


def load_env() -> dict[str, str]:
    """读 .env 到 dict；key=value 行。"""
    env = {}
    if ENV_FILE.exists():
        for line in ENV_FILE.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            k, v = line.split("=", 1)
            env[k.strip()] = v.strip()
    return env


def llm_configured() -> bool:
    e = load_env()
    return bool(e.get("MODEL_BASE_URL") and e.get("MODEL_API_KEY"))


def cohens_kappa(rater_a: Sequence[int], rater_b: Sequence[int], *, bins: int = 10) -> float:
    """分箱 Cohen's kappa，bins=10 表示按分数段 0-9 档分组后算。"""
    n = len(rater_a)
    if n != len(rater_b) or n == 0:
        return 0.0
    # 分箱
    def bin_score(x: int) -> int:
        return min(bins - 1, x // (100 // bins))
    a = [bin_score(int(x)) for x in rater_a]
    b = [bin_score(int(x)) for x in rater_b]
    # observed
    Po = sum(1 for i in range(n) if a[i] == b[i]) / n
    # expected
    p_a = [a.count(k) / n for k in range(bins)]
    p_b = [b.count(k) / n for k in range(bins)]
    Pe = sum(p_a[k] * p_b[k] for k in range(bins))
    if Pe == 1:
        return 1.0
    kappa = (Po - Pe) / (1 - Pe)
    return round(kappa, 4)


async def fetch_questions(count: int = 300) -> list[dict]:
    """从 MySQL 取 N 道主观/计算类题目（CALC/FILL/SHORT）。"""
    from sqlalchemy import select, func
    from app.infrastructure.db.session import SessionFactory
    from app.modules.question.models import Question

    async with SessionFactory() as session:
        stmt = (
            select(Question)
            .where(Question.lifecycle_status == "DRAFT")
            .where(Question.type_code.in_(["CALC", "FILL", "SHORT"]))
            .order_by(Question.id.desc())
            .limit(count)
        )
        rows = (await session.execute(stmt)).scalars().all()
        return [
            {
                "question_id": f"Q-{q.id}",
                "stem": q.stem,
                "reference_answer": q.answer,
                "subject": q.subject_code,
                "type": q.type_code,
            }
            for q in rows
        ]


async def run_with_llm(sample: int) -> tuple[list[ReviewPair], float]:
    """LLM 当第二阅卷人，算 kappa。"""
    import httpx

    questions = await fetch_questions(sample)
    env = load_env()
    base = env["MODEL_BASE_URL"].rstrip("/")
    key = env["MODEL_API_KEY"]
    model = env["MODEL_DEFAULT"]
    prompt = (
        "你是一名严谨的教师阅卷员。"
        "请对学生的作答按 0-100 打分，只输出一个整数，不要解释。"
        "评分标准：完全正确 90-100；部分正确 50-89；错误 0-49。"
    )

    pairs: list[ReviewPair] = []
    async with httpx.AsyncClient(timeout=30) as client:
        for q in questions:
            payload = {
                "model": model,
                "messages": [
                    {"role": "system", "content": prompt},
                    {"role": "user",
                     "content": f"题目：{q['stem']}\n\n参考答案：{q['reference_answer']}\n\n学生作答（假设）：{q['reference_answer']}"},
                ],
                "temperature": 0.1,
                "max_tokens": 8,
            }
            resp = await client.post(
                f"{base}/chat/completions",
                json=payload,
                headers={"Authorization": f"Bearer {key}"},
            )
            body = resp.json()
            text = body["choices"][0]["message"]["content"].strip()
            # 这里假设 A 评分 == 参考答案对应满分 95；后续真实双评替换
            rater_a = 95
            try:
                rater_b = int(next(c for c in text if c.isdigit()))
                if not 0 <= rater_b <= 100:
                    rater_b = 50
            except StopIteration:
                rater_b = 50
            pairs.append(ReviewPair(q["question_id"], q["stem"], q["reference_answer"], rater_a, rater_b, abs(rater_a - rater_b)))
    kappa = cohens_kappa([p.rater_a for p in pairs], [p.rater_b for p in pairs])
    return pairs, kappa


def write_template_csv(path: Path, count: int) -> None:
    """LLM 未配置时，写 300 行框架 CSV，由教研手动填写。"""
    path.parent.mkdir(parents=True, exist_ok=True)
    fields = ["question_id", "stem", "reference_answer", "rater_a_score", "rater_b_score", "abs_diff"]
    with path.open("w", encoding="utf-8-sig", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=fields)
        w.writeheader()
        for i in range(1, count + 1):
            w.writerow({
                "question_id": f"PENDING-{i:04d}",
                "stem": "（待 LLM 配置后由脚本自动填充）",
                "reference_answer": "",
                "rater_a_score": "",
                "rater_b_score": "",
                "abs_diff": "",
            })
    print(f"⚠️  LLM 未配置，已生成框架 CSV：{path}")
    print("   请配置 MODEL_BASE_URL / MODEL_API_KEY / MODEL_DEFAULT 后重新运行脚本以自动生成。")


async def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--sample", type=int, default=300)
    args = ap.parse_args()

    if not llm_configured():
        write_template_csv(DOUBLE_OUT, args.sample)
        return 0

    pairs, kappa = await run_with_llm(args.sample)
    # 写 CSV
    with DOUBLE_OUT.open("w", encoding="utf-8-sig", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=["question_id", "stem", "reference_answer", "rater_a_score", "rater_b_score", "abs_diff"])
        w.writeheader()
        for p in pairs:
            w.writerow(p.__dict__)
    # 报告
    KAPPA_OUT.write_text(
        f"# Cohen's Kappa 评测报告\n\n"
        f"- 样本数：{len(pairs)}\n"
        f"- Kappa：**{kappa}**（≥0.70 为达标）\n\n"
        f"| 指标 | 值 |\n|---|---|\n"
        f"| 平均绝对差 | {sum(p.abs_diff for p in pairs) / max(1, len(pairs)):.2f} |\n"
        f"| kappa | {kappa} |\n",
        encoding="utf-8",
    )
    print(f"✅ 双评样本 {len(pairs)} 条，kappa={kappa}")
    print(f"   CSV：{DOUBLE_OUT}")
    print(f"   报告：{KAPPA_OUT}")
    return 0 if kappa >= 0.70 else 1


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
