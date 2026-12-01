"""生成 nginx basic auth 的 htpasswd 文件。

用法：python scripts/gen_htpasswd.py [username] [password] [output_path]
默认生成：metrics:metrics123 到 web/deploy/.htpasswd.metrics
"""

from __future__ import annotations

import argparse
import base64
import hashlib
import hmac
import os
import struct
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def htpasswd_md5(password: str, salt: bytes | None = None) -> str:
    """Apache htpasswd MD5 风格，兼容 nginx auth_basic。"""
    if salt is None:
        salt = os.urandom(4)
    # 1) md5(password + salt)
    h = hashlib.md5()
    h.update(password.encode())
    h.update(salt)
    B = bytearray(h.digest())
    # 2) 循环 1000 次
    for _ in range(1000):
        h2 = hashlib.md5()
        h2.update(B)
        h2.update(salt)
        B = bytearray(h2.digest())
    # 3) 转 base64
    hash_b64 = base64.b64encode(bytes(B)).decode()
    salt_b64 = base64.b64encode(salt).decode()
    return f"$apr1${salt_b64}${hash_b64}"


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("username", nargs="?", default="metrics")
    ap.add_argument("password", nargs="?", default="metrics123")
    ap.add_argument("output", nargs="?", default=str(ROOT / "web" / "deploy" / ".htpasswd.metrics"))
    args = ap.parse_args()

    h = htpasswd_md5(args.password)
    Path(args.output).parent.mkdir(parents=True, exist_ok=True)
    Path(args.output).write_text(f"{args.username}:{h}\n", encoding="utf-8")
    print(f"✅ htpasswd 已写入：{args.output}")
    print(f"   用户：{args.username}   密码：{args.password}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
