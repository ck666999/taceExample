# E 教千问二期 · 开发方案

> 版本：v2.0　日期：2026-11-30　适用：E 教千问二期（在一期 M1–M18 基础上）
> 前置条件：一期代码已稳定，150 个单测通过，本地 11 容器 healthy
> 编写依据：一期开发方案、一期系统现状说明、实际代码（`backend/`、`web/`）、运行态实测

---

## 1. 现状分析

### 1.1 当前范围

- **后端**：FastAPI + SQLAlchemy 2 + MySQL 8 + Redis 7 + RabbitMQ/Celery + MinIO，租户隔离、JWT 鉴权、内容安全、两级缓存、Prometheus 基础指标
- **前端**：Vue 3 + TypeScript + pnpm workspace，教师端（Element Plus）/学生端（Vant）双端，Nginx 同源代理
- **功能模块**：题库 CRUD/AI 出题审题/模板导入 → 组卷校验/发布快照/考试取卷脱敏 → 客观题自动判分/主观题 AI 初评/低置信人工复核/改分留痕 → 小E 意图识别/MySQL LIKE 检索/流式回答 → 管理员用户管理/审计日志
- **部署**：Docker Compose 一键拉起，端口 8011/8082/8083/8443/8444，MySQL 3320、Redis 6382、MQ 5673/15673、MinIO 9010/9011、Prometheus 9090、Grafana 3001、celery-exporter 9808

### 1.2 已完成功能（代码层面）

| 模块 | 状态 | 代码位置 |
|---|---|---|
| 鉴权与多租户 | ✅ | `app/modules/identity/`，每条 ORM 带 `TenantMixin` |
| AI 网关（超时/重试/降级/路由） | ✅ | `app/modules/platform/gateway.py`，HTTPProvider + Route + CallRecord |
| 异步任务 | ✅ | `app/modules/platform/task_service.py`，Celery 任务幂等 + 进度查询 |
| 文件存储/鉴权下载 | ✅ | `app/modules/platform/storage.py`，MinIO + 预签名 |
| 内容安全双向拦截 | ✅ | `app/modules/platform/safety.py`，输入输出双路 |
| 两级缓存 | ✅ | `app/modules/platform/cache.py`，本地 LRU + Redis |
| 题目全流程（CRUD/AI/导入） | ✅ | `app/modules/question/` |
| 组卷/考试/提交幂等 | ✅ | `app/modules/exam/` |
| 阅卷/低置信复核/改分留痕 | ✅ | `app/modules/grading/` |
| 小E 意图识别/安全/流式回答 | ✅（简化版） | `app/modules/tutor/service.py`，**检索为 MySQL LIKE + 关键词打分** |
| 记忆模型（schema 已就绪） | ✅（仅 schema） | `app/modules/memory/models.py`，有 `confidence/importance/expires_at/embedding_id` 列，**无 service 层** |
| 反馈收集（仅存储） | ✅（简化版） | tutor 反馈接口，MySQL 存点赞/点踩，**无闭环** |
| 基础监控 | ✅ | `/metrics` Prometheus 中间件，Grafana 5 面板 |
| CI（构建/迁移/前端） | ⚠️ 部分 | `.github/workflows/ci.yml`，缺 `alembic check`、ruff 不阻塞 |

### 1.3 主要问题与技术债

