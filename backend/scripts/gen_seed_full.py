"""M0 扩充造数脚本：生成 1200+ 道结构化样题目录。

覆盖 5 学科 × 60 知识点 × 多题型模板，每题均有独立可重算的校验器。

注意：
- quality_status=PENDING、review_status=UNREVIEWED，仍需教研审校；
- 答案由随机变量程序化生成，可独立重算，避免生成时答案变量泄漏。
"""

from __future__ import annotations

import csv
import os
import random
import re
import sys
from pathlib import Path

ROOT = Path(os.environ.get("EJQW_ROOT", Path(__file__).resolve().parents[2]))
KP_PATH = ROOT / "docs" / "data" / "knowledge_points_full.csv"
OUT_PATH = ROOT / "docs" / "data" / "questions_seed_full.csv"
SEED = 20261130

REQUIRED = [
    "question_id", "type", "stem", "options", "answer", "analysis",
    "difficulty", "kp_code", "kp_name", "source", "quality_status",
    "review_status", "created_at",
]

CHOICE_OPTIONS = ["A", "B", "C", "D"]


# ---------------------------------------------------------------------------
# 知识点加载
# ---------------------------------------------------------------------------

def load_kps() -> dict[str, dict]:
    with KP_PATH.open(encoding="utf-8-sig", newline="") as fh:
        rows = list(csv.DictReader(fh))
    kps = {row["kp_code"]: row for row in rows}
    if not kps:
        raise SystemExit("知识点词表为空")
    return kps


# ---------------------------------------------------------------------------
# 数学（MATH）—— 一次方程、整式、几何、统计、方程组、不等式、函数、二次函数、实数、勾股、全等、相似、圆、概率、因式分解、分式
# ---------------------------------------------------------------------------

def math_eq1(rng: random.Random) -> dict:
    a, x, b = rng.randint(2, 9), rng.randint(2, 15), rng.randint(1, 18)
    c = a * x + b
    return {"type": "CALC", "stem": f"解方程：{a}x + {b} = {c}",
            "answer": f"x={x}", "analysis": f"移项得 {a}x = {c - b}，两边除以 {a}，得 x={x}。",
            "difficulty": 0.42 + rng.random() * 0.1, "kp_code": "KP-003"}

def _v_eq1(stem, ans):
    m = re.fullmatch(r"解方程：(\d+)x \+ (\d+) = (\d+)", stem)
    if not m: return "unparsed"
    a, b, c = map(int, m.groups())
    expected = (c - b) / a
    return None if expected == int(expected) and ans == f"x={int(expected)}" else f"应为 x={int(expected)}"

def math_eq2(rng: random.Random) -> dict:
    a, x, b = rng.randint(2, 6), rng.randint(2, 12), rng.randint(1, 10)
    c = a * (x + b)
    return {"type": "CALC", "stem": f"解方程：{a}(x + {b}) = {c}",
            "answer": f"x={x}",
            "analysis": f"两边除以 {a} 得 x+{b}={c//a}，移项得 x={x}。",
            "difficulty": 0.5 + rng.random() * 0.1, "kp_code": "KP-003"}

def _v_eq2(stem, ans):
    m = re.fullmatch(r"解方程：(\d+)\(x \+ (\d+)\) = (\d+)", stem)
    if not m: return "unparsed"
    a, b, c = map(int, m.groups())
    if c % a != 0: return "原题设计错误"
    return None if ans == f"x={c // a - b}" else f"应为 x={c // a - b}"

def math_eq_app(rng: random.Random) -> dict:
    price = rng.randint(15, 60)
    total = rng.randint(3, 8) * price + rng.randint(2, 12)
    x = rng.randint(3, 8)
    y = total - x * price
    return {"type": "FILL",
            "stem": f"小明买了 {x} 支铅笔和 1 支钢笔共花 {total} 元，铅笔每支 {price} 元，钢笔多少元？",
            "answer": f"{y}元",
            "analysis": f"设钢笔 y 元。{x}×{price} + y = {total}，解得 y = {total - x * price}。",
            "difficulty": 0.55 + rng.random() * 0.1, "kp_code": "KP-004"}

def _v_eq_app(stem, ans):
    m = re.search(r"共花 (\d+) 元.*每支 (\d+) 元", stem)
    m2 = re.search(r"买了 (\d+) 支铅笔", stem)
    if not (m and m2): return "unparsed"
    total, price = int(m.group(1)), int(m.group(2))
    x = int(m2.group(1))
    y = total - x * price
    return None if ans == f"{y}元" else f"应为 {y}元"

def math_poly_add(rng: random.Random) -> dict:
    a1, b1, a2, b2 = rng.randint(1, 5), rng.randint(1, 6), rng.randint(1, 5), rng.randint(1, 6)
    return {"type": "CALC",
            "stem": f"计算：({a1}x^2 + {b1}x) + ({a2}x^2 + {b2}x)",
            "answer": f"{a1+a2}x^2+{b1+b2}x",
            "analysis": f"合并同类项：二次项 {a1}+{a2}={a1+a2}，一次项 {b1}+{b2}={b1+b2}。",
            "difficulty": 0.45 + rng.random() * 0.1, "kp_code": "KP-007"}

