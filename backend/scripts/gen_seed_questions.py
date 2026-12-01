"""M0 造数脚本：生成可用于开发自测的题目种子数据。

用途：
- 为题库、组卷、阅卷提供结构化样例数据；
- 自带独立校验（不复用生成时的答案变量），确保答案可被重新推导。

注意：
- 产出为「开发自测种子」，quality_status=PENDING、review_status=UNREVIEWED，
  不能替代教研审校，也不计入 M0 的 800–1500 道验收题量。
"""

from __future__ import annotations

import csv
import os
import random
import re
import sys
from pathlib import Path

ROOT = Path(os.environ.get("EJQW_ROOT", Path(__file__).resolve().parents[2]))
KP_PATH = ROOT / "docs" / "data" / "knowledge_points.csv"
OUT_PATH = ROOT / "docs" / "data" / "questions_seed.csv"
SEED = 20261129
PER_TEMPLATE = 20

REQUIRED = [
    "question_id", "type", "stem", "options", "answer", "analysis",
    "difficulty", "kp_code", "kp_name", "source", "quality_status",
    "review_status", "created_at",
]


def load_kps() -> dict[str, dict]:
    with KP_PATH.open(encoding="utf-8-sig", newline="") as fh:
        rows = list(csv.DictReader(fh))
    kps = {row["kp_code"]: row for row in rows}
    if not kps:
        raise SystemExit("知识点词表为空")
    return kps


def build_equation(rng: random.Random) -> dict:
    a = rng.randint(2, 9)
    x = rng.randint(2, 12)
    b = rng.randint(1, 15)
    c = a * x + b
    return {
        "type": "CALC",
        "stem": f"解方程：{a}x + {b} = {c}",
        "answer": f"x={x}",
        "analysis": f"移项得 {a}x = {c} - {b} = {c - b}，两边同除以 {a}，得 x={x}。",
        "difficulty": 0.42 + rng.random() * 0.08,
        "kp_code": "KP-003",
    }


def build_bracket(rng: random.Random) -> dict:
    a = rng.randint(2, 6)
    x = rng.randint(2, 10)
    b = rng.randint(1, 8)
    c = a * (x + b)
    return {
        "type": "CALC",
        "stem": f"解方程：{a}(x + {b}) = {c}",
        "answer": f"x={x}",
        "analysis": f"两边同除以 {a}，得 x + {b} = {c // a}，移项得 x={x}。",
        "difficulty": 0.5 + rng.random() * 0.08,
        "kp_code": "KP-003",
    }


def build_poly(rng: random.Random) -> dict:
    a1, a2 = rng.randint(1, 5), rng.randint(1, 5)
    b1, b2 = rng.randint(1, 6), rng.randint(1, 6)
    A, B = a1 + a2, b1 + b2
    return {
        "type": "CALC",
        "stem": f"计算：({a1}x^2 + {b1}x) + ({a2}x^2 + {b2}x)",
        "answer": f"{A}x^2+{B}x",
        "analysis": f"合并同类项：二次项 {a1}+{a2}={A}，一次项 {b1}+{b2}={B}。",
        "difficulty": 0.45 + rng.random() * 0.1,
        "kp_code": "KP-007",
    }


def build_complement(rng: random.Random) -> dict:
    angle = rng.randint(10, 80)
    comp = 90 - angle
    return {
        "type": "FILL",
        "stem": f"一个角是 {angle}°，它的余角是多少度？",
        "answer": f"{comp}°",
        "analysis": f"互为余角的两个角之和为 90°，90° - {angle}° = {comp}°。",
        "difficulty": 0.32 + rng.random() * 0.08,
        "kp_code": "KP-011",
    }


def build_average(rng: random.Random) -> dict:
    avg = rng.randint(65, 95)
    nums = [rng.randint(55, 100) for _ in range(4)]
    last = avg * 5 - sum(nums)
    while not 55 <= last <= 100:
        nums = [rng.randint(55, 100) for _ in range(4)]
        last = avg * 5 - sum(nums)
    nums.append(last)
    rng.shuffle(nums)
    joined = "、".join(str(n) for n in nums)
    return {
        "type": "FILL",
        "stem": f"求这组数据的平均数：{joined}",
        "answer": f"{avg}",
        "analysis": f"五个数的和为 {avg * 5}，平均数 = {avg * 5} ÷ 5 = {avg}。",
        "difficulty": 0.36 + rng.random() * 0.08,
        "kp_code": "KP-013",
    }