| # | 问题 | 影响 | 技术债性质 |
|---|---|---|---|
| D1 | 小E 检索用 MySQL LIKE，不是语义检索 | 题目/知识点量上来后召回率低，回答"答非所问" | 架构缺失 |
| D2 | 记忆模块只有 schema，confidence/importance/expires_at/embedding_id 列写了但没人写 | 记忆无法按置信度衰减，也无法关联向量 | 半成品 |
| D3 | CallRecord 的 token 用量只在内存里，Prometheus 没挂 | 看不到各租户/任务/模型的 token 消耗，成本不可控 | 可观测性缺失 |
| D4 | AI 网关无租户级配额/限流 | 单租户打满模型额度后全站 AI 功能挂掉 | 生产必需 |
| D5 | feedback 只存不闭环 | 点踩的错误回答不会反哺 prompt 或检索策略 | 智能增强缺失 |
| D6 | CI 缺 `alembic check`、契约破坏性变更检测 | 坏迁移进主干、接口删字段下游无感知 | 质量门禁偏弱 |
| D7 | `/metrics` 随 API 端口暴露，无访问限制 | 监控数据被任何人拉取 | 安全 |
| D8 | 生产化未完成：弱口令、自签证书、无 80→443 跳转 | 不能直接上生产 | 部署加固 |
| D9 | 租户管理后台未开放（多租户隔离已做但只有 ejqw 一个租户） | 一期单校试点够用，扩校就卡壳 | 功能缺失 |
| D10 | 无灰度/金丝雀发布 | 全量发布有回滚风险 | 运维 |
| D11 | Elasticsearch 在 compose 里但代码没启 | 白占资源 | 冗余依赖 |

---

## 2. 二期目标

### 2.1 总目标

**让 E 教千问从"一期能跑的试点系统"升级为"可生产化部署、AI 体验显著提升、数据闭环初成的多校 SaaS 基座"。**

### 2.2 分层目标与成功指标

| 层级 | 目标 | 成功指标 | 优先级依据 |
|---|---|---|---|
| **L0 验收门槛** | 补齐一期剩余验收数据 | ~~题库 ≥800 道~~ **已达成 824 道（5 学科 96 知识点）**；双评样本 ≥300 份；kappa≥0.70、意图≥85%、首 token≤2s、42 人 UAT 签字 | 题库规模已由 2026-11-30 自动生成脚本补齐；双评样本与量化指标仍需教研+试点 |
| **L1 生产必需** | 生产加固 + 租户级隔离 + 质量门禁 | 强口令 + CA 证书、AI 网关租户配额/限流、CI 必过 `alembic check` + ruff、`/metrics` 限内网、灰度发布能力 | 没有这些不敢上生产 |
| **L2 AI 体验提升** | 向量 RAG + LangGraph 编排 + 可观测性闭环 | 小E Top-5 引用出处、LLM 编排可视化、Grafana 有 token/时延/模型成本面板、记忆有置信度衰减 | 当前 LIKE 检索体验瓶颈最明显 |
| **L3 业务扩展** | 多租户管理 + 成绩可视化 + 错题本 | 租户可独立管理、成绩页面薄弱点雷达图、学生端错题本按知识点推送 | 单校到多校的必经之路 |

### 2.3 不在二期范围内

- GraphRAG / 图数据库（等多租户×多校数据量上来再上，当前 824 道题库 + 5 学科仍不足以形成有价值的图结构）
- 微调 Bert（向量 RAG 跑稳后，用 LLM 标注意图样本再做，否则没有训练语料）
- Elasticsearch 深度集成（当前 Chroma/FAISS 向量库够用，ES 作为二期 P3 可选）
- 教务系统深度集成（先做租户独立管理，不碰外部系统对接）
- Harness Engineering / Loop Engineering / 贝叶斯归因（使用反馈还不够）
- 真实模型网关账号（一期用 `MODEL_BASE_URL`/`MODEL_API_KEY` 环境变量，二期复用同一套配置，不新增付费模型）

---

## 3. 范围界定

### 3.1 二期包含

