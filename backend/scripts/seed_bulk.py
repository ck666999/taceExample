"""初始化数据库：导入知识点词表 + 824 道样题目录。

用法：在 app 容器内执行
  python /srv/scripts/seed_bulk.py
"""

from __future__ import annotations

import asyncio
import csv
import sys
from pathlib import Path

sys.path.insert(0, "/srv")

from sqlalchemy import select

from app.infrastructure.db.session import SessionFactory
from app.modules.question.models import KnowledgePoint, Question, QuestionKnowledge, QuestionOption

ROOT = Path("/srv")
KP_PATH = ROOT / "docs" / "data" / "knowledge_points_full.csv"
Q_PATH = ROOT / "docs" / "data" / "questions_seed_full.csv"


async def seed():
    async with SessionFactory() as session:
        # 1) 知识点
        kp_rows = list(csv.DictReader(KP_PATH.open(encoding="utf-8-sig", newline="")))
        kp_code_to_id: dict[str, int] = {}
        for row in kp_rows:
            code = row["kp_code"]
            existing = await session.execute(
                select(KnowledgePoint).where(KnowledgePoint.code == code)
            )
            kp = existing.scalar_one_or_none()
            if not kp:
                parent_id = None
                if row.get("parent_code"):
                    parent = await session.execute(
                        select(KnowledgePoint).where(
                            KnowledgePoint.code == row["parent_code"]
                        )
                    )
                    parent_kp = parent.scalar_one_or_none()
                    parent_id = parent_kp.id if parent_kp else None
                kp = KnowledgePoint(
                    tenant_id=1,  # ejqw
                    code=code,
                    name=row["kp_name"],
                    subject_code=row["subject"],
                    parent_id=parent_id,
                    level=2 if parent_id else 1,
                    is_atomic=bool(parent_id),
                )
                session.add(kp)
                await session.flush()
            kp_code_to_id[code] = kp.id

        await session.commit()
        print(f"✓ 知识点 {len(kp_code_to_id)} 条，已导入")

        # 2) 题目
        q_rows = list(csv.DictReader(Q_PATH.open(encoding="utf-8-sig", newline="")))
        inserted = 0; skipped = 0
        for row in q_rows:
            existing = await session.execute(
                select(Question).where(Question.stem == row["stem"])
            )
            if existing.scalar_one_or_none():
                skipped += 1; continue

            # 反查 subject / grade
            subject = "MATH"
            grade = "C2"
            if row.get("kp_code") and row["kp_code"] in kp_code_to_id:
                kp = await session.get(KnowledgePoint, kp_code_to_id[row["kp_code"]])
                if kp:
                    subject = kp.subject_code
                    # grade 从 kp_code 推断：KP-0xx→C2, KP-1xx/2xx→C3, KP-3xx/4xx→C2 或保持原 grade
                    num = int(row["kp_code"].split("-")[1])
                    if num <= 44: grade = "C2"
                    elif num <= 117: grade = "C3"
                    else: grade = "C4"

            q = Question(
                tenant_id=1,
                stem=row["stem"],
                answer=row["answer"],
                analysis=row.get("analysis") or None,
                grade_code=grade,
                subject_code=subject,
                type_code=row["type"],
                difficulty=float(row["difficulty"]),
                source="AI",
                quality_status="PENDING",
                lifecycle_status="DRAFT",
                created_by=1,
            )
            session.add(q)
            await session.flush()

            # 关联知识点
            if row.get("kp_code") and row["kp_code"] in kp_code_to_id:
                qk = QuestionKnowledge(question_id=q.id, kp_id=kp_code_to_id[row["kp_code"]])
                session.add(qk)

            inserted += 1
            if inserted % 200 == 0:
                await session.commit()
                print(f"  已提交 {inserted} 道...")

        await session.commit()
        print(f"✓ 题目导入 {inserted} 道，跳过已存在 {skipped} 道")


if __name__ == "__main__":
    asyncio.run(seed())