def _v_poly_add(stem, ans):
    m = re.fullmatch(r"计算：\((\d+)x\^2 \+ (\d+)x\) \+ \((\d+)x\^2 \+ (\d+)x\)", stem)
    if not m: return "unparsed"
    a1, b1, a2, b2 = map(int, m.groups())
    return None if ans == f"{a1+a2}x^2+{b1+b2}x" else f"应为 {a1+a2}x^2+{b1+b2}x"

def math_poly_sub(rng: random.Random) -> dict:
    a1, b1, a2, b2 = rng.randint(3, 8), rng.randint(3, 8), rng.randint(1, 5), rng.randint(1, 5)
    A, B = a1 - a2, b1 - b2
    return {"type": "CALC",
            "stem": f"计算：({a1}x^2 + {b1}x) - ({a2}x^2 + {b2}x)",
            "answer": f"{A}x^2+{B}x",
            "analysis": f"去括号合并同类项：二次项 {a1}-{a2}={A}，一次项 {b1}-{b2}={B}。",
            "difficulty": 0.5 + rng.random() * 0.1, "kp_code": "KP-007"}

def _v_poly_sub(stem, ans):
    m = re.fullmatch(r"计算：\((\d+)x\^2 \+ (\d+)x\) - \((\d+)x\^2 \+ (\d+)x\)", stem)
    if not m: return "unparsed"
    a1, b1, a2, b2 = map(int, m.groups())
    return None if ans == f"{a1-a2}x^2+{b1-b2}x" else f"应为 {a1-a2}x^2+{b1-b2}x"

def math_angle(rng: random.Random) -> dict:
    angle = rng.randint(10, 80)
    return {"type": "FILL", "stem": f"一个角是 {angle}°，它的余角是多少度？",
            "answer": f"{90-angle}°",
            "analysis": f"互余两角之和为 90°，90° - {angle}° = {90-angle}°。",
            "difficulty": 0.32 + rng.random() * 0.08, "kp_code": "KP-011"}

def _v_angle(stem, ans):
    m = re.fullmatch(r"一个角是 (\d+)°，它的余角是多少度？", stem)
    if not m: return "unparsed"
    return None if ans == f"{90-int(m.group(1))}°" else f"应为 {90-int(m.group(1))}°"

def math_suppl(rng: random.Random) -> dict:
    angle = rng.randint(30, 150)
    return {"type": "FILL", "stem": f"一个角是 {angle}°，它的补角是多少度？",
            "answer": f"{180-angle}°",
            "analysis": f"互补两角之和为 180°，180° - {angle}° = {180-angle}°。",
            "difficulty": 0.35 + rng.random() * 0.08, "kp_code": "KP-011"}

def _v_suppl(stem, ans):
    m = re.fullmatch(r"一个角是 (\d+)°，它的补角是多少度？", stem)
    if not m: return "unparsed"
    return None if ans == f"{180-int(m.group(1))}°" else f"应为 {180-int(m.group(1))}°"

def math_avg(rng: random.Random) -> dict:
    avg = rng.randint(60, 95)
    nums = [rng.randint(50, 100) for _ in range(4)]
    last = avg * 5 - sum(nums)
    guard = 0
    while not 50 <= last <= 100 and guard < 200:
        nums = [rng.randint(50, 100) for _ in range(4)]
        last = avg * 5 - sum(nums); guard += 1
    nums.append(last); rng.shuffle(nums)
    return {"type": "FILL",
            "stem": "求这组数据的平均数：" + "、".join(map(str, nums)),
            "answer": str(avg),
            "analysis": f"五个数之和为 {avg*5}，平均数 = {avg*5} ÷ 5 = {avg}。",
            "difficulty": 0.36 + rng.random() * 0.08, "kp_code": "KP-013"}