| # | 模块 | 关键改动 | 依赖 | 风险 |
|---|---|---|---|---|
| R1 | 验收数据补齐 | ~~教研团队补题库~~ **题库已补齐（824 道 / 96 知识点，2026-11-30）**；剩余双评样本、kappa/意图/首 token 评测、42 人 UAT | 教研资源 | 双评样本与量化评测仍依赖教研与试点 |
| R2 | 生产加固 | 强口令/CA 证书/80→443、`/metrics` 内网白名单 | 运维拿到证书 | 证书到期需续期 |
| R3 | AI 网关租户配额 | Redis + 每日 token 配额 + 429 降级 | 配置模型单价 | 超阈值时降级体验，需做友好提示 |
| R4 | CI 加固 | `alembic check`、OpenAPI diff 检测、ruff→阻塞 | — | 首次可能暴露历史遗留问题 |
| R5 | **向量 RAG 检索**（小E + 题库） | Embedding 模型 + Chroma/FAISS + 题库向量化 + 引用出处注入 prompt | Embedding 服务 | 检索质量依赖 embedding 模型选型 |
| R6 | **LangGraph 编排小E** | tutor 改成图节点：分类→安全→检索→LLM→记忆→反馈；支持工具路由（去题库搜、查成绩） | R5 向量 RAG 先跑稳 | LangGraph 引入新依赖，需做版本锁定 |
| R7 | AI 可观测性 | Prometheus 加 `ejqw_ai_*` 指标族（token/时延/模型/租户成本），Grafana 加 AI 面板 | R3 租户配额 | 指标量大需注意 Prometheus 存储 |
| R8 | 记忆服务层 | 把 `memory/models.py` 的 schema 用起来：写入记忆时写 embedding_id、计算 confidence 衰减、过期清理 | R5 Embedding 服务 | 旧数据无 embedding，需冷启动 |
| R9 | 反馈闭环 | 点踩→标记"错误回答"→教师审核→反哺 prompt 模板 | — | 闭环效果需数据积累 |
| R10 | 多租户管理后台 | 租户独立题库、独立 AI 配额、独立计费面板 | R3 租户配额 | 一期代码已做 TenantMixin，但管理入口未开放 |
| R11 | 成绩可视化 | 薄弱点热力图、知识点雷达图（页面层，后端已有数据） | — | 前端工作量 |
| R12 | 灰度/金丝雀 | Compose 改 Nginx upstream 分流、或 API 层按租户/用户分流 | — | 分流逻辑要防 session 丢失 |

### 3.2 二期不包含（明确排除）

| 项目 | 排除原因 |
|---|---|
| GraphRAG / 图数据库 | 当前数据量不足以形成有价值的图结构 |
| 微调 Bert 意图识别 | 需要 LLM 标注的意图样本集，二期先保留 LLM 分类 |
| Elasticsearch 替换 Chroma/FAISS | 向量检索用专门库更简单，ES 留给二期 P3 |
| 教务系统对接 | 独立租户管理先做，外部集成放三期 |
| Harness / Loop Engineering / 贝叶斯归因 | 使用反馈数据不够 |

---

## 4. 方案设计

### 4.1 R5 向量 RAG 检索

**现状**：`tutor/service.py` 的检索是 MySQL 对 `question` 表做 `LIKE %关键词%` + 简单关键词打分，无 embedding、无向量库。

**目标架构**：

```
用户提问
  │
  ├── 意图识别（LLM 一次 prompt，不变）
  ├── 内容安全（不变）
  ├── Embedding 服务（新增）
  │     └── 本地 all-MiniLM-L6-v2 或云端 text-embedding-3-small
  ├── 向量检索（新增）
  │     └── Chroma（容器化）存题库/知识点/历史答疑
  │     └── Top-K 余弦相似度（K=5，阈值 0.60）
  ├── Prompt 组装（改动）
  │     └── 把检索到的题目/知识点带上引用编号注入 prompt
  ├── LLM 调用（不变）
  └── 流式返回（不变，但带引用来源标记）
```

**关键改动点**：

