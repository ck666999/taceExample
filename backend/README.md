# E 教千问 · 后端工程骨架

一期范围：题目 / 考试 / 智教小E。技术栈固定 Python 3.11 + FastAPI（详见《技术栈与架构设计 v1.0》）。

## 1. 目录结构

```
backend/
├── pyproject.toml                 # 依赖与工具配置（含架构依赖契约）
├── alembic.ini                    # 迁移配置
├── app/
│   ├── main.py                    # 应用装配：中间件、路由、异常处理
│   ├── core/                      # 横切能力
│   │   ├── config.py              # 配置（环境变量，禁硬编码）
│   │   ├── errors.py              # 错误码与统一异常处理
│   │   ├── schemas.py             # ApiResponse / Page / TaskRef
│   │   ├── deps.py                # 身份与租户依赖
│   │   ├── security.py            # JWT、密码、SSO 适配        ○
│   │   └── observability.py       # OTel、日志、指标            ○
│   ├── api/
│   │   └── v1/
│   │       └── router.py          # 只做 include，聚合各模块路由
│   ├── modules/                   # 业务模块（每个模块内部同构）
│   │   ├── identity/              # 登录、角色、租户            ○
│   │   ├── question/              # 题目（已给示例实现）
│   │   │   ├── router.py          # 接入层：DTO 与依赖
│   │   │   ├── schemas.py         # DTO
│   │   │   ├── service.py         # 应用层：用例与事务边界
│   │   │   ├── repository.py      # 仓储协议 + 实现
│   │   │   ├── models.py          # ORM 映射                  ○
│   │   │   ├── domain/            # 纯领域对象与规则            ○
│   │   │   └── events.py          # 领域事件                  ○
│   │   ├── exam/                  # 试卷、组卷、考试            ○
│   │   ├── grading/               # 阅卷、置信度、复核队列      ○
│   │   ├── tutor/                 # 小E 对话与流式              ○
│   │   ├── memory/                # 记忆单元                    ○
│   │   ├── knowledge/             # 知识点与检索                ○
│   │   └── analytics/             # 学情统计与对账              ○
│   ├── infrastructure/            # 技术实现
│   │   ├── db/                    # 会话、Base、Outbox          ○
│   │   ├── cache/                 # Redis 封装                  ○
│   │   ├── search/                # ES 混合检索                  ○
│   │   ├── mq/                    # RabbitMQ 投递与消费          ○
│   │   ├── storage/               # MinIO                        ○
│   │   └── ai/                    # 模型网关客户端                ○
│   ├── workers/                   # Celery
│   │   ├── celery_app.py          # 任务基类、队列、重试策略      ○
│   │   └── tasks/                 # generate / grade / report     ○
│   └── shared/                    # 幂等、分页、时间、ID           ○
├── migrations/versions/           # Alembic 版本                  ○
├── tests/
│   ├── unit/                      # 领域规则
│   ├── contract/                  # OpenAPI 契约
│   └── e2e/                       # 主链路
└── deploy/
    ├── Dockerfile                 ○
    ├── docker-compose.yml         ○
    └── nginx.conf                 ○
```

图例：● 已生成，○ 规划中（按任务拆解逐步补）。

## 2. 模块内固定分层

每个业务模块内部统一为：

| 层 | 文件 | 允许依赖 | 禁止 |
|---|---|---|---|
| 接入层 | `router.py` | service、core、schemas | 写 SQL、写业务规则 |
| 应用层 | `service.py` | repository 协议、domain、core | 直接 import FastAPI |
| 领域层 | `domain/` | 标准库、core.errors | 依赖 ORM、HTTP、Redis |
| 基础设施 | `repository.py`、`infrastructure/` | SQLAlchemy、Redis、httpx | 被接入层直接调用 |

规则由 `pyproject.toml` 的 import-linter 契约在 CI 中强制。

## 3. 约定

- 响应外壳统一 `{code, message, data, trace_id}`，见 `core/schemas.py`。
- 租户与身份只从 JWT 解析，**禁止从查询参数或请求体取 `tenant_id`**。
- 所有写接口支持 `Idempotency-Key`，仓储层按业务键做唯一约束兜底。
- 领域错误抛 `AppError`，不返回裸 dict。
- 命名：`question_id`、`page_size`、`created_at`；枚举全大写。
- 路由顺序：静态路径（`/random`）必须声明在 `/{id}` 之前。

## 4. 本地启动

```
# 依赖
python -m venv .venv && .venv/Scripts/activate
pip install -e ".[dev]"

# 配置
copy .env.example .env

# 启动
uvicorn app.main:app --reload --port 8000
```

接口文档：`http://127.0.0.1:8000/docs`
契约文件：`docs/openapi.yaml`

## 5. 待补清单

- [ ] `models.py` 与 Alembic 首个版本
- [ ] `infrastructure/db/session.py`（async engine + 租户过滤基类）
- [ ] `shared/idempotency.py`
- [ ] Outbox 表与投递器
- [ ] 各模块 router / service / repository
- [ ] 契约测试与 E2E