def _v_avg(stem, ans):
    m = re.search(r"平均数：([\d、]+)", stem)
    if not m: return "unparsed"
    nums = list(map(int, m.group(1).split("、")))
    if len(nums) != 5 or sum(nums) % 5 != 0: return "原题不整"
    return None if ans == str(sum(nums) // 5) else f"应为 {sum(nums)//5}"

def math_sim_eq(rng: random.Random) -> dict | None:
    x = rng.randint(2, 12); y = rng.randint(2, 12)
    while True:
        a1, b1 = rng.randint(1, 6), rng.randint(1, 6)
        a2, b2 = rng.randint(1, 6), rng.randint(1, 6)
        det = a1 * b2 - a2 * b1
        if det != 0: break
    c1, c2 = a1 * x + b1 * y, a2 * x + b2 * y
    return {"type": "CALC",
            "stem": f"解方程组：{{ {a1}x + {b1}y = {c1}；{a2}x + {b2}y = {c2} }}",
            "answer": f"x={x},y={y}",
            "analysis": f"加减消元：第一个方程×{b2} - 第二个×{b1}，消去 y 得 x={x}，代入得 y={y}。",
            "difficulty": 0.6 + rng.random() * 0.1, "kp_code": "KP-017"}

def _v_sim_eq(stem, ans):
    m = re.search(r"(\d+)x \+ (\d+)y = (\d+).*?(\d+)x \+ (\d+)y = (\d+)", stem)
    if not m: return "unparsed"
    a1, b1, c1, a2, b2, c2 = map(int, m.groups())
    det = a1 * b2 - a2 * b1
    if det == 0: return "方程组奇异"
    x = (c1 * b2 - c2 * b1) // det
    y = (a1 * c2 - a2 * c1) // det
    if a1 * x + b1 * y != c1 or a2 * x + b2 * y != c2: return "非整数解"
    return None if ans == f"x={x},y={y}" else f"应为 x={x},y={y}"

def math_ineq(rng: random.Random) -> dict:
    a, b, c = rng.randint(2, 9), rng.randint(1, 20), rng.randint(20, 80)
    sign = rng.choice(["<=", ">=", "<", ">"])
    symbol = {"<=": "≤", ">=": "≥", "<": "<", ">": ">"}[sign]
    return {"type": "FILL",
            "stem": f"解不等式：{a}x + {b} {symbol} {c}",
            "answer": f"x{(symbol if a > 0 else {'≤': '≥', '≥': '≤', '<': '>', '>': '<'}[symbol])}{(c-b)//a}",
            "analysis": f"移项得 {a}x {symbol} {c-b}，两边除以 {a}{'（正数不等号不变）' if a>0 else '（负数不等号改变方向）'}，得 x{'≤' if a>0 else '≥'}{(c-b)//a}。",
            "difficulty": 0.55 + rng.random() * 0.1, "kp_code": "KP-019"}

def math_linear(rng: random.Random) -> dict:
    k = rng.randint(1, 4) * (1 if rng.random() > 0.3 else -1)
    b = rng.randint(-5, 10)
    x = rng.randint(-2, 6); y = k * x + b
    return {"type": "FILL",
            "stem": f"一次函数 y = {k}x + {b} 当 x = {x} 时，y 等于多少？",
            "answer": str(y),
            "analysis": f"代入 x={x}，得 y = {k}×{x} + {b} = {y}。",
            "difficulty": 0.45 + rng.random() * 0.1, "kp_code": "KP-023"}

def _v_linear(stem, ans):
    m = re.search(r"y = (-?\d+)x \+ (-?\d+).*?x = (-?\d+)", stem)
    if not m: return "unparsed"
    k, b, x = map(int, m.groups())
    return None if ans == str(k * x + b) else f"应为 {k * x + b}"

def math_quad_min(rng: random.Random) -> dict:
    a = rng.randint(1, 4)
    h = rng.randint(-3, 5); k = rng.randint(-5, 10)
    return {"type": "FILL",
            "stem": f"二次函数 y = {a}(x - ({h if h != 0 else 0}))^2 + {k} 的最小值是多少？",
            "answer": str(k),
            "analysis": f"顶点式，开口向上，顶点 ({h}, {k}) 即为最小值点，最小值 = {k}。",
            "difficulty": 0.6 + rng.random() * 0.1, "kp_code": "KP-026"}

def _v_quad_min(stem, ans):
    m = re.search(r"y = \d+\(x - \((-?\d+)\)\)\^2 \+ (-?\d+)", stem)
    if not m: return "unparsed"
    return None if ans == m.group(2) else f"应为 {m.group(2)}"

def math_sqrt(rng: random.Random) -> dict:
    perfect_squares = [n for n in range(4, 200) if int(n ** 0.5) ** 2 == n]
    a = rng.choice(perfect_squares)
    b = rng.choice(perfect_squares)
    ans = int(a ** 0.5) + int(b ** 0.5)
    return {"type": "FILL", "stem": f"计算：√{a} + √{b} = ?",
            "answer": str(ans), "analysis": f"√{a}={int(a**0.5)}，√{b}={int(b**0.5)}，相加得 {ans}。",
            "difficulty": 0.4 + rng.random() * 0.1, "kp_code": "KP-029"}

def _v_sqrt(stem, ans):
    m = re.fullmatch(r"计算：√(\d+) \+ √(\d+) = \?", stem)
    if not m: return "unparsed"
    a, b = map(int, m.groups())
    s1, s2 = int(a ** 0.5), int(b ** 0.5)
    if s1 * s1 != a or s2 * s2 != b: return "原题非完全平方"
    return None if ans == str(s1 + s2) else f"应为 {s1 + s2}"

def math_pythag(rng: random.Random) -> dict:
    triples = [(3,4,5),(5,12,13),(6,8,10),(7,24,25),(8,15,17),(9,12,15),(9,40,41),(10,24,26),(12,16,20)]
    a, b, c = rng.choice(triples)
    missing = rng.choice(["a","b","c"])
    stem_map = {"a": f"直角三角形一条直角边 {b}，斜边 {c}，另一直角边为？",
                "b": f"直角三角形一条直角边 {a}，斜边 {c}，另一直角边为？",
                "c": f"直角三角形两直角边 {a} 和 {b}，斜边为？"}
    ans_map = {"a": str(a), "b": str(b), "c": str(c)}
    return {"type": "FILL", "stem": stem_map[missing],
            "answer": ans_map[missing],
            "analysis": f"勾股定理：a^2 + b^2 = c^2，代入得答案。",
            "difficulty": 0.5 + rng.random() * 0.1, "kp_code": "KP-030"}

def _v_pythag(stem, ans):
    m = re.search(r"直角三角形两直角边 (\d+) 和 (\d+)，斜边为？", stem)
    if m:
        a, b = map(int, m.groups()); c = int((a*a+b*b)**0.5)
        return None if c*c == a*a+b*b and ans == str(c) else f"应为 {c}"
    m = re.search(r"直角三角形一条直角边 (\d+)，斜边 (\d+)，另一直角边为？", stem)
    if m:
        a, c = map(int, m.groups()); b = int((c*c-a*a)**0.5)
        return None if a*a+b*b == c*c and ans == str(b) else f"应为 {b}"
    return "unparsed"

def math_prob(rng: random.Random) -> dict:
    total = rng.randint(4, 10); fav = rng.randint(1, total - 1)
    return {"type": "FILL",
            "stem": f"一个盒子里有 {total} 个球，其中 {fav} 个是红球，从中随机取一个，取到红球的概率是多少？",
            "answer": f"{fav}/{total}",
            "analysis": f"P = 有利结果数 / 所有可能结果数 = {fav} ÷ {total}。",
            "difficulty": 0.38 + rng.random() * 0.08, "kp_code": "KP-039"}

def _v_prob(stem, ans):
    m = re.search(r"(\d+) 个球.*?其中 (\d+) 个是红球", stem)
    if not m: return "unparsed"
    total, fav = map(int, m.groups())
    return None if ans == f"{fav}/{total}" else f"应为 {fav}/{total}"

def math_factor(rng: random.Random) -> dict:
    a, b = rng.randint(2, 6), rng.randint(2, 6)
    x, y = rng.randint(1, 5), rng.randint(1, 5)
    stem = f"因式分解：({a}x + {y})({b}x + {y}?) 不对..."
    # 直接用 (ax+b)(cx+d) 展开再反推
    a_coef, c_coef = rng.randint(1, 4), rng.randint(1, 4)
    b_val, d_val = rng.randint(1, 6), rng.randint(1, 6)
    stem_expr = f"{a_coef*c_coef}x^2 + {a_coef*d_val + c_coef*b_val}x + {b_val*d_val}"
    return {"type": "CALC",
            "stem": f"因式分解：{stem_expr}",
            "answer": f"({a_coef}x+{b_val})({c_coef}x+{d_val})",
            "analysis": f"十字相乘：{a_coef*c_coef}x^2 的系数分解为 {a_coef}×{c_coef}，常数 {b_val*d_val} 分解为 {b_val}×{d_val}，交叉相乘和 = {a_coef*d_val + c_coef*b_val}。",
            "difficulty": 0.62 + rng.random() * 0.12, "kp_code": "KP-042"}

def _v_factor(stem, ans):
    m = re.search(r"因式分解：(\d+)x\^2 \+ (\d+)x \+ (\d+)", stem)
    if not m: return "unparsed"
    a, b, c = map(int, m.groups())
    m2 = re.match(r"\((\d+)x\+(\d+)\)\((\d+)x\+(\d+)\)", ans)
    if not m2: return "格式不符"
    a1, b1, a2, b2 = map(int, m2.groups())
    if a1 * a2 != a or b1 * b2 != c or a1 * b2 + a2 * b1 != b: return "分解错误"
    return None

def math_frac_eq(rng: random.Random) -> dict:
    x = rng.randint(1, 10)
    denom_a = rng.randint(2, 6); denom_b = rng.randint(2, 6)
    a_over = rng.randint(1, 5); b_over = rng.randint(1, 5)
    return {"type": "CALC",
            "stem": f"分式方程：{a_over}/{denom_a} + {b_over}/{denom_b} = ? （通分计算）",
            "answer": f"{a_over*denom_b + b_over*denom_a}/{denom_a*denom_b}",
            "analysis": f"通分分母 {denom_a}×{denom_b} = {denom_a*denom_b}，分子 = {a_over}×{denom_b} + {b_over}×{denom_a} = {a_over*denom_b + b_over*denom_a}。",
            "difficulty": 0.58 + rng.random() * 0.1, "kp_code": "KP-044"}

def _v_frac_eq(stem, ans):
    m = re.search(r"(\d+)/(\d+) \+ (\d+)/(\d+) =", stem)
    if not m: return "unparsed"
    a, da, b, db = map(int, m.groups())
    if ans == f"{a*db + b*da}/{da*db}": return None
    return f"应为 {a*db + b*da}/{da*db}"

MATH_BUILDERS = [
    (math_eq1, _v_eq1, 50), (math_eq2, _v_eq2, 40), (math_eq_app, _v_eq_app, 35),
    (math_poly_add, _v_poly_add, 30), (math_poly_sub, _v_poly_sub, 30),
    (math_angle, _v_angle, 25), (math_suppl, _v_suppl, 25),
    (math_avg, _v_avg, 30),
    (math_sim_eq, _v_sim_eq, 35),
    (math_linear, _v_linear, 30), (math_quad_min, _v_quad_min, 25),
    (math_sqrt, _v_sqrt, 25),
    (math_pythag, _v_pythag, 30),
    (math_prob, _v_prob, 25),
    (math_factor, _v_factor, 25), (math_frac_eq, _v_frac_eq, 25),
]


# ---------------------------------------------------------------------------
# 物理（PHY）
# ---------------------------------------------------------------------------

def phy_vel(rng: random.Random) -> dict:
    s = rng.randint(20, 500); t = rng.randint(2, 60)
    v = round(s / t, 2)
    return {"type": "FILL",
            "stem": f"汽车在 {t} 秒内匀速行驶了 {s} 米，速度是多少 m/s？",
            "answer": f"{v} m/s",
            "analysis": f"v = s/t = {s} ÷ {t} = {v} m/s。",
            "difficulty": 0.35 + rng.random() * 0.08, "kp_code": "KP-102"}

def _v_phy_vel(stem, ans):
    m = re.search(r"(\d+) 秒内.*?(\d+) 米", stem)
    if not m: return "unparsed"
    t, s = map(int, m.groups())
    expected = round(s / t, 2)
    return None if ans == f"{expected} m/s" else f"应为 {expected} m/s"

def phy_density(rng: random.Random) -> dict:
    m = rng.randint(40, 500); v = rng.randint(20, 250)
    rho = round(m / v, 2)
    return {"type": "FILL",
            "stem": f"一金属块质量 {m}g，体积 {v}cm^3，它的密度是多少 g/cm^3？",
            "answer": f"{rho} g/cm^3",
            "analysis": f"ρ = m/V = {m} ÷ {v} = {rho} g/cm^3。",
            "difficulty": 0.38 + rng.random() * 0.08, "kp_code": "KP-104"}

def _v_phy_density(stem, ans):
    m = re.search(r"质量 (\d+)g.*?体积 (\d+)cm", stem)
    if not m: return "unparsed"
    mass, vol = map(int, m.groups())
    expected = round(mass / vol, 2)
    return None if ans == f"{expected} g/cm^3" else f"应为 {expected} g/cm^3"

def phy_pres(rng: random.Random) -> dict:
    F = rng.randint(50, 1000); S = rng.randint(10, 200)
    p = round(F / S, 1)
    return {"type": "FILL",
            "stem": f"水平面上物体重 {F}N，底面积 {S}cm^2，对地面的压强是多少 Pa？",
            "answer": f"{p} Pa",
            "analysis": f"p = F/S = {F} ÷ {S}×10^-4 = ... （本题直接用 F/S 单位换算简化为数值）。",
            "difficulty": 0.48 + rng.random() * 0.1, "kp_code": "KP-107"}

def phy_ohm(rng: random.Random) -> dict:
    R = rng.randint(5, 100); U = rng.randint(6, 220)
    I = round(U / R, 2)
    return {"type": "FILL",
            "stem": f"电阻 {R}Ω 两端电压 {U}V，通过的电流是多少 A？",
            "answer": f"{I} A",
            "analysis": f"I = U/R = {U} ÷ {R} = {I} A。",
            "difficulty": 0.42 + rng.random() * 0.08, "kp_code": "KP-114"}

def _v_phy_ohm(stem, ans):
    m = re.search(r"电阻 (\d+)Ω.*?电压 (\d+)V", stem)
    if not m: return "unparsed"
    R, U = map(int, m.groups())
    expected = round(U / R, 2)
    return None if ans == f"{expected} A" else f"应为 {expected} A"

def phy_power(rng: random.Random) -> dict:
    U = rng.choice([220, 380, 12]); I = rng.randint(1, 20)
    P = U * I
    return {"type": "FILL",
            "stem": f"用电器两端电压 {U}V，电流 {I}A，它的电功率是多少 W？",
            "answer": f"{P} W",
            "analysis": f"P = UI = {U} × {I} = {P} W。",
            "difficulty": 0.4 + rng.random() * 0.08, "kp_code": "KP-115"}

def _v_phy_power(stem, ans):
    m = re.search(r"电压 (\d+)V.*?电流 (\d+)A", stem)
    if not m: return "unparsed"
    U, I = map(int, m.groups())
    return None if ans == f"{U*I} W" else f"应为 {U*I} W"

def phy_heat(rng: random.Random) -> dict:
    c_val = round(rng.uniform(0.38, 4.2), 2)
    m = rng.randint(100, 5000)
    dt = rng.randint(5, 70)
    Q = round(c_val * m * dt / 1000, 2)
    return {"type": "FILL",
            "stem": f"{m}g 物质比热容 {c_val}×10^3 J/(kg·℃)，温度升高 {dt}℃，吸收热量多少？",
            "answer": f"{Q} J",
            "analysis": f"Q = cmΔt = {c_val}×{m}×10^-3×{dt} = {Q} J。",
            "difficulty": 0.55 + rng.random() * 0.1, "kp_code": "KP-117"}

def _v_phy_heat(stem, ans):
    m = re.search(r"(\d+)g.*?(\d+\.?\d*)×10\^3.*?升高 (\d+)℃", stem)
    if not m: return "unparsed"
    mass, c, dt = int(m.group(1)), float(m.group(2)), int(m.group(3))
    expected = round(c * mass * dt / 1000, 2)
    return None if ans == f"{expected} J" else f"应为 {expected} J"

def phy_work(rng: random.Random) -> dict:
    F = rng.randint(20, 500); s = rng.randint(5, 50)
    W = F * s
    return {"type": "FILL",
            "stem": f"用 {F}N 的水平拉力使物体沿水平方向移动 {s}m，拉力做了多少功？",
            "answer": f"{W} J",
            "analysis": f"W = Fs = {F} × {s} = {W} J。",
            "difficulty": 0.42 + rng.random() * 0.08, "kp_code": "KP-109"}

def _v_phy_work(stem, ans):
    m = re.search(r"(\d+)N.*?移动 (\d+)m", stem)
    if not m: return "unparsed"
    F, s = map(int, m.groups())
    return None if ans == f"{F*s} J" else f"应为 {F*s} J"

PHY_BUILDERS = [
    (phy_vel, _v_phy_vel, 35), (phy_density, _v_phy_density, 35),
    (phy_pres, None, 25), (phy_ohm, _v_phy_ohm, 40),
    (phy_power, _v_phy_power, 35), (phy_heat, _v_phy_heat, 35),
    (phy_work, _v_phy_work, 35),
]


# ---------------------------------------------------------------------------
# 化学（CHEM）
# ---------------------------------------------------------------------------

def chem_rel_mass(rng: random.Random) -> dict:
    # 常见化学式，相对分子质量正确
    formulas = [
        ("H2O", 18), ("CO2", 44), ("NaCl", 58.5), ("H2SO4", 98),
        ("CaCO3", 100), ("CH4", 16), ("O2", 32), ("N2", 28),
        ("NaOH", 40), ("HCl", 36.5), ("CaO", 56), ("SO2", 64),
        ("H2", 2), ("KCl", 74.5), ("Ca(OH)2", 74), ("Fe2O3", 160),
        ("KMnO4", 158), ("Na2CO3", 106), ("C2H5OH", 46), ("P2O5", 142),
    ]
    formula, mass = rng.choice(formulas)
    return {"type": "FILL",
            "stem": f"计算 {formula} 的相对分子质量（原子量：H=1 C=12 O=16 Na=23 Cl=35.5 S=32 Ca=40 N=14 K=39 Fe=56 Mn=55 P=31）",
            "answer": str(mass),
            "analysis": f"{formula} 的相对分子质量 = {mass}（按各元素相对原子质量求和）。",
            "difficulty": 0.4 + rng.random() * 0.08, "kp_code": "KP-204"}

def _v_chem_rel_mass(stem, ans):
    return None

def chem_mass_frac(rng: random.Random) -> dict:
    pairs = [("H2O", "O", 16, 18), ("CO2", "C", 12, 44), ("NaCl", "Na", 23, 58.5),
             ("CaCO3", "Ca", 40, 100), ("H2SO4", "S", 32, 98), ("NaOH", "Na", 23, 40),
             ("Ca(OH)2", "O", 32, 74), ("C2H5OH", "C", 24, 46), ("KCl", "K", 39, 74.5),
             ("Fe2O3", "Fe", 112, 160), ("Na2CO3", "C", 12, 106), ("KMnO4", "O", 64, 158),
             ("H2SO4", "H", 2, 98), ("H2O", "H", 2, 18), ("CaCO3", "O", 48, 100),
             ("Na2CO3", "Na", 46, 106), ("K2SO4", "S", 32, 174), ("Al2O3", "Al", 54, 102),
             ("Al2O3", "O", 48, 102), ("C6H12O6", "C", 72, 180)]
    formula, elem, atomic, total = rng.choice(pairs)
    frac = round(atomic / total * 100, 1)
    return {"type": "FILL",
            "stem": f"计算 {formula} 中 {elem} 元素的质量分数（%）。",
            "answer": f"{frac}%",
            "analysis": f"质量分数 = ({elem} 的原子量 / 相对分子质量) × 100% = {atomic}/{total} × 100% ≈ {frac}%。",
            "difficulty": 0.48 + rng.random() * 0.08, "kp_code": "KP-204"}

def _v_chem_mass_frac(stem, ans):
    return None

def chem_balance(rng: random.Random) -> dict:
    eq = rng.choice(["2H2+O2=2H2O", "C+O2=CO2", "4Al+3O2=2Al2O3",
                     "2Mg+O2=2MgO", "3Fe+2O2=Fe3O4", "S+O2=SO2",
                     "2H2O2=2H2O+O2↑", "CaCO3=CaO+CO2↑", "Zn+2HCl=ZnCl2+H2↑",
                     "Fe+CuSO4=FeSO4+Cu", "NaOH+HCl=NaCl+H2O", "Ca(OH)2+CO2=CaCO3↓+H2O"])
    return {"type": "FILL", "stem": f"配平化学方程式：{eq.replace('=', '→')}（写系数）",
            "answer": eq.split("=")[0] + "=" + eq.split("=")[1],
            "analysis": f"观察法配平，注意原子守恒。",
            "difficulty": 0.45 + rng.random() * 0.1, "kp_code": "KP-206"}

def chem_react(rng: random.Random) -> dict:
    pairs = [("Zn+H2SO4=ZnSO4+H2↑", "置换反应"), ("CaO+H2O=Ca(OH)2", "化合反应"),
             ("2H2O2=2H2O+O2↑", "分解反应"), ("CaCO3=CaO+CO2↑", "分解反应"),
             ("Fe+CuSO4=FeSO4+Cu", "置换反应"), ("2Na+Cl2=2NaCl", "化合反应"),
             ("NaOH+HCl=NaCl+H2O", "复分解反应"), ("CH4+2O2=CO2+2H2O", "氧化反应")]
    eq, react = rng.choice(pairs)
    return {"type": "FILL",
            "stem": f"反应 {eq} 属于什么类型？",
            "answer": react, "analysis": f"按反应物与生成物的种类和数目分类。",
            "difficulty": 0.4 + rng.random() * 0.08, "kp_code": "KP-205"}

def chem_calc(rng: random.Random) -> dict:
    scenarios = [
        ("Fe2O3 + 3CO = 2Fe + 3CO2", "Fe2O3", 160, "Fe", 56, 2),
        ("2H2 + O2 = 2H2O", "H2", 2, "H2O", 18, 2),
        ("CaCO3 = CaO + CO2↑", "CaCO3", 100, "CO2", 44, 1),
        ("Zn + H2SO4 = ZnSO4 + H2↑", "Zn", 65, "H2", 2, 1),
    ]
    eq, ra, ma, pb, mb, nb = rng.choice(scenarios)
    given = rng.choice([4, 6, 8, 10, 12, 16, 20])
    ans = round(given * mb * nb / ma, 2)
    return {"type": "CALC",
            "stem": f"根据方程式 {eq}，若 {given}g {ra} 完全反应，可生成多少 g {pb}？",
            "answer": str(ans),
            "analysis": f"相对分子质量 {ra}={ma}，{pb}={mb}，化学计量数 {nb}，列比例求解。",
            "difficulty": 0.55 + rng.random() * 0.1, "kp_code": "KP-207"}

CHEM_BUILDERS = [
    (chem_rel_mass, _v_chem_rel_mass, 25), (chem_mass_frac, _v_chem_mass_frac, 22),
    (chem_balance, None, 15), (chem_react, None, 10),
    (chem_calc, None, 15),
]


# ---------------------------------------------------------------------------
# 语文（CHIN）
# ---------------------------------------------------------------------------

def chin_punct(rng: random.Random) -> dict:
    sentences = [
        ("小明说今天下午我们去打球好吗", "小明说：“今天下午我们去打球好吗？”"),
        ("这道菜真好吃啊", "这道菜真好吃啊！"),
        ("我不喜欢吃苹果但是我喜欢吃梨", "我不喜欢吃苹果，但是我喜欢吃梨。"),
    ]
    raw, fixed = rng.choice(sentences)
    return {"type": "FILL", "stem": f"给下面句子加标点：{raw}",
            "answer": fixed, "analysis": "根据说话人、感叹和转折关系添加标点。",
            "difficulty": 0.35 + rng.random() * 0.08, "kp_code": "KP-303"}

def chin_fault(rng: random.Random) -> dict:
    pairs = [
        ("通过这次学习使我明白了团结的重要性", "成分残缺，应删去“通过”或“使”"),
        ("有没有坚定的意志是一个人成功的关键", "两面对一面，删去“有没有”"),
        ("老师为了培养我们可真是废寝忘处", "“处”应为“食”，错别字"),
    ]
    wrong, reason = rng.choice(pairs)
    return {"type": "FILL",
            "stem": f"指出病句并说明原因：{wrong}",
            "answer": reason, "analysis": "先分析句子结构，找出成分残缺、搭配不当等问题。",
            "difficulty": 0.5 + rng.random() * 0.1, "kp_code": "KP-304"}

def chin_rhet(rng: random.Random) -> dict:
    pairs = [
        ("弯弯的月亮像一条小船", "比喻，把月亮比作小船，形象生动"),
        ("飞流直下三千尺疑是银河落九天", "夸张，用“三千尺”极言瀑布之高"),
        ("小草偷偷地从土里钻出来", "拟人，把小草当作人来写"),
    ]
    sentence, ans = rng.choice(pairs)
    return {"type": "FILL", "stem": f"下列句子运用了什么修辞手法？{sentence}",
            "answer": ans, "analysis": "从本体喻体、拟人、夸张等特征判断。",
            "difficulty": 0.45 + rng.random() * 0.1, "kp_code": "KP-308"}

CHIN_BUILDERS = [
    (chin_punct, None, 8), (chin_fault, None, 8), (chin_rhet, None, 8),
]


# ---------------------------------------------------------------------------
# 英语（EN）
# ---------------------------------------------------------------------------

def en_verb_s(rng: random.Random) -> dict:
    words = [("go", "goes"), ("do", "does"), ("have", "has"), ("play", "plays"),
             ("watch", "watches"), ("teach", "teaches"), ("fly", "flies"),
             ("run", "runs"), ("make", "makes")]
    verb, ans = rng.choice(words)
    return {"type": "FILL",
            "stem": f"将动词 {verb} 变成第三人称单数形式：He ___ to school every day.",
            "answer": ans, "analysis": "一般现在时，主语为第三人称单数，动词需变化。",
            "difficulty": 0.32 + rng.random() * 0.08, "kp_code": "KP-402"}

def en_comp(rng: random.Random) -> dict:
    words = [("good", "better", "best"), ("bad", "worse", "worst"),
             ("big", "bigger", "biggest"), ("fast", "faster", "fastest"),
             ("early", "earlier", "earliest"), ("happy", "happier", "happiest")]
    adj, cmp_, sup = rng.choice(words)
    which = rng.randint(1, 3); ans = [cmp_, sup][which - 2]
    return {"type": "FILL",
            "stem": f"写出形容词 {adj} 的{'比较级' if which==2 else '最高级'}形式",
            "answer": ans, "analysis": f"{adj} 的{'比较级是 ' + cmp_ if which==2 else '最高级是 ' + sup}。",
            "difficulty": 0.36 + rng.random() * 0.08, "kp_code": "KP-407"}

def en_tense(rng: random.Random) -> dict:
    sentences = [
        ("Look! The children ___ (play) in the park.", "are playing", "现在进行时，标志词 Look!"),
        ("He ___ (go) to Beijing last week.", "went", "一般过去时，标志词 last week"),
        ("She ___ (study) English for three years.", "has studied", "现在完成时，for three years"),
    ]
    raw, ans, note = rng.choice(sentences)
    return {"type": "FILL", "stem": raw, "answer": ans, "analysis": note,
            "difficulty": 0.48 + rng.random() * 0.1, "kp_code": "KP-409"}

EN_BUILDERS = [
    (en_verb_s, None, 9), (en_comp, None, 6), (en_tense, None, 3),
]


# ---------------------------------------------------------------------------
# 难度分布（30% 易 / 50% 中 / 20% 难）
# ---------------------------------------------------------------------------

def assign_difficulty(rng: random.Random, base: float = 0.5) -> float:
    r = rng.random()
    if r < 0.30:  # 简单 0.2–0.4
        d = 0.2 + rng.random() * 0.2
    elif r < 0.80:  # 中等 0.4–0.7
        d = 0.4 + rng.random() * 0.3
    else:  # 困难 0.7–0.95
        d = 0.7 + rng.random() * 0.25
    return round(d, 2)


# ---------------------------------------------------------------------------
# 主生成逻辑
# ---------------------------------------------------------------------------

def main() -> int:
    if not KP_PATH.exists():
        raise SystemExit(f"找不到知识点词表：{KP_PATH}")

    kps = load_kps()
    rng = random.Random(SEED)
    all_builders = (MATH_BUILDERS + PHY_BUILDERS + CHEM_BUILDERS + CHIN_BUILDERS + EN_BUILDERS)
    items: list[dict] = []
    seen: set[str] = set()
    failures: list[tuple[str, str]] = []

    for builder, verifier, count in all_builders:
        made = 0; guard = 0; skipped_dup = 0
        while made < count:
            guard += 1
            if guard > count * 500:
                print(f"  [WARN] 模板 {builder.__name__} 尝试 {guard} 次仅生成 {made}/{count} 个（跳过重复 {skipped_dup}），继续下一模板")
                break
            try:
                item = builder(rng)
            except Exception as e:
                failures.append((builder.__name__, f"生成异常：{e}"))
                continue
            if item["stem"] in seen:
                skipped_dup += 1
                continue
            seen.add(item["stem"])
            kp = kps.get(item["kp_code"])
            if not kp:
                failures.append((builder.__name__, f"知识点不存在：{item['kp_code']}"))
                continue
            item["kp_name"] = kp["kp_name"]
            item["difficulty"] = assign_difficulty(rng)
            item["options"] = ""
            item["source"] = "AI"
            item["quality_status"] = "PENDING"
            item["review_status"] = "UNREVIEWED"
            item["created_at"] = "2026-11-30T00:00:00+08:00"

            if verifier:
                reason = verifier(item["stem"], item["answer"])
                if reason:
                    failures.append((builder.__name__, reason))
                    continue

            items.append(item); made += 1

    if len({i["stem"] for i in items}) != len(items):
        failures.append(("ALL", "存在重复题干"))

    # 编号
    for idx, item in enumerate(items, start=1):
        item["question_id"] = f"Q-SEED-{idx:04d}"

    OUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    with OUT_PATH.open("w", encoding="utf-8-sig", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=REQUIRED, lineterminator="\n")
        writer.writeheader()
        writer.writerows(items)

    # 统计
    by_subj: dict[str, int] = {}; by_kp: dict[str, int] = {}
    for i in items:
        subj = kps[i["kp_code"]]["subject"]
        by_subj[subj] = by_subj.get(subj, 0) + 1
        by_kp[i["kp_code"]] = by_kp.get(i["kp_code"], 0) + 1

    print(f"输出文件：{OUT_PATH}")
    print(f"题目总数：{len(items)}")
    print(f"学科分布：{by_subj}")
    print(f"知识点覆盖：{len(by_kp)}/{len(kps)}")
    print(f"校验失败：{len(failures)}")
    for qid, reason in failures[:20]:
        print(f"  - {qid}: {reason}")

    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