| 位置 | 改动 |
|---|---|
| `backend/pyproject.toml` | 新增 `chromadb`、`sentence-transformers`、`langchain-core`（仅 Embedding 接口，不引入 LangGraph 之前先用最小集） |
| `backend/deploy/docker-compose.yml` | 新增 `chroma` 服务（端口 8001、`--allow-reset`），profile `vector` |
| `app/modules/knowledge/`（新模块） | `embedding.py`（本地/云端 Embedding 统一接口）、`vector_store.py`（Chroma 封装，add/query/delete）、`repository.py`（把 question/knowledge/feedback 写入向量库） |
| `app/modules/tutor/service.py` | 替换 `_retrieve_knowledge`：先 Embedding → Chroma query → Top-5 引用 → 组装带引用的 prompt |
| `backend/alembic/versions/` | 新增 migration：`knowledge_index` 表（记录向量化批次与状态，幂等重跑用） |

**数据与接口影响**：

- 无 API 接口变更（客户端不感知检索方式变化）。
- 新增 `GET /api/v1/knowledge/index-status`（管理员看向量化进度）。
- 向量化首次执行是后台 Celery 任务，100 题约 1 分钟；后续题目新建/更新时触发增量向量化。

**兼容与迁移**：

- `chroma` 服务走 profile `vector`，默认不启；未启时 tutor 回退到 MySQL LIKE 检索（保持当前行为）。
- Embedding 模型可配置：`EJQW_EMBEDDING_MODEL=local` 或 `cloud`；本地模型首次启动会下载（约 90MB），需离线预装到镜像。

### 4.2 R6 LangGraph 编排小E

**现状**：`tutor/service.py` 是顺序执行的异步函数链，无图编排、无工具路由、无分支重试。

**目标架构**（LangGraph StateGraph）：

```
START → classify_intent → safety_check ── OUT_OF_SCOPE → END (拦截提示)
                           │
                        PASSED
                           │
                     vector_retrieval
                           │
                     tool_router ── "搜题" → search_questions ──┐
                           │                                     │
                     "普通问答" ── llm_call ←──────────────────────┘
                           │
                     write_memory
                           │
                     END（流式返回）
```

**关键改动点**：

| 位置 | 改动 |
|---|---|
| `backend/pyproject.toml` | 新增 `langgraph>=0.2.0`、`langchain-core>=0.3.0`；锁定版本（LangGraph 0.2 是当前稳定版） |
| `app/modules/tutor/graph.py`（新） | 定义 StateGraph：state 含 `intent`、`safe`、`query_vector`、`context_docs`、`tool_result`、`answer`、`memory_hit`；各节点为纯函数，可单测 |
| `app/modules/tutor/service.py` | `chat` 函数改为调用 graph.astream()，保持 SSE 输出格式不变 |
| `app/modules/tutor/tools.py`（新） | 定义可路由工具：`search_questions`（调 question repository）、`check_student_score`（调 grading repository） |

**兼容与迁移**：

- LangGraph 走条件导入：未安装时回退到当前顺序链（同 R5 Chroma 的降级策略）。
- 单元测试直接测节点函数（不依赖 graph 运行时），集成测试测 graph 完整链路。
- 与 R5 同步：没有向量检索时，`vector_retrieval` 节点回退 MySQL LIKE。

### 4.3 R3 AI 网关租户配额

**现状**：`gateway.py` 的 `CallRecord` 记录 token 用量但只在内存里，无配额限制。

**目标**：

```mermaid
sequenceDiagram
    participant Client
    participant API
    participant Gateway
    participant Redis
    participant Model

    Client->>API: POST /chat (tenant_id)
    API->>Gateway: call(task, model, tenant_id, ...)
    Gateway->>Redis: GET quota:{tenant_id}:daily_tokens
    Redis-->>Gateway: 128000 / 200000
    Gateway->>Redis: SETNX quota:{tenant_id}:reset 86400
    Gateway->>Redis: INCRBY quota:{tenant_id}:daily_tokens usage
    alt quota exceeded
        Gateway-->>API: QuotaExceededError
        API-->>Client: 429 {code: 42901, message: "今日配额已用完"}
    else within quota
        Gateway->>Model: POST /chat/completions
        Model-->>Gateway: {text, usage}
        Gateway-->>API: ChatResponse
    end
```