BUILDERS = [build_equation, build_bracket, build_poly, build_complement, build_average]


def verify(item: dict) -> str | None:
    """独立重算答案；返回 None 表示通过，否则返回原因。"""
    stem, answer = item["stem"], item["answer"]

    m = re.fullmatch(r"解方程：(\d+)x \+ (\d+) = (\d+)", stem)
    if m:
        a, b, c = map(int, m.groups())
        return None if answer == f"x={(c - b) // a}" and (c - b) % a == 0 else "一元一次方程答案不符"

    m = re.fullmatch(r"解方程：(\d+)\(x \+ (\d+)\) = (\d+)", stem)
    if m:
        a, b, c = map(int, m.groups())
        return None if c % a == 0 and answer == f"x={c // a - b}" else "带括号方程答案不符"

    m = re.fullmatch(r"计算：\((\d+)x\^2 \+ (\d+)x\) \+ \((\d+)x\^2 \+ (\d+)x\)", stem)
    if m:
        a1, b1, a2, b2 = map(int, m.groups())
        return None if answer == f"{a1 + a2}x^2+{b1 + b2}x" else "整式加法答案不符"

    m = re.fullmatch(r"一个角是 (\d+)°，它的余角是多少度？", stem)
    if m:
        angle = int(m.group(1))
        return None if answer == f"{90 - angle}°" else "余角答案不符"

    m = re.fullmatch(r"求这组数据的平均数：([\d、]+)", stem)
    if m:
        nums = [int(n) for n in m.group(1).split("、")]
        return None if len(nums) == 5 and sum(nums) % 5 == 0 and answer == str(sum(nums) // 5) else "平均数答案不符"

    return "无法识别的题型，校验器需同步更新"


def main() -> int:
    if not KP_PATH.exists():
        raise SystemExit(f"找不到知识点词表：{KP_PATH}")

    kps = load_kps()
    rng = random.Random(SEED)
    items: list[dict] = []
    seen: set[str] = set()

    for builder in BUILDERS:
        made = 0
        guard = 0
        while made < PER_TEMPLATE:
            guard += 1
            if guard > PER_TEMPLATE * 50:
                raise SystemExit(f"模板 {builder.__name__} 生成重复过多")
            item = builder(rng)
            if item["stem"] in seen:
                continue
            seen.add(item["stem"])
            if item["kp_code"] not in kps:
                raise SystemExit(f"知识点不存在：{item['kp_code']}")
            item["difficulty"] = round(min(0.95, max(0.2, item["difficulty"])), 2)
            items.append(item)
            made += 1

    failures = []
    for index, item in enumerate(items, start=1):
        item["question_id"] = f"Q-SEED-{index:04d}"
        item["options"] = ""
        item["kp_name"] = kps[item["kp_code"]]["kp_name"]
        item["source"] = "AI"
        item["quality_status"] = "PENDING"
        item["review_status"] = "UNREVIEWED"
        item["created_at"] = "2026-11-29T00:00:00+08:00"
        reason = verify(item)
        if reason:
            failures.append((item["question_id"], reason))
        for field in REQUIRED:
            if item.get(field) is None or (field != "options" and str(item.get(field, "")).strip() == ""):
                failures.append((item["question_id"], f"字段为空：{field}"))

    if len({item["stem"] for item in items}) != len(items):
        failures.append(("ALL", "存在重复题干"))

    OUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    with OUT_PATH.open("w", encoding="utf-8-sig", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=REQUIRED, lineterminator="\n")
        writer.writeheader()
        writer.writerows(items)

    counts: dict[str, int] = {}
    for item in items:
        counts[item["kp_code"]] = counts.get(item["kp_code"], 0) + 1

    print(f"输出文件：{OUT_PATH}")
    print(f"题目总数：{len(items)}")
    print(f"知识点分布：{counts}")
    print(f"校验失败：{len(failures)}")

    for qid, reason in failures[:10]:
        print(f"  - {qid}: {reason}")

    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
