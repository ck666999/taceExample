"""测试环境准备：必须在导入 app 之前设置环境变量。"""

import os

os.environ.setdefault("EJQW_DATABASE_URL", "sqlite+aiosqlite:///./.pytest.db")
os.environ.setdefault("EJQW_REDIS_URL", "redis://127.0.0.1:6381/15")
os.environ.setdefault("EJQW_JWT_SECRET", "test-only-secret")
os.environ.setdefault("EJQW_APP_ENV", "test")