**关键改动点**：

| 位置 | 改动 |
|---|---|
| `app/modules/platform/gateway.py` | `ModelGateway.call` 前加 `_check_quota(tenant_id, usage)`；超阈值抛 `QuotaExceededError` |
| `app/modules/platform/quota.py`（新） | Redis 键设计 `quota:{tenant_id}:{period}_tokens`，默认 period=daily、上限由 `tenant.setting.ai_token_daily_limit` 配置 |
| `app/modules/identity/models.py` | `Tenant` 模型加 `ai_token_daily_limit`（默认 200000）、`ai_quota_override` |
| `backend/alembic/versions/` | 新增 migration |

### 4.4 R8 记忆服务层

**现状**：`memory/models.py` schema 已完备（confidence/importance/expires_at/embedding_id/last_hit_at），但没有 service 层，没有代码往这些列写值。

**目标**：

- 每次 tutor 对话结束后，调用 `MemoryService.extract_and_store(user_id, query, answer)`；用 LLM 抽取结构化记忆（"学生 A 在 11 月 30 日问了二次函数"），计算初始 confidence=0.8、importance=3、写入 `embedding_id`（调用 R5 的 VectorStore 存一份）。
- 检索时先查记忆：`MemoryService.retrieve(user_id, query_vector, top_k=3)`，按 confidence×importance 排序，近 30 天未 hit 自然衰减。
- 后台 Celery 定时任务 `memory_cleanup`：清除 confidence<0.2 或已过期的记忆，每周跑一次。

**关键改动点**：

| 位置 | 改动 |
|---|---|
| `app/modules/memory/service.py`（新） | extract_and_store、retrieve、decay_job 三个公开方法 |
| `app/modules/memory/repository.py`（新） | ORM 查询 + confidence 衰减 SQL（`confidence = confidence * 0.95 WHERE now() - last_hit_at > interval 7 day`） |
| `app/modules/tutor/service.py` | 对话结束调用 `MemoryService.extract_and_store`；组装 prompt 时把记忆片段注入 system message |

### 4.5 R9 反馈闭环

**现状**：tutor 反馈接口 `POST /api/v1/tutor/feedback` 只存点赞/点踩，不反哺。

**目标**：

```
学生点踩 → 写 feedback 表，status=PENDING_REVIEW
教师端"小E 反馈审核"页面 → 教师标记"正确/错误/部分正确"
   ├── "错误" → 写 knowledge_fix 表（记录要修的知识点与建议正确答案）
   └── "部分正确" → 写 feedback_note 表（备注为什么）
后台聚合 → 每周末导出"高频错误回答 Top 20" → 用于调 prompt 或补充知识库
```

**关键改动点**：

| 位置 | 改动 |
|---|---|
| `backend/alembic/versions/` | 新增 migration：`knowledge_fix` 表、`feedback_note` 表 |
| `app/modules/tutor/` | `repository.py` 加审核查询；新增 `router.py` 暴露 `GET/PUT /api/v1/tutor/feedback/pending` |
| 教师端 | 新增"小E 反馈审核"页面（Vue 组件） |

### 4.6 R4 CI 加固

**现状**：`.github/workflows/ci.yml` 跑 pytest、前端 build、nginx -t、compose config，但 `ruff` 是 warn 不阻塞，缺 `alembic check`，缺接口契约检测。

**目标**：PR 必须过三项新检查，否则阻断合并：

```yaml
jobs:
  check-migration:
    run: alembic check     # 检测 model 与 migration 是否一致
  
  contract-diff:
    run: |
      # 用 openapi-diff 对比 PR 分支与 main 的 openapi.json
      # 检测：新接口字段、枚举扩展、response 新增 → warn（可过）
      # 检测：接口删除、必填字段新增、response 字段删除 → fail（阻断）
  
  lint:
    run: ruff check --fix    # 自动修复 + 阻塞
```

---

## 5. 任务拆解

### 5.1 任务清单

| # | 模块 | 任务 | 依赖 | 优先级 | 人日 | 验收标准 |
|---|---|---|---|---|---|---|
| T1 | L0 验收数据 | 题库扩充到 800 道、双评样本≥300 份、kappa/意图/首 token 实测 | 无（教研任务） | P0 | 5（教研） | 有评测报告 |
| T2 | L1 生产加固 | 强口令 + CA 证书 + 80→443 | 运维 | P0 | 1 | curl -k HTTPS 跳 443 且为非自签 |
| T3 | L1 安全 | `/metrics` Nginx 加白名单 + basic auth | 无 | P0 | 0.5 | 非白名单 IP 访问返回 401 |
| T4 | L1 质量 | CI 加 `alembic check`、contract-diff、ruff→阻塞 | 无 | P0 | 1 | 三个检查在 mock PR 上正确 pass/fail |
| T5 | R3 配额 | Redis 配额中间件 + Tenant 模型扩展 | T4（新 migration） | P0 | 2 | 租户 token 打满后返回 429，其他租户正常 |
| T6 | R5 Embedding | Chroma 服务 + 本地 Embedding 模型 + knowledge 向量化服务 | 无 | P1 | 3 | 向量库可 query，Top-5 引用正确 |
| T7 | R5 tutor 改造 | tutor 检索替换为 Embedding + Chroma | T6 | P1 | 2 | 相同关键词的回答召回率提升（对比 LIKE） |
| T8 | R6 LangGraph | LangGraph StateGraph 改造 + 工具路由 | T7 | P1 | 3 | graph 单测覆盖各节点，SSE 输出格式不变 |
| T9 | R7 可观测性 | Prometheus `ejqw_ai_*` 指标族 + Grafana AI 面板 | T5（token 数据） | P1 | 1 | Grafana 看到 token/时延/租户维度 |
| T10 | R8 记忆 | MemoryService service 层 + confidence 衰减 + Celery 清理 | T6（embedding_id） | P1 | 2 | 记忆写入 embedding 列，衰减定时任务跑通 |
| T11 | R9 反馈闭环 | feedback 审核页面 + knowledge_fix 表 | 无 | P2 | 2 | 教师可标记点踩反馈为错误/正确 |
| T12 | R10 多租户 | Tenant 管理后台 + 独立题库/配额切换 | T5（配额） | P2 | 3 | 新建租户后数据隔离正确 |
| T13 | R11 成绩可视化 | 教师端薄弱点热力图 + 雷达图 | 无 | P2 | 2 | 页面渲染正确，数据与后端一致 |
| T14 | R12 灰度 | Nginx upstream 分流 + 会话保持 | 无 | P3 | 1 | 5% 用户走新版本 API |
| T15 | L1 发布 | 灰度 + 金丝雀发布脚本 | T14 | P3 | 1 | scripts/canary.ps1 可执行 |
| T16 | 文档 | 二期部署手册 + API 变更文档 | 所有开发完成 | P3 | 2 | docs/M19-二期部署.md 产出 |

**合计**：约 30.5 人日（不含教研 T1 的 5 人日）。

### 5.2 任务依赖关系

```
T1 教研 ────────────────────────────→ 验收
T2 T3 T4 ──┬──→ T5 配额
            ├──→ T6 Embedding ──→ T7 tutor ──→ T8 LangGraph
            ├──→ T5 ──→ T9 可观测性
            ├──→ T6 ──→ T10 记忆
            └──→ T5 ──→ T12 多租户
T11 / T13 独立并行
T14 ──→ T15 ──→ T16
```

---

## 6. 里程碑与排期

**假设：2 人后端 + 1 人前端 + 1 教研 + 1 运维，并行推进。按 5 人日/周/人估算。**

| 里程碑 | 内容 | 交付物 | 预计周次 |
|---|---|---|---|
| **M19 验收补齐** | 教研补题库+双评样本；技术侧跑 kappa/意图/首 token 评测 | 评测报告、42 人 UAT 签字 | W1–W2 |
| **M20 生产加固** | 生产化、CI 门禁、租户配额、AI 可观测性 | 强口令实例、CI 全绿、Grafana AI 面板 | W2–W3 |
| **M21 AI 增强** | 向量 RAG + LangGraph + 记忆服务 | Chroma 服务、graph 单测全过、记忆衰减跑通 | W3–W5 |
| **M22 业务扩展** | 反馈闭环、多租户、成绩可视化 | 教师端反馈审核页、租户创建页、雷达图 | W5–W6 |
| **M23 灰度上线** | 灰度发布 + 二期完整回归 | `scripts/canary.ps1`、二期 pytest 全过 | W6–W7 |

**关键节点**：

- W1 结束前必须确认教研 T1 启动；否则二期验收无法闭环。
- W3 结束前 AI 网关切额必须上线；否则多租户阶段无法安全开放。
- W5 结束前 LangGraph 必须稳定；否则小E 体验回退影响 42 人试点。

---

## 7. 质量与风险

### 7.1 测试策略

| 类型 | 范围 | 方式 |
|---|---|---|
| 单元测试 | 所有新增 service 层函数（MemoryService、Quota、vector_retrieval 节点、graph 各节点） | pytest，mock 外部依赖（Chroma、Redis、LLM） |
| 集成测试 | Chroma 向量化全链路、LangGraph 完整流程、配额打满降级 | docker compose 启 Chroma/mock LLM，pytest 跑 |
| 回归测试 | 一期 150 个用例必须全过，二期新增用例全部通过 | `scripts/verify.ps1` + CI |
| 验收测试 | 42 人 UAT 流程 + 各租户配额隔离 | 真实班级试点 |

**质量门禁**：

- PR 必须过 CI 全绿（pytest、alembic check、contract-diff、ruff、前端 build、nginx -t）。
- 二期新增代码行覆盖率 ≥80%（pytest --cov）。

### 7.2 上线与回滚

```
灰度发布流程：
1. scripts/canary.ps1 -Percentage 5    # Nginx upstream 分 5% 流量到新版本 app 容器
2. 观察 Grafana AI 面板 + 业务错误率 30 分钟
3. 错误率 <0.5% → 逐步提到 25% → 50% → 100%
4. 错误率 ≥0.5% → scripts/canary.ps1 -Percentage 0（回滚）

回滚预案：
- 应用层：docker compose up -d --force-recreate app（切回旧镜像）
- 数据层：二期 migration 单独命名（`010_vector_index.py`、`011_memory_service.py`），需回滚时 `alembic downgrade -1`；向量库 Chroma 数据卷独立，回滚不删
- 配置层：`.env` 中所有二期开关（EJQW_EMBEDDING_ENABLED、EJQW_GRAPH_ENABLED），改回 false 即可回退到一期行为
```

### 7.3 主要风险与应对

| 风险 | 影响 | 概率 | 应对 |
|---|---|---|---|
| **Chroma Embedding 质量不行**：检索不到相关题目 | 小E 回答体验比一期还差 | 中 | 选型阶段测两种模型（本地 all-MiniLM-L6-v2 vs 云端），用一期题库做对比评测；不行就回退 LIKE |
| **LangGraph 引入依赖问题**：0.2 版本与 FastAPI/SQLAlchemy 有冲突 | 启动失败或内存泄漏 | 中 | 锁定版本；LangGraph 节点函数全部写成纯函数，便于单独替换；留条件导入降级通道 |
| **配额打满 429 体验问题**：用户看到报错后不知道怎么办 | 客诉 | 高 | 429 页面加引导文案："您所在的租户今日 AI 用量已用完，请联系管理员开通"；教师端管理员能看到各租户用量排行 |
| **教研数据补不上**：题库还是 100 道 | 二期核心指标无法验证 | 高 | W1 结束前必须确认教研资源到位；若不足则一期验收仍不通过，二期无法启动 |
| **记忆衰减设计不当**：该忘的没忘、该记的记不住 | 回答越来越啰嗦或越来越不相关 | 低 | confidence 衰减参数可配；Celery 清理任务先在试点租户上观察 2 周再推广 |
| **多租户改造引入数据串校**：A 校看到 B 校题库 | 合规事故 | 中 | 一期 TenantMixin 已做 ORM 级过滤，二期只扩 Tenant 管理入口；集成测试新增跨租户查询用例 |

---

## 8. 待确认事项

| # | 问题 | 待谁确认 | 选项 |
|---|---|---|---|
| Q1 | Embedding 模型选型：本地 all-MiniLM-L6-v2（免费、离线、中文效果一般）还是云端（如阿里云 text-embedding，中文效果好但按量收费）？ | 产品+运维 | 本地 / 云端 / 混合（小模型本地+大模型云端） |
| Q2 | LangGraph 还是"自研图编排"？LangGraph 省工但引入新依赖，自研可控但多花 1 人日 | 技术负责人 | LangGraph / 自研最小实现 |
| Q3 | 多租户是否需要独立数据库还是共用数据库 + 行级隔离？一期已用行级隔离，二期是否维持？ | 运维 | 维持行级隔离 / 独立库 |
| Q4 | 租户 AI 配额默认值定多少？一期无数据，二期先估 200k tokens/租户/天是否合理？ | 产品 | 200k / 500k / 按模型单价计算 |
| Q5 | 真实模型网关账号是否由客户提供？还是二期继续用 `MODEL_BASE_URL` 环境变量？ | 产品 | 客户提供 / 继续复用 |
| Q6 | Grafana + Prometheus + Celery-exporter 是否需要升级版本？一期 Grafana 10.x，二期 Grafana 11 有 AI 面板更方便 | 运维 | 升级 / 维持 |
| Q7 | LangGraph 0.2 / langchain-core 0.3 是否允许进 requirements？是否有安全/合规扫描要求？ | 安全 | 允许 / 先扫再过 |

---

## 附录 A：一期与二期代码映射

| 二期模块 | 一期代码基础 | 改造方式 |
|---|---|---|
| R5 向量 RAG | `tutor/service.py` 的 `_retrieve_knowledge` | 替换实现，接口不变 |
| R6 LangGraph | `tutor/service.py` 的 `chat` | 重构为图，SSE 输出不变 |
| R3 租户配额 | `gateway.py` 的 `CallRecord` | CallRecord 接 Redis 配额前置检查 |
| R8 记忆 | `memory/models.py` schema | 新增 service/repository，不改表结构 |
| R9 反馈 | `POST /api/v1/tutor/feedback` | 扩展 review 状态字段，不改已有写入 |
| R10 多租户 | 所有 ORM 带 `TenantMixin` | 开放管理后台，不改隔离逻辑 |
| R7 可观测性 | `/metrics` 已有 Prometheus 中间件 | 新增 `ejqw_ai_*` 指标族 |

## 附录 B：二期不破坏一期的降级策略

所有二期增强均有开关：

```env
EJQW_EMBEDDING_ENABLED=false     # 关闭后 tutor 回退 MySQL LIKE
EJQW_GRAPH_ENABLED=false         # 关闭后 tutor 回退顺序链
EJQW_QUOTA_ENABLED=false         # 关闭后 AI 网关不限额
EJQW_MEMORY_ENABLED=false        # 关闭后不写入/检索记忆
EJQW_FEEDBACK_REVIEW_ENABLED=false  # 关闭后反馈仍存但不进入审核
```

开关均在 `.env` 里，改了重建 app 即生效，无需改代码。
